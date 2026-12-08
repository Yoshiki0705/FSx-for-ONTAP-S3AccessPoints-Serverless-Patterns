"""The "never overwrite" check runs again after the S3 Glacier restore wait, right before the copy.

The Access Point does not support conditional writes ("The following Amazon S3 features are not
supported: ... conditional writes", FSx for ONTAP User Guide, "Access point compatibility"), so the
only guard against overwriting a file that appeared while a restore was pending is a check made
just before the copy. A restore wait lasts hours; a check made before the wait does not cover it.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from avd_support import AP, ARCHIVE, load_fargate_entrypoint, load_handler

from shared.archive_verify import ledger as L

ROOT = Path(__file__).resolve().parent.parent
RESTORE_ASL = json.loads((ROOT / "statemachine" / "restore.asl.json").read_text())
INGEST_ASL = json.loads((ROOT / "statemachine" / "ingest.asl.json").read_text())

restore = load_handler("restore")
ingest = load_handler("ingest")
entry = load_fargate_entrypoint()

SRC = "ingest-source-bucket"
EXEC = "arn:aws:states:ap-northeast-1:123456789012:execution:stack-ingest:run1"
APPROVER = "arn:aws:iam::123456789012:user/approver"

# States that write to the Access Point (or, for the oversize path, record that nothing is written).
RESTORE_COPY_STATES = {"RestoreCopy", "BuildRestorePayload"}
INGEST_COPY_STATES = {"IngestCopy", "BuildIngestPayload", "HashSource"}


def _processor(definition: dict, map_name: str) -> dict:
    return definition["States"][map_name]["ItemProcessor"]["States"]


def _edges(state: dict) -> set[str]:
    out = {c["Next"] for c in state.get("Choices", [])}
    for key in ("Next", "Default"):
        if key in state:
            out.add(state[key])
    return out


def _reaches_without(states: dict, start: str, targets: set[str], through: str) -> bool:
    """True when a path from ``start`` reaches a target without entering the state named ``through``.

    Catch edges are not followed: they lead to the item-failed path, which never copies.
    """
    seen, stack = set(), [start]
    while stack:
        name = stack.pop()
        if name in seen or name == through:
            continue
        seen.add(name)
        if name in targets:
            return True
        stack.extend(_edges(states[name]))
    return False


# ---- the definitions ---------------------------------------------------------------------------


def test_restore_waits_end_in_a_recheck_before_any_copy():
    states = _processor(RESTORE_ASL, "RestoreFiles")
    assert not _reaches_without(states, "WaitRestore", RESTORE_COPY_STATES, through="RecheckExists")
    recheck = states["RecheckExists"]
    assert recheck["Type"] == "Task" and recheck["Parameters"]["action"] == "recheck"
    assert recheck["Retry"] and recheck["Catch"]
    choice = states[recheck["Next"]]
    assert {"Variable": "$.recheck.exists", "BooleanEquals": True, "Next": "ItemExists"} in choice["Choices"]


def test_ingest_waits_end_in_a_recheck_before_any_copy():
    states = _processor(INGEST_ASL, "IngestFiles")
    assert not _reaches_without(states, "WaitRestore", INGEST_COPY_STATES, through="RecheckPrepare")
    recheck = states["RecheckPrepare"]
    assert recheck["Type"] == "Task" and recheck["Parameters"]["action"] == "recheck"
    assert recheck["Parameters"]["executionArn.$"] == "$.req.executionArn"
    assert recheck["Retry"] and recheck["Catch"]
    choice = states[recheck["Next"]]
    assert any(c["Variable"] == "$.recheck.proceed" and c["BooleanEquals"] is False for c in choice["Choices"])


def test_a_restore_that_needs_no_wait_is_not_rechecked_twice():
    """No wait, no gap: the check made by Prepare is seconds old."""
    states = _processor(RESTORE_ASL, "RestoreFiles")
    assert states["NeedsRestoreChoice"]["Default"] == "OversizeChoice"


def test_the_fargate_payload_tells_the_task_whether_an_overwrite_was_allowed():
    states = _processor(RESTORE_ASL, "RestoreFiles")
    assert states["BuildRestorePayload"]["Parameters"]["allowOverwrite.$"] == "$.prep.overwrite"
    assert states["Prepare"]["Parameters"]["action"] == "prepare"


# ---- restore: the function ---------------------------------------------------------------------


def _restore_item(**extra):
    return {
        "key": "docs/a.txt",
        "size": 5,
        "storageClass": "GLACIER",
        "archiveBucket": ARCHIVE,
        "archiveKey": "data/r1/docs/a.txt",
        **extra,
    }


def test_restore_recheck_finds_a_file_created_during_the_wait(aws, lambda_context):
    prepared = restore.handler({"action": "prepare", "runId": "r1", "item": _restore_item()}, lambda_context)
    assert prepared["exists"] is False
    aws.put_object(Bucket=AP, Key="docs/a.txt", Body=b"made while waiting")  # the wait is hours long
    again = restore.handler({"action": "recheck", "runId": "r1", "item": _restore_item()}, lambda_context)
    assert again == {"exists": True, "overwrite": False}


def test_restore_recheck_says_nothing_exists_when_nothing_does(aws, lambda_context):
    out = restore.handler({"action": "recheck", "runId": "r1", "item": _restore_item()}, lambda_context)
    assert out == {"exists": False, "overwrite": False}


def test_restore_recheck_keeps_the_retry_of_a_mismatched_copy_working(aws, ledger, lambda_context):
    """retryMismatched replaces the copy that failed verification; that is the one allowed overwrite."""
    ledger.put("r1", "docs/a.txt", L.RESTORE_MISMATCH, size=5)
    aws.put_object(Bucket=AP, Key="docs/a.txt", Body=b"wrong")
    out = restore.handler({"action": "recheck", "runId": "r1", "item": _restore_item(overwrite=True)}, lambda_context)
    assert out == {"exists": False, "overwrite": True}


def test_a_flag_in_the_item_list_alone_does_not_allow_an_overwrite(aws, ledger, lambda_context):
    ledger.put("r1", "docs/a.txt", L.DELETED, size=5)  # not RESTORE_MISMATCH in the ledger
    aws.put_object(Bucket=AP, Key="docs/a.txt", Body=b"someone's file")
    out = restore.handler({"action": "recheck", "runId": "r1", "item": _restore_item(overwrite=True)}, lambda_context)
    assert out == {"exists": True, "overwrite": False}


# ---- ingest: the function ----------------------------------------------------------------------


def _ingest_item(aws, approved_at=None, exec_arn=EXEC):
    aws.create_bucket(Bucket=SRC, CreateBucketConfiguration={"LocationConstraint": "ap-northeast-1"})
    aws.put_object(Bucket=SRC, Key="in/a.txt", Body=b"abc")
    return {
        "key": "in/a.txt",
        "sourceBucket": SRC,
        "sourceKey": "in/a.txt",
        "etag": "e",
        "size": 3,
        "needsRestore": True,
        "oversize": False,
        "hasChecksum": True,
    }


def _ledger_ingest(ledger, approved_at=None, exec_arn=EXEC):
    ledger.put(
        "run1",
        "in/a.txt",
        L.INGEST_APPROVED,
        direction=L.DIRECTION_INGEST,
        size=3,
        etag="e",
        approvedBy=APPROVER,
        approvedAt=approved_at or L.now_iso(),
        approvalExecutionArn=exec_arn,
    )


@pytest.fixture
def source_env(monkeypatch):
    monkeypatch.setenv("INGEST_SOURCE_BUCKET", SRC)


def _ingest_event(item, action):
    return {"action": action, "runId": "run1", "item": item, "executionArn": EXEC, "requireApproval": True}


def test_ingest_recheck_finds_a_file_created_during_the_wait(aws, ledger, source_env, lambda_context):
    item = _ingest_item(aws)
    _ledger_ingest(ledger)
    assert ingest.handler(_ingest_event(item, "prepare"), lambda_context)["proceed"] is True
    aws.put_object(Bucket=AP, Key="in/a.txt", Body=b"made while waiting")
    again = ingest.handler(_ingest_event(item, "recheck"), lambda_context)
    assert again == {"proceed": False, "outcome": "EXISTS"}
    assert ledger.get("run1", "in/a.txt")["status"] == L.EXISTS


def test_ingest_recheck_refuses_when_the_approval_expired_during_the_wait(aws, ledger, source_env, lambda_context):
    item = _ingest_item(aws)
    old = (datetime.now(timezone.utc) - timedelta(hours=30)).isoformat()  # ApprovalValidityHours is 24
    _ledger_ingest(ledger, approved_at=old)
    out = ingest.handler(_ingest_event(item, "recheck"), lambda_context)
    assert out["proceed"] is False and out["outcome"] == "NOT_APPROVED"
    assert out["reason"] == "APPROVAL_EXPIRED"
    row = ledger.get("run1", "in/a.txt")
    assert row["status"] == L.INGEST_APPROVED and row["notCopiedReason"] == "APPROVAL_EXPIRED"
    summary = ingest.summarize_items(ledger.query_run("run1"))
    assert summary["notCopied"] == ["in/a.txt"] and summary["approvalExpired"] == ["in/a.txt"]


def test_ingest_refusal_reasons_tell_a_lapsed_approval_from_the_other_causes():
    from shared.archive_verify import ledger as LL

    ok = {"status": LL.INGEST_APPROVED, "direction": LL.DIRECTION_INGEST, "approvalExecutionArn": "e", "approvedAt": ""}
    now = datetime(2026, 1, 3, tzinfo=timezone.utc)
    fresh = {**ok, "approvedAt": (now - timedelta(hours=1)).isoformat()}
    assert ingest.approval_refusal(fresh, "e", 24, now) is None
    assert ingest.approval_refusal({**fresh, "approvedAt": (now - timedelta(hours=25)).isoformat()}, "e", 24, now) == (
        "APPROVAL_EXPIRED"
    )
    assert (
        ingest.approval_refusal({**fresh, "approvedAt": (now - timedelta(hours=25)).isoformat()}, "e", 48, now) is None
    )
    assert ingest.approval_refusal({**fresh, "status": LL.INGEST_LISTED}, "e", 24, now) == "NOT_APPROVED_STATUS"
    assert ingest.approval_refusal(fresh, "other", 24, now) == "APPROVED_BY_ANOTHER_EXECUTION"
    assert ingest.approval_refusal({**fresh, "approvedAt": "garbage"}, "e", 24, now) == "APPROVAL_TIME_UNREADABLE"


def test_ingest_recheck_lets_an_untouched_item_through(aws, ledger, source_env, lambda_context):
    item = _ingest_item(aws)
    _ledger_ingest(ledger)
    assert ingest.handler(_ingest_event(item, "recheck"), lambda_context)["proceed"] is True


# ---- the Fargate task checks again when it starts ---------------------------------------------


class _Helper:
    bucket_param = "ap"

    def __init__(self, exists: bool):
        self._exists = exists
        self.copied = False

    def head_object(self, key):
        if not self._exists:
            from shared.exceptions import S3ApHelperError

            raise S3ApHelperError("not found", error_code="404")
        return {"ETag": '"x"', "ContentLength": 1}

    def copy_between(self, *args, **kwargs):
        self.copied = True


def test_the_restore_task_does_not_overwrite_a_file_that_appeared_before_it_started():
    helper = _Helper(exists=True)
    task = {"copy": {"copySource": "b/k", "key": "docs/a.txt"}, "allowOverwrite": False}
    assert entry.run_restore(task, helper, ledger=None) == entry.EXIT_EXISTS
    assert helper.copied is False


def test_the_restore_task_may_replace_a_copy_that_failed_verification():
    helper = _Helper(exists=True)
    task = {"copy": {"copySource": "b/k", "key": "docs/a.txt"}, "allowOverwrite": True}
    assert entry.run_restore(task, helper, ledger=None) == entry.EXIT_OK
    assert helper.copied is True


def test_the_restore_task_copies_when_the_target_is_absent():
    helper = _Helper(exists=False)
    task = {"copy": {"copySource": "b/k", "key": "docs/a.txt"}, "allowOverwrite": False}
    assert entry.run_restore(task, helper, ledger=None) == entry.EXIT_OK
    assert helper.copied is True


def test_the_ingest_task_never_overwrites():
    helper = _Helper(exists=True)
    task = {"item": {"key": "in/a.txt", "sourceBucket": "s", "sourceKey": "in/a.txt", "etag": "e"}}
    assert entry.run_ingest(task, helper, ledger=None) == entry.EXIT_EXISTS
    assert helper.copied is False


def test_a_task_that_cannot_tell_whether_the_target_exists_does_not_copy():
    from shared.exceptions import S3ApHelperError

    class Broken(_Helper):
        def head_object(self, key):
            raise S3ApHelperError("denied", error_code="AccessDenied")

    helper = Broken(exists=False)
    task = {"copy": {"copySource": "b/k", "key": "k"}, "allowOverwrite": False}
    with pytest.raises(S3ApHelperError):
        entry.run_restore(task, helper, ledger=None)
    assert helper.copied is False
