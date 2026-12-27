"""What the approver is shown, what is approved, and what is recorded about the approval.

* the manifest the approver reads is the one the run prepared: its SHA-256 travels in the execution
  state, and the approval is refused when the stored manifest no longer hashes to it
* the manifest and the notification carry the selection rule and the time each file was last modified
* the approval can carry a reference (a ticket number, a record of the data owner's consent)
* the ingest direction checks the signed approval the way the delete step does
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import boto3
import botocore.client
import pytest
from avd_support import AP, ARCHIVE, REGION, load_handler
from botocore.exceptions import ClientError

from shared.archive_verify import approval_sign as S
from shared.archive_verify import ledger as L
from shared.archive_verify.runtime import RuntimeConfig

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE_ASL = json.loads((ROOT / "statemachine" / "archive.asl.json").read_text())
INGEST_ASL = json.loads((ROOT / "statemachine" / "ingest.asl.json").read_text())

approval = load_handler("approval")
ingest = load_handler("ingest")
delete = load_handler("delete")

STARTER = "arn:aws:iam::123456789012:user/starter"
APPROVER = "arn:aws:iam::123456789012:user/approver"
CLAIM = "arn:aws:states:ap-northeast-1:123456789012:execution:avd-archive:exec-1"
SRC = "ingest-source-bucket"
BODY = b"hello"


def _cfg():
    return RuntimeConfig.from_env()


def _verified(ledger, aws, key="docs/a.txt", run="run1", last_modified="2020-01-02T03:04:05+00:00", attrs=None):
    put = aws.put_object(Bucket=AP, Key=key, Body=BODY)
    ledger.put(
        run,
        key,
        L.VERIFIED,
        size=len(BODY),
        etag=put["ETag"],
        lastModified=last_modified,
        attrs=attrs,
        archiveBucket=ARCHIVE,
        archiveKey=f"data/{run}/{key}",
        secondCopyRequired=False,
    )


def _prepare(ledger, **over):
    return approval.prepare(_cfg(), {"runId": "run1", "dryRun": False, "storageClass": "GLACIER", **over}, ledger)


def _approve_event(prepared, **over):
    return {
        "runId": "run1",
        "approval": {"approved": True, "approver": APPROVER},
        "requestedBy": STARTER,
        "bucket": prepared["bucket"],
        "itemsKey": prepared["itemsKey"],
        "manifestKey": prepared["manifestKey"],
        "manifestSha256": prepared.get("manifestSha256"),
        "executionArn": CLAIM,
        **over,
    }


def _stored(aws, key):
    return aws.get_object(Bucket=ARCHIVE, Key=key)["Body"].read()


# ---- the manifest is bound to the approval ---------------------------------------------------------


def test_prepare_returns_the_digest_of_the_manifest_it_wrote(aws, ledger):
    _verified(ledger, aws)
    prepared = _prepare(ledger)
    assert prepared["manifestSha256"] == hashlib.sha256(_stored(aws, prepared["manifestKey"])).hexdigest()


def test_an_approval_after_the_manifest_was_replaced_is_refused(aws, ledger):
    _verified(ledger, aws)
    prepared = _prepare(ledger)
    forged = json.loads(_stored(aws, prepared["manifestKey"]))
    forged["files"] = []
    aws.put_object(Bucket=ARCHIVE, Key=prepared["manifestKey"], Body=json.dumps(forged).encode())
    out = approval.approve(_cfg(), _approve_event(prepared), ledger=ledger)
    assert out == {"approved": False, "reason": "MANIFEST_CHANGED"}
    assert ledger.get("run1", "docs/a.txt")["status"] == L.VERIFIED


def test_an_approval_of_the_manifest_that_was_prepared_goes_through(aws, ledger):
    _verified(ledger, aws)
    prepared = _prepare(ledger)
    assert approval.approve(_cfg(), _approve_event(prepared), ledger=ledger)["approved"] is True
    assert ledger.get("run1", "docs/a.txt")["status"] == L.APPROVED


def test_the_signed_record_holds_the_digest_the_approver_could_have_seen(aws, ledger, monkeypatch):
    kms = boto3.client("kms", region_name=REGION)
    key_id = kms.create_key(KeySpec="ECC_NIST_P256", KeyUsage="SIGN_VERIFY")["KeyMetadata"]["KeyId"]
    monkeypatch.setenv("APPROVAL_SIGNING", "true")
    monkeypatch.setenv("APPROVAL_SIGNING_KEY_ID", key_id)
    _verified(ledger, aws)
    prepared = _prepare(ledger)
    approval.approve(_cfg(), _approve_event(prepared), ledger=ledger)
    record = json.loads(_stored(aws, "manifests/run1-approval-signed.json"))
    assert record["payload"]["manifestSha256"] == prepared["manifestSha256"]


@pytest.mark.parametrize("definition,name", [(ARCHIVE_ASL, "archive"), (INGEST_ASL, "ingest")])
def test_the_state_machines_hand_the_prepared_digest_to_the_approval_step(definition, name):
    params = definition["States"]["RecordApproval"]["Parameters"]
    expected = "$.prepared.manifestSha256" if name == "archive" else "$.req.manifestSha256"
    assert params["manifestSha256.$"] == expected


def test_a_failed_check_is_not_retried_as_a_transient_error():
    names = [e for r in ARCHIVE_ASL["States"]["RecordApproval"]["Retry"] for e in r["ErrorEquals"]]
    assert "ApprovalCheckUnavailable" in names


# ---- what the approver reads ------------------------------------------------------------------------

PLAN = {
    "selection": "MTIME",
    "olderThanDays": 365,
    "prefix": "projects/2019/",
    "maxFiles": 500,
    "filters": {"minSizeBytes": 131072, "allowOversize": False, "excludePatterns": ["*.vmdk"], "excludePrefixes": []},
}


def test_the_manifest_states_the_selection_rule_and_when_each_file_was_last_modified(aws, ledger):
    _verified(ledger, aws, attrs={"uid": 1000, "atime": "2019-05-06T07:08:09+00:00"})
    prepared = _prepare(ledger, **PLAN)
    manifest = json.loads(_stored(aws, prepared["manifestKey"]))
    assert manifest["selectionRule"] == PLAN
    only = manifest["files"][0]
    assert only["lastModified"] == "2020-01-02T03:04:05+00:00"
    assert only["atime"] == "2019-05-06T07:08:09+00:00"


def test_the_manifest_of_a_resumed_run_without_a_rule_still_writes(aws, ledger):
    _verified(ledger, aws)
    prepared = _prepare(ledger)
    manifest = json.loads(_stored(aws, prepared["manifestKey"]))
    assert manifest["selectionRule"]["selection"] is None
    assert "atime" not in manifest["files"][0]


def test_the_archive_state_machine_passes_the_rule_to_the_manifest_step():
    params = ARCHIVE_ASL["States"]["PrepareManifest"]["Parameters"]
    for name in ("olderThanDays", "selection", "prefix", "maxFiles", "filters"):
        assert params[f"{name}.$"] == f"$.plan.{name}"


def test_the_notification_names_the_rule_the_storage_class_and_the_digest(aws, ledger):
    _verified(ledger, aws)
    prepared = {**_prepare(ledger, **PLAN), "selectionRule": PLAN, "storageClass": "DEEP_ARCHIVE"}
    text = approval.approval_message(_cfg(), "run1", prepared, False, CLAIM, STARTER)
    assert "older than 365 days" in text and 'prefix "projects/2019/"' in text and "up to 500 files" in text
    assert "DEEP_ARCHIVE" in text and "180 days" in text
    assert prepared["manifestSha256"] in text
    assert "backup" in text.lower()


def test_the_prepared_result_carries_what_the_notification_needs(aws, ledger):
    _verified(ledger, aws)
    prepared = _prepare(ledger, **PLAN)
    assert prepared["selectionRule"] == PLAN and prepared["storageClass"] == "GLACIER"


def test_a_size_is_written_in_units_a_person_reads(aws, ledger):
    _verified(ledger, aws)
    prepared = {**_prepare(ledger), "totalBytes": 5 * 1024**3 + 512 * 1024**2}
    assert "5.5 GiB" in approval.approval_message(_cfg(), "run1", prepared, False, CLAIM, STARTER)


# ---- a reference travels with the approval ---------------------------------------------------------


def test_the_approval_records_a_reference(aws, ledger):
    _verified(ledger, aws)
    prepared = _prepare(ledger)
    event = _approve_event(prepared)
    event["approval"]["reference"] = "CHG-1234: data owner agreed on 2026-12-01"
    assert approval.approve(_cfg(), event, ledger=ledger)["approved"] is True
    assert ledger.get("run1", "docs/a.txt")["approvalReference"].startswith("CHG-1234")
    record = json.loads(_stored(aws, "manifests/run1-approval.json"))
    assert record["reference"].startswith("CHG-1234")


@pytest.mark.parametrize("bad", [7, ["x"], {"a": 1}, "x" * 257])
def test_a_reference_that_is_not_a_short_string_is_refused(aws, ledger, bad):
    _verified(ledger, aws)
    prepared = _prepare(ledger)
    event = _approve_event(prepared)
    event["approval"]["reference"] = bad
    assert approval.approve(_cfg(), event, ledger=ledger) == {"approved": False, "reason": "INVALID_REFERENCE"}
    assert ledger.get("run1", "docs/a.txt")["status"] == L.VERIFIED


@pytest.fixture
def signing(aws, monkeypatch):
    kms = boto3.client("kms", region_name=REGION)
    key_id = kms.create_key(KeySpec="ECC_NIST_P256", KeyUsage="SIGN_VERIFY")["KeyMetadata"]["KeyId"]
    monkeypatch.setenv("APPROVAL_SIGNING", "true")
    monkeypatch.setenv("APPROVAL_SIGNING_KEY_ID", key_id)
    monkeypatch.setattr(delete, "execution_status", lambda sfn, arn: "RUNNING")
    return kms, key_id


def test_the_reference_is_in_the_signed_record_and_cannot_be_edited_in_the_ledger(aws, ledger, signing, lambda_context):
    _verified(ledger, aws)
    aws.put_object(Bucket=ARCHIVE, Key="data/run1/docs/a.txt", Body=BODY, ChecksumAlgorithm="SHA256")
    ledger.update(
        "run1",
        "docs/a.txt",
        L.VERIFIED,
        **__import__("shared.archive_verify.checksums", fromlist=["x"]).hash_stream([BODY]).as_ledger(),
    )
    prepared = _prepare(ledger)
    event = _approve_event(prepared)
    event["approval"]["reference"] = "CHG-1234"
    approval.approve(_cfg(), event, ledger=ledger)
    record = json.loads(_stored(aws, "manifests/run1-approval-signed.json"))
    assert record["payload"]["reference"] == "CHG-1234"
    ledger.update("run1", "docs/a.txt", L.APPROVED, approvalReference="CHG-9999")
    out = delete.handler({"runId": "run1", "key": "docs/a.txt", "dryRun": False, "claim": CLAIM}, lambda_context)
    assert out["status"] == "approval signature invalid"


def test_a_record_without_a_reference_has_the_bytes_it_always_had(aws, ledger, signing):
    """Adding the field must not change the digest of an approval that does not use it."""
    _verified(ledger, aws)
    prepared = _prepare(ledger)
    approval.approve(_cfg(), _approve_event(prepared), ledger=ledger)
    assert "reference" not in json.loads(_stored(aws, "manifests/run1-approval-signed.json"))["payload"]


# ---- ingest: the approval is checked before a file is copied ----------------------------------------


@pytest.fixture
def src(aws, monkeypatch):
    monkeypatch.setenv("INGEST_SOURCE_BUCKET", SRC)
    aws.create_bucket(Bucket=SRC, CreateBucketConfiguration={"LocationConstraint": REGION})
    aws.put_object(Bucket=SRC, Key="in/a.txt", Body=BODY)
    return aws


def _ingest_approved(ledger):
    inp = {"runId": "run1", "sourceBucket": SRC, "prefix": "in/", "requestedBy": STARTER}
    req = ingest.select(_cfg(), {"input": inp, "executionArn": CLAIM})
    out = approval.approve(
        _cfg(),
        {
            "runId": "run1",
            "direction": "INGEST",
            "approval": {"approved": True, "approver": APPROVER},
            "requestedBy": STARTER,
            "bucket": req["bucket"],
            "itemsKey": req["itemsKey"],
            "manifestKey": req["manifestKey"],
            "manifestSha256": req["manifestSha256"],
            "executionArn": CLAIM,
        },
        ledger=ledger,
    )
    assert out["approved"] is True
    return req


def _prepare_ingest(ledger, req):
    item = json.loads(_stored(src_client(), req["itemsKey"]))[0]
    return ingest.prepare(
        _cfg(), {"runId": "run1", "item": item, "executionArn": CLAIM, "requireApproval": True}, ledger
    )


def src_client():
    return boto3.client("s3", region_name=REGION)


def test_the_ingest_selection_returns_the_digest_of_its_manifest(src, ledger):
    req = ingest.select(
        _cfg(),
        {
            "input": {"runId": "run1", "sourceBucket": SRC, "prefix": "in/", "requestedBy": STARTER},
            "executionArn": CLAIM,
        },
    )
    assert req["manifestSha256"] == hashlib.sha256(_stored(src, req["manifestKey"])).hexdigest()


def test_the_ingest_message_names_the_digest(src, ledger):
    req = ingest.select(
        _cfg(),
        {
            "input": {"runId": "run1", "sourceBucket": SRC, "prefix": "in/", "requestedBy": STARTER},
            "executionArn": CLAIM,
        },
    )
    assert req["manifestSha256"] in approval.ingest_message(_cfg(), "run1", req, CLAIM, STARTER)


def test_ingest_copies_an_item_whose_signed_approval_verifies(src, ledger, signing):
    req = _ingest_approved(ledger)
    assert _prepare_ingest(ledger, req)["proceed"] is True


def test_ingest_refuses_an_item_whose_approver_was_edited_in_the_ledger(src, ledger, signing):
    req = _ingest_approved(ledger)
    ledger.update("run1", "in/a.txt", L.INGEST_APPROVED, approvedBy="arn:aws:iam::123456789012:user/someone-else")
    out = _prepare_ingest(ledger, req)
    assert out["proceed"] is False and out["outcome"] == "NOT_APPROVED" and out["status"] == S.INVALID_STATUS


def test_ingest_refuses_an_item_marked_approved_without_any_signed_record(src, ledger, signing):
    req = _ingest_approved(ledger)
    src.delete_object(Bucket=ARCHIVE, Key="manifests/run1-approval-signed.json")
    assert _prepare_ingest(ledger, req)["proceed"] is False


def test_ingest_retries_instead_of_refusing_when_kms_is_throttled(src, ledger, signing, monkeypatch):
    req = _ingest_approved(ledger)
    real = botocore.client.BaseClient._make_api_call

    def throttle(self, operation_name, kwargs):
        if operation_name == "Verify":
            raise ClientError({"Error": {"Code": "ThrottlingException", "Message": "slow"}}, "Verify")
        return real(self, operation_name, kwargs)

    monkeypatch.setattr(botocore.client.BaseClient, "_make_api_call", throttle)
    with pytest.raises(S.ApprovalCheckUnavailable):
        _prepare_ingest(ledger, req)


def test_ingest_without_signing_keeps_the_old_behaviour(src, ledger):
    req = _ingest_approved(ledger)
    assert _prepare_ingest(ledger, req)["proceed"] is True


def test_the_ingest_prepare_states_retry_the_unavailable_error():
    states = INGEST_ASL["States"]["IngestFiles"]["ItemProcessor"]["States"]
    for name in ("Prepare", "RecheckPrepare"):
        names = [e for r in states[name]["Retry"] for e in r["ErrorEquals"]]
        assert "ApprovalCheckUnavailable" in names, name
