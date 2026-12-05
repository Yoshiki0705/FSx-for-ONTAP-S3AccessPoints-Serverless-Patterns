"""copy_server_side and plan_copy_parts: the plan behind the portal's bucket copy."""

from __future__ import annotations

from typing import Any

import pytest
from botocore.exceptions import ClientError
from hypothesis import given
from hypothesis import strategies as st

from shared.exceptions import S3ApHelperError
from shared.s3ap_helper import (
    COPY_OBJECT_MAX_BYTES,
    MAX_COPY_PARTS,
    MIN_COPY_PART_BYTES,
    S3ApHelper,
    plan_copy_parts,
)

MiB = 1024**2


class RecordingClient:
    """Records the calls a copy makes."""

    def __init__(self, fail_on: str | None = None) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.fail_on = fail_on

    def _record(self, name: str, kwargs: dict[str, Any]) -> None:
        self.calls.append((name, kwargs))
        if self.fail_on == name:
            raise ClientError({"Error": {"Code": "InternalError", "Message": "x"}}, name)

    def copy_object(self, **kwargs: Any) -> dict[str, Any]:
        self._record("copy_object", kwargs)
        return {}

    def head_object(self, **kwargs: Any) -> dict[str, Any]:
        self._record("head_object", kwargs)
        return {}

    def get_object_tagging(self, **kwargs: Any) -> dict[str, Any]:
        self._record("get_object_tagging", kwargs)
        return {"TagSet": []}

    def create_multipart_upload(self, **kwargs: Any) -> dict[str, Any]:
        self._record("create_multipart_upload", kwargs)
        return {"UploadId": "u"}

    def upload_part_copy(self, **kwargs: Any) -> dict[str, Any]:
        self._record("upload_part_copy", kwargs)
        return {"CopyPartResult": {"ETag": "e"}}

    def complete_multipart_upload(self, **kwargs: Any) -> dict[str, Any]:
        self._record("complete_multipart_upload", kwargs)
        return {}

    def abort_multipart_upload(self, **kwargs: Any) -> dict[str, Any]:
        self._record("abort_multipart_upload", kwargs)
        return {}


def helper_with(client: RecordingClient) -> S3ApHelper:
    helper = S3ApHelper.__new__(S3ApHelper)
    helper._access_point = "dst"
    helper._s3_client = client
    return helper


@given(size=st.integers(1, 200 * 1024**3), part=st.integers(MIN_COPY_PART_BYTES, 5 * 1024**3))
def test_plan_covers_the_object_exactly_once(size: int, part: int) -> None:
    if -(-size // part) > MAX_COPY_PARTS:
        with pytest.raises(ValueError):
            plan_copy_parts(size, part)
        return
    ranges = plan_copy_parts(size, part)
    assert ranges[0][0] == 0 and ranges[-1][1] == size - 1
    assert all(b[0] == a[1] + 1 for a, b in zip(ranges, ranges[1:]))
    assert all(last - first + 1 == part for first, last in ranges[:-1])


def test_plan_rejects_a_part_size_outside_the_s3_bounds() -> None:
    with pytest.raises(ValueError):
        plan_copy_parts(10 * 1024**3, MIN_COPY_PART_BYTES - 1)
    with pytest.raises(ValueError):
        plan_copy_parts(0)


def test_up_to_five_gib_is_one_copy_object() -> None:
    client = RecordingClient()
    result = helper_with(client).copy_server_side("src", "a", "dst", "b", size=COPY_OBJECT_MAX_BYTES)
    assert result["api"] == "CopyObject" and [n for n, _ in client.calls] == ["copy_object"]


def test_a_request_error_in_copy_object_keeps_the_s3_code() -> None:
    with pytest.raises(S3ApHelperError) as caught:
        helper_with(RecordingClient(fail_on="copy_object")).copy_server_side("src", "a", "dst", "b", size=1)
    assert caught.value.error_code == "InternalError"


def test_the_upload_is_aborted_when_complete_fails() -> None:
    client = RecordingClient(fail_on="complete_multipart_upload")
    with pytest.raises(S3ApHelperError):
        helper_with(client).copy_server_side("src", "a", "dst", "b", size=COPY_OBJECT_MAX_BYTES + 1)
    assert client.calls[-1][0] == "abort_multipart_upload"


def test_no_part_is_copied_when_the_reserve_is_already_gone() -> None:
    client = RecordingClient()
    with pytest.raises(S3ApHelperError) as caught:
        helper_with(client).copy_server_side(
            "src", "a", "dst", "b", size=COPY_OBJECT_MAX_BYTES + 1, remaining_seconds=lambda: 30.0, safety_seconds=60.0
        )
    assert caught.value.error_code == "TimeBudgetExceeded"
    assert "upload_part_copy" not in [n for n, _ in client.calls]


class ListingClient:
    """Answers list_objects_v2 with canned pages and records what it was asked."""

    def __init__(self, pages: list[dict[str, Any]], error: str | None = None) -> None:
        self.pages = list(pages)
        self.requests: list[dict[str, Any]] = []
        self.error = error

    def list_objects_v2(self, **kwargs: Any) -> dict[str, Any]:
        self.requests.append(kwargs)
        if self.error:
            raise ClientError({"Error": {"Code": self.error, "Message": "x"}}, "ListObjectsV2")
        return self.pages.pop(0)


def _listing_helper(client: ListingClient) -> S3ApHelper:
    helper = S3ApHelper.__new__(S3ApHelper)
    helper._access_point = "bucket"
    helper._s3_client = client
    return helper


def test_list_page_asks_for_one_page_with_a_delimiter_and_returns_the_token() -> None:
    import datetime

    when = datetime.datetime(2026, 12, 1, tzinfo=datetime.timezone.utc)
    client = ListingClient(
        [
            {
                "Contents": [{"Key": "exports/a.txt", "Size": 3, "LastModified": when, "StorageClass": "GLACIER"}],
                "CommonPrefixes": [{"Prefix": "exports/sub/"}],
                "IsTruncated": True,
                "NextContinuationToken": "tok",
            }
        ]
    )
    page = _listing_helper(client).list_page("exports/", max_keys=50, continuation_token="prev")
    assert client.requests == [
        {"Bucket": "bucket", "MaxKeys": 50, "Delimiter": "/", "Prefix": "exports/", "ContinuationToken": "prev"}
    ]
    assert page["prefixes"] == ["exports/sub/"]
    assert page["next_token"] == "tok"
    assert page["objects"] == [
        {"Key": "exports/a.txt", "Size": 3, "LastModified": when.isoformat(), "StorageClass": "GLACIER"}
    ]


def test_list_page_has_no_token_on_the_last_page_and_defaults_the_class() -> None:
    client = ListingClient([{"Contents": [{"Key": "k", "Size": 1, "LastModified": "t"}], "IsTruncated": False}])
    page = _listing_helper(client).list_page()
    assert page["next_token"] is None
    assert page["objects"][0]["StorageClass"] == "STANDARD"
    assert "Prefix" not in client.requests[0]


def test_list_page_wraps_a_failure_with_its_code() -> None:
    with pytest.raises(S3ApHelperError) as raised:
        _listing_helper(ListingClient([], error="AccessDenied")).list_page("x/")
    assert raised.value.error_code == "AccessDenied"
