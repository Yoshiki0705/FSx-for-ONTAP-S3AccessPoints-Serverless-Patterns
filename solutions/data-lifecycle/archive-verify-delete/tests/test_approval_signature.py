"""Signed, chained approval records: the delete function refuses what the signature does not cover.

The ledger and the approval manifest are plain data that anyone with write access can change. These tests
build a signed approval, change one thing, and require that the delete function leaves the file alone.
moto stands in for KMS (ECC_NIST_P256, ECDSA_SHA_256). Every refusal test deletes through the Lambda
handler with the stack's environment, so it runs the same path the deployed function runs.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from concurrent.futures import ThreadPoolExecutor

import boto3
import botocore.client
import pytest
from avd_support import AP, ARCHIVE, PATTERN_DIR, REGION, load_handler
from botocore.exceptions import ClientError

from shared.archive_verify import ledger as L
from shared.archive_verify.checksums import hash_stream
from shared.archive_verify.runtime import RuntimeConfig

approval = load_handler("approval")
delete = load_handler("delete")

STARTER = "arn:aws:iam::123456789012:user/starter"
APPROVER = "arn:aws:iam::123456789012:user/approver"
CLAIM = "arn:aws:states:ap-northeast-1:123456789012:execution:avd-archive:exec-1"
SIGNED = "manifests/{run}-approval-signed.json"


@pytest.fixture
def signing(aws, monkeypatch):
    """A KMS signing key, and the environment that switches signing on."""
    kms = boto3.client("kms", region_name=REGION)
    key_id = kms.create_key(KeySpec="ECC_NIST_P256", KeyUsage="SIGN_VERIFY")["KeyMetadata"]["KeyId"]
    monkeypatch.setenv("APPROVAL_SIGNING", "true")
    monkeypatch.setenv("APPROVAL_SIGNING_KEY_ID", key_id)
    monkeypatch.setattr(delete, "execution_status", lambda sfn, arn: "RUNNING")
    return kms, key_id


def _put_verified(aws, ledger, key="docs/a.txt", body=b"hello", run="run1"):
    put = aws.put_object(Bucket=AP, Key=key, Body=body)
    ledger.put(
        run,
        key,
        L.VERIFIED,
        size=len(body),
        etag=put["ETag"],
        archiveBucket=ARCHIVE,
        archiveKey=f"data/{run}/{key}",
        secondCopyRequired=False,
        isLarge=False,
        **hash_stream([body]).as_ledger(),
    )
    # A VERIFIED item has its copy in the archive bucket, and the delete step looks at it again.
    aws.put_object(Bucket=ARCHIVE, Key=f"data/{run}/{key}", Body=body, ChecksumAlgorithm="SHA256")


def _approve(aws, ledger, run="run1", keys=("docs/a.txt",), execution=CLAIM, approver=APPROVER):
    for k in keys:
        _put_verified(aws, ledger, key=k, body=k.encode(), run=run)
    aws.put_object(Bucket=ARCHIVE, Key=f"manifests/{run}.json", Body=json.dumps({"runId": run}).encode())
    aws.put_object(
        Bucket=ARCHIVE, Key=f"manifests/{run}-items.json", Body=json.dumps([{"key": k} for k in keys]).encode()
    )
    event = {
        "runId": run,
        "approval": {"approved": True, "approver": approver},
        "requestedBy": STARTER,
        "bucket": ARCHIVE,
        "itemsKey": f"manifests/{run}-items.json",
        "manifestKey": f"manifests/{run}.json",
        "executionArn": execution,
        "executionStartTime": "2026-01-01T00:00:00Z",
    }
    return approval.approve(RuntimeConfig.from_env(), event, ledger=ledger)


def _delete(lambda_context, run="run1", key="docs/a.txt", claim=CLAIM):
    return delete.handler({"runId": run, "key": key, "dryRun": False, "claim": claim}, lambda_context)


def _exists(aws, key="docs/a.txt"):
    return "Contents" in aws.list_objects_v2(Bucket=AP, Prefix=key)


def _signed(aws, run="run1"):
    return json.loads(aws.get_object(Bucket=ARCHIVE, Key=SIGNED.format(run=run))["Body"].read())


def _write_signed(aws, record, run="run1"):
    aws.put_object(Bucket=ARCHIVE, Key=SIGNED.format(run=run), Body=json.dumps(record).encode())


# ---- the approval step writes and chains the signature -----------------------------------------


def test_approval_writes_a_signed_record_and_advances_the_chain(aws, ledger, signing):
    out = _approve(aws, ledger)
    assert out["approved"] is True and out["marked"] == 1
    record = _signed(aws)
    payload = record["payload"]
    assert payload["version"] == 1 and payload["runId"] == "run1"
    assert payload["approver"] == APPROVER and payload["requestedBy"] == STARTER
    assert payload["executionArn"] == CLAIM and payload["prevSignature"] == ""
    assert (
        payload["manifestSha256"]
        == hashlib.sha256(aws.get_object(Bucket=ARCHIVE, Key="manifests/run1.json")["Body"].read()).hexdigest()
    )
    assert [i["key"] for i in payload["items"]] == ["docs/a.txt"]
    assert record["signingAlgorithm"] == "ECDSA_SHA_256" and record["signature"]
    item = ledger.get("run1", "docs/a.txt")
    assert item["approvalSigKey"] == SIGNED.format(run="run1")
    assert item["approvalPayloadSha256"] == record["payloadSha256"]
    assert item["approvedAt"] == payload["approvedAt"]
    head = ledger.get("#CHAIN", "head")
    assert head["signature"] == record["signature"] and head["approvalRunId"] == "run1"


def test_the_second_approval_names_the_first_signature(aws, ledger, signing):
    _approve(aws, ledger, run="run1")
    first = _signed(aws, "run1")
    _approve(aws, ledger, run="run2", execution=CLAIM + "-2")
    second = _signed(aws, "run2")
    assert second["payload"]["prevSignature"] == first["signature"]
    assert ledger.get("#CHAIN", "head")["signature"] == second["signature"]


def test_a_retried_approval_reuses_its_record(aws, ledger, signing):
    """Step Functions retries the approve task; a second call must not fork or re-sign the chain."""
    _approve(aws, ledger)
    first = _signed(aws)
    # the retry finds the items already APPROVED, so put them back as the first attempt left them
    ledger.update("run1", "docs/a.txt", L.VERIFIED)
    out = approval.approve(
        RuntimeConfig.from_env(),
        {
            "runId": "run1",
            "approval": {"approved": True, "approver": APPROVER},
            "requestedBy": STARTER,
            "bucket": ARCHIVE,
            "itemsKey": "manifests/run1-items.json",
            "manifestKey": "manifests/run1.json",
            "executionArn": CLAIM,
        },
        ledger=ledger,
    )
    assert out["approved"] is True and out["marked"] == 1
    assert _signed(aws) == first
    assert ledger.get("#CHAIN", "head")["signature"] == first["signature"]


def test_the_chain_head_is_advanced_only_from_the_value_that_was_read(aws, ledger, signing):
    assert ledger.advance_chain("", "sigA", "run1", "2026-01-01T00:00:00+00:00") is True
    assert ledger.advance_chain("", "sigB", "run2", "2026-01-01T00:00:01+00:00") is False
    assert ledger.advance_chain("sigA", "sigB", "run2", "2026-01-01T00:00:01+00:00") is True
    assert ledger.chain_head()["signature"] == "sigB"


def test_a_lost_race_is_retried_on_the_new_head(aws, ledger, signing, monkeypatch):
    real = ledger.advance_chain
    calls = []

    def racing(prev, signature, run_id, approved_at):
        if not calls:
            calls.append(1)
            assert real("", "rival-signature", "rival", "2026-01-01T00:00:00+00:00")
        return real(prev, signature, run_id, approved_at)

    monkeypatch.setattr(ledger, "advance_chain", racing)
    assert _approve(aws, ledger)["approved"] is True
    assert _signed(aws)["payload"]["prevSignature"] == "rival-signature"
    assert ledger.get("#CHAIN", "head")["signature"] == _signed(aws)["signature"]


def test_when_the_chain_cannot_be_advanced_nothing_is_approved(aws, ledger, signing, monkeypatch):
    monkeypatch.setattr(ledger, "advance_chain", lambda *a, **k: False)
    with pytest.raises(Exception, match="chain"):
        _approve(aws, ledger)
    assert ledger.get("run1", "docs/a.txt")["status"] == L.VERIFIED


def test_when_kms_cannot_sign_nothing_is_approved(aws, ledger, signing, monkeypatch):
    real = botocore.client.BaseClient._make_api_call

    def fail_sign(self, operation_name, kwargs):
        if operation_name == "Sign":
            raise ClientError({"Error": {"Code": "AccessDeniedException", "Message": "no"}}, "Sign")
        return real(self, operation_name, kwargs)

    monkeypatch.setattr(botocore.client.BaseClient, "_make_api_call", fail_sign)
    with pytest.raises(ClientError):
        _approve(aws, ledger)
    assert ledger.get("run1", "docs/a.txt")["status"] == L.VERIFIED


@pytest.fixture
def atomic_moto_update(monkeypatch):
    """Make moto's UpdateItem atomic, as DynamoDB's conditional writes are.

    moto evaluates a ConditionExpression and applies the update without holding a lock, so two threads
    can both pass ``#sig = :p`` on the same head. With six threads that forked the chain in 7 of 30 local
    runs; with this lock, 0 of 30. The race is in the stand-in, not in ``advance_chain``.
    """
    import threading

    from moto.dynamodb.models import DynamoDBBackend

    lock = threading.Lock()
    original = DynamoDBBackend.update_item

    def locked(self, *args, **kwargs):
        with lock:
            return original(self, *args, **kwargs)

    monkeypatch.setattr(DynamoDBBackend, "update_item", locked)


def test_concurrent_approvals_do_not_fork_the_chain(aws, ledger, signing, atomic_moto_update):
    runs = [f"run{i}" for i in range(6)]
    for r in runs:  # the object and ledger setup is not what is under test
        _put_verified(aws, ledger, key=f"docs/{r}.txt", body=r.encode(), run=r)
        aws.put_object(Bucket=ARCHIVE, Key=f"manifests/{r}.json", Body=b"{}")
        aws.put_object(
            Bucket=ARCHIVE, Key=f"manifests/{r}-items.json", Body=json.dumps([{"key": f"docs/{r}.txt"}]).encode()
        )

    def go(r):
        return approval.approve(
            RuntimeConfig.from_env(),
            {
                "runId": r,
                "approval": {"approved": True, "approver": APPROVER},
                "requestedBy": STARTER,
                "bucket": ARCHIVE,
                "itemsKey": f"manifests/{r}-items.json",
                "manifestKey": f"manifests/{r}.json",
                "executionArn": f"{CLAIM}-{r}",
            },
            ledger=ledger,
        )

    with ThreadPoolExecutor(max_workers=6) as pool:
        assert all(o["approved"] for o in pool.map(go, runs))
    records = [_signed(aws, r) for r in runs]
    prevs = [rec["payload"]["prevSignature"] for rec in records]
    assert len(set(prevs)) == len(prevs), "two records name the same predecessor: the chain forked"
    by_prev = {rec["payload"]["prevSignature"]: rec for rec in records}
    walked, cursor = [], ""
    while cursor in by_prev:
        walked.append(by_prev[cursor])
        cursor = by_prev[cursor]["signature"]
    assert len(walked) == len(runs)
    assert cursor == ledger.get("#CHAIN", "head")["signature"]


# ---- the delete function --------------------------------------------------------------------


def test_delete_succeeds_with_a_valid_signed_record(aws, ledger, signing, lambda_context):
    _approve(aws, ledger)
    assert _delete(lambda_context)["outcome"] == "DELETED"
    assert not _exists(aws)


def test_delete_refuses_when_the_ledger_approver_was_changed(aws, ledger, signing, lambda_context):
    _approve(aws, ledger)
    ledger.update("run1", "docs/a.txt", L.APPROVED, approvedBy="arn:aws:iam::123456789012:user/someone-else")
    result = _delete(lambda_context)
    assert result["outcome"] == "NOT_APPROVED" and result["status"] == "approval signature invalid"
    assert _exists(aws)
    assert ledger.get("run1", "docs/a.txt")["status"] == L.APPROVED


@pytest.mark.parametrize("field", ["sha256", "etag", "size"])
def test_delete_refuses_when_a_ledger_item_field_was_changed(aws, ledger, signing, lambda_context, field):
    _approve(aws, ledger)
    ledger.update("run1", "docs/a.txt", L.APPROVED, **{field: 7 if field == "size" else "changed"})
    assert _delete(lambda_context)["status"] == "approval signature invalid"
    assert _exists(aws)


def test_delete_refuses_when_the_approval_time_was_changed(aws, ledger, signing, lambda_context):
    _approve(aws, ledger)
    ledger.update("run1", "docs/a.txt", L.APPROVED, approvedAt=L.now_iso())
    assert _delete(lambda_context)["status"] == "approval signature invalid"
    assert _exists(aws)


def test_delete_refuses_when_the_signed_file_was_edited(aws, ledger, signing, lambda_context):
    _approve(aws, ledger)
    record = _signed(aws)
    record["payload"]["items"][0]["sha256"] = "0" * 64
    _write_signed(aws, record)
    assert _delete(lambda_context)["status"] == "approval signature invalid"
    assert _exists(aws)


def test_delete_refuses_when_the_file_and_its_digest_were_edited_together(aws, ledger, signing, lambda_context):
    """Recomputing payloadSha256 after an edit does not help: the signature covers the old digest."""
    _approve(aws, ledger)
    record = _signed(aws)
    record["payload"]["approver"] = "arn:aws:iam::123456789012:user/forged"
    canonical = json.dumps(record["payload"], sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    record["payloadSha256"] = hashlib.sha256(canonical).hexdigest()
    _write_signed(aws, record)
    ledger.update("run1", "docs/a.txt", L.APPROVED, approvedBy="arn:aws:iam::123456789012:user/forged")
    ledger.update("run1", "docs/a.txt", L.APPROVED, approvalPayloadSha256=record["payloadSha256"])
    assert _delete(lambda_context)["status"] == "approval signature invalid"
    assert _exists(aws)


def test_delete_refuses_when_the_signed_file_is_missing(aws, ledger, signing, lambda_context):
    _approve(aws, ledger)
    aws.delete_object(Bucket=ARCHIVE, Key=SIGNED.format(run="run1"))
    assert _delete(lambda_context)["status"] == "approval signature invalid"
    assert _exists(aws)


def test_delete_refuses_when_the_item_names_no_signed_record(aws, ledger, signing, lambda_context):
    """An APPROVED item written without the approval step (no approvalSigKey) is not approved."""
    _put_verified(aws, ledger)
    ledger.update(
        "run1",
        "docs/a.txt",
        L.APPROVED,
        approvedBy=APPROVER,
        approvedAt=L.now_iso(),
        approvalExecutionArn=CLAIM,
    )
    assert _delete(lambda_context)["status"] == "approval signature invalid"
    assert _exists(aws)


def test_delete_refuses_when_kms_verify_fails(aws, ledger, signing, lambda_context, monkeypatch):
    _approve(aws, ledger)
    real = botocore.client.BaseClient._make_api_call

    def fail_verify(self, operation_name, kwargs):
        if operation_name == "Verify":
            raise ClientError({"Error": {"Code": "KMSInvalidSignatureException", "Message": "bad"}}, "Verify")
        return real(self, operation_name, kwargs)

    monkeypatch.setattr(botocore.client.BaseClient, "_make_api_call", fail_verify)
    assert _delete(lambda_context)["status"] == "approval signature invalid"
    assert _exists(aws)


def test_delete_does_not_delete_when_kms_is_unreachable(aws, ledger, signing, lambda_context, monkeypatch):
    """A throttled ``kms:Verify`` is not a verdict on the approval. The call raises so that Step Functions
    retries it (see test_delete_hardening.py); the file stays, and the item stays APPROVED unmarked."""
    from shared.archive_verify import approval_sign as S

    _approve(aws, ledger)
    real = botocore.client.BaseClient._make_api_call

    def fail_verify(self, operation_name, kwargs):
        if operation_name == "Verify":
            raise ClientError({"Error": {"Code": "ThrottlingException", "Message": "slow down"}}, "Verify")
        return real(self, operation_name, kwargs)

    monkeypatch.setattr(botocore.client.BaseClient, "_make_api_call", fail_verify)
    with pytest.raises(S.ApprovalCheckUnavailable):
        _delete(lambda_context)
    assert _exists(aws)
    assert ledger.get("run1", "docs/a.txt")["status"] == L.APPROVED


def test_a_signature_made_by_another_key_is_refused(aws, ledger, signing, lambda_context, monkeypatch):
    """The key id comes from the stack, not from the signed file, so a file signed elsewhere fails."""
    kms, _ = signing
    other = kms.create_key(KeySpec="ECC_NIST_P256", KeyUsage="SIGN_VERIFY")["KeyMetadata"]["KeyId"]
    monkeypatch.setenv("APPROVAL_SIGNING_KEY_ID", other)
    _approve(aws, ledger)
    monkeypatch.setenv("APPROVAL_SIGNING_KEY_ID", signing[1])
    assert _delete(lambda_context)["status"] == "approval signature invalid"
    assert _exists(aws)


def test_signing_off_keeps_the_old_behaviour(aws, ledger, lambda_context, monkeypatch):
    """No APPROVAL_SIGNING: no signed file, no chain item, and delete does not look for one."""
    monkeypatch.setattr(delete, "execution_status", lambda sfn, arn: "RUNNING")
    out = _approve(aws, ledger)
    assert out["approved"] is True and out["marked"] == 1
    with pytest.raises(ClientError):
        aws.get_object(Bucket=ARCHIVE, Key=SIGNED.format(run="run1"))
    item = ledger.get("run1", "docs/a.txt")
    assert "approvalSigKey" not in item and "approvalPayloadSha256" not in item
    assert ledger.get("#CHAIN", "head") is None
    assert _delete(lambda_context)["outcome"] == "DELETED"


# ---- the audit tool -------------------------------------------------------------------------


def _tool():
    path = PATTERN_DIR / "tools" / "verify_approval_chain.py"
    spec = importlib.util.spec_from_file_location("avd_verify_approval_chain", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["avd_verify_approval_chain"] = module
    spec.loader.exec_module(module)
    return module


def _three(aws, ledger):
    for n in (1, 2, 3):
        _approve(aws, ledger, run=f"run{n}", keys=(f"docs/{n}.txt",), execution=f"{CLAIM}-{n}")


def _audit(key_id, **kw):
    return _tool().audit(
        bucket=ARCHIVE, table="avd-ledger", key_id=key_id, s3=boto3.client("s3"), kms=boto3.client("kms"), **kw
    )


def test_the_audit_tool_accepts_an_intact_chain(aws, ledger, signing):
    _three(aws, ledger)
    ok, lines = _audit(signing[1])
    assert ok, lines
    assert len(lines) == 4 and all(line.startswith("OK") for line in lines)  # 3 records + the chain head


def test_the_audit_tool_follows_the_chain_when_two_approvals_are_milliseconds_apart(aws, ledger, signing, monkeypatch):
    """Parallel approvals: the chain serialized run1 first, but run2 took its approvedAt earlier (a few ms)."""
    stamps = iter(["2026-01-01T00:00:00.057+00:00", "2026-01-01T00:00:00.048+00:00", "2026-01-01T00:00:01+00:00"])

    class _Clock:  # only the approval step's own timestamp is replaced; the ledger keeps its real clock
        now_iso = staticmethod(lambda: next(stamps))

        def __getattr__(self, name):
            return getattr(L, name)

    monkeypatch.setattr(approval, "L", _Clock())
    _three(aws, ledger)
    first, second = _signed(aws, "run1"), _signed(aws, "run2")
    assert second["payload"]["prevSignature"] == first["signature"]
    assert second["payload"]["approvedAt"] < first["payload"]["approvedAt"]
    ok, lines = _audit(signing[1])
    assert ok, lines
    assert len(lines) == 4 and all(line.startswith("OK") for line in lines)


def test_the_audit_tool_reports_a_record_that_forks_the_chain(aws, ledger, signing):
    _three(aws, ledger)
    record = _signed(aws, "run3")
    # a second record that names the same predecessor as run2 does
    aws.put_object(Bucket=ARCHIVE, Key="manifests/zzfork-approval-signed.json", Body=json.dumps(record).encode())
    ok, lines = _audit(signing[1])
    assert not ok and any(line.startswith("BREAK") for line in lines)


def test_the_audit_tool_reports_a_ledger_size_rewritten_after_the_approval(aws, ledger, signing):
    _three(aws, ledger)
    ledger.update("run2", "docs/2.txt", L.APPROVED, size=999)
    ok, lines = _audit(signing[1])
    assert not ok and any(line.startswith("BREAK") and "docs/2.txt" in line and "differs" in line for line in lines)


def test_the_audit_tool_reports_a_ledger_item_that_is_gone(aws, ledger, signing):
    _three(aws, ledger)
    boto3.client("dynamodb").delete_item(
        TableName="avd-ledger", Key={"runId": {"S": "run1"}, "key": {"S": "docs/1.txt"}}
    )
    ok, lines = _audit(signing[1])
    assert not ok and any(line.startswith("BREAK") and "no item" in line for line in lines)


class _LocalKms:
    """Signs a SHA-256 digest the way KMS does for MessageType=DIGEST (moto hashes the digest again)."""

    def __init__(self):
        from cryptography.hazmat.primitives.asymmetric import ec

        self._key = ec.generate_private_key(ec.SECP256R1())

    def sign(self, *, KeyId, Message, MessageType, SigningAlgorithm):  # noqa: N803 - boto3 parameter names
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric.utils import Prehashed

        assert MessageType == "DIGEST" and SigningAlgorithm == "ECDSA_SHA_256"
        return {"Signature": self._key.sign(Message, ec.ECDSA(Prehashed(hashes.SHA256())))}

    def verify(self, **kwargs):
        return {"SignatureValid": True}

    def public_key(self) -> bytes:
        from cryptography.hazmat.primitives import serialization

        return self._key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )


def test_the_audit_tool_checks_signatures_offline_with_the_public_key(aws, ledger, monkeypatch):
    monkeypatch.setenv("APPROVAL_SIGNING", "true")
    monkeypatch.setenv("APPROVAL_SIGNING_KEY_ID", "local-key")
    fake = _LocalKms()
    for n in (1, 2):
        for k in (f"docs/{n}.txt",):
            _put_verified(aws, ledger, key=k, body=k.encode(), run=f"run{n}")
        aws.put_object(Bucket=ARCHIVE, Key=f"manifests/run{n}.json", Body=b"{}")
        aws.put_object(
            Bucket=ARCHIVE, Key=f"manifests/run{n}-items.json", Body=json.dumps([{"key": f"docs/{n}.txt"}]).encode()
        )
        approval.approve(
            RuntimeConfig.from_env(),
            {
                "runId": f"run{n}",
                "approval": {"approved": True, "approver": APPROVER},
                "requestedBy": STARTER,
                "bucket": ARCHIVE,
                "itemsKey": f"manifests/run{n}-items.json",
                "manifestKey": f"manifests/run{n}.json",
                "executionArn": f"{CLAIM}-{n}",
            },
            ledger=ledger,
            kms=fake,
        )
    tool = _tool()
    ok, lines = tool.audit(bucket=ARCHIVE, table="avd-ledger", public_key=fake.public_key(), s3=boto3.client("s3"))
    assert ok, lines
    record = _signed(aws, "run2")
    record["payload"]["approver"] = "arn:aws:iam::123456789012:user/forged"
    _write_signed(aws, record, "run2")
    ok, lines = tool.audit(bucket=ARCHIVE, table="avd-ledger", public_key=fake.public_key(), s3=boto3.client("s3"))
    assert not ok and any(line.startswith("BREAK") and "run2" in line for line in lines)


def test_the_local_p256_check_agrees_with_a_reference_implementation():
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import Prehashed

    fake, tool = _LocalKms(), _tool()
    digest = hashlib.sha256(b"payload").digest()
    signature = fake._key.sign(digest, ec.ECDSA(Prehashed(hashes.SHA256())))
    assert tool.ecdsa_p256_verify(fake.public_key(), digest, signature) is True
    assert tool.ecdsa_p256_verify(fake.public_key(), hashlib.sha256(b"other").digest(), signature) is False
    assert tool.ecdsa_p256_verify(_LocalKms().public_key(), digest, signature) is False
    assert tool.ecdsa_p256_verify(fake.public_key(), digest, b"not a signature") is False


def test_the_audit_tool_reports_an_edited_middle_record(aws, ledger, signing):
    _three(aws, ledger)
    record = _signed(aws, "run2")
    record["payload"]["approver"] = "arn:aws:iam::123456789012:user/forged"
    _write_signed(aws, record, "run2")
    ok, lines = _audit(signing[1])
    assert not ok
    assert any(line.startswith("BREAK") and "run2" in line for line in lines)


def test_the_audit_tool_reports_a_removed_middle_record(aws, ledger, signing):
    _three(aws, ledger)
    aws.delete_object(Bucket=ARCHIVE, Key=SIGNED.format(run="run2"))
    ok, lines = _audit(signing[1])
    assert not ok and any(line.startswith("BREAK") for line in lines)


def test_the_audit_tool_reports_a_removed_last_record(aws, ledger, signing):
    _three(aws, ledger)
    aws.delete_object(Bucket=ARCHIVE, Key=SIGNED.format(run="run3"))
    ok, lines = _audit(signing[1])
    assert not ok and any("chain head" in line for line in lines)


def test_the_audit_tool_reports_an_edited_manifest(aws, ledger, signing):
    _three(aws, ledger)
    aws.put_object(Bucket=ARCHIVE, Key="manifests/run1.json", Body=b'{"runId": "run1", "extra": 1}')
    ok, lines = _audit(signing[1])
    assert not ok and any(line.startswith("BREAK") and "manifest" in line for line in lines)


# ---- resume: a run approved again by a new execution ---------------------------------------------
CLAIM2 = "arn:aws:states:ap-northeast-1:123456789012:execution:avd-archive:exec-2"
ROUND2 = "manifests/run1/resume-2-approval-signed.json"


def _resume_approve(aws, ledger, execution=CLAIM2, run="run1"):
    """What the second execution of ``resume`` finds: the item put back to VERIFIED, the manifests in place."""
    ledger.update(run, "docs/a.txt", L.VERIFIED)
    return approval.approve(
        RuntimeConfig.from_env(),
        {
            "runId": run,
            "approval": {"approved": True, "approver": APPROVER},
            "requestedBy": STARTER,
            "bucket": ARCHIVE,
            "itemsKey": f"manifests/{run}-items.json",
            "manifestKey": f"manifests/{run}.json",
            "executionArn": execution,
        },
        ledger=ledger,
    )


def test_a_resumed_run_is_approved_again_in_a_new_round_of_the_same_chain(aws, ledger, signing, lambda_context):
    _approve(aws, ledger)
    first = _signed(aws)
    out = _resume_approve(aws, ledger)
    assert out["approved"] is True and out["marked"] == 1
    second = json.loads(aws.get_object(Bucket=ARCHIVE, Key=ROUND2)["Body"].read())
    assert second["payload"]["executionArn"] == CLAIM2
    assert second["payload"]["prevSignature"] == first["signature"]
    assert _signed(aws) == first  # the first round is untouched
    item = ledger.get("run1", "docs/a.txt")
    assert item["approvalSigKey"] == ROUND2 and item["approvalPayloadSha256"] == second["payloadSha256"]
    assert ledger.get("#CHAIN", "head")["signature"] == second["signature"]
    assert _delete(lambda_context, claim=CLAIM2)["outcome"] == "DELETED"
    assert not _exists(aws)


def test_a_retried_resume_approval_reuses_its_round(aws, ledger, signing):
    _approve(aws, ledger)
    _resume_approve(aws, ledger)
    before = json.loads(aws.get_object(Bucket=ARCHIVE, Key=ROUND2)["Body"].read())
    out = _resume_approve(aws, ledger)  # the same execution again
    assert out["approved"] is True
    assert json.loads(aws.get_object(Bucket=ARCHIVE, Key=ROUND2)["Body"].read()) == before
    assert "Contents" not in aws.list_objects_v2(Bucket=ARCHIVE, Prefix="manifests/run1/resume-3")
    assert ledger.get("#CHAIN", "head")["signature"] == before["signature"]


def test_a_third_execution_takes_round_three(aws, ledger, signing):
    _approve(aws, ledger)
    _resume_approve(aws, ledger)
    _resume_approve(aws, ledger, execution=CLAIM + "-3")
    assert ledger.get("run1", "docs/a.txt")["approvalSigKey"] == "manifests/run1/resume-3-approval-signed.json"


def test_the_old_round_does_not_cover_the_new_execution(aws, ledger, signing, lambda_context):
    """The item names round 2 but carries execution 1's stamp: the signed record of round 2 disagrees."""
    _approve(aws, ledger)
    _resume_approve(aws, ledger)
    ledger.update("run1", "docs/a.txt", L.APPROVED, approvalExecutionArn=CLAIM)
    assert _delete(lambda_context, claim=CLAIM)["status"] == "approval signature invalid"
    assert _exists(aws)


@pytest.mark.parametrize(
    "sig_key",
    [
        "manifests/run2-approval-signed.json",  # another run's first round
        "manifests/run2/resume-2-approval-signed.json",  # another run's later round
        "manifests/run1/resume-1-approval-signed.json",  # round 1 has one key only
        "manifests/run1/resume-02-approval-signed.json",
        "manifests/run1/resume-999-approval-signed.json",
        "manifests/run1/../run2/resume-2-approval-signed.json",
        "manifests/run1/resume-2-approval-signed.json.bak",
    ],
)
def test_an_item_cannot_name_a_record_of_another_run_or_an_invented_round(
    aws, ledger, signing, lambda_context, sig_key
):
    _approve(aws, ledger)
    _approve(aws, ledger, run="run2", execution=CLAIM + "-b", keys=("docs/b.txt",))
    other = json.loads(aws.get_object(Bucket=ARCHIVE, Key=SIGNED.format(run="run2"))["Body"].read())
    aws.put_object(Bucket=ARCHIVE, Key=sig_key, Body=json.dumps(other).encode())
    ledger.update(
        "run1", "docs/a.txt", L.APPROVED, approvalSigKey=sig_key, approvalPayloadSha256=other["payloadSha256"]
    )
    assert _delete(lambda_context)["status"] == "approval signature invalid"
    assert _exists(aws)


def test_signed_key_rounds_cannot_collide_with_any_run_id():
    from shared.archive_verify.approval_sign import is_signed_key_of, signed_key
    from shared.archive_verify.plan import valid_run_id

    assert signed_key("r1") == "manifests/r1-approval-signed.json"  # the bytes every older record has
    assert signed_key("r1", 2) == "manifests/r1/resume-2-approval-signed.json"
    assert is_signed_key_of("r1", signed_key("r1", 7)) and not is_signed_key_of("r2", signed_key("r1", 7))
    # a run id has no "/", so the later rounds are outside every run id's first-round key space
    with pytest.raises(Exception):
        valid_run_id("r1/resume-2")


def test_a_run_that_was_approved_fifty_times_must_use_a_new_run_id(aws, ledger, signing):
    _approve(aws, ledger)
    for n in range(2, 51):
        _resume_approve(aws, ledger, execution=f"{CLAIM}-{n}")
    with pytest.raises(Exception, match="new runId"):
        _resume_approve(aws, ledger, execution=CLAIM + "-51")
    assert ledger.get("run1", "docs/a.txt")["status"] == L.VERIFIED


def test_the_audit_tool_accepts_a_chain_with_a_resume_round(aws, ledger, signing):
    _approve(aws, ledger)
    _approve(aws, ledger, run="run2", execution=CLAIM + "-b", keys=("docs/b.txt",))
    _resume_approve(aws, ledger)
    ok, lines = _audit(signing[1])
    assert ok, lines
    assert len(lines) == 4  # 3 records + the chain head


def _prepare_and_approve(ledger, execution, run="run1"):
    """The two steps a run goes through, with the keys ``prepare`` chose handed to ``approve`` as the state machine does."""
    prepared = approval.prepare(RuntimeConfig.from_env(), {"runId": run, "dryRun": False}, ledger)
    out = approval.approve(
        RuntimeConfig.from_env(),
        {
            "runId": run,
            "approval": {"approved": True, "approver": APPROVER},
            "requestedBy": STARTER,
            "bucket": prepared["bucket"],
            "itemsKey": prepared["itemsKey"],
            "manifestKey": prepared["manifestKey"],
            "manifestSha256": prepared["manifestSha256"],
            "executionArn": execution,
        },
        ledger=ledger,
    )
    return prepared, out


def _interrupted_run(aws, ledger):
    """Approve two files, delete one, stop; the other goes back to VERIFIED as ``reconcile`` does on resume."""
    for k in ("docs/a.txt", "docs/b.txt"):
        _put_verified(aws, ledger, key=k, body=k.encode())
    first, out = _prepare_and_approve(ledger, CLAIM)
    assert out["approved"] is True
    ledger.update("run1", "docs/a.txt", L.DELETED)
    ledger.update("run1", "docs/b.txt", L.VERIFIED)
    return first


def test_the_audit_tool_accepts_a_run_that_was_stopped_and_resumed(aws, ledger, signing):
    """The measured case: approve 2 files, delete 1, resume, approve again. Round 1 was found BROKEN
    because the resume's prepare rewrote the manifest round 1 had signed."""
    first = _interrupted_run(aws, ledger)
    second, out = _prepare_and_approve(ledger, CLAIM2)
    assert out["approved"] is True and out["marked"] == 1
    assert second["count"] == 1
    ok, lines = _audit(signing[1])
    assert ok, lines
    assert len(lines) == 3  # 2 records + the chain head
    # each record names the manifest of its own round; the first round's manifest is still the 2-file one
    assert (
        second["manifestKey"] == "manifests/run1/resume-2.json"
        and second["itemsKey"] == "manifests/run1/resume-2-items.json"
    )
    assert second["manifestKey"] != first["manifestKey"]
    assert json.loads(aws.get_object(Bucket=ARCHIVE, Key=first["manifestKey"])["Body"].read())["totalBytes"] == 2 * len(
        "docs/a.txt"
    )
    assert _signed(aws)["payload"]["manifestKey"] == first["manifestKey"]
    assert (
        json.loads(aws.get_object(Bucket=ARCHIVE, Key=ROUND2)["Body"].read())["payload"]["manifestKey"]
        == second["manifestKey"]
    )


def test_the_audit_tool_still_finds_a_changed_manifest_of_a_resume_round(aws, ledger, signing):
    _interrupted_run(aws, ledger)
    second, _ = _prepare_and_approve(ledger, CLAIM2)
    aws.put_object(Bucket=ARCHIVE, Key=second["manifestKey"], Body=b'{"runId": "run1", "files": []}')
    ok, lines = _audit(signing[1])
    assert not ok and any(line.startswith("BREAK") and "manifest differs" in line for line in lines)


def test_a_retried_prepare_of_the_same_round_writes_the_same_keys(aws, ledger, signing):
    _interrupted_run(aws, ledger)
    a = approval.prepare(RuntimeConfig.from_env(), {"runId": "run1", "dryRun": False}, ledger)
    b = approval.prepare(RuntimeConfig.from_env(), {"runId": "run1", "dryRun": False}, ledger)
    assert a["manifestKey"] == b["manifestKey"] == "manifests/run1/resume-2.json"


def test_prepare_without_a_signed_record_keeps_the_first_round_keys(aws, ledger, signing):
    _put_verified(aws, ledger)
    prepared = approval.prepare(RuntimeConfig.from_env(), {"runId": "run1", "dryRun": False}, ledger)
    assert prepared["manifestKey"] == "manifests/run1.json" and prepared["itemsKey"] == "manifests/run1-items.json"


# ---- transient errors on the signing side, and one read of the manifest --------------------------
def _throttle(monkeypatch, operation, code):
    real = botocore.client.BaseClient._make_api_call

    def fail(self, operation_name, kwargs):
        if operation_name == operation:
            raise ClientError({"Error": {"Code": code, "Message": "slow"}}, operation)
        return real(self, operation_name, kwargs)

    monkeypatch.setattr(botocore.client.BaseClient, "_make_api_call", fail)


def test_a_throttled_kms_sign_is_a_retryable_error_and_approves_nothing(aws, ledger, signing, monkeypatch):
    from shared.archive_verify.approval_sign import ApprovalCheckUnavailable

    _throttle(monkeypatch, "Sign", "ThrottlingException")
    with pytest.raises(ApprovalCheckUnavailable):
        _approve(aws, ledger)
    assert ledger.get("run1", "docs/a.txt")["status"] == L.VERIFIED


def test_a_slow_down_reading_the_existing_record_is_a_retryable_error(aws, ledger, signing, monkeypatch):
    from shared.archive_verify.approval_sign import ApprovalCheckUnavailable, existing_record

    _throttle(monkeypatch, "GetObject", "SlowDown")
    with pytest.raises(ApprovalCheckUnavailable):
        existing_record(ARCHIVE, "run1")


def test_an_access_denied_signing_error_is_still_a_plain_error(aws, ledger, signing, monkeypatch):
    from shared.archive_verify.approval_sign import ApprovalCheckUnavailable

    _throttle(monkeypatch, "Sign", "AccessDeniedException")
    with pytest.raises(ClientError) as e:
        _approve(aws, ledger)
    assert not isinstance(e.value, ApprovalCheckUnavailable)


def test_the_manifest_is_read_once_and_the_digest_checked_is_the_digest_signed(aws, ledger, signing, monkeypatch):
    from shared.archive_verify import approval_sign as S

    _put_verified(aws, ledger)
    body = json.dumps({"runId": "run1"}).encode()
    aws.put_object(Bucket=ARCHIVE, Key="manifests/run1.json", Body=body)
    aws.put_object(Bucket=ARCHIVE, Key="manifests/run1-items.json", Body=json.dumps([{"key": "docs/a.txt"}]).encode())
    reads = []
    real = S.manifest_sha256

    def counting(bucket, key, session=None):
        reads.append(key)
        return real(bucket, key, session)

    monkeypatch.setattr(S, "manifest_sha256", counting)
    digest = hashlib.sha256(body).hexdigest()
    out = approval.approve(
        RuntimeConfig.from_env(),
        {
            "runId": "run1",
            "approval": {"approved": True, "approver": APPROVER},
            "requestedBy": STARTER,
            "bucket": ARCHIVE,
            "itemsKey": "manifests/run1-items.json",
            "manifestKey": "manifests/run1.json",
            "manifestSha256": digest,
            "executionArn": CLAIM,
        },
        ledger=ledger,
    )
    assert out["approved"] is True
    assert reads == ["manifests/run1.json"]
    assert _signed(aws)["payload"]["manifestSha256"] == digest
