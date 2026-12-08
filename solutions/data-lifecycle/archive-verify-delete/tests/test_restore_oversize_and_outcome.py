"""A file above the Access Point upload limit is restored to the bucket only, and the restore
outcome reports every item that did not end up on the Access Point.

The Access Point accepts uploads up to 50 GiB, so copying a larger restored file to it fails
at the end of the multipart upload (EntityTooLarge). The restore therefore requests the S3 Glacier
restore, skips the copy, records ``RESTORED_IN_BUCKET`` and leaves the download to the operator.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from avd_support import AP, ARCHIVE, load_handler

from shared.archive_verify import ledger as L
from shared.archive_verify.plan import ACCESS_POINT_UPLOAD_LIMIT_BYTES

restore = load_handler("restore")
ASL = json.loads((Path(__file__).resolve().parent.parent / "statemachine" / "restore.asl.json").read_text())
STATES = ASL["States"]["RestoreFiles"]["ItemProcessor"]["States"]
BIG = ACCESS_POINT_UPLOAD_LIMIT_BYTES + 1


def _put(ledger, key, status=L.DELETED, size=10, **over):
    ledger.put(
        "r1",
        key,
        status,
        size=size,
        isLarge=size > 5 * 1024**3,
        storageClass="DEEP_ARCHIVE",
        archiveBucket=ARCHIVE,
        archiveKey=f"data/{key}",
        **over,
    )


def _item(key, size):
    return {
        "key": key,
        "size": size,
        "storageClass": "DEEP_ARCHIVE",
        "archiveBucket": ARCHIVE,
        "archiveKey": f"data/{key}",
    }


def _call(ctx, action, **args):
    return restore.handler({"action": action, "runId": "r1", "restoreRunId": "rr1", **args}, ctx)


def test_prepare_flags_a_file_above_the_upload_limit(aws, ledger, lambda_context):
    assert _call(lambda_context, "prepare", item=_item("big", BIG))["oversize"] is True
    assert _call(lambda_context, "prepare", item=_item("ok", ACCESS_POINT_UPLOAD_LIMIT_BYTES))["oversize"] is False


def test_bucket_only_records_the_new_status_and_the_bucket_key(aws, ledger, lambda_context):
    _put(ledger, "big", size=BIG)
    out = _call(lambda_context, "bucket_only", key="big")
    assert out["status"] == L.RESTORED_IN_BUCKET
    assert (out["bucket"], out["archiveKey"]) == (ARCHIVE, "data/big")
    item = ledger.get("r1", "big")
    assert item["status"] == L.RESTORED_IN_BUCKET and item["restoreRunId"] == "rr1"
    assert "50 GiB" in item["restoreNote"]


def test_bucket_only_does_not_touch_a_file_in_another_status(aws, ledger, lambda_context):
    _put(ledger, "big", status=L.RESTORE_VERIFIED, size=BIG)
    _call(lambda_context, "bucket_only", key="big")
    assert ledger.get("r1", "big")["status"] == L.RESTORE_VERIFIED


def test_a_file_left_in_the_bucket_is_selected_again_by_a_later_restore(aws, ledger):
    aws.put_object(Bucket=ARCHIVE, Key="data/big", Body=b"x")
    _put(ledger, "big", status=L.RESTORED_IN_BUCKET, size=BIG)
    [i] = restore.select_items(ledger, {"runId": "r1", "prefix": "", "keys": [], "retryMismatched": False})
    assert i["key"] == "big"


def test_the_state_machine_skips_the_copy_for_an_oversize_file():
    """Both ways to the copy (restore wait, and a file that needs no restore) pass the size check."""
    assert STATES["OversizeChoice"]["Choices"][0]["Variable"] == "$.prep.oversize"
    assert STATES["OversizeChoice"]["Choices"][0]["Next"] == "RecordInBucket"
    assert STATES["OversizeChoice"]["Default"] == "SizeChoiceR"
    assert STATES["NeedsRestoreChoice"]["Default"] == "OversizeChoice"
    # After the restore wait the "does the file exist now" check runs first (tests/test_recheck_before_copy.py),
    # then the same size check.
    assert STATES["RestoreStateChoice"]["Choices"][0]["Next"] == "RecheckExists"
    assert STATES["RecheckChoice"]["Default"] == "OversizeChoice"
    assert STATES["RecordInBucket"]["Parameters"]["action"] == "bucket_only"
    assert STATES["RecordInBucket"]["Next"] == "ItemInBucket"
    assert STATES["ItemInBucket"]["Parameters"]["outcome"] == "RESTORED_IN_BUCKET"
    # The restore request itself is still made for such a file.
    assert STATES["NeedsRestoreChoice"]["Choices"][0]["Next"] == "InitCheck"


def test_the_state_machine_records_a_failed_or_timed_out_item_in_the_ledger():
    for name, outcome in (("ItemFailed", "FAILED"), ("ItemTimedOut", "RESTORE_TIMEOUT")):
        state = STATES[name]
        assert state["Type"] == "Task" and state["Parameters"]["action"] == "item_failed"
        assert state["Parameters"]["outcome"] == outcome
        assert state["Catch"], "a failed ledger write must not lose the item's result"


def _reapply(ctx):
    return _call(ctx, "reapply")


def test_a_normal_restore_still_completes(aws, ledger, lambda_context):
    _put(ledger, "a", status=L.RESTORE_VERIFIED, restoreRunId="rr1")
    out = _reapply(lambda_context)
    assert out["outcome"] == "COMPLETED" and out["files"] == 1
    assert out["failed"] == [] and out["restoredInBucketOnly"] == []


def test_a_failed_item_makes_the_outcome_completed_with_errors(aws, ledger, lambda_context):
    _put(ledger, "a", status=L.RESTORE_VERIFIED, restoreRunId="rr1")
    _put(ledger, "big", size=BIG)
    _call(lambda_context, "item_failed", key="big", outcome="FAILED", error='{"Error":"EntityTooLarge"}')
    out = _reapply(lambda_context)
    assert out["outcome"] == "COMPLETED_WITH_ERRORS"
    assert [(f["key"], f["outcome"]) for f in out["failed"]] == [("big", "FAILED")]
    assert "EntityTooLarge" in out["failed"][0]["error"]
    assert ledger.get("r1", "big")["status"] == L.DELETED  # the ledger status is not changed


def test_a_timed_out_item_makes_the_outcome_completed_with_errors(aws, ledger, lambda_context):
    _put(ledger, "slow")
    _call(lambda_context, "item_failed", key="slow", outcome="RESTORE_TIMEOUT")
    out = _reapply(lambda_context)
    assert out["outcome"] == "COMPLETED_WITH_ERRORS"
    assert out["failed"][0]["outcome"] == "RESTORE_TIMEOUT"


def test_a_failure_of_an_earlier_restore_is_not_reported_again(aws, ledger, lambda_context):
    _put(ledger, "a", status=L.RESTORE_VERIFIED, restoreRunId="rr2", restoreOutcome="FAILED", restoreError="old")
    ledger_item = ledger.get("r1", "a")
    assert ledger_item["restoreRunId"] == "rr2"
    assert _reapply(lambda_context)["outcome"] == "COMPLETED"


def test_a_file_left_in_the_bucket_is_listed_and_not_counted_as_restored(aws, ledger, lambda_context):
    _put(ledger, "big", size=BIG)
    _call(lambda_context, "bucket_only", key="big")
    out = _reapply(lambda_context)
    assert out["outcome"] == "COMPLETED_WITH_ERRORS" and out["files"] == 0
    assert out["restoredInBucketOnly"] == [
        {"key": "big", "bucket": ARCHIVE, "archiveKey": "data/big", "s3Uri": f"s3://{ARCHIVE}/data/big"}
    ]
    script = aws.get_object(Bucket=ARCHIVE, Key="manifests/r1-reapply.sh")["Body"].read().decode()
    assert "big" not in script


def test_a_file_that_already_exists_is_recorded_in_the_ledger_with_the_reason(aws, ledger, lambda_context):
    _put(ledger, "a")
    out = _call(lambda_context, "item_exists", key="a")
    assert out == {"key": "a", "outcome": "EXISTS"}
    item = ledger.get("r1", "a")
    assert item["status"] == L.DELETED  # not changed
    assert item["restoreOutcome"] == "EXISTS" and item["restoreRunId"] == "rr1"
    assert "already had a file" in item["restoreNote"]
    # An existing file is not a failure of the run.
    assert _reapply(lambda_context)["outcome"] == "COMPLETED"


def test_the_state_machine_records_an_existing_file_before_it_ends_the_item():
    for name in ("ItemExists",):
        state = STATES[name]
        assert state["Type"] == "Task" and state["Parameters"]["action"] == "item_exists"
        assert state["Catch"] and state["Next"] == "ItemExistsResult"
    assert STATES["ItemExistsResult"]["Parameters"]["outcome"] == "EXISTS"


def test_a_restore_run_writes_its_result_file_with_the_execution_output(aws, ledger, lambda_context):
    _put(ledger, "a", status=L.RESTORE_VERIFIED, restoreRunId="rr1")
    _put(ledger, "big", size=BIG)
    _call(lambda_context, "item_failed", key="big", outcome="FAILED", error='{"Error":"EntityTooLarge"}')
    out = _reapply(lambda_context)
    assert out["resultKey"] == "manifests/r1-restore-rr1-result.json"
    body = aws.get_object(Bucket=ARCHIVE, Key=out["resultKey"])["Body"].read()
    assert json.loads(body) == out
