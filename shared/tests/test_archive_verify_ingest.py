"""The ingest direction's shared logic: input, selection, checksums, verification, reapply script.

The pattern's own tests (solutions/data-lifecycle/archive-verify-delete/tests) run the Lambda handler
around these functions; these tests hold the functions themselves.
"""

from __future__ import annotations

import hashlib

import boto3
import pytest
from moto import mock_aws

from shared.archive_verify import ledger as L
from shared.archive_verify.checksums import hash_stream
from shared.archive_verify.ingest import (
    MAX_FILES_CEILING,
    compare_ingested,
    record_source_digest,
    select_candidates,
    source_checksum,
    source_digest,
    validate_ingest_input,
    verify_ingested,
)
from shared.archive_verify.reapply import attrs_from_s3_metadata, reapply_script
from shared.exceptions import InvalidInput
from shared.s3ap_helper import S3ApHelper

REGION = "ap-northeast-1"
SRC, AP, ARCHIVE = "ingest-src", "ingest-ap", "ingest-archive"


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", REGION)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    with mock_aws():
        s3 = boto3.client("s3", region_name=REGION)
        for b in (SRC, AP):
            s3.create_bucket(Bucket=b, CreateBucketConfiguration={"LocationConstraint": REGION})
        boto3.client("dynamodb", region_name=REGION).create_table(
            TableName="t",
            BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[
                {"AttributeName": "runId", "AttributeType": "S"},
                {"AttributeName": "key", "AttributeType": "S"},
            ],
            KeySchema=[
                {"AttributeName": "runId", "KeyType": "HASH"},
                {"AttributeName": "key", "KeyType": "RANGE"},
            ],
        )
        yield s3, L.Ledger("t")


def _validate(**over):
    event = {
        "runId": "r1",
        "sourceBucket": SRC,
        "prefix": "in/",
        "requestedBy": "arn:aws:iam::123456789012:user/a",
        **over,
    }
    return validate_ingest_input(event, allowed_bucket=SRC, archive_bucket=ARCHIVE, require_separate_approver=True)


def test_defaults_require_approval_and_bulk_restore():
    req = _validate()
    assert req["requireApproval"] is True and req["tier"] == "Bulk" and req["days"] == 7 and req["maxFiles"] == 100


@pytest.mark.parametrize(
    "over",
    [
        {"requireApproval": "false"},
        {"sourceBucket": "other"},
        {"sourceBucket": ARCHIVE},
        {"prefix": "", "keys": []},
        {"keys": ["a"]},
        {"keys": "a", "prefix": None},
        {"prefix": 3},
        {"tier": "Fast"},
        {"days": 400},
        {"maxFiles": MAX_FILES_CEILING + 1},
        {"requestedBy": ""},
        {"requestedBy": 5},
        {"targetPrefix": "a/../b"},
        {"targetPrefix": 7},
    ],
)
def test_bad_input_is_refused(over):
    with pytest.raises(InvalidInput):
        _validate(**over)


def test_a_stack_without_a_source_bucket_refuses_ingest():
    with pytest.raises(InvalidInput):
        validate_ingest_input(
            {"runId": "r1", "sourceBucket": SRC, "prefix": "p"},
            allowed_bucket="",
            archive_bucket=ARCHIVE,
            require_separate_approver=False,
        )


def test_without_approval_requested_by_is_optional():
    assert _validate(requireApproval=False, requestedBy="")["requestedBy"] == ""


def test_source_checksum_prefers_crc64nvme_and_skips_composite_values():
    assert source_checksum({"ChecksumCRC64NVME": "AAAAAAAAAAA="})["srcChecksumType"] == "S3_CRC64NVME"
    digest = hashlib.sha256(b"abc").digest()
    import base64

    b64 = base64.b64encode(digest).decode()
    assert source_checksum({"ChecksumSHA256": b64, "ChecksumType": "FULL_OBJECT"})["sha256"] == digest.hex()
    assert source_checksum({"ChecksumSHA256": b64 + "-3", "ChecksumType": "COMPOSITE"}) == {}
    assert source_checksum({"ChecksumSHA256": "***"}) == {}
    assert source_checksum({}) == {}


def test_select_candidates_lists_the_bucket_and_leaves_markers_and_unsafe_keys_out(env):
    s3, _ = env
    s3.put_object(Bucket=SRC, Key="in/a", Body=b"a", Metadata={"file-owner": "5", "file-group": "6"})
    s3.put_object(Bucket=SRC, Key="in/dir/", Body=b"")
    s3.put_object(Bucket=SRC, Key="in/g", Body=b"g", StorageClass="GLACIER")
    s3.put_object(Bucket=SRC, Key="out/x", Body=b"x")
    req = {"keys": [], "prefix": "in/", "targetPrefix": "t/", "sourceBucket": SRC, "maxFiles": 10}
    items, exclusions = select_candidates(s3, req)
    assert [i["key"] for i in items] == ["t/in/a", "t/in/g"]
    assert items[0]["attrs"] == {"uid": 5, "gid": 6} and items[1]["needsRestore"] is True
    assert exclusions["folderMarkers"] == 1


def test_select_candidates_by_keys_counts_missing_and_unsafe_keys_and_the_limit(env):
    s3, _ = env
    for n in range(3):
        s3.put_object(Bucket=SRC, Key=f"k/{n}", Body=b"x")
    req = {
        "keys": ["k/0", "k/1", "k/2", "k/none", "../up", "k/0"],
        "prefix": "",
        "targetPrefix": "",
        "sourceBucket": SRC,
        "maxFiles": 2,
    }
    items, exclusions = select_candidates(s3, req)
    assert len(items) == 2
    assert exclusions["unsafeKeys"] == 1 and exclusions["truncatedAtMaxFiles"] == 2
    req["maxFiles"] = 10
    items, exclusions = select_candidates(s3, req)
    assert len(items) == 3 and exclusions["notFound"] == 1


def _seed(env, body=b"payload", **ledger_attrs):
    s3, ledger = env
    put = s3.put_object(Bucket=SRC, Key="in/a", Body=body)
    ledger.put(
        "r1",
        "in/a",
        L.INGESTED,
        direction=L.DIRECTION_INGEST,
        sourceBucket=SRC,
        sourceKey="in/a",
        etag=put["ETag"],
        size=len(body),
        **ledger_attrs,
    )
    return s3, ledger


def test_source_digest_reads_the_source_and_refuses_a_changed_object(env):
    s3, _ = _seed(env)
    etag = s3.head_object(Bucket=SRC, Key="in/a")["ETag"]
    assert source_digest(s3, SRC, "in/a", etag).sha256_hex == hashlib.sha256(b"payload").hexdigest()
    from botocore.exceptions import ClientError

    with pytest.raises(ClientError):
        source_digest(s3, SRC, "in/a", '"0000"')


def test_record_source_digest_stores_the_hash_once(env):
    s3, ledger = _seed(env)
    ledger.update("r1", "in/a", L.INGEST_LISTED)
    out = record_source_digest(s3, ledger, "r1", "in/a")
    assert out == {"key": "in/a", "srcChecksumType": "COMPUTED", "computed": True}
    assert ledger.get("r1", "in/a")["sha256"] == hashlib.sha256(b"payload").hexdigest()
    assert record_source_digest(s3, ledger, "r1", "in/a")["computed"] is False
    with pytest.raises(InvalidInput):
        record_source_digest(s3, ledger, "r1", "missing")


def test_verify_ingested_matches_and_mismatches(env):
    s3, ledger = _seed(env)
    s3.put_object(Bucket=AP, Key="in/a", Body=b"payload")
    helper = S3ApHelper(AP)
    out = verify_ingested(helper, s3, ledger, "r1", "in/a")  # no expected digest: hashed from the source
    assert out["status"] == L.INGEST_VERIFIED
    assert ledger.get("r1", "in/a")["srcChecksumType"] == "COMPUTED"
    ledger.update("r1", "in/a", L.INGESTED)
    s3.put_object(Bucket=AP, Key="in/a", Body=b"tampered")
    assert verify_ingested(helper, s3, ledger, "r1", "in/a")["status"] == L.INGEST_MISMATCH
    assert verify_ingested(helper, s3, ledger, "r1", "nothing")["status"] == L.INGEST_MISMATCH


def test_compare_ingested_each_reason():
    d = hash_stream(iter([b"abc"]))
    assert compare_ingested({"size": 3}, d) == (False, "no expected checksum is recorded for the source object")
    assert compare_ingested({"size": 2, "sha256": d.sha256_hex}, d)[1].startswith("size differs")
    assert compare_ingested({"size": 3, "sha256": "00"}, d)[1].startswith("SHA-256")
    assert compare_ingested({"size": 3, "crc64nvme": "AAAAAAAAAAA="}, d)[1].startswith("CRC64NVME")
    assert compare_ingested({"size": 3, "sha256": d.sha256_hex, "crc64nvme": d.crc64nvme_b64}, d) == (True, "match")


def test_attrs_from_s3_metadata_keeps_nine_mode_bits_and_both_mtime_units():
    attrs = attrs_from_s3_metadata(
        {"File-Owner": "1", "file-group": "2", "file-permissions": "0107755", "file-mtime": "1577934245000000000ns"}
    )
    assert attrs == {"uid": 1, "gid": 2, "mode": "755", "mtime": "2020-01-02T03:04:05+00:00"}
    assert attrs_from_s3_metadata({"file-mtime": "1577934245000"})["mtime"] == "2020-01-02T03:04:05+00:00"
    assert attrs_from_s3_metadata({"file-mtime": "9999999999999999"}) == {}
    assert attrs_from_s3_metadata({"file-permissions": "9999"}) == {}


def test_reapply_script_skips_unsafe_keys_and_keys_without_attributes():
    script = reapply_script(
        "r1",
        [
            {"key": "../x", "attrs": {"uid": 1, "gid": 2}},
            {"key": "plain", "attrs": {}},
            {"key": "bad time", "attrs": {"mtime": "not a time"}},
            {"key": "ok", "attrs": {"uid": 1, "gid": 2, "mode": "644"}},
        ],
        subject="ingest",
    )
    assert "# skipped (unsafe key)" in script and "# no attributes recorded" in script
    assert "# unreadable mtime" in script
    assert 'chown 1:2 -- "$MOUNT_ROOT"/ok' in script and "after ingest" in script
