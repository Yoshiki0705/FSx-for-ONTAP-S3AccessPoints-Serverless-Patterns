"""Limits the definitions must stay inside, and wiring that nothing else checks.

* a state's timeout is longer than the timeout of the Lambda function it calls (otherwise Step
  Functions retries a call that is still running)
* the number of events one restore wait can add to an execution history stays under the Step Functions
  limit, computed from the definition
* the ONTAP REST function hands the CA certificate path to the client
* the script that puts file attributes back says what it needs and what it does not restore
* the CRC64NVME implementation in use is logged once
"""

from __future__ import annotations

import logging
import re

import pytest
from avd_support import load_handler
from test_definitions import ARCHIVE, INGEST, RESTORE, TEMPLATE, _states

from shared.archive_verify import checksums
from shared.archive_verify.plan import (
    EVENTS_PER_RESTORE_POLL,
    EXECUTION_HISTORY_LIMIT,
    check_restore_poll_budget,
)
from shared.archive_verify.reapply import reapply_script
from shared.exceptions import InvalidConfiguration

restore = load_handler("restore")
ontap_rest = load_handler("ontap_rest")

# ---- state timeout > function timeout ---------------------------------------------------------------

# States whose timeout is shorter than the function's. Each one is a call that only reads, or only writes a
# ledger item with a conditional update, so a second concurrent call cannot delete or copy anything. A new
# entry needs the same reason; the delete function never belongs here.
SHORTER_THAN_FUNCTION = {
    ("archive", "Plan"): "read-only listing of the ledger; a retry reads again",
    ("archive", "FetchAttributes"): "read-only ONTAP REST call",
    **{
        ("ingest", name): "conditional ledger writes and reads; the copy itself is an S3 SDK call"
        for name in (
            "Select",
            "Prepare",
            "RecheckPrepare",
            "CheckRestore",
            "ItemTimedOut",
            "RecordInBucket",
            "Finalize",
            "ItemFailed",
            "Summarize",
            "SummarizeRejected",
            "SummarizeApprovalRefused",
            "SummarizeFailed",
        )
    },
}


def _function_timeout(resource_name: str) -> int:
    properties = TEMPLATE["Resources"][resource_name]["Properties"]
    return properties.get("Timeout", TEMPLATE["Globals"]["Function"]["Timeout"])


def _lambda_tasks():
    for label, definition in (("archive", ARCHIVE), ("restore", RESTORE), ("ingest", INGEST)):
        for name, state in _states(definition):
            if state.get("Type") != "Task":
                continue
            target = state.get("Resource", "")
            if "lambda:invoke" in target:
                target = state["Parameters"]["FunctionName"]
            match = re.match(r"\$\{(\w+)FunctionArn\}", target)
            if match and isinstance(state.get("TimeoutSeconds"), int):
                # The template names the ONTAP function OntapRestFunction; the definitions say OntapFunctionArn.
                resource = {"Ontap": "OntapRest"}.get(match.group(1), match.group(1))
                yield label, name, f"{resource}Function", state["TimeoutSeconds"]


@pytest.mark.parametrize("label,name,function,timeout", list(_lambda_tasks()))
def test_a_state_waits_longer_than_the_function_it_calls_can_run(label, name, function, timeout):
    if (label, name) in SHORTER_THAN_FUNCTION:
        pytest.skip(SHORTER_THAN_FUNCTION[(label, name)])
    assert timeout > _function_timeout(function), (
        f"{label}.{name}: {timeout}s state timeout, {_function_timeout(function)}s function timeout. "
        "A state that gives up first makes Step Functions call the function again while the first call runs."
    )


def test_the_delete_state_is_not_in_the_list_of_exceptions():
    assert not [k for k in SHORTER_THAN_FUNCTION if "Delete" in k[1]]
    states = ARCHIVE["States"]["DeleteFiles"]["ItemProcessor"]["States"]
    assert states["DeleteOne"]["TimeoutSeconds"] > _function_timeout("DeleteFunction")


def test_the_delete_state_retries_an_unavailable_check_for_longer_than_a_throttle_lasts():
    retry = ARCHIVE["States"]["DeleteFiles"]["ItemProcessor"]["States"]["DeleteOne"]["Retry"]
    unavailable = next(r for r in retry if "ApprovalCheckUnavailable" in r["ErrorEquals"])
    total = sum(
        unavailable["IntervalSeconds"] * unavailable["BackoffRate"] ** i for i in range(unavailable["MaxAttempts"])
    )
    assert total >= 120


# ---- history events of one restore wait --------------------------------------------------------------

# Events one pass of a state adds to an execution history, from the event types in the Step Functions API
# reference (HistoryEvent): Wait and Choice 2 (entered, exited), Pass 2, a Task 5 (entered, scheduled,
# started, succeeded, exited). Counted from those types; not read from a real execution history.
EVENTS = {"Wait": 2, "Choice": 2, "Pass": 2, "Task": 5}


def _poll_loop(states: dict) -> list[str]:
    """Names of the states a restore wait goes through, from WaitRestore back to WaitRestore."""
    loop, name = [], "WaitRestore"
    while True:
        loop.append(name)
        state = states[name]
        if name == "RestoreStateChoice":
            name = state["Default"]
        else:
            name = state["Next"]
        if name == "WaitRestore":
            return loop


@pytest.mark.parametrize(
    "states",
    [
        RESTORE["States"]["RestoreFiles"]["ItemProcessor"]["States"],
        INGEST["States"]["IngestFiles"]["ItemProcessor"]["States"],
    ],
    ids=["restore", "ingest"],
)
def test_the_event_count_per_poll_matches_the_loop_in_the_definition(states):
    loop = _poll_loop(states)
    assert loop == ["WaitRestore", "HeadRestore", "CheckRestore", "RestoreStateChoice"]
    assert sum(EVENTS[states[n]["Type"]] for n in loop) == EVENTS_PER_RESTORE_POLL == 14


@pytest.mark.parametrize(
    "hours,minutes,ok",
    [
        (72, 30, True),  # the defaults
        (72, 4, True),
        (72, 3, False),
        (72, 1, False),
        (24, 2, True),
        (24, 1, False),
        (48, 3, True),
        (48, 2, False),
        (168, 8, True),
        (168, 7, False),
    ],
)
def test_a_poll_interval_that_would_overrun_the_execution_history_is_refused(hours, minutes, ok):
    if ok:
        check_restore_poll_budget(hours, minutes)
    else:
        with pytest.raises(InvalidConfiguration, match="RestorePollMinutes"):
            check_restore_poll_budget(hours, minutes)


def test_the_budget_leaves_a_fifth_of_the_history_free():
    attempts = 72 * 60 // 4
    assert attempts * EVENTS_PER_RESTORE_POLL <= 0.8 * EXECUTION_HISTORY_LIMIT


def test_the_restore_selection_refuses_a_poll_interval_that_would_overrun(aws, monkeypatch, lambda_context):
    monkeypatch.setenv("RESTORE_POLL_MINUTES", "1")
    monkeypatch.setenv("RESTORE_MAX_WAIT_HOURS", "72")
    with pytest.raises(InvalidConfiguration):
        restore.handler(
            {"action": "select", "input": {"runId": "r1", "prefix": "x/"}, "executionName": "e"}, lambda_context
        )


def test_the_ingest_selection_refuses_it_too(aws, monkeypatch):
    from shared.archive_verify.runtime import RuntimeConfig

    monkeypatch.setenv("RESTORE_POLL_MINUTES", "1")
    monkeypatch.setenv("RESTORE_MAX_WAIT_HOURS", "72")
    monkeypatch.setenv("INGEST_SOURCE_BUCKET", "src")
    ingest = load_handler("ingest")
    with pytest.raises(InvalidConfiguration):
        ingest.select(RuntimeConfig.from_env(), {"input": {"runId": "r1", "sourceBucket": "src", "prefix": "a/"}})


# ---- the ONTAP REST function and the CA certificate -----------------------------------------------------


def test_the_ontap_client_gets_the_ca_certificate_path(monkeypatch):
    seen = {}

    class Config:
        def __init__(self, **kwargs):
            seen.update(kwargs)

    monkeypatch.setattr(ontap_rest, "OntapClientConfig", Config)
    monkeypatch.setattr(ontap_rest, "OntapClient", lambda config: config)
    monkeypatch.setenv("ONTAP_MANAGEMENT_IP", "192.0.2.10")
    monkeypatch.setenv("ONTAP_SECRET_ARN", "arn:aws:secretsmanager:ap-northeast-1:123456789012:secret:x")
    monkeypatch.setenv("ONTAP_VERIFY_SSL", "true")
    monkeypatch.setenv("ONTAP_CA_CERT_PATH", "/opt/ca/bundle.pem")
    ontap_rest._client()
    assert seen["verify_ssl"] is True and seen["ca_cert_path"] == "/opt/ca/bundle.pem"


def test_no_certificate_path_means_none_not_an_empty_string(monkeypatch):
    seen = {}

    class Config:
        def __init__(self, **kwargs):
            seen.update(kwargs)

    monkeypatch.setattr(ontap_rest, "OntapClientConfig", Config)
    monkeypatch.setattr(ontap_rest, "OntapClient", lambda config: config)
    monkeypatch.setenv("ONTAP_MANAGEMENT_IP", "192.0.2.10")
    monkeypatch.setenv("ONTAP_SECRET_ARN", "arn:aws:secretsmanager:ap-northeast-1:123456789012:secret:x")
    monkeypatch.delenv("ONTAP_CA_CERT_PATH", raising=False)
    ontap_rest._client()
    assert seen["ca_cert_path"] is None


# ---- the attribute script --------------------------------------------------------------------------


def test_the_reapply_script_says_what_it_needs_and_what_it_does_not_restore():
    script = reapply_script(
        "r1", [{"key": "a.txt", "attrs": {"uid": 1, "gid": 2, "mode": "644", "mtime": "2020-01-01T00:00:00+00:00"}}]
    )
    header = script.split("set -eu")[0]
    assert "superuser" in header and "root" in header
    assert "ACL" in header and "not restored" in header
    assert "MOUNT_ROOT" in header and "JunctionPath" in header
    assert "chown 1:2 --" in script and "chmod 644 --" in script  # the commands are what they were


# ---- the checksum backend is visible -----------------------------------------------------------------


def test_the_crc_backend_is_logged_once(caplog, monkeypatch):
    monkeypatch.setattr(checksums, "_BACKEND_LOGGED", False)
    with caplog.at_level(logging.INFO, logger=checksums.logger.name):
        checksums.hash_stream([b"a"])
        checksums.hash_stream([b"b"])
    lines = [r.getMessage() for r in caplog.records if "crc64nvme backend" in r.getMessage()]
    assert len(lines) == 1
    assert lines[0].startswith("crc64nvme backend: awscrt") == checksums.using_awscrt()
    assert checksums.using_awscrt() or "slow" in lines[0]


def _template_refuses(hours: int, minutes: int) -> bool:
    """Evaluate the RestorePollMinutes Rules of template.yaml for one pair, the way CloudFormation does."""
    params = {"RestorePollMinutes": str(minutes), "RestoreMaxWaitHours": str(hours)}
    refused = False
    for name, rule in TEMPLATE["Rules"].items():
        if not name.startswith("RestorePollMinutes"):
            continue
        applies = rule["RuleCondition"]["Equals"]
        if params[applies[0]["Ref"]] != applies[1]:
            continue
        (assertion,) = rule["Assertions"]
        contains = assertion["Assert"]["Not"][0]["Fn::Contains"]
        refused = refused or params[contains[1]["Ref"]] in contains[0]
    return refused


def test_the_template_refuses_the_same_pairs_as_the_restore_selection():
    for minutes in range(1, 721):
        for hours in range(1, 169):
            try:
                check_restore_poll_budget(hours, minutes)
                expected = False
            except InvalidConfiguration:
                expected = True
            assert _template_refuses(hours, minutes) is expected, (hours, minutes)
