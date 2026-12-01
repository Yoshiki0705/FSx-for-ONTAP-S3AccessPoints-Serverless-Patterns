"""Tests for the peer write function (FSx and Secrets Manager clients are recording fakes)."""

from __future__ import annotations

import json
import logging

import fsx_peer_write_handler as mod
import pytest

FS = "fs-0123456789abcdef0"
OTHER_FS = "fs-0aaaaaaaaaaaaaaaa"
SVM = "svm-0123456789abcdef0"
OTHER_SVM = "svm-0bbbbbbbbbbbbbbbb"
CLUSTER_PEER = "clusterpeer-0123456789abcdef0"
SVM_PEER = "svmpeer-0123456789abcdef0"
KMS = "arn:aws:kms:ap-northeast-1:123456789012:key/00000000-0000-0000-0000-000000000000"
SECRET_ARN = (
    "arn:aws:secretsmanager:ap-northeast-1:123456789012:secret:fsx-peer-passphrase/fs-0123456789abcdef0/ab12-AbCdEf"
)
CLUSTER_PEER_ARN = f"arn:aws:fsx:ap-northeast-1:123456789012:cluster-peer/{FS}/{CLUSTER_PEER}"
SVM_PEER_ARN = f"arn:aws:fsx:ap-northeast-1:123456789012:svm-peer/{FS}/{SVM}/{SVM_PEER}"
PORTAL_TAG = [{"Key": "ManagedBy", "Value": "portal"}]
GOOD_ADDRESS = "198.51.100.10"


class _AwsError(Exception):
    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(code)
        self.response = {"Error": {"Code": code, "Message": message}}


class _FakeFsx:
    def __init__(self, fail_with: str | None = None, timeout: bool = False) -> None:
        self.fail_with = fail_with
        self.timeout = timeout
        self.cluster_created: list[dict] = []
        self.svm_created: list[dict] = []
        self.svm_updated: list[dict] = []
        self.deleted: list[tuple[str, str]] = []
        self.svms: dict[str, str] = {SVM: FS, OTHER_SVM: OTHER_FS}
        self.cluster_peers: dict[str, dict] = {
            CLUSTER_PEER: {"ClusterPeerId": CLUSTER_PEER, "FileSystemId": FS, "ResourceARN": CLUSTER_PEER_ARN}
        }
        self.svm_peers: dict[str, dict] = {
            SVM_PEER: {"StorageVirtualMachinePeerId": SVM_PEER, "FileSystemId": FS, "ResourceARN": SVM_PEER_ARN}
        }
        self.tagged: set[str] = {CLUSTER_PEER_ARN, SVM_PEER_ARN}

    def _maybe_fail(self) -> None:
        if self.timeout:
            raise TimeoutError("read timed out")
        if self.fail_with:
            raise _AwsError(self.fail_with, "PassphraseSecretArn is not accessible")

    def describe_storage_virtual_machines(self, StorageVirtualMachineIds: list[str]) -> dict:  # noqa: N803
        return {
            "StorageVirtualMachines": [
                {"StorageVirtualMachineId": s, "FileSystemId": self.svms[s]}
                for s in StorageVirtualMachineIds
                if s in self.svms
            ]
        }

    def describe_cluster_peers(self, ClusterPeerIds: list[str]) -> dict:  # noqa: N803
        return {"ClusterPeers": [self.cluster_peers[i] for i in ClusterPeerIds if i in self.cluster_peers]}

    def describe_storage_virtual_machine_peers(self, StorageVirtualMachinePeerIds: list[str]) -> dict:  # noqa: N803
        return {
            "StorageVirtualMachinePeers": [
                self.svm_peers[i] for i in StorageVirtualMachinePeerIds if i in self.svm_peers
            ]
        }

    def list_tags_for_resource(self, ResourceARN: str) -> dict:  # noqa: N803
        return {"Tags": PORTAL_TAG if ResourceARN in self.tagged else []}

    def create_cluster_peer(self, **kwargs: object) -> dict:
        self._maybe_fail()
        self.cluster_created.append(kwargs)
        return {"ClusterPeer": {"ClusterPeerId": CLUSTER_PEER, "Lifecycle": "CREATING"}}

    def create_storage_virtual_machine_peer(self, **kwargs: object) -> dict:
        self._maybe_fail()
        self.svm_created.append(kwargs)
        return {"StorageVirtualMachinePeer": {"StorageVirtualMachinePeerId": SVM_PEER, "Lifecycle": "CREATING"}}

    def update_storage_virtual_machine_peer(self, **kwargs: object) -> dict:
        self._maybe_fail()
        self.svm_updated.append(kwargs)
        return {"StorageVirtualMachinePeer": {"Lifecycle": "CREATED"}}

    def delete_cluster_peer(self, ClusterPeerId: str) -> dict:  # noqa: N803
        self._maybe_fail()
        self.deleted.append(("cluster", ClusterPeerId))
        return {"Lifecycle": "DELETING"}

    def delete_storage_virtual_machine_peer(self, StorageVirtualMachinePeerId: str) -> dict:  # noqa: N803
        self._maybe_fail()
        self.deleted.append(("svm", StorageVirtualMachinePeerId))
        return {"Lifecycle": "DELETING"}


class _FakeSecrets:
    def __init__(self, fail_with: str | None = None, arn: str = SECRET_ARN) -> None:
        self.fail_with = fail_with
        self.arn = arn
        self.created: list[dict] = []
        self.deleted: list[dict] = []

    def create_secret(self, **kwargs: object) -> dict:
        if self.fail_with:
            raise _AwsError(self.fail_with)
        self.created.append(kwargs)
        return {"ARN": self.arn, "Name": kwargs["Name"]}

    def delete_secret(self, **kwargs: object) -> dict:
        self.deleted.append(kwargs)
        return {}

    @property
    def passphrase(self) -> str:
        return str(self.created[0]["SecretString"])


@pytest.fixture
def fsx(monkeypatch: pytest.MonkeyPatch) -> _FakeFsx:
    client = _FakeFsx()
    monkeypatch.setattr(mod, "FILE_SYSTEM_ID", FS)
    monkeypatch.setattr(mod, "ALLOWED_CIDRS", ["198.51.100.0/24", "2001:db8::/32"])
    monkeypatch.setattr(mod, "KMS_KEY_ARN", KMS)
    monkeypatch.setattr(mod, "_fsx_client", lambda: client)
    return client


@pytest.fixture
def sm(monkeypatch: pytest.MonkeyPatch) -> _FakeSecrets:
    client = _FakeSecrets()
    monkeypatch.setattr(mod, "_secrets_client", lambda: client)
    return client


def _create(**extra: object) -> dict:
    event: dict = {
        "action": "createClusterPeer",
        "peerAddresses": [GOOD_ADDRESS],
        "allowedSvmMode": "SPECIFIED",
        "allowedSvmIds": [SVM],
        "userId": "alice",
        "invokedVia": "appsync",
    }
    event.update(extra)
    return mod.handler(event, None)


def test_create_stores_the_secret_under_the_prefix_with_the_configured_key_and_tags(
    fsx: _FakeFsx, sm: _FakeSecrets
) -> None:
    out = _create(peerClusterName="onprem")
    assert out["success"] is True
    assert out["passphraseSecretArn"] == SECRET_ARN
    created = sm.created[0]
    assert created["Name"].startswith("fsx-peer-passphrase/")
    assert created["KmsKeyId"] == KMS
    assert created["Tags"] == PORTAL_TAG
    request = fsx.cluster_created[0]
    assert request["PassphraseSecretArn"] == SECRET_ARN
    assert request["Tags"] == PORTAL_TAG
    assert request["AllowedSvmMode"] == "SPECIFIED"
    assert request["AllowedSvmIds"] == [SVM]
    assert request["PeerAddresses"] == [GOOD_ADDRESS]
    assert request["FileSystemId"] == FS
    assert request["PeerClusterName"] == "onprem"
    assert sm.deleted == []


def test_the_passphrase_has_length_and_is_new_each_time(fsx: _FakeFsx, sm: _FakeSecrets) -> None:
    _create()
    _create()
    first, second = (c["SecretString"] for c in sm.created)
    assert len(first) == 32 and first.isalnum()
    assert first != second


def test_the_passphrase_never_leaves_the_function(
    fsx: _FakeFsx, sm: _FakeSecrets, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    out = _create(requestId="req12345678")
    # And on a failure path, which logs more.
    fsx.fail_with = "BadRequest"
    failed = _create()
    passphrases = [c["SecretString"] for c in sm.created]
    assert len(passphrases) == 2
    for passphrase in passphrases:
        assert passphrase not in json.dumps(out)
        assert passphrase not in json.dumps(failed)
        assert passphrase not in json.dumps(fsx.cluster_created)
        for record in caplog.records:
            assert passphrase not in record.getMessage()
            assert passphrase not in str(record.args)
            assert passphrase not in json.dumps(record.__dict__, default=str)
    assert caplog.records, "the audit line must exist for this assertion to mean anything"


def test_a_secret_error_is_logged_by_code_only(
    fsx: _FakeFsx, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    broken = _FakeSecrets(fail_with="AccessDeniedException")
    monkeypatch.setattr(mod, "_secrets_client", lambda: broken)
    out = _create()
    assert out == {"success": False, "error": "AccessDeniedException", "stage": "secret"}
    assert fsx.cluster_created == []
    assert "AccessDeniedException" in caplog.text


def test_the_secret_is_deleted_at_once_when_fsx_refuses(fsx: _FakeFsx, sm: _FakeSecrets) -> None:
    fsx.fail_with = "BadRequest"
    out = _create()
    assert out["success"] is False and out["error"] == "BadRequest"
    assert out["stage"] == "peer"
    assert out["detail"] == "PassphraseSecretArn is not accessible"
    assert out["secretDeleted"] is True
    assert sm.deleted == [{"SecretId": SECRET_ARN, "ForceDeleteWithoutRecovery": True}]


def test_the_secret_is_kept_when_the_outcome_is_unknown(fsx: _FakeFsx, sm: _FakeSecrets) -> None:
    # A timeout does not say whether FSx created the peer; deleting could break one that exists.
    fsx.timeout = True
    out = _create()
    assert out["success"] is False
    assert out["secretDeleted"] is False
    assert out["secretKept"] == SECRET_ARN
    assert sm.deleted == []


def test_the_secret_is_not_deleted_on_success_or_on_a_refusal_before_creation(fsx: _FakeFsx, sm: _FakeSecrets) -> None:
    _create()
    _create(allowedSvmMode="ALL")
    _create(peerAddresses=["203.0.113.5"])
    assert sm.deleted == []
    assert len(sm.created) == 1


def test_a_failed_secret_cleanup_is_reported_with_the_arn(fsx: _FakeFsx, monkeypatch: pytest.MonkeyPatch) -> None:
    class _CannotDelete(_FakeSecrets):
        def delete_secret(self, **kwargs: object) -> dict:
            raise _AwsError("AccessDeniedException")

    client = _CannotDelete()
    monkeypatch.setattr(mod, "_secrets_client", lambda: client)
    fsx.fail_with = "BadRequest"
    out = _create()
    assert out["secretDeleted"] is False
    assert out["secretKept"] == SECRET_ARN


def test_all_is_refused(fsx: _FakeFsx, sm: _FakeSecrets) -> None:
    out = _create(allowedSvmMode="ALL", allowedSvmIds=None)
    assert out == {"success": False, "error": "AllowedSvmModeNotAllowed"}
    assert fsx.cluster_created == [] and sm.created == []


@pytest.mark.parametrize("mode", ["all", "Specified", "ANY", 1])
def test_other_modes_are_refused(fsx: _FakeFsx, sm: _FakeSecrets, mode: object) -> None:
    assert _create(allowedSvmMode=mode)["error"] == "InvalidAllowedSvmMode"
    assert sm.created == []


def test_none_mode_takes_no_svm_list(fsx: _FakeFsx, sm: _FakeSecrets) -> None:
    assert _create(allowedSvmMode="NONE")["error"] == "InvalidAllowedSvmIds"
    out = _create(allowedSvmMode="NONE", allowedSvmIds=None)
    assert out["success"] is True
    assert "AllowedSvmIds" not in fsx.cluster_created[0]


def test_specified_mode_needs_svms_of_this_file_system(fsx: _FakeFsx, sm: _FakeSecrets) -> None:
    assert _create(allowedSvmIds=[])["error"] == "InvalidAllowedSvmIds"
    assert _create(allowedSvmIds=["svm-1"])["error"] == "InvalidAllowedSvmIds"
    assert _create(allowedSvmIds=[OTHER_SVM])["error"] == "SvmNotInFileSystem"
    assert _create(allowedSvmIds=["svm-0cccccccccccccccc"])["error"] == "SvmNotInFileSystem"
    assert sm.created == []


@pytest.mark.parametrize(
    "addresses",
    [["203.0.113.5"], [GOOD_ADDRESS, "10.0.0.1"], ["198.51.101.1"], ["2001:db9::1"], ["::ffff:198.51.100.10"]],
)
def test_addresses_outside_the_allow_list_are_refused(fsx: _FakeFsx, sm: _FakeSecrets, addresses: list[str]) -> None:
    assert _create(peerAddresses=addresses) == {"success": False, "error": "PeerAddressNotAllowed"}
    assert fsx.cluster_created == [] and sm.created == []


@pytest.mark.parametrize(
    "addresses", [[], "198.51.100.10", ["not-an-ip"], ["198.51.100.10/32"], [5], ["fe80::1%eth0"], ["198.051.100.010"]]
)
def test_malformed_addresses_are_refused(fsx: _FakeFsx, sm: _FakeSecrets, addresses: object) -> None:
    out = _create(peerAddresses=addresses)
    assert out["success"] is False
    assert out["error"] in ("InvalidPeerAddresses", "peerAddresses is required")
    assert sm.created == []


def test_an_address_inside_an_allowed_ipv6_range_is_accepted(fsx: _FakeFsx, sm: _FakeSecrets) -> None:
    assert _create(peerAddresses=["2001:db8::5"])["success"] is True


def test_an_empty_allow_list_refuses_every_create(
    fsx: _FakeFsx, sm: _FakeSecrets, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mod, "ALLOWED_CIDRS", [])
    out = _create()
    assert out["configured"] is False and out["error"] == "NotConfigured"
    assert fsx.cluster_created == [] and sm.created == []


def test_a_slash_zero_entry_does_not_open_the_allow_list(
    fsx: _FakeFsx, sm: _FakeSecrets, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mod, "ALLOWED_CIDRS", ["0.0.0.0/0", "::/0"])
    out = _create()
    assert out["error"] == "NotConfigured"
    assert sm.created == []


def test_an_unset_or_malformed_kms_key_refuses_every_create(
    fsx: _FakeFsx, sm: _FakeSecrets, monkeypatch: pytest.MonkeyPatch
) -> None:
    for value in ("", "alias/my-key", "arn:aws:kms:ap-northeast-1:123456789012:alias/x"):
        monkeypatch.setattr(mod, "KMS_KEY_ARN", value)
        out = _create()
        assert out["configured"] is False and out["error"] == "NotConfigured"
    assert fsx.cluster_created == [] and sm.created == []


def test_the_allow_list_is_read_from_the_environment_as_json() -> None:
    assert mod._load_cidrs('["198.51.100.0/24"]') == ["198.51.100.0/24"]
    assert mod._load_cidrs("") == []
    assert mod._load_cidrs("not json") == []
    assert mod._load_cidrs('{"a": 1}') == []


def test_create_validates_ids_names_and_tokens(fsx: _FakeFsx, sm: _FakeSecrets) -> None:
    assert _create(peerClusterName="a\nb")["error"] == "InvalidPeerClusterName"
    assert _create(peerClusterName="x" * 45)["error"] == "InvalidPeerClusterName"
    assert _create(requestId="has space")["error"] == "InvalidRequestId"
    assert (
        "allowedSvmMode" in mod.handler({"action": "createClusterPeer", "peerAddresses": [GOOD_ADDRESS]}, None)["error"]
    )
    assert "peerAddresses" in mod.handler({"action": "createClusterPeer", "allowedSvmMode": "NONE"}, None)["error"]
    assert sm.created == []


def test_an_unexpected_secret_arn_is_discarded(fsx: _FakeFsx, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _FakeSecrets(arn="arn:aws:secretsmanager:ap-northeast-1:123456789012:secret:short")
    monkeypatch.setattr(mod, "_secrets_client", lambda: client)
    out = _create()
    assert out["error"] == "InvalidSecretArn"
    assert fsx.cluster_created == []
    assert client.deleted and client.deleted[0]["ForceDeleteWithoutRecovery"] is True


def test_the_audit_line_has_the_actor_the_addresses_and_the_mode(
    fsx: _FakeFsx, sm: _FakeSecrets, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    _create()
    records = [json.loads(r.getMessage()) for r in caplog.records if r.getMessage().startswith("{")]
    audit = next(r for r in records if r.get("audit") == "fsx-peer-write")
    assert audit["userId"] == "alice" and audit["invokedVia"] == "appsync"
    assert audit["outcome"] == "accepted"
    assert audit["peerAddresses"] == [GOOD_ADDRESS] and audit["allowedSvmMode"] == "SPECIFIED"


def test_a_call_that_did_not_come_through_appsync_is_logged_as_a_warning(
    fsx: _FakeFsx, sm: _FakeSecrets, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    _create(invokedVia=None)
    assert any(r.levelno == logging.WARNING and '"audit"' in r.getMessage() for r in caplog.records)


# --- SVM peers -----------------------------------------------------------------------


def _svm_create(**extra: object) -> dict:
    event: dict = {
        "action": "createSvmPeer",
        "svmId": SVM,
        "peerSvmName": "svm_remote",
        "peerClusterName": "onprem",
        "applications": ["SNAPMIRROR"],
    }
    event.update(extra)
    return mod.handler(event, None)


def test_svm_peer_create_tags_the_peer_and_sends_the_applications(fsx: _FakeFsx) -> None:
    out = _svm_create()
    assert out == {"success": True, "svmPeerId": SVM_PEER, "lifecycle": "CREATING"}
    assert fsx.svm_created == [
        {
            "StorageVirtualMachineId": SVM,
            "PeerSvmName": "svm_remote",
            "Applications": ["SNAPMIRROR"],
            "Tags": PORTAL_TAG,
            "PeerClusterName": "onprem",
        }
    ]


def test_the_local_svm_must_be_on_the_file_system(fsx: _FakeFsx) -> None:
    assert _svm_create(svmId=OTHER_SVM) == {"success": False, "error": "SvmNotInFileSystem"}
    assert _svm_create(svmId="svm-0cccccccccccccccc")["error"] == "SvmNotInFileSystem"
    assert fsx.svm_created == []


@pytest.mark.parametrize(
    "applications", [["FILE_COPY"], ["LUN_COPY"], ["SNAPMIRROR", "SNAPMIRROR"], ["snapmirror"], "SNAPMIRROR", [1]]
)
def test_only_applications_that_can_work_across_clusters_are_offered(fsx: _FakeFsx, applications: object) -> None:
    assert _svm_create(applications=applications)["error"] == "InvalidApplications"
    assert fsx.svm_created == []


def test_svm_peer_create_validates_ids_and_names(fsx: _FakeFsx) -> None:
    assert _svm_create(svmId="svm-1")["error"] == "InvalidSvmId"
    assert _svm_create(peerSvmName="x" * 48)["error"] == "InvalidPeerSvmName"
    assert _svm_create(peerSvmName="a\rb")["error"] == "InvalidPeerSvmName"
    assert _svm_create(peerClusterName="x" * 45)["error"] == "InvalidPeerClusterName"
    assert (
        "svmId"
        in mod.handler({"action": "createSvmPeer", "peerSvmName": "a", "applications": ["SNAPMIRROR"]}, None)["error"]
    )


def test_svm_peer_create_is_refused_while_peering_is_unconfigured(
    fsx: _FakeFsx, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mod, "ALLOWED_CIDRS", [])
    assert _svm_create()["error"] == "NotConfigured"
    assert fsx.svm_created == []


def test_svm_peer_create_reports_the_aws_error_and_message(fsx: _FakeFsx) -> None:
    fsx.fail_with = "IncompatibleParameterError"
    out = _svm_create()
    assert out["error"] == "IncompatibleParameterError"
    assert out["detail"] == "PassphraseSecretArn is not accessible"


def test_update_svm_peer_changes_applications_of_a_portal_peer_only(fsx: _FakeFsx) -> None:
    out = mod.handler(
        {"action": "updateSvmPeer", "svmPeerId": SVM_PEER, "applications": ["SNAPMIRROR", "FLEXCACHE"]}, None
    )
    assert out["success"] is True
    assert fsx.svm_updated == [{"StorageVirtualMachinePeerId": SVM_PEER, "Applications": ["SNAPMIRROR", "FLEXCACHE"]}]
    fsx.tagged.clear()
    out = mod.handler({"action": "updateSvmPeer", "svmPeerId": SVM_PEER, "applications": ["SNAPMIRROR"]}, None)
    assert out["error"] == "NotCreatedByPortal"
    assert len(fsx.svm_updated) == 1
    bad = mod.handler({"action": "updateSvmPeer", "svmPeerId": SVM_PEER, "applications": ["LUN_COPY"]}, None)
    assert bad["error"] == "InvalidApplications"


# --- Delete ------------------------------------------------------------------------


def _delete(kind: str, **extra: object) -> dict:
    field = "clusterPeerId" if kind == "cluster" else "svmPeerId"
    peer = CLUSTER_PEER if kind == "cluster" else SVM_PEER
    action = "deleteClusterPeer" if kind == "cluster" else "deleteSvmPeer"
    return mod.handler({"action": action, field: peer, "confirm": True, **extra}, None)


@pytest.mark.parametrize("kind", ["cluster", "svm"])
def test_delete_needs_confirm_true(fsx: _FakeFsx, kind: str) -> None:
    for confirm in (None, False, "true", 1):
        assert _delete(kind, confirm=confirm) == {"success": False, "error": "ConfirmationRequired"}
    assert fsx.deleted == []
    assert _delete(kind)["success"] is True
    assert fsx.deleted == [(kind, CLUSTER_PEER if kind == "cluster" else SVM_PEER)]


@pytest.mark.parametrize("kind", ["cluster", "svm"])
def test_delete_needs_the_portal_tag(fsx: _FakeFsx, kind: str) -> None:
    fsx.tagged.clear()
    assert _delete(kind) == {"success": False, "error": "NotCreatedByPortal"}
    assert fsx.deleted == []


@pytest.mark.parametrize("kind", ["cluster", "svm"])
def test_delete_refuses_a_peer_of_another_file_system_or_a_missing_one(fsx: _FakeFsx, kind: str) -> None:
    for store in (fsx.cluster_peers, fsx.svm_peers):
        for row in store.values():
            row["FileSystemId"] = OTHER_FS
    assert _delete(kind)["error"] == "PeerNotFound"
    fsx.cluster_peers.clear()
    fsx.svm_peers.clear()
    assert _delete(kind)["error"] == "PeerNotFound"
    assert fsx.deleted == []


def test_delete_validates_the_id_with_the_model_pattern(fsx: _FakeFsx) -> None:
    for bad in (
        "clusterpeer-1",
        "svmpeer-0123456789abcdef0",
        "CLUSTERPEER-0123456789abcdef0",
        "clusterpeer-0123456789abcdef0x",
    ):
        out = mod.handler({"action": "deleteClusterPeer", "clusterPeerId": bad, "confirm": True}, None)
        assert out == {"success": False, "error": "InvalidPeerId"}
    out = mod.handler({"action": "deleteSvmPeer", "svmPeerId": CLUSTER_PEER, "confirm": True}, None)
    assert out["error"] == "InvalidPeerId"
    assert "clusterPeerId" in mod.handler({"action": "deleteClusterPeer", "confirm": True}, None)["error"]
    assert fsx.deleted == []


def test_delete_reports_the_aws_error(fsx: _FakeFsx, monkeypatch: pytest.MonkeyPatch) -> None:
    class _Refuses(_FakeFsx):
        def delete_cluster_peer(self, ClusterPeerId: str) -> dict:  # noqa: N803
            raise _AwsError("IncompatibleParameterError", "peer has SVM peers")

    client = _Refuses()
    monkeypatch.setattr(mod, "_fsx_client", lambda: client)
    out = _delete("cluster")
    assert out["error"] == "IncompatibleParameterError" and out["detail"] == "peer has SVM peers"


def test_delete_never_touches_the_passphrase_secret(fsx: _FakeFsx, sm: _FakeSecrets) -> None:
    _delete("cluster")
    assert sm.deleted == []


# --- Routing -----------------------------------------------------------------------


def test_unknown_actions_are_refused_and_unset_file_system_refuses_all(monkeypatch: pytest.MonkeyPatch) -> None:
    assert "Unknown action" in mod.handler({"action": "listClusterPeers"}, None)["error"]
    monkeypatch.setattr(mod, "FILE_SYSTEM_ID", "")
    out = mod.handler({"action": "deleteClusterPeer", "clusterPeerId": CLUSTER_PEER, "confirm": True}, None)
    assert out["configured"] is False
