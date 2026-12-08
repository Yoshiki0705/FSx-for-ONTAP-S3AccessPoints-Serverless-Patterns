"""README, the samconfig example and the template stay in step on parameters.

``template.yaml`` carries tags such as ``!Ref``, so it is read with regular expressions rather than a YAML
parser. A parameter added to the template without a row in each README, or a value in the example that SAM
CLI cannot parse, fails here.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README_FILES = ("README.md", "README.en.md")


def _parameters() -> dict[str, bool]:
    """name -> has a Default, read from the Parameters block of template.yaml."""
    text = (ROOT / "template.yaml").read_text()
    block = text[text.index("\nParameters:\n") : text.index("\nConditions:")]
    out: dict[str, bool] = {}
    name = None
    for line in block.splitlines():
        m = re.match(r"^  ([A-Za-z0-9]+):\s*$", line)
        if m:
            name = m.group(1)
            out[name] = False
        elif name and re.match(r"^    Default:", line):
            out[name] = True
    return out


def test_the_template_parameters_were_found():
    assert len(_parameters()) >= 30


def test_every_parameter_has_a_row_in_each_readme_table():
    for readme in README_FILES:
        text = (ROOT / readme).read_text()
        missing = [p for p in _parameters() if f"| `{p}` |" not in text]
        assert not missing, f"{readme}: parameters without a table row: {missing}"


def test_required_parameters_are_in_the_samconfig_example():
    example = (ROOT / "samconfig.toml.example").read_text()
    missing = [p for p, has_default in _parameters().items() if not has_default and f'"{p}=' not in example]
    assert not missing, f"required parameters missing from samconfig.toml.example: {missing}"


def test_samconfig_example_names_only_real_parameters():
    example = (ROOT / "samconfig.toml.example").read_text()
    names = set(re.findall(r'^\s*"([A-Za-z0-9]+)=', example, re.M))
    assert names <= set(_parameters()), f"unknown parameters in the example: {names - set(_parameters())}"


def test_an_empty_value_in_the_example_is_written_the_way_sam_cli_parses_it():
    """``"Name="`` is rejected by SAM CLI ("is not a valid format"); an empty value is ``"Name=\\"\\""``."""
    example = (ROOT / "samconfig.toml.example").read_text()
    bare = re.findall(r'^\s*"([A-Za-z0-9]+)=",', example, re.M)
    assert not bare, f'values SAM CLI rejects, write them as "Name=\\"\\"": {bare}'


def _exclude_patterns_block() -> str:
    text = (ROOT / "template.yaml").read_text()
    block = text[text.index("\n  ExcludePatterns:\n") + 1 :]
    return block[: block.index("\n  ExcludePrefixes:")]


def test_the_exclude_patterns_description_says_the_value_replaces_the_default():
    """A reader who passes one pattern would otherwise lose the protection of the whole default list."""
    assert "REPLACES" in _exclude_patterns_block()


def test_a_stack_value_replaces_the_default_list_and_an_input_only_adds(aws, lambda_context, monkeypatch):
    """What the description has to say, as the code does it. The stack parameter reaches the function as
    ``EXCLUDE_PATTERNS``: a value given for it is the whole list. The start input is added to that list."""
    from avd_support import load_handler

    select = load_handler("select")
    default = re.search(r'Default: "([^"]+)"', _exclude_patterns_block()).group(1)
    assert "*.vmdk" in default.split(",")

    def plan(**event):
        return select.handler(
            {"action": "plan", "input": {"olderThanDays": 0, **event}, "executionName": "e"}, lambda_context
        )["filters"]["excludePatterns"]

    monkeypatch.setenv("EXCLUDE_PATTERNS", default)
    assert "*.vmdk" in plan() and "*.parquet" in plan(excludePatterns=["*.parquet"])
    monkeypatch.setenv("EXCLUDE_PATTERNS", "*.parquet")  # the stack parameter given one value
    assert plan() == ["*.parquet"], "the default list is gone: the stack value replaced it"


def test_the_start_input_defaults_the_readme_table_states(aws, lambda_context):
    """README's start-input tables quote these values. Changing one means changing the table."""
    from avd_support import load_handler

    from shared.archive_verify import ingest as ingest_module
    from shared.archive_verify import plan as plan_module

    select = load_handler("select")
    out = select.handler({"action": "plan", "input": {"olderThanDays": 30}, "executionName": "e"}, lambda_context)
    assert (out["storageClass"], out["selection"], out["maxFiles"], out["dryRun"]) == (
        "DEEP_ARCHIVE",
        "MTIME",
        1000,
        True,
    )
    assert plan_module.MAX_FILES_CEILING == 100_000
    assert (ingest_module.DEFAULT_MAX_FILES, ingest_module.MAX_FILES_CEILING) == (100, 1000)
