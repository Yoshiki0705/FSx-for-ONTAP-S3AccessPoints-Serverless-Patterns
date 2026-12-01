"""Create, change and delete FSx for ONTAP cluster peers and SVM peers through the Amazon FSx API.

Outside the VPC and without an ONTAP credential. A cluster peer is an entry to an ONTAP
cluster outside this AWS account, so this function has its own role, answers only to the
``peering-admin`` group, and refuses more than the FSx API would
(docs/ja/portal-fsx-api-authz-design.md, screen 4). Reading the lists is ``fsx-read``.

Actions:
    createClusterPeer - ``CreateClusterPeer``. The peer addresses must lie inside the
        configured allow list; ``AllowedSvmMode`` is ``SPECIFIED`` or ``NONE``, never ``ALL``.
        The passphrase is generated here, stored in a new Secrets Manager secret under the
        fixed prefix ``fsx-peer-passphrase/`` and encrypted with the configured customer
        managed KMS key. It is never returned, logged or audited: the response carries the
        secret's ARN, and the operator reads the value with their own IAM.
    createSvmPeer - ``CreateStorageVirtualMachinePeer`` for an SVM of the file system.
    updateSvmPeer - ``UpdateStorageVirtualMachinePeer`` (applications), portal-created peers only.
    deleteClusterPeer, deleteSvmPeer - delete a peer the portal created. Require ``confirm: true``.

Environment:
    FSX_FILE_SYSTEM_ID: The file system (fs-...) the screen operates on.
    FSX_PEER_ALLOWED_CIDRS: JSON list of CIDRs the peer addresses must lie in. Empty list:
        every create is refused.
    FSX_PEER_PASSPHRASE_KMS_KEY_ARN: Customer managed key for the passphrase secret. Unset:
        every create is refused (an AWS managed key was refused by FSx with
        ``PassphraseSecretArn is not accessible``, measured 2026-11-22).

Audit: every attempt writes one structured log line with ``userId`` and ``invokedVia`` (set by
the AppSync resolver), the target and, for creates, the peer addresses and the SVM mode. The
passphrase is not in it. The AWS side of each call is in CloudTrail under the function role.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import os
import re
import secrets
import string
from typing import Any

import boto3
from botocore.config import Config as BotoConfig

logger = logging.getLogger()
logger.setLevel(logging.INFO)

FILE_SYSTEM_ID = os.environ.get("FSX_FILE_SYSTEM_ID", "").strip()
KMS_KEY_ARN = os.environ.get("FSX_PEER_PASSPHRASE_KMS_KEY_ARN", "").strip()


def _load_cidrs(raw: str) -> list[str]:
    """Parse the allow list from its JSON form; anything unreadable is an empty list."""
    try:
        value = json.loads(raw or "[]")
    except ValueError:
        return []
    return [str(item).strip() for item in value] if isinstance(value, list) else []


ALLOWED_CIDRS = _load_cidrs(os.environ.get("FSX_PEER_ALLOWED_CIDRS", ""))

# Must match the tag the IAM conditions name (amplify/backend.ts) and the read function.
MANAGED_BY_TAG = "ManagedBy"
MANAGED_BY_VALUE = "portal"
_PORTAL_TAGS = [{"Key": MANAGED_BY_TAG, "Value": MANAGED_BY_VALUE}]

# The IAM statements for Secrets Manager name exactly this prefix (amplify/backend.ts).
SECRET_PREFIX = "fsx-peer-passphrase/"
# ONTAP's default cluster peer policy requires at least 8 characters (NetApp ONTAP
# documentation, "Prepare for cluster peering") and states no upper limit; the FSx model
# states none either. 32 letters and digits is four times the minimum and avoids characters
# a shell or a console form could mangle when the operator pastes it on the other cluster.
_PASSPHRASE_LENGTH = 32
_PASSPHRASE_ALPHABET = string.ascii_letters + string.digits

# Patterns are the ones in the FSx service model (botocore 1.44.13, fsx 2018-03-01).
_CLUSTER_PEER_ID = re.compile(r"^clusterpeer-[0-9a-f]{17}$")
_SVM_PEER_ID = re.compile(r"^svmpeer-[0-9a-f]{17}$")
_SVM_ID = re.compile(r"^svm-[0-9a-f]{17,}$")
_PEER_CLUSTER_NAME = re.compile(r"^[^\u0000\u0085\u2028\u2029\r\n]{1,44}$")
_PEER_SVM_NAME = re.compile(r"^[^\u0000\u0085\u2028\u2029\r\n]{1,47}$")
_SECRET_ARN = re.compile(
    r"^arn:[^:]{1,63}:secretsmanager:[a-z0-9-]+:[0-9]{12}:secret:[a-zA-Z0-9/_+=.@-]+-[a-zA-Z0-9]{6}$"
)
_KMS_KEY_ARN = re.compile(r"^arn:aws[a-z-]*:kms:[a-z0-9-]+:\d{12}:key/[A-Za-z0-9-]+$")
# ClientRequestToken: the model's pattern with its `A-za-z` typo read as `A-Za-z`.
_REQUEST_TOKEN = re.compile(r"^[A-Za-z0-9_.-]{1,63}$")

_MAX_PEER_ADDRESSES = 288  # PeerAddresses max in the model
_MAX_ALLOWED_SVMS = 24  # AllowedSvmIds max in the model
_ALLOWED_SVM_MODES = ("SPECIFIED", "NONE")
# FILE_COPY and LUN_COPY are in the model's enum but were refused for a peer in another
# cluster (ONTAP error 9895996, measured 2026-11-22), and every peer made here is in another
# cluster. Offering only what can work keeps the refusal out of the operator's way.
_SVM_PEER_APPLICATIONS = ("SNAPMIRROR", "FLEXCACHE")

_TIMEOUTS = BotoConfig(
    connect_timeout=2,
    read_timeout=10,
    retries={"max_attempts": 2, "mode": "standard"},
)


def _fsx_client() -> Any:
    """Build the FSx client. A function so tests replace it without touching boto3."""
    return boto3.client("fsx", config=_TIMEOUTS)


def _secrets_client() -> Any:
    """Build the Secrets Manager client. A function so tests replace it."""
    return boto3.client("secretsmanager", config=_TIMEOUTS)


def _error_code(exc: Exception) -> str:
    """The AWS error code of an exception, or its class name."""
    return getattr(exc, "response", {}).get("Error", {}).get("Code", type(exc).__name__)


def _answered(exc: Exception) -> bool:
    """True when the service answered with an error code, as opposed to a timeout or a dropped connection."""
    return bool(getattr(exc, "response", {}).get("Error", {}).get("Code"))


def _audit(event: dict[str, Any], action: str, target: str, outcome: str, **detail: object) -> None:
    """Write the one audit line for an attempt.

    ``userId`` and ``invokedVia`` come from the resolver, which sets them after the caller's
    params, so a caller cannot choose them. A call that did not arrive through AppSync is
    logged at warning level: it bypassed the group check. ``detail`` never carries the
    passphrase: callers pass addresses, modes and applications only.
    """
    record = {
        "audit": "fsx-peer-write",
        "action": action,
        "target": target,
        "outcome": outcome,
        "userId": event.get("userId"),
        "invokedVia": event.get("invokedVia"),
        "fileSystemId": FILE_SYSTEM_ID,
        **detail,
    }
    level = logging.INFO if event.get("invokedVia") == "appsync" else logging.WARNING
    logger.log(level, json.dumps(record))


def _not_configured() -> dict[str, Any]:
    return {
        "success": False,
        "configured": False,
        "error": "NotConfigured",
        "reason": "FSX_FILE_SYSTEM_ID is not set; set fsxFileSystemId in portal-config.ts",
    }


def _peering_not_configured() -> dict[str, Any]:
    return {
        "success": False,
        "configured": False,
        "error": "NotConfigured",
        "reason": "fsxPeerAllowedCidrs and fsxPeerPassphraseKmsKeyArn must both be set in portal-config.ts",
    }


def _peering_configured() -> bool:
    """Whether creates are allowed at all: a non-empty allow list and a well-formed key ARN."""
    return bool(_allowed_networks()) and bool(_KMS_KEY_ARN.match(KMS_KEY_ARN))


def _allowed_networks() -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    """The configured CIDRs that can be used. An unreadable entry, or a /0, is skipped.

    A /0 would allow every address; the deployment refuses it at synth and this refuses it
    again, so a hand-edited environment variable cannot turn the allow list into "anything".
    """
    networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for cidr in ALLOWED_CIDRS:
        try:
            network = ipaddress.ip_network(cidr, strict=False)
        except ValueError:
            logger.warning("Ignoring an unreadable entry in FSX_PEER_ALLOWED_CIDRS")
            continue
        if network.prefixlen == 0:
            logger.warning("Ignoring a /0 entry in FSX_PEER_ALLOWED_CIDRS")
            continue
        networks.append(network)
    return networks


def _check_addresses(value: object) -> tuple[list[str], str]:
    """Validate peer addresses against the allow list.

    Returns:
        The canonical address strings and an empty string, or an empty list and the error code.
    """
    if not isinstance(value, list) or not 1 <= len(value) <= _MAX_PEER_ADDRESSES:
        return [], "InvalidPeerAddresses"
    networks = _allowed_networks()
    out: list[str] = []
    for item in value:
        # `%` would be an IPv6 scope ID, which the allow list cannot judge.
        if not isinstance(item, str) or "%" in item:
            return [], "InvalidPeerAddresses"
        try:
            address = ipaddress.ip_address(item)
        except ValueError:
            return [], "InvalidPeerAddresses"
        # An address of the other IP version is simply not in the network.
        if not any(address in network for network in networks):
            return [], "PeerAddressNotAllowed"
        out.append(str(address))
    return out, ""


def _string_list(value: object, limit: int) -> list[str] | None:
    """A list of 1 to ``limit`` strings, or None."""
    if not isinstance(value, list) or not 1 <= len(value) <= limit or not all(isinstance(v, str) for v in value):
        return None
    return list(value)


def _applications(value: object) -> list[str] | None:
    """The requested SVM peer applications when every one is offered here, else None."""
    items = _string_list(value, len(_SVM_PEER_APPLICATIONS))
    if items is None or len(set(items)) != len(items) or not all(a in _SVM_PEER_APPLICATIONS for a in items):
        return None
    return items


def _svms_in_file_system(client: Any, svm_ids: list[str]) -> bool:
    """True when every SVM exists and belongs to the configured file system.

    Read by ID and compared, not filtered: a filter combined with another selector did not
    narrow ``DescribeSnapshots`` (measured), and nothing says these differ.
    """
    found = client.describe_storage_virtual_machines(StorageVirtualMachineIds=svm_ids).get("StorageVirtualMachines", [])
    belonging = {s.get("StorageVirtualMachineId") for s in found if s.get("FileSystemId") == FILE_SYSTEM_ID}
    return set(svm_ids) <= belonging


def _portal_tag(client: Any, resource_arn: str) -> bool:
    """Whether the resource carries ``ManagedBy=portal``."""
    if not resource_arn:
        return False
    tags = client.list_tags_for_resource(ResourceARN=resource_arn).get("Tags", [])
    return any(t.get("Key") == MANAGED_BY_TAG and t.get("Value") == MANAGED_BY_VALUE for t in tags)


def _generate_passphrase() -> str:
    """A random passphrase from the ``secrets`` module."""
    return "".join(secrets.choice(_PASSPHRASE_ALPHABET) for _ in range(_PASSPHRASE_LENGTH))


def _discard_secret(client: Any, secret_arn: str) -> bool:
    """Delete a secret this call created, at once. Returns whether it worked.

    ``ForceDeleteWithoutRecovery`` is used for this one case only: the secret was created a
    moment ago by this same call, holds a passphrase nobody has seen, and belongs to a peer
    that was not created. A recovery window would leave an unused passphrase in the account
    for 7 to 30 days for no benefit. It is never used for a secret this call did not create.
    """
    try:
        client.delete_secret(SecretId=secret_arn, ForceDeleteWithoutRecovery=True)
    except Exception as exc:  # noqa: BLE001 - reported to the caller, which keeps the ARN
        logger.error("Deleting the unused passphrase secret failed: %s", _error_code(exc))
        return False
    return True


def _detail(exc: Exception) -> str:
    """The service's own message for a FSx error, shortened. FSx never receives the passphrase, only its ARN."""
    return str(getattr(exc, "response", {}).get("Error", {}).get("Message", ""))[:300]


def _create_cluster_peer(event: dict[str, Any]) -> dict[str, Any]:
    addresses_in = event.get("peerAddresses")
    mode = event.get("allowedSvmMode", "")
    svm_ids_in = event.get("allowedSvmIds")
    cluster_name = event.get("peerClusterName") or ""
    request_id = event.get("requestId") or ""
    if not addresses_in:
        return {"success": False, "error": "peerAddresses is required"}
    if not mode:
        return {"success": False, "error": "allowedSvmMode is required"}
    if not _peering_configured():
        _audit(event, "createClusterPeer", FILE_SYSTEM_ID, "refused:NotConfigured")
        return _peering_not_configured()
    # ALL would preauthorize every SVM of the file system, present and future, for an
    # outside cluster. FSx accepts it; the portal does not.
    if mode == "ALL":
        _audit(event, "createClusterPeer", FILE_SYSTEM_ID, "refused:AllowedSvmModeNotAllowed")
        return {"success": False, "error": "AllowedSvmModeNotAllowed"}
    if mode not in _ALLOWED_SVM_MODES:
        return {"success": False, "error": "InvalidAllowedSvmMode"}
    svm_ids: list[str] = []
    if mode == "SPECIFIED":
        listed = _string_list(svm_ids_in, _MAX_ALLOWED_SVMS)
        if listed is None or not all(_SVM_ID.match(s) for s in listed):
            return {"success": False, "error": "InvalidAllowedSvmIds"}
        svm_ids = listed
    elif svm_ids_in:
        return {"success": False, "error": "InvalidAllowedSvmIds"}
    if cluster_name and (not isinstance(cluster_name, str) or not _PEER_CLUSTER_NAME.match(cluster_name)):
        return {"success": False, "error": "InvalidPeerClusterName"}
    if request_id and (not isinstance(request_id, str) or not _REQUEST_TOKEN.match(request_id)):
        return {"success": False, "error": "InvalidRequestId"}
    addresses, problem = _check_addresses(addresses_in)
    if problem:
        _audit(event, "createClusterPeer", FILE_SYSTEM_ID, f"refused:{problem}", allowedSvmMode=mode)
        return {"success": False, "error": problem}
    detail = {"peerAddresses": addresses, "allowedSvmMode": mode}

    fsx = _fsx_client()
    if svm_ids:
        try:
            if not _svms_in_file_system(fsx, svm_ids):
                _audit(event, "createClusterPeer", FILE_SYSTEM_ID, "refused:SvmNotInFileSystem", **detail)
                return {"success": False, "error": "SvmNotInFileSystem"}
        except Exception as exc:  # noqa: BLE001 - the admin needs the AWS error code
            code = _error_code(exc)
            logger.error("Reading the SVMs before CreateClusterPeer failed: %s: %s", code, exc)
            _audit(event, "createClusterPeer", FILE_SYSTEM_ID, f"error:{code}", **detail)
            return {"success": False, "error": code}

    passphrase = _generate_passphrase()
    secret_name = f"{SECRET_PREFIX}{FILE_SYSTEM_ID}/{secrets.token_hex(8)}"
    sm = _secrets_client()
    try:
        created = sm.create_secret(
            Name=secret_name,
            Description="Cluster peering passphrase created by the file portal. Enter the same value on the peer cluster.",
            SecretString=passphrase,
            KmsKeyId=KMS_KEY_ARN,
            Tags=_PORTAL_TAGS,
        )
    except Exception as exc:  # noqa: BLE001 - only the code is logged: the request held the passphrase
        code = _error_code(exc)
        logger.error("CreateSecret failed: %s", code)
        _audit(event, "createClusterPeer", FILE_SYSTEM_ID, f"error:{code}", stage="secret", **detail)
        return {"success": False, "error": code, "stage": "secret"}
    secret_arn = str(created.get("ARN", ""))
    if not _SECRET_ARN.match(secret_arn):
        # FSx would refuse an ARN of another shape. Discard rather than pass it on.
        cleaned = _discard_secret(sm, secret_arn or secret_name)
        _audit(event, "createClusterPeer", FILE_SYSTEM_ID, "error:InvalidSecretArn", stage="secret", **detail)
        return {"success": False, "error": "InvalidSecretArn", "stage": "secret", "secretDeleted": cleaned}

    request: dict[str, Any] = {
        "FileSystemId": FILE_SYSTEM_ID,
        "PeerAddresses": addresses,
        "PassphraseSecretArn": secret_arn,
        "AllowedSvmMode": mode,
        # The tag is what lets this function (and only this one) delete the peer later.
        "Tags": _PORTAL_TAGS,
    }
    if svm_ids:
        request["AllowedSvmIds"] = svm_ids
    if cluster_name:
        request["PeerClusterName"] = cluster_name
    if request_id:
        request["ClientRequestToken"] = request_id
    try:
        response = fsx.create_cluster_peer(**request)
    except Exception as exc:  # noqa: BLE001 - the admin needs the AWS error code
        code = _error_code(exc)
        logger.error("CreateClusterPeer failed: %s: %s", code, exc)
        out: dict[str, Any] = {"success": False, "error": code, "stage": "peer", "detail": _detail(exc)}
        if _answered(exc):
            # FSx refused: no peer exists, so the passphrase has no use.
            out["secretDeleted"] = _discard_secret(sm, secret_arn)
        else:
            # A timeout or a dropped connection does not say whether FSx created the peer.
            # Deleting the secret could break a peer that exists, so it is kept and named;
            # the peer list shows whether the peer was created.
            out["secretDeleted"] = False
            out["secretKept"] = secret_arn
        if out.get("secretDeleted") is False and "secretKept" not in out:
            out["secretKept"] = secret_arn
        _audit(event, "createClusterPeer", FILE_SYSTEM_ID, f"error:{code}", stage="peer", **detail)
        return out
    peer = response.get("ClusterPeer") or {}
    _audit(event, "createClusterPeer", peer.get("ClusterPeerId", FILE_SYSTEM_ID), "accepted", **detail)
    return {
        "success": True,
        "clusterPeerId": peer.get("ClusterPeerId", ""),
        "lifecycle": peer.get("Lifecycle", ""),
        "passphraseSecretArn": secret_arn,
        "peerAddresses": addresses,
        "allowedSvmMode": mode,
    }


def _create_svm_peer(event: dict[str, Any]) -> dict[str, Any]:
    svm_id = event.get("svmId", "")
    peer_svm = event.get("peerSvmName", "")
    cluster_name = event.get("peerClusterName") or ""
    request_id = event.get("requestId") or ""
    if not svm_id:
        return {"success": False, "error": "svmId is required"}
    if not peer_svm:
        return {"success": False, "error": "peerSvmName is required"}
    if not event.get("applications"):
        return {"success": False, "error": "applications is required"}
    if not _peering_configured():
        _audit(event, "createSvmPeer", str(svm_id)[:40], "refused:NotConfigured")
        return _peering_not_configured()
    if not isinstance(svm_id, str) or not _SVM_ID.match(svm_id):
        return {"success": False, "error": "InvalidSvmId"}
    if not isinstance(peer_svm, str) or not _PEER_SVM_NAME.match(peer_svm):
        return {"success": False, "error": "InvalidPeerSvmName"}
    if cluster_name and (not isinstance(cluster_name, str) or not _PEER_CLUSTER_NAME.match(cluster_name)):
        return {"success": False, "error": "InvalidPeerClusterName"}
    if request_id and (not isinstance(request_id, str) or not _REQUEST_TOKEN.match(request_id)):
        return {"success": False, "error": "InvalidRequestId"}
    applications = _applications(event.get("applications"))
    if applications is None:
        return {"success": False, "error": "InvalidApplications"}
    detail = {"peerSvmName": peer_svm, "applications": applications}
    try:
        fsx = _fsx_client()
        if not _svms_in_file_system(fsx, [svm_id]):
            _audit(event, "createSvmPeer", svm_id, "refused:SvmNotInFileSystem", **detail)
            return {"success": False, "error": "SvmNotInFileSystem"}
        request: dict[str, Any] = {
            "StorageVirtualMachineId": svm_id,
            "PeerSvmName": peer_svm,
            "Applications": applications,
            "Tags": _PORTAL_TAGS,
        }
        if cluster_name:
            request["PeerClusterName"] = cluster_name
        if request_id:
            request["ClientRequestToken"] = request_id
        response = fsx.create_storage_virtual_machine_peer(**request)
    except Exception as exc:  # noqa: BLE001 - the admin needs the AWS error code
        code = _error_code(exc)
        logger.error("CreateStorageVirtualMachinePeer failed: %s: %s", code, exc)
        _audit(event, "createSvmPeer", svm_id, f"error:{code}", **detail)
        return {"success": False, "error": code, "detail": _detail(exc)}
    peer = response.get("StorageVirtualMachinePeer") or {}
    _audit(event, "createSvmPeer", peer.get("StorageVirtualMachinePeerId", svm_id), "accepted", **detail)
    return {
        "success": True,
        "svmPeerId": peer.get("StorageVirtualMachinePeerId", ""),
        "lifecycle": peer.get("Lifecycle", ""),
    }


def _owned_peer(client: Any, describe: str, key: str, ids_arg: str, peer_id: str) -> tuple[dict[str, Any] | None, bool]:
    """Read one peer and say whether it is on the file system and carries ``ManagedBy=portal``.

    Returns:
        The peer (None when it is missing or on another file system) and whether the
        portal created it. Ownership is read with ``ListTagsForResource``: ``Describe*``
        did not return tags for snapshots (measured), and nothing says peers differ.
    """
    found = getattr(client, describe)(**{ids_arg: [peer_id]}).get(key, [])
    peer = found[0] if found else None
    if peer is None or peer.get("FileSystemId") != FILE_SYSTEM_ID:
        return None, False
    return peer, _portal_tag(client, peer.get("ResourceARN", ""))


def _delete_peer(event: dict[str, Any], kind: str, peer_id: object, confirm: object) -> dict[str, Any]:
    """Delete a cluster peer (``kind == "cluster"``) or an SVM peer the portal created.

    Args:
        event: The dispatch payload, used for the audit line.
        kind: ``cluster`` or ``svm``.
        peer_id: The peer ID the caller sent.
        confirm: The caller's ``confirm`` value; only ``True`` itself confirms.
    """
    cluster = kind == "cluster"
    action = "deleteClusterPeer" if cluster else "deleteSvmPeer"
    field = "clusterPeerId" if cluster else "svmPeerId"
    pattern = _CLUSTER_PEER_ID if cluster else _SVM_PEER_ID
    if not peer_id:
        return {"success": False, "error": f"{field} is required"}
    if not isinstance(peer_id, str) or not pattern.match(peer_id):
        return {"success": False, "error": "InvalidPeerId"}
    # `is True`, not truthiness: the string "false" must not count as confirmation.
    if confirm is not True:
        return {"success": False, "error": "ConfirmationRequired"}
    try:
        client = _fsx_client()
        if cluster:
            peer, owned = _owned_peer(client, "describe_cluster_peers", "ClusterPeers", "ClusterPeerIds", peer_id)
        else:
            peer, owned = _owned_peer(
                client,
                "describe_storage_virtual_machine_peers",
                "StorageVirtualMachinePeers",
                "StorageVirtualMachinePeerIds",
                peer_id,
            )
    except Exception as exc:  # noqa: BLE001
        code = _error_code(exc)
        logger.error("Reading the peer before delete failed: %s: %s", code, exc)
        _audit(event, action, peer_id, f"error:{code}")
        return {"success": False, "error": code}
    if peer is None:
        _audit(event, action, peer_id, "error:PeerNotFound")
        return {"success": False, "error": "PeerNotFound"}
    if not owned:
        # IAM would refuse this too; checking first lets the screen say why instead of
        # showing AccessDeniedException.
        _audit(event, action, peer_id, "refused:NotCreatedByPortal")
        return {"success": False, "error": "NotCreatedByPortal"}
    try:
        if cluster:
            response = client.delete_cluster_peer(ClusterPeerId=peer_id)
        else:
            response = client.delete_storage_virtual_machine_peer(StorageVirtualMachinePeerId=peer_id)
    except Exception as exc:  # noqa: BLE001
        code = _error_code(exc)
        logger.error("%s failed: %s: %s", action, code, exc)
        _audit(event, action, peer_id, f"error:{code}")
        return {"success": False, "error": code, "detail": _detail(exc)}
    _audit(event, action, peer_id, "accepted")
    return {"success": True, "peerId": peer_id, "lifecycle": response.get("Lifecycle", "")}


def _delete_cluster_peer(event: dict[str, Any]) -> dict[str, Any]:
    peer_id = event.get("clusterPeerId", "")
    if not peer_id:
        return {"success": False, "error": "clusterPeerId is required"}
    return _delete_peer(event, "cluster", peer_id, event.get("confirm"))


def _delete_svm_peer(event: dict[str, Any]) -> dict[str, Any]:
    peer_id = event.get("svmPeerId", "")
    if not peer_id:
        return {"success": False, "error": "svmPeerId is required"}
    return _delete_peer(event, "svm", peer_id, event.get("confirm"))


def _update_svm_peer(event: dict[str, Any]) -> dict[str, Any]:
    peer_id = event.get("svmPeerId", "")
    if not peer_id:
        return {"success": False, "error": "svmPeerId is required"}
    if not event.get("applications"):
        return {"success": False, "error": "applications is required"}
    if not isinstance(peer_id, str) or not _SVM_PEER_ID.match(peer_id):
        return {"success": False, "error": "InvalidPeerId"}
    applications = _applications(event.get("applications"))
    if applications is None:
        return {"success": False, "error": "InvalidApplications"}
    detail = {"applications": applications}
    try:
        client = _fsx_client()
        peer, owned = _owned_peer(
            client,
            "describe_storage_virtual_machine_peers",
            "StorageVirtualMachinePeers",
            "StorageVirtualMachinePeerIds",
            peer_id,
        )
        if peer is None:
            _audit(event, "updateSvmPeer", peer_id, "error:PeerNotFound", **detail)
            return {"success": False, "error": "PeerNotFound"}
        if not owned:
            _audit(event, "updateSvmPeer", peer_id, "refused:NotCreatedByPortal", **detail)
            return {"success": False, "error": "NotCreatedByPortal"}
        response = client.update_storage_virtual_machine_peer(
            StorageVirtualMachinePeerId=peer_id, Applications=applications
        )
    except Exception as exc:  # noqa: BLE001
        code = _error_code(exc)
        logger.error("UpdateStorageVirtualMachinePeer failed: %s: %s", code, exc)
        _audit(event, "updateSvmPeer", peer_id, f"error:{code}", **detail)
        return {"success": False, "error": code, "detail": _detail(exc)}
    _audit(event, "updateSvmPeer", peer_id, "accepted", **detail)
    updated = response.get("StorageVirtualMachinePeer") or {}
    return {"success": True, "svmPeerId": peer_id, "lifecycle": updated.get("Lifecycle", "")}


def handler(event: dict[str, Any], context: object) -> dict[str, Any]:
    """Route a dispatch call.

    Args:
        event: The dispatch payload. ``action`` selects the operation.
        context: The Lambda context, unused.

    Returns:
        The response payload for the resolver. On failure, ``error`` is the AWS error code
        or one of this function's own refusal codes. The passphrase is never in it.
    """
    action = event.get("action", "")
    if action not in ("createClusterPeer", "createSvmPeer", "updateSvmPeer", "deleteClusterPeer", "deleteSvmPeer"):
        return {"error": f"Unknown action: {action}"}
    if not FILE_SYSTEM_ID:
        return _not_configured()
    if action == "createClusterPeer":
        return _create_cluster_peer(event)
    if action == "createSvmPeer":
        return _create_svm_peer(event)
    if action == "updateSvmPeer":
        return _update_svm_peer(event)
    if action == "deleteClusterPeer":
        return _delete_cluster_peer(event)
    if action == "deleteSvmPeer":
        return _delete_svm_peer(event)
    return {"error": f"Unknown action: {action}"}
