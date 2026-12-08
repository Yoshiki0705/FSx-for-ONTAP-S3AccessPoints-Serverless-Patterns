#!/usr/bin/env python3
"""Audit the signed approval records of this pattern: signatures, chain order and manifests.

The delete function checks one approval at the moment it deletes. This tool checks all of them, after
the fact, so a record that was edited or removed since is found even when nothing was deleted under it.

    python3 tools/verify_approval_chain.py --bucket <archive-bucket> --table <ledger-table> \\
        --key-id <ApprovalSigningKeyId or alias>

For every ``manifests/*-approval-signed.json`` it checks, in chain order (each record names the signature of
the one before it; ``approvedAt`` is not used, because two approvals a few milliseconds apart can be chained
in the opposite order):

* the signature verifies (``kms:Verify``, or locally with ``--offline-public-key``)
* ``prevSignature`` equals the signature of the record before it ("" for the first)
* ``manifestSha256`` equals the SHA-256 of the manifest object as stored now. The manifest is the one
  the record names in ``manifestKey``: ``manifests/<runId>.json`` for the first round, and
  ``manifests/<runId>/resume-<n>.json`` for a resume round, so each round is checked against its own manifest
* for each file the record lists, the ledger item still has the size, ETag and checksums that were signed
  (an item approved again in a later round is compared with the later record)
and at the end that the last signature equals the chain head in the ledger.

It prints one line per record (``OK`` or ``BREAK``) and exits 1 when any check fails. A record that was
never written because the signing step failed cannot be found here; compare the ``kms:Sign`` events in
CloudTrail with the record count (see the README).

``--offline-public-key`` takes the key from ``aws kms get-public-key`` as DER, PEM or base64 text, so the
signatures can be checked with no ``kms:Verify`` call (and without the KMS service being reachable).
The ECDSA P-256 check below is the standard algorithm in plain Python, because this repository's tools
use the standard library and boto3 only.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
from pathlib import Path

import boto3
from boto3.dynamodb.types import TypeDeserializer
from botocore.exceptions import ClientError

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from shared.archive_verify import approval_sign as S  # noqa: E402
from shared.archive_verify.ledger import CHAIN_KEY, CHAIN_RUN_ID  # noqa: E402
from shared.archive_verify.runtime import MANIFEST_PREFIX  # noqa: E402

_DESERIALIZER = TypeDeserializer()
# NIST P-256 (secp256r1)
_P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
_N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
_B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
_G = (
    0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296,
    0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5,
)


def _add(p, q):
    if p is None:
        return q
    if q is None:
        return p
    (x1, y1), (x2, y2) = p, q
    if x1 == x2 and (y1 + y2) % _P == 0:
        return None
    if p == q:
        lam = (3 * x1 * x1 - 3) * pow(2 * y1, -1, _P) % _P
    else:
        lam = (y2 - y1) * pow(x2 - x1, -1, _P) % _P
    x3 = (lam * lam - x1 - x2) % _P
    return x3, (lam * (x1 - x3) - y1) % _P


def _mul(k, point):
    result = None
    while k:
        if k & 1:
            result = _add(result, point)
        point = _add(point, point)
        k >>= 1
    return result


def _der_read(data: bytes, pos: int, tag: int) -> tuple[bytes, int]:
    if data[pos] != tag:
        raise ValueError("unexpected DER tag")
    length, pos = data[pos + 1], pos + 2
    if length & 0x80:
        n = length & 0x7F
        length, pos = int.from_bytes(data[pos : pos + n], "big"), pos + n
    return data[pos : pos + length], pos + length


def public_point(public_key: bytes) -> tuple[int, int]:
    """The (x, y) of an uncompressed P-256 point, from a SubjectPublicKeyInfo DER."""
    point = public_key[-65:]
    if len(point) != 65 or point[0] != 4:
        raise ValueError("not an uncompressed P-256 public key")
    x, y = int.from_bytes(point[1:33], "big"), int.from_bytes(point[33:], "big")
    if (y * y - (x * x * x - 3 * x + _B)) % _P:
        raise ValueError("the point is not on the P-256 curve")
    return x, y


def ecdsa_p256_verify(public_key: bytes, digest: bytes, der_signature: bytes) -> bool:
    """Verify an ASN.1 DER ECDSA signature over a 32-byte SHA-256 ``digest``."""
    try:
        body, _ = _der_read(der_signature, 0, 0x30)
        r_bytes, pos = _der_read(body, 0, 0x02)
        s_bytes, _ = _der_read(body, pos, 0x02)
        r, s = int.from_bytes(r_bytes, "big"), int.from_bytes(s_bytes, "big")
        q = public_point(public_key)
    except (ValueError, IndexError):
        return False
    if not (0 < r < _N and 0 < s < _N):
        return False
    w = pow(s, -1, _N)
    point = _add(_mul(int.from_bytes(digest, "big") * w % _N, _G), _mul(r * w % _N, q))
    return point is not None and point[0] % _N == r


def load_public_key(text_or_bytes: bytes) -> bytes:
    """Accept DER, PEM, or base64 text and return the DER."""
    stripped = text_or_bytes.strip()
    if stripped.startswith(b"-----"):
        stripped = b"".join(line for line in stripped.splitlines() if not line.startswith(b"-----"))
    if stripped[:1] == b"\x30":
        return text_or_bytes
    return base64.b64decode(stripped, validate=True)


def _verify_signature(record: dict, kms, key_id: str | None, public_key: bytes | None) -> None:
    if public_key is None:
        S.verify_record(kms, key_id, record)
        return
    try:
        digest = S.payload_digest(record["payload"])
        signature = base64.b64decode(record["signature"], validate=True)
    except (KeyError, TypeError, ValueError) as e:
        raise S.ApprovalSignatureError(f"unreadable signed record: {e}") from e
    if record.get("payloadSha256") != digest.hex():
        raise S.ApprovalSignatureError("payloadSha256 does not match the payload")
    if not ecdsa_p256_verify(public_key, digest, signature):
        raise S.ApprovalSignatureError("signature does not verify")


def _list_signed(s3, bucket: str) -> list[str]:
    keys = []
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=MANIFEST_PREFIX):
        keys += [o["Key"] for o in page.get("Contents", []) if o["Key"].endswith(S.SIGNED_SUFFIX)]
    return keys


def _chain_head(ddb, table: str) -> str | None:
    item = ddb.get_item(
        TableName=table, Key={"runId": {"S": CHAIN_RUN_ID}, "key": {"S": CHAIN_KEY}}, ConsistentRead=True
    ).get("Item")
    return item["signature"]["S"] if item else None


def _in_chain_order(records: list[tuple[str, str, dict]]) -> list[tuple[str, str, dict]]:
    """Order the records by following the chain, not the clock.

    Two approvals made at nearly the same moment can be chained in the opposite order to their
    ``approvedAt`` (the approval takes its time stamp before it wins the conditional write on the chain
    head), so sorting by time reports a break in an intact chain. The walk starts at the record whose
    ``prevSignature`` is "" and takes, each time, the record that names the signature just reached. A record
    the walk does not reach (a fork, a gap, an edited ``prevSignature``) is appended in time order, where
    the ``prevSignature`` check reports it.
    """
    by_time = sorted(records, key=lambda r: (r[0], r[1]))
    successors: dict[str, list[tuple[str, str, dict]]] = {}
    for r in by_time:
        successors.setdefault(str(r[2]["payload"].get("prevSignature")), []).append(r)
    ordered: list[tuple[str, str, dict]] = []
    seen: set[str] = set()
    tip = ""
    while True:
        nxt = next((r for r in successors.get(tip, []) if r[1] not in seen), None)
        if nxt is None:
            break
        ordered.append(nxt)
        seen.add(nxt[1])
        tip = str(nxt[2].get("signature", ""))
        if not tip:
            break
    return ordered + [r for r in by_time if r[1] not in seen]


def _ledger_differences(ddb, table: str, record_key: str, payload: dict) -> list[str]:
    """Compare each file the record lists with its ledger item, as the delete and ingest steps do.

    Only the fields the signature covers are compared (size, ETag and the checksums). An item that names
    another signed record of the same run was approved again in a later round and is compared with that
    record instead. One consistent ``GetItem`` per file, so the audit role needs nothing beyond what it
    already reads.
    """
    run_id = payload.get("runId")
    differing: list[str] = []
    for entry in payload.get("items", []):
        try:
            got = ddb.get_item(
                TableName=table, Key={"runId": {"S": str(run_id)}, "key": {"S": entry["key"]}}, ConsistentRead=True
            ).get("Item")
        except (ClientError, KeyError) as e:
            differing.append(f"ledger unreadable for an item ({type(e).__name__})")
            break
        if got is None:
            differing.append(f"ledger has no item for {entry.get('key')}")
            continue
        row = {k: _DESERIALIZER.deserialize(v) for k, v in got.items()}
        named = row.get("approvalSigKey")
        if named != record_key:
            if not (isinstance(named, str) and S.is_signed_key_of(str(run_id), named)):
                differing.append(f"ledger item {entry['key']} names no signed record of its run")
            continue
        try:
            current = S.item_entry(row)
        except (KeyError, TypeError, ValueError):
            differing.append(f"ledger item {entry['key']} lacks size or ETag")
            continue
        if current != entry:
            differing.append(f"ledger item {entry['key']} differs from the record (size, ETag or checksum)")
    return differing


def audit(
    *,
    bucket: str,
    table: str,
    key_id: str | None = None,
    public_key: bytes | None = None,
    s3=None,
    kms=None,
    ddb=None,
) -> tuple[bool, list[str]]:
    """Return ``(ok, lines)``. ``lines`` has one entry per record, then the chain head check."""
    s3 = s3 or boto3.client("s3")
    ddb = ddb or boto3.client("dynamodb")
    if public_key is None:
        kms = kms or boto3.client("kms")
        if not key_id:
            raise ValueError("--key-id is required unless --offline-public-key is given")
    records = []
    lines: list[str] = []
    ok = True
    for key in _list_signed(s3, bucket):
        try:
            record = json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read())
            records.append((str(record["payload"]["approvedAt"]), key, record))
        except (ClientError, ValueError, KeyError, TypeError) as e:
            lines.append(f"BREAK {key}: unreadable ({type(e).__name__})")
            ok = False
    records = _in_chain_order(records)
    previous = ""
    for approved_at, key, record in records:
        payload = record["payload"]
        label = f"{payload.get('runId', key)} {approved_at}"
        problems = []
        try:
            _verify_signature(record, kms, key_id, public_key)
        except S.ApprovalSignatureError as e:
            problems.append(str(e))
        if payload.get("prevSignature") != previous:
            problems.append("prevSignature is not the signature of the record before it")
        try:
            body = s3.get_object(Bucket=bucket, Key=payload["manifestKey"])["Body"].read()
            actual = hashlib.sha256(body).hexdigest()
            if actual != payload.get("manifestSha256"):
                problems.append("manifest differs from manifestSha256")
        except (ClientError, KeyError) as e:
            problems.append(f"manifest unreadable ({type(e).__name__})")
        problems += _ledger_differences(ddb, table, key, payload)
        if problems:
            ok = False
            lines.append(f"BREAK {label}: " + "; ".join(problems))
        else:
            lines.append(f"OK    {label} approver={payload.get('approver')} files={len(payload.get('items', []))}")
        previous = record.get("signature", "")
    head = _chain_head(ddb, table)
    last = records[-1][2].get("signature", "") if records else None
    if head != last:
        ok = False
        reason = "the ledger has no chain head item" if head is None else "ledger head differs from the last record"
        lines.append(f"BREAK chain head: {reason}")
    else:
        lines.append(f"OK    chain head matches the last record ({len(records)} records)")
    return ok, lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--bucket", required=True, help="archive bucket that holds manifests/")
    parser.add_argument("--table", required=True, help="ledger table name")
    parser.add_argument("--key-id", help="ApprovalSigningKey id, ARN or alias (kms:Verify)")
    parser.add_argument("--offline-public-key", help="file with the public key (DER, PEM or base64); no kms:Verify")
    parser.add_argument("--region")
    args = parser.parse_args(argv)
    public_key = None
    if args.offline_public_key:
        with open(args.offline_public_key, "rb") as f:
            public_key = load_public_key(f.read())
    elif not args.key_id:
        parser.error("--key-id is required unless --offline-public-key is given")
    session = boto3.Session(region_name=args.region)
    ok, lines = audit(
        bucket=args.bucket,
        table=args.table,
        key_id=args.key_id,
        public_key=public_key,
        s3=session.client("s3"),
        kms=None if public_key else session.client("kms"),
        ddb=session.client("dynamodb"),
    )
    print("\n".join(lines))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
