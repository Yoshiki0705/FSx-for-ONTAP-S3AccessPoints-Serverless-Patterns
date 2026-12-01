"""Read-only views of FSx for ONTAP data protection through the Amazon FSx API.

Outside the VPC and without an ONTAP credential, for the reason ``platform-discovery``
gives: it answers the AWS control plane, so it still answers when the ONTAP management
path does not. It can only read. Writes arrive in later changes, each in its own
function with its own role (docs/ja/portal-fsx-api-authz-design.md).

Actions:
    listSnapmirrorRelationships - SnapMirror relationships whose destination is on the
        configured file system, from ``DescribeSnapmirrorRelationships``.
    listSnapshots - Snapshots of the configured file system (optionally one volume), from
        ``DescribeSnapshots``. Each row says whether the portal created it (``ManagedBy``
        tag) and whether it is locked, so the screen can show why a delete is refused.

Environment:
    FSX_FILE_SYSTEM_ID: The file system (fs-...) the screens operate on. Unset makes
        every action answer ``configured: false`` rather than reading the whole account.
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any

import boto3
from botocore.config import Config as BotoConfig

logger = logging.getLogger()
logger.setLevel(logging.INFO)

FILE_SYSTEM_ID = os.environ.get("FSX_FILE_SYSTEM_ID", "").strip()

# One attempt and short bounds: the browser is waiting, and a retry doubles what an
# unreachable endpoint costs. The browser re-reads on its own interval.
_FSX_TIMEOUTS = BotoConfig(
    connect_timeout=2,
    read_timeout=10,
    retries={"max_attempts": 2, "mode": "standard"},
)

_MAX_PAGES = 20

# The tag the write function puts on every snapshot it creates, and the only ones it deletes.
MANAGED_BY_TAG = "ManagedBy"
MANAGED_BY_VALUE = "portal"
_VOLUME_ID = re.compile(r"^fsvol-[0-9a-f]{17}$")


def _client() -> Any:
    """Build the FSx client. A function so tests replace it without touching boto3."""
    return boto3.client("fsx", config=_FSX_TIMEOUTS)


def _describe_all(client: Any, file_system_id: str) -> list[dict[str, Any]]:
    """Return every SnapMirror relationship of one file system.

    The ``file-system-id`` filter is always sent. IAM cannot narrow the read: the action
    defines no resource type, so without the filter the call answers for every file system
    in the account and Region, and nothing but this code keeps the screen to one.
    """
    relationships: list[dict[str, Any]] = []
    token: str | None = None
    for _ in range(_MAX_PAGES):
        request: dict[str, Any] = {
            "Filters": [{"Name": "file-system-id", "Values": [file_system_id]}],
        }
        if token:
            request["NextToken"] = token
        response = client.describe_snapmirror_relationships(**request)
        relationships.extend(response.get("SnapmirrorRelationships", []))
        token = response.get("NextToken")
        if not token:
            return relationships
    logger.warning("SnapMirror relationship listing stopped after %d pages", _MAX_PAGES)
    return relationships


def _shape(item: dict[str, Any]) -> dict[str, Any]:
    """Reduce one relationship to the fields the screen shows."""
    transfer = item.get("TransferState") or {}
    return {
        "id": item.get("SnapmirrorRelationshipId", ""),
        "lifecycle": item.get("Lifecycle", ""),
        "state": item.get("State", ""),
        "healthy": bool(item.get("Healthy", False)),
        "unhealthyReason": (item.get("UnhealthyReason") or {}).get("Message", "")
        if isinstance(item.get("UnhealthyReason"), dict)
        else str(item.get("UnhealthyReason") or ""),
        "lagTimeInMinutes": item.get("LagTimeInMinutes"),
        "sourcePath": (item.get("Source") or {}).get("Path", ""),
        "destinationPath": (item.get("Destination") or {}).get("Path", ""),
        "destinationVolumeId": (item.get("Destination") or {}).get("VolumeId", ""),
        "policyName": (item.get("SnapmirrorPolicy") or {}).get("PolicyName", ""),
        "transferState": transfer.get("State", ""),
        "transferBytes": transfer.get("BytesTransferred"),
    }


def _list_snapmirror_relationships() -> dict[str, Any]:
    if not FILE_SYSTEM_ID:
        return {
            "configured": False,
            "reason": "FSX_FILE_SYSTEM_ID is not set; set fsxFileSystemId in portal-config.ts",
            "relationships": [],
        }
    try:
        items = _describe_all(_client(), FILE_SYSTEM_ID)
    except AttributeError as exc:
        # The runtime's bundled boto3 predates the operation. The layer in backend.ts
        # prevents it; naming it here keeps a missing layer from reading as "AttributeError".
        logger.error("The SDK in this function does not know DescribeSnapmirrorRelationships: %s", exc)
        return {"configured": True, "error": "SdkTooOld", "relationships": []}
    except Exception as exc:  # noqa: BLE001 - report the AWS error to the admin, not a stack trace
        code = getattr(exc, "response", {}).get("Error", {}).get("Code", type(exc).__name__)
        logger.error("DescribeSnapmirrorRelationships failed: %s: %s", code, exc)
        return {"configured": True, "error": code, "relationships": []}
    return {
        "configured": True,
        "fileSystemId": FILE_SYSTEM_ID,
        "relationships": [_shape(item) for item in items],
    }


def _snapshot_filters(file_system_id: str, volume_id: str) -> list[dict[str, Any]]:
    """Build the DescribeSnapshots filters.

    The ``file-system-id`` filter is always first and always present, for the same reason
    as the SnapMirror read: ``DescribeSnapshots`` defines no resource type, so IAM cannot
    keep the call to one file system. ``volume-id`` narrows further when given.
    """
    filters: list[dict[str, Any]] = [{"Name": "file-system-id", "Values": [file_system_id]}]
    if volume_id:
        filters.append({"Name": "volume-id", "Values": [volume_id]})
    return filters


def _describe_snapshots(client: Any, file_system_id: str, volume_id: str) -> list[dict[str, Any]]:
    """Return every snapshot of the file system, following ``NextToken``."""
    snapshots: list[dict[str, Any]] = []
    token: str | None = None
    for _ in range(_MAX_PAGES):
        request: dict[str, Any] = {"Filters": _snapshot_filters(file_system_id, volume_id)}
        if token:
            request["NextToken"] = token
        response = client.describe_snapshots(**request)
        snapshots.extend(response.get("Snapshots", []))
        token = response.get("NextToken")
        if not token:
            return snapshots
    logger.warning("Snapshot listing stopped after %d pages", _MAX_PAGES)
    return snapshots


def _iso(value: Any) -> str:
    """Render a boto3 datetime (or nothing) as an ISO 8601 string."""
    return value.isoformat() if hasattr(value, "isoformat") else str(value or "")


def _shape_snapshot(item: dict[str, Any]) -> dict[str, Any]:
    """Reduce one snapshot to the fields the screen shows.

    ``locked`` is true when ONTAP reports an expiry or a snapshot-lock expiry. The FSx
    response carries no separate lock flag, so this is the closest signal it offers; the
    write function refuses on the same signal.
    """
    tags = {t.get("Key"): t.get("Value") for t in item.get("Tags") or []}
    ontap = item.get("OntapConfiguration") or {}
    expiry = _iso(ontap.get("ExpiryTime"))
    lock_expiry = _iso(ontap.get("SnaplockExpiryTime"))
    return {
        "id": item.get("SnapshotId", ""),
        "name": item.get("Name", ""),
        "volumeId": item.get("VolumeId", ""),
        "lifecycle": item.get("Lifecycle", ""),
        "creationTime": _iso(item.get("CreationTime")),
        "managedByPortal": tags.get(MANAGED_BY_TAG) == MANAGED_BY_VALUE,
        "locked": bool(expiry or lock_expiry),
        "expiryTime": expiry,
        "snaplockExpiryTime": lock_expiry,
    }


def _list_snapshots(event: dict[str, Any]) -> dict[str, Any]:
    if not FILE_SYSTEM_ID:
        return {
            "configured": False,
            "reason": "FSX_FILE_SYSTEM_ID is not set; set fsxFileSystemId in portal-config.ts",
            "snapshots": [],
        }
    volume_id = str(event.get("volumeId") or "").strip()
    if volume_id and not _VOLUME_ID.match(volume_id):
        return {"configured": True, "error": "InvalidVolumeId", "snapshots": []}
    try:
        items = _describe_snapshots(_client(), FILE_SYSTEM_ID, volume_id)
    except Exception as exc:  # noqa: BLE001 - report the AWS error to the admin, not a stack trace
        code = getattr(exc, "response", {}).get("Error", {}).get("Code", type(exc).__name__)
        logger.error("DescribeSnapshots failed: %s: %s", code, exc)
        return {"configured": True, "error": code, "snapshots": []}
    return {
        "configured": True,
        "fileSystemId": FILE_SYSTEM_ID,
        "snapshots": [_shape_snapshot(item) for item in items],
    }


def handler(event: dict[str, Any], context: object) -> dict[str, Any]:
    """Route a dispatch call.

    Args:
        event: The dispatch payload. ``action`` selects the operation.
        context: The Lambda context, unused.

    Returns:
        The response payload for the resolver.
    """
    action = event.get("action", "")
    if action == "listSnapmirrorRelationships":
        return _list_snapmirror_relationships()
    if action == "listSnapshots":
        return _list_snapshots(event)
    return {"error": f"Unknown action: {action}"}
