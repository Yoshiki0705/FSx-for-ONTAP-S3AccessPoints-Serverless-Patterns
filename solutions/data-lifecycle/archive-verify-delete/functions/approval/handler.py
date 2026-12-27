"""Build the approval manifest and ask a person to approve it.

Actions:

* ``prepare``  list the VERIFIED files, write ``manifests/<runId>.json`` (for the person) and
               ``manifests/<runId>-items.json`` (for the delete Map state). A run that was approved before
               (``resume``) writes ``manifests/<runId>/resume-<n>.json`` and ``-items.json`` instead, so the
               manifest an earlier signed record covers stays as it was. Returns the SHA-256 of the
               manifest it wrote; the state machine keeps it and hands it to ``approve``
* ``request``  store the task token in SSM Parameter Store (SecureString) and publish an SNS
               message that says how to approve or reject. The token is never in the message.
* ``approve``  (``direction: INGEST`` marks the ingest direction: the listed ``INGEST_LISTED`` items become
               ``INGEST_APPROVED`` and the signed record covers them; nothing else changes)
               runs after a person sent ``SendTaskSuccess``. Refuses (``MANIFEST_CHANGED``) when the stored
               manifest no longer hashes to the digest ``prepare`` returned: what the approver was shown is
               what is signed. Checks the approver against the person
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

MAX_REFERENCE_CHARS = 256

# Minimum storage duration of the classes the pattern writes (Amazon S3 User Guide, "Comparing the Amazon S3
# storage classes", checked 2026-12-08). A file deleted from the archive bucket earlier is billed for the rest.
MIN_STORAGE_DAYS = {"GLACIER_IR": 90, "GLACIER": 90, "DEEP_ARCHIVE": 180}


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


def _next_round(cfg: RuntimeConfig, run_id: str, session: boto3.Session | None) -> int:
    """The round the next approval of this run will take: one more than the signed records it already has.

    A resumed run is prepared again. Round 1 writes ``manifests/<runId>.json``; a later round writes its own
    manifest, because the signed record of an earlier round holds the SHA-256 of the manifest it covered and
    the audit tool compares the two. Without signing there is no record to protect, so the round stays 1.
    """
    if not cfg.approval_signing:
        return 1
    round_no = 1
    while S.existing_record(cfg.archive_bucket, run_id, session, round_no) is not None:
        round_no += 1
        if round_no > S.MAX_APPROVAL_ROUNDS:
            raise S.ChainConflictError(f"{run_id} has been approved {S.MAX_APPROVAL_ROUNDS} times; use a new runId")
    return round_no


def prepare(
    cfg: RuntimeConfig, event: dict, ledger: Ledger | None = None, session: boto3.Session | None = None
) -> dict:
    run_id = event["runId"]
    ledger = ledger or Ledger(cfg.ledger_table)
    items = ledger.query_run(run_id)
    verified = [i for i in items if eligible(i)]
    excluded = [i for i in items if not eligible(i)]
    rule = {
        "selection": event.get("selection"),
        "olderThanDays": event.get("olderThanDays"),
        "prefix": event.get("prefix"),
        "maxFiles": event.get("maxFiles"),
        "filters": event.get("filters"),
    }
    manifest = {
        "runId": run_id,
        "generatedAt": L.now_iso(),
        "dryRun": event.get("dryRun", True),
        "storageClass": event.get("storageClass"),
        # What chose these files. A reader cannot tell "not read for a year" from the file list alone.
        "selectionRule": rule,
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
                # The time the selection rule was applied to. ``atime`` only when ONTAP reported one.
                "lastModified": i.get("lastModified"),
                **({"atime": i["attrs"]["atime"]} if (i.get("attrs") or {}).get("atime") else {}),
            }
            for i in verified
        ],
        "notDeletable": [{"key": i["key"], "status": i.get("status")} for i in excluded],
    }
    manifest_key, items_key = S.manifest_keys(run_id, _next_round(cfg, run_id, session))
    manifest_sha256 = put_json(cfg.archive_bucket, manifest_key, manifest, session)
    put_json(cfg.archive_bucket, items_key, [{"key": f["key"]} for f in manifest["files"]])
    return {
        "count": len(verified),
        "excluded": len(excluded),
        "totalBytes": manifest["totalBytes"],
        "bucket": cfg.archive_bucket,
        "manifestKey": manifest_key,
        "manifestSha256": manifest_sha256,
        "selectionRule": rule,
        "storageClass": event.get("storageClass"),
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
    reference: str | None = None,
    manifest_digest: str | None = None,
) -> tuple[dict, str]:
    """Sign the approval of ``items``. Returns the ledger attributes to write and the ``approvedAt`` to use.

    A retry of this step (Step Functions retries it on service errors) finds the record the first
    attempt wrote and reuses it, with its ``approvedAt``, instead of signing a second record for the run.
    Raises when the approval cannot be signed or chained; the caller then marks nothing.
    """
    run_id = event["runId"]
    manifest_key = event.get("manifestKey") or f"{MANIFEST_PREFIX}{run_id}.json"
    kms = kms or (session or boto3.Session()).client("kms")
    # A run that is resumed is approved by a new execution. Its record goes to the next free round of the
    # same run, chained to the head; the earlier rounds stay as they are. Only this execution's own record
    # (same execution, same approver) is reused, which is what a retry of this step finds.
    round_no = 1
    while True:
        previous = S.existing_record(cfg.archive_bucket, run_id, session, round_no)
        if previous is None:
            break
        payload = previous.get("payload") or {}
        if payload.get("executionArn") == event.get("executionArn") and payload.get("approver") == approver:
            S.verify_record(kms, cfg.approval_signing_key_id, previous)
            # The first attempt may have stopped between writing the record and advancing the head.
            ledger.advance_chain(payload["prevSignature"], previous["signature"], run_id, payload["approvedAt"])
            return (
                {"approvalSigKey": S.signed_key(run_id, round_no), "approvalPayloadSha256": previous["payloadSha256"]},
                payload["approvedAt"],
            )
        round_no += 1
        if round_no > S.MAX_APPROVAL_ROUNDS:
            raise S.ChainConflictError(f"{run_id} has been approved {S.MAX_APPROVAL_ROUNDS} times; use a new runId")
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
        reference=reference,
        round_no=round_no,
        manifest_digest=manifest_digest,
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
    reference = approval.get("reference")
    if reference is not None:
        if not isinstance(reference, str) or len(reference) > MAX_REFERENCE_CHARS:
            return {"approved": False, "reason": "INVALID_REFERENCE"}
        reference = reference.strip() or None
    requested_by = (event.get("requestedBy") or "").strip()
    if cfg.require_separate_approver:
        if not requested_by:
            return {"approved": False, "reason": "NO_REQUESTER"}
        if same_principal(requested_by, approver):
            logger.warning("refusing approval of %s: the approver is the principal that started the run", run_id)
            _forget_token(cfg, run_id, session)
            return {"approved": False, "reason": "SELF_APPROVAL"}
    expected_digest = event.get("manifestSha256")
    manifest_digest = None
    if expected_digest:
        manifest_key = event.get("manifestKey") or f"{MANIFEST_PREFIX}{run_id}.json"
        # Read once: the digest that is compared is the digest that gets signed.
        manifest_digest = S.manifest_sha256(event["bucket"], manifest_key, session)
        if manifest_digest != expected_digest:
            logger.warning("refusing approval of %s: the manifest changed after it was prepared", run_id)
            return {"approved": False, "reason": "MANIFEST_CHANGED"}
    items = get_json(event["bucket"], event["itemsKey"])
    stamp = {
        "approvedBy": approver,
        "approvedAt": L.now_iso(),
        "approvalExecutionArn": event.get("executionArn"),
        "requestedBy": requested_by or None,
        "approvalReference": reference,
    }

    if cfg.approval_signing:
        if not cfg.approval_signing_key_id:
            raise InvalidInput("APPROVAL_SIGNING is on but APPROVAL_SIGNING_KEY_ID is empty")
        signature_attrs, stamp["approvedAt"] = _sign_approval(
            cfg,
            event,
            ledger,
            items,
            approver,
            requested_by,
            stamp["approvedAt"],
            session,
            kms,
            listed,
            reference,
            manifest_digest,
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
            "reference": reference,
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


def human_bytes(n: int | float) -> str:
    """``5905580032`` as ``5.5 GiB``. The exact byte count stays in the manifest."""
    value = float(n)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024 or unit == "TiB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{n} B"  # unreachable


def _rule_lines(prepared: dict) -> str:
    """Selection rule and storage class, so the approver can check them against what they meant to archive."""
    rule = prepared.get("selectionRule") or {}
    lines = ""
    if rule.get("selection") and rule.get("olderThanDays") is not None:
        lines += (
            f"Selection: {rule['selection']} older than {rule['olderThanDays']} days, "
            f'prefix "{rule.get("prefix") or ""}", up to {rule.get("maxFiles")} files\n'
        )
    storage_class = prepared.get("storageClass")
    if storage_class:
        days = MIN_STORAGE_DAYS.get(storage_class)
        lines += f"Storage class: {storage_class}" + (
            f" (minimum storage duration {days} days: deleting an archived copy earlier is billed for the rest)\n"
            if days
            else "\n"
        )
    return lines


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
    digest = prepared.get("manifestSha256")
    return (
        f"Archive run {run_id}: {prepared['count']} files ({human_bytes(prepared['totalBytes'])}, "
        f"{prepared['totalBytes']} bytes) verified.\n"
        f"Mode: {'DRY RUN (nothing will be deleted)' if dry_run else 'DELETE from the Access Point after approval'}\n"
        f"{_rule_lines(prepared)}"
        f"Manifest: s3://{cfg.archive_bucket}/{prepared['manifestKey']}\n"
        + (f"Manifest SHA-256: {digest}\n" if digest else "")
        + f"Execution: {execution_arn}\n"
        f"{copies}\n{warn}{separation}"
        + (
            "Before approving a delete: the volume's own backups and snapshots keep a deleted file only for their "
            "retention period. Check that retention. After it, the archive bucket (and the second copy, if any) "
            "holds the only copy.\n"
            if not dry_run
            else ""
        )
        + "\nReview the manifest first. To approve:\n"
        f"  TOKEN=$(aws ssm get-parameter --name {param} --with-decryption --query Parameter.Value --output text)\n"
        '  aws stepfunctions send-task-success --task-token "$TOKEN" \\\n'
        '    --task-output \'{"approved": true, "approver": "<your IAM principal ARN>", '
        '"reference": "<optional: ticket or record of the data owner\'s consent>"}\'\n'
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
        f"Ingest run {run_id}: {prepared['count']} objects ({human_bytes(prepared['totalBytes'])}, "
        f"{prepared['totalBytes']} bytes) from "
        f"s3://{prepared.get('sourceBucket', '')}/ to the Access Point.\n"
        "Mode: COPY after approval. Nothing is deleted. A key that already exists on the Access Point is not overwritten.\n"
        f"Manifest: s3://{cfg.archive_bucket}/{prepared['manifestKey']}\n"
        + (f"Manifest SHA-256: {prepared['manifestSha256']}\n" if prepared.get("manifestSha256") else "")
        + f"Execution: {execution_arn}\n{warn}{separation}\n"
        "Review the manifest first. To approve:\n"
        f"  TOKEN=$(aws ssm get-parameter --name {param} --with-decryption --query Parameter.Value --output text)\n"
        '  aws stepfunctions send-task-success --task-token "$TOKEN" \\\n'
        '    --task-output \'{"approved": true, "approver": "<your IAM principal ARN>", '
        '"reference": "<optional: ticket or record of the data owner\'s consent>"}\'\n'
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
