"""The delete step: transient failures are retried, the archive copy is checked, the verifier is reused.

Every refusal here leaves the file on the Access Point. What changes is what the operator and
Step Functions can tell from the outcome.
"""

from __future__ import annotations

import hashlib
import json
import logging

import boto3
import botocore.client
import pytest
from avd_support import AP, ARCHIVE, REGION, load_handler
from botocore.exceptions import ClientError

from shared.archive_verify import approval_sign as S
from shared.archive_verify import ledger as L
from shared.archive_verify.checksums import hash_stream, sha256_hex_to_b64
from shared.archive_verify.runtime import RuntimeConfig

approval = load_handler("approval")
delete = load_handler("delete")
summarize = load_handler("summarize")

STARTER = "arn:aws:iam::123456789012:user/starter"
APPROVER = "arn:aws:iam::123456789012:user/approver"
CLAIM = "arn:aws:states:ap-northeast-1:123456789012:execution:avd-archive:exec-1"
BODY = b"hello"


@pytest.fixture
def signing(aws, monkeypatch):
    kms = boto3.client("kms", region_name=REGION)
    key_id = kms.create_key(KeySpec="ECC_NIST_P256", KeyUsage="SIGN_VERIFY")["KeyMetadata"]["KeyId"]
    monkeypatch.setenv("APPROVAL_SIGNING", "true")
    monkeypatch.setenv("APPROVAL_SIGNING_KEY_ID", key_id)
    monkeypatch.setattr(delete, "execution_status", lambda sfn, arn: "RUNNING")
    return kms, key_id


def _approved(aws, ledger, key="docs/a.txt", run="run1", sign=True, archive_copy=True):
    """A file on the Access Point, its VERIFIED item, an archive copy, and the approval of the run."""
    put = aws.put_object(Bucket=AP, Key=key, Body=BODY)
    digest = hash_stream([BODY])
    archive_key = f"data/{run}/{key}"
    if archive_copy:
        aws.put_object(Bucket=ARCHIVE, Key=archive_key, Body=BODY, ChecksumAlgorithm="SHA256")
    ledger.put(
        run,
        key,
        L.VERIFIED,
        size=len(BODY),
        etag=put["ETag"],
        isLarge=False,
        archiveBucket=ARCHIVE,
        archiveKey=archive_key,
        secondCopyRequired=False,
        **digest.as_ledger(),
    )
    aws.put_object(Bucket=ARCHIVE, Key=f"manifests/{run}.json", Body=json.dumps({"runId": run}).encode())
    aws.put_object(Bucket=ARCHIVE, Key=f"manifests/{run}-items.json", Body=json.dumps([{"key": key}]).encode())
    return approval.approve(
        RuntimeConfig.from_env(),
        {
            "runId": run,
            "approval": {"approved": True, "approver": APPROVER},
            "requestedBy": STARTER,
            "bucket": ARCHIVE,
            "itemsKey": f"manifests/{run}-items.json",
            "manifestKey": f"manifests/{run}.json",
            "executionArn": CLAIM,
        },
        ledger=ledger,
    )


def _handler_delete(lambda_context, key="docs/a.txt", run="run1"):
    return delete.handler({"runId": run, "key": key, "dryRun": False, "claim": CLAIM}, lambda_context)


def _exists(aws, key="docs/a.txt"):
    return "Contents" in aws.list_objects_v2(Bucket=AP, Prefix=key)


def _fail_api(monkeypatch, operation, code):
    real = botocore.client.BaseClient._make_api_call

    def fail(self, operation_name, kwargs):
        if operation_name == operation:
            raise ClientError({"Error": {"Code": code, "Message": code}}, operation)
        return real(self, operation_name, kwargs)

    monkeypatch.setattr(botocore.client.BaseClient, "_make_api_call", fail)


def _count_api(monkeypatch, operation):
    real = botocore.client.BaseClient._make_api_call
    calls = []

    def count(self, operation_name, kwargs):
        if operation_name == operation:
            calls.append(kwargs)
        return real(self, operation_name, kwargs)

    monkeypatch.setattr(botocore.client.BaseClient, "_make_api_call", count)
    return calls


# ---- a transient failure is an error to retry, not a verdict on the approval -----------------------


@pytest.mark.parametrize("code", ["ThrottlingException", "KMSInternalException", "DependencyTimeoutException"])
def test_a_transient_kms_failure_raises_so_that_step_functions_retries(
    aws, ledger, signing, lambda_context, monkeypatch, code
):
    _approved(aws, ledger)
    _fail_api(monkeypatch, "Verify", code)
    with pytest.raises(S.ApprovalCheckUnavailable):
        _handler_delete(lambda_context)
    assert _exists(aws), "nothing is deleted while the approval cannot be checked"
    assert ledger.get("run1", "docs/a.txt")["status"] == L.APPROVED


def test_a_signature_that_does_not_verify_is_still_a_refusal_not_an_error(
    aws, ledger, signing, lambda_context, monkeypatch
):
    _approved(aws, ledger)
    _fail_api(monkeypatch, "Verify", "KMSInvalidSignatureException")
    out = _handler_delete(lambda_context)
    assert out == {"key": "docs/a.txt", "outcome": "NOT_APPROVED", "status": "approval signature invalid"}
    assert _exists(aws)


def test_a_transient_failure_reading_the_signed_record_raises(aws, ledger, signing, lambda_context, monkeypatch):
    _approved(aws, ledger)
    _fail_api(monkeypatch, "GetObject", "SlowDown")
    with pytest.raises(S.ApprovalCheckUnavailable):
        _handler_delete(lambda_context)
    assert _exists(aws)


def test_a_missing_signed_record_is_a_refusal(aws, ledger, signing, lambda_context):
    _approved(aws, ledger)
    aws.delete_object(Bucket=ARCHIVE, Key="manifests/run1-approval-signed.json")
    assert _handler_delete(lambda_context)["status"] == "approval signature invalid"
    assert _exists(aws)


def test_a_transient_failure_reading_the_execution_state_raises():
    class Throttled:
        def describe_execution(self, **_):
            raise ClientError({"Error": {"Code": "ThrottlingException", "Message": "slow"}}, "DescribeExecution")

    with pytest.raises(S.ApprovalCheckUnavailable):
        delete.execution_status(Throttled(), CLAIM)


def test_an_invalid_signature_is_marked_on_the_item_so_the_run_can_count_it(aws, ledger, signing, lambda_context):
    _approved(aws, ledger)
    ledger.update("run1", "docs/a.txt", L.APPROVED, approvedBy="arn:aws:iam::123456789012:user/someone-else")
    assert _handler_delete(lambda_context)["status"] == "approval signature invalid"
    item = ledger.get("run1", "docs/a.txt")
    assert item["status"] == L.APPROVED and item["approvalCheck"] == "INVALID"


def test_a_transient_failure_does_not_mark_the_item_invalid(aws, ledger, signing, lambda_context, monkeypatch):
    _approved(aws, ledger)
    _fail_api(monkeypatch, "Verify", "ThrottlingException")
    with pytest.raises(S.ApprovalCheckUnavailable):
        _handler_delete(lambda_context)
    assert "approvalCheck" not in ledger.get("run1", "docs/a.txt")


# ---- the archive copy is checked right before the delete ------------------------------------------


def test_delete_goes_ahead_when_the_archive_copy_is_intact(aws, ledger, signing, lambda_context):
    _approved(aws, ledger)
    assert _handler_delete(lambda_context)["outcome"] == "DELETED"
    assert not _exists(aws)


def test_delete_refuses_when_the_archive_copy_was_removed_after_verification(aws, ledger, signing, lambda_context):
    _approved(aws, ledger)
    aws.delete_object(Bucket=ARCHIVE, Key="data/run1/docs/a.txt")
    out = _handler_delete(lambda_context)
    assert out["outcome"] == "NOT_VERIFIED" and out["status"].startswith("archive copy missing or changed")
    assert _exists(aws), "the only remaining copy must stay"
    assert ledger.get("run1", "docs/a.txt")["status"] == L.APPROVED


def test_delete_refuses_when_the_archive_copy_was_replaced_with_other_content(aws, ledger, signing, lambda_context):
    _approved(aws, ledger)
    aws.put_object(Bucket=ARCHIVE, Key="data/run1/docs/a.txt", Body=b"HELLO", ChecksumAlgorithm="SHA256")
    out = _handler_delete(lambda_context)
    assert out["outcome"] == "NOT_VERIFIED"
    assert _exists(aws)


def test_delete_refuses_when_the_archive_copy_carries_no_checksum(aws, ledger, signing, lambda_context):
    _approved(aws, ledger)
    aws.put_object(Bucket=ARCHIVE, Key="data/run1/docs/a.txt", Body=BODY)  # same bytes, no checksum
    assert _handler_delete(lambda_context)["outcome"] == "NOT_VERIFIED"
    assert _exists(aws)


def test_the_archive_location_comes_from_the_configuration_not_the_ledger(aws, ledger, signing, lambda_context):
    """A ledger writer can point ``archiveKey`` at any object. The check rebuilds the key."""
    _approved(aws, ledger)
    aws.put_object(Bucket=ARCHIVE, Key="elsewhere/a.txt", Body=BODY, ChecksumAlgorithm="SHA256")
    aws.delete_object(Bucket=ARCHIVE, Key="data/run1/docs/a.txt")
    ledger.update("run1", "docs/a.txt", L.APPROVED, archiveKey="elsewhere/a.txt")
    assert _handler_delete(lambda_context)["outcome"] == "NOT_VERIFIED"
    assert _exists(aws)


def test_a_required_second_copy_is_checked_too(aws, ledger, signing, lambda_context, monkeypatch):
    monkeypatch.setenv("SECOND_COPY_BUCKET", "second-copy-bucket")
    _approved(aws, ledger)
    ledger.update("run1", "docs/a.txt", L.APPROVED, secondCopyRequired=True, secondCopy=L.VERIFIED)
    # the second bucket holds nothing
    out = _handler_delete(lambda_context)
    assert out["outcome"] == "NOT_VERIFIED" and "second" in out["status"]
    assert _exists(aws)


def test_a_transient_failure_reading_the_archive_copy_raises():
    class Throttled:
        def head_object(self, **_):
            raise ClientError({"Error": {"Code": "SlowDown", "Message": "slow"}}, "HeadObject")

    item = {"size": 5, "sha256": hashlib.sha256(BODY).hexdigest(), "isLarge": False}
    with pytest.raises(S.ApprovalCheckUnavailable):
        delete.archive_copy_intact(Throttled(), ARCHIVE, "k", item)


def test_any_other_error_reading_the_archive_copy_is_a_refusal_not_a_pass():
    class Denied:
        def head_object(self, **_):
            raise ClientError({"Error": {"Code": "AccessDenied", "Message": "no"}}, "HeadObject")

    item = {"size": 5, "sha256": hashlib.sha256(BODY).hexdigest(), "isLarge": False}
    ok, reason = delete.archive_copy_intact(Denied(), ARCHIVE, "k", item)
    assert ok is False and "AccessDenied" in reason


# ---- the signed record is verified once per container, not once per file ---------------------------


def test_a_warm_container_verifies_a_signed_record_once(aws, ledger, signing, lambda_context, monkeypatch):
    _approved(aws, ledger)
    for k in ("docs/b.txt", "docs/c.txt"):
        aws.put_object(Bucket=AP, Key=k, Body=BODY)
    # add two more files to the same approval by approving them in the same run
    for k in ("docs/b.txt", "docs/c.txt"):
        head = aws.head_object(Bucket=AP, Key=k)
        aws.put_object(Bucket=ARCHIVE, Key=f"data/run2/{k}", Body=BODY, ChecksumAlgorithm="SHA256")
        ledger.put(
            "run2",
            k,
            L.VERIFIED,
            size=len(BODY),
            etag=head["ETag"],
            isLarge=False,
            archiveBucket=ARCHIVE,
            archiveKey=f"data/run2/{k}",
            secondCopyRequired=False,
            **hash_stream([BODY]).as_ledger(),
        )
    aws.put_object(Bucket=ARCHIVE, Key="manifests/run2.json", Body=b"{}")
    aws.put_object(
        Bucket=ARCHIVE,
        Key="manifests/run2-items.json",
        Body=json.dumps([{"key": "docs/b.txt"}, {"key": "docs/c.txt"}]).encode(),
    )
    approval.approve(
        RuntimeConfig.from_env(),
        {
            "runId": "run2",
            "approval": {"approved": True, "approver": APPROVER},
            "requestedBy": STARTER,
            "bucket": ARCHIVE,
            "itemsKey": "manifests/run2-items.json",
            "manifestKey": "manifests/run2.json",
            "executionArn": CLAIM,
        },
        ledger=ledger,
    )
    verifies = _count_api(monkeypatch, "Verify")
    reads = _count_api(monkeypatch, "GetObject")
    assert _handler_delete(lambda_context, "docs/b.txt", "run2")["outcome"] == "DELETED"
    assert _handler_delete(lambda_context, "docs/c.txt", "run2")["outcome"] == "DELETED"
    assert len(verifies) == 1
    assert len([r for r in reads if r.get("Key") == "manifests/run2-approval-signed.json"]) == 1


def test_a_reused_verifier_still_refuses_an_item_changed_after_the_first_check(aws, ledger, signing, lambda_context):
    _approved(aws, ledger)
    key2 = "docs/b.txt"
    put = aws.put_object(Bucket=AP, Key=key2, Body=BODY)
    # the second file is approved in the same run: its entry is in the same signed record only if
    # it was listed, so here it is not listed at all
    ledger.put(
        "run1",
        key2,
        L.APPROVED,
        size=len(BODY),
        etag=put["ETag"],
        approvedBy=APPROVER,
        approvedAt=ledger.get("run1", "docs/a.txt")["approvedAt"],
        approvalExecutionArn=CLAIM,
        approvalSigKey="manifests/run1-approval-signed.json",
        approvalPayloadSha256=ledger.get("run1", "docs/a.txt")["approvalPayloadSha256"],
        requestedBy=STARTER,
        archiveBucket=ARCHIVE,
        archiveKey="data/run1/docs/b.txt",
        secondCopyRequired=False,
        **hash_stream([BODY]).as_ledger(),
    )
    aws.put_object(Bucket=ARCHIVE, Key="data/run1/docs/b.txt", Body=BODY, ChecksumAlgorithm="SHA256")
    assert _handler_delete(lambda_context)["outcome"] == "DELETED"  # primes the cache
    assert _handler_delete(lambda_context, key2)["status"] == "approval signature invalid"
    assert _exists(aws, key2)


def test_the_verifier_looks_a_file_up_without_scanning_the_record(aws, ledger, signing):
    _approved(aws, ledger)
    verifier = S.ApprovalVerifier(kms=boto3.client("kms", region_name=REGION), key_id=signing[1], bucket=ARCHIVE)
    verifier.check("run1", ledger.get("run1", "docs/a.txt"))
    assert hasattr(verifier, "_entries") and "docs/a.txt" in next(iter(verifier._entries.values()))


# ---- the payload version is checked --------------------------------------------------------------


def test_a_record_with_an_unknown_payload_version_is_refused(aws, ledger, signing):
    _approved(aws, ledger)
    record = json.loads(aws.get_object(Bucket=ARCHIVE, Key="manifests/run1-approval-signed.json")["Body"].read())
    verifier = S.ApprovalVerifier(kms=boto3.client("kms", region_name=REGION), key_id=signing[1], bucket=ARCHIVE)
    verifier.check("run1", ledger.get("run1", "docs/a.txt"))  # version 1 is accepted
    record["payload"]["version"] = 2
    with pytest.raises(S.ApprovalSignatureError, match="version"):
        S.check_payload_version(record["payload"])


# ---- the log line does not carry the file's key -------------------------------------------------


def test_a_refusal_is_logged_with_the_run_and_a_hash_of_the_key_not_the_key(
    aws, ledger, signing, lambda_context, caplog
):
    _approved(aws, ledger)
    ledger.update("run1", "docs/a.txt", L.APPROVED, approvedBy="arn:aws:iam::123456789012:user/someone-else")
    with caplog.at_level(logging.WARNING):
        _handler_delete(lambda_context)
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "docs/a.txt" not in text
    assert "run1" in text
    assert hashlib.sha256(b"docs/a.txt").hexdigest()[:12] in text


# ---- the run summary counts what it could not delete -------------------------------------------------


def test_failed_and_mismatched_files_make_the_run_completed_with_errors():
    from collections import Counter

    assert summarize.settle_outcome("COMPLETED", Counter({L.DELETED: 3, L.FAILED: 1})) == "COMPLETED_WITH_ERRORS"
    assert summarize.settle_outcome("COMPLETED", Counter({L.DELETED: 3, L.MISMATCH: 1})) == "COMPLETED_WITH_ERRORS"
    assert summarize.settle_outcome("COMPLETED", Counter({L.DELETED: 3})) == "COMPLETED"
    assert summarize.settle_outcome("COMPLETED", Counter({L.DELETED: 3, L.CHANGED: 1})) == "COMPLETED"


def test_the_summary_counts_invalid_approval_signatures():
    items = [
        {"key": "a", "status": L.APPROVED, "size": 1, "approvalCheck": "INVALID"},
        {"key": "b", "status": L.APPROVED, "size": 1},
        {"key": "c", "status": L.DELETED, "size": 1},
    ]
    summary = summarize.build_summary("r", "COMPLETED", items, {})
    assert summary["approvalSignatureInvalid"] == ["a"]
    assert summary["outcome"] == "COMPLETED_WITH_ERRORS"


def test_the_notification_tells_the_operator_how_to_find_what_is_left(aws, ledger, lambda_context, monkeypatch):
    monkeypatch.setenv("SNS_TOPIC_ARN", "arn:aws:sns:ap-northeast-1:123456789012:t")
    sns = boto3.client("sns", region_name=REGION)
    sns.create_topic(Name="t")
    published = _count_api(monkeypatch, "Publish")
    ledger.put("run1", "a", L.APPROVED, size=1)
    summarize.handler({"runId": "run1", "outcome": "COMPLETED"}, lambda_context)
    message = published[0]["Message"]
    assert "COMPLETED_WITH_ERRORS" in published[0]["Subject"]
    assert "APPROVED" in message and "run1" in message and "dynamodb query" in message


def test_sha256_helper_agrees_with_the_ledger_form():
    assert sha256_hex_to_b64(hashlib.sha256(BODY).hexdigest()) == hash_stream([BODY]).sha256_b64
