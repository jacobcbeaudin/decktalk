"""Rehearse the version bump release-please makes, then prove every generated file survives it.

    uv run python scripts/rehearse_release.py    # bump a scratch copy of this checkout, regenerate, check

The release path runs for real only on release-please's own pull request, so a generator that cannot
write, or a file the bump makes stale that nothing regenerates, would surface on the release and
nowhere earlier. This script makes the same bump on every pull request instead. It copies the
checkout into a temporary directory, so the checkout itself is never touched and nothing is ever
committed or pushed. In the copy it writes the version release-please would propose next everywhere
release-please would write one and runs `uv lock --check`, because uv.lock records the version of
the package itself and the bump must leave it true. Then, in the copy's own environment, it runs
`scripts/check.py --group generated --write`, `scripts/check.py --group generated` and
`scripts/check.py --group wheel`, with `RELEASE_TAG` naming the tag release-please would cut, because
a candidate is spelled `0.6.0-rc1` in the tree and `0.6.0rc1` in the wheel's name and only a bumped
build shows whether every wheel check reads both. The release workflow runs the same row with the
same variable, so the rehearsal and the release build one wheel one way. It
fails when a file cannot take the version, when the bump makes the lock stale, when a generator cannot
write, when anything is still stale afterwards, or when the bumped wheel fails a wheel check.

The version comes from `node scripts/next_version.mjs`, which runs release-please's own code over
the history since the last release tag. When nothing releasable has landed it is the version one fix
would bring, so every pull request rehearses a real bump. Before any bump the version is held to the
rules of the candidate cycle, and the rehearsal refuses four things.

- A final version that no `Release-As` footer named, because a final release is a person's decision.
- A candidate with no number, such as `0.6.0-rc`, which a `prerelease-type` without one produces.
- A `Release-As` footer release-please never reads, because its commit touched only excluded paths.
- A version in the tree that release-please's rules would not give for the commits since the last
  release, because the release pull request and the rehearsal would then disagree.

On release-please's own pull request the tree already carries the version it proposes. The rehearsal
then checks that version against the same rules and bumps nothing, because the regenerate job in
ci.yml writes that branch for real.

The bump itself is `node scripts/next_version.mjs --bump`, which runs release-please's own updaters
over every file its config names, so a new extra file is rehearsed on the pull request that adds it.

The copy is a uv project of its own, so the variables that name this checkout's environment are
taken out of each command's environment, and every other variable, such as the Python uv builds on
and where it keeps its cache, is kept.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import check_wheel

ROOT = Path(__file__).resolve().parent.parent

IN_COPY = ("uv", "run", "--locked")
"""How a command runs in the copy: in the copy's own environment, which uv builds from the copy's uv.lock.

The package is installed there from the copy, so every generator and the wheel read the bumped
version. `--locked` refuses a lock the bump made stale rather than solving a new one.
"""

LOCK_CHECK = ("uv", "lock", "--check")
GENERATED = (*IN_COPY, "python", "scripts/check.py", "--group", "generated")
WHEEL = (*IN_COPY, "python", "scripts/check.py", "--group", "wheel")
NEXT_VERSION = ("node", "scripts/next_version.mjs")
RELEASED_PACKAGE = "."
"""The package whose wheel is built, which release-please-config.json names as the repository root."""

TAG_PREFIX = "v"
"""What release-please puts before the version in a tag, since the config leaves the component out."""

PRERELEASE_NUMBER = re.compile(r"\d")
"""A candidate's prerelease part carries a number, so the series counts rc1, rc2 rather than rc, rc.1."""


class Refused(Exception):
    """A file release-please would bump and this rehearsal cannot, which is itself a failed rehearsal."""


def next_versions(root: Path) -> dict[str, dict[str, Any]]:
    """What release-please would propose for each package, as scripts/next_version.mjs reports it."""
    found = subprocess.run(NEXT_VERSION, cwd=root, capture_output=True, text=True, check=False)
    if found.returncode != 0:
        raise Refused(f"the next version cannot be computed: {found.stderr.strip()}")
    sys.stderr.write(found.stderr)  # release-please's own warnings, which a green run still shows
    return json.loads(found.stdout)


def judged(path: str, report: dict[str, Any]) -> str | None:
    """The version to rehearse for one package, or None on release-please's own pull request.

    Raises Refused when the version breaks a rule of the candidate cycle.
    """
    for dropped in report["dropped"]:
        raise Refused(
            f"the Release-As: {dropped['version']} footer in {dropped['sha'][:7]} touches only excluded paths, "
            "so release-please never reads it. Put the footer on a commit that changes an included file."
        )
    unreleased = report["tree"] != report["released"]
    version = report["next"] if unreleased else report["rehearse"]
    if unreleased and version != report["tree"]:
        raise Refused(
            f"{path} carries {report['tree']}, and release-please's rules give {version} for the commits since "
            f"v{report['released']}, so the release pull request and this rehearsal disagree"
        )
    if "-" not in version and report["named"] != version:
        raise Refused(
            f"release-please would release {version} as a final version, and no Release-As footer named it. "
            "A final release is named by a person with a Release-As footer."
        )
    if "-" in version and not PRERELEASE_NUMBER.search(version.split("-", 1)[1]):
        raise Refused(f"{version} is a candidate with no number, so set a numbered prerelease-type such as rc1")
    return None if unreleased else version


def bump(tree: Path, reports: dict[str, dict[str, Any]]) -> dict[str, str]:
    """Make in `tree` every edit release-please makes for a release, and return each package's new version.

    The edits are made by release-please's own updaters, through `next_version.mjs --bump`, so the
    rehearsal makes the bump release-please makes rather than a model of it. A package on
    release-please's own pull request is judged and left as it is.
    """
    bumped: dict[str, str] = {}
    for name, report in reports.items():
        version = judged(name, report)
        if version is None:
            print(f"{name} carries the unreleased {report['tree']}, which the regenerate job writes")
            continue
        bumped[name] = version
    if bumped:
        done = subprocess.run(
            (*NEXT_VERSION, "--bump", str(tree), *bumped), cwd=ROOT, capture_output=True, text=True, check=False
        )
        if done.returncode != 0:
            raise Refused(done.stderr.strip())
        sys.stderr.write(done.stderr)
        print(done.stdout, end="")
    return bumped


def copy_checkout(source: Path, target: Path) -> None:
    """Every file git would see in `source`, committed or not, copied to `target` with nothing ignored."""
    listed = subprocess.run(
        ("git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"),
        cwd=source,
        capture_output=True,
        check=True,
    ).stdout.decode()
    for relative in filter(None, listed.split("\0")):
        origin = source / relative
        if not origin.exists():
            continue
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(origin, destination, follow_symlinks=False)


ACTIVATION = frozenset({"VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT"})
"""The variables that name the environment of this checkout, which a command in the copy must not read.

`uv run` sets the first for the script it starts, and a nested `uv run` that read it would warn that
it names another project. A person may set the second to keep the environment somewhere else, and
the copy's `uv run` would then install the bumped package into that one. PATH is kept, because the
copy's own `uv run` puts its environment first on it.
"""


def scrubbed(environ: dict[str, str], tag: str) -> dict[str, str]:
    """The environment a command in the copy runs with: `environ` without the activation, and the tag to judge."""
    return {key: value for key, value in environ.items() if key not in ACTIVATION} | {check_wheel.TAG: tag}


def run(command: tuple[str, ...], tree: Path, environ: dict[str, str]) -> None:
    """Run one command in the copy, and stop the rehearsal on the first one that fails."""
    print(f"\n$ {' '.join(command)}", flush=True)
    if subprocess.call(command, cwd=tree, env=environ) != 0:
        raise SystemExit(f"the rehearsal failed at: {' '.join(command)}")


REHEARSED = (LOCK_CHECK, (*GENERATED, "--write"), GENERATED, WHEEL)
"""Every command the rehearsal runs in the bumped copy, in order."""


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="decktalk-rehearsal-") as scratch:
        tree = Path(scratch)
        copy_checkout(ROOT, tree)
        print(f"rehearsing in a copy of {ROOT} at {tree}")
        try:
            versions = bump(tree, next_versions(ROOT))
        except Refused as refusal:
            raise SystemExit(f"the rehearsal refuses the release: {refusal}") from None
        if not versions:
            print("\nthe release pull request's version keeps the rules of the candidate cycle")
            return 0
        environ = scrubbed(dict(os.environ), f"{TAG_PREFIX}{versions[RELEASED_PACKAGE]}")
        for command in REHEARSED:
            run(command, tree, environ)
    print(
        f"\nthe release path is green at {', '.join(versions.values())}: every generator wrote, nothing is stale, "
        "and the wheel passed every wheel check"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
