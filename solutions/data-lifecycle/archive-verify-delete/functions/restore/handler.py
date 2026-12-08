"""Restore helpers for ``restore.asl.json``.

Actions:

* ``select``    choose the files of an archive run (``keys`` or ``prefix``) that were deleted, or may have
               been: ``DELETED``, and ``DELETING`` or ``CHANGED`` items whose archive copy exists.
               Writes the item list
* ``prepare``   per file: does the Access Point already have it (``EXISTS``), and does it need a restore request.
               The one exception is a file whose ledger status is ``RESTORE_MISMATCH`` in a run started with
               ``retryMismatched: true``: its existing, wrong copy on the Access Point is overwritten
* ``recheck``   the same existence check, run again after the restore wait and right before the copy
               (the wait lasts hours and the Access Point cannot refuse an overwrite by itself)
* ``check``     read the ``Restore`` header from a ``HeadObject`` response: READY, WAITING or TIMEOUT
* ``bucket_only`` a file above the Access Point upload limit: the Glacier restore was requested, the copy
               is skipped, the ledger gets ``RESTORED_IN_BUCKET`` and the operator downloads the file
               from the archive bucket
* ``item_failed`` record in the ledger that the Map item failed or timed out (the status is not changed),
               so that ``reapply`` can report it
* ``item_exists`` record in the ledger that the restore wrote nothing because the Access Point already had
               the key (``restoreOutcome=EXISTS`` and ``restoreNote``; the status is not changed)
* ``finalize``  set the ledger to ``RESTORED`` (the copy call succeeded; nothing is verified yet)
* ``verify``    read the restored file back, hash it, compare with the ledger digest, set
               ``RESTORE_VERIFIED`` or ``RESTORE_MISMATCH`` (large files: the Fargate ``verify_restore`` mode)
* ``reapply``   write ``manifests/<runId>-reapply.sh`` that puts owner, group, mode and mtime back, and the
               result of the restore run, ``manifests/<runId>-restore-<restoreRunId>-result.json``

The Access Point creates restored files as the file system user of the Access Point
(owner 0:1, mode 644, mtime = time of the restore in the one environment measured), so
the original attributes are not restored by ``CopyObject``. They are put back from the
ledger by running the generated script on a host that mounts the volume over NFS.
Restoring them through the ONTAP REST API is not implemented: whether the API can set
owner, group, mode and mtime has not been verified.
"""

from __future__ import annotations

import logging

import boto3

from shared.archive_verify import ledger as L
from shared.archive_verify.ledger import Ledger
from shared.archive_verify.plan import (
    ACCESS_POINT_UPLOAD_LIMIT_BYTES,
    RESTORE_TIERS,
    check_restore_poll_budget,
    copy_source,
    valid_run_id,
)
from shared.archive_verify.reapply import reapply_script
from shared.archive_verify.restore_verify import verify_restored
from shared.archive_verify.runtime import MANIFEST_PREFIX, RuntimeConfig, put_json
from shared.exceptions import InvalidInput, S3ApHelperError, lambda_error_handler
from shared.observability import EmfMetrics, trace_lambda_handler
from shared.s3ap_helper import S3ApHelper

logger = logging.getLogger(__name__)

_NEEDS_RESTORE = ("GLACIER", "DEEP_ARCHIVE")
# Statuses that can hold a file the Access Point no longer has. DELETING and CHANGED are
# included only when the archive copy is there: a delete that was interrupted leaves DELETING.
_RESTORABLE = (L.DELETED, L.DELETING, L.CHANGED, L.RESTORED_IN_BUCKET)
# A file whose restored copy did not match the ledger is selected only when the start input says
# ``retryMismatched: true``. Its wrong copy is still on the Access Point, so this is the one case in
# which a restore overwrites an existing file.
_FINALIZABLE = _RESTORABLE + (L.RESTORE_MISMATCH,)
_OVERSIZE_NOTE = (
    "Above the 50 GiB Access Point upload limit: restored from S3 Glacier into the archive bucket only. "
    "Download it from the archive bucket (aws s3 cp) before the temporary copy expires."
)
_EXISTS_NOTE = (
    "The Access Point already had a file at this key, so the restore wrote nothing. "
    "Compare it with the archive copy before you rely on it."
)
_ITEM_FAILURES = ("FAILED", "RESTORE_TIMEOUT")
_NOT_FOUND = ("404", "NoSuchKey", "NotFound")


def validate_restore_input(event: dict, execution_name: str) -> dict:
    run_id = valid_run_id(event.get("runId", ""))
    tier = event.get("tier", "Bulk")
    if tier not in RESTORE_TIERS:
        raise InvalidInput(f"tier must be one of {RESTORE_TIERS}")
    days = event.get("days", 7)
    if not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= 365:
        raise InvalidInput("days must be an integer between 1 and 365")
    keys, prefix = event.get("keys"), event.get("prefix")
    if bool(keys) == bool(prefix):
        raise InvalidInput("give exactly one of keys or prefix")
    if keys is not None and (not isinstance(keys, list) or not all(isinstance(k, str) for k in keys)):
        raise InvalidInput("keys must be a list of strings")
    retry = event.get("retryMismatched", False)
    if not isinstance(retry, bool):
        raise InvalidInput("retryMismatched must be the JSON boolean true or false")
    return {
        "runId": run_id,
        "retryMismatched": retry,
        "restoreRunId": valid_run_id(event.get("restoreRunId") or execution_name),
        "tier": tier,
        "days": days,
        "keys": keys or [],
        "prefix": prefix or "",
    }


def _archive_copy_exists(s3, item: dict) -> bool:
    if not item.get("archiveBucket") or not item.get("archiveKey"):
        return False
    try:
        s3.head_object(Bucket=item["archiveBucket"], Key=item["archiveKey"])
        return True
    except Exception as e:  # noqa: BLE001 - botocore ClientError carries the code in .response
        code = getattr(e, "response", {}).get("Error", {}).get("Code", "")
        if code in _NOT_FOUND:
            return False
        raise


def select_items(ledger: Ledger, req: dict, s3=None) -> list[dict]:
    statuses = _FINALIZABLE if req.get("retryMismatched") else _RESTORABLE
    items = [
        i
        for i in ledger.query_run(req["runId"], key_prefix=req["prefix"])
        if i.get("status") in statuses and i.get("direction") != L.DIRECTION_INGEST
    ]
    if req["keys"]:
        wanted = set(req["keys"])
        items = [i for i in items if i["key"] in wanted]
    s3 = s3 or boto3.client("s3")
    selected = [i for i in items if i["status"] == L.DELETED or _archive_copy_exists(s3, i)]
    # RESTORE_MISMATCH items are marked so that ``prepare`` may overwrite the file already there.
    return [
        {
            "key": i["key"],
            "size": int(i["size"]),
            "isLarge": bool(i.get("isLarge")),
            "storageClass": i.get("storageClass", "DEEP_ARCHIVE"),
            "archiveBucket": i["archiveBucket"],
            "archiveKey": i["archiveKey"],
            **({"overwrite": True} if i["status"] == L.RESTORE_MISMATCH else {}),
        }
        for i in selected
    ]


def _is_mismatch(ledger: Ledger, run_id, key: str) -> bool:
    """The ledger of ``run_id`` says this file's restored copy failed verification.

    The flag in the item list is not enough: overwriting is allowed only for a ledger item that is
    in RESTORE_MISMATCH now, in the run named by the request.
    """
    if not run_id:
        return False
    item = ledger.get(run_id, key)
    return bool(item) and item.get("status") == L.RESTORE_MISMATCH


def restore_state(head: dict, storage_class: str) -> str:
    """READY, WAITING or NOT_REQUESTED, from the ``Restore`` header of ``HeadObject``."""
    header = head.get("Restore")
    if storage_class not in _NEEDS_RESTORE:
        return "READY"
    if not header:
        return "NOT_REQUESTED"
    return "WAITING" if 'ongoing-request="true"' in header else "READY"


def target_state(cfg: RuntimeConfig, ledger: Ledger, event: dict) -> dict:
    """``{"exists", "overwrite"}`` for the file a restore is about to write.

    ``exists`` is True when the Access Point already has the key and the restore must not replace it.
    ``overwrite`` is True for the one permitted replacement: a file whose ledger status is
    ``RESTORE_MISMATCH`` in a run started with ``retryMismatched: true``.

    The Access Point does not support conditional writes, so this check is the only guard against
    overwriting. It runs in ``prepare`` and again (``recheck``) after the S3 Glacier restore wait, which
    lasts hours, immediately before the copy. A check made before the wait does not cover the wait.
    """
    item = event["item"]
    if item.get("overwrite") is True and _is_mismatch(ledger, event.get("runId"), item["key"]):
        return {"exists": False, "overwrite": True}  # the existing copy is the one that failed verification
    try:
        S3ApHelper(cfg.access_point).head_object(item["key"])
        return {"exists": True, "overwrite": False}
    except S3ApHelperError as e:
        if e.error_code not in _NOT_FOUND:
            raise
    return {"exists": False, "overwrite": False}


@trace_lambda_handler
@lambda_error_handler
def handler(event, context):
    cfg = RuntimeConfig.from_env()
    ledger = Ledger(cfg.ledger_table)
    action = event.get("action")

    if action == "select":
        check_restore_poll_budget(cfg.restore_max_wait_hours, cfg.restore_poll_minutes)
        req = validate_restore_input(event.get("input") or {}, event.get("executionName", ""))
        items = select_items(ledger, req)
        key = f"{MANIFEST_PREFIX}{req['runId']}-restore-{req['restoreRunId']}-items.json"
        put_json(cfg.archive_bucket, key, items)
        return {
            **req,
            "count": len(items),
            "bucket": cfg.archive_bucket,
            "itemsKey": key,
            "pollSeconds": cfg.restore_poll_minutes * 60,
            "maxAttempts": max(1, cfg.restore_max_wait_hours * 60 // cfg.restore_poll_minutes),
            "config": cfg.public(),
        }

    if action == "recheck":
        return target_state(cfg, ledger, event)

    if action == "prepare":
        item = event["item"]
        target = target_state(cfg, ledger, event)
        if target["exists"]:
            return {"exists": True}
        return {
            "exists": False,
            "overwrite": target["overwrite"],
            "needsRestore": item["storageClass"] in _NEEDS_RESTORE,
            "oversize": int(item.get("size", 0)) > ACCESS_POINT_UPLOAD_LIMIT_BYTES,
            "attempt": 0,
            "copy": {
                "bucket": cfg.access_point,
                "key": item["key"],
                "copySource": copy_source(item["archiveBucket"], item["archiveKey"]),
            },
        }

    if action == "check":
        state = restore_state(event["head"], event["storageClass"])
        attempt = int(event.get("attempt", 0)) + 1
        if state != "READY" and attempt > int(event["maxAttempts"]):
            state = "TIMEOUT"
        return {"state": state, "attempt": attempt}

    if action == "bucket_only":
        item = ledger.get(event["runId"], event["key"]) or {}
        ledger.update(
            event["runId"],
            event["key"],
            L.RESTORED_IN_BUCKET,
            only_if_status=_FINALIZABLE,
            restoredAt=L.now_iso(),
            restoreRunId=event["restoreRunId"],
            restoreNote=_OVERSIZE_NOTE,
        )
        return {
            "key": event["key"],
            "status": L.RESTORED_IN_BUCKET,
            "bucket": item.get("archiveBucket", cfg.archive_bucket),
            "archiveKey": item.get("archiveKey", ""),
        }
    if action == "item_failed":
        item = ledger.get(event["runId"], event["key"])
        if item:
            ledger.update(
                event["runId"],
                event["key"],
                item["status"],
                only_if_status=item["status"],
                restoreRunId=event["restoreRunId"],
                restoreOutcome=event["outcome"],
                restoreError=str(event.get("error") or "")[:1000] or None,
            )
        return {"key": event["key"], "outcome": event["outcome"]}
    if action == "item_exists":
        # The Access Point already had the key (at the start, or after the wait), so nothing was written.
        # The status is not changed: the file on the volume is not the one this ledger item describes.
        item = ledger.get(event["runId"], event["key"])
        if item:
            ledger.update(
                event["runId"],
                event["key"],
                item["status"],
                only_if_status=item["status"],
                restoreRunId=event["restoreRunId"],
                restoreOutcome="EXISTS",
                restoreNote=_EXISTS_NOTE,
            )
        return {"key": event["key"], "outcome": "EXISTS"}
    if action == "finalize":
        ledger.update(
            event["runId"],
            event["key"],
            L.RESTORED,
            only_if_status=_FINALIZABLE,
            restoredAt=L.now_iso(),
            restoreRunId=event["restoreRunId"],
        )
        return {"key": event["key"], "status": L.RESTORED}

    if action == "verify":
        return verify_restored(
            S3ApHelper(cfg.access_point), ledger, event["runId"], event["key"], event["restoreRunId"]
        )
    if action == "reapply":
        this_run = [i for i in ledger.query_run(event["runId"]) if i.get("restoreRunId") == event["restoreRunId"]]
        items = [i for i in this_run if i.get("status") == L.RESTORE_VERIFIED]
        mismatches = [i["key"] for i in this_run if i.get("status") == L.RESTORE_MISMATCH]
        unverified = [i["key"] for i in this_run if i.get("status") == L.RESTORED]
        in_bucket = [
            {
                "key": i["key"],
                "bucket": i.get("archiveBucket", cfg.archive_bucket),
                "archiveKey": i.get("archiveKey", ""),
                "s3Uri": f"s3://{i.get('archiveBucket', cfg.archive_bucket)}/{i.get('archiveKey', '')}",
            }
            for i in this_run
            if i.get("status") == L.RESTORED_IN_BUCKET
        ]
        failed = [
            {"key": i["key"], "outcome": i["restoreOutcome"], "error": i.get("restoreError", "")}
            for i in this_run
            if i.get("restoreOutcome") in _ITEM_FAILURES
        ]
        metrics = EmfMetrics(namespace="FSxN-S3AP-Patterns", service="archive-verify-delete")
        metrics.set_dimension("UseCase", "archive-verify-delete")
        metrics.put_metric("RestoreMismatch", len(mismatches), "Count")
        metrics.put_metric("RestoreVerified", len(items), "Count")
        metrics.flush()
        key = f"{MANIFEST_PREFIX}{event['runId']}-reapply.sh"
        boto3.client("s3").put_object(
            Bucket=cfg.archive_bucket,
            Key=key,
            Body=reapply_script(event["runId"], items).encode("utf-8"),
            ContentType="text/x-shellscript",
        )
        result_key = f"{MANIFEST_PREFIX}{event['runId']}-restore-{event['restoreRunId']}-result.json"
        result = {
            "runId": event["runId"],
            "restoreRunId": event["restoreRunId"],
            "scriptKey": key,
            "resultKey": result_key,
            "bucket": cfg.archive_bucket,
            "files": len(items),
            "restoreMismatch": mismatches,
            "restoredNotVerified": unverified,
            "restoredInBucketOnly": in_bucket,
            "failed": failed,
            "outcome": "COMPLETED_WITH_ERRORS" if mismatches or unverified or in_bucket or failed else "COMPLETED",
        }
        # The same result as the execution output, kept next to the item list and the script, as an archive run does.
        put_json(cfg.archive_bucket, result_key, result)
        return result

    raise InvalidInput(f"unknown action {action!r}")
