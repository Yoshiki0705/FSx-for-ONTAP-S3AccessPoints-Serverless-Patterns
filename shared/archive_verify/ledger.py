"""DynamoDB ledger: one item per (runId, key) with the state of that file.

Status values, in the order a file normally passes through them::

    SELECTED -> RECORDED -> COPIED -> VERIFIED -> APPROVED -> DELETING -> DELETED
    DELETED -> RESTORED -> RESTORE_VERIFIED

``APPROVED`` is written only by the approval step, for the items of one run, after a person
approved that run. ``DELETING`` is the claim a delete holds while it removes the file; it is
the state an item is left in when a delete is interrupted.

Side exits: ``CHANGED`` (the source changed after it was recorded), ``MISMATCH``
(the archived copy did not match), ``FAILED`` (an unexpected error),
``SKIPPED_TOO_LARGE`` (above the Access Point upload limit, never copied) and
``RESTORE_MISMATCH`` (the restored file does not match the ledger digest) and
``RESTORED_IN_BUCKET`` (above the Access Point upload limit: the S3 Glacier restore was requested,
the file was not copied to the Access Point and is downloaded from the archive bucket). Only
``APPROVED`` items can become ``DELETING``; each transition is a conditional write, so two
concurrent runs cannot both claim the delete.

The ingest direction (objects copied from a general purpose bucket to the Access Point) writes items
with ``direction == "INGEST"`` and its own statuses::

    INGEST_LISTED -> INGEST_APPROVED -> INGESTED -> INGEST_VERIFIED

with side exits ``INGEST_MISMATCH``, ``EXISTS`` (the Access Point already had the key; nothing was
written), ``RESTORED_IN_BUCKET`` (above the Access Point upload limit) and ``FAILED``. None
of these is ``APPROVED``, so the delete step can never select an ingest item, and it refuses an item whose
``direction`` is ``INGEST`` as well.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)

# The latest approval signature lives in the same table under a reserved partition, so no run's
# ``query_run`` returns it and no extra table is needed.
CHAIN_RUN_ID = "#CHAIN"
CHAIN_KEY = "head"

SELECTED = "SELECTED"
RECORDED = "RECORDED"
COPIED = "COPIED"
VERIFIED = "VERIFIED"
APPROVED = "APPROVED"
DELETING = "DELETING"
DELETED = "DELETED"
RESTORED = "RESTORED"
RESTORE_VERIFIED = "RESTORE_VERIFIED"
RESTORE_MISMATCH = "RESTORE_MISMATCH"
RESTORED_IN_BUCKET = "RESTORED_IN_BUCKET"
SKIPPED_TOO_LARGE = "SKIPPED_TOO_LARGE"
# Ingest direction. ``direction`` marks the item; its statuses never overlap with the archive ones.
DIRECTION_INGEST = "INGEST"
INGEST_LISTED = "INGEST_LISTED"
INGEST_APPROVED = "INGEST_APPROVED"
INGESTED = "INGESTED"
INGEST_VERIFIED = "INGEST_VERIFIED"
INGEST_MISMATCH = "INGEST_MISMATCH"
EXISTS = "EXISTS"
CHANGED = "CHANGED"
MISMATCH = "MISMATCH"
FAILED = "FAILED"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _plain(value: Any) -> Any:
    """Convert DynamoDB ``Decimal`` back to int/float for JSON."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


class Ledger:
    """Thin wrapper over the ledger table."""

    def __init__(self, table_name: str, session: boto3.Session | None = None):
        self._table = (session or boto3.Session()).resource("dynamodb").Table(table_name)

    def put(self, run_id: str, key: str, status: str, **attrs: Any) -> None:
        """Create or replace the item for ``(run_id, key)``."""
        item = {"runId": run_id, "key": key, "status": status, "updatedAt": now_iso(), **attrs}
        self._table.put_item(Item={k: v for k, v in item.items() if v is not None})

    def get(self, run_id: str, key: str) -> dict | None:
        resp = self._table.get_item(Key={"runId": run_id, "key": key}, ConsistentRead=True)
        item = resp.get("Item")
        return _plain(item) if item else None

    def update(
        self,
        run_id: str,
        key: str,
        status: str,
        *,
        only_if_status: str | tuple[str, ...] | None = None,
        also_if: dict[str, Any] | None = None,
        **attrs: Any,
    ) -> bool:
        """Set ``status`` and attributes. Returns False if a condition did not hold.

        ``only_if_status`` is the set of statuses the item may be in; ``also_if`` adds attribute
        equalities that must hold as well (for example the claim a delete holds).
        """
        values = {k: v for k, v in {"status": status, "updatedAt": now_iso(), **attrs}.items() if v is not None}
        names = {f"#a{i}": k for i, k in enumerate(values)}
        expr = "SET " + ", ".join(f"#a{i} = :v{i}" for i in range(len(values)))
        expr_values = {f":v{i}": v for i, v in enumerate(values.values())}
        kwargs: dict[str, Any] = {
            "Key": {"runId": run_id, "key": key},
            "UpdateExpression": expr,
            "ExpressionAttributeNames": names,
            "ExpressionAttributeValues": expr_values,
        }
        if only_if_status is not None:
            allowed = (only_if_status,) if isinstance(only_if_status, str) else only_if_status
            names["#cond"] = "status"
            conds = []
            for i, s in enumerate(allowed):
                expr_values[f":s{i}"] = s
                conds.append(f"#cond = :s{i}")
            kwargs["ConditionExpression"] = "(" + " OR ".join(conds) + ")"
        else:
            kwargs["ConditionExpression"] = "attribute_exists(runId)"
        for j, (attr, value) in enumerate((also_if or {}).items()):
            names[f"#x{j}"] = attr
            expr_values[f":x{j}"] = value
            kwargs["ConditionExpression"] += f" AND #x{j} = :x{j}"
        try:
            self._table.update_item(**kwargs)
            return True
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise

    def chain_head(self) -> dict | None:
        """The item that holds the latest approval signature, or None before the first approval."""
        return self.get(CHAIN_RUN_ID, CHAIN_KEY)

    def advance_chain(self, prev_signature: str, signature: str, run_id: str, approved_at: str) -> bool:
        """Set the chain head to ``signature`` only if it still equals ``prev_signature``.

        ``""`` means no head exists yet. False means another approval moved the head first: the caller
        re-reads it and signs again, so two approvals cannot extend the same predecessor.
        """
        values = {":s": signature, ":r": run_id, ":a": approved_at, ":u": now_iso()}
        kwargs: dict[str, Any] = {
            "Key": {"runId": CHAIN_RUN_ID, "key": CHAIN_KEY},
            "UpdateExpression": "SET #sig = :s, approvalRunId = :r, approvedAt = :a, updatedAt = :u",
            "ExpressionAttributeNames": {"#sig": "signature"},
        }
        if prev_signature:
            kwargs["ConditionExpression"] = "#sig = :p"
            values[":p"] = prev_signature
        else:
            kwargs["ConditionExpression"] = "attribute_not_exists(#sig)"
        kwargs["ExpressionAttributeValues"] = values
        try:
            self._table.update_item(**kwargs)
            return True
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise

    def has_items(self, run_id: str) -> bool:
        """True when the run already has at least one ledger item."""
        resp = self._table.query(KeyConditionExpression=Key("runId").eq(run_id), Limit=1, ConsistentRead=True)
        return bool(resp.get("Items"))

    def query_run(self, run_id: str, *, status: str | None = None, key_prefix: str = "") -> list[dict]:
        """All items of a run, optionally filtered by status and key prefix."""
        cond = Key("runId").eq(run_id)
        if key_prefix:
            cond = cond & Key("key").begins_with(key_prefix)
        kwargs: dict[str, Any] = {"KeyConditionExpression": cond, "ConsistentRead": True}
        items: list[dict] = []
        while True:
            resp = self._table.query(**kwargs)
            items.extend(_plain(i) for i in resp.get("Items", []))
            if "LastEvaluatedKey" not in resp:
                break
            kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
        if status:
            items = [i for i in items if i.get("status") == status]
        return items
