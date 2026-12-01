"""Tests for the read-only FSx API function (the FSx client is a recording fake)."""

from __future__ import annotations

import fsx_read_handler as mod
import pytest

FS = "fs-0123456789abcdef0"


class _FakeFsx:
    def __init__(self, pages: list[dict]) -> None:
        self.pages = pages
        self.calls: list[dict] = []

    def describe_snapmirror_relationships(self, **kwargs: object) -> dict:
        self.calls.append(kwargs)
        return self.pages[len(self.calls) - 1]


def _item(rid: str = "snapmirror-0123456789abcdef0", **extra: object) -> dict:
    base = {
        "SnapmirrorRelationshipId": rid,
        "Lifecycle": "CREATED",
        "State": "SNAPMIRRORED",
        "Healthy": True,
        "LagTimeInMinutes": 2,
        "Source": {"Path": "svm1:src"},
        "Destination": {"Path": "svm2:dst", "VolumeId": "fsvol-0123456789abcdef0"},
        "SnapmirrorPolicy": {"PolicyName": "MirrorAllSnapshots"},
        "TransferState": {"State": "success", "BytesTransferred": 0},
    }
    base.update(extra)
    return base


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mod, "FILE_SYSTEM_ID", FS)


def _use(monkeypatch: pytest.MonkeyPatch, fake: object) -> None:
    monkeypatch.setattr(mod, "_client", lambda: fake)


def test_every_request_carries_the_file_system_filter(configured, monkeypatch) -> None:
    # IAM cannot narrow this read, so the filter is the only thing keeping the screen to
    # one file system. A request without it answers for the whole account and Region.
    fake = _FakeFsx([{"SnapmirrorRelationships": [_item()]}])
    _use(monkeypatch, fake)
    mod.handler({"action": "listSnapmirrorRelationships"}, None)
    assert fake.calls == [{"Filters": [{"Name": "file-system-id", "Values": [FS]}]}]


def test_the_filter_survives_pagination(configured, monkeypatch) -> None:
    fake = _FakeFsx(
        [
            {"SnapmirrorRelationships": [_item("snapmirror-a")], "NextToken": "t1"},
            {"SnapmirrorRelationships": [_item("snapmirror-b")]},
        ]
    )
    _use(monkeypatch, fake)
    out = mod.handler({"action": "listSnapmirrorRelationships"}, None)
    assert [r["id"] for r in out["relationships"]] == ["snapmirror-a", "snapmirror-b"]
    assert all(c["Filters"][0]["Values"] == [FS] for c in fake.calls)
    assert fake.calls[1]["NextToken"] == "t1"


def test_a_caller_cannot_choose_the_file_system(configured, monkeypatch) -> None:
    fake = _FakeFsx([{"SnapmirrorRelationships": []}])
    _use(monkeypatch, fake)
    mod.handler({"action": "listSnapmirrorRelationships", "fileSystemId": "fs-0aaaaaaaaaaaaaaaa"}, None)
    assert fake.calls[0]["Filters"][0]["Values"] == [FS]


def test_fields_are_reduced_to_what_the_screen_shows(configured, monkeypatch) -> None:
    _use(monkeypatch, _FakeFsx([{"SnapmirrorRelationships": [_item()]}]))
    rel = mod.handler({"action": "listSnapmirrorRelationships"}, None)["relationships"][0]
    assert rel["state"] == "SNAPMIRRORED"
    assert rel["healthy"] is True
    assert rel["lagTimeInMinutes"] == 2
    assert rel["sourcePath"] == "svm1:src"
    assert rel["destinationPath"] == "svm2:dst"
    assert rel["policyName"] == "MirrorAllSnapshots"
    assert rel["transferState"] == "success"


def test_unhealthy_reason_is_shown_when_present(configured, monkeypatch) -> None:
    item = _item(Healthy=False, UnhealthyReason={"Message": "transfer failed"})
    _use(monkeypatch, _FakeFsx([{"SnapmirrorRelationships": [item]}]))
    rel = mod.handler({"action": "listSnapmirrorRelationships"}, None)["relationships"][0]
    assert rel["healthy"] is False
    assert rel["unhealthyReason"] == "transfer failed"


def test_unset_file_system_reads_nothing(monkeypatch) -> None:
    monkeypatch.setattr(mod, "FILE_SYSTEM_ID", "")
    fake = _FakeFsx([])
    _use(monkeypatch, fake)
    out = mod.handler({"action": "listSnapmirrorRelationships"}, None)
    assert out["configured"] is False
    assert out["relationships"] == []
    assert fake.calls == []


def test_an_aws_error_is_reported_as_its_code(configured, monkeypatch) -> None:
    class _Boom:
        def describe_snapmirror_relationships(self, **_: object) -> dict:
            err = RuntimeError("denied")
            err.response = {"Error": {"Code": "AccessDeniedException"}}  # type: ignore[attr-defined]
            raise err

    _use(monkeypatch, _Boom())
    out = mod.handler({"action": "listSnapmirrorRelationships"}, None)
    assert out["error"] == "AccessDeniedException"
    assert out["relationships"] == []


def test_an_unknown_action_is_refused() -> None:
    assert "Unknown action" in mod.handler({"action": "deleteSnapmirror"}, None)["error"]


def test_an_sdk_without_the_operation_is_named_not_reported_as_attribute_error(
    configured: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    # What the deployed function did on 2026-12-01: the runtime's bundled boto3 had no
    # describe_snapmirror_relationships, and the screen showed a bare "AttributeError".
    class _OldSdk:
        pass

    _use(monkeypatch, _OldSdk())
    out = mod.handler({"action": "listSnapmirrorRelationships"}, None)
    assert out["error"] == "SdkTooOld"


def test_the_layer_pins_are_exact_equal_and_new_enough() -> None:
    # The layer built from requirements.txt is what makes the new operations exist at
    # runtime. 1.44.10 is the first release that has them.
    from pathlib import Path

    text = (Path(__file__).parent.parent / "requirements.txt").read_text()
    pins = dict(line.split("==") for line in text.splitlines() if "==" in line and not line.startswith("#"))
    assert set(pins) == {"boto3", "botocore"}
    assert pins["boto3"] == pins["botocore"]
    assert tuple(int(p) for p in pins["boto3"].split(".")) >= (1, 44, 10)


class _FakeSnapshots:
    def __init__(self, pages: list[dict]) -> None:
        self.pages = pages
        self.calls: list[dict] = []

    def describe_snapshots(self, **kwargs: object) -> dict:
        self.calls.append(kwargs)
        return self.pages[len(self.calls) - 1]


VOL = "fsvol-0123456789abcdef0"
FS_FILTER = {"Name": "file-system-id", "Values": [FS]}


def _snap(sid: str = "fsvolsnap-0123456789abcdef0", **extra: object) -> dict:
    base = {
        "SnapshotId": sid,
        "Name": "before-upgrade",
        "VolumeId": VOL,
        "Lifecycle": "AVAILABLE",
        "Tags": [{"Key": "ManagedBy", "Value": "portal"}],
    }
    base.update(extra)
    return base


def test_snapshot_listing_always_carries_the_file_system_filter(configured, monkeypatch) -> None:
    # DescribeSnapshots defines no resource type; without this filter it answers for every
    # file system in the account and Region.
    fake = _FakeSnapshots([{"Snapshots": [_snap()]}])
    _use(monkeypatch, fake)
    mod.handler({"action": "listSnapshots"}, None)
    assert fake.calls == [{"Filters": [FS_FILTER]}]


def test_snapshot_listing_adds_the_volume_filter_without_dropping_the_file_system_one(configured, monkeypatch) -> None:
    fake = _FakeSnapshots([{"Snapshots": []}])
    _use(monkeypatch, fake)
    mod.handler({"action": "listSnapshots", "volumeId": VOL}, None)
    assert fake.calls[0]["Filters"] == [FS_FILTER, {"Name": "volume-id", "Values": [VOL]}]


def test_snapshot_listing_follows_pages_and_keeps_the_filter(configured, monkeypatch) -> None:
    fake = _FakeSnapshots(
        [
            {"Snapshots": [_snap("fsvolsnap-0123456789abcdef1")], "NextToken": "t"},
            {"Snapshots": [_snap("fsvolsnap-0123456789abcdef2")]},
        ]
    )
    _use(monkeypatch, fake)
    out = mod.handler({"action": "listSnapshots"}, None)
    assert [s["id"] for s in out["snapshots"]] == ["fsvolsnap-0123456789abcdef1", "fsvolsnap-0123456789abcdef2"]
    assert all(c["Filters"][0] == FS_FILTER for c in fake.calls)
    assert fake.calls[1]["NextToken"] == "t"


def test_snapshot_listing_rejects_a_malformed_volume_id_without_calling_aws(configured, monkeypatch) -> None:
    fake = _FakeSnapshots([])
    _use(monkeypatch, fake)
    out = mod.handler({"action": "listSnapshots", "volumeId": "vol-1"}, None)
    assert out["error"] == "InvalidVolumeId"
    assert fake.calls == []


def test_snapshot_rows_say_who_owns_them_and_whether_they_are_locked(configured, monkeypatch) -> None:
    pages = [
        {
            "Snapshots": [
                _snap("fsvolsnap-0123456789abcdef1"),
                _snap("fsvolsnap-0123456789abcdef2", Tags=[]),
                _snap("fsvolsnap-0123456789abcdef3", OntapConfiguration={"SnaplockExpiryTime": "2027-01-01T00:00:00Z"}),
            ]
        }
    ]
    _use(monkeypatch, _FakeSnapshots(pages))
    rows = {s["id"][-1]: s for s in mod.handler({"action": "listSnapshots"}, None)["snapshots"]}
    assert rows["1"]["managedByPortal"] is True and rows["1"]["locked"] is False
    assert rows["2"]["managedByPortal"] is False
    assert rows["3"]["locked"] is True


def test_snapshot_listing_unset_file_system_reads_nothing(monkeypatch) -> None:
    monkeypatch.setattr(mod, "FILE_SYSTEM_ID", "")
    fake = _FakeSnapshots([])
    _use(monkeypatch, fake)
    out = mod.handler({"action": "listSnapshots"}, None)
    assert out["configured"] is False
    assert fake.calls == []


def test_snapshot_listing_reports_the_aws_error_code(configured, monkeypatch) -> None:
    class _Boom:
        def describe_snapshots(self, **_: object) -> dict:
            err = RuntimeError("denied")
            err.response = {"Error": {"Code": "AccessDeniedException"}}  # type: ignore[attr-defined]
            raise err

    _use(monkeypatch, _Boom())
    assert mod.handler({"action": "listSnapshots"}, None)["error"] == "AccessDeniedException"
