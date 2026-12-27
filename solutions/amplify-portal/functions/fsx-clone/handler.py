"""Start and follow S3 Access Points clones by calling the Provision state machine.

Outside the VPC and without an ONTAP credential. This function does not create volumes or
access points itself: it starts the Provision state machine of
``infrastructure/fsx-native-data-management/clone-with-s3ap.yaml``, whose IAM was checked on
a real file system, and reads the execution back. Its own role can start that one state
machine, describe its executions, and read FSx (docs/ja/portal-fsx-api-authz-design.md,
screen 3).

Actions:
    startClone - Start Provision for a parent volume (optionally from one of its snapshots).
        The caller chooses the parent volume, the snapshot, a clone name and a TTL. The SVM
        comes from the parent volume, and the access point's file system user and name
        prefix come from the deployment's configuration; none of those can be set by the
        caller.
    getCloneStatus - ``DescribeExecution`` of an execution of the configured state machine.
    listClones - S3 Access Point attachments whose name starts with the configured prefix and
        whose volume belongs to the configured file system.

Environment:
    FSX_FILE_SYSTEM_ID: The file system (fs-...) the screen operates on.
    FSX_CLONE_STATE_MACHINE_ARN: The Provision state machine. Unset makes every action
        answer ``configured: false`` and call nothing.
    FSX_CLONE_FILE_SYSTEM_USER: The one non-root UNIX user every access point acts as.
    FSX_CLONE_ACCESS_POINT_PREFIX: Must equal the template's ``AccessPointNamePrefix``.

Audit: every attempt writes one structured log line with ``userId`` and ``invokedVia`` (set
by the AppSync resolver) and the target. The AWS side of each call is in CloudTrail under the
function role.
"""

from __future__ import annotations

import hashlib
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
STATE_MACHINE_ARN = os.environ.get("FSX_CLONE_STATE_MACHINE_ARN", "").strip()
FILE_SYSTEM_USER = os.environ.get("FSX_CLONE_FILE_SYSTEM_USER", "").strip()
ACCESS_POINT_PREFIX = os.environ.get("FSX_CLONE_ACCESS_POINT_PREFIX", "devclone-").strip()

_VOLUME_ID = re.compile(r"^fsvol-[0-9a-f]{17}$")
_SNAPSHOT_ID = re.compile(r"^fsvolsnap-[0-9a-f]{17}$")
# Starts with a letter so the access point name's first character after the prefix is one;
# 60 characters leaves room for the execution name's suffix (80 characters at most).
_CLONE_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,59}$")
_REQUEST_ID = re.compile(r"^[A-Za-z0-9]{8,32}$")
_EXECUTION_ARN = re.compile(r"^arn:aws[a-z-]*:states:[a-z0-9-]+:\d{12}:execution:[A-Za-z0-9_-]+:[A-Za-z0-9_-]{1,80}$")

# The template accepts a TTL of 600 s to 2592000 s; the screen offers whole hours in that range.
_MIN_TTL_HOURS = 1
_MAX_TTL_HOURS = 720
# S3 access point names are 3 to 50 characters of lowercase letters, digits and hyphens, and
# do not end with a hyphen. The `-s3alias` ending is reserved for aliases (S3 naming rules;
# not re-checked against the current documentation here).
_MAX_ACCESS_POINT_NAME = 50
_RESERVED_SUFFIXES = ("-s3alias",)
_DESCRIBE_VOLUMES_BATCH = 50
_MAX_PAGES = 20

_TIMEOUTS = BotoConfig(
    connect_timeout=2,
    read_timeout=10,
    retries={"max_attempts": 2, "mode": "standard"},
)


def _fsx_client() -> Any:
    """Build the FSx client. A function so tests replace it without touching boto3."""
    return boto3.client("fsx", config=_TIMEOUTS)


def _sfn_client() -> Any:
    """Build the Step Functions client. A function so tests replace it."""
    return boto3.client("stepfunctions", config=_TIMEOUTS)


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
        "audit": "fsx-clone",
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
        "error": "NotConfigured",
        "reason": (
            "fsxFileSystemId, fsxCloneProvisionStateMachineArn and fsxCloneFileSystemUser "
            "must be set in portal-config.ts"
        ),
        "clones": [],
    }


def _is_root(user: str) -> bool:
    return user.strip().lower() == "root"


def _access_point_name(clone_name: str) -> str | None:
    """Build the access point name from the prefix and the clone name.

    Lowercases, replaces ``_`` with ``-`` and cuts the result to 50 characters. Returns None
    when no valid name results (so the caller refuses instead of sending a name S3 rejects).
    """
    name = (ACCESS_POINT_PREFIX + clone_name.lower().replace("_", "-"))[:_MAX_ACCESS_POINT_NAME].rstrip("-")
    if len(name) < 3 or not name.startswith(ACCESS_POINT_PREFIX) or name == ACCESS_POINT_PREFIX:
        return None
    if name.endswith(_RESERVED_SUFFIXES):
        return None
    return name


def _execution_prefix() -> str:
    """The ARN prefix shared by every execution of the configured state machine."""
    return STATE_MACHINE_ARN.replace(":stateMachine:", ":execution:", 1) + ":"


def _execution_name(parent: str, snapshot: str, clone_name: str, ttl_seconds: int, request_id: str) -> str:
    """A deterministic, valid execution name.

    The same request gives the same name, so a retry of one request starts one execution
    (Step Functions answers a second StartExecution with the same name and input by returning
    the running execution). ``requestId`` is how the screen tells one click from the next;
    without it, starting the same clone twice would collide with the first execution's name.
    """
    digest = hashlib.sha256("|".join([parent, snapshot, clone_name, str(ttl_seconds), request_id]).encode()).hexdigest()
    return f"{clone_name}-{digest[:12]}"


def _volume_in_file_system(client: Any, volume_id: str) -> dict[str, Any] | None:
    """The volume when it exists and belongs to the configured file system, else None."""
    volumes = client.describe_volumes(VolumeIds=[volume_id]).get("Volumes", [])
    if volumes and volumes[0].get("FileSystemId") == FILE_SYSTEM_ID:
        return volumes[0]
    return None


def _ttl_seconds(value: object) -> int | None:
    """TTL in seconds for a whole number of hours in range, else None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if not isinstance(value, int) or not _MIN_TTL_HOURS <= value <= _MAX_TTL_HOURS:
        return None
    return value * 3600


def _start_clone(event: dict[str, Any]) -> dict[str, Any]:
    parent = event.get("parentVolumeId", "")
    snapshot = event.get("snapshotId") or ""
    clone_name = event.get("cloneName", "")
    request_id = event.get("requestId") or ""
    if not parent:
        return {"success": False, "error": "parentVolumeId is required"}
    if not clone_name:
        return {"success": False, "error": "cloneName is required"}
    if not isinstance(parent, str) or not _VOLUME_ID.match(parent):
        return {"success": False, "error": "InvalidVolumeId"}
    if snapshot and (not isinstance(snapshot, str) or not _SNAPSHOT_ID.match(snapshot)):
        return {"success": False, "error": "InvalidSnapshotId"}
    if not isinstance(clone_name, str) or not _CLONE_NAME.match(clone_name):
        return {"success": False, "error": "InvalidCloneName"}
    if request_id and (not isinstance(request_id, str) or not _REQUEST_ID.match(request_id)):
        return {"success": False, "error": "InvalidRequestId"}
    ttl_seconds = _ttl_seconds(event.get("ttlHours"))
    if ttl_seconds is None:
        return {"success": False, "error": "InvalidTtl"}
    access_point = _access_point_name(clone_name)
    if access_point is None:
        return {"success": False, "error": "InvalidCloneName"}
    if _is_root(FILE_SYSTEM_USER):
        _audit(event, "startClone", parent, "refused:FileSystemUserNotAllowed")
        return {"success": False, "error": "FileSystemUserNotAllowed"}

    try:
        fsx = _fsx_client()
        volume = _volume_in_file_system(fsx, parent)
        if volume is None:
            _audit(event, "startClone", parent, "refused:VolumeNotInFileSystem")
            return {"success": False, "error": "VolumeNotInFileSystem"}
        # The SVM is the parent's own: a clone is created in its parent's SVM, and taking it
        # from the volume means the caller cannot aim the request at another SVM.
        svm_id = (volume.get("OntapConfiguration") or {}).get("StorageVirtualMachineId", "")
        if not svm_id:
            _audit(event, "startClone", parent, "refused:SvmNotFound")
            return {"success": False, "error": "SvmNotFound"}
        if snapshot:
            # Not a `file-system-id` filter: combined with another selector it did not
            # narrow the result (measured 2026-12-01). The snapshot is tied to the parent
            # volume, which was just checked against the file system.
            found = fsx.describe_snapshots(SnapshotIds=[snapshot]).get("Snapshots", [])
            if not found:
                _audit(event, "startClone", snapshot, "refused:SnapshotNotFound")
                return {"success": False, "error": "SnapshotNotFound"}
            if found[0].get("VolumeId") != parent:
                _audit(event, "startClone", snapshot, "refused:SnapshotNotOnVolume")
                return {"success": False, "error": "SnapshotNotOnVolume"}
        request: dict[str, Any] = {
            "parentVolumeId": parent,
            "svmId": svm_id,
            "cloneName": clone_name,
            "accessPointName": access_point,
            "fileSystemIdentity": {"Type": "UNIX", "UnixUser": {"Name": FILE_SYSTEM_USER}},
            "ttlSeconds": ttl_seconds,
        }
        if snapshot:
            request["snapshotId"] = snapshot
        name = _execution_name(parent, snapshot, clone_name, ttl_seconds, request_id)
        response = _sfn_client().start_execution(
            stateMachineArn=STATE_MACHINE_ARN,
            name=name,
            input=json.dumps(request),
        )
    except AttributeError as exc:
        logger.error("The SDK in this function lacks an operation startClone needs: %s", exc)
        _audit(event, "startClone", parent, "error:SdkTooOld")
        return {"success": False, "error": "SdkTooOld"}
    except Exception as exc:  # noqa: BLE001 - the admin needs the AWS error code
        code = _error_code(exc)
        logger.error("startClone failed: %s: %s", code, exc)
        _audit(event, "startClone", parent, f"error:{code}")
        return {"success": False, "error": code}
    _audit(event, "startClone", parent, "accepted")
    return {
        "success": True,
        "executionArn": response.get("executionArn", ""),
        "cloneName": clone_name,
        "accessPointName": access_point,
        "ttlSeconds": ttl_seconds,
    }


def _get_clone_status(event: dict[str, Any]) -> dict[str, Any]:
    execution_arn = event.get("executionArn", "")
    if not execution_arn:
        return {"success": False, "error": "executionArn is required"}
    # An execution of the configured state machine only. The role's IAM says the same; this
    # lets the screen say so instead of showing AccessDeniedException.
    if (
        not isinstance(execution_arn, str)
        or not _EXECUTION_ARN.match(execution_arn)
        or not execution_arn.startswith(_execution_prefix())
    ):
        _audit(event, "getCloneStatus", str(execution_arn)[:200], "refused:InvalidExecutionArn")
        return {"success": False, "error": "InvalidExecutionArn"}
    try:
        response = _sfn_client().describe_execution(executionArn=execution_arn)
    except Exception as exc:  # noqa: BLE001
        code = _error_code(exc)
        logger.error("DescribeExecution failed: %s: %s", code, exc)
        _audit(event, "getCloneStatus", execution_arn, f"error:{code}")
        return {"success": False, "error": code}
    status = response.get("status", "")
    out: dict[str, Any] = {"success": True, "status": status, "executionArn": execution_arn}
    if status == "SUCCEEDED":
        try:
            result = json.loads(response.get("output") or "{}")
        except ValueError:
            result = {}
        for key in ("volumeId", "alias", "accessPointName", "ttlSeconds", "cleanupExecutionArn"):
            out[key] = result.get(key, "")
    elif status in ("FAILED", "TIMED_OUT", "ABORTED"):
        out["failure"] = response.get("error", "")
        out["cause"] = response.get("cause", "")
    return out


def _volumes_by_id(client: Any, volume_ids: list[str]) -> dict[str, dict[str, Any]]:
    """Describe volumes by ID, in batches.

    A batch that names a volume that no longer exists fails as a whole with
    ``VolumeNotFound``; those IDs are then read one at a time and the missing one is skipped.
    """
    found: dict[str, dict[str, Any]] = {}
    for start in range(0, len(volume_ids), _DESCRIBE_VOLUMES_BATCH):
        batch = volume_ids[start : start + _DESCRIBE_VOLUMES_BATCH]
        try:
            volumes = client.describe_volumes(VolumeIds=batch).get("Volumes", [])
        except Exception as exc:  # noqa: BLE001
            if _error_code(exc) != "VolumeNotFound":
                raise
            volumes = []
            for volume_id in batch:
                try:
                    volumes.extend(client.describe_volumes(VolumeIds=[volume_id]).get("Volumes", []))
                except Exception as single:  # noqa: BLE001
                    if _error_code(single) != "VolumeNotFound":
                        raise
        for volume in volumes:
            found[volume.get("VolumeId", "")] = volume
    return found


def _list_clones(event: dict[str, Any]) -> dict[str, Any]:
    try:
        fsx = _fsx_client()
        attachments: list[dict[str, Any]] = []
        token: str | None = None
        for _ in range(_MAX_PAGES):
            request: dict[str, Any] = {"NextToken": token} if token else {}
            response = fsx.describe_s3_access_point_attachments(**request)
            attachments.extend(response.get("S3AccessPointAttachments", []))
            token = response.get("NextToken")
            if not token:
                break
        else:
            logger.warning("Access point listing stopped after %d pages", _MAX_PAGES)
        # The listing answers for the whole account and Region, and IAM cannot narrow it:
        # the prefix keeps it to this feature's names, the volume's file system to this file system.
        ours = [a for a in attachments if str(a.get("Name", "")).startswith(ACCESS_POINT_PREFIX)]
        volume_ids = sorted({(a.get("OntapConfiguration") or {}).get("VolumeId", "") for a in ours} - {""})
        volumes = _volumes_by_id(fsx, volume_ids)
    except AttributeError as exc:
        logger.error("The SDK in this function does not know DescribeS3AccessPointAttachments: %s", exc)
        return {"configured": True, "error": "SdkTooOld", "clones": []}
    except Exception as exc:  # noqa: BLE001
        code = _error_code(exc)
        logger.error("Listing clones failed: %s: %s", code, exc)
        _audit(event, "listClones", FILE_SYSTEM_ID, f"error:{code}")
        return {"configured": True, "error": code, "clones": []}
    clones = []
    for item in ours:
        volume_id = (item.get("OntapConfiguration") or {}).get("VolumeId", "")
        if (volumes.get(volume_id) or {}).get("FileSystemId") != FILE_SYSTEM_ID:
            continue
        created = item.get("CreationTime")
        clones.append(
            {
                "name": item.get("Name", ""),
                "alias": (item.get("S3AccessPoint") or {}).get("Alias", ""),
                "lifecycle": item.get("Lifecycle", ""),
                "volumeId": volume_id,
                "creationTime": created.isoformat() if hasattr(created, "isoformat") else str(created or ""),
            }
        )
    return {"configured": True, "clones": clones}


def handler(event: dict[str, Any], context: object) -> dict[str, Any]:
    """Route a dispatch call.

    Args:
        event: The dispatch payload. ``action`` selects the operation.
        context: The Lambda context, unused.

    Returns:
        The response payload for the resolver. On failure, ``error`` is the AWS error code
        or one of this function's own refusal codes.
    """
    action = event.get("action", "")
    if action not in ("startClone", "getCloneStatus", "listClones"):
        return {"error": f"Unknown action: {action}"}
    if not (FILE_SYSTEM_ID and STATE_MACHINE_ARN and FILE_SYSTEM_USER):
        return _not_configured()
    if action == "startClone":
        return _start_clone(event)
    if action == "getCloneStatus":
        return _get_clone_status(event)
    if action == "listClones":
        return _list_clones(event)
    return {"error": f"Unknown action: {action}"}
