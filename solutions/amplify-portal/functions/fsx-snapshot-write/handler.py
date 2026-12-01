"""Create and delete FSx for ONTAP snapshots through the Amazon FSx API.

Outside the VPC and without an ONTAP credential. Its role can create, tag and delete
snapshots and read them back; it cannot read secrets, buckets or tables. Reading the list
is a separate function (``fsx-read``) so a fault in the screen's read path cannot become a
state change (docs/ja/portal-fsx-api-authz-design.md, screen 2).

Actions:
    createSnapshot - ``CreateSnapshot`` with the tag ``ManagedBy=portal``.
    deleteSnapshot - ``DeleteSnapshot``, only for a snapshot the portal created and that
        carries no lock or expiry. Requires ``confirm: true``.

Locking a snapshot (Tamperproof) and the snapshot policies stay on the ONTAP REST path.

Environment:
    FSX_FILE_SYSTEM_ID: The file system (fs-...) the screen operates on. The deployment
        refuses to synthesize without it; if it is empty here anyway, every action refuses.

Audit: every attempt writes one structured log line with ``userId`` and ``invokedVia``
(set by the AppSync resolver) and the target. The portal has no shared ledger for this yet;
the AWS side of each call is in CloudTrail under the function role.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

import boto3
from botocore.config import Config as BotoConfig

logger = logging.getLogger()
logger.setLevel(logging.INFO)

FILE_SYSTEM_ID = os.environ.get("FSX_FILE_SYSTEM_ID", "").strip()

# Must match the tag the IAM conditions name (amplify/backend.ts) and the read function.
MANAGED_BY_TAG = "ManagedBy"
MANAGED_BY_VALUE = "portal"

_VOLUME_ID = re.compile(r"^fsvol-[0-9a-f]{17}$")
_SNAPSHOT_ID = re.compile(r"^fsvolsnap-[0-9a-f]{17}$")
# FSx's own rule for a snapshot name (SnapshotName in the service model).
_SNAPSHOT_NAME = re.compile(r"^[a-zA-Z0-9_:.-]{1,203}$")

_FSX_TIMEOUTS = BotoConfig(
    connect_timeout=2,
    read_timeout=10,
    retries={"max_attempts": 2, "mode": "standard"},
)


def _client() -> Any:
    """Build the FSx client. A function so tests replace it without touching boto3."""
    return boto3.client("fsx", config=_FSX_TIMEOUTS)


def _error_code(exc: Exception) -> str:
    """The AWS error code of an exception, or its class name."""
    return getattr(exc, "response", {}).get("Error", {}).get("Code", type(exc).__name__)


def _audit(event: dict[str, Any], action: str, target: str, outcome: str) -> None:
    """Write the one audit line for an attempt.

    ``userId`` and ``invokedVia`` come from the resolver, which sets them after the caller's
    params, so a caller cannot choose them. A call that did not arrive through AppSync is
    logged at warning level: it bypassed the group check.
    """
    record = {
        "audit": "fsx-snapshot-write",
        "action": action,
        "target": target,
        "outcome": outcome,
        "userId": event.get("userId"),
        "invokedVia": event.get("invokedVia"),
        "fileSystemId": FILE_SYSTEM_ID,
    }
    level = logging.INFO if event.get("invokedVia") == "appsync" else logging.WARNING
    logger.log(level, json.dumps(record))


def _not_configured() -> dict[str, Any]:
    return {
        "success": False,
        "configured": False,
        "error": "FSX_FILE_SYSTEM_ID is not set; set fsxFileSystemId in portal-config.ts",
    }


def _volume_in_file_system(client: Any, volume_id: str) -> bool:
    """True when the volume exists and belongs to the configured file system."""
    if not volume_id:
        return False
    volumes = client.describe_volumes(VolumeIds=[volume_id]).get("Volumes", [])
    return bool(volumes) and volumes[0].get("FileSystemId") == FILE_SYSTEM_ID


def _portal_tag(client: Any, resource_arn: str) -> bool:
    """Whether the resource carries ``ManagedBy=portal``."""
    if not resource_arn:
        return False
    tags = client.list_tags_for_resource(ResourceARN=resource_arn).get("Tags", [])
    return any(t.get("Key") == MANAGED_BY_TAG and t.get("Value") == MANAGED_BY_VALUE for t in tags)


def _create_snapshot(event: dict[str, Any]) -> dict[str, Any]:
    volume_id = event.get("volumeId", "")
    name = event.get("name", "")
    if not volume_id:
        return {"success": False, "error": "volumeId is required"}
    if not name:
        return {"success": False, "error": "name is required"}
    if not isinstance(volume_id, str) or not _VOLUME_ID.match(volume_id):
        return {"success": False, "error": "InvalidVolumeId"}
    if not isinstance(name, str) or not _SNAPSHOT_NAME.match(name):
        return {"success": False, "error": "InvalidSnapshotName"}
    client = _client()
    try:
        if not _volume_in_file_system(client, volume_id):
            _audit(event, "createSnapshot", volume_id, "refused:VolumeNotInFileSystem")
            return {"success": False, "error": "VolumeNotInFileSystem"}
        response = client.create_snapshot(
            Name=name,
            VolumeId=volume_id,
            # The tag is what lets this function (and only this one) delete the snapshot
            # later. The IAM statement for fsx:TagResource requires exactly this value.
            Tags=[{"Key": MANAGED_BY_TAG, "Value": MANAGED_BY_VALUE}],
        )
    except Exception as exc:  # noqa: BLE001 - the admin needs the AWS error code
        code = _error_code(exc)
        logger.error("CreateSnapshot failed: %s: %s", code, exc)
        _audit(event, "createSnapshot", volume_id, f"error:{code}")
        return {"success": False, "error": code}
    snapshot = response.get("Snapshot") or {}
    _audit(event, "createSnapshot", snapshot.get("SnapshotId", volume_id), "accepted")
    return {
        "success": True,
        "snapshotId": snapshot.get("SnapshotId", ""),
        "volumeId": volume_id,
        "lifecycle": snapshot.get("Lifecycle", ""),
    }


def _delete_snapshot(event: dict[str, Any]) -> dict[str, Any]:
    snapshot_id = event.get("snapshotId", "")
    if not snapshot_id:
        return {"success": False, "error": "snapshotId is required"}
    if not isinstance(snapshot_id, str) or not _SNAPSHOT_ID.match(snapshot_id):
        return {"success": False, "error": "InvalidSnapshotId"}
    confirm = event.get("confirm")
    if not confirm:
        return {"success": False, "error": "ConfirmationRequired"}
    # `is True`, not truthiness: the string "false" must not count as confirmation.
    if confirm is not True:
        return {"success": False, "error": "ConfirmationRequired"}
    client = _client()
    try:
        # Not a `file-system-id` filter: combined with another selector it did not narrow
        # the result (measured 2026-12-01). The snapshot's volume is checked against the
        # file system instead; IAM cannot, because the snapshot ARN carries the volume ID.
        found = client.describe_snapshots(SnapshotIds=[snapshot_id]).get("Snapshots", [])
        snapshot = found[0] if found else None
        in_file_system = bool(snapshot) and _volume_in_file_system(client, snapshot.get("VolumeId", ""))
        # DescribeSnapshots did not return Tags for FSx for ONTAP snapshots (measured
        # 2026-12-01), so ownership is read with ListTagsForResource.
        owned = in_file_system and _portal_tag(client, snapshot.get("ResourceARN", ""))
    except Exception as exc:  # noqa: BLE001
        code = _error_code(exc)
        logger.error("Reading the snapshot before delete failed: %s: %s", code, exc)
        _audit(event, "deleteSnapshot", snapshot_id, f"error:{code}")
        return {"success": False, "error": code}
    if not snapshot or not in_file_system:
        _audit(event, "deleteSnapshot", snapshot_id, "error:SnapshotNotFound")
        return {"success": False, "error": "SnapshotNotFound"}
    if not owned:
        # IAM would refuse this too; checking first lets the screen say why instead of
        # showing AccessDeniedException.
        _audit(event, "deleteSnapshot", snapshot_id, "refused:NotCreatedByPortal")
        return {"success": False, "error": "NotCreatedByPortal"}
    ontap = snapshot.get("OntapConfiguration") or {}
    if ontap.get("SnaplockExpiryTime") or ontap.get("ExpiryTime"):
        _audit(event, "deleteSnapshot", snapshot_id, "refused:SnapshotLocked")
        return {"success": False, "error": "SnapshotLocked"}
    try:
        response = client.delete_snapshot(SnapshotId=snapshot_id)
    except Exception as exc:  # noqa: BLE001
        code = _error_code(exc)
        logger.error("DeleteSnapshot failed: %s: %s", code, exc)
        _audit(event, "deleteSnapshot", snapshot_id, f"error:{code}")
        return {"success": False, "error": code}
    _audit(event, "deleteSnapshot", snapshot_id, "accepted")
    return {"success": True, "snapshotId": snapshot_id, "lifecycle": response.get("Lifecycle", "")}


def handler(event: dict[str, Any], context: object) -> dict[str, Any]:
    """Route a dispatch call.

    Args:
        event: The dispatch payload. ``action`` selects the operation.
        context: The Lambda context, unused.

    Returns:
        The response payload for the resolver. On failure, ``error`` is the AWS error
        code or one of this function's own refusal codes.
    """
    action = event.get("action", "")
    if action not in ("createSnapshot", "deleteSnapshot"):
        return {"error": f"Unknown action: {action}"}
    if not FILE_SYSTEM_ID:
        return _not_configured()
    if action == "createSnapshot":
        return _create_snapshot(event)
    if action == "deleteSnapshot":
        return _delete_snapshot(event)
    return {"error": f"Unknown action: {action}"}
