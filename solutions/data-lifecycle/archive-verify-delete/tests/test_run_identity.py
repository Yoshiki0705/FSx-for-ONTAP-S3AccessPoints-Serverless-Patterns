"""A run id names a run exactly once, and no run id can name another run's files.

The run id becomes part of S3 keys (``manifests/<runId>-approval-signed.json`` and others). It may
contain ``-`` and ``.``, so one run's manifest key could equal another run's signed-record key. The first
group of tests is that collision; the second is starting the same run id twice at once.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from avd_support import ARCHIVE, PATTERN_DIR, load_handler

from shared.archive_verify import ledger as L
from shared.archive_verify.plan import valid_run_id
from shared.archive_verify.runtime import RuntimeConfig
from shared.exceptions import InvalidInput

select = load_handler("select")
restore = load_handler("restore")
ingest = load_handler("ingest")

SRC = "ingest-source-bucket"
EXEC = "arn:aws:states:ap-northeast-1:123456789012:execution:stack-ingest:run1"
STARTER = "arn:aws:iam::123456789012:user/starter"


def _suffixes_in_code() -> set[str]:
    """Every ``-<name>`` that the pattern appends to a run id in a manifest key, read from the source."""
    found: set[str] = set()
    shared = Path(PATTERN_DIR, "..", "..", "..", "shared", "archive_verify").resolve()
    for path in [*PATTERN_DIR.glob("functions/*/handler.py"), *shared.glob("*.py")]:
        for line in path.read_text().splitlines():
            if "MANIFEST_PREFIX" in line or "manifests/" in line:
                found |= set(re.findall(r"\}(-[a-z]+(?:-[a-z]+)*)(?=\.json|\.sh|-\{|\"|')", line))
        found |= set(re.findall(r'SIGNED_SUFFIX = "(-[a-z-]+)\.json"', path.read_text()))
    for path in PATTERN_DIR.glob("statemachine/*.asl.json"):
        found |= set(re.findall(r"manifests/\{\}(-[a-z]+(?:-[a-z]+)*)", path.read_text()))
    return found


# ---- reserved names ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "run_id",
    [
        "r1-approval-signed",
        "r1-approval",
        "r1-items",
        "r1-selection",
        "r1-candidates",
        "r1-result",
        "r1-reapply",
        "r1-delete-results",
        "a-restore-x",
        "a-restore-results-x",
    ],
)
def test_a_run_id_that_ends_like_one_of_the_pattern_s_own_files_is_refused(run_id):
    with pytest.raises(InvalidInput, match="runId"):
        valid_run_id(run_id)


@pytest.mark.parametrize("run_id", ["r1", "2026-12-archive", "nightly.2026-12-08", "approval", "items-2026", "restore"])
def test_ordinary_run_ids_are_accepted(run_id):
    assert valid_run_id(run_id) == run_id


def test_the_collision_that_motivated_the_rule_cannot_be_constructed():
    from shared.archive_verify.approval_sign import signed_key

    victim = signed_key("r1")  # manifests/r1-approval-signed.json
    with pytest.raises(InvalidInput):
        valid_run_id("r1-approval-signed")  # its own manifest would be written to ``victim``
    assert victim == "manifests/r1-approval-signed.json"


def test_every_suffix_the_code_appends_to_a_run_id_is_reserved():
    """A suffix added to the code later must be added to the refusal list, or this fails."""
    in_code = _suffixes_in_code()
    assert {"-items", "-result", "-approval", "-approval-signed", "-restore"} <= in_code, in_code
    unreserved = []
    for suffix in sorted(in_code):
        refused = False
        for candidate in ("x" + suffix, "x" + suffix + "-y"):  # an ending, or a fragment inside the id
            try:
                valid_run_id(candidate)
            except InvalidInput:
                refused = True
        if not refused:
            unreserved.append(suffix)
    assert not unreserved, f"suffixes appended to a run id but not refused in one: {unreserved}"


def test_the_archive_plan_refuses_a_reserved_run_id(aws, lambda_context):
    with pytest.raises(InvalidInput):
        select.handler(
            {"action": "plan", "input": {"olderThanDays": 0, "runId": "r1-approval-signed"}, "executionName": "e"},
            lambda_context,
        )


def test_the_restore_refuses_a_reserved_run_id_and_a_reserved_restore_run_id(aws, lambda_context):
    with pytest.raises(InvalidInput):
        restore.handler(
            {"action": "select", "input": {"runId": "r1-items", "prefix": "x/"}, "executionName": "e"}, lambda_context
        )
    with pytest.raises(InvalidInput):
        restore.handler(
            {
                "action": "select",
                "input": {"runId": "r1", "prefix": "x/", "restoreRunId": "x-items"},
                "executionName": "e",
            },
            lambda_context,
        )


def test_the_ingest_refuses_a_reserved_run_id(aws, monkeypatch):
    monkeypatch.setenv("INGEST_SOURCE_BUCKET", SRC)
    from shared.archive_verify.ingest import validate_ingest_input

    with pytest.raises(InvalidInput):
        validate_ingest_input(
            {"runId": "r1-result", "sourceBucket": SRC, "prefix": "in/", "requestedBy": STARTER},
            allowed_bucket=SRC,
            archive_bucket=ARCHIVE,
            require_separate_approver=True,
        )


# ---- one start per run id ------------------------------------------------------------------------


def _plan(lambda_context, execution="exec-1", **event):
    return select.handler(
        {"action": "plan", "input": {"olderThanDays": 0, "runId": "same-run", **event}, "executionName": execution},
        lambda_context,
    )


def test_a_second_execution_with_the_same_run_id_is_refused_before_any_item_exists(aws, ledger, lambda_context):
    """The check used to read the ledger, which stays empty until the listing ends. Two starts inside that
    window both passed."""
    _plan(lambda_context, execution="exec-A")
    assert ledger.has_items("same-run") is False  # nothing recorded yet, as in the window
    with pytest.raises(InvalidInput, match="already used"):
        _plan(lambda_context, execution="exec-B")


def test_a_retry_of_the_plan_task_by_the_same_execution_is_not_refused(aws, lambda_context):
    """Step Functions retries the task on a Lambda error; the retry is the same execution."""
    _plan(lambda_context, execution="exec-A")
    assert _plan(lambda_context, execution="exec-A")["runId"] == "same-run"


def test_resume_does_not_claim_a_new_marker(aws, ledger, lambda_context):
    ledger.put("same-run", "docs/a.txt", L.VERIFIED, size=1, etag="e")
    assert _plan(lambda_context, execution="exec-R", resume=True)["resume"] is True


def test_the_marker_is_not_a_ledger_item_of_any_run(aws, ledger, lambda_context):
    _plan(lambda_context, execution="exec-A")
    assert ledger.query_run("same-run") == []
    assert ledger.get("#RUN#same-run", "marker")["status"] == "RUN"


def test_claim_run_is_atomic_for_two_owners(aws, ledger):
    assert ledger.claim_run("r", "owner-1") == "new"
    assert ledger.claim_run("r", "owner-2") == "taken"
    assert ledger.claim_run("r", "owner-1") == "same"
    assert ledger.claim_run("r", "") == "taken"  # no owner given: never matches


def test_the_ingest_selection_claims_the_run_id_too(aws, ledger, monkeypatch):
    monkeypatch.setenv("INGEST_SOURCE_BUCKET", SRC)
    aws.create_bucket(Bucket=SRC, CreateBucketConfiguration={"LocationConstraint": "ap-northeast-1"})
    aws.put_object(Bucket=SRC, Key="in/a.txt", Body=b"abc")
    cfg = RuntimeConfig.from_env()
    inp = {"runId": "same-run", "sourceBucket": SRC, "prefix": "in/", "requestedBy": STARTER}
    ingest.select(cfg, {"input": inp, "executionArn": EXEC + "-A"})
    with pytest.raises(InvalidInput):
        ingest.select(cfg, {"input": inp, "executionArn": EXEC + "-B"})


def test_a_recorded_item_is_not_taken_back_to_recorded_by_a_late_second_run(aws, ledger):
    """Defence in depth for the same window: ``RECORDED`` must not replace an item that moved on."""
    ledger.put("r", "k", L.APPROVED, size=1, etag="e")
    assert (
        ledger.put("r", "k", L.RECORDED, only_over=(L.SELECTED, L.RECORDED, L.FAILED, L.CHANGED, L.MISMATCH)) is False
    )
    assert ledger.get("r", "k")["status"] == L.APPROVED
    assert ledger.put("r", "new", L.RECORDED, only_over=(L.SELECTED, L.RECORDED)) is True


def test_claim_run_does_not_need_get_item_to_tell_who_holds_the_run(aws, ledger, monkeypatch):
    """The function that plans a run has PutItem and Query on the table but not GetItem."""
    import botocore.client

    ledger.claim_run("r", "owner-1")
    real = botocore.client.BaseClient._make_api_call
    seen = []

    def watch(self, operation_name, kwargs):
        seen.append(operation_name)
        return real(self, operation_name, kwargs)

    monkeypatch.setattr(botocore.client.BaseClient, "_make_api_call", watch)
    assert ledger.claim_run("r", "owner-1") == "same"
    assert ledger.claim_run("r", "owner-2") == "taken"
    assert "GetItem" not in seen
