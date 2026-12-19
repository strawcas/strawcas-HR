"""Upgrade the existing AWS lab deployment in place. No database migrations or secret sync."""

import base64
import hashlib
import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from refresh_frontend import REGION, describe_stack
from screening_package import ORIGINAL, RECOVERY, digest, package, upgrade_template

UPGRADED = "878e08605e60ea5986a4351b15d74eff560801e6fe152901032462ad1376d245"
Aws = Callable[..., str]


def cli(profile: str) -> Aws:
    def aws(*args: str) -> str:
        return subprocess.check_output(
            [
                "aws",
                "--profile",
                profile,
                "--region",
                REGION,
                "--no-cli-pager",
                "--output",
                "json",
                *args,
            ],
            encoding="utf-8",
        ).strip()

    return aws


def values(stack: dict, key: str) -> dict[str, str]:
    return {item[key + "Key"]: item[key + "Value"] for item in stack[key + "s"]}


def update(aws: Aws, stack: dict, changes: dict[str, str], template: Path | None = None) -> dict:
    stack_id = stack["StackId"]
    parameters = values(stack, "Parameter")
    if changes.keys() - parameters.keys():
        raise RuntimeError("Unknown stack parameter.")
    updates = [
        {"ParameterKey": key, "ParameterValue": changes[key]}
        if key in changes
        else {"ParameterKey": key, "UsePreviousValue": True}
        for key in parameters
    ]
    current = describe_stack(aws, stack_id)
    if current.get("LastUpdatedTime") != stack.get("LastUpdatedTime"):
        raise RuntimeError("Deployment changed during preparation. Rerun from the top.")
    args = ["--template-body", f"file://{template}"] if template else ["--use-previous-template"]
    aws(
        "cloudformation",
        "update-stack",
        "--stack-name",
        stack_id,
        *args,
        "--parameters",
        json.dumps(updates),
        "--capabilities",
        "CAPABILITY_IAM",
    )
    aws("cloudformation", "wait", "stack-update-complete", "--stack-name", stack_id)
    result = describe_stack(aws, stack_id)
    if values(result, "Parameter") != parameters | changes:
        raise RuntimeError("The expected stack update did not complete.")
    return result


def check_schedule(aws: Aws, stack: dict, state: str, expression: str) -> None:
    outputs = values(stack, "Output")
    schedule = json.loads(
        aws(
            "scheduler",
            "get-schedule",
            "--name",
            "screening",
            "--group-name",
            outputs["ScheduleGroup"],
        )
    )
    if (
        schedule["State"] != state
        or schedule["ScheduleExpression"] != expression
        or not schedule["Target"]["Arn"].endswith(":function:" + outputs["DispatchFunction"])
        or json.loads(schedule["Target"]["Input"]) != {}
    ):
        raise RuntimeError("Check the live screening schedule and target before continuing.")


def inspect_pilot(aws: Aws, release: dict, deployment: str) -> tuple[dict, str]:
    account = json.loads(aws("sts", "get-caller-identity"))["Account"]
    name = f"strawcas-{deployment}-app"
    if (account, REGION, deployment, name) != (
        release["account"],
        release["region"],
        release["deployment"],
        release["stack"],
    ):
        raise RuntimeError("The AWS target differs from release.json.")
    stack = describe_stack(aws, name)
    params, outputs = values(stack, "Parameter"), values(stack, "Output")
    if (
        params["Deployment"] != deployment
        or params["WebEnabled"] != "true"
        or params["ArtifactBucket"] != release["artifactBucket"]
        or outputs["RuntimeArn"] != release["runtimeArn"]
        or outputs["WebUrl"].rstrip("/") != release["webOrigin"]
        or not re.fullmatch(
            r"https://[a-z0-9]+\.lambda-url\.us-east-1\.on\.aws", release["webOrigin"]
        )
        or outputs["WebFunction"] != f"strawcas-{deployment}-web"
        or outputs["DispatchFunction"] != f"strawcas-{deployment}-dispatch"
        or outputs["ScheduleGroup"] != f"strawcas-{deployment}"
    ):
        raise RuntimeError("Unexpected pilot resources or web configuration.")
    template = json.loads(
        aws(
            "cloudformation",
            "get-template",
            "--stack-name",
            stack["StackId"],
            "--template-stage",
            "Original",
        )
    )["TemplateBody"]
    if digest(template) not in {ORIGINAL, UPGRADED}:
        raise RuntimeError("Unrecognized CloudFormation template. Review this release first.")
    return stack, template


def lambda_hash(aws: Aws, function: str) -> str:
    return json.loads(
        aws(
            "lambda",
            "get-function-configuration",
            "--function-name",
            function,
            "--query",
            "CodeSha256",
        )
    )


def file_hash(path: Path) -> bytes:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def prepare(aws: Aws, stack: dict, release: dict, directory: Path) -> dict[str, Path]:
    params, outputs = values(stack, "Parameter"), values(stack, "Output")
    bucket = ["--bucket", params["ArtifactBucket"], "--expected-bucket-owner", release["account"]]
    if json.loads(aws("s3api", "get-bucket-versioning", *bucket)).get("Status") != "Enabled":
        raise RuntimeError("Artifact bucket versioning must be enabled.")
    original = release["packages"]
    for role in ("Agent", "Dispatch"):
        expected = original[role.lower()]
        if (params[role + "Key"], params[role + "Version"]) != (
            expected["key"],
            expected["version"],
        ):
            raise RuntimeError(f"The {role} package differs from the recorded pilot release.")
    if (
        lambda_hash(aws, outputs["DispatchFunction"])
        != base64.b64encode(bytes.fromhex(original["dispatch"]["sha256"])).decode()
    ):
        raise RuntimeError("The dispatcher was changed outside the original release.")
    runtime = json.loads(
        aws(
            "bedrock-agentcore-control",
            "get-agent-runtime",
            "--agent-runtime-id",
            outputs["RuntimeId"],
            "--query",
            "agentRuntimeArtifact.codeConfiguration.code.s3",
        )
    )
    if (runtime["bucket"], runtime["prefix"], runtime["versionId"]) != (
        params["ArtifactBucket"],
        params["AgentKey"],
        params["AgentVersion"],
    ):
        raise RuntimeError("The deployed worker differs from CloudFormation.")
    packages = {}
    for role in ("Web", "Agent"):
        source = directory / f"{role}-original.zip"
        aws(
            "s3api",
            "get-object",
            *bucket,
            "--key",
            params[role + "Key"],
            "--version-id",
            params[role + "Version"],
            str(source),
        )
        expected_hash = (
            base64.b64decode(lambda_hash(aws, outputs["WebFunction"]))
            if role == "Web"
            else bytes.fromhex(original["agent"]["sha256"])
        )
        if file_hash(source) != expected_hash:
            raise RuntimeError(f"Unexpected {role} ZIP checksum.")
        packages[role] = directory / f"{role}.zip"
        package(source, packages[role], web=role == "Web")
    return packages


def install(aws: Aws, stack: dict, release: dict, template: str, work: Path) -> dict:
    updated = upgrade_template(template)
    if digest(updated) != UPGRADED:
        raise RuntimeError("Unexpected template changes.")
    path = work / "screening.yml"
    path.write_text(updated, encoding="utf-8")
    aws("cloudformation", "validate-template", "--template-body", f"file://{path}")
    params = values(stack, "Parameter")
    packages = prepare(aws, stack, release, work)
    changes = {}
    for role, output in packages.items():
        version = json.loads(
            aws(
                "s3api",
                "put-object",
                "--bucket",
                params["ArtifactBucket"],
                "--expected-bucket-owner",
                release["account"],
                "--key",
                params[role + "Key"],
                "--body",
                str(output),
                "--checksum-sha256",
                base64.b64encode(file_hash(output)).decode(),
            )
        ).get("VersionId")
        if not version or version == "null":
            raise RuntimeError("Missing package version.")
        changes[role + "Version"] = version
    # Both Lambdas need the pilot's database models, drivers and CA certificate.
    changes.update(DispatchKey=params["WebKey"], DispatchVersion=changes["WebVersion"])
    print("Updating the pilot functions and permissions. Recovery remains paused.", flush=True)
    return update(aws, stack, changes, path)


def verify(aws: Aws, stack: dict, work: Path) -> None:
    outputs = values(stack, "Output")
    with urlopen(outputs["WebUrl"].rstrip("/") + "/api/health", timeout=30) as response:
        if json.load(response).get("status") != "ok":
            raise RuntimeError("The web health check failed.")
    endpoint = json.loads(
        aws(
            "bedrock-agentcore-control",
            "get-agent-runtime-endpoint",
            "--agent-runtime-id",
            outputs["RuntimeId"],
            "--endpoint-name",
            "DEFAULT",
        )
    )
    runtime = json.loads(
        aws(
            "bedrock-agentcore-control",
            "get-agent-runtime",
            "--agent-runtime-id",
            outputs["RuntimeId"],
            "--query",
            "{version:agentRuntimeVersion,code:agentRuntimeArtifact.codeConfiguration.code.s3}",
        )
    )
    params = values(stack, "Parameter")
    if (
        endpoint["status"] != "READY"
        or endpoint.get("liveVersion") != runtime["version"]
        or runtime["code"]["bucket"] != params["ArtifactBucket"]
        or runtime["code"]["prefix"] != params["AgentKey"]
        or runtime["code"]["versionId"] != params["AgentVersion"]
    ):
        raise RuntimeError("The worker endpoint is not ready. Rerun after it becomes ready.")
    handler = json.loads(
        aws(
            "lambda",
            "get-function-configuration",
            "--function-name",
            outputs["DispatchFunction"],
            "--query",
            "Handler",
        )
    )
    if handler != "screening_dispatch.handler":
        raise RuntimeError("Unexpected dispatcher version. Refusing to invoke it.")
    probe = work / "check.json"
    probe.write_text('{"action":"check"}', encoding="utf-8")
    result = work / "response.json"
    response = json.loads(
        aws(
            "lambda",
            "invoke",
            "--function-name",
            outputs["DispatchFunction"],
            "--payload",
            f"fileb://{probe}",
            str(result),
        )
    )
    if response.get("FunctionError") or json.loads(result.read_bytes()) != {
        "checked": 1,
        "invocations": 0,
    }:
        raise RuntimeError("Dispatcher database check failed. Inspect its CloudWatch log.")
    print("Web health and dispatcher database check passed. No agent called by the check.")


def fix_screening(root: Path, *, deployment: str, profile: str, pause_only: bool = False) -> None:
    if not re.fullmatch(r"[a-z][a-z0-9]{2,18}", deployment):
        raise ValueError("Invalid deployment slug.")
    folder = root / "dist" / "aws" / deployment
    release = json.loads((folder / "release.json").read_text(encoding="utf-8-sig"))
    aws = cli(profile)
    stack, template = inspect_pilot(aws, release, deployment)
    original = digest(template) == ORIGINAL
    expression = "rate(1 minute)" if original else RECOVERY
    active = values(stack, "Parameter")["ScheduleState"] == "ENABLED"
    if original:
        if active:
            print("Disabling only the one-minute screening schedule.", flush=True)
            stack = update(aws, stack, {"ScheduleState": "DISABLED"})
        check_schedule(aws, stack, "DISABLED", expression)
        print("One-minute screening disabled. Web access remains enabled.", flush=True)
    if pause_only:
        if not original:
            print("Already upgraded. No one-minute schedule to pause.")
        return
    with TemporaryDirectory(prefix="screening-", dir=folder) as directory:
        work = Path(directory)
        if original:
            stack = install(aws, stack, release, template, work)
        verify(aws, stack, work)
        if values(stack, "Parameter")["ScheduleState"] == "DISABLED":
            print("Enabling ten-minute recovery.", flush=True)
            stack = update(aws, stack, {"ScheduleState": "ENABLED"})
        check_schedule(aws, stack, "ENABLED", RECOVERY)
    print("Screening update verified. Recovery checks PostgreSQL every ten minutes.")
