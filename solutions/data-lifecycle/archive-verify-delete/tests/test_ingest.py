"""The ingest direction: objects of a general purpose bucket copied to the Access Point.

moto stands in for AWS; a regular bucket plays the Access Point (see conftest.py). The pieces the state
machine chains together (select, approve, prepare, copy, finalize, verify, summarize) are called in the
order the definition runs them, so a break between two of them shows up here.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest
from avd_support import AP, ARCHIVE, load_handler

from shared.archive_verify import ledger as L
from shared.archive_verify.ingest import (
    compare_ingested,
    source_checksum,
    validate_ingest_input,
)
from shared.archive_verify.reapply import attrs_from_s3_metadata, reapply_script
from shared.archive_verify.runtime import RuntimeConfig
from shared.exceptions import InvalidInput

ingest = load_handler("ingest")
approval = load_handler("approval")
delete = load_handler("delete")
restore = load_handler("restore")

SRC = "ingest-source-bucket"
STARTER = "arn:aws:iam::123456789012:user/starter"
APPROVER = "arn:aws:iam::123456789012:user/approver"
EXEC = "arn:aws:states:ap-northeast-1:123456789012:execution:stack-ingest:run1"


@pytest.fixture(autouse=True)
def source_env(monkeypatch):
    monkeypatch.setenv("INGEST_SOURCE_BUCKET", SRC)


@pytest.fixture
def src(aws):
    aws.create_bucket(Bucket=SRC, CreateBucketConfiguration={"LocationConstraint": "ap-northeast-1"})
    return aws


def _cfg():
    return RuntimeConfig.from_env()


def _input(**over):
    return {"runId": "run1", "sourceBucket": SRC, "prefix": "in/", "requestedBy": STARTER, **over}


def _select(aws, **over):
    event = {"input": _input(**over), "executionArn": EXEC}
    return ingest.select(_cfg(), event)


def _approve(ledger, req, approver=APPROVER):
    return approval.approve(
        _cfg(),
        {
            "runId": req["runId"],
            "direction": "INGEST",
            "approval": {"approved": True, "approver": approver},
            "requestedBy": req["requestedBy"],
            "bucket": req["bucket"],
            "itemsKey": req["itemsKey"],
            "manifestKey": req["manifestKey"],
            "executionArn": EXEC,
        },
        ledger=ledger,
    )


# ------------------------------------------------------------------ input


def _validate(**over):
    return validate_ingest_input(
        _input(**over), allowed_bucket=SRC, archive_bucket=ARCHIVE, require_separate_approver=True
    )


def test_require_approval_defaults_to_true_and_the_other_defaults_are_the_restore_ones():
    req = _validate()
    assert req["requireApproval"] is True
    assert (req["tier"], req["days"], req["maxFiles"], req["targetPrefix"]) == ("Bulk", 7, 100, "")


@pytest.mark.parametrize("value", ["false", "False", 0, 1, "", None, [], {}])
def test_require_approval_must_be_a_json_boolean(value):
    with pytest.raises(InvalidInput):
        _validate(requireApproval=value)


def test_without_approval_no_requester_is_needed_with_approval_one_is():
    assert _validate(requireApproval=False, requestedBy="")["requireApproval"] is False
    with pytest.raises(InvalidInput):
        _validate(requestedBy="")


@pytest.mark.parametrize(
    "over",
    [
        {"sourceBucket": "another-bucket"},
        {"sourceBucket": ARCHIVE},
        {"prefix": "", "keys": []},
        {"keys": ["a"]},  # both prefix and keys
        {"tier": "Fast"},
        {"days": 0},
        {"days": True},
        {"maxFiles": 0},
        {"maxFiles": 10_000},
        {"targetPrefix": "../x"},
        {"targetPrefix": "/abs"},
        {"runId": "bad id"},
    ],
)
def test_bad_input_is_refused(over):
    with pytest.raises(InvalidInput):
        _validate(**over)


def test_ingest_is_refused_when_the_stack_has_no_source_bucket():
    with pytest.raises(InvalidInput):
        validate_ingest_input(_input(), allowed_bucket="", archive_bucket=ARCHIVE, require_separate_approver=True)


def test_the_target_prefix_gets_one_trailing_slash():
    assert _validate(targetPrefix="imported")["targetPrefix"] == "imported/"
    assert _validate(targetPrefix="imported//")["targetPrefix"] == "imported/"


# ------------------------------------------------------------------ selection


def test_selection_reads_the_source_bucket_not_the_ledger(src, ledger):
    src.put_object(Bucket=SRC, Key="in/a.txt", Body=b"aaa")
    src.put_object(Bucket=SRC, Key="in/sub/b.txt", Body=b"bbbb")
    src.put_object(Bucket=SRC, Key="out/c.txt", Body=b"c")
    src.put_object(Bucket=SRC, Key="in/folder/", Body=b"")
    # an archived item in another run must neither be listed nor touched
    ledger.put("old-run", "in/a.txt", L.DELETED, size=3, archiveBucket=ARCHIVE, archiveKey="data/old-run/in/a.txt")
    req = _select(src, targetPrefix="imported")
    assert req["count"] == 2 and req["totalBytes"] == 7
    assert req["exclusions"]["folderMarkers"] == 1
    items = ledger.query_run("run1")
    assert sorted(i["key"] for i in items) == ["imported/in/a.txt", "imported/in/sub/b.txt"]
    for i in items:
        assert i["direction"] == L.DIRECTION_INGEST and i["status"] == L.INGEST_LISTED
        assert i["sourceBucket"] == SRC and i["sourceKey"] == i["key"].removeprefix("imported/")
    assert ledger.get("old-run", "in/a.txt")["status"] == L.DELETED


def test_selection_by_keys_and_a_missing_key_is_counted(src, ledger):
    src.put_object(Bucket=SRC, Key="x/one", Body=b"1")
    req = _select(src, prefix=None, keys=["x/one", "x/missing", "../evil"])
    assert req["count"] == 1
    assert req["exclusions"]["notFound"] == 1 and req["exclusions"]["unsafeKeys"] == 1


def test_selection_stops_at_max_files_and_says_so(src):
    for n in range(5):
        src.put_object(Bucket=SRC, Key=f"in/{n}", Body=b"x")
    req = _select(src, maxFiles=2)
    assert req["count"] == 2 and req["exclusions"]["truncatedAtMaxFiles"] == 3


def test_a_used_run_id_is_refused(src, ledger):
    src.put_object(Bucket=SRC, Key="in/a", Body=b"x")
    _select(src)
    with pytest.raises(InvalidInput):
        _select(src)


def test_the_manifest_and_the_item_list_are_written(src, ledger):
    src.put_object(Bucket=SRC, Key="in/a", Body=b"x")
    req = _select(src)
    manifest = json.loads(src.get_object(Bucket=ARCHIVE, Key=req["manifestKey"])["Body"].read())
    items = json.loads(src.get_object(Bucket=ARCHIVE, Key=req["itemsKey"])["Body"].read())
    assert manifest["direction"] == "INGEST" and manifest["files"][0]["sourceKey"] == "in/a"
    assert items[0]["key"] == "in/a" and items[0]["needsRestore"] is False and items[0]["hasChecksum"] is False


def test_glacier_objects_are_marked_for_restore_and_oversize_is_detected(src, ledger):
    src.put_object(Bucket=SRC, Key="in/g", Body=b"g", StorageClass="GLACIER")
    src.put_object(Bucket=SRC, Key="in/s", Body=b"s")
    req = _select(src)
    items = {i["key"]: i for i in json.loads(src.get_object(Bucket=ARCHIVE, Key=req["itemsKey"])["Body"].read())}
    assert items["in/g"]["needsRestore"] is True and items["in/s"]["needsRestore"] is False
    assert all(i["oversize"] is False for i in items.values())


# ------------------------------------------------------------------ checksums


def test_a_whole_object_s3_checksum_is_recorded_as_the_expected_digest(src, ledger):
    body = b"hello checksum"
    src.put_object(Bucket=SRC, Key="in/c", Body=body, ChecksumAlgorithm="SHA256")
    _select(src)
    item = ledger.get("run1", "in/c")
    assert item["srcChecksumType"] == "S3_SHA256"
    assert item["sha256"] == hashlib.sha256(body).hexdigest()


def test_source_checksum_ignores_a_composite_sha256_and_prefers_crc64nvme():
    assert source_checksum({"ChecksumSHA256": "abc=-3", "ChecksumType": "COMPOSITE"}) == {}
    assert source_checksum({"ChecksumSHA256": "!!not base64!!"}) == {}
    both = {"ChecksumCRC64NVME": "AAAAAAAAAAA=", "ChecksumSHA256": "x"}
    assert source_checksum(both) == {"crc64nvme": "AAAAAAAAAAA=", "srcChecksumType": "S3_CRC64NVME"}


def test_posix_metadata_of_the_source_becomes_attributes(src, ledger):
    src.put_object(
        Bucket=SRC,
        Key="in/p",
        Body=b"p",
        Metadata={
            "file-owner": "1234",
            "file-group": "5678",
            "file-permissions": "0104640",  # regular file, setuid, 640
            "file-mtime": "1577934245000000000ns",
        },
    )
    _select(src)
    assert ledger.get("run1", "in/p")["attrs"] == {
        "uid": 1234,
        "gid": 5678,
        "mode": "640",
        "mtime": "2020-01-02T03:04:05+00:00",
    }


def test_metadata_values_that_do_not_parse_are_dropped():
    assert attrs_from_s3_metadata({"file-owner": "root", "file-permissions": "rw-r--r--", "file-mtime": "x"}) == {}
    assert attrs_from_s3_metadata(None) == {}
    assert attrs_from_s3_metadata({"file-mtime": "1577934245000"})["mtime"] == "2020-01-02T03:04:05+00:00"


def test_reapply_script_for_ingest_uses_the_ledger_attributes_and_names_the_direction():
    script = reapply_script(
        "run1",
        [{"key": "in/p", "attrs": {"uid": 1234, "gid": 5678, "mode": "640", "mtime": "2020-01-02T03:04:05+00:00"}}],
        subject="ingest",
    )
    assert "after ingest" in script
    assert 'chown 1234:5678 -- "$MOUNT_ROOT"/in/p' in script
    assert 'chmod 640 -- "$MOUNT_ROOT"/in/p' in script
    assert "touch -d 2020-01-02T03:04:05+00:00" in script


# ------------------------------------------------------------------ approval and the copy plan


def _item(req, key="in/a"):
    items = json.loads(boto_get(req["bucket"], req["itemsKey"]))
    return next(i for i in items if i["key"] == key)


def boto_get(bucket, key):
    import boto3

    return boto3.client("s3").get_object(Bucket=bucket, Key=key)["Body"].read()


def _prepare(ledger, req, item, **over):
    event = {
        "runId": req["runId"],
        "item": item,
        "executionArn": EXEC,
        "requireApproval": req["requireApproval"],
        **over,
    }
    return ingest.prepare(_cfg(), event, ledger)


def test_with_approval_nothing_is_copied_before_the_approval_is_recorded(src, ledger):
    src.put_object(Bucket=SRC, Key="in/a", Body=b"a")
    req = _select(src)
    out = _prepare(ledger, req, _item(req))
    assert out == {
        "proceed": False,
        "outcome": "NOT_APPROVED",
        "status": L.INGEST_LISTED,
        "reason": "NOT_APPROVED_STATUS",
    }
    assert _approve(ledger, req)["approved"] is True
    plan = _prepare(ledger, req, _item(req))
    assert plan["proceed"] is True
    assert plan["copy"]["bucket"] == AP and plan["copy"]["key"] == "in/a"
    assert plan["copy"]["copySource"] == f"{SRC}/in/a" and plan["copy"]["ifMatch"]
    assert ledger.get("run1", "in/a")["status"] == L.INGEST_APPROVED


def test_the_starter_cannot_approve_the_ingest_of_their_own_run(src, ledger):
    src.put_object(Bucket=SRC, Key="in/a", Body=b"a")
    req = _select(src)
    assert _approve(ledger, req, approver=STARTER) == {"approved": False, "reason": "SELF_APPROVAL"}
    assert ledger.get("run1", "in/a")["status"] == L.INGEST_LISTED
    assert _prepare(ledger, req, _item(req))["proceed"] is False


def test_an_approval_of_another_execution_or_past_the_window_does_not_count(src, ledger):
    src.put_object(Bucket=SRC, Key="in/a", Body=b"a")
    req = _select(src)
    _approve(ledger, req)
    other = _prepare(ledger, req, _item(req), executionArn="arn:other")
    assert (other["outcome"], other["reason"]) == ("NOT_APPROVED", "APPROVED_BY_ANOTHER_EXECUTION")
    old = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
    ledger.update("run1", "in/a", L.INGEST_APPROVED, approvedAt=old)
    late = _prepare(ledger, req, _item(req))
    assert (late["outcome"], late["reason"]) == ("NOT_APPROVED", "APPROVAL_EXPIRED")


def test_without_approval_the_listed_item_goes_straight_to_the_copy_plan(src, ledger):
    src.put_object(Bucket=SRC, Key="in/a", Body=b"a")
    req = _select(src, requireApproval=False, requestedBy="")
    assert req["requireApproval"] is False
    assert _prepare(ledger, req, _item(req))["proceed"] is True


def test_an_existing_key_on_the_access_point_is_recorded_as_exists_and_not_overwritten(src, ledger):
    src.put_object(Bucket=SRC, Key="in/a", Body=b"new content")
    src.put_object(Bucket=AP, Key="in/a", Body=b"already here")
    req = _select(src, requireApproval=False)
    assert _prepare(ledger, req, _item(req)) == {"proceed": False, "outcome": "EXISTS"}
    assert ledger.get("run1", "in/a")["status"] == L.EXISTS
    assert src.get_object(Bucket=AP, Key="in/a")["Body"].read() == b"already here"


def test_an_oversize_object_is_recorded_in_bucket_and_not_copied(src, ledger):
    src.put_object(Bucket=SRC, Key="in/big", Body=b"x")
    req = _select(src, requireApproval=False)
    out = ingest.handler({"action": "bucket_only", "runId": "run1", "key": "in/big"}, None)
    assert out["status"] == L.RESTORED_IN_BUCKET and out["s3Uri"] == f"s3://{SRC}/in/big"
    item = ledger.get("run1", "in/big")
    assert item["status"] == L.RESTORED_IN_BUCKET and "50 GiB" in item["restoreNote"]
    assert req["count"] == 1


# ------------------------------------------------------------------ the whole chain


def _run_chain(src, ledger, key, body, *, tamper=None, **select_over):
    """select -> (approve) -> prepare -> copy -> finalize -> verify, as the state machine runs them."""
    req = _select(src, **select_over)
    if req["requireApproval"]:
        assert _approve(ledger, req)["approved"] is True
    item = _item(req, key)
    plan = _prepare(ledger, req, item)
    assert plan["proceed"], plan
    if plan["needsHash"]:
        assert ingest.handler({"action": "hash_source", "runId": "run1", "key": key}, None)["computed"] is True
    copy = plan["copy"]
    src.copy_object(
        Bucket=copy["bucket"], Key=copy["key"], CopySource=copy["copySource"], CopySourceIfMatch=copy["ifMatch"]
    )
    if tamper is not None:
        src.put_object(Bucket=AP, Key=key, Body=tamper)
    ingest.handler({"action": "finalize", "runId": "run1", "key": key}, None)
    return req, ingest.handler({"action": "verify", "runId": "run1", "key": key}, None)


def test_copy_and_verify_with_the_s3_checksum_of_the_source(src, ledger):
    body = b"x" * 1024
    src.put_object(Bucket=SRC, Key="in/a", Body=body, ChecksumAlgorithm="SHA256")
    _, result = _run_chain(src, ledger, "in/a", body)
    assert result["status"] == L.INGEST_VERIFIED
    item = ledger.get("run1", "in/a")
    assert item["status"] == L.INGEST_VERIFIED and item["srcChecksumType"] == "S3_SHA256"
    assert src.get_object(Bucket=AP, Key="in/a")["Body"].read() == body


def test_copy_and_verify_computes_the_source_hash_when_the_source_has_no_checksum(src, ledger):
    body = b"no stored checksum " * 100
    src.put_object(Bucket=SRC, Key="in/a", Body=body)
    _, result = _run_chain(src, ledger, "in/a", body)
    assert result["status"] == L.INGEST_VERIFIED
    item = ledger.get("run1", "in/a")
    assert item["srcChecksumType"] == "COMPUTED" and item["sha256"] == hashlib.sha256(body).hexdigest()
    assert item["crc64nvme"]


def test_a_copy_that_differs_from_the_source_is_a_mismatch(src, ledger):
    body = b"original content"
    src.put_object(Bucket=SRC, Key="in/a", Body=body)
    _, result = _run_chain(src, ledger, "in/a", body, tamper=b"corrupted content")
    assert result["status"] == L.INGEST_MISMATCH
    assert ledger.get("run1", "in/a")["status"] == L.INGEST_MISMATCH


def test_a_large_object_without_a_recorded_checksum_is_hashed_at_verify_time(src, ledger):
    from shared.s3ap_helper import S3ApHelper

    body = b"large path " * 50
    src.put_object(Bucket=SRC, Key="in/a", Body=body)
    req = _select(src, requireApproval=False)
    ledger.update("run1", "in/a", L.INGEST_LISTED, isLarge=True)
    src.put_object(Bucket=AP, Key="in/a", Body=body)
    ingest.handler({"action": "finalize", "runId": "run1", "key": "in/a"}, None)
    import boto3

    from shared.archive_verify.ingest import verify_ingested

    out = verify_ingested(S3ApHelper(AP), boto3.client("s3"), ledger, "run1", "in/a")
    assert out["status"] == L.INGEST_VERIFIED and req["count"] == 1
    assert ledger.get("run1", "in/a")["srcChecksumType"] == "COMPUTED"


def test_compare_needs_an_expected_digest_and_the_same_size():
    from shared.archive_verify.checksums import hash_stream

    d = hash_stream(iter([b"abc"]))
    assert compare_ingested({"size": 3}, d)[0] is False
    assert compare_ingested({"size": 4, "sha256": d.sha256_hex}, d)[0] is False
    assert compare_ingested({"size": 3, "sha256": d.sha256_hex}, d)[0] is True
    assert compare_ingested({"size": 3, "crc64nvme": d.crc64nvme_b64}, d)[0] is True
    assert compare_ingested({"size": 3, "sha256": d.sha256_hex, "crc64nvme": "AAAAAAAAAAA="}, d)[0] is False


# ------------------------------------------------------------------ the archive direction is not affected


def test_an_ingest_item_can_never_be_deleted_by_the_delete_step(src, ledger):
    """Even an ingest item forced to APPROVED, with a current approval of the claiming run, is refused."""
    from shared.s3ap_helper import S3ApHelper

    src.put_object(Bucket=SRC, Key="in/a", Body=b"a")
    req = _select(src)
    etag = src.put_object(Bucket=AP, Key="in/a", Body=b"a")["ETag"]
    ledger.update(
        "run1",
        "in/a",
        L.APPROVED,
        approvedBy=APPROVER,
        approvedAt=datetime.now(timezone.utc).isoformat(),
        approvalExecutionArn=EXEC,
        etag=etag,
    )
    out = delete.delete_one(
        run_id="run1",
        key="in/a",
        dry_run=False,
        claim=EXEC,
        helper=S3ApHelper(AP),
        ledger=ledger,
        execution_state=lambda arn: "RUNNING",
    )
    assert out["outcome"] == "NOT_APPROVED"
    assert src.get_object(Bucket=AP, Key="in/a")["Body"].read() == b"a"
    assert req["count"] == 1


def test_restore_never_selects_an_ingest_item(src, ledger):
    ledger.put(
        "run1",
        "in/a",
        L.DELETED,
        direction=L.DIRECTION_INGEST,
        size=1,
        archiveBucket=ARCHIVE,
        archiveKey="data/x",
    )
    req = restore.validate_restore_input({"runId": "run1", "keys": ["in/a"]}, "e1")
    assert restore.select_items(ledger, req) == []


def test_ingest_statuses_are_disjoint_from_the_ones_delete_and_restore_act_on():
    ingest_statuses = {
        L.INGEST_LISTED,
        L.INGEST_APPROVED,
        L.INGESTED,
        L.INGEST_VERIFIED,
        L.INGEST_MISMATCH,
        L.EXISTS,
    }
    archive_statuses = {
        L.SELECTED,
        L.RECORDED,
        L.COPIED,
        L.VERIFIED,
        L.APPROVED,
        L.DELETING,
        L.DELETED,
        L.RESTORED,
        L.RESTORE_VERIFIED,
        L.RESTORE_MISMATCH,
    }
    assert not ingest_statuses & archive_statuses


# ------------------------------------------------------------------ summary


def test_summary_completed_with_a_reapply_script_and_the_token_removed(src, ledger):
    import boto3

    src.put_object(
        Bucket=SRC,
        Key="in/a",
        Body=b"a",
        Metadata={"file-owner": "10", "file-group": "20", "file-permissions": "0100600"},
    )
    boto3.client("ssm", region_name="ap-northeast-1").put_parameter(
        Name="/avd-test/approvals/run1", Value="t", Type="String"
    )
    _run_chain(src, ledger, "in/a", b"a")
    out = ingest.handler(
        {"action": "summarize", "runId": "run1", "outcome": "COMPLETED", "requireApproval": True}, None
    )
    assert out["outcome"] == "COMPLETED" and out["filesByStatus"] == {L.INGEST_VERIFIED: 1}
    script = src.get_object(Bucket=ARCHIVE, Key=out["reapplyScriptKey"])["Body"].read().decode()
    assert "chown 10:20" in script and "chmod 600" in script
    result = json.loads(src.get_object(Bucket=ARCHIVE, Key=out["resultKey"])["Body"].read())
    assert result["direction"] == "INGEST" and result["bytesCopied"] == 1
    with pytest.raises(Exception, match="ParameterNotFound"):
        boto3.client("ssm", region_name="ap-northeast-1").get_parameter(Name="/avd-test/approvals/run1")


def test_summary_is_with_errors_when_anything_is_not_copied_and_equal(src, ledger):
    src.put_object(Bucket=SRC, Key="in/a", Body=b"a")
    src.put_object(Bucket=SRC, Key="in/b", Body=b"b")
    _select(src, requireApproval=False)
    out = ingest.handler(
        {"action": "summarize", "runId": "run1", "outcome": "COMPLETED", "requireApproval": False}, None
    )
    assert out["outcome"] == "COMPLETED_WITH_ERRORS"
    assert out["reapplyScriptKey"] is None


def test_a_rejected_run_copies_nothing(src, ledger):
    src.put_object(Bucket=SRC, Key="in/a", Body=b"a")
    _select(src)
    out = ingest.handler(
        {"action": "summarize", "runId": "run1", "outcome": "REJECTED_OR_TIMED_OUT", "requireApproval": True}, None
    )
    assert out["outcome"] == "REJECTED_OR_TIMED_OUT" and out["filesByStatus"] == {L.INGEST_LISTED: 1}
    assert "Contents" not in src.list_objects_v2(Bucket=AP)


def test_a_key_that_already_exists_does_not_make_the_run_incomplete(src, ledger):
    src.put_object(Bucket=SRC, Key="in/a", Body=b"a")
    src.put_object(Bucket=AP, Key="in/a", Body=b"there")
    req = _select(src, requireApproval=False)
    _prepare(ledger, req, _item(req))
    out = ingest.handler(
        {"action": "summarize", "runId": "run1", "outcome": "COMPLETED", "requireApproval": False}, None
    )
    assert out["outcome"] == "COMPLETED"


def test_unknown_action_is_refused(src):
    with pytest.raises(InvalidInput):
        ingest.handler({"action": "nope"}, None)
