"""Patch only the known pilot entry points, preserving the deployed dependencies and site."""

import hashlib
import shutil
from copy import copy
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ORIGINAL = "6c81b12c19c914e3a977d076e78419f4330cc59095a53ac91f83a9830a236c07"
RECOVERY = "rate(10 minutes)"
DISPATCH = Path(__file__).with_name("screening_dispatch.py")
HASHES = {
    "aws_web.py": "c486a592ce69d332b955088275d3bd53bf8f7b8f2bf0befd6043360f8aec8c8b",
    "main.py": "d0420949bd44a2d82c95405fc8fb273b8fc1357c2883d8de42a5196b78356c53",
    "backend/screening.py": "bf85d1e299d3a32729152f6c28bd6030376e1076f56e86e4d353cd2d85b40833",
    "backend/screening_worker.py": "b46fd828ec35730d314cc53e3c2f05a7fa1488cfbd76e764566c5edaacd1f928",
}


def digest(template: str) -> str:
    return hashlib.sha256(template.replace("\r\n", "\n").strip().encode()).hexdigest()


def replace(text: str, before: str, after: str) -> str:
    if text.count(before) != 1:
        raise ValueError(f"Expected one match for {before!r} in the pilot release.")
    return text.replace(before, after)


def upgrade_template(template: str) -> str:
    if digest(template) != ORIGINAL:
        raise ValueError("Unrecognized pilot template. No update prepared.")
    text = template.replace("\r\n", "\n")
    text = replace(text, "rate(1 minute)", RECOVERY)
    text = replace(text, "Handler: aws_dispatch.handler", "Handler: screening_dispatch.handler")
    text = replace(
        text,
        "Resource: !Ref WebSecretArn",
        """Resource: !Ref WebSecretArn
              - Effect: Allow
                Action: lambda:InvokeFunction
                Resource: !GetAtt Dispatcher.Arn""",
    )
    text = replace(
        text,
        "Action: bedrock-agentcore:InvokeAgentRuntime",
        """Action: secretsmanager:GetSecretValue
                Resource: !Ref WorkerSecretArn
              - Effect: Allow
                Action: bedrock-agentcore:InvokeAgentRuntime""",
    )
    text = replace(
        text,
        "APP_ORIGIN: !Ref AppOrigin",
        """APP_ORIGIN: !Ref AppOrigin
          SCREENING_DISPATCHER: !Ref Dispatcher""",
    )
    return replace(
        text,
        "AGENT_RUNTIME_ARN: !GetAtt AgentRuntime.AgentRuntimeArn",
        """AGENT_RUNTIME_ARN: !GetAtt AgentRuntime.AgentRuntimeArn
          APP_SECRET_ARN: !Ref WorkerSecretArn
          DEPLOY_REGION: !Ref AWS::Region""",
    )


def patch_worker(text: str) -> str:
    text = replace(text, "from backend.intake_ai import purge_receipts\n", "")
    text = replace(
        text,
        'action: Literal["health", "probe", "tick"]',
        'action: Literal["health", "probe", "tick"]\n    application_id: str | None = None',
    )
    return replace(
        text,
        """            with current.factory.begin() as db:
                purge_receipts(db)
            return {"status": "ok", "processed": current.process_one()}""",
        """            if not operation.application_id:
                raise ValueError("Specify an application for screening.")
            processed = current.process_one(application_id=operation.application_id)
            return {"status": "ok", "processed": processed}""",
    )


def patch_web(text: str) -> str:
    text = replace(
        text,
        "from aws_settings import settings",
        "from aws_settings import settings\nfrom screening_dispatch import watch_commits",
    )
    return replace(
        text,
        "app = create_app(config)",
        "app = create_app(config)\nwatch_commits(app.state.session_factory)",
    )


def package(original: Path, output: Path, *, web: bool) -> None:
    entry = "aws_web.py" if web else "main.py"
    with ZipFile(original) as old:
        for name in (entry, "backend/screening.py", "backend/screening_worker.py"):
            if hashlib.sha256(old.read(name)).hexdigest() != HASHES[name]:
                raise ValueError(f"Unexpected deployed version of {name}.")
        source = old.read(entry).decode()
        edits = {entry: patch_web(source) if web else patch_worker(source)}
        if web:
            old.getinfo("site/index.html")
            if DISPATCH.name in old.namelist():
                raise ValueError("Dispatcher module already present.")
            edits[DISPATCH.name] = DISPATCH.read_text(encoding="utf-8")
        for name, source in edits.items():
            compile(source, name, "exec")
        with ZipFile(output, "x", compression=ZIP_DEFLATED) as new:
            for info in old.infolist():
                if info.filename not in edits:
                    with old.open(info) as src, new.open(copy(info), "w") as dst:
                        shutil.copyfileobj(src, dst)
            for name, content in edits.items():
                item = ZipInfo(name)
                item.create_system = 3
                item.external_attr = 0o100644 << 16
                new.writestr(item, content.encode(), compress_type=ZIP_DEFLATED)
            limit = 250 if web else 750
            if sum(item.file_size for item in new.infolist()) > limit * 1024**2:
                raise RuntimeError("Package exceeds the uncompressed size limit.")
