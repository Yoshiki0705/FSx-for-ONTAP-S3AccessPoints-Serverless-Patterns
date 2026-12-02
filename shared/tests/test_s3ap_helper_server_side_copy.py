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
