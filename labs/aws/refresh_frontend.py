"""Publish committed frontend files to an existing Strawcas web stack."""

import base64
import hashlib
import json
import re
import shutil
import subprocess
from collections.abc import Callable
from copy import copy
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

REGION = "us-east-1"
PACKAGE_LIMIT = 250 * 1024**2


def build_frontend(root: Path, work: Path, revision: str) -> Path:
    archive = work / "source.zip"
    source = work / "source"
    subprocess.run(
        [
            "git",
            "archive",
            "--format=zip",
            f"--output={archive}",
            revision,
            "--",
            "package.json",
            "package-lock.json",
            "frontend",
        ],
        cwd=root,
        check=True,
    )
    shutil.unpack_archive(archive, source)
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    if not npm:
        raise RuntimeError("Install Node.js and make npm available to the notebook kernel.")
    # Match the request size limit of the existing Lambda deployment.
    fields = source / "frontend" / "src" / "ApplicationFields.tsx"
    text = fields.read_text(encoding="utf-8")
    if text.count("up to 10 MB") != 1:
        raise RuntimeError("Review the deployed résumé size limit before publishing.")
    fields.write_text(text.replace("up to 10 MB", "up to 4 MiB"), encoding="utf-8")
    subprocess.run([npm, "ci"], cwd=source, check=True)
    subprocess.run([npm, "run", "build"], cwd=source, check=True)
    site = source / "frontend" / "dist"
    if not (site / "index.html").is_file():
        raise RuntimeError("The frontend build did not produce index.html.")
    return site


def replace_site(original: Path, site: Path, output: Path) -> None:
    with ZipFile(original) as old:
        old.getinfo("aws_web.py")
        old.getinfo("site/index.html")
        existing = [entry for entry in old.infolist() if not entry.filename.startswith("site/")]
        assets = [path for path in sorted(site.rglob("*")) if path.is_file()]
        size = sum(entry.file_size for entry in existing) + sum(
            path.stat().st_size for path in assets
        )
        if size > PACKAGE_LIMIT:
            raise RuntimeError("The web package exceeds Lambda's uncompressed ZIP size limit.")
        with ZipFile(output, "x", compression=ZIP_DEFLATED) as new:
            for entry in existing:
                with old.open(entry) as source, new.open(copy(entry), "w") as target:
                    shutil.copyfileobj(source, target)
            for path in assets:
                new.write(path, f"site/{path.relative_to(site).as_posix()}")


def describe_stack(aws: Callable[..., str], identifier: str) -> dict:
    stack = json.loads(
        aws(
            "cloudformation",
            "describe-stacks",
            "--stack-name",
            identifier,
            "--query",
            "Stacks[0]",
            "--output",
            "json",
        )
    )
    if stack["StackStatus"] not in {
        "CREATE_COMPLETE",
        "UPDATE_COMPLETE",
        "UPDATE_ROLLBACK_COMPLETE",
    }:
        raise RuntimeError(f"The stack is not ready for an update ({stack['StackStatus']}).")
    return stack


def is_web_code_update(changes: list[dict]) -> bool:
    resources = {change["LogicalResourceId"]: change for change in changes}
    if len(resources) != len(changes) or resources.keys() - {"Web", "WebUrl"}:
        return False

    web = resources.get("Web", {})
    if (
        web.get("ResourceType") != "AWS::Lambda::Function"
        or web.get("Action") != "Modify"
        or web.get("Replacement") != "False"
        or web.get("Scope") != ["Properties"]
        or {detail["Target"].get("Name") for detail in web.get("Details", [])} != {"Code"}
    ):
        return False

    if "WebUrl" not in resources:
        return True

    # The existing URL depends on Web.Arn, which a code update preserves.
    url = resources["WebUrl"]
    details = url.get("Details", [])
    if (
        url.get("ResourceType") != "AWS::Lambda::Url"
        or url.get("Action") != "Modify"
        or url.get("Replacement") != "Conditional"
        or url.get("Scope") != ["Properties"]
        or len(details) != 1
    ):
        return False
    detail = details[0]
    target = detail["Target"]
    return (
        detail.get("Evaluation") == "Dynamic"
        and detail.get("ChangeSource") == "ResourceAttribute"
        and detail.get("CausingEntity") == "Web.Arn"
        and target.get("Attribute") == "Properties"
        and target.get("Name") == "TargetFunctionArn"
        and target.get("RequiresRecreation") == "Always"
    )


def update_web_stack(
    aws: Callable[..., str], stack: dict, parameters: dict[str, str], key: str, version: str
) -> None:
    stack_id = stack["StackId"]
    change_set = f"frontend-{uuid4().hex}"
    new_values = {"WebKey": key, "WebVersion": version}
    updates = [
        {"ParameterKey": name, "ParameterValue": new_values[name]}
        if name in new_values
        else {"ParameterKey": name, "UsePreviousValue": True}
        for name in parameters
    ]
    capabilities = stack.get("Capabilities", [])
    aws(
        "cloudformation",
        "create-change-set",
        "--stack-name",
        stack_id,
        "--change-set-name",
        change_set,
        "--change-set-type",
        "UPDATE",
        "--use-previous-template",
        "--parameters",
        json.dumps(updates),
        *(["--capabilities", *capabilities] if capabilities else []),
    )
    aws(
        "cloudformation",
        "wait",
        "change-set-create-complete",
        "--stack-name",
        stack_id,
        "--change-set-name",
        change_set,
    )
    preview = json.loads(
        aws(
            "cloudformation",
            "describe-change-set",
            "--stack-name",
            stack_id,
            "--change-set-name",
            change_set,
            "--output",
            "json",
        )
    )
    changes = [change["ResourceChange"] for change in preview["Changes"]]
    if not is_web_code_update(changes):
        raise RuntimeError(
            f"CloudFormation proposed changes beyond web code. Inspect {change_set}."
        )
    current = describe_stack(aws, stack_id)
    if current.get("LastUpdatedTime") != stack.get("LastUpdatedTime"):
        raise RuntimeError("The target stack changed during this run. Rerun the notebook.")
    print("CloudFormation confirmed a code update to the existing web Lambda.")
    aws(
        "cloudformation",
        "execute-change-set",
        "--stack-name",
        stack_id,
        "--change-set-name",
        change_set,
    )
    aws("cloudformation", "wait", "stack-update-complete", "--stack-name", stack_id)


def verify_site(url: str, index: Path) -> None:
    with urlopen(Request(url + "/", headers={"Accept": "text/html"}), timeout=30) as response:
        if response.read() != index.read_bytes():
            raise RuntimeError("The live homepage differs from the new frontend build.")
    with urlopen(url + "/api/health", timeout=30) as response:
        if json.load(response).get("status") != "ok":
            raise RuntimeError("The deployed health check did not report OK.")


def publish_frontend(root: Path, profile: str, deployment: str) -> None:
    if not re.fullmatch(r"[a-z][a-z0-9]{2,18}", deployment):
        raise ValueError("Use the deployment slug from the original AWS notebook.")
    release_dir = root / "dist" / "aws" / deployment
    release_file = release_dir / "release.json"
    if not release_file.is_file():
        raise RuntimeError("The original deployment's local release.json is required.")
    release = json.loads(release_file.read_text(encoding="utf-8-sig"))
    stack_name = f"strawcas-{deployment}-app"

    def aws(*args: str) -> str:
        result = subprocess.run(
            ["aws", "--profile", profile, "--region", REGION, "--no-cli-pager", *args],
            check=True,
            stdout=subprocess.PIPE,
            encoding="utf-8",
        )
        return result.stdout.strip()

    account = aws("sts", "get-caller-identity", "--query", "Account", "--output", "text")
    if (account, REGION, deployment, stack_name) != (
        release["account"],
        release["region"],
        release["deployment"],
        release["stack"],
    ):
        raise RuntimeError("The AWS account, region, or deployment differs from release.json.")

    stack = describe_stack(aws, stack_name)
    parameters = {item["ParameterKey"]: item["ParameterValue"] for item in stack["Parameters"]}
    outputs = {item["OutputKey"]: item["OutputValue"] for item in stack["Outputs"]}
    bucket = parameters["ArtifactBucket"]
    key, version = parameters["WebKey"], parameters["WebVersion"]
    url = outputs["WebUrl"].rstrip("/")
    if (
        parameters["Deployment"] != deployment
        or bucket != release["artifactBucket"]
        or outputs["WebFunction"] != f"strawcas-{deployment}-web"
        or parameters["WebEnabled"] != "true"
        or not version
        or version in {"None", "null"}
        or not re.fullmatch(rf"https://[a-z0-9]+\.lambda-url\.{REGION}\.on\.aws", url)
    ):
        raise RuntimeError("The stack does not match the expected active web deployment.")

    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    print(f"Building {revision[:12]} for {stack_name} ({account}, {REGION}).", flush=True)
    with TemporaryDirectory(
        prefix="frontend-", dir=release_dir, ignore_cleanup_errors=True
    ) as directory:
        work = Path(directory)
        site = build_frontend(root, work, revision)
        original = work / "original.zip"
        aws(
            "s3api",
            "get-object",
            "--bucket",
            bucket,
            "--expected-bucket-owner",
            account,
            "--key",
            key,
            "--version-id",
            version,
            str(original),
        )
        with original.open("rb") as package:
            package_hash = base64.b64encode(
                hashlib.file_digest(package, "sha256").digest()
            ).decode()
        deployed_hash = aws(
            "lambda",
            "get-function",
            "--function-name",
            outputs["WebFunction"],
            "--query",
            "Configuration.CodeSha256",
            "--output",
            "text",
        )
        if package_hash != deployed_hash:
            raise RuntimeError(
                "The Lambda package differs from the ZIP recorded by CloudFormation."
            )

        output = work / "web.zip"
        replace_site(original, site, output)
        new_key = f"releases/{revision[:12]}-frontend-{uuid4().hex}/web.zip"
        new_version = aws(
            "s3api",
            "put-object",
            "--bucket",
            bucket,
            "--expected-bucket-owner",
            account,
            "--key",
            new_key,
            "--body",
            str(output),
            "--query",
            "VersionId",
            "--output",
            "text",
        )
        if not new_version or new_version in {"None", "null"}:
            raise RuntimeError("The artifact bucket did not return an S3 version ID.")
        print(f"Previous package: {key} (version {version})", flush=True)
        update_web_stack(aws, stack, parameters, new_key, new_version)
        verify_site(url, site / "index.html")
    if work.exists():
        print(f"Windows kept some local build files open in {work}.")
    print(f"Frontend published and verified: {url}")
