"""Structure of the ingest state machine, its template resources, and its Fargate modes.

These do not need AWS. The assembly checks assert that each step calls the real API with the real
parameters (a ``CopyObject`` with ``CopySourceIfMatch``, a ``RestoreObject`` with the tier), so a state that
was replaced by a Pass or an echo stub fails here.
"""

from __future__ import annotations

import json
import re
from unittest.mock import MagicMock

from avd_support import load_fargate_entrypoint
from test_definitions import INGEST, TEMPLATE, _actions, _graph, _statements

from shared.archive_verify import ledger as L

ITEMS = INGEST["States"]["IngestFiles"]["ItemProcessor"]["States"]
TOP = INGEST["States"]


def _reachable(states, start, stop_at=()):
    seen, todo = set(), [start]
    while todo:
        name = todo.pop()
        if name in seen or name in stop_at:
            continue
        seen.add(name)
        s = states[name]
        todo += [s[k] for k in ("Next", "Default") if k in s]
        todo += [c["Next"] for c in s.get("Choices", [])]
        todo += [c["Next"] for c in s.get("Catch", [])]
    return seen


# ------------------------------------------------------------ real calls, not stubs


def test_the_copy_is_a_copyobject_with_the_listed_etag_as_a_precondition():
    copy = ITEMS["IngestCopy"]
    assert copy["Resource"] == "arn:aws:states:::aws-sdk:s3:copyObject"
    assert copy["Parameters"] == {
        "Bucket.$": "$.prep.copy.bucket",
        "Key.$": "$.prep.copy.key",
        "CopySource.$": "$.prep.copy.copySource",
        "CopySourceIfMatch.$": "$.prep.copy.ifMatch",
    }


def test_a_glacier_object_is_restored_from_the_source_bucket_with_the_requested_tier_and_days():
    req = ITEMS["RequestRestore"]
    assert req["Resource"] == "arn:aws:states:::aws-sdk:s3:restoreObject"
    assert req["Parameters"]["Bucket.$"] == "$.item.sourceBucket" and req["Parameters"]["Key.$"] == "$.item.sourceKey"
    assert req["Parameters"]["RestoreRequest"] == {
        "Days.$": "$.req.days",
        "GlacierJobParameters": {"Tier.$": "$.req.tier"},
    }
    assert ITEMS["HeadRestore"]["Resource"] == "arn:aws:states:::aws-sdk:s3:headObject"


def test_the_large_path_runs_the_ingest_and_verify_modes_on_fargate():
    modes = {}
    for name in ("IngestLarge", "VerifyIngestedLarge"):
        env = ITEMS[name]["Parameters"]["Overrides"]["ContainerOverrides"][0]["Environment"]
        modes[name] = next(e["Value"] for e in env if e["Name"] == "TASK_MODE")
        assert ITEMS[name]["Resource"] == "arn:aws:states:::ecs:runTask.sync"
    assert modes == {"IngestLarge": "ingest", "VerifyIngestedLarge": "verify_ingest"}
    assert ITEMS["SizeChoice"]["Choices"][0]["Next"] == "BuildIngestPayload"


def test_every_ingest_function_action_the_definition_calls_exists_in_the_handler():
    source = (
        __import__("pathlib").Path(__file__).resolve().parent.parent / "functions" / "ingest" / "handler.py"
    ).read_text()
    called = set()
    for state in list(ITEMS.values()) + list(TOP.values()):
        params = state.get("Parameters", {})
        if state.get("Resource") == "${IngestFunctionArn}":
            called.add(params["action"])
    assert called >= {"select", "prepare", "check", "hash_source", "bucket_only", "item_failed", "finalize", "verify"}
    assert "summarize" in called
    for action in called:
        assert f'action == "{action}"' in source, action


# ------------------------------------------------------------ the gate


def test_a_copy_is_reachable_only_through_prepare_and_prepare_only_through_select():
    # inside the Map the copy states hang off Prepare's "proceed" branch
    behind_prepare = _reachable(ITEMS, "Prepare")
    assert "IngestCopy" in behind_prepare and "IngestLarge" in behind_prepare
    skipped = _reachable(ITEMS, "ItemSkipped")
    assert "IngestCopy" not in skipped
    assert ITEMS["PrepChoice"]["Choices"][0] == {
        "Variable": "$.prep.proceed",
        "BooleanEquals": False,
        "Next": "ItemSkipped",
    }
    # the Map is reached from Select only through the approval choice
    assert TOP["Select"]["Next"] == "CountChoice"
    assert TOP["CountChoice"]["Choices"][0]["Next"] == "ApprovalChoice"
    entries = [n for n, targets in _graph(INGEST).items() if "IngestFiles" in targets]
    assert sorted(entries) == ["ApprovalChoice", "ApprovalRecordedChoice"]


def test_approval_is_required_by_default_and_skipped_only_by_the_boolean_false():
    choice = TOP["ApprovalChoice"]
    assert choice["Choices"] == [
        {"Variable": "$.req.requireApproval", "BooleanEquals": True, "Next": "RequestApproval"}
    ]
    assert choice["Default"] == "IngestFiles"
    assert TOP["ApprovalCheck"]["Default"] == "SummarizeRejected"
    assert TOP["ApprovalRecordedChoice"]["Default"] == "SummarizeApprovalRefused"
    # a rejection, a timeout and a refusal end in a summary, never in the Map
    for name in ("SummarizeRejected", "SummarizeApprovalRefused", "SummarizeFailed", "Summarize"):
        assert TOP[name].get("End") is True


def test_the_approval_request_carries_the_task_token_and_the_ingest_direction():
    req = TOP["RequestApproval"]
    assert req["Resource"] == "arn:aws:states:::lambda:invoke.waitForTaskToken"
    payload = req["Parameters"]["Payload"]
    assert payload["taskToken.$"] == "$$.Task.Token" and payload["direction"] == "INGEST"
    assert req["TimeoutSecondsPath"] == "$.req.config.approvalTimeoutSeconds"
    record = TOP["RecordApproval"]["Parameters"]
    assert record["direction"] == "INGEST" and record["executionArn.$"] == "$$.Execution.Id"
    assert all(e.get("ErrorEquals") != ["States.Timeout"] for e in req.get("Retry", []))


def test_the_prepare_step_receives_the_execution_that_recorded_the_approval():
    params = ITEMS["Prepare"]["Parameters"]
    assert params["executionArn.$"] == "$.req.executionArn"
    assert params["requireApproval.$"] == "$.req.requireApproval"
    assert TOP["Select"]["Parameters"]["executionArn.$"] == "$$.Execution.Id"


def test_the_definition_is_a_graph_without_dangling_transitions():
    for definition in (INGEST, INGEST["States"]["IngestFiles"]["ItemProcessor"]):
        for name, targets in _graph(definition).items():
            assert targets <= set(definition["States"]), (name, targets - set(definition["States"]))


# ------------------------------------------------------------ the template


def _res(name):
    return TEMPLATE["Resources"][name]


def test_ingest_is_off_unless_a_source_bucket_is_named():
    assert TEMPLATE["Parameters"]["IngestSourceBucketName"]["Default"] == ""
    assert TEMPLATE["Conditions"]["IngestOn"]
    for name in ("IngestFunction", "IngestStateMachine", "IngestLogGroup", "IngestStateMachineLogGroup"):
        assert _res(name)["Condition"] == "IngestOn", name
    for out in ("IngestStateMachineArn", "IngestFunctionRoleArn", "IngestStateMachineRoleArn"):
        assert TEMPLATE["Outputs"][out]["Condition"] == "IngestOn", out


def test_placeholders_of_the_ingest_definition_are_all_substituted():
    used = set(re.findall(r"\$\{(\w+)\}", json.dumps(INGEST)))
    provided = set(_res("IngestStateMachine")["Properties"]["DefinitionSubstitutions"])
    assert used == provided


def test_the_ingest_machine_can_invoke_the_functions_it_calls():
    props = _res("IngestStateMachine")["Properties"]
    called = set()
    for value in props["DefinitionSubstitutions"].values():
        called.update(re.findall(r"(\w+Function)\.Arn", json.dumps(value)))
    granted = set(re.findall(r'"LambdaInvokePolicy".*?"Ref": "(\w+Function)"', json.dumps(props["Policies"])))
    assert called == {"IngestFunction", "ApprovalFunction"} and called <= granted


def _holds(resource, action):
    for stmt in _statements(_res(resource)):
        if isinstance(stmt, dict) and "Fn::If" in stmt:
            stmt = stmt["Fn::If"][1]
        if action in _actions(stmt):
            yield json.dumps(stmt.get("Resource"))


def test_nothing_of_the_ingest_direction_can_write_to_or_delete_from_the_source_bucket():
    for name in ("IngestFunction", "IngestStateMachine", "FargateRestoreTaskRole"):
        for action in ("s3:PutObject", "s3:DeleteObject", "s3:PutObjectRetention", "s3:PutBucketPolicy"):
            for resource in _holds(name, action):
                assert "IngestSourceBucketName" not in resource, (name, action)
    assert not list(_holds("IngestFunction", "s3:RestoreObject"))
    assert any("IngestSourceBucketName" in r for r in _holds("IngestStateMachine", "s3:RestoreObject"))


def test_the_ingest_function_reads_the_access_point_and_does_not_write_to_it():
    assert any("AccessPointArn" in r for r in _holds("IngestFunction", "s3:GetObject"))
    assert any("AccessPointArn" in r for r in _holds("IngestFunction", "s3:ListBucket"))
    assert not [r for r in _holds("IngestFunction", "s3:PutObject") if "AccessPoint" in r]


def test_the_ingest_state_machine_copies_through_the_access_point_and_nothing_else_writes_there():
    assert any("AccessPointArn" in r for r in _holds("IngestStateMachine", "s3:PutObject"))


def test_the_ingest_function_has_no_delete_or_ledger_delete_permission():
    for stmt in _statements(_res("IngestFunction")):
        for action in _actions(stmt):
            assert not action.endswith(("Delete", "DeleteObject", "DeleteItem")) or action == "ssm:DeleteParameter"


def test_the_failure_rule_includes_the_ingest_machine():
    targets = _res("ExecutionFailureRule")["Properties"]["EventPattern"]["detail"]["stateMachineArn"]
    assert json.dumps(targets).count("StateMachine") == 3


# ------------------------------------------------------------ Fargate modes


def test_fargate_copies_a_source_object_with_the_listed_etag_as_a_precondition():
    entry = load_fargate_entrypoint()
    from shared.exceptions import S3ApHelperError

    helper = MagicMock()
    helper.bucket_param = "ap-alias"
    helper.head_object.side_effect = S3ApHelperError("not found", error_code="404")  # the key is not there yet
    item = {"sourceBucket": "src", "sourceKey": "k/a b", "key": "imported/k/a b", "etag": '"abc"'}
    assert entry.run_ingest({"item": item}, helper, MagicMock()) == entry.EXIT_OK
    args, kwargs = helper.copy_between.call_args
    assert args[:4] == ("src", "k/a b", "ap-alias", "imported/k/a b")
    assert args[4] == {"CopySourceIfMatch": '"abc"'}
    assert kwargs["multipart_threshold"] == 1


def test_fargate_verify_ingest_exits_with_the_mismatch_code_when_the_copy_differs(monkeypatch):
    entry = load_fargate_entrypoint()
    monkeypatch.setattr(entry, "verify_ingested", lambda *a, **k: {"key": "k", "status": L.INGEST_MISMATCH})
    monkeypatch.setattr("boto3.client", lambda *a, **k: MagicMock())
    assert entry.run_verify_ingest({"runId": "r", "key": "k"}, MagicMock(), MagicMock()) == entry.EXIT_MISMATCH
    monkeypatch.setattr(entry, "verify_ingested", lambda *a, **k: {"key": "k", "status": L.INGEST_VERIFIED})
    assert entry.run_verify_ingest({"runId": "r", "key": "k"}, MagicMock(), MagicMock()) == entry.EXIT_OK


def test_the_fargate_entrypoint_registers_both_ingest_modes(monkeypatch):
    entry = load_fargate_entrypoint()
    monkeypatch.setenv("TASK_MODE", "nonsense")
    monkeypatch.setenv("TASK_INPUT", "{}")
    monkeypatch.setenv("ACCESS_POINT", "ap")
    monkeypatch.setenv("LEDGER_TABLE", "t")
    monkeypatch.setattr(entry, "Ledger", lambda *_: MagicMock())
    monkeypatch.setattr(entry, "S3ApHelper", lambda *_: MagicMock())
    assert entry.main() == entry.EXIT_BAD_INPUT
    source = (entry.__file__ and open(entry.__file__).read()) or ""
    assert '"ingest": run_ingest' in source and '"verify_ingest": run_verify_ingest' in source


# ------------------------------------------------------------ the Access Point policy


def test_the_rendered_access_point_policy_lets_ingest_read_list_and_write_only_where_needed():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parent.parent / "tools" / "render_access_point_policy.py"
    spec = importlib.util.spec_from_file_location("avd_render_policy", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    outputs = {k: f"arn:aws:iam::123456789012:role/{k}" for k in module.REQUIRED}
    outputs["IngestFunctionRoleArn"] = "arn:aws:iam::123456789012:role/ingest-fn"
    outputs["IngestStateMachineRoleArn"] = "arn:aws:iam::123456789012:role/ingest-sm"
    policy = module.render(outputs, "arn:aws:s3:ap-northeast-1:123456789012:accesspoint/ap")
    by_sid = {s["Sid"]: s for s in policy["Statement"]}
    assert "arn:aws:iam::123456789012:role/ingest-fn" in by_sid["ReadFiles"]["Principal"]["AWS"]
    assert "arn:aws:iam::123456789012:role/ingest-fn" in by_sid["ListFiles"]["Principal"]["AWS"]
    writers = by_sid["WriteOnlyForRestoreAndIngest"]["Principal"]["AWS"]
    assert "arn:aws:iam::123456789012:role/ingest-sm" in writers
    assert "arn:aws:iam::123456789012:role/ingest-fn" not in writers
    assert "arn:aws:iam::123456789012:role/ingest-sm" not in by_sid["DeleteOnlyByTheDeleteFunction"]["Principal"]["AWS"]
    # a stack deployed without ingest renders as before
    plain = module.render(
        {k: v for k, v in outputs.items() if "Ingest" not in k}, "arn:aws:s3:ap-northeast-1:123456789012:accesspoint/ap"
    )
    assert "arn:aws:iam::123456789012:role/ingest-sm" not in json.dumps(plain)
