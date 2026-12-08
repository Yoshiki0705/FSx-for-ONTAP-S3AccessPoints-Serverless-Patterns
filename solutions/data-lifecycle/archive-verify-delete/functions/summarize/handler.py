"""Write the run summary, emit metrics, notify, and remove the approval token."""

from __future__ import annotations

import logging
from collections import Counter

import boto3
from botocore.exceptions import ClientError

from shared.archive_verify import ledger as L
from shared.archive_verify.ledger import Ledger
from shared.archive_verify.runtime import MANIFEST_PREFIX, RuntimeConfig, put_json
from shared.exceptions import lambda_error_handler
from shared.observability import EmfMetrics, trace_lambda_handler

logger = logging.getLogger(__name__)


# Statuses that mean a file was not archived or not deleted because something went wrong, as opposed to
# ``CHANGED`` (the file was rewritten: leaving it alone is the intended result).
_ERROR_STATUSES = (L.DELETING, L.APPROVED, L.FAILED, L.MISMATCH)


def settle_outcome(outcome: str, by_status: Counter) -> str:
    """A run that ended with an item in an error status did not complete cleanly.

    ``FAILED`` and ``MISMATCH`` count: the state machine tolerates failures of single files (a run is not
    abandoned because one file failed), so without this a run in which every file failed would report
    ``COMPLETED``.
    """
    if outcome == "COMPLETED" and any(by_status.get(status) for status in _ERROR_STATUSES):
        return "COMPLETED_WITH_ERRORS"
    return outcome


def build_summary(run_id: str, outcome: str, items: list[dict], extra: dict) -> dict:
    by_status = Counter(i.get("status", "UNKNOWN") for i in items)
    outcome = settle_outcome(outcome, by_status)
    return {
        "runId": run_id,
        "outcome": outcome,
        "finishedAt": L.now_iso(),
        "filesByStatus": dict(by_status),
        "bytesVerified": sum(int(i["size"]) for i in items if i.get("status") in (L.VERIFIED, L.DELETED)),
        "bytesDeleted": sum(int(i["size"]) for i in items if i.get("status") == L.DELETED),
        "mismatches": [i["key"] for i in items if i.get("status") == L.MISMATCH],
        "changed": [i["key"] for i in items if i.get("status") == L.CHANGED],
        "failed": [i["key"] for i in items if i.get("status") == L.FAILED],
        "stuckDeleting": [i["key"] for i in items if i.get("status") == L.DELETING],
        "notDeleted": [i["key"] for i in items if i.get("status") == L.APPROVED],
        "approvalSignatureInvalid": [
            i["key"] for i in items if i.get("status") == L.APPROVED and i.get("approvalCheck") == "INVALID"
        ],
        **extra,
    }


def _message(cfg: RuntimeConfig, run_id: str, result_key: str, summary: dict) -> str:
    text = f"Result: s3://{cfg.archive_bucket}/{result_key}\nFiles by status: {summary['filesByStatus']}\n"
    counts = summary["filesByStatus"]
    if counts.get(L.DELETING) or counts.get(L.APPROVED):
        # The alarm on these counts returns to OK after one period; the files stay as they are until a
        # resume settles them. The ledger is where to look.
        text += (
            f"{counts.get(L.DELETING, 0)} file(s) DELETING and {counts.get(L.APPROVED, 0)} APPROVED were left. "
            "They stay until a run with resume=true settles them, whatever state the alarm is in. List them:\n"
            f"  aws dynamodb query --table-name {cfg.ledger_table} --key-condition-expression 'runId = :r' "
            '--filter-expression \'#s IN (:a, :b)\' --expression-attribute-names \'{"#s":"status","#k":"key"}\' '
            f'--expression-attribute-values \'{{":r":{{"S":"{run_id}"}},":a":{{"S":"DELETING"}},'
            '":b":{"S":"APPROVED"}}\' --projection-expression \'#k, #s\'\n'
        )
    return text


@trace_lambda_handler
@lambda_error_handler
def handler(event, context):
    cfg = RuntimeConfig.from_env()
    run_id = event["runId"]
    items = Ledger(cfg.ledger_table).query_run(run_id)
    summary = build_summary(
        run_id,
        event["outcome"],
        items,
        {
            "storageClass": event.get("storageClass"),
            "dryRun": event.get("dryRun"),
            "skippedLarge": event.get("skippedLarge", 0),
            "exclusions": event.get("exclusions") or {},
            **cfg.classification_fields(),
        },
    )
    key = f"{MANIFEST_PREFIX}{run_id}-result.json"
    put_json(cfg.archive_bucket, key, summary)

    metrics = EmfMetrics(namespace="FSxN-S3AP-Patterns", service="archive-verify-delete")
    metrics.set_dimension("UseCase", "archive-verify-delete")
    counts = summary["filesByStatus"]
    metrics.put_metric("FilesVerified", counts.get(L.VERIFIED, 0) + counts.get(L.DELETED, 0), "Count")
    metrics.put_metric("FilesDeleted", counts.get(L.DELETED, 0), "Count")
    metrics.put_metric("FilesMismatch", counts.get(L.MISMATCH, 0), "Count")
    metrics.put_metric("FilesChanged", counts.get(L.CHANGED, 0), "Count")
    metrics.put_metric("FilesFailed", counts.get(L.FAILED, 0), "Count")
    metrics.put_metric("FilesStuckDeleting", counts.get(L.DELETING, 0) + counts.get(L.APPROVED, 0), "Count")
    metrics.put_metric("ApprovalSignatureInvalid", len(summary["approvalSignatureInvalid"]), "Count")
    metrics.put_metric("BytesVerified", summary["bytesVerified"], "Bytes")
    metrics.put_metric("BytesDeleted", summary["bytesDeleted"], "Bytes")
    metrics.flush()

    session = boto3.Session()
    if cfg.sns_topic_arn:
        session.client("sns").publish(
            TopicArn=cfg.sns_topic_arn,
            Subject=f"Archive run {run_id}: {summary['outcome']}"[:100],
            Message=_message(cfg, run_id, key, summary),
        )
    try:
        session.client("ssm").delete_parameter(Name=f"/{cfg.stack_name}/approvals/{run_id}")
    except ClientError as e:
        if e.response["Error"]["Code"] != "ParameterNotFound":
            raise
    return {"resultKey": key, "filesByStatus": summary["filesByStatus"], "outcome": summary["outcome"]}
