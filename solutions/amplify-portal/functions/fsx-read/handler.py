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
    listClusterPeers - Cluster peers of the configured file system, from
        ``DescribeClusterPeers``, with the ONTAP error of a peer that did not form.
    listSvmPeers - SVM peers of the configured file system, from
        ``DescribeStorageVirtualMachinePeers``. Both peer lists say whether the portal
        created the peer (``ManagedBy`` tag), which is what lets the screen explain a
        refused delete.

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
    """Build the DescribeSnapshots filter: one filter, never two.

    Measured 2026-12-01 against FSx for ONTAP: ``file-system-id`` together with
    ``volume-id`` returned the file system's snapshots on every volume, not the
    intersection. So a volume is listed by ``volume-id`` alone, after the caller has
    checked that the volume belongs to the configured file system, and the result is
    filtered again by ``VolumeId``. Without a volume, ``file-system-id`` alone keeps the
    call to one file system; ``DescribeSnapshots`` defines no resource type, so IAM cannot.
    """
    if volume_id:
        return [{"Name": "volume-id", "Values": [volume_id]}]
    return [{"Name": "file-system-id", "Values": [file_system_id]}]


def _volume_in_file_system(client: Any, volume_id: str, file_system_id: str) -> bool:
    """True when the volume exists and belongs to the configured file system."""
    volumes = client.describe_volumes(VolumeIds=[volume_id]).get("Volumes", [])
    return bool(volumes) and volumes[0].get("FileSystemId") == file_system_id


def _describe_snapshots(client: Any, file_system_id: str, volume_id: str) -> list[dict[str, Any]]:
    """Return the snapshots of the file system, or of one of its volumes, following pages."""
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
            break
    else:
        logger.warning("Snapshot listing stopped after %d pages", _MAX_PAGES)
    if volume_id:
        snapshots = [s for s in snapshots if s.get("VolumeId") == volume_id]
    return snapshots


def _portal_tag(client: Any, resource_arn: str) -> bool:
    """Whether the resource carries ``ManagedBy=portal``.

    Read with ``ListTagsForResource`` because ``DescribeSnapshots`` did not return the
    ``Tags`` of FSx for ONTAP snapshots (measured 2026-12-01: ``Tags`` absent on a
    snapshot that ``ListTagsForResource`` showed as tagged).
    """
    tags = client.list_tags_for_resource(ResourceARN=resource_arn).get("Tags", [])
    return any(t.get("Key") == MANAGED_BY_TAG and t.get("Value") == MANAGED_BY_VALUE for t in tags)


def _iso(value: Any) -> str:
    """Render a boto3 datetime (or nothing) as an ISO 8601 string."""
    return value.isoformat() if hasattr(value, "isoformat") else str(value or "")


def _shape_snapshot(item: dict[str, Any], managed_by_portal: bool | None) -> dict[str, Any]:
    """Reduce one snapshot to the fields the screen shows.

    ``locked`` is true when ONTAP reports an expiry or a snapshot-lock expiry. The FSx
    response carries no separate lock flag, so this is the closest signal it offers; the
    write function refuses on the same signal.
    """
    ontap = item.get("OntapConfiguration") or {}
    expiry = _iso(ontap.get("ExpiryTime"))
    lock_expiry = _iso(ontap.get("SnaplockExpiryTime"))
    return {
        "id": item.get("SnapshotId", ""),
        "name": item.get("Name", ""),
        "volumeId": item.get("VolumeId", ""),
        "lifecycle": item.get("Lifecycle", ""),
        "creationTime": _iso(item.get("CreationTime")),
        # None when tags were not read (listing without a volume): one call per snapshot
        # across the whole file system is not worth it for a column.
        "managedByPortal": managed_by_portal,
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
    client = _client()
    try:
        if volume_id and not _volume_in_file_system(client, volume_id, FILE_SYSTEM_ID):
            return {"configured": True, "error": "VolumeNotInFileSystem", "snapshots": []}
        items = _describe_snapshots(client, FILE_SYSTEM_ID, volume_id)
        shaped = [
            _shape_snapshot(
                item,
                _portal_tag(client, item["ResourceARN"]) if volume_id and item.get("ResourceARN") else None,
            )
            for item in items
        ]
    except Exception as exc:  # noqa: BLE001 - report the AWS error to the admin, not a stack trace
        code = getattr(exc, "response", {}).get("Error", {}).get("Code", type(exc).__name__)
        logger.error("Snapshot listing failed: %s: %s", code, exc)
        return {"configured": True, "error": code, "snapshots": []}
    return {"configured": True, "fileSystemId": FILE_SYSTEM_ID, "snapshots": shaped}


def _describe_peers(client: Any, operation: str, result_key: str, file_system_id: str) -> list[dict[str, Any]]:
    """Return the cluster peers or SVM peers of one file system, following pages.

    One filter only, ``file-system-id``: the measured finding for ``DescribeSnapshots``
    (combined filters did not narrow) is why this does not add a second selector. Rows
    that still belong to another file system are dropped, because the two peer
    ``Describe*`` actions define no resource type, so IAM cannot keep the call to one file
    system and the filter is the only thing that does.

    Args:
        client: The FSx client.
        operation: ``describe_cluster_peers`` or ``describe_storage_virtual_machine_peers``.
        result_key: ``ClusterPeers`` or ``StorageVirtualMachinePeers``.
        file_system_id: The configured file system.
    """
    rows: list[dict[str, Any]] = []
    token: str | None = None
    for _ in range(_MAX_PAGES):
        request: dict[str, Any] = {"Filters": [{"Name": "file-system-id", "Values": [file_system_id]}]}
        if token:
            request["NextToken"] = token
        response = getattr(client, operation)(**request)
        rows.extend(response.get(result_key, []))
        token = response.get("NextToken")
        if not token:
            break
    else:
        logger.warning("%s stopped after %d pages", operation, _MAX_PAGES)
    return [row for row in rows if row.get("FileSystemId") == file_system_id]


def _reason(item: dict[str, Any]) -> dict[str, str]:
    """The lifecycle transition reason, with the ONTAP error code kept apart.

    ONTAP's own code is what the operator searches for (for example 9895996 when an SVM
    peer application is refused), so it is returned as ONTAP wrote it and not summarised.
    """
    reason = item.get("LifecycleTransitionReason") or {}
    ontap = reason.get("OntapError") or {}
    return {
        "message": str(reason.get("Message") or ""),
        "ontapCode": str(ontap.get("Code") or ""),
        "ontapMessage": str(ontap.get("Message") or ""),
    }


def _shape_cluster_peer(item: dict[str, Any], managed_by_portal: bool | None) -> dict[str, Any]:
    """Reduce one cluster peer to the fields the screen shows."""
    auth = item.get("AuthenticationStatus") or {}
    return {
        "id": item.get("ClusterPeerId", ""),
        "lifecycle": item.get("Lifecycle", ""),
        "reason": _reason(item),
        "peerClusterName": item.get("PeerClusterName", ""),
        "peerAddresses": list(item.get("PeerAddresses") or []),
        "allowedSvmMode": item.get("AllowedSvmMode", ""),
        "allowedSvmIds": list(item.get("AllowedSvmIds") or []),
        "status": item.get("Status", ""),
        "authenticationState": auth.get("State", ""),
        "authenticationInUse": auth.get("InUse", ""),
        # The secret's ARN is not the secret. It is how the operator finds the passphrase
        # they must enter on the other cluster.
        "passphraseSecretArn": item.get("PassphraseSecretArn", ""),
        "managedByPortal": managed_by_portal,
    }


def _shape_svm_peer(item: dict[str, Any], managed_by_portal: bool | None) -> dict[str, Any]:
    """Reduce one SVM peer to the fields the screen shows."""
    return {
        "id": item.get("StorageVirtualMachinePeerId", ""),
        "svmId": item.get("StorageVirtualMachineId", ""),
        "lifecycle": item.get("Lifecycle", ""),
        "reason": _reason(item),
        "state": item.get("State", ""),
        "peerSvmName": item.get("PeerSvmName", ""),
        "peerSvmAlias": item.get("PeerSvmAlias", ""),
        "peerClusterName": item.get("PeerClusterName", ""),
        "applications": list(item.get("Applications") or []),
        "managedByPortal": managed_by_portal,
    }


def _managed_by_portal(client: Any, item: dict[str, Any]) -> bool | None:
    """Whether the peer carries ``ManagedBy=portal``; None when the tags could not be read.

    Read with ``ListTagsForResource`` because ``Describe*`` did not return the tags of
    FSx for ONTAP snapshots (measured 2026-12-01) and nothing says peers differ. One call
    per peer; a file system has few.
    """
    arn = item.get("ResourceARN")
    if not arn:
        return None
    try:
        return _portal_tag(client, arn)
    except Exception as exc:  # noqa: BLE001 - a missing tag read must not hide the row
        code = getattr(exc, "response", {}).get("Error", {}).get("Code", type(exc).__name__)
        logger.warning("Reading peer tags failed: %s", code)
        return None


def _list_peers(kind: str) -> dict[str, Any]:
    """List cluster peers (``kind == "cluster"``) or SVM peers (anything else)."""
    key = "clusterPeers" if kind == "cluster" else "svmPeers"
    if not FILE_SYSTEM_ID:
        return {
            "configured": False,
            "reason": "FSX_FILE_SYSTEM_ID is not set; set fsxFileSystemId in portal-config.ts",
            key: [],
        }
    try:
        client = _client()
        if kind == "cluster":
            items = _describe_peers(client, "describe_cluster_peers", "ClusterPeers", FILE_SYSTEM_ID)
            shaped = [_shape_cluster_peer(i, _managed_by_portal(client, i)) for i in items]
        else:
            items = _describe_peers(
                client, "describe_storage_virtual_machine_peers", "StorageVirtualMachinePeers", FILE_SYSTEM_ID
            )
            shaped = [_shape_svm_peer(i, _managed_by_portal(client, i)) for i in items]
    except AttributeError as exc:
        logger.error("The SDK in this function does not know the peer operations: %s", exc)
        return {"configured": True, "error": "SdkTooOld", key: []}
    except Exception as exc:  # noqa: BLE001 - report the AWS error to the admin, not a stack trace
        code = getattr(exc, "response", {}).get("Error", {}).get("Code", type(exc).__name__)
        logger.error("Peer listing failed: %s: %s", code, exc)
        return {"configured": True, "error": code, key: []}
    return {"configured": True, "fileSystemId": FILE_SYSTEM_ID, key: shaped}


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
    if action == "listClusterPeers":
        return _list_peers("cluster")
    if action == "listSvmPeers":
        return _list_peers("svm")
    return {"error": f"Unknown action: {action}"}
