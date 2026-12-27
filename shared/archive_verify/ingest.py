"""The ingest direction: copy objects that already live in a general purpose bucket to the Access Point.

The archive direction starts from files on the volume and ends with a deletion. This direction starts from
objects in a bucket and ends with a file on the volume; it deletes nothing. The ledger items carry
``direction == "INGEST"`` and statuses of their own (see ``shared/archive_verify/ledger.py``), so an ingest
item can never be selected by the delete step.

* ``validate_ingest_input``  the start input
* ``select_candidates``      the objects to ingest, from the source bucket (not from the ledger)
* ``verify_ingested``        read the copy back through the Access Point and compare it with the source
                             checksum recorded at listing time (or computed from the source)
"""

from __future__ import annotations

import base64
import binascii
from concurrent.futures import ThreadPoolExecutor

from botocore.exceptions import ClientError

from shared.archive_verify import ledger as L
from shared.archive_verify.checksums import FileDigest, hash_stream
from shared.archive_verify.ledger import Ledger
from shared.archive_verify.plan import (
    ACCESS_POINT_UPLOAD_LIMIT_BYTES,
    DEFAULT_THRESHOLD_BYTES,
    RESTORE_TIERS,
    valid_run_id,
)
from shared.archive_verify.reapply import attrs_from_s3_metadata
from shared.exceptions import InvalidInput
from shared.s3ap_helper import S3ApHelper

DEFAULT_MAX_FILES = 100
MAX_FILES_CEILING = 1000
READ_CHUNK_BYTES = 16 * 1024 * 1024
_NEEDS_RESTORE = ("GLACIER", "DEEP_ARCHIVE")
_NOT_FOUND = ("404", "NoSuchKey", "NotFound")

# How the expected digest of an item was obtained, recorded as ``srcChecksumType``.
FROM_S3_CRC64NVME = "S3_CRC64NVME"
FROM_S3_SHA256 = "S3_SHA256"
COMPUTED = "COMPUTED"


def _safe_key(key: str) -> bool:
    """A key that maps to one file below the Access Point root."""
    return bool(key) and not key.endswith("/") and not key.startswith("/") and ".." not in key.split("/")


def _target_prefix(value) -> str:
    if value is None or value == "":
        return ""
    if not isinstance(value, str) or not _safe_key(value.rstrip("/") + "/x"):
        raise InvalidInput("targetPrefix must be a relative path without '..'")
    return value.rstrip("/") + "/"


def validate_ingest_input(
    event: dict, *, allowed_bucket: str, archive_bucket: str, require_separate_approver: bool
) -> dict:
    """Check the start input of the ingest state machine and apply the defaults.

    ``requireApproval`` defaults to ``true`` (the run waits for a person); ``false`` has to be written as the
    JSON boolean, a string is refused so that a mistyped value cannot switch the approval off.
    """
    run_id = valid_run_id(event.get("runId", ""))
    if not allowed_bucket:
        raise InvalidInput("ingest is not enabled: the stack parameter IngestSourceBucketName is empty")
    source = event.get("sourceBucket")
    if not isinstance(source, str) or source != allowed_bucket:
        raise InvalidInput("sourceBucket must be the bucket the stack was deployed for (IngestSourceBucketName)")
    if source == archive_bucket:
        raise InvalidInput("the archive bucket cannot be an ingest source")
    keys, prefix = event.get("keys"), event.get("prefix")
    if bool(keys) == bool(prefix):
        raise InvalidInput("give exactly one of keys or prefix")
    if keys is not None and (not isinstance(keys, list) or not all(isinstance(k, str) for k in keys)):
        raise InvalidInput("keys must be a list of strings")
    if prefix is not None and not isinstance(prefix, str):
        raise InvalidInput("prefix must be a string")
    tier = event.get("tier", "Bulk")
    if tier not in RESTORE_TIERS:
        raise InvalidInput(f"tier must be one of {RESTORE_TIERS}")
    days = event.get("days", 7)
    if not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= 365:
        raise InvalidInput("days must be an integer between 1 and 365")
    require_approval = event.get("requireApproval", True)
    if not isinstance(require_approval, bool):
        raise InvalidInput("requireApproval must be the JSON boolean true or false")
    max_files = event.get("maxFiles", DEFAULT_MAX_FILES)
    if not isinstance(max_files, int) or isinstance(max_files, bool) or not 1 <= max_files <= MAX_FILES_CEILING:
        raise InvalidInput(f"maxFiles must be an integer between 1 and {MAX_FILES_CEILING}")
    requested_by = event.get("requestedBy") or ""
    if not isinstance(requested_by, str):
        raise InvalidInput("requestedBy must be a string")
    requested_by = requested_by.strip()
    if require_approval and require_separate_approver and not requested_by:
        raise InvalidInput("requestedBy (the ARN of the principal that starts the run) is required with approval")
    return {
        "runId": run_id,
        "sourceBucket": source,
        "keys": keys or [],
        "prefix": prefix or "",
        "targetPrefix": _target_prefix(event.get("targetPrefix")),
        "tier": tier,
        "days": days,
        "requireApproval": require_approval,
        "maxFiles": max_files,
        "requestedBy": requested_by,
    }


def source_checksum(head: dict) -> dict:
    """The expected digest the source object already carries, as ledger attributes (or ``{}``).

    Only a whole-object checksum is usable: CRC64NVME is always whole-object; a SHA-256 is whole-object for
    a single-part upload and a checksum of part checksums (COMPOSITE) for a multipart one, which cannot be
    compared with the SHA-256 of the file.
    """
    if head.get("ChecksumCRC64NVME"):
        return {"crc64nvme": head["ChecksumCRC64NVME"], "srcChecksumType": FROM_S3_CRC64NVME}
    sha = head.get("ChecksumSHA256")
    if sha and head.get("ChecksumType") != "COMPOSITE":
        try:
            return {"sha256": base64.b64decode(sha, validate=True).hex(), "srcChecksumType": FROM_S3_SHA256}
        except (binascii.Error, ValueError):
            return {}
    return {}


def _candidate(req: dict, key: str, head: dict, threshold: int) -> dict:
    size = int(head["ContentLength"])
    storage_class = head.get("StorageClass") or "STANDARD"
    needs_restore = storage_class in _NEEDS_RESTORE or bool(head.get("ArchiveStatus"))
    item = {
        "key": req["targetPrefix"] + key,
        "sourceBucket": req["sourceBucket"],
        "sourceKey": key,
        "size": size,
        "etag": head["ETag"],
        "storageClass": storage_class,
        "needsRestore": needs_restore,
        "isLarge": size > threshold,
        "oversize": size > ACCESS_POINT_UPLOAD_LIMIT_BYTES,
        "attrs": attrs_from_s3_metadata(head.get("Metadata")),
        **source_checksum(head),
    }
    return item


def select_candidates(s3, req: dict, threshold: int = DEFAULT_THRESHOLD_BYTES) -> tuple[list[dict], dict]:
    """The objects to ingest and the counts of what was left out. Reads the source bucket only."""
    exclusions = {"folderMarkers": 0, "unsafeKeys": 0, "notFound": 0, "truncatedAtMaxFiles": 0}
    keys: list[str] = []
    if req["keys"]:
        wanted = list(dict.fromkeys(req["keys"]))
        keys = wanted
    else:
        paginator = s3.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=req["sourceBucket"], Prefix=req["prefix"]):
            keys.extend(o["Key"] for o in page.get("Contents", []))
    usable = []
    for key in keys:
        if key.endswith("/"):
            exclusions["folderMarkers"] += 1
        elif not _safe_key(key) or not _safe_key(req["targetPrefix"] + key):
            exclusions["unsafeKeys"] += 1
        else:
            usable.append(key)
    if len(usable) > req["maxFiles"]:
        exclusions["truncatedAtMaxFiles"] = len(usable) - req["maxFiles"]
        usable = usable[: req["maxFiles"]]

    def head(key: str):
        try:
            return key, s3.head_object(Bucket=req["sourceBucket"], Key=key, ChecksumMode="ENABLED")
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") in _NOT_FOUND:
                return key, None
            raise

    with ThreadPoolExecutor(max_workers=8) as pool:
        heads = list(pool.map(head, usable))
    items = []
    for key, h in heads:
        if h is None:
            exclusions["notFound"] += 1
        else:
            items.append(_candidate(req, key, h, threshold))
    return sorted(items, key=lambda i: i["key"]), exclusions


def source_digest(s3, bucket: str, key: str, etag: str) -> FileDigest:
    """Hash the source object. The read fails (``PreconditionFailed``) if the object changed since listing."""
    body = s3.get_object(Bucket=bucket, Key=key, IfMatch=etag)["Body"]
    return hash_stream(body.iter_chunks(READ_CHUNK_BYTES))


def expected_digests(item: dict) -> tuple[str | None, str | None]:
    """``(sha256_hex, crc64nvme_b64)`` the ledger holds for an ingest item; either may be missing."""
    return item.get("sha256"), item.get("crc64nvme")


def compare_ingested(item: dict, digest: FileDigest) -> tuple[bool, str]:
    """``(ok, reason)`` for the digest of the file read back from the Access Point."""
    sha, crc = expected_digests(item)
    if not sha and not crc:
        return False, "no expected checksum is recorded for the source object"
    if int(item["size"]) != digest.size:
        return False, f"size differs: copy={digest.size} source={item['size']}"
    if sha and sha != digest.sha256_hex:
        return False, "SHA-256 of the copy differs from the source"
    if crc and crc != digest.crc64nvme_b64:
        return False, "CRC64NVME of the copy differs from the source"
    return True, "match"


def record_source_digest(s3, ledger: Ledger, run_id: str, key: str) -> dict:
    """Compute the source digest of an item that carries no usable S3 checksum and store it in the ledger."""
    item = ledger.get(run_id, key)
    if item is None:
        raise InvalidInput(f"no ledger item for {key!r} in run {run_id!r}")
    if any(expected_digests(item)):
        return {"key": key, "srcChecksumType": item.get("srcChecksumType"), "computed": False}
    digest = source_digest(s3, item["sourceBucket"], item["sourceKey"], item["etag"])
    ledger.update(
        run_id,
        key,
        item["status"],
        only_if_status=item["status"],
        sha256=digest.sha256_hex,
        crc64nvme=digest.crc64nvme_b64,
        srcChecksumType=COMPUTED,
    )
    return {"key": key, "srcChecksumType": COMPUTED, "computed": True}


def verify_ingested(helper: S3ApHelper, s3, ledger: Ledger, run_id: str, key: str) -> dict:
    """Read the copy back through the Access Point and compare it with the source checksum.

    The expected digest is the one recorded at listing time (the S3 checksum of the source object) or, when
    the source had none, the digest computed before the copy. If neither is in the ledger (a file above the
    Lambda threshold, copied by Fargate), the source is hashed here, under the same ETag the copy was made
    from. Moves the ledger item from ``INGESTED`` to ``INGEST_VERIFIED`` or ``INGEST_MISMATCH``.
    """
    item = ledger.get(run_id, key)
    if item is None or item.get("direction") != L.DIRECTION_INGEST:
        return {"key": key, "status": L.INGEST_MISMATCH, "reason": "no ingest ledger item"}
    extra: dict = {}
    if not any(expected_digests(item)):
        computed = source_digest(s3, item["sourceBucket"], item["sourceKey"], item["etag"])
        item = {**item, "sha256": computed.sha256_hex, "crc64nvme": computed.crc64nvme_b64}
        extra = {"sha256": computed.sha256_hex, "crc64nvme": computed.crc64nvme_b64, "srcChecksumType": COMPUTED}
    digest = hash_stream(helper.streaming_download(key, READ_CHUNK_BYTES))
    ok, reason = compare_ingested(item, digest)
    status = L.INGEST_VERIFIED if ok else L.INGEST_MISMATCH
    ledger.update(
        run_id,
        key,
        status,
        only_if_status=L.INGESTED,
        verifiedAt=L.now_iso(),
        verifyReason=reason,
        **extra,
    )
    return {"key": key, "status": status, "reason": reason}
