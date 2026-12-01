"""Tests for the snapshot write function (the FSx client is a recording fake)."""

from __future__ import annotations

import logging

import fsx_snapshot_write_handler as mod
import pytest

FS = "fs-0123456789abcdef0"
VOL = "fsvol-0123456789abcdef0"
SNAP = "fsvolsnap-0123456789abcdef0"
PORTAL_TAG = [{"Key": "ManagedBy", "Value": "portal"}]


class _AwsError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class _FakeFsx:
    def __init__(self, snapshots: list[dict] | None = None, fail_with: str | None = None) -> None:
        self.snapshots = snapshots or []
        self.fail_with = fail_with
        self.created: list[dict] = []
        self.deleted: list[dict] = []
        self.described: list[dict] = []
        self.volumes: dict[str, str] = {VOL: FS}

    def create_snapshot(self, **kwargs: object) -> dict:
        if self.fail_with:
            raise _AwsError(self.fail_with)
        self.created.append(kwargs)
        return {"Snapshot": {"SnapshotId": SNAP, "Lifecycle": "CREATING"}}

    def describe_snapshots(self, **kwargs: object) -> dict:
        self.described.append(kwargs)
        # Like the real API for FSx for ONTAP (measured): no Tags in the response.
        return {"Snapshots": [{k: v for k, v in s.items() if k != "Tags"} for s in self.snapshots]}

    def describe_volumes(self, VolumeIds: list[str]) -> dict:  # noqa: N803 - boto3 name
        vid = VolumeIds[0]
        return {"Volumes": [{"VolumeId": vid, "FileSystemId": self.volumes[vid]}] if vid in self.volumes else []}

    def list_tags_for_resource(self, ResourceARN: str) -> dict:  # noqa: N803 - boto3 name
        for s in self.snapshots:
            if s.get("ResourceARN") == ResourceARN:
                return {"Tags": s.get("Tags", [])}
        return {"Tags": []}

    def delete_snapshot(self, **kwargs: object) -> dict:
        if self.fail_with:
            raise _AwsError(self.fail_with)
        self.deleted.append(kwargs)
        return {"SnapshotId": SNAP, "Lifecycle": "DELETING"}


def _snap(tags: list[dict] | None = None, ontap: dict | None = None, volume: str = VOL) -> dict:
    out: dict = {
        "SnapshotId": SNAP,
        "VolumeId": volume,
        "ResourceARN": f"arn:aws:fsx:ap-northeast-1:123456789012:snapshot/{volume}/{SNAP}",
        # Held by the fake as the tag store; describe_snapshots does not return it.
        "Tags": PORTAL_TAG if tags is None else tags,
    }
    if ontap is not None:
        out["OntapConfiguration"] = ontap
    return out


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> _FakeFsx:
    monkeypatch.setattr(mod, "FILE_SYSTEM_ID", FS)
    client = _FakeFsx([_snap()])
    monkeypatch.setattr(mod, "_client", lambda: client)
    return client


def _delete(**extra: object) -> dict:
    return mod.handler({"action": "deleteSnapshot", "snapshotId": SNAP, "confirm": True, **extra}, None)


def test_create_tags_the_snapshot_as_portal_owned(fake: _FakeFsx) -> None:
    out = mod.handler({"action": "createSnapshot", "volumeId": VOL, "name": "before-upgrade"}, None)
    assert out["success"] is True
    assert out["snapshotId"] == SNAP
    assert fake.created == [{"Name": "before-upgrade", "VolumeId": VOL, "Tags": PORTAL_TAG}]


@pytest.mark.parametrize("volume", ["vol-1", "fsvol-0123", "FSVOL-0123456789abcdef0", "fsvol-0123456789abcdef0x"])
def test_create_refuses_a_malformed_volume_id(fake: _FakeFsx, volume: str) -> None:
    out = mod.handler({"action": "createSnapshot", "volumeId": volume, "name": "x"}, None)
    assert out == {"success": False, "error": "InvalidVolumeId"}
    assert fake.created == []


@pytest.mark.parametrize("name", ["has space", "a/b", "x" * 204])
def test_create_refuses_a_name_fsx_would_refuse(fake: _FakeFsx, name: str) -> None:
    out = mod.handler({"action": "createSnapshot", "volumeId": VOL, "name": name}, None)
    assert out["error"] == "InvalidSnapshotName"
    assert fake.created == []


def test_missing_identifiers_are_reported_as_missing(fake: _FakeFsx) -> None:
    assert "volumeId" in mod.handler({"action": "createSnapshot", "name": "x"}, None)["error"]
    assert "name" in mod.handler({"action": "createSnapshot", "volumeId": VOL}, None)["error"]
    assert "snapshotId" in mod.handler({"action": "deleteSnapshot", "confirm": True}, None)["error"]
    assert fake.created == [] and fake.deleted == []


def test_create_reports_the_aws_error_code(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mod, "FILE_SYSTEM_ID", FS)
    monkeypatch.setattr(mod, "_client", lambda: _FakeFsx(fail_with="ServiceLimitExceeded"))
    out = mod.handler({"action": "createSnapshot", "volumeId": VOL, "name": "x"}, None)
    assert out == {"success": False, "error": "ServiceLimitExceeded"}


def test_delete_needs_confirm_true(fake: _FakeFsx) -> None:
    for confirm in (None, False, "true", 1):
        event = {"action": "deleteSnapshot", "snapshotId": SNAP}
        if confirm is not None:
            event["confirm"] = confirm
        assert mod.handler(event, None)["error"] == "ConfirmationRequired"
    assert fake.deleted == []
    assert fake.described == []


@pytest.mark.parametrize(
    "snapshot", ["volsnap-0123456789abcdef0", "fsvolsnap-0123", "fsvolsnap-0123456789abcdef0/../x"]
)
def test_delete_refuses_a_malformed_snapshot_id(fake: _FakeFsx, snapshot: str) -> None:
    out = mod.handler({"action": "deleteSnapshot", "snapshotId": snapshot, "confirm": True}, None)
    assert out["error"] == "InvalidSnapshotId"
    assert fake.deleted == []


def test_delete_reads_the_snapshot_within_the_file_system_first(fake: _FakeFsx) -> None:
    out = _delete()
    assert out == {"success": True, "snapshotId": SNAP, "lifecycle": "DELETING"}
    assert fake.described == [{"SnapshotIds": [SNAP]}]
    assert fake.deleted == [{"SnapshotId": SNAP}]


def test_delete_refuses_a_snapshot_the_portal_did_not_create(fake: _FakeFsx) -> None:
    fake.snapshots = [_snap(tags=[])]
    assert _delete()["error"] == "NotCreatedByPortal"
    fake.snapshots = [_snap(tags=[{"Key": "ManagedBy", "Value": "someone-else"}])]
    assert _delete()["error"] == "NotCreatedByPortal"
    assert fake.deleted == []


@pytest.mark.parametrize(
    "ontap", [{"SnaplockExpiryTime": "2027-01-01T00:00:00Z"}, {"ExpiryTime": "2027-01-01T00:00:00Z"}]
)
def test_delete_refuses_a_locked_snapshot(fake: _FakeFsx, ontap: dict) -> None:
    fake.snapshots = [_snap(ontap=ontap)]
    assert _delete()["error"] == "SnapshotLocked"
    assert fake.deleted == []


def test_delete_of_a_snapshot_on_another_file_system_is_not_found(fake: _FakeFsx) -> None:
    # The snapshot exists and is even tagged, but its volume is on another file system.
    other = "fsvol-0aaaaaaaaaaaaaaaa"
    fake.volumes[other] = "fs-0bbbbbbbbbbbbbbbb"
    fake.snapshots = [_snap(volume=other)]
    assert _delete()["error"] == "SnapshotNotFound"
    fake.snapshots = []
    assert _delete()["error"] == "SnapshotNotFound"
    assert fake.deleted == []


def test_ownership_is_read_with_list_tags_because_describe_omits_them(fake: _FakeFsx) -> None:
    # The response the fake returns has no Tags at all, as measured; the delete still goes
    # ahead, so the decision came from ListTagsForResource.
    assert "Tags" not in fake.describe_snapshots(SnapshotIds=[SNAP])["Snapshots"][0]
    assert _delete()["success"] is True


def test_create_refuses_a_volume_of_another_file_system(fake: _FakeFsx) -> None:
    other = "fsvol-0aaaaaaaaaaaaaaaa"
    fake.volumes[other] = "fs-0bbbbbbbbbbbbbbbb"
    out = mod.handler({"action": "createSnapshot", "volumeId": other, "name": "x"}, None)
    assert out == {"success": False, "error": "VolumeNotInFileSystem"}
    assert fake.created == []


def test_delete_reports_the_aws_error_code(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mod, "FILE_SYSTEM_ID", FS)
    client = _FakeFsx([_snap()], fail_with="IncompatibleParameterError")
    monkeypatch.setattr(mod, "_client", lambda: client)
    assert _delete() == {"success": False, "error": "IncompatibleParameterError"}


def test_unset_file_system_refuses_every_action(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mod, "FILE_SYSTEM_ID", "")
    client = _FakeFsx([_snap()])
    monkeypatch.setattr(mod, "_client", lambda: client)
    for action in ("createSnapshot", "deleteSnapshot"):
        out = mod.handler({"action": action, "volumeId": VOL, "name": "x", "snapshotId": SNAP, "confirm": True}, None)
        assert out["configured"] is False
    assert client.created == client.deleted == client.described == []


def test_an_unknown_action_is_refused(fake: _FakeFsx) -> None:
    assert "Unknown action" in mod.handler({"action": "lockSnapshot"}, None)["error"]


def test_an_attempt_leaves_an_audit_line_with_the_user(fake: _FakeFsx, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        _delete(userId="alice", invokedVia="appsync")
    lines = [r.getMessage() for r in caplog.records if "fsx-snapshot-write" in r.getMessage()]
    assert len(lines) == 1
    assert '"userId": "alice"' in lines[0]
    assert f'"target": "{SNAP}"' in lines[0]
    assert '"outcome": "accepted"' in lines[0]


def test_a_call_that_skipped_appsync_is_logged_as_a_warning(fake: _FakeFsx, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        _delete()
    audit = [r for r in caplog.records if "fsx-snapshot-write" in r.getMessage()]
    assert audit[0].levelno == logging.WARNING
