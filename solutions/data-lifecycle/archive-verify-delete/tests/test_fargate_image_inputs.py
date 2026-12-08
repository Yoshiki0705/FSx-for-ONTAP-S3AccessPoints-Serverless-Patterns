"""What goes into the Fargate image is pinned.

The task hashes files above the Lambda threshold and writes the digests the delete step relies on. An
image built from a floating tag and unpinned dependencies is a different program on a different day.
"""

from __future__ import annotations

import re

from avd_support import PATTERN_DIR

FARGATE = PATTERN_DIR / "fargate"
DOCKERFILE = (FARGATE / "Dockerfile").read_text()
REQUIREMENTS = (FARGATE / "requirements.txt").read_text()


def test_the_base_image_is_pinned_by_digest():
    froms = [line for line in DOCKERFILE.splitlines() if line.startswith("FROM ")]
    assert len(froms) == 1
    assert re.fullmatch(r"FROM \S+@sha256:[0-9a-f]{64}", froms[0]), froms[0]


def test_dependencies_are_installed_only_when_their_hashes_match():
    install = next(line for line in DOCKERFILE.splitlines() if "pip install" in line)
    assert "--require-hashes" in install and "--no-deps" in install


def _requirements() -> dict[str, list[str]]:
    """name == version -> the hashes listed for it."""
    entries: dict[str, list[str]] = {}
    current = None
    for line in REQUIREMENTS.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        pin = re.match(r"^([A-Za-z0-9_.-]+==[^\s\\]+)", line)
        if pin:
            current = pin.group(1)
            entries[current] = []
        elif current and (h := re.search(r"--hash=sha256:([0-9a-f]{64})", line)):
            entries[current].append(h.group(1))
    return entries


def test_every_requirement_is_an_exact_pin_with_at_least_one_hash():
    entries = _requirements()
    assert entries
    assert all(hashes for hashes in entries.values()), [n for n, h in entries.items() if not h]


def test_the_three_direct_dependencies_and_what_boto3_needs_are_all_listed():
    names = {pin.split("==")[0].lower() for pin in _requirements()}
    assert {"boto3", "botocore", "s3transfer", "jmespath", "python-dateutil", "six", "urllib3", "awscrt"} <= names


def test_awscrt_is_the_same_version_in_the_image_and_in_the_lambda_functions():
    image = next(p.split("==")[1] for p in _requirements() if p.startswith("awscrt=="))
    for function in ("record", "ingest"):
        text = (PATTERN_DIR / "functions" / function / "requirements.txt").read_text()
        assert f"awscrt=={image}" in text, function
