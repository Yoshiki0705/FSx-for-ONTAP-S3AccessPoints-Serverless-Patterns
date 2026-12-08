"""Signed, chained approval records.

The approval step records who approved a run in the ledger and in a manifest. Both are plain data: a
principal that can write to the table or the bucket can change them, and the delete step would act on
the change. This module makes the approval checkable. It follows the shape of CloudTrail log file
integrity validation, where each hourly digest file is signed and the signature covers the previous
digest's signature, so a missing or edited file breaks the chain:

* the approval step builds a canonical JSON payload (who approved, when, which manifest by SHA-256, which
  files with their size, ETag and checksum, and the previous record's signature), SHA-256s it, and asks an
  AWS KMS asymmetric key (``ECC_NIST_P256``, ``ECDSA_SHA_256``) to sign the digest. Only the approval
  function's role can call ``kms:Sign``
* the signed record is ``manifests/<runId>-approval-signed.json``. A run that is resumed is approved again
  by a new execution; that approval is a new record at ``manifests/<runId>/resume-<n>-approval-signed.json``
  (``n`` from 2), chained to the head like any other, and it names its own manifest,
  ``manifests/<runId>/resume-<n>.json``, so the manifest of an earlier round is not rewritten. A run id cannot contain ``/``, so no other run can
  write to those keys. A ledger item ``#CHAIN``/``head`` holds
  the latest signature and is advanced with a conditional write, so two approvals cannot both extend the
  same predecessor
* the delete step verifies the record with ``kms:Verify`` and compares it with the ledger item before it
  deletes anything

What this does not cover: a principal that can call ``kms:Sign`` can sign a new record, and a principal
that can delete the whole account removes the evidence with it. See the pattern README.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
from typing import Any

import boto3
from botocore.exceptions import ClientError

from shared.archive_verify.ledger import Ledger
from shared.archive_verify.runtime import MANIFEST_PREFIX, get_json, put_json

logger = logging.getLogger(__name__)

PAYLOAD_VERSION = 1
SIGNING_ALGORITHM = "ECDSA_SHA_256"
SIGNED_SUFFIX = "-approval-signed.json"
MAX_APPROVAL_ROUNDS = 50
MAX_CHAIN_ATTEMPTS = 10
INVALID_STATUS = "approval signature invalid"


# AWS error codes that mean "try again", not "the signature is wrong". KMS and S3 name them differently.
TRANSIENT_CODES = frozenset(
    {
        "ThrottlingException",
        "Throttling",
        "KMSInternalException",
        "DependencyTimeoutException",
        "InternalFailure",
        "InternalError",
        "ServiceUnavailable",
        "SlowDown",
        "RequestTimeout",
        "RequestTimeoutException",
        "RequestLimitExceeded",
        "500",
        "503",
    }
)


class ApprovalSignatureError(Exception):
    """A signed approval record is missing, altered, or does not match the ledger."""


class ApprovalCheckUnavailable(Exception):
    """A check that gates a delete could not be made now (KMS, S3 or Step Functions answered "try again").

    This is raised, not returned, so that Step Functions retries the task. Nothing is deleted meanwhile.
    It is deliberately a different type from ``ApprovalSignatureError``: a signature that does not verify is
    a verdict about the approval, a throttled call is not.
    """


def is_transient(error: ClientError) -> bool:
    return error.response.get("Error", {}).get("Code", "") in TRANSIENT_CODES


class ChainConflictError(Exception):
    """The chain head kept moving; the approval was not recorded."""


def check_payload_version(payload: dict) -> None:
    """Raise ``ApprovalSignatureError`` for a payload written by a version this code does not read."""
    if payload.get("version") != PAYLOAD_VERSION:
        raise ApprovalSignatureError(f"unsupported payload version {payload.get('version')!r}")


def signed_key(run_id: str, round_no: int = 1) -> str:
    """Round 1 is the key every record had before resume was signed; later rounds sit below ``<runId>/``.

    Both end with ``SIGNED_SUFFIX``, so the audit tool lists them with the rest. A run id matches
    ``[A-Za-z0-9._-]`` and cannot contain ``/``, so a later round cannot be another run's round 1.
    """
    if round_no == 1:
        return f"{MANIFEST_PREFIX}{run_id}{SIGNED_SUFFIX}"
    return f"{MANIFEST_PREFIX}{run_id}/resume-{round_no}{SIGNED_SUFFIX}"


def manifest_keys(run_id: str, round_no: int = 1) -> tuple[str, str]:
    """``(manifest key, item list key)`` of one round of a run.

    Round 1 keeps the keys every run had. A resumed run is approved again, and the manifest that approval
    covers is written to its own keys below ``<runId>/``, so the manifest an earlier signed record names is
    never rewritten. The keys of a round are the same on a retry of ``prepare``.
    """
    if round_no == 1:
        return f"{MANIFEST_PREFIX}{run_id}.json", f"{MANIFEST_PREFIX}{run_id}-items.json"
    return (
        f"{MANIFEST_PREFIX}{run_id}/resume-{round_no}.json",
        f"{MANIFEST_PREFIX}{run_id}/resume-{round_no}-items.json",
    )


def is_signed_key_of(run_id: str, sig_key: str) -> bool:
    """True when ``sig_key`` is a signed-record key of this run, in any round."""
    if sig_key == signed_key(run_id):
        return True
    m = re.fullmatch(re.escape(f"{MANIFEST_PREFIX}{run_id}/resume-") + r"([0-9]+)" + re.escape(SIGNED_SUFFIX), sig_key)
    return bool(m) and 2 <= int(m.group(1)) <= MAX_APPROVAL_ROUNDS and sig_key == signed_key(run_id, int(m.group(1)))


def canonical_bytes(payload: Any) -> bytes:
    """Sorted keys, no whitespace, UTF-8. Floats are refused: their text form is not stable."""

    def reject_floats(value: Any) -> None:
        if isinstance(value, float):
            raise ValueError("floats are not allowed in a signed payload")
        if isinstance(value, dict):
            for v in value.values():
                reject_floats(v)
        elif isinstance(value, list):
            for v in value:
                reject_floats(v)

    reject_floats(payload)
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode(
        "utf-8"
    )


def payload_digest(payload: Any) -> bytes:
    return hashlib.sha256(canonical_bytes(payload)).digest()


def item_entry(ledger_item: dict) -> dict:
    """What the signature records about one file, from its ledger item."""
    return {
        "key": ledger_item["key"],
        "size": int(ledger_item["size"]),
        "etag": ledger_item["etag"],
        "sha256": ledger_item.get("sha256"),
        "crc64nvme": ledger_item.get("crc64nvme"),
    }


def build_payload(
    *,
    run_id: str,
    execution_arn: str | None,
    approver: str,
    requested_by: str | None,
    approved_at: str,
    manifest_key: str,
    manifest_sha256: str,
    ledger_items: list[dict],
    prev_signature: str,
    reference: str | None = None,
) -> dict:
    payload = {
        "version": PAYLOAD_VERSION,
        "runId": run_id,
        "executionArn": execution_arn,
        "approver": approver,
        "requestedBy": requested_by or None,
        "approvedAt": approved_at,
        "manifestKey": manifest_key,
        "manifestSha256": manifest_sha256,
        "items": sorted((item_entry(i) for i in ledger_items), key=lambda e: e["key"]),
        "prevSignature": prev_signature,
    }
    if reference:
        # Optional and additive: a record without it has exactly the bytes it had before this field
        # existed, so an older record still verifies, and an older reader ignores the field.
        payload["reference"] = reference
    return payload


def sign_payload(kms, key_id: str, payload: dict) -> dict:
    """Return the record to store: the payload, its digest, the signature and how it was made."""
    digest = payload_digest(payload)
    try:
        signature = kms.sign(KeyId=key_id, Message=digest, MessageType="DIGEST", SigningAlgorithm=SIGNING_ALGORITHM)[
            "Signature"
        ]
    except ClientError as e:
        if is_transient(e):
            raise ApprovalCheckUnavailable(f"kms:Sign: {e.response['Error']['Code']}") from e
        raise
    return {
        "payload": payload,
        "payloadSha256": digest.hex(),
        "signature": base64.b64encode(signature).decode("ascii"),
        "keyId": key_id,
        "signingAlgorithm": SIGNING_ALGORITHM,
    }


def verify_record(kms, key_id: str, record: dict) -> None:
    """Raise ``ApprovalSignatureError`` unless ``record`` is a valid signature of its own payload.

    ``key_id`` is the stack's key, never the ``keyId`` written in the file: the file can be edited.
    """
    try:
        payload, signature = record["payload"], base64.b64decode(record["signature"], validate=True)
        digest = payload_digest(payload)
    except (KeyError, TypeError, ValueError) as e:
        raise ApprovalSignatureError(f"unreadable signed record: {e}") from e
    if record.get("payloadSha256") != digest.hex():
        raise ApprovalSignatureError("payloadSha256 does not match the payload")
    try:
        valid = kms.verify(
            KeyId=key_id,
            Message=digest,
            MessageType="DIGEST",
            Signature=signature,
            SigningAlgorithm=SIGNING_ALGORITHM,
        ).get("SignatureValid", False)
    except ClientError as e:
        if is_transient(e):
            raise ApprovalCheckUnavailable(f"kms:Verify: {e.response['Error']['Code']}") from e
        raise ApprovalSignatureError(f"kms:Verify failed: {e.response['Error']['Code']}") from e
    if valid is not True:
        raise ApprovalSignatureError("signature does not verify")


def manifest_sha256(bucket: str, key: str, session: boto3.Session | None = None) -> str:
    """SHA-256 (hex) of the manifest object's bytes as stored."""
    body = (session or boto3.Session()).client("s3").get_object(Bucket=bucket, Key=key)["Body"].read()
    return hashlib.sha256(body).hexdigest()


def record_approval(
    *,
    ledger: Ledger,
    kms,
    key_id: str,
    bucket: str,
    run_id: str,
    execution_arn: str | None,
    approver: str,
    requested_by: str | None,
    approved_at: str,
    manifest_key: str,
    ledger_items: list[dict],
    session: boto3.Session | None = None,
    reference: str | None = None,
    round_no: int = 1,
    manifest_digest: str | None = None,
) -> dict:
    """Sign the approval, store the record and advance the chain. Returns the ledger attributes to set.

    Raises when the signature cannot be made or the chain cannot be advanced: the caller must then not
    mark anything approved. ``manifest_digest`` is the SHA-256 the caller already checked; passing it signs
    the bytes that were checked instead of reading the manifest a second time.
    """
    digest_of_manifest = manifest_digest or manifest_sha256(bucket, manifest_key, session)
    sig_key = signed_key(run_id, round_no)
    for attempt in range(MAX_CHAIN_ATTEMPTS):
        head = ledger.chain_head()
        prev = head["signature"] if head else ""
        payload = build_payload(
            run_id=run_id,
            execution_arn=execution_arn,
            approver=approver,
            requested_by=requested_by,
            approved_at=approved_at,
            manifest_key=manifest_key,
            manifest_sha256=digest_of_manifest,
            ledger_items=ledger_items,
            prev_signature=prev,
            reference=reference,
        )
        record = sign_payload(kms, key_id, payload)
        put_json(bucket, sig_key, record, session)
        if ledger.advance_chain(prev, record["signature"], run_id, approved_at):
            return {"approvalSigKey": sig_key, "approvalPayloadSha256": record["payloadSha256"]}
        logger.info("approval chain head moved during the approval of %s (attempt %d)", run_id, attempt + 1)
    raise ChainConflictError(f"could not advance the approval chain after {MAX_CHAIN_ATTEMPTS} attempts")


def existing_record(bucket: str, run_id: str, session: boto3.Session | None = None, round_no: int = 1) -> dict | None:
    try:
        return get_json(bucket, signed_key(run_id, round_no), session)
    except ClientError as e:
        if e.response["Error"]["Code"] in ("NoSuchKey", "404"):
            return None
        if is_transient(e):
            raise ApprovalCheckUnavailable(f"signed record: {e.response['Error']['Code']}") from e
        raise


class ApprovalVerifier:
    """Checks, for the delete step, that a ledger item is covered by a valid signed approval.

    A record that verified is kept for the life of the object, with an index of its files by key, so a
    container that deletes many files reads and verifies each record once and finds each file without
    scanning the record. Only a record whose signature verified is kept, so the S3 object being replaced
    afterwards changes nothing about what was verified. The ledger comparison is repeated for every item.
    A record whose digest differs from the one the item names is dropped and read again once, so a
    legitimately re-signed record is not refused for the age of the container.
    """

    def __init__(self, *, kms, key_id: str, bucket: str, session: boto3.Session | None = None):
        self._kms, self._key_id, self._bucket, self._session = kms, key_id, bucket, session
        self._verified: dict[str, dict] = {}
        self._entries: dict[str, dict[str, dict]] = {}

    def _record(self, sig_key: str, *, fresh: bool = False) -> dict:
        if fresh:
            self._verified.pop(sig_key, None)
            self._entries.pop(sig_key, None)
        if sig_key not in self._verified:
            try:
                record = get_json(self._bucket, sig_key, self._session)
            except ClientError as e:
                if is_transient(e):
                    raise ApprovalCheckUnavailable(f"signed record: {e.response['Error']['Code']}") from e
                raise ApprovalSignatureError(f"signed record unreadable: {e.response['Error']['Code']}") from e
            except ValueError as e:
                raise ApprovalSignatureError("signed record is not JSON") from e
            verify_record(self._kms, self._key_id, record)
            check_payload_version(record["payload"])
            self._verified[sig_key] = record
            self._entries[sig_key] = {e.get("key"): e for e in record["payload"].get("items", [])}
        return self._verified[sig_key]

    def check(self, run_id: str, item: dict) -> None:
        """Raise ``ApprovalSignatureError`` unless the signed record covers this ledger item exactly."""
        sig_key = item.get("approvalSigKey")
        if not sig_key or not is_signed_key_of(run_id, sig_key):
            raise ApprovalSignatureError("the item names no signed approval record for its run")
        record = self._record(sig_key)
        if item.get("approvalPayloadSha256") != record["payloadSha256"]:
            record = self._record(sig_key, fresh=True)
        if item.get("approvalPayloadSha256") != record["payloadSha256"]:
            raise ApprovalSignatureError("the item names a different payload digest")
        payload = record["payload"]
        expected = {
            "runId": run_id,
            "approver": item.get("approvedBy"),
            "approvedAt": item.get("approvedAt"),
            "executionArn": item.get("approvalExecutionArn"),
            "requestedBy": item.get("requestedBy"),
            "reference": item.get("approvalReference"),
        }
        for field, value in expected.items():
            if payload.get(field) != value:
                raise ApprovalSignatureError(f"{field} differs from the signed record")
        entry = self._entries[sig_key].get(item.get("key"))
        if entry is None:
            raise ApprovalSignatureError("the file is not listed in the signed record")
        try:
            current = item_entry(item)
        except (KeyError, TypeError, ValueError) as e:
            raise ApprovalSignatureError("the ledger item lacks size or ETag") from e
        if entry != current:
            raise ApprovalSignatureError("size, ETag or checksum differs from the signed record")
