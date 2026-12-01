"""Tests for the clone function (the FSx and Step Functions clients are recording fakes)."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

import fsx_clone_handler as mod
import pytest

FS = "fs-0123456789abcdef0"
OTHER_FS = "fs-0bbbbbbbbbbbbbbbb"
VOL = "fsvol-0123456789abcdef0"
OTHER_VOL = "fsvol-0aaaaaaaaaaaaaaaa"
SNAP = "fsvolsnap-0123456789abcdef0"
SVM = "svm-0123456789abcdef0"
SM = "arn:aws:states:ap-northeast-1:123456789012:stateMachine:clones-provision"
EXEC = "arn:aws:states:ap-northeast-1:123456789012:execution:clones-provision:mine-abc"
USER = "portal-clone"


class _AwsError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class _FakeFsx:
    def __init__(self) -> None:
        self.volumes: dict[str, dict] = {
            VOL: {"VolumeId": VOL, "FileSystemId": FS, "OntapConfiguration": {"StorageVirtualMachineId": SVM}},
            OTHER_VOL: {
                "VolumeId": OTHER_VOL,
                "FileSystemId": OTHER_FS,
                "OntapConfiguration": {"StorageVirtualMachineId": "svm-other"},
            },
        }
        self.snapshots: dict[str, dict] = {SNAP: {"SnapshotId": SNAP, "VolumeId": VOL}}
        self.attachments: list[dict] = []
        self.calls: list[tuple[str, dict]] = []

    def describe_volumes(self, VolumeIds: list[str]) -> dict:  # noqa: N803 - boto3 name
        self.calls.append(("describe_volumes", {"VolumeIds": VolumeIds}))
        missing = [v for v in VolumeIds if v not in self.volumes]
        if missing and len(VolumeIds) > 1:
            raise _AwsError("VolumeNotFound")
        return {"Volumes": [self.volumes[v] for v in VolumeIds if v in self.volumes]}

    def describe_snapshots(self, **kwargs: object) -> dict:
        self.calls.append(("describe_snapshots", kwargs))
        ids = kwargs["SnapshotIds"]
        return {"Snapshots": [self.snapshots[i] for i in ids if i in self.snapshots]}  # type: ignore[union-attr]

    def describe_s3_access_point_attachments(self, **kwargs: object) -> dict:
        self.calls.append(("describe_s3_access_point_attachments", kwargs))
        return {"S3AccessPointAttachments": self.attachments}


class _FakeSfn:
    def __init__(self) -> None:
        self.started: list[dict] = []
        self.described: list[str] = []
        self.execution: dict = {"status": "RUNNING"}
        self.fail_with: str | None = None

    def start_execution(self, **kwargs: object) -> dict:
        if self.fail_with:
            raise _AwsError(self.fail_with)
        self.started.append(kwargs)
        return {"executionArn": f"{SM.replace(':stateMachine:', ':execution:')}:{kwargs['name']}"}

    def describe_execution(self, executionArn: str) -> dict:  # noqa: N803 - boto3 name
        self.described.append(executionArn)
        return self.execution


def _attachment(name: str, volume: str, alias: str = "a-ext-s3alias") -> dict:
    return {
        "Name": name,
        "Lifecycle": "AVAILABLE",
        "CreationTime": datetime(2026, 12, 2, tzinfo=timezone.utc),
        "OntapConfiguration": {"VolumeId": volume},
        "S3AccessPoint": {"Alias": alias},
    }


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> tuple[_FakeFsx, _FakeSfn]:
    monkeypatch.setattr(mod, "FILE_SYSTEM_ID", FS)
    monkeypatch.setattr(mod, "STATE_MACHINE_ARN", SM)
    monkeypatch.setattr(mod, "FILE_SYSTEM_USER", USER)
    monkeypatch.setattr(mod, "ACCESS_POINT_PREFIX", "devclone-")
    fsx, sfn = _FakeFsx(), _FakeSfn()
    monkeypatch.setattr(mod, "_fsx_client", lambda: fsx)
    monkeypatch.setattr(mod, "_sfn_client", lambda: sfn)
    return fsx, sfn


def _start(**extra: object) -> dict:
    event = {"action": "startClone", "parentVolumeId": VOL, "cloneName": "Dev_A", "ttlHours": 2, **extra}
    return mod.handler(event, None)


def test_start_sends_the_parents_svm_the_configured_user_and_the_ttl(world: tuple[_FakeFsx, _FakeSfn]) -> None:
    _, sfn = world
    out = _start()
    assert out["success"] is True
    assert out["accessPointName"] == "devclone-dev-a"
    assert out["ttlSeconds"] == 7200
    assert len(sfn.started) == 1
    assert sfn.started[0]["stateMachineArn"] == SM
    assert json.loads(sfn.started[0]["input"]) == {
        "parentVolumeId": VOL,
        "svmId": SVM,
        "cloneName": "Dev_A",
        "accessPointName": "devclone-dev-a",
        "fileSystemIdentity": {"Type": "UNIX", "UnixUser": {"Name": USER}},
        "ttlSeconds": 7200,
    }


def test_start_from_a_snapshot_adds_it_to_the_request(world: tuple[_FakeFsx, _FakeSfn]) -> None:
    _, sfn = world
    assert _start(snapshotId=SNAP)["success"] is True
    assert json.loads(sfn.started[0]["input"])["snapshotId"] == SNAP


def test_the_parent_must_be_on_the_configured_file_system(world: tuple[_FakeFsx, _FakeSfn]) -> None:
    _, sfn = world
    out = _start(parentVolumeId=OTHER_VOL)
    assert out == {"success": False, "error": "VolumeNotInFileSystem"}
    assert _start(parentVolumeId="fsvol-0cccccccccccccccc")["error"] == "VolumeNotInFileSystem"
    assert sfn.started == []


def test_the_snapshot_must_belong_to_the_parent_volume(world: tuple[_FakeFsx, _FakeSfn]) -> None:
    fsx, sfn = world
    fsx.snapshots[SNAP] = {"SnapshotId": SNAP, "VolumeId": OTHER_VOL}
    assert _start(snapshotId=SNAP)["error"] == "SnapshotNotOnVolume"
    assert _start(snapshotId="fsvolsnap-0dddddddddddddddd")["error"] == "SnapshotNotFound"
    assert sfn.started == []
    # No file-system-id filter on the snapshot read (measured: it does not narrow).
    reads = [kw for name, kw in fsx.calls if name == "describe_snapshots"]
    assert reads and all(set(kw) == {"SnapshotIds"} for kw in reads)


def test_the_caller_cannot_choose_the_svm_or_the_identity(world: tuple[_FakeFsx, _FakeSfn]) -> None:
    _, sfn = world
    out = _start(
        svmId="svm-attacker",
        fileSystemIdentity={"Type": "UNIX", "UnixUser": {"Name": "root"}},
        accessPointName="elsewhere",
        ttlSeconds=1,
    )
    assert out["success"] is True
    sent = json.loads(sfn.started[0]["input"])
    assert sent["svmId"] == SVM
    assert sent["fileSystemIdentity"] == {"Type": "UNIX", "UnixUser": {"Name": USER}}
    assert sent["accessPointName"] == "devclone-dev-a"
    assert sent["ttlSeconds"] == 7200


@pytest.mark.parametrize("user", ["root", "ROOT", " Root "])
def test_a_root_user_is_refused(world: tuple[_FakeFsx, _FakeSfn], monkeypatch: pytest.MonkeyPatch, user: str) -> None:
    _, sfn = world
    monkeypatch.setattr(mod, "FILE_SYSTEM_USER", user)
    assert _start() == {"success": False, "error": "FileSystemUserNotAllowed"}
    assert sfn.started == []


@pytest.mark.parametrize("parent", ["vol-1", "fsvol-0123", "FSVOL-0123456789abcdef0", f"{VOL}x"])
def test_a_malformed_volume_id_is_refused(world: tuple[_FakeFsx, _FakeSfn], parent: str) -> None:
    assert _start(parentVolumeId=parent)["error"] == "InvalidVolumeId"
    assert world[1].started == []


@pytest.mark.parametrize("snapshot", ["volsnap-0123456789abcdef0", "fsvolsnap-01", f"{SNAP}/../x"])
def test_a_malformed_snapshot_id_is_refused(world: tuple[_FakeFsx, _FakeSfn], snapshot: str) -> None:
    assert _start(snapshotId=snapshot)["error"] == "InvalidSnapshotId"


@pytest.mark.parametrize("name", ["1abc", "has space", "a-b", "a/b", "x" * 61, "../x"])
def test_a_clone_name_outside_the_rule_is_refused(world: tuple[_FakeFsx, _FakeSfn], name: str) -> None:
    assert _start(cloneName=name)["error"] == "InvalidCloneName"
    assert world[1].started == []


@pytest.mark.parametrize("ttl", [0, 721, -1, 1.5, "2", None, True, [2]])
def test_a_ttl_outside_1_to_720_whole_hours_is_refused(world: tuple[_FakeFsx, _FakeSfn], ttl: object) -> None:
    assert _start(ttlHours=ttl)["error"] == "InvalidTtl"
    assert world[1].started == []


def test_the_ttl_limits_are_accepted(world: tuple[_FakeFsx, _FakeSfn]) -> None:
    _, sfn = world
    assert _start(ttlHours=1)["ttlSeconds"] == 3600
    assert _start(ttlHours=720, cloneName="Other")["ttlSeconds"] == 2592000
    assert len(sfn.started) == 2


def test_the_access_point_name_stays_within_50_characters_and_the_prefix(world: tuple[_FakeFsx, _FakeSfn]) -> None:
    _, sfn = world
    # 60-character clone name: cut so prefix + name is 50, with no trailing hyphen.
    _start(cloneName="A" + "_" * 59)
    name = json.loads(sfn.started[0]["input"])["accessPointName"]
    assert len(name) <= 50
    assert name.startswith("devclone-")
    assert not name.endswith("-")
    assert name == name.lower()
    assert "_" not in name


def test_the_access_point_name_uses_the_configured_prefix(
    world: tuple[_FakeFsx, _FakeSfn], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, sfn = world
    monkeypatch.setattr(mod, "ACCESS_POINT_PREFIX", "team1-")
    _start()
    assert json.loads(sfn.started[0]["input"])["accessPointName"] == "team1-dev-a"


def test_a_name_ending_with_the_alias_suffix_is_refused(world: tuple[_FakeFsx, _FakeSfn]) -> None:
    assert _start(cloneName="x_s3alias")["error"] == "InvalidCloneName"


def test_the_execution_name_is_deterministic_and_valid(world: tuple[_FakeFsx, _FakeSfn]) -> None:
    _, sfn = world
    _start(requestId="abcdef0123456789")
    _start(requestId="abcdef0123456789")
    _start(requestId="fedcba9876543210")
    first, second, third = (c["name"] for c in sfn.started)
    assert first == second
    assert third != first
    for name in (first, third):
        assert len(name) <= 80
        assert name.startswith("Dev_A-")
        assert all(c.isalnum() or c in "-_" for c in name)


def test_a_bad_request_id_is_refused(world: tuple[_FakeFsx, _FakeSfn]) -> None:
    assert _start(requestId="has space!")["error"] == "InvalidRequestId"


def test_start_reports_the_aws_error_code(world: tuple[_FakeFsx, _FakeSfn]) -> None:
    world[1].fail_with = "ExecutionAlreadyExists"
    assert _start() == {"success": False, "error": "ExecutionAlreadyExists"}


def test_status_of_a_running_execution(world: tuple[_FakeFsx, _FakeSfn]) -> None:
    out = mod.handler({"action": "getCloneStatus", "executionArn": EXEC}, None)
    assert out == {"success": True, "status": "RUNNING", "executionArn": EXEC}


def test_status_of_a_finished_execution_carries_the_alias(world: tuple[_FakeFsx, _FakeSfn]) -> None:
    result = {
        "volumeId": "fsvol-0eeeeeeeeeeeeeeee",
        "accessPointName": "devclone-dev-a",
        "alias": "devclone-dev-a-xyz-ext-s3alias",
        "ttlSeconds": 7200,
        "cleanupExecutionArn": "arn:aws:states:ap-northeast-1:123456789012:execution:clones-cleanup:x",
    }
    world[1].execution = {"status": "SUCCEEDED", "output": json.dumps(result)}
    out = mod.handler({"action": "getCloneStatus", "executionArn": EXEC}, None)
    assert out["status"] == "SUCCEEDED"
    assert {k: out[k] for k in result} == result


def test_status_of_a_failed_execution_carries_the_error_and_cause(world: tuple[_FakeFsx, _FakeSfn]) -> None:
    world[1].execution = {"status": "FAILED", "error": "CloneNotCreated", "cause": "The clone volume left CREATING"}
    out = mod.handler({"action": "getCloneStatus", "executionArn": EXEC}, None)
    assert out["status"] == "FAILED"
    assert out["failure"] == "CloneNotCreated"
    assert out["cause"] == "The clone volume left CREATING"


@pytest.mark.parametrize(
    "arn",
    [
        # Another state machine in the same account.
        "arn:aws:states:ap-northeast-1:123456789012:execution:other-machine:x",
        # A name that merely starts with the configured one.
        "arn:aws:states:ap-northeast-1:123456789012:execution:clones-provision2:x",
        # Another account and another Region.
        "arn:aws:states:ap-northeast-1:999999999999:execution:clones-provision:x",
        "arn:aws:states:us-east-1:123456789012:execution:clones-provision:x",
        # The state machine itself, and junk.
        SM,
        "not-an-arn",
        EXEC + "/../x",
    ],
)
def test_status_refuses_an_execution_of_another_state_machine(world: tuple[_FakeFsx, _FakeSfn], arn: str) -> None:
    out = mod.handler({"action": "getCloneStatus", "executionArn": arn}, None)
    assert out == {"success": False, "error": "InvalidExecutionArn"}
    assert world[1].described == []


def test_list_keeps_only_the_prefix_and_this_file_system(world: tuple[_FakeFsx, _FakeSfn]) -> None:
    fsx, _ = world
    fsx.attachments = [
        _attachment("devclone-mine", VOL),
        _attachment("devclone-theirs", OTHER_VOL),
        _attachment("other-prefix", VOL),
        _attachment("devclone-gone", "fsvol-0ffffffffffffffff"),
    ]
    out = mod.handler({"action": "listClones"}, None)
    assert out["configured"] is True
    assert [c["name"] for c in out["clones"]] == ["devclone-mine"]
    assert out["clones"][0] == {
        "name": "devclone-mine",
        "alias": "a-ext-s3alias",
        "lifecycle": "AVAILABLE",
        "volumeId": VOL,
        "creationTime": "2026-12-02T00:00:00+00:00",
    }
    # The attachment listing is read without names, and volumes are read by ID only.
    listing = [kw for name, kw in fsx.calls if name == "describe_s3_access_point_attachments"]
    assert listing == [{}]
    assert all(set(kw) == {"VolumeIds"} for name, kw in fsx.calls if name == "describe_volumes")


def test_list_with_no_clones_is_empty(world: tuple[_FakeFsx, _FakeSfn]) -> None:
    assert mod.handler({"action": "listClones"}, None) == {"configured": True, "clones": []}


@pytest.mark.parametrize("missing", ["FILE_SYSTEM_ID", "STATE_MACHINE_ARN", "FILE_SYSTEM_USER"])
def test_unset_configuration_answers_not_configured_and_calls_nothing(
    monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    for attr, value in (("FILE_SYSTEM_ID", FS), ("STATE_MACHINE_ARN", SM), ("FILE_SYSTEM_USER", USER)):
        monkeypatch.setattr(mod, attr, "" if attr == missing else value)

    def _boom() -> None:
        raise AssertionError("an AWS client was built")

    monkeypatch.setattr(mod, "_fsx_client", _boom)
    monkeypatch.setattr(mod, "_sfn_client", _boom)
    for action in ("startClone", "getCloneStatus", "listClones"):
        out = mod.handler(
            {"action": action, "parentVolumeId": VOL, "cloneName": "a", "ttlHours": 1, "executionArn": EXEC}, None
        )
        assert out["configured"] is False
        assert out["success"] is False


def test_an_old_sdk_is_named(world: tuple[_FakeFsx, _FakeSfn], monkeypatch: pytest.MonkeyPatch) -> None:
    class _Old:
        def describe_volumes(self, **_: object) -> dict:
            return {"Volumes": []}

    monkeypatch.setattr(mod, "_fsx_client", lambda: _Old())
    assert mod.handler({"action": "listClones"}, None)["error"] == "SdkTooOld"


def test_an_unknown_action_is_refused(world: tuple[_FakeFsx, _FakeSfn]) -> None:
    assert "Unknown action" in mod.handler({"action": "deleteClone"}, None)["error"]


def test_an_attempt_leaves_an_audit_line_with_the_user(
    world: tuple[_FakeFsx, _FakeSfn], caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO):
        _start(userId="alice", invokedVia="appsync")
    lines = [r for r in caplog.records if "fsx-clone" in r.getMessage()]
    assert len(lines) == 1
    assert lines[0].levelno == logging.INFO
    assert '"userId": "alice"' in lines[0].getMessage()
    assert f'"target": "{VOL}"' in lines[0].getMessage()
    assert '"outcome": "accepted"' in lines[0].getMessage()


def test_a_call_that_skipped_appsync_is_logged_as_a_warning(
    world: tuple[_FakeFsx, _FakeSfn], caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO):
        _start()
    audit = [r for r in caplog.records if "fsx-clone" in r.getMessage()]
    assert audit[0].levelno == logging.WARNING
