"""Copy files between FSx for ONTAP S3 Access Points and configured S3 buckets, on the server.

Screen 5 of docs/ja/portal-fsx-api-authz-design.md. The copy is S3 ``CopyObject`` for an
object up to 5 GiB and a multipart ``UploadPartCopy`` above it; the data does not pass
through this function.

Why this is not part of ``functions/list-files``: AppSync waits at most 30 seconds for a
resolver, and the measured times for a 6 GiB copy are 24 seconds (Access Point to bucket) and
129 to 223 seconds (bucket to Access Point) (Playbook note "S3 Access Points のサーバー側コピー",
2026-11-24, ap-northeast-1; single runs by ``aws s3 cp``, not an estimate for this function).
So a start action checks everything and returns, and the copy runs in an asynchronous
invocation of this same function with a 15-minute limit. ``list-files`` keeps its 30-second
limit and has no grant on any bucket.

Actions:
    listTargets - the configured buckets (label and key prefix only) and the size limits.
    listBucketObjects - one page of a folder of a configured bucket, for choosing what to copy.
    copyToBucket - a file of the caller's Access Point to one configured bucket.
    copyFromBucket - an object of one configured bucket into the caller's Access Point.
    copyStatus - whether the destination object has appeared, for polling after a start.

Rules, each one tested by removing it:
    * An external caller is refused (``portal_external_policy.is_external``).
    * The path boundary (``portal_path_scope``) applies to the Access Point key, whichever
      direction: the source for ``copyToBucket``, the destination for ``copyFromBucket``.
      ``storage-admin`` is exempt unless the caller also holds ``external``.
    * The caller names a target by its index in the configured list. A bucket name in the
      request is not read. The bucket key is the configured prefix plus the caller's key.
    * The destination must not exist unless ``overwrite`` is true.
    * An object in a Glacier class that has not been restored is refused.
    * Writing to an Access Point is limited to 50 GiB (the documented upload limit).
    * Copying to a bucket above ``BUCKET_COPY_MAX_BYTES_TO_BUCKET`` is refused, because it
      has to finish inside the Lambda's time limit. A multipart copy also stops, and aborts
      its upload, when the time left is shorter than one more part.

What a copy does not carry: owner, mode and modified time. The destination takes the
Access Point's file system user and the time of the copy (measured, same Playbook note).

Environment:
    S3_AP_ALIAS, GROUP_AP_MAPPING, GROUP_PATH_PREFIXES: the same values ``list-files`` reads.
    BUCKET_COPY_TARGETS: JSON list of ``{"bucket", "prefix", "label"}``. Empty: the feature is off.
    BUCKET_COPY_MAX_BYTES_TO_BUCKET: refusal threshold for ``copyToBucket``.
    BUCKET_COPY_STATUS_TABLE: DynamoDB table that records a copy that failed, so ``copyStatus``
        can say so. Empty: a failed copy is only in the audit log and its status stays ``pending``.

Audit: every attempt writes one JSON log line with ``userId``, ``invokedVia`` (set by the
AppSync resolver), ``action``, ``source``, ``destination`` and ``outcome``. A call that did
not arrive through AppSync is logged at warning level. The AWS side of each copy is in
CloudTrail under this function's role (S3 data events, when enabled).
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import time
from dataclasses import dataclass
from typing import Any

import boto3

from shared.exceptions import S3ApHelperError
from shared.portal_external_policy import is_external
from shared.portal_path_scope import allowed_prefixes, reject_key, resolve_ap_alias
from shared.s3ap_helper import (
    COPY_OBJECT_MAX_BYTES,
    DEFAULT_COPY_PART_BYTES,
    S3ApHelper,
    plan_copy_parts,
)

logger = logging.getLogger()
logger.setLevel(logging.INFO)

GiB = 1024**3

# The documented limit for an object written through an Access Point (FSx for ONTAP User
# Guide, "Access points for FSx for ONTAP object API support"; Playbook note, 2026-11-24).
# Documented for uploads, so it also bounds a multipart copy into an Access Point.
ACCESS_POINT_WRITE_MAX_BYTES = 50 * GiB

# Default for copyToBucket. Not a measured limit: the largest measured copy is 6 GiB. It is
# the Access Point write limit reused as a round number, so both directions refuse at the
# same size by default. The time guard in `copy_server_side` is what actually bounds a run.
DEFAULT_MAX_BYTES_TO_BUCKET = 50 * GiB

# Storage classes that need a restore before the object can be copied (measured for
# GLACIER and DEEP_ARCHIVE, Playbook note, 2026-11-24).
ARCHIVE_CLASSES = ("GLACIER", "DEEP_ARCHIVE")
# `ArchiveStatus` of an Intelligent-Tiering object that has moved to an archive tier.
ARCHIVE_STATUSES = ("ARCHIVE_ACCESS", "DEEP_ARCHIVE_ACCESS")

# A start returns the time it accepted the copy; status counts an object as the copy's
# result when it was written after that, less this much clock difference between the two.
STATUS_CLOCK_TOLERANCE_SECONDS = 5

# Entries (objects and sub-folders) in one page of listBucketObjects.
LIST_PAGE_SIZE = 200
# S3 continuation tokens are short; a longer value is not one.
MAX_TOKEN_LENGTH = 1024

# How long the record of a failed copy is kept. The caller polls for minutes, not days.
STATUS_RECORD_TTL_SECONDS = 24 * 60 * 60
_COPY_ID = re.compile(r"^[0-9a-f]{32}$")

ACTIONS = ("listTargets", "listBucketObjects", "copyToBucket", "copyFromBucket", "copyStatus")
_COPY_ACTIONS = ("copyToBucket", "copyFromBucket")


def _load_json(raw: str, default: Any) -> Any:
    """Parse a JSON environment value; anything unreadable is the default."""
    try:
        return json.loads(raw) if raw else default
    except ValueError:
        return default


def _normalise_prefix(prefix: str) -> str:
    """A key prefix that is empty or ends in one slash."""
    cleaned = prefix.strip().lstrip("/")
    return f"{cleaned.rstrip('/')}/" if cleaned else ""


def load_targets(raw: str) -> list[dict[str, str]]:
    """The configured copy targets, with unusable entries dropped.

    ``backend.ts`` refuses a malformed list at synth; this is the same filter for a
    function that is invoked with whatever its environment holds.

    Args:
        raw: The ``BUCKET_COPY_TARGETS`` JSON.

    Returns:
        ``{"bucket", "prefix", "label"}`` per usable entry, in configured order.
    """
    value = _load_json(raw, [])
    if not isinstance(value, list):
        return []
    targets: list[dict[str, str]] = []
    for entry in value:
        if not isinstance(entry, dict):
            continue
        bucket = entry.get("bucket")
        if not isinstance(bucket, str) or not bucket.strip():
            continue
        label = entry.get("label")
        prefix = entry.get("prefix", "")
        targets.append(
            {
                "bucket": bucket.strip(),
                "prefix": _normalise_prefix(prefix if isinstance(prefix, str) else ""),
                "label": label.strip() if isinstance(label, str) and label.strip() else bucket.strip(),
            }
        )
    return targets


S3_AP_ALIAS = os.environ.get("S3_AP_ALIAS", "")
GROUP_AP_MAPPING = _load_json(os.environ.get("GROUP_AP_MAPPING", ""), {})
GROUP_PATH_PREFIXES = _load_json(os.environ.get("GROUP_PATH_PREFIXES", ""), {})
TARGETS = load_targets(os.environ.get("BUCKET_COPY_TARGETS", ""))


def _max_bytes_to_bucket() -> int:
    """The copyToBucket size threshold from the environment, or the default."""
    try:
        value = int(os.environ.get("BUCKET_COPY_MAX_BYTES_TO_BUCKET", ""))
    except ValueError:
        return DEFAULT_MAX_BYTES_TO_BUCKET
    return value if value > 0 else DEFAULT_MAX_BYTES_TO_BUCKET


MAX_BYTES_TO_BUCKET = _max_bytes_to_bucket()


def _helper(bucket: str) -> S3ApHelper:
    """The S3 helper for a bucket name or Access Point alias. A function so tests replace it."""
    return S3ApHelper(bucket)


def _lambda_client() -> Any:
    """The Lambda client used to start the asynchronous copy. A function so tests replace it."""
    return boto3.client("lambda")


def _status_table() -> str:
    """The failure-record table name, read when used so tests can set it."""
    return os.environ.get("BUCKET_COPY_STATUS_TABLE", "")


def _dynamodb_client() -> Any:
    """The DynamoDB client for the failure record. A function so tests replace it."""
    return boto3.client("dynamodb")


def _record_failure(event: dict[str, Any], code: str, message: str) -> None:
    """Record that an asynchronous copy failed, so ``copyStatus`` can report it.

    Without this a failed copy leaves nothing at the destination and the status stays
    ``pending`` for ever. A failure to write the record is logged and not raised: the copy has
    already failed and the audit line carries the reason.
    """
    copy_id = event.get("copyId")
    table = _status_table()
    if not table or not isinstance(copy_id, str) or not _COPY_ID.match(copy_id):
        return
    try:
        _dynamodb_client().put_item(
            TableName=table,
            Item={
                "copyId": {"S": copy_id},
                "userId": {"S": str(event.get("userId") or "")},
                "state": {"S": "failed"},
                "code": {"S": code},
                "error": {"S": message[:1000]},
                "ttl": {"N": str(int(_now()) + STATUS_RECORD_TTL_SECONDS)},
            },
        )
    except Exception as error:  # noqa: BLE001 - never mask the copy's own failure
        logger.warning("could not record the failed copy %s: %s", copy_id, type(error).__name__)


def _read_failure(event: dict[str, Any]) -> dict[str, Any] | None:
    """The failure recorded for ``copyId`` if it belongs to the caller, else None.

    Another user's record is not returned, and a lookup that fails is the same as no record:
    the destination check that follows still answers.
    """
    copy_id = event.get("copyId")
    table = _status_table()
    if not table or not isinstance(copy_id, str) or not _COPY_ID.match(copy_id):
        return None
    try:
        item = (
            _dynamodb_client()
            .get_item(TableName=table, Key={"copyId": {"S": copy_id}}, ConsistentRead=True)
            .get("Item")
        )
    except Exception as error:  # noqa: BLE001
        logger.warning("could not read the copy record %s: %s", copy_id, type(error).__name__)
        return None
    if not item or item.get("userId", {}).get("S") != str(event.get("userId") or ""):
        return None
    if item.get("state", {}).get("S") != "failed":
        return None
    return {
        "success": True,
        "state": "failed",
        "code": item.get("code", {}).get("S", "COPY_FAILED"),
        "error": item.get("error", {}).get("S", "The copy failed"),
    }


def _audit(event: dict[str, Any], action: str, source: str, destination: str, outcome: str, **detail: object) -> None:
    """Write the one audit line for an attempt.

    ``userId`` and ``invokedVia`` come from the resolver, which sets them after the caller's
    params, so a caller cannot choose them.
    """
    record = {
        "audit": "bucket-copy",
        "action": action,
        "source": source,
        "destination": destination,
        "outcome": outcome,
        "userId": event.get("userId"),
        "invokedVia": event.get("invokedVia"),
        **detail,
    }
    level = logging.INFO if event.get("invokedVia") == "appsync" else logging.WARNING
    logger.log(level, json.dumps(record))


class Refusal(Exception):
    """A request this function declines. ``code`` is stable for the UI, ``message`` is for people."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class CopyPlan:
    """A checked copy, ready to run."""

    action: str
    source_bucket: str
    source_key: str
    destination_bucket: str
    destination_key: str
    size: int
    api: str
    parts: int
    ap_alias: str
    target_index: int
    target_label: str

    @property
    def source_uri(self) -> str:
        """Where the object comes from, for the audit line."""
        return f"s3://{self.source_bucket}/{self.source_key}"

    @property
    def destination_uri(self) -> str:
        """Where the object goes, for the audit line."""
        return f"s3://{self.destination_bucket}/{self.destination_key}"


def _refusal_response(refusal: Refusal) -> dict[str, Any]:
    """The payload for a declined request."""
    return {"success": False, "code": refusal.code, "error": refusal.message}


def _target(event: dict[str, Any]) -> tuple[int, dict[str, str]]:
    """The configured target the caller named by index.

    The request is never asked for a bucket name: a caller reaches a bucket only by being
    one of the configured entries.

    Raises:
        Refusal: If nothing is configured or the index is not an entry of the list.
    """
    if not TARGETS:
        raise Refusal("NOT_CONFIGURED", "Bucket copy is not configured: bucketCopyTargets is empty in portal-config.ts")
    index = event.get("targetIndex")
    if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(TARGETS):
        raise Refusal("UNKNOWN_TARGET", "targetIndex does not name a configured bucket")
    return index, TARGETS[index]


def _bucket_key(target: dict[str, str], relative: Any, field: str) -> str:
    """The full key in a target's bucket for the key the caller gave, under the target's prefix.

    Raises:
        Refusal: If the key is malformed or would fall outside the configured prefix.
    """
    if not isinstance(relative, str):
        raise Refusal("INVALID_KEY", f"{field} is required")
    full = f"{target['prefix']}{relative}"
    problem = reject_key(full, [target["prefix"]] if target["prefix"] else [], field=field)
    if problem or not relative:
        raise Refusal("INVALID_KEY", (problem or {"error": f"{field} is required"})["error"])
    return full


def _access_point_key(event: dict[str, Any], groups: list[str], key: Any, field: str) -> tuple[str, str]:
    """The caller's Access Point alias and a key checked against the path boundary.

    Raises:
        Refusal: If no Access Point is configured, or the key is malformed or outside the
            prefixes the caller's groups may access.
    """
    alias = resolve_ap_alias(groups, GROUP_AP_MAPPING, S3_AP_ALIAS)
    if not alias:
        raise Refusal("NOT_CONFIGURED", "S3_AP_ALIAS is not configured")
    if not isinstance(key, str):
        raise Refusal("INVALID_KEY", f"{field} is required")
    problem = reject_key(key, allowed_prefixes(groups, GROUP_PATH_PREFIXES), field=field)
    if problem:
        raise Refusal("INVALID_KEY", problem["error"])
    return alias, key


def _is_not_found(error: S3ApHelperError) -> bool:
    """Whether a HeadObject failure means the object is not there."""
    return error.error_code in ("404", "NoSuchKey", "NotFound")


def _unrestored_archive(head: dict[str, Any]) -> bool:
    """Whether the object is in an archive class and has not been restored.

    A restored Glacier object reports ``ongoing-request="false"`` in ``Restore`` and can be
    copied (measured, Playbook note, 2026-11-24).
    """
    archived = head.get("StorageClass") in ARCHIVE_CLASSES or head.get("ArchiveStatus") in ARCHIVE_STATUSES
    return archived and 'ongoing-request="false"' not in str(head.get("Restore", ""))


def _head(bucket: str, key: str) -> dict[str, Any] | None:
    """HeadObject, or None when the object is not there.

    Raises:
        Refusal: If the answer is neither the object nor "not found", e.g. access denied,
            because a destination that cannot be checked must not be written.
    """
    try:
        return _helper(bucket).head_object(key)
    except S3ApHelperError as error:
        if _is_not_found(error):
            return None
        raise Refusal("HEAD_FAILED", f"Could not check s3://{bucket}/{key}: {error}") from error


def plan_copy(event: dict[str, Any]) -> CopyPlan:
    """Check a copy request against every rule and return what to run.

    Args:
        event: The dispatch payload: ``action``, ``targetIndex``, the keys, ``overwrite``,
            and the ``userId`` and ``groups`` the resolver set.

    Returns:
        The plan, with the size read from the source and the API that size selects.

    Raises:
        Refusal: With a stable ``code`` for the first rule the request breaks.
    """
    action = event.get("action", "")
    groups = event.get("groups")
    groups = groups if isinstance(groups, list) else []
    if is_external(groups):
        raise Refusal("EXTERNAL", "Copying to or from a bucket is not available to external users")
    index, target = _target(event)

    if action == "copyToBucket":
        alias, source_key = _access_point_key(event, groups, event.get("sourceKey"), "sourceKey")
        destination_key = _bucket_key(target, event.get("destinationKey", source_key), "destinationKey")
        source_bucket, destination_bucket = alias, target["bucket"]
    else:
        source_key = _bucket_key(target, event.get("sourceKey"), "sourceKey")
        alias, destination_key = _access_point_key(event, groups, event.get("destinationKey"), "destinationKey")
        source_bucket, destination_bucket = target["bucket"], alias

    if source_key.endswith("/") or destination_key.endswith("/"):
        raise Refusal("FOLDER", "Folders are not copied. Name one file")

    head = _head(source_bucket, source_key)
    if head is None:
        raise Refusal("SOURCE_NOT_FOUND", f"{source_key} was not found in the source")
    if _unrestored_archive(head):
        raise Refusal(
            "ARCHIVED",
            f"{source_key} is in an archive storage class. Restore it in the bucket first, then copy",
        )
    size = int(head.get("ContentLength", 0))
    if action == "copyFromBucket" and size > ACCESS_POINT_WRITE_MAX_BYTES:
        raise Refusal(
            "TOO_LARGE",
            f"{source_key} is {size / GiB:.1f} GiB. An Access Point accepts objects up to "
            f"{ACCESS_POINT_WRITE_MAX_BYTES // GiB} GiB. Write it over NFS or SMB instead",
        )
    if action == "copyToBucket" and size > MAX_BYTES_TO_BUCKET:
        raise Refusal(
            "TOO_LARGE",
            f"{source_key} is {size / GiB:.1f} GiB. This portal copies up to {MAX_BYTES_TO_BUCKET // GiB} GiB "
            "to a bucket, so the copy finishes inside the function's time limit. Use a copy tool run from a host",
        )
    if event.get("overwrite") is not True and _head(destination_bucket, destination_key) is not None:
        raise Refusal("EXISTS", f"{destination_key} already exists. Pass overwrite to replace it")

    multipart = size > COPY_OBJECT_MAX_BYTES
    return CopyPlan(
        action=action,
        source_bucket=source_bucket,
        source_key=source_key,
        destination_bucket=destination_bucket,
        destination_key=destination_key,
        size=size,
        api="UploadPartCopy" if multipart else "CopyObject",
        parts=len(plan_copy_parts(size, DEFAULT_COPY_PART_BYTES)) if multipart else 1,
        ap_alias=alias,
        target_index=index,
        target_label=target["label"],
    )


def _relative(plan: CopyPlan) -> str:
    """The destination key as the caller addresses it: relative to the target for a bucket."""
    if plan.action == "copyFromBucket":
        return plan.destination_key
    prefix = TARGETS[plan.target_index]["prefix"]
    return plan.destination_key[len(prefix) :]


def _start(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Check the request, then run the copy in an asynchronous invocation of this function."""
    action = event["action"]
    try:
        plan = plan_copy(event)
    except Refusal as refusal:
        _audit(event, action, str(event.get("sourceKey")), str(event.get("destinationKey")), f"refused:{refusal.code}")
        return _refusal_response(refusal)
    copy_id = secrets.token_hex(16)
    try:
        _lambda_client().invoke(
            FunctionName=getattr(context, "function_name", "") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME", ""),
            InvocationType="Event",
            Payload=json.dumps({**event, "execute": True, "copyId": copy_id}).encode("utf-8"),
        )
    except Exception as error:  # noqa: BLE001 - reported to the caller and the audit line
        code = getattr(error, "response", {}).get("Error", {}).get("Code", type(error).__name__)
        _audit(event, action, plan.source_uri, plan.destination_uri, f"error:StartFailed:{code}")
        return {"success": False, "code": "START_FAILED", "error": f"The copy could not be started: {code}"}
    _audit(event, action, plan.source_uri, plan.destination_uri, "accepted", size=plan.size, api=plan.api)
    return {
        "success": True,
        "accepted": True,
        "destinationKey": _relative(plan),
        "size": plan.size,
        "api": plan.api,
        "parts": plan.parts,
        "startedAt": _now(),
        "copyId": copy_id,
    }


def _now() -> float:
    """Epoch seconds. A function so tests fix it."""
    return time.time()


def _run(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """The asynchronous half: check the request again and copy.

    The request is checked a second time rather than trusted, so this branch is no easier
    to reach than the first.
    """
    action = event["action"]
    try:
        plan = plan_copy(event)
    except Refusal as refusal:
        _audit(event, action, str(event.get("sourceKey")), str(event.get("destinationKey")), f"refused:{refusal.code}")
        _record_failure(event, refusal.code, refusal.message)
        return _refusal_response(refusal)
    remaining = getattr(context, "get_remaining_time_in_millis", None)
    try:
        result = _helper(plan.destination_bucket).copy_server_side(
            plan.source_bucket,
            plan.source_key,
            plan.destination_bucket,
            plan.destination_key,
            size=plan.size,
            remaining_seconds=(lambda: remaining() / 1000.0) if callable(remaining) else None,
        )
    except S3ApHelperError as error:
        _audit(
            event,
            action,
            plan.source_uri,
            plan.destination_uri,
            f"error:{error.error_code or 'Unknown'}",
            size=plan.size,
        )
        _record_failure(event, "COPY_FAILED", str(error))
        return {"success": False, "code": "COPY_FAILED", "error": str(error)}
    except Exception as error:  # noqa: BLE001 - an asynchronous run has no caller to raise to
        _audit(event, action, plan.source_uri, plan.destination_uri, f"error:{type(error).__name__}", size=plan.size)
        _record_failure(event, "COPY_FAILED", f"The copy failed unexpectedly: {type(error).__name__}")
        return {"success": False, "code": "COPY_FAILED", "error": "The copy failed unexpectedly"}
    _audit(event, action, plan.source_uri, plan.destination_uri, "completed", size=plan.size, api=result["api"])
    return {
        "success": True,
        "destinationKey": _relative(plan),
        "size": result["size"],
        "api": result["api"],
        "parts": result["parts"],
    }


def _status(event: dict[str, Any]) -> dict[str, Any]:
    """Whether the destination object of a started copy has appeared.

    A multipart copy creates its object only at ``CompleteMultipartUpload``, so an object
    written after ``startedAt`` with the expected size is the copy's result. A copy that
    failed leaves nothing at the destination, so the failure is recorded under the ``copyId``
    the start returned and reported here as ``failed``. Without a ``copyId``, or when the
    record cannot be read, a failed copy stays ``pending`` and the reason is in the audit log.
    """
    groups = event.get("groups")
    groups = groups if isinstance(groups, list) else []
    try:
        if is_external(groups):
            raise Refusal("EXTERNAL", "Copying to or from a bucket is not available to external users")
        _, target = _target(event)
        failure = _read_failure(event)
        if failure is not None:
            return failure
        if event.get("direction") == "toBucket":
            bucket, key = target["bucket"], _bucket_key(target, event.get("destinationKey"), "destinationKey")
        else:
            alias, key = _access_point_key(event, groups, event.get("destinationKey"), "destinationKey")
            bucket = alias
        head = _head(bucket, key)
    except Refusal as refusal:
        return _refusal_response(refusal)
    started = event.get("startedAt")
    size = event.get("expectedSize")
    if head is None:
        return {"success": True, "state": "pending"}
    written = head.get("LastModified")
    fresh = (
        isinstance(started, (int, float))
        and written is not None
        and written.timestamp() >= started - STATUS_CLOCK_TOLERANCE_SECONDS
    )
    if fresh and int(head.get("ContentLength", -1)) == size:
        return {"success": True, "state": "done", "size": int(head["ContentLength"])}
    return {"success": True, "state": "pending"}


def _list_targets(event: dict[str, Any]) -> dict[str, Any]:
    """The configured targets as the UI may see them: label and prefix, never the bucket name."""
    groups = event.get("groups")
    if is_external(groups if isinstance(groups, list) else []):
        return {"success": True, "configured": False, "targets": []}
    return {
        "success": True,
        "configured": bool(TARGETS),
        "targets": [{"index": i, "label": t["label"], "prefix": t["prefix"]} for i, t in enumerate(TARGETS)],
        "limits": {
            "copyObjectMaxBytes": COPY_OBJECT_MAX_BYTES,
            "accessPointWriteMaxBytes": ACCESS_POINT_WRITE_MAX_BYTES,
            "toBucketMaxBytes": MAX_BYTES_TO_BUCKET,
        },
    }


def _list_bucket_objects(event: dict[str, Any]) -> dict[str, Any]:
    """One page of a folder of a configured bucket, with keys relative to the target's prefix.

    The folder is checked like any bucket key: it cannot leave the configured prefix, and the
    bucket is the target's, never one the request names. The role's list permission carries the
    same prefix as a condition, so a request that got past this check would still be refused by
    IAM. Nothing here is limited by the caller's groups: the bucket side has no per-group
    boundary, only the configured prefix.
    """
    groups = event.get("groups")
    groups = groups if isinstance(groups, list) else []
    try:
        if is_external(groups):
            raise Refusal("EXTERNAL", "Copying to or from a bucket is not available to external users")
        _, target = _target(event)
        relative = event.get("prefix") or ""
        token = event.get("continuationToken")
        if not isinstance(relative, str) or (
            token is not None and (not isinstance(token, str) or len(token) > MAX_TOKEN_LENGTH)
        ):
            raise Refusal("INVALID_KEY", "prefix and continuationToken must be text")
        if relative and not relative.endswith("/"):
            relative += "/"
        folder = f"{target['prefix']}{relative}"
        if relative:
            problem = reject_key(folder, [target["prefix"]] if target["prefix"] else [], field="prefix")
            if problem:
                raise Refusal("INVALID_KEY", problem["error"])
        try:
            page = _helper(target["bucket"]).list_page(
                folder, "/", LIST_PAGE_SIZE, token if isinstance(token, str) and token else None
            )
        except S3ApHelperError as error:
            _audit(
                event,
                "listBucketObjects",
                f"s3://{target['bucket']}/{folder}",
                "",
                f"error:{error.error_code or 'Unknown'}",
            )
            return {"success": False, "code": "LIST_FAILED", "error": str(error)}
    except Refusal as refusal:
        return _refusal_response(refusal)
    cut = len(target["prefix"])
    _audit(event, "listBucketObjects", f"s3://{target['bucket']}/{folder}", "", "listed")
    return {
        "success": True,
        "prefix": relative,
        "folders": [name[cut:] for name in page["prefixes"]],
        "files": [
            {
                "key": obj["Key"][cut:],
                "size": obj["Size"],
                "lastModified": obj["LastModified"],
                "storageClass": obj["StorageClass"],
            }
            for obj in page["objects"]
            if not obj["Key"].endswith("/")
        ],
        "nextToken": page["next_token"],
    }


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Route a dispatch call.

    Args:
        event: The dispatch payload. ``action`` selects the operation. ``execute`` is set
            only by this function's own asynchronous invocation.
        context: The Lambda context, for the function name and the time left.

    Returns:
        The response payload. On a refusal, ``success`` is false with a stable ``code`` and
        an English ``error``.
    """
    action = event.get("action", "")
    if action not in ACTIONS:
        return {"success": False, "error": f"Unknown action: {action}"}
    if action == "listTargets":
        return _list_targets(event)
    if action == "listBucketObjects":
        return _list_bucket_objects(event)
    if action == "copyStatus":
        return _status(event)
    if event.get("execute") is True:
        return _run(event, context)
    return _start(event, context)
