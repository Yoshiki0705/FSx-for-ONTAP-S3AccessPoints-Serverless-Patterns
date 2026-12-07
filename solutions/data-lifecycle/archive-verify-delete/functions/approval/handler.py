"""Build the approval manifest and ask a person to approve it.

Actions:

* ``prepare``  list the VERIFIED files, write ``manifests/<runId>.json`` (for the person) and
               ``manifests/<runId>-items.json`` (for the delete Map state)
* ``request``  store the task token in SSM Parameter Store (SecureString) and publish an SNS
               message that says how to approve or reject. The token is never in the message.
* ``approve``  (``direction: INGEST`` marks the ingest direction: the listed ``INGEST_LISTED`` items become
               ``INGEST_APPROVED`` and the signed record covers them; nothing else changes)
               runs after a person sent ``SendTaskSuccess``. Checks the approver against the person
               who started the run (RequireSeparateApprover), then marks every listed item
               ``APPROVED`` in the ledger and writes ``manifests/<runId>-approval.json``. The delete
               step deletes only ``APPROVED`` items, so this is the one place approval is recorded.
               With ``ApprovalSigning`` on, it first signs the approval with a KMS key, writes
               ``manifests/<runId>-approval-signed.json`` and advances the signature chain (see
               ``shared/archive_verify/approval_sign.py``); when it cannot, nothing is marked approved.
               The task token is deleted here: it has been used.

The token is stored with the stack's own KMS key (``APPROVAL_TOKEN_KEY_ID``) when one is set, so reading
it takes ``ssm:GetParameter`` and ``kms:Decrypt`` on that key. Every other end of an approval
(rejection, timeout, a failed run) goes through ``summarize``, which deletes it; the watchdog deletes
one that outlived the approval timeout.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

import boto3

from shared.archive_verify import approval_sign as S
from shared.archive_verify import ledger as L
from shared.archive_verify.ledger import Ledger
from shared.archive_verify.plan import ACCESS_POINT_UPLOAD_LIMIT_BYTES, same_principal
from shared.archive_verify.runtime import MANIFEST_PREFIX, RuntimeConfig, get_json, put_json
from shared.exceptions import InvalidInput, lambda_error_handler
from shared.observability import trace_lambda_handler

logger = logging.getLogger(__name__)


def token_parameter(stack_name: str, run_id: str) -> str:
    return f"/{stack_name}/approvals/{run_id}"


def delete_token(stack_name: str, run_id: str, session: boto3.Session | None = None) -> bool:
    """Delete the stored task token of a run. True when it existed. Never raises for a missing one."""
    from botocore.exceptions import ClientError

    try:
        (session or boto3.Session()).client("ssm").delete_parameter(Name=token_parameter(stack_name, run_id))
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] != "ParameterNotFound":
            raise
        return False


def _forget_token(cfg: RuntimeConfig, run_id: str, session: boto3.Session | None) -> None:
    try:
        delete_token(cfg.stack_name, run_id, session)
    except Exception:  # noqa: BLE001 - best effort: summarize deletes the token again at the end of the run
        logger.warning("could not delete the task token of %s", run_id)


def eligible(item: dict) -> bool:
    """A file may be listed for deletion only when every required copy is verified."""
    if item.get("status") != L.VERIFIED:
        return False
    return not item.get("secondCopyRequired") or item.get("secondCopy") == L.VERIFIED


def prepare(cfg: RuntimeConfig, event: dict, ledger: Ledger | None = None) -> dict:
    run_id = event["runId"]
    ledger = ledger or Ledger(cfg.ledger_table)
    items = ledger.query_run(run_id)
    verified = [i for i in items if eligible(i)]
    excluded = [i for i in items if not eligible(i)]
    manifest = {
        "runId": run_id,
        "generatedAt": L.now_iso(),
        "dryRun": event.get("dryRun", True),
        "storageClass": event.get("storageClass"),
        **cfg.classification_fields(),
        "oversizeFiles": sum(1 for i in verified if int(i["size"]) > ACCESS_POINT_UPLOAD_LIMIT_BYTES),
        "archiveBucket": cfg.archive_bucket,
        "secondCopyBucket": cfg.second_copy_bucket or None,
        "totalBytes": sum(int(i["size"]) for i in verified),
        "files": [
            {
                "key": i["key"],
                "size": int(i["size"]),
                "etag": i["etag"],
                "sha256": i.get("sha256"),
                "crc64nvme": i.get("crc64nvme"),
                "archiveKey": i.get("archiveKey"),
            }
            for i in verified
        ],
        "notDeletable": [{"key": i["key"], "status": i.get("status")} for i in excluded],
    }
    items_key = f"{MANIFEST_PREFIX}{run_id}-items.json"
    manifest_key = f"{MANIFEST_PREFIX}{run_id}.json"
    put_json(cfg.archive_bucket, manifest_key, manifest)
    put_json(cfg.archive_bucket, items_key, [{"key": f["key"]} for f in manifest["files"]])
    return {
        "count": len(verified),
        "excluded": len(excluded),
        "totalBytes": manifest["totalBytes"],
        "bucket": cfg.archive_bucket,
        "manifestKey": manifest_key,
        "itemsKey": items_key,
        "oversizeFiles": manifest["oversizeFiles"],
    }


def _sign_approval(
    cfg: RuntimeConfig,
    event: dict,
    ledger: Ledger,
    items: list[dict],
    approver: str,
    requested_by: str,
    approved_at: str,
    session: boto3.Session | None,
    kms=None,
    status: str = L.VERIFIED,
) -> tuple[dict, str]:
    """Sign the approval of ``items``. Returns the ledger attributes to write and the ``approvedAt`` to use.

    A retry of this step (Step Functions retries it on service errors) finds the record the first
    attempt wrote and reuses it, with its ``approvedAt``, instead of signing a second record for the run.
    Raises when the approval cannot be signed or chained; the caller then marks nothing.
    """
    run_id = event["runId"]
    manifest_key = event.get("manifestKey") or f"{MANIFEST_PREFIX}{run_id}.json"
    kms = kms or (session or boto3.Session()).client("kms")
    previous = S.existing_record(cfg.archive_bucket, run_id, session)
    if previous is not None:
        payload = previous.get("payload") or {}
        if payload.get("executionArn") != event.get("executionArn") or payload.get("approver") != approver:
            raise S.ChainConflictError(f"{run_id} already has a signed approval from another execution or approver")
        S.verify_record(kms, cfg.approval_signing_key_id, previous)
        # The first attempt may have stopped between writing the record and advancing the head.
        ledger.advance_chain(payload["prevSignature"], previous["signature"], run_id, payload["approvedAt"])
        return (
            {"approvalSigKey": S.signed_key(run_id), "approvalPayloadSha256": previous["payloadSha256"]},
            payload["approvedAt"],
        )
    wanted = {e["key"] for e in items}
    covered = [i for i in ledger.query_run(run_id) if i["key"] in wanted and i.get("status") == status]
    attrs = S.record_approval(
        ledger=ledger,
        kms=kms,
        key_id=cfg.approval_signing_key_id,
        bucket=cfg.archive_bucket,
        run_id=run_id,
        execution_arn=event.get("executionArn"),
        approver=approver,
        requested_by=requested_by,
        approved_at=approved_at,
        manifest_key=manifest_key,
        ledger_items=covered,
        session=session,
    )
    return attrs, approved_at


def approve(
    cfg: RuntimeConfig,
    event: dict,
    ledger: Ledger | None = None,
    session: boto3.Session | None = None,
    kms=None,
) -> dict:
    """Record the approval of a run: separation check, then ``VERIFIED`` -> ``APPROVED`` per item."""
    run_id = event["runId"]
    ledger = ledger or Ledger(cfg.ledger_table)
    ingest = event.get("direction") == L.DIRECTION_INGEST
    listed, approved = (L.INGEST_LISTED, L.INGEST_APPROVED) if ingest else (L.VERIFIED, L.APPROVED)
    approval = event.get("approval") or {}
    approver = approval.get("approver")
    if approval.get("approved") is not True or not isinstance(approver, str) or not approver.strip():
        return {"approved": False, "reason": "NO_APPROVER"}
    approver = approver.strip()
    requested_by = (event.get("requestedBy") or "").strip()
    if cfg.require_separate_approver:
        if not requested_by:
            return {"approved": False, "reason": "NO_REQUESTER"}
        if same_principal(requested_by, approver):
            logger.warning("refusing approval of %s: the approver is the principal that started the run", run_id)
            _forget_token(cfg, run_id, session)
            return {"approved": False, "reason": "SELF_APPROVAL"}
    items = get_json(event["bucket"], event["itemsKey"])
    stamp = {
        "approvedBy": approver,
        "approvedAt": L.now_iso(),
        "approvalExecutionArn": event.get("executionArn"),
        "requestedBy": requested_by or None,
    }

    if cfg.approval_signing:
        if not cfg.approval_signing_key_id:
            raise InvalidInput("APPROVAL_SIGNING is on but APPROVAL_SIGNING_KEY_ID is empty")
        signature_attrs, stamp["approvedAt"] = _sign_approval(
            cfg, event, ledger, items, approver, requested_by, stamp["approvedAt"], session, kms, listed
        )
        stamp.update(signature_attrs)

    def mark(entry: dict) -> bool:
        return ledger.update(
            run_id,
            entry["key"],
            approved,
            only_if_status=listed,
            also_if={"direction": L.DIRECTION_INGEST} if ingest else None,
            **stamp,
        )

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(mark, items))
    marked = sum(results)
    put_json(
        cfg.archive_bucket,
        f"{MANIFEST_PREFIX}{run_id}-approval.json",
        {
            "runId": run_id,
            "approver": approver,
            "requestedBy": requested_by or None,
            "requireSeparateApprover": cfg.require_separate_approver,
            "direction": L.DIRECTION_INGEST if ingest else "ARCHIVE",
            "executionArn": event.get("executionArn"),
            "executionStartTime": event.get("executionStartTime"),
            "approvedAt": stamp["approvedAt"],
            "itemsListed": len(items),
            "itemsApproved": marked,
            "note": "approver and requestedBy are values the callers declared; "
            "CloudTrail StartExecution and SendTaskSuccess events name the real principals",
            **cfg.classification_fields(),
        },
        session,
    )
    _forget_token(cfg, run_id, session)
    return {"approved": True, "approvedBy": approver, "marked": marked, "notMarked": len(items) - marked}


def approval_message(
    cfg: RuntimeConfig,
    run_id: str,
    prepared: dict,
    dry_run: bool,
    execution_arn: str,
    requested_by: str | None = None,
) -> str:
    param = token_parameter(cfg.stack_name, run_id)
    copies = (
        f"Second copy: s3://{cfg.second_copy_bucket}/ (verified before deletion)"
        if cfg.second_copy_bucket
        else "COPIES: ONE. No second copy is configured; after deletion the archive bucket holds the only copy"
    )
    oversize = prepared.get("oversizeFiles", 0)
    warn = (
        f"WARNING: {oversize} file(s) exceed the Access Point upload limit and cannot be restored to the "
        "Access Point; they can only be downloaded from the archive bucket.\n"
        if oversize
        else ""
    )
    separation = (
        f"Started by: {requested_by or '(not given)'}. The approver must be a different principal "
        "(RequireSeparateApprover is on); a self-approval is refused and nothing is deleted.\n"
        if cfg.require_separate_approver and not dry_run
        else ""
    )
    return (
        f"Archive run {run_id}: {prepared['count']} files ({prepared['totalBytes']} bytes) verified.\n"
        f"Mode: {'DRY RUN (nothing will be deleted)' if dry_run else 'DELETE from the Access Point after approval'}\n"
        f"Manifest: s3://{cfg.archive_bucket}/{prepared['manifestKey']}\n"
        f"Execution: {execution_arn}\n"
        f"{copies}\n{warn}{separation}\n"
        "Review the manifest first. To approve:\n"
        f"  TOKEN=$(aws ssm get-parameter --name {param} --with-decryption --query Parameter.Value --output text)\n"
        '  aws stepfunctions send-task-success --task-token "$TOKEN" \\\n'
        '    --task-output \'{"approved": true, "approver": "<your IAM principal ARN>"}\'\n'
        "To reject:\n"
        "  aws stepfunctions send-task-failure --task-token \"$TOKEN\" --error Rejected --cause '<reason>'\n"
    )


def ingest_message(
    cfg: RuntimeConfig, run_id: str, prepared: dict, execution_arn: str, requested_by: str | None
) -> str:
    param = token_parameter(cfg.stack_name, run_id)
    warn = (
        f"WARNING: {prepared['oversizeFiles']} object(s) exceed the Access Point upload limit and will not be "
        "copied; they stay in the source bucket.\n"
        if prepared.get("oversizeFiles")
        else ""
    )
    separation = (
        f"Started by: {requested_by or '(not given)'}. The approver must be a different principal "
        "(RequireSeparateApprover is on); a self-approval is refused and nothing is copied.\n"
        if cfg.require_separate_approver
        else ""
    )
    return (
        f"Ingest run {run_id}: {prepared['count']} objects ({prepared['totalBytes']} bytes) from "
        f"s3://{prepared.get('sourceBucket', '')}/ to the Access Point.\n"
        "Mode: COPY after approval. Nothing is deleted. A key that already exists on the Access Point is not overwritten.\n"
        f"Manifest: s3://{cfg.archive_bucket}/{prepared['manifestKey']}\n"
        f"Execution: {execution_arn}\n{warn}{separation}\n"
        "Review the manifest first. To approve:\n"
        f"  TOKEN=$(aws ssm get-parameter --name {param} --with-decryption --query Parameter.Value --output text)\n"
        '  aws stepfunctions send-task-success --task-token "$TOKEN" \\\n'
        '    --task-output \'{"approved": true, "approver": "<your IAM principal ARN>"}\'\n'
        "To reject:\n"
        "  aws stepfunctions send-task-failure --task-token \"$TOKEN\" --error Rejected --cause '<reason>'\n"
    )


def request(cfg: RuntimeConfig, event: dict, session: boto3.Session | None = None) -> dict:
    session = session or boto3.Session()
    run_id = event["runId"]
    ingest = event.get("direction") == L.DIRECTION_INGEST
    if not event.get("taskToken"):
        raise InvalidInput("taskToken is required")
    kwargs = {"KeyId": cfg.approval_token_key_id} if cfg.approval_token_key_id else {}
    session.client("ssm").put_parameter(
        Name=token_parameter(cfg.stack_name, run_id),
        Value=event["taskToken"],
        Type="SecureString",
        Overwrite=True,
        Description=f"Task token for {'ingest' if ingest else 'archive'} run {run_id}. Delete after the run.",
        **kwargs,
    )
    session.client("sns").publish(
        TopicArn=cfg.sns_topic_arn,
        Subject=f"Approval needed: {'ingest' if ingest else 'archive'} run {run_id}"[:100],
        Message=(
            ingest_message(cfg, run_id, event["prepared"], event.get("executionArn", ""), event.get("requestedBy"))
            if ingest
            else approval_message(
                cfg,
                run_id,
                event["prepared"],
                bool(event.get("dryRun", True)),
                event.get("executionArn", ""),
                event.get("requestedBy"),
            )
        ),
    )
    return {"requested": True}


@trace_lambda_handler
@lambda_error_handler
def handler(event, context):
    cfg = RuntimeConfig.from_env()
    action = event.get("action")
    if action == "prepare":
        return prepare(cfg, event)
    if action == "request":
        return request(cfg, event)
    if action == "approve":
        return approve(cfg, event)
    raise InvalidInput(f"unknown action {action!r}")
