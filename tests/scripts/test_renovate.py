"""renovate.json5, held to the pins it promises to move and the ones it promises to leave alone.

The config is parsed as Renovate parses it, and each custom manager's patterns are run over the
files Renovate would give it. So a pin that changes shape, or a manager that stops matching, fails
here rather than on the first weekly run that opens no pull request. The rules are judged by what
they select, not by how they are written.
"""

from __future__ import annotations

import re
import subprocess
from functools import cache
from typing import Any

import json5
import yaml

import check
from support.paths import REPO

FROZEN_REV = re.compile(r"^\s*rev:\s*[a-f0-9]{40}\s+#\s*frozen:\s*\S+$")
"""The one SHA form Renovate's pre-commit manager reads, from `lib/modules/manager/pre-commit/extract.ts`."""


@cache
def config() -> dict[str, Any]:
    return json5.loads((REPO / "renovate.json5").read_text(encoding="utf-8"))


def python_pattern(pattern: str) -> re.Pattern[str]:
    """A Renovate pattern as Python reads it: JavaScript names a group `(?<name>`, Python `(?P<name>`."""
    return re.compile(re.sub(r"\(\?<(?=[A-Za-z])", "(?P<", pattern))


def extracted(description: str) -> list[dict[str, str]]:
    """What the custom manager with this description finds, one dict per match, in every file it reads."""
    (manager,) = (m for m in config()["customManagers"] if m["description"] == description)
    tracked = subprocess.run(["git", "ls-files"], cwd=REPO, capture_output=True, text=True, check=True).stdout
    paths = [p for p in tracked.splitlines() for f in manager["managerFilePatterns"] if re.search(f.strip("/"), p)]
    found = []
    for path in paths:
        text = (REPO / path).read_text(encoding="utf-8")
        for pattern in manager["matchStrings"]:
            found += [match.groupdict() for match in python_pattern(pattern).finditer(text)]
    return found


def rules_for(**dependency: str) -> list[dict[str, Any]]:
    """The package rules that select a dependency with these fields (manager, datasource, packageName)."""
    keys = {"manager": "matchManagers", "datasource": "matchDatasources", "packageName": "matchPackageNames"}
    return [
        rule
        for rule in config()["packageRules"]
        if all(dependency.get(field) in rule[key] for field, key in keys.items() if key in rule)
        and not rule.get("matchUpdateTypes")
    ]


def group_of(**dependency: str) -> str:
    """The group a dependency lands in: the last matching rule that names one, as Renovate applies them."""
    return [rule["groupName"] for rule in rules_for(**dependency) if "groupName" in rule][-1]


def test_the_custom_manager_reads_the_one_home_of_the_uv_version() -> None:
    assert [found["currentValue"] for found in extracted("required-version in pyproject.toml")] == [check.uv_version()]


def test_the_uv_a_job_hands_the_setup_action_is_not_a_second_uv_pin() -> None:
    """The github-actions manager reads `${{ inputs.uv-version }}` in the setup action, which no release matches."""
    action = REPO / ".github" / "actions" / "setup" / "action.yml"
    steps = yaml.safe_load(action.read_text(encoding="utf-8"))["runs"]["steps"]
    [step] = [step for step in steps if step["uses"].startswith("astral-sh/setup-uv@")]
    assert step["with"]["version"] == "${{ inputs.uv-version }}"
    read = rules_for(manager="github-actions", datasource="github-releases", packageName="astral-sh/uv")
    assert any(rule.get("enabled") is False for rule in read)
    pin = rules_for(manager="custom.regex", datasource="github-releases", packageName="astral-sh/uv")
    assert not any(rule.get("enabled") is False for rule in pin)


def test_the_weekly_refresh_solves_both_lock_files_in_one_pull_request() -> None:
    """The pep621 manager solves uv.lock and the npm manager refreshes package-lock.json, and no rule turns one off."""
    assert ":maintainLockFilesWeekly" in config()["extends"]
    refresh = [rule for rule in config()["packageRules"] if rule.get("matchUpdateTypes") == ["lockFileMaintenance"]]
    assert [rule.get("groupName") for rule in refresh] == ["lock files"]
    assert not any(rule.get("enabled") is False for rule in refresh)


def test_a_python_bump_keeps_its_floor_and_moves_the_lock() -> None:
    assert [rule["rangeStrategy"] for rule in rules_for(manager="pep621") if "rangeStrategy" in rule] == [
        "update-lockfile"
    ]


def test_the_node_release_moves_inside_its_line_with_the_node_packages() -> None:
    """`.node-version` is the one home of the Node CI installs, and a new line moves by hand with `engines`."""
    assert group_of(manager="nodenv", datasource="node-version", packageName="node") == "node"
    held = [
        rule
        for rule in config()["packageRules"]
        if rule.get("matchManagers") == ["nodenv"] and rule.get("matchUpdateTypes") == ["major"]
    ]
    assert [rule.get("enabled") for rule in held] == [False]


def test_the_floor_python_never_moves_without_a_person() -> None:
    """Renovate's pyenv manager reads `.python-version`, and the newest Python is not the floor."""
    assert (REPO / ".python-version").read_text(encoding="utf-8").strip() == check.FLOOR
    assert any(rule.get("enabled") is False for rule in rules_for(manager="pyenv"))


def test_every_dependency_bump_is_a_build_commit_that_cuts_no_release() -> None:
    assert (config()["semanticCommitType"], config()["semanticCommitScope"]) == ("build", "deps")
    assert ":semanticPrefixFixDepsChoreOthers" in config()["ignorePresets"]


def test_renovate_moves_the_playwright_client_in_a_pull_request_of_its_own() -> None:
    assert group_of(manager="pep621", datasource="pypi", packageName="playwright") == "playwright"


def test_the_ffmpeg_pin_is_read_and_waits_for_a_person() -> None:
    assert [found["currentValue"] for found in extracted("FFMPEG_VERSION in the ffmpeg fetch")] == [check.ffmpeg_pin()]
    rules = rules_for(manager="custom.regex", datasource="github-tags", packageName="FFmpeg/FFmpeg")
    assert any(rule.get("dependencyDashboardApproval") for rule in rules)


def test_every_fetched_hook_is_pinned_in_the_form_renovate_moves() -> None:
    hooks = yaml.safe_load((REPO / ".pre-commit-config.yaml").read_text(encoding="utf-8"))
    fetched = [repo for repo in hooks["repos"] if "rev" in repo]
    assert fetched and config()["pre-commit"]["enabled"] is True
    lines = (REPO / ".pre-commit-config.yaml").read_text(encoding="utf-8").splitlines()
    revs = [line for line in lines if line.lstrip().startswith("rev:")]
    assert len(revs) == len(fetched)
    assert all(FROZEN_REV.match(line) for line in revs), revs


def test_release_please_never_moves_apart_from_its_action() -> None:
    """scripts/next_version.mjs runs release-please's own code, so it moves by hand with the action that bundles it."""
    rules = rules_for(manager="npm", datasource="npm", packageName="release-please")
    assert any(rule.get("enabled") is False for rule in rules)


def test_nothing_merges_without_a_person() -> None:
    assert not config().get("automerge")
    assert not any(rule.get("automerge") for rule in config()["packageRules"])
