"""Screen 5: copy between the caller's Access Point and the configured buckets.

The S3 client is a recording fake behind the real ``S3ApHelper``, so the tests exercise the
helper's request building as well as the handler's rules.
"""

from __future__ import annotations

import datetime
import json
import logging
import sys
from types import SimpleNamespace
from typing import Any

import pytest
from botocore.exceptions import ClientError

from shared.s3ap_helper import S3ApHelper

handler = sys.modules["bucket_copy_handler"]

GiB = 1024**3
MiB = 1024**2
AP = "team-ap-ext-s3alias"
BUCKET = "archive-bucket"
OTHER_BUCKET = "not-configured-bucket"


def _client_error(code: str, operation: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": code}}, operation)


class FakeS3:
    """A recording S3 client over a dict of objects keyed by (bucket, key)."""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], dict[str, Any]] = {}
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.fail_part: int | None = None
        self.fail_copy: Exception | None = None
        self.fail_list: Exception | None = None

    def put(self, bucket: str, key: str, size: int, **extra: Any) -> None:
        self.objects[(bucket, key)] = {
            "ContentLength": size,
            "LastModified": datetime.datetime(2026, 12, 1, tzinfo=datetime.timezone.utc),
            **extra,
        }

    def names(self) -> list[str]:
        return [name for name, _ in self.calls]

    def head_object(self, Bucket: str, Key: str) -> dict[str, Any]:  # noqa: N803 - boto3's names
        self.calls.append(("head_object", {"Bucket": Bucket, "Key": Key}))
        found = self.objects.get((Bucket, Key))
        if found is None:
            raise _client_error("404", "HeadObject")
        return dict(found)

    def copy_object(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("copy_object", kwargs))
        if self.fail_copy:
            raise self.fail_copy
        source = kwargs["CopySource"]
        self.objects[(kwargs["Bucket"], kwargs["Key"])] = dict(self.objects[(source["Bucket"], source["Key"])])
        return {}

    def list_objects_v2(self, **kwargs: Any) -> dict[str, Any]:
        """A listing with a delimiter and a continuation token that is the offset of the next entry."""
        self.calls.append(("list_objects_v2", kwargs))
        if self.fail_list:
            raise self.fail_list
        prefix = kwargs.get("Prefix", "")
        delimiter = kwargs.get("Delimiter")
        entries: list[tuple[str, str]] = []
        seen: set[str] = set()
        for (bucket, key), meta in sorted(self.objects.items()):
            if bucket != kwargs["Bucket"] or not key.startswith(prefix):
                continue
            rest = key[len(prefix) :]
            if delimiter and delimiter in rest:
                folder = prefix + rest.split(delimiter)[0] + delimiter
                if folder not in seen:
                    seen.add(folder)
                    entries.append(("folder", folder))
            else:
                entries.append(("object", key))
        start = int(kwargs.get("ContinuationToken", 0))
        page = entries[start : start + kwargs["MaxKeys"]]
        more = start + kwargs["MaxKeys"] < len(entries)
        response: dict[str, Any] = {
            "Contents": [
                {
                    "Key": k,
                    "Size": self.objects[(kwargs["Bucket"], k)]["ContentLength"],
                    "LastModified": self.objects[(kwargs["Bucket"], k)]["LastModified"],
                    **(
                        {"StorageClass": self.objects[(kwargs["Bucket"], k)]["StorageClass"]}
                        if "StorageClass" in self.objects[(kwargs["Bucket"], k)]
                        else {}
                    ),
                }
                for kind, k in page
                if kind == "object"
            ],
            "CommonPrefixes": [{"Prefix": k} for kind, k in page if kind == "folder"],
            "IsTruncated": more,
        }
        if more:
            response["NextContinuationToken"] = str(start + kwargs["MaxKeys"])
        return response

    def get_object_tagging(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("get_object_tagging", kwargs))
        return {"TagSet": [{"Key": "dept", "Value": "eda"}]}

    def create_multipart_upload(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("create_multipart_upload", kwargs))
        return {"UploadId": "u-1"}

    def upload_part_copy(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("upload_part_copy", kwargs))
        if self.fail_part == kwargs["PartNumber"]:
            raise _client_error("InternalError", "UploadPartCopy")
        return {"CopyPartResult": {"ETag": f'"etag-{kwargs["PartNumber"]}"'}}

    def complete_multipart_upload(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("complete_multipart_upload", kwargs))
        self.put(kwargs["Bucket"], kwargs["Key"], 0)
        return {}

    def abort_multipart_upload(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("abort_multipart_upload", kwargs))
        return {}


class FakeLambda:
    """A recording Lambda client."""

    def __init__(self) -> None:
        self.invocations: list[dict[str, Any]] = []
        self.error: Exception | None = None

    def invoke(self, **kwargs: Any) -> dict[str, Any]:
        if self.error:
            raise self.error
        self.invocations.append(kwargs)
        return {"StatusCode": 202}


@pytest.fixture
def s3(monkeypatch: pytest.MonkeyPatch) -> FakeS3:
    fake = FakeS3()

    def build(bucket: str) -> S3ApHelper:
        helper = S3ApHelper.__new__(S3ApHelper)
        helper._access_point = bucket
        helper._s3_client = fake
        return helper

    monkeypatch.setattr(handler, "_helper", build)
    return fake


@pytest.fixture
def fake_lambda(monkeypatch: pytest.MonkeyPatch) -> FakeLambda:
    fake = FakeLambda()
    monkeypatch.setattr(handler, "_lambda_client", lambda: fake)
    return fake


class FakeDynamo:
    """A DynamoDB client over a dict, for the record of a failed copy."""

    def __init__(self) -> None:
        self.items: dict[str, dict[str, Any]] = {}
        self.fail = False

    def put_item(self, TableName: str, Item: dict[str, Any]) -> dict[str, Any]:  # noqa: N803 - boto3's names
        if self.fail:
            raise _client_error("ProvisionedThroughputExceededException", "PutItem")
        self.items[Item["copyId"]["S"]] = Item
        return {}

    def get_item(self, TableName: str, Key: dict[str, Any], ConsistentRead: bool = False) -> dict[str, Any]:  # noqa: N803
        if self.fail:
            raise _client_error("ProvisionedThroughputExceededException", "GetItem")
        found = self.items.get(Key["copyId"]["S"])
        return {"Item": found} if found else {}


@pytest.fixture
def dynamo(monkeypatch: pytest.MonkeyPatch) -> FakeDynamo:
    fake = FakeDynamo()
    monkeypatch.setenv("BUCKET_COPY_STATUS_TABLE", "copy-status")
    monkeypatch.setattr(handler, "_dynamodb_client", lambda: fake)
    return fake


@pytest.fixture(autouse=True)
def config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(handler, "S3_AP_ALIAS", AP)
    monkeypatch.setattr(handler, "GROUP_AP_MAPPING", {})
    monkeypatch.setattr(handler, "GROUP_PATH_PREFIXES", {"contributor": ["team-a/"], "storage-admin": ["team-a/"]})
    monkeypatch.setattr(
        handler,
        "TARGETS",
        [
            {"bucket": BUCKET, "prefix": "exports/", "label": "Archive"},
            {"bucket": "second", "prefix": "", "label": "Second"},
        ],
    )
    monkeypatch.setattr(handler, "MAX_BYTES_TO_BUCKET", 50 * GiB)


def event(action: str, **extra: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "action": action,
        "userId": "alice",
        "invokedVia": "appsync",
        "groups": ["contributor"],
        "targetIndex": 0,
        "execute": True,
    }
    base.update(extra)
    return base


CONTEXT = SimpleNamespace(function_name="portal-bucket-copy", get_remaining_time_in_millis=lambda: 900_000)


def run(payload: dict[str, Any]) -> dict[str, Any]:
    return handler.handler(payload, CONTEXT)


def writes(fake: FakeS3) -> list[str]:
    return [n for n in fake.names() if n in ("copy_object", "create_multipart_upload", "upload_part_copy")]


# --- the path boundary, both directions ------------------------------------------------


def test_copy_to_bucket_refuses_a_source_outside_the_callers_prefixes(s3: FakeS3) -> None:
    s3.put(AP, "team-b/secret.txt", 10)
    result = run(event("copyToBucket", sourceKey="team-b/secret.txt"))
    assert result["success"] is False
    assert "outside the prefixes" in result["error"]
    assert writes(s3) == []


def test_copy_from_bucket_refuses_a_destination_outside_the_callers_prefixes(s3: FakeS3) -> None:
    s3.put(BUCKET, "exports/report.pdf", 10)
    result = run(event("copyFromBucket", sourceKey="report.pdf", destinationKey="team-b/report.pdf"))
    assert result["success"] is False
    assert "outside the prefixes" in result["error"]
    assert writes(s3) == []


def test_copy_from_bucket_into_the_callers_prefix_succeeds(s3: FakeS3) -> None:
    s3.put(BUCKET, "exports/report.pdf", 10)
    result = run(event("copyFromBucket", sourceKey="report.pdf", destinationKey="team-a/report.pdf"))
    assert result["success"] is True
    assert (AP, "team-a/report.pdf") in s3.objects


def test_storage_admin_without_external_is_not_confined(s3: FakeS3) -> None:
    s3.put(AP, "team-b/file.txt", 10)
    result = run(event("copyToBucket", sourceKey="team-b/file.txt", groups=["storage-admin"]))
    assert result["success"] is True


def test_storage_admin_with_external_is_refused_and_nothing_is_read(s3: FakeS3) -> None:
    s3.put(AP, "team-b/file.txt", 10)
    for action, extra in (
        ("copyToBucket", {"sourceKey": "team-b/file.txt"}),
        ("copyFromBucket", {"sourceKey": "x", "destinationKey": "team-b/x"}),
    ):
        result = run(event(action, groups=["storage-admin", "external"], **extra))
        assert result["code"] == "EXTERNAL"
    assert s3.calls == []


def test_external_caller_cannot_list_targets() -> None:
    result = run(event("listTargets", groups=["contributor", "external"]))
    assert result["configured"] is False and result["targets"] == []


# --- the configured bucket list ---------------------------------------------------------


@pytest.mark.parametrize("index", [-1, 2, 99, True, "0", None, 1.0])
def test_a_target_that_is_not_in_the_list_is_refused(s3: FakeS3, index: Any) -> None:
    s3.put(AP, "team-a/f.txt", 10)
    result = run(event("copyToBucket", sourceKey="team-a/f.txt", targetIndex=index))
    assert result["code"] == "UNKNOWN_TARGET"
    assert s3.calls == []


def test_a_bucket_name_in_the_request_is_not_read(s3: FakeS3) -> None:
    s3.put(AP, "team-a/f.txt", 10)
    result = run(
        event(
            "copyToBucket",
            sourceKey="team-a/f.txt",
            destinationKey="f.txt",
            bucket=OTHER_BUCKET,
            targetBucket=OTHER_BUCKET,
        )
    )
    assert result["success"] is True
    assert (BUCKET, "exports/f.txt") in s3.objects
    assert all(bucket != OTHER_BUCKET for bucket, _ in s3.objects)


def test_the_bucket_key_cannot_leave_the_configured_prefix(s3: FakeS3) -> None:
    s3.put(AP, "team-a/f.txt", 10)
    result = run(event("copyToBucket", sourceKey="team-a/f.txt", destinationKey="../other/f.txt"))
    assert result["success"] is False
    assert writes(s3) == []


def test_nothing_configured_turns_the_feature_off(s3: FakeS3, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(handler, "TARGETS", [])
    assert run(event("copyToBucket", sourceKey="team-a/f.txt"))["code"] == "NOT_CONFIGURED"
    assert run(event("listTargets"))["configured"] is False


def test_listing_shows_labels_and_prefixes_but_not_bucket_names() -> None:
    result = run(event("listTargets"))
    assert result["targets"] == [
        {"index": 0, "label": "Archive", "prefix": "exports/"},
        {"index": 1, "label": "Second", "prefix": ""},
    ]
    assert BUCKET not in json.dumps(result)


def test_load_targets_drops_unusable_entries_and_normalises_prefixes() -> None:
    raw = json.dumps([{"bucket": "b", "prefix": "/x/y"}, {"label": "no bucket"}, "text", {"bucket": " "}])
    assert handler.load_targets(raw) == [{"bucket": "b", "prefix": "x/y/", "label": "b"}]
    assert handler.load_targets("not json") == []


# --- size: CopyObject or UploadPartCopy ---------------------------------------------------


def test_exactly_five_gib_uses_one_copy_object(s3: FakeS3) -> None:
    s3.put(AP, "team-a/big.bin", 5 * GiB)
    result = run(event("copyToBucket", sourceKey="team-a/big.bin"))
    assert (result["api"], result["parts"]) == ("CopyObject", 1)
    assert "upload_part_copy" not in s3.names()


def test_one_byte_over_five_gib_uses_multipart_with_a_one_byte_last_part(s3: FakeS3) -> None:
    s3.put(AP, "team-a/big.bin", 5 * GiB + 1, ContentType="application/octet-stream")
    result = run(event("copyToBucket", sourceKey="team-a/big.bin"))
    ranges = [c["CopySourceRange"] for n, c in s3.calls if n == "upload_part_copy"]
    assert (result["api"], result["parts"]) == ("UploadPartCopy", 11)
    assert len(ranges) == 11
    assert ranges[0] == f"bytes=0-{512 * MiB - 1}"
    assert ranges[-1] == f"bytes={10 * 512 * MiB}-{5 * GiB}"


def test_an_exact_multiple_of_the_part_size_has_no_short_part(s3: FakeS3) -> None:
    s3.put(AP, "team-a/six.bin", 6 * GiB)
    result = run(event("copyToBucket", sourceKey="team-a/six.bin"))
    calls = [c for n, c in s3.calls if n == "upload_part_copy"]
    ranges = [tuple(int(v) for v in c["CopySourceRange"].removeprefix("bytes=").split("-")) for c in calls]
    assert result["parts"] == 12 and len(ranges) == 12
    assert ranges[0][0] == 0 and ranges[-1][1] == 6 * GiB - 1
    assert all(b[0] == a[1] + 1 for a, b in zip(ranges, ranges[1:]))
    assert all(last - first + 1 == 512 * MiB for first, last in ranges)
    assert [c["PartNumber"] for c in calls] == list(range(1, 13))
    complete = next(c for n, c in s3.calls if n == "complete_multipart_upload")
    assert [p["PartNumber"] for p in complete["MultipartUpload"]["Parts"]] == list(range(1, 13))


def test_a_multipart_copy_carries_the_source_tags(s3: FakeS3) -> None:
    s3.put(AP, "team-a/six.bin", 6 * GiB, ContentType="video/mp4", Metadata={"k": "v"})
    run(event("copyToBucket", sourceKey="team-a/six.bin"))
    create = next(c for n, c in s3.calls if n == "create_multipart_upload")
    assert create["Tagging"] == "dept=eda" and create["ContentType"] == "video/mp4" and create["Metadata"] == {"k": "v"}


def test_a_failed_part_aborts_the_upload_and_leaves_no_object(s3: FakeS3) -> None:
    s3.put(AP, "team-a/six.bin", 6 * GiB)
    s3.fail_part = 3
    result = run(event("copyToBucket", sourceKey="team-a/six.bin"))
    assert result["success"] is False and result["code"] == "COPY_FAILED"
    assert "abort_multipart_upload" in s3.names() and "complete_multipart_upload" not in s3.names()
    assert (BUCKET, "exports/team-a/six.bin") not in s3.objects


def test_a_multipart_copy_stops_and_aborts_when_the_time_is_short(s3: FakeS3) -> None:
    s3.put(AP, "team-a/six.bin", 6 * GiB)
    short = SimpleNamespace(function_name="f", get_remaining_time_in_millis=lambda: 10_000)
    result = handler.handler(event("copyToBucket", sourceKey="team-a/six.bin"), short)
    assert result["success"] is False
    assert "upload_part_copy" not in s3.names()
    assert "abort_multipart_upload" in s3.names()


def test_writing_above_fifty_gib_to_an_access_point_is_refused(s3: FakeS3) -> None:
    s3.put(BUCKET, "exports/huge.bin", 50 * GiB + 1)
    result = run(event("copyFromBucket", sourceKey="huge.bin", destinationKey="team-a/huge.bin"))
    assert result["code"] == "TOO_LARGE" and "50 GiB" in result["error"]
    assert writes(s3) == []


def test_exactly_fifty_gib_to_an_access_point_is_accepted(s3: FakeS3) -> None:
    s3.put(BUCKET, "exports/edge.bin", 50 * GiB)
    result = run(event("copyFromBucket", sourceKey="edge.bin", destinationKey="team-a/edge.bin"))
    assert (result["api"], result["parts"]) == ("UploadPartCopy", 100)


def test_copy_to_bucket_above_the_configured_threshold_is_refused(s3: FakeS3, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(handler, "MAX_BYTES_TO_BUCKET", 10 * GiB)
    s3.put(AP, "team-a/big.bin", 10 * GiB + 1)
    result = run(event("copyToBucket", sourceKey="team-a/big.bin"))
    assert result["code"] == "TOO_LARGE" and writes(s3) == []


# --- storage class, destination, missing source -----------------------------------------


@pytest.mark.parametrize("storage_class", ["GLACIER", "DEEP_ARCHIVE"])
def test_an_archived_source_is_refused_with_restore_first(s3: FakeS3, storage_class: str) -> None:
    s3.put(BUCKET, "exports/old.bin", 10, StorageClass=storage_class)
    result = run(event("copyFromBucket", sourceKey="old.bin", destinationKey="team-a/old.bin"))
    assert result["code"] == "ARCHIVED" and "Restore" in result["error"]
    assert writes(s3) == []


def test_a_restored_archive_object_can_be_copied(s3: FakeS3) -> None:
    s3.put(
        BUCKET, "exports/old.bin", 10, StorageClass="DEEP_ARCHIVE", Restore='ongoing-request="false", expiry-date="x"'
    )
    assert run(event("copyFromBucket", sourceKey="old.bin", destinationKey="team-a/old.bin"))["success"] is True


def test_an_existing_destination_is_refused_without_overwrite(s3: FakeS3) -> None:
    s3.put(AP, "team-a/f.txt", 10)
    s3.put(BUCKET, "exports/f.txt", 99)
    result = run(event("copyToBucket", sourceKey="team-a/f.txt", destinationKey="f.txt"))
    assert result["code"] == "EXISTS" and writes(s3) == []


def test_overwrite_true_replaces_the_destination(s3: FakeS3) -> None:
    s3.put(AP, "team-a/f.txt", 10)
    s3.put(BUCKET, "exports/f.txt", 99)
    result = run(event("copyToBucket", sourceKey="team-a/f.txt", destinationKey="f.txt", overwrite=True))
    assert result["success"] is True and s3.objects[(BUCKET, "exports/f.txt")]["ContentLength"] == 10


def test_a_destination_that_cannot_be_checked_is_not_written(s3: FakeS3, monkeypatch: pytest.MonkeyPatch) -> None:
    s3.put(AP, "team-a/f.txt", 10)
    original = s3.head_object

    def deny(Bucket: str, Key: str) -> dict[str, Any]:  # noqa: N803
        if Bucket == BUCKET:
            raise _client_error("403", "HeadObject")
        return original(Bucket=Bucket, Key=Key)

    monkeypatch.setattr(s3, "head_object", deny)
    result = run(event("copyToBucket", sourceKey="team-a/f.txt", destinationKey="f.txt"))
    assert result["code"] == "HEAD_FAILED" and writes(s3) == []


def test_a_missing_source_and_a_folder_are_refused(s3: FakeS3) -> None:
    assert run(event("copyToBucket", sourceKey="team-a/none.txt"))["code"] == "SOURCE_NOT_FOUND"
    assert run(event("copyToBucket", sourceKey="team-a/dir/"))["code"] == "FOLDER"


# --- start, run, status, audit -----------------------------------------------------------


def test_start_checks_then_invokes_itself_asynchronously(s3: FakeS3, fake_lambda: FakeLambda) -> None:
    s3.put(AP, "team-a/f.txt", 10)
    result = run(event("copyToBucket", sourceKey="team-a/f.txt", destinationKey="f.txt", execute=False))
    assert result["accepted"] is True and result["destinationKey"] == "f.txt" and result["api"] == "CopyObject"
    assert writes(s3) == []
    (call,) = fake_lambda.invocations
    assert call["FunctionName"] == "portal-bucket-copy" and call["InvocationType"] == "Event"
    assert json.loads(call["Payload"])["execute"] is True


def test_a_refused_start_never_invokes(s3: FakeS3, fake_lambda: FakeLambda) -> None:
    result = run(event("copyToBucket", sourceKey="team-b/x.txt", execute=False))
    assert result["success"] is False and fake_lambda.invocations == []


def test_a_start_that_cannot_invoke_reports_it(s3: FakeS3, fake_lambda: FakeLambda) -> None:
    s3.put(AP, "team-a/f.txt", 10)
    fake_lambda.error = _client_error("AccessDeniedException", "Invoke")
    result = run(event("copyToBucket", sourceKey="team-a/f.txt", execute=False))
    assert result["code"] == "START_FAILED"


def test_the_asynchronous_run_checks_the_rules_again(s3: FakeS3) -> None:
    s3.put(AP, "team-b/secret.txt", 10)
    assert run(event("copyToBucket", sourceKey="team-b/secret.txt", execute=True))["success"] is False
    assert writes(s3) == []


def test_status_is_pending_then_done(s3: FakeS3) -> None:
    started = datetime.datetime(2026, 12, 1, tzinfo=datetime.timezone.utc).timestamp()
    ask = event("copyStatus", direction="toBucket", destinationKey="f.txt", startedAt=started, expectedSize=10)
    assert run(ask)["state"] == "pending"
    s3.put(BUCKET, "exports/f.txt", 10)
    assert run(ask) == {"success": True, "state": "done", "size": 10}
    old = event("copyStatus", direction="toBucket", destinationKey="f.txt", startedAt=started + 3600, expectedSize=10)
    assert run(old)["state"] == "pending"


def _start_and_run_a_failing_copy(s3: FakeS3, fake_lambda: FakeLambda) -> str:
    """Start a copy to the Access Point, then run its asynchronous half with the write denied."""
    s3.put(BUCKET, "exports/in.txt", 10)
    started = run(event("copyFromBucket", sourceKey="in.txt", destinationKey="team-a/in.txt", execute=False))
    payload = json.loads(fake_lambda.invocations[0]["Payload"])
    assert payload["copyId"] == started["copyId"]
    s3.fail_copy = _client_error("AccessDenied", "CopyObject")
    assert run(payload)["code"] == "COPY_FAILED"
    return started["copyId"]


def test_a_failed_asynchronous_copy_is_reported_as_failed(
    s3: FakeS3, fake_lambda: FakeLambda, dynamo: FakeDynamo
) -> None:
    copy_id = _start_and_run_a_failing_copy(s3, fake_lambda)
    ask = event(
        "copyStatus",
        direction="fromBucket",
        destinationKey="team-a/in.txt",
        copyId=copy_id,
        startedAt=0,
        expectedSize=10,
    )
    result = run(ask)
    assert result["state"] == "failed" and result["code"] == "COPY_FAILED" and "AccessDenied" in result["error"]
    assert dynamo.items[copy_id]["ttl"]["N"].isdigit()


def test_another_users_failure_is_not_returned(s3: FakeS3, fake_lambda: FakeLambda, dynamo: FakeDynamo) -> None:
    copy_id = _start_and_run_a_failing_copy(s3, fake_lambda)
    ask = event(
        "copyStatus",
        direction="fromBucket",
        destinationKey="team-a/in.txt",
        copyId=copy_id,
        userId="bob",
        startedAt=0,
        expectedSize=10,
    )
    assert run(ask)["state"] == "pending"


def test_a_copy_id_that_is_not_one_the_start_returns_is_ignored(s3: FakeS3, dynamo: FakeDynamo) -> None:
    dynamo.items["x"] = {"copyId": {"S": "x"}, "userId": {"S": "alice"}, "state": {"S": "failed"}}
    ask = event(
        "copyStatus", direction="fromBucket", destinationKey="team-a/in.txt", copyId="x", startedAt=0, expectedSize=10
    )
    assert run(ask)["state"] == "pending"


def test_a_failure_that_cannot_be_recorded_does_not_hide_the_copy_failure(
    s3: FakeS3, fake_lambda: FakeLambda, dynamo: FakeDynamo
) -> None:
    dynamo.fail = True
    s3.put(BUCKET, "exports/in.txt", 10)
    run(event("copyFromBucket", sourceKey="in.txt", destinationKey="team-a/in.txt", execute=False))
    payload = json.loads(fake_lambda.invocations[0]["Payload"])
    s3.fail_copy = _client_error("AccessDenied", "CopyObject")
    assert run(payload)["code"] == "COPY_FAILED"


def test_without_a_status_table_a_failed_copy_stays_pending(s3: FakeS3, fake_lambda: FakeLambda) -> None:
    copy_id = _start_and_run_a_failing_copy(s3, fake_lambda)
    ask = event(
        "copyStatus",
        direction="fromBucket",
        destinationKey="team-a/in.txt",
        copyId=copy_id,
        startedAt=0,
        expectedSize=10,
    )
    assert run(ask)["state"] == "pending"


def test_status_applies_the_boundary_to_the_access_point_key(s3: FakeS3) -> None:
    ask = event("copyStatus", direction="fromBucket", destinationKey="team-b/x", startedAt=0, expectedSize=1)
    assert run(ask)["success"] is False and s3.calls == []


def test_audit_line_names_user_route_action_source_destination_and_outcome(
    s3: FakeS3, fake_lambda: FakeLambda, caplog: pytest.LogCaptureFixture
) -> None:
    s3.put(AP, "team-a/f.txt", 10)
    with caplog.at_level(logging.INFO):
        run(event("copyToBucket", sourceKey="team-a/f.txt", destinationKey="f.txt", execute=False))
        run(event("copyToBucket", sourceKey="team-a/f.txt", destinationKey="f.txt", overwrite=True))
        run(event("copyToBucket", sourceKey="team-b/x.txt"))
    lines = [json.loads(r.getMessage()) for r in caplog.records if r.getMessage().startswith("{")]
    assert [line["outcome"] for line in lines] == ["accepted", "completed", "refused:INVALID_KEY"]
    first = lines[0]
    assert first["audit"] == "bucket-copy" and first["userId"] == "alice" and first["invokedVia"] == "appsync"
    assert first["action"] == "copyToBucket"
    assert first["source"] == f"s3://{AP}/team-a/f.txt"
    assert first["destination"] == f"s3://{BUCKET}/exports/f.txt"


def test_a_call_that_did_not_come_through_appsync_is_a_warning(s3: FakeS3, caplog: pytest.LogCaptureFixture) -> None:
    s3.put(AP, "team-a/f.txt", 10)
    with caplog.at_level(logging.INFO):
        run(event("copyToBucket", sourceKey="team-a/f.txt", destinationKey="f.txt", invokedVia="direct"))
    assert any(r.levelno == logging.WARNING for r in caplog.records)


def test_unknown_action_is_refused() -> None:
    assert run({"action": "deleteBucket"})["success"] is False


# --- listing a configured bucket ------------------------------------------------------------


def _seed_bucket(s3: FakeS3) -> None:
    s3.put(BUCKET, "exports/", 0)
    s3.put(BUCKET, "exports/a.txt", 3, StorageClass="GLACIER")
    s3.put(BUCKET, "exports/sub/b.txt", 5)
    s3.put(BUCKET, "exports/sub/deeper/c.txt", 7)
    s3.put(BUCKET, "outside.txt", 1)
    s3.put("second", "root.txt", 2)


def test_listing_shows_the_folders_and_files_under_the_prefix_with_relative_keys(s3: FakeS3) -> None:
    _seed_bucket(s3)
    result = run(event("listBucketObjects"))
    assert result["success"] is True
    assert result["folders"] == ["sub/"]
    assert [(f["key"], f["size"], f["storageClass"]) for f in result["files"]] == [("a.txt", 3, "GLACIER")]
    assert result["nextToken"] is None and result["prefix"] == ""


def test_listing_a_sub_folder_and_asking_without_the_trailing_slash(s3: FakeS3) -> None:
    _seed_bucket(s3)
    for asked in ("sub/", "sub"):
        result = run(event("listBucketObjects", prefix=asked))
        assert result["prefix"] == "sub/"
        assert result["folders"] == ["sub/deeper/"]
        assert [f["key"] for f in result["files"]] == ["sub/b.txt"]


def test_a_target_without_a_prefix_lists_the_bucket_root(s3: FakeS3) -> None:
    _seed_bucket(s3)
    result = run(event("listBucketObjects", targetIndex=1))
    assert [f["key"] for f in result["files"]] == ["root.txt"]


def test_the_listing_is_of_the_configured_bucket_whatever_the_request_names(s3: FakeS3) -> None:
    _seed_bucket(s3)
    run(event("listBucketObjects", bucket=OTHER_BUCKET, prefix="sub/"))
    listed = [call for name, call in s3.calls if name == "list_objects_v2"]
    assert [c["Bucket"] for c in listed] == [BUCKET] and listed[0]["Prefix"] == "exports/sub/"


@pytest.mark.parametrize("prefix", ["../", "sub/../../", "/sub/", "a//b/", 5])
def test_a_folder_that_leaves_the_prefix_or_is_malformed_is_refused_and_nothing_is_listed(
    s3: FakeS3, prefix: Any
) -> None:
    _seed_bucket(s3)
    result = run(event("listBucketObjects", prefix=prefix))
    assert result["success"] is False and result["code"] == "INVALID_KEY"
    assert "list_objects_v2" not in s3.names()


def test_an_external_caller_cannot_list(s3: FakeS3) -> None:
    _seed_bucket(s3)
    result = run(event("listBucketObjects", groups=["contributor", "external"]))
    assert result["code"] == "EXTERNAL" and s3.calls == []


def test_listing_names_a_configured_target_only(s3: FakeS3) -> None:
    assert run(event("listBucketObjects", targetIndex=9))["code"] == "UNKNOWN_TARGET"


def test_a_page_carries_a_token_that_asks_for_the_next(s3: FakeS3, monkeypatch: pytest.MonkeyPatch) -> None:
    for number in range(5):
        s3.put(BUCKET, f"exports/f{number}.txt", number)
    monkeypatch.setattr(handler, "LIST_PAGE_SIZE", 2)
    first = run(event("listBucketObjects"))
    assert [f["key"] for f in first["files"]] == ["f0.txt", "f1.txt"] and first["nextToken"] == "2"
    second = run(event("listBucketObjects", continuationToken=first["nextToken"]))
    assert [f["key"] for f in second["files"]] == ["f2.txt", "f3.txt"]
    last = run(event("listBucketObjects", continuationToken=second["nextToken"]))
    assert [f["key"] for f in last["files"]] == ["f4.txt"] and last["nextToken"] is None


@pytest.mark.parametrize("token", [5, ["x"], "t" * 2000])
def test_a_token_that_is_not_a_token_is_refused(s3: FakeS3, token: Any) -> None:
    assert run(event("listBucketObjects", continuationToken=token))["code"] == "INVALID_KEY"


def test_a_listing_that_s3_refuses_reports_it(s3: FakeS3, caplog: pytest.LogCaptureFixture) -> None:
    s3.fail_list = _client_error("AccessDenied", "ListObjectsV2")
    with caplog.at_level(logging.INFO):
        result = run(event("listBucketObjects"))
    assert result["code"] == "LIST_FAILED" and "AccessDenied" in result["error"]
    assert any('"outcome": "error:AccessDenied"' in r.getMessage() for r in caplog.records)
