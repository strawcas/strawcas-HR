import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo

import pytest
from refresh_frontend import replace_site, update_web_stack

WEB_URL_DEPENDENCY = {
    "LogicalResourceId": "WebUrl",
    "ResourceType": "AWS::Lambda::Url",
    "Action": "Modify",
    "Replacement": "Conditional",
    "Scope": ["Properties"],
    "Details": [
        {
            "Target": {
                "Attribute": "Properties",
                "Name": "TargetFunctionArn",
                "RequiresRecreation": "Always",
            },
            "Evaluation": "Dynamic",
            "ChangeSource": "ResourceAttribute",
            "CausingEntity": "Web.Arn",
        }
    ],
}


def test_replaces_static_files_and_preserves_package_code(tmp_path: Path) -> None:
    original = tmp_path / "original.zip"
    executable = ZipInfo("backend/tool")
    executable.create_system = 3
    executable.external_attr = 0o100755 << 16
    with ZipFile(original, "w") as archive:
        archive.writestr("aws_web.py", "original entry point")
        archive.writestr(executable, "original executable")
        archive.writestr("site/index.html", "old home page")
        archive.writestr("site/assets/old.js", "old JS")

    site = tmp_path / "new-site"
    (site / "assets").mkdir(parents=True)
    (site / "index.html").write_bytes(b"new home page")
    (site / "assets" / "new.js").write_bytes(b"new JS")

    output = tmp_path / "web.zip"
    replace_site(original, site, output)
    with ZipFile(output) as archive:
        assert set(archive.namelist()) == {
            "aws_web.py",
            "backend/tool",
            "site/index.html",
            "site/assets/new.js",
        }
        assert archive.read("aws_web.py") == b"original entry point"
        assert archive.read("backend/tool") == b"original executable"
        assert archive.getinfo("backend/tool").external_attr == executable.external_attr
        assert archive.read("site/index.html") == b"new home page"
        assert archive.read("site/assets/new.js") == b"new JS"


@pytest.mark.parametrize(
    ("changed_properties", "url_change", "updated_at", "failure"),
    [
        (("Code",), None, "original", None),
        (("Code",), WEB_URL_DEPENDENCY, "original", None),
        (("Code", "Environment"), WEB_URL_DEPENDENCY, "original", "changes beyond web code"),
        (
            ("Code",),
            {**WEB_URL_DEPENDENCY, "Replacement": "True"},
            "original",
            "changes beyond web code",
        ),
        (
            ("Code",),
            {
                **WEB_URL_DEPENDENCY,
                "Details": [
                    {**WEB_URL_DEPENDENCY["Details"][0], "CausingEntity": "OtherLambda.Arn"}
                ],
            },
            "original",
            "changes beyond web code",
        ),
        (("Code",), WEB_URL_DEPENDENCY, "new", "stack changed during this run"),
    ],
)
def test_executes_web_code_update_when_stack_matches(
    changed_properties: tuple[str, ...],
    url_change: dict | None,
    updated_at: str,
    failure: str | None,
) -> None:
    calls: list[tuple[str, ...]] = []

    def aws(*args: str) -> str:
        calls.append(args)
        if args[1] == "describe-stacks":
            return json.dumps({"StackStatus": "UPDATE_COMPLETE", "LastUpdatedTime": updated_at})
        if args[1] != "describe-change-set":
            return ""
        dependencies = [{"ResourceChange": url_change}] if url_change else []
        return json.dumps(
            {
                "Changes": [
                    *dependencies,
                    {
                        "ResourceChange": {
                            "LogicalResourceId": "Web",
                            "ResourceType": "AWS::Lambda::Function",
                            "Action": "Modify",
                            "Replacement": "False",
                            "Scope": ["Properties"],
                            "Details": [{"Target": {"Name": prop}} for prop in changed_properties],
                        }
                    },
                ]
            }
        )

    stack = {
        "StackId": "existing-stack",
        "Capabilities": ["CAPABILITY_IAM"],
        "LastUpdatedTime": "original",
    }
    old = {"WebKey": "old.zip", "WebVersion": "old-version", "ScheduleState": "ENABLED"}
    if failure is None:
        update_web_stack(aws, stack, old, "new.zip", "new-version")
        assert calls[-3][1] == "describe-stacks"
        assert calls[-2][1] == "execute-change-set"
        assert calls[-1][1:3] == ("wait", "stack-update-complete")
    else:
        with pytest.raises(RuntimeError, match=failure):
            update_web_stack(aws, stack, old, "new.zip", "new-version")
        assert all(call[1] != "execute-change-set" for call in calls)

    create = calls[0]
    assert "--use-previous-template" in create
    assert json.loads(create[create.index("--parameters") + 1]) == [
        {"ParameterKey": "WebKey", "ParameterValue": "new.zip"},
        {"ParameterKey": "WebVersion", "ParameterValue": "new-version"},
        {"ParameterKey": "ScheduleState", "UsePreviousValue": True},
    ]
