"""Helpers for ``ingest.asl.json``: copy objects from a general purpose bucket to the Access Point.

Actions:

* ``select``      validate the start input, list the source bucket (``prefix``) or head the given ``keys``,
                  write one ledger item per object (``INGEST_LISTED``, ``direction == "INGEST"``), the
                  manifest ``manifests/<runId>.json`` and the item list ``manifests/<runId>-items.json``.
                  The ledger is not read to choose the objects.
* ``prepare``     per object: with approval, the item must be ``INGEST_APPROVED`` by this execution within
                  the validity window; then ``EXISTS`` if the Access Point already has the key (never
                  overwritten), otherwise the copy plan
* ``check``       read the ``Restore`` header of a ``HeadObject`` response: READY, WAITING or TIMEOUT
* ``hash_source`` an object that carries no whole-object S3 checksum: hash the source before it is copied
* ``bucket_only`` an object above the Access Point upload limit: nothing is copied, the ledger gets
                  ``RESTORED_IN_BUCKET`` and the operator downloads it from the source bucket
* ``item_failed`` record that the Map item failed or timed out
* ``finalize``    ``INGESTED`` (the copy call succeeded; nothing is verified yet)
* ``verify``      read the copy back through the Access Point and compare it with the source checksum
* ``summarize``   write ``manifests/<runId>-result.json`` and, when any verified object carries POSIX
                  metadata, ``manifests/<runId>-reapply.sh``; emit metrics, notify, delete the task token

Nothing here deletes an object from the source bucket or the Access Point.
"""

from __future__ import annotations

import logging
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import boto3
from botocore.exceptions import ClientError

from shared.archive_verify import ledger as L
from shared.archive_verify.ingest import (
    record_source_digest,
    select_candidates,
    validate_ingest_input,
    verify_ingested,
)
from shared.archive_verify.ledger import Ledger
from shared.archive_verify.plan import copy_source
from shared.archive_verify.reapply import reapply_script
from shared.archive_verify.runtime import MANIFEST_PREFIX, RuntimeConfig, put_json
from shared.exceptions import InvalidInput, S3ApHelperError, lambda_error_handler
from shared.observability import EmfMetrics, trace_lambda_handler
from shared.s3ap_helper import S3ApHelper

logger = logging.getLogger(__name__)

_OVERSIZE_NOTE = (
    "Above the 50 GiB Access Point upload limit: not copied to the Access Point. "
    "Download it from the source bucket (aws s3 cp) and write it to the volume over NFS."
)
_LISTED = (L.INGEST_LISTED, L.INGEST_APPROVED)
_NEEDS_RESTORE = ("GLACIER", "DEEP_ARCHIVE")
_NOT_FOUND = ("404", "NoSuchKey", "NotFound")
# The outcomes of an object that did what was asked: copied and equal, or already there.
_SETTLED = (L.INGEST_VERIFIED, L.EXISTS)


def restore_state(head: dict, needs_restore: bool) -> str:
    """READY, WAITING or NOT_REQUESTED, from the ``Restore`` header of ``HeadObject``."""
    if not needs_restore:
        return "READY"
    header = head.get("Restore")
    if not header:
        return "NOT_REQUESTED"
    return "WAITING" if 'ongoing-request="true"' in header else "READY"


def approval_is_current(item: dict, execution_arn: str, validity_hours: float, now: datetime | None = None) -> bool:
    """True when this execution recorded the approval of the item and it is inside the validity window."""
    if item.get("status") != L.INGEST_APPROVED or item.get("direction") != L.DIRECTION_INGEST:
        return False
    if not item.get("approvalExecutionArn") or item["approvalExecutionArn"] != execution_arn:
        return False
    try:
        approved_at = datetime.fromisoformat(str(item.get("approvedAt")))
    except ValueError:
        return False
    if approved_at.tzinfo is None:
        approved_at = approved_at.replace(tzinfo=timezone.utc)
    return (now or datetime.now(timezone.utc)) - approved_at <= timedelta(hours=validity_hours)


def _ledger_attrs(req: dict, item: dict) -> dict:
    keep = ("sourceBucket", "sourceKey", "size", "etag", "storageClass", "isLarge", "attrs")
    out = {k: item[k] for k in keep if item.get(k) not in (None, {})}
    for k in ("sha256", "crc64nvme", "srcChecksumType"):
        if item.get(k):
            out[k] = item[k]
    return {
        **out,
        "direction": L.DIRECTION_INGEST,
        "requireApproval": req["requireApproval"],
        "requestedBy": req["requestedBy"] or None,
        "targetPrefix": req["targetPrefix"] or None,
    }


def select(cfg: RuntimeConfig, event: dict, ledger: Ledger | None = None, s3=None) -> dict:
    req = validate_ingest_input(
        event.get("input") or {},
        allowed_bucket=cfg.ingest_source_bucket,
        archive_bucket=cfg.archive_bucket,
        require_separate_approver=cfg.require_separate_approver,
    )
    ledger = ledger or Ledger(cfg.ledger_table)
    if ledger.has_items(req["runId"]):
        raise InvalidInput(f"runId {req['runId']!r} already has ledger items. Use a new runId")
    s3 = s3 or boto3.client("s3")
    items, exclusions = select_candidates(s3, req, cfg.threshold_bytes)
    with ThreadPoolExecutor(max_workers=16) as pool:
        list(
            pool.map(
                lambda i: ledger.put(req["runId"], i["key"], L.INGEST_LISTED, **_ledger_attrs(req, i)),
                items,
            )
        )
    manifest_key = f"{MANIFEST_PREFIX}{req['runId']}.json"
    items_key = f"{MANIFEST_PREFIX}{req['runId']}-items.json"
    total = sum(i["size"] for i in items)
    oversize = sum(1 for i in items if i["oversize"])
    manifest = {
        "runId": req["runId"],
        "direction": L.DIRECTION_INGEST,
        "generatedAt": L.now_iso(),
        "sourceBucket": req["sourceBucket"],
        "targetPrefix": req["targetPrefix"],
        "requireApproval": req["requireApproval"],
        "totalBytes": total,
        "oversizeFiles": oversize,
        "exclusions": exclusions,
        **cfg.classification_fields(),
        "files": [
            {
                "key": i["key"],
                "sourceKey": i["sourceKey"],
                "size": i["size"],
                "etag": i["etag"],
                "storageClass": i["storageClass"],
                "checksumBasis": i.get("srcChecksumType", "COMPUTED_BEFORE_COPY"),
            }
            for i in items
        ],
    }
    put_json(cfg.archive_bucket, manifest_key, manifest)
    put_json(
        cfg.archive_bucket,
        items_key,
        [
            {
                "key": i["key"],
                "sourceBucket": i["sourceBucket"],
                "sourceKey": i["sourceKey"],
                "size": i["size"],
                "etag": i["etag"],
                "storageClass": i["storageClass"],
                "needsRestore": i["needsRestore"],
                "isLarge": i["isLarge"],
                "oversize": i["oversize"],
                "hasChecksum": bool(i.get("srcChecksumType")),
            }
            for i in items
        ],
    )
    return {
        **req,
        "count": len(items),
        "totalBytes": total,
        "oversizeFiles": oversize,
        "exclusions": exclusions,
        "bucket": cfg.archive_bucket,
        "itemsKey": items_key,
        "manifestKey": manifest_key,
        "executionArn": event.get("executionArn", ""),
        "pollSeconds": cfg.restore_poll_minutes * 60,
        "maxAttempts": max(1, cfg.restore_max_wait_hours * 60 // cfg.restore_poll_minutes),
        "config": cfg.public(),
    }


def prepare(cfg: RuntimeConfig, event: dict, ledger: Ledger | None = None, helper: S3ApHelper | None = None) -> dict:
    ledger = ledger or Ledger(cfg.ledger_table)
    run_id, item = event["runId"], event["item"]
    key = item["key"]
    row = ledger.get(run_id, key)
    if row is None or row.get("direction") != L.DIRECTION_INGEST:
        return {"proceed": False, "outcome": "NO_LEDGER_ITEM"}
    if event.get("requireApproval"):
        if not approval_is_current(row, event.get("executionArn", ""), cfg.approval_validity_hours):
            return {"proceed": False, "outcome": "NOT_APPROVED", "status": row.get("status")}
    elif row.get("status") != L.INGEST_LISTED:
        return {"proceed": False, "outcome": "NOT_LISTED", "status": row.get("status")}
    helper = helper or S3ApHelper(cfg.access_point)
    try:
        helper.head_object(key)
        ledger.update(run_id, key, L.EXISTS, only_if_status=_LISTED, existsAt=L.now_iso())
        return {"proceed": False, "outcome": "EXISTS"}
    except S3ApHelperError as e:
        if e.error_code not in _NOT_FOUND:
            raise
    return {
        "proceed": True,
        "needsRestore": bool(item.get("needsRestore")),
        "oversize": bool(item.get("oversize")),
        "needsHash": not item.get("hasChecksum"),
        "attempt": 0,
        "copy": {
            "bucket": cfg.access_point,
            "key": key,
            "copySource": copy_source(item["sourceBucket"], item["sourceKey"]),
            "ifMatch": item["etag"],
        },
    }


def summarize_items(items: list[dict]) -> dict:
    mine = [i for i in items if i.get("direction") == L.DIRECTION_INGEST]
    by_status = Counter(i.get("status", "UNKNOWN") for i in mine)
    return {
        "filesByStatus": dict(by_status),
        "bytesCopied": sum(
            int(i["size"]) for i in mine if i.get("status") in (L.INGESTED, L.INGEST_VERIFIED, L.INGEST_MISMATCH)
        ),
        "mismatches": [i["key"] for i in mine if i.get("status") == L.INGEST_MISMATCH],
        "exists": [i["key"] for i in mine if i.get("status") == L.EXISTS],
        "changed": [i["key"] for i in mine if i.get("status") == L.CHANGED],
        "failed": [i["key"] for i in mine if i.get("status") == L.FAILED],
        "notCopied": [i["key"] for i in mine if i.get("status") in _LISTED],
        "inBucketOnly": [
            {"key": i["key"], "s3Uri": f"s3://{i.get('sourceBucket', '')}/{i.get('sourceKey', '')}"}
            for i in mine
            if i.get("status") == L.RESTORED_IN_BUCKET
        ],
        "unverified": [i["key"] for i in mine if i.get("status") == L.INGESTED],
    }


def settle_outcome(outcome: str, summary: dict) -> str:
    """A run that ended normally is ``COMPLETED`` only when every object is copied and equal, or already there."""
    if outcome != "COMPLETED":
        return outcome
    counts = summary["filesByStatus"]
    if any(status not in _SETTLED for status in counts):
        return "COMPLETED_WITH_ERRORS"
    return outcome


def summarize(
    cfg: RuntimeConfig, event: dict, ledger: Ledger | None = None, session: boto3.Session | None = None
) -> dict:
    run_id = event["runId"]
    session = session or boto3.Session()
    items = (ledger or Ledger(cfg.ledger_table)).query_run(run_id)
    detail = summarize_items(items)
    outcome = settle_outcome(event["outcome"], detail)
    result = {
        "runId": run_id,
        "direction": L.DIRECTION_INGEST,
        "outcome": outcome,
        "finishedAt": L.now_iso(),
        "requireApproval": event.get("requireApproval"),
        **detail,
        **cfg.classification_fields(),
    }
    verified = [i for i in items if i.get("status") == L.INGEST_VERIFIED and i.get("attrs")]
    if verified:
        script_key = f"{MANIFEST_PREFIX}{run_id}-reapply.sh"
        session.client("s3").put_object(
            Bucket=cfg.archive_bucket,
            Key=script_key,
            Body=reapply_script(run_id, verified, subject="ingest").encode("utf-8"),
            ContentType="text/x-shellscript",
        )
        result["reapplyScriptKey"] = script_key
    key = f"{MANIFEST_PREFIX}{run_id}-result.json"
    put_json(cfg.archive_bucket, key, result, session)
    counts = detail["filesByStatus"]
    metrics = EmfMetrics(namespace="FSxN-S3AP-Patterns", service="archive-verify-delete")
    metrics.set_dimension("UseCase", "archive-verify-delete")
    metrics.put_metric("IngestVerified", counts.get(L.INGEST_VERIFIED, 0), "Count")
    metrics.put_metric("IngestMismatch", counts.get(L.INGEST_MISMATCH, 0), "Count")
    metrics.put_metric("IngestExists", counts.get(L.EXISTS, 0), "Count")
    metrics.put_metric("IngestBytesCopied", detail["bytesCopied"], "Bytes")
    metrics.flush()
    if cfg.sns_topic_arn:
        session.client("sns").publish(
            TopicArn=cfg.sns_topic_arn,
            Subject=f"Ingest run {run_id}: {outcome}"[:100],
            Message=f"Result: s3://{cfg.archive_bucket}/{key}\nFiles by status: {counts}",
        )
    try:
        session.client("ssm").delete_parameter(Name=f"/{cfg.stack_name}/approvals/{run_id}")
    except ClientError as e:
        if e.response["Error"]["Code"] != "ParameterNotFound":
            raise
    return {
        "resultKey": key,
        "filesByStatus": counts,
        "outcome": outcome,
        "reapplyScriptKey": result.get("reapplyScriptKey"),
    }


@trace_lambda_handler
@lambda_error_handler
def handler(event, context):
    cfg = RuntimeConfig.from_env()
    ledger = Ledger(cfg.ledger_table)
    action = event.get("action")

    if action == "select":
        return select(cfg, event, ledger)
    if action == "prepare":
        return prepare(cfg, event, ledger)
    if action == "check":
        state = restore_state(event["head"], True)
        attempt = int(event.get("attempt", 0)) + 1
        if state != "READY" and attempt > int(event["maxAttempts"]):
            state = "TIMEOUT"
        return {"state": state, "attempt": attempt}
    if action == "hash_source":
        return record_source_digest(boto3.client("s3"), ledger, event["runId"], event["key"])
    if action == "bucket_only":
        item = ledger.get(event["runId"], event["key"]) or {}
        ledger.update(
            event["runId"],
            event["key"],
            L.RESTORED_IN_BUCKET,
            only_if_status=_LISTED,
            restoredAt=L.now_iso(),
            restoreNote=_OVERSIZE_NOTE,
        )
        return {
            "key": event["key"],
            "status": L.RESTORED_IN_BUCKET,
            "s3Uri": f"s3://{item.get('sourceBucket', '')}/{item.get('sourceKey', '')}",
        }
    if action == "item_failed":
        row = ledger.get(event["runId"], event["key"])
        if row and row.get("status") in _LISTED + (L.INGESTED,):
            ledger.update(
                event["runId"],
                event["key"],
                L.FAILED,
                only_if_status=row["status"],
                reason=str(event.get("error") or event.get("outcome") or "")[:1000] or None,
                failedOutcome=event["outcome"],
            )
        return {"key": event["key"], "outcome": event["outcome"]}
    if action == "finalize":
        ledger.update(
            event["runId"],
            event["key"],
            L.INGESTED,
            only_if_status=_LISTED,
            copiedAt=L.now_iso(),
        )
        return {"key": event["key"], "status": L.INGESTED}
    if action == "verify":
        return verify_ingested(S3ApHelper(cfg.access_point), boto3.client("s3"), ledger, event["runId"], event["key"])
    if action == "summarize":
        return summarize(cfg, event, ledger)

    raise InvalidInput(f"unknown action {action!r}")
