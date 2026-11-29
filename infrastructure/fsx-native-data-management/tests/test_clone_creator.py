"""Unit tests for the clone creator Lambda.

The FSx client is a recording fake, not a botocore Stubber: a Stubber validates against the
installed SDK, and an SDK older than botocore 1.44.10 rejects ``CloneConfiguration``. That is
the reason the function pins its own boto3.
"""

from __future__ import annotations

import fsx_native_clone_creator as mod
import pytest

PARENT = "fsvol-0123456789abcdef0"
SVM = "svm-0123456789abcdef0"
EVENT = {"parentVolumeId": PARENT, "svmId": SVM, "cloneName": "devclone_a"}


class _FakeFsx:
    def __init__(self, volume_id: str) -> None:
        self.volume_id = volume_id
        self.calls: list[dict] = []

    def create_volume(self, **kwargs):
        self.calls.append(kwargs)
        return {"Volume": {"VolumeId": self.volume_id}}


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setenv("MANAGED_BY_STACK", "stack-a")
    client = _FakeFsx("fsvol-0aaaaaaaaaaaaaaaa")
    monkeypatch.setattr(mod.boto3, "client", lambda *_a, **_k: client)
    return client


def test_clone_from_volume_sends_clone_configuration_and_stack_tag(fake):
    assert mod.handler(EVENT, None) == {"volumeId": "fsvol-0aaaaaaaaaaaaaaaa"}
    assert fake.calls == [
        {
            "ClientRequestToken": f"devclone_a-{PARENT}",
            "VolumeType": "ONTAP",
            "Name": "devclone_a",
            "OntapConfiguration": {
                "StorageVirtualMachineId": SVM,
                "JunctionPath": "/devclone_a",
                "CloneConfiguration": {"ParentVolumeId": PARENT},
            },
            "Tags": [{"Key": "ManagedByStack", "Value": "stack-a"}],
        }
    ]


def test_clone_from_snapshot_adds_snapshot_id_and_custom_junction(fake):
    event = {**EVENT, "snapshotId": "fsvolsnap-0123456789abcdef0", "junctionPath": "/custom"}
    mod.handler(event, None)
    config = fake.calls[0]["OntapConfiguration"]
    assert config["CloneConfiguration"] == {"ParentVolumeId": PARENT, "SnapshotId": "fsvolsnap-0123456789abcdef0"}
    assert config["JunctionPath"] == "/custom"


def test_request_token_stays_within_63_characters(fake):
    mod.handler({**EVENT, "cloneName": "c" * 60}, None)
    assert len(fake.calls[0]["ClientRequestToken"]) == 63


@pytest.mark.parametrize("missing", ["parentVolumeId", "svmId", "cloneName"])
def test_missing_field_is_rejected_before_any_call(fake, missing):
    event = {k: v for k, v in EVENT.items() if k != missing}
    with pytest.raises(ValueError, match=missing):
        mod.handler(event, None)
    assert fake.calls == []
