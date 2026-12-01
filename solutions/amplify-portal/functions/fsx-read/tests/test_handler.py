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
    """Records calls. ``volumes`` maps volume ID to file system ID; ``tagged`` lists ARNs with ManagedBy=portal."""

    def __init__(
        self, pages: list[dict], volumes: dict[str, str] | None = None, tagged: set[str] | None = None
    ) -> None:
        self.pages = pages
        self.calls: list[dict] = []
        self.volumes = volumes if volumes is not None else {VOL: FS}
        self.tagged = tagged if tagged is not None else set()
        self.tag_reads: list[str] = []

    def describe_snapshots(self, **kwargs: object) -> dict:
        self.calls.append(kwargs)
        return self.pages[len(self.calls) - 1]

    def describe_volumes(self, VolumeIds: list[str]) -> dict:  # noqa: N803 - boto3 name
        vid = VolumeIds[0]
        return {"Volumes": [{"VolumeId": vid, "FileSystemId": self.volumes[vid]}] if vid in self.volumes else []}

    def list_tags_for_resource(self, ResourceARN: str) -> dict:  # noqa: N803 - boto3 name
        self.tag_reads.append(ResourceARN)
        return {"Tags": [{"Key": "ManagedBy", "Value": "portal"}] if ResourceARN in self.tagged else []}


VOL = "fsvol-0123456789abcdef0"
OTHER_VOL = "fsvol-0aaaaaaaaaaaaaaaa"
FS_FILTER = {"Name": "file-system-id", "Values": [FS]}
VOL_FILTER = {"Name": "volume-id", "Values": [VOL]}


def _arn(sid: str) -> str:
    return f"arn:aws:fsx:ap-northeast-1:123456789012:snapshot/{VOL}/{sid}"


def _snap(sid: str = "fsvolsnap-0123456789abcdef0", **extra: object) -> dict:
    # No ``Tags``: DescribeSnapshots did not return them for FSx for ONTAP (measured).
    base = {
        "SnapshotId": sid,
        "Name": "before-upgrade",
        "VolumeId": VOL,
        "Lifecycle": "AVAILABLE",
        "ResourceARN": _arn(sid),
    }
    base.update(extra)
    return base


def test_listing_without_a_volume_sends_only_the_file_system_filter(configured, monkeypatch) -> None:
    # DescribeSnapshots defines no resource type; without this filter it answers for every
    # file system in the account and Region.
    fake = _FakeSnapshots([{"Snapshots": [_snap()]}])
    _use(monkeypatch, fake)
    out = mod.handler({"action": "listSnapshots"}, None)
    assert fake.calls == [{"Filters": [FS_FILTER]}]
    assert fake.tag_reads == []
    assert out["snapshots"][0]["managedByPortal"] is None


def test_listing_a_volume_sends_the_volume_filter_alone(configured, monkeypatch) -> None:
    # The two filters together returned every volume's snapshots (measured 2026-12-01), so
    # the volume is checked against the file system first and listed by volume-id alone.
    fake = _FakeSnapshots([{"Snapshots": []}])
    _use(monkeypatch, fake)
    mod.handler({"action": "listSnapshots", "volumeId": VOL}, None)
    assert fake.calls == [{"Filters": [VOL_FILTER]}]


def test_a_volume_of_another_file_system_is_refused_before_listing(configured, monkeypatch) -> None:
    fake = _FakeSnapshots([], volumes={OTHER_VOL: "fs-0bbbbbbbbbbbbbbbb"})
    _use(monkeypatch, fake)
    out = mod.handler({"action": "listSnapshots", "volumeId": OTHER_VOL}, None)
    assert out["error"] == "VolumeNotInFileSystem"
    assert fake.calls == []


def test_rows_of_other_volumes_are_dropped_even_if_the_api_returns_them(configured, monkeypatch) -> None:
    pages = [
        {"Snapshots": [_snap("fsvolsnap-0123456789abcdef1"), _snap("fsvolsnap-0123456789abcdef2", VolumeId=OTHER_VOL)]}
    ]
    _use(monkeypatch, _FakeSnapshots(pages))
    out = mod.handler({"action": "listSnapshots", "volumeId": VOL}, None)
    assert [s["id"] for s in out["snapshots"]] == ["fsvolsnap-0123456789abcdef1"]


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
    assert all(c["Filters"] == [FS_FILTER] for c in fake.calls)
    assert fake.calls[1]["NextToken"] == "t"


def test_snapshot_listing_rejects_a_malformed_volume_id_without_calling_aws(configured, monkeypatch) -> None:
    fake = _FakeSnapshots([])
    _use(monkeypatch, fake)
    out = mod.handler({"action": "listSnapshots", "volumeId": "vol-1"}, None)
    assert out["error"] == "InvalidVolumeId"
    assert fake.calls == []


def test_ownership_comes_from_list_tags_and_locks_from_the_ontap_fields(configured, monkeypatch) -> None:
    pages = [
        {
            "Snapshots": [
                _snap("fsvolsnap-0123456789abcdef1"),
                _snap("fsvolsnap-0123456789abcdef2"),
                _snap("fsvolsnap-0123456789abcdef3", OntapConfiguration={"SnaplockExpiryTime": "2027-01-01T00:00:00Z"}),
            ]
        }
    ]
    fake = _FakeSnapshots(pages, tagged={_arn("fsvolsnap-0123456789abcdef1")})
    _use(monkeypatch, fake)
    rows = {s["id"][-1]: s for s in mod.handler({"action": "listSnapshots", "volumeId": VOL}, None)["snapshots"]}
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
