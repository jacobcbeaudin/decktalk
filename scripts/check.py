"""Every check DeckTalk runs, in one table, spelled once.

    uv run python scripts/check.py                           # every group a pull request runs, in order
    uv run python scripts/check.py --fast                    # lint and unit alone, the two a change most often fails
    uv run python scripts/check.py --group browser           # one group, by name, repeatable and comma-separated
    uv run python scripts/check.py --list                    # the table, for a person
    uv run python scripts/check.py --group generated --write # every generator in the group, writing
    uv run python scripts/check.py --group e2e --prepare     # only what fetches the group's cached tools
    uv run python scripts/check.py --setup                   # once per clone: every preparation and the git hooks
    UV_PYTHON=3.13 uv run python scripts/check.py --group unit  # one group on another Python
    uv run python scripts/check.py --json --when pr          # the matrix, for a workflow
    python3 scripts/check.py --uv-version                    # the uv a workflow installs before any environment

`uv run` builds the project environment from uv.lock and runs this script in it, and every command a
row runs is found in that same environment, so uv.lock decides every Python tool and every package a
check sees. The floors row is the one exception: it runs in an environment of its own, solved at the
lowest versions without uv.lock. The script imports nothing outside the standard library, so a workflow reads the table
with the runner's own Python before uv is there.

`GROUPS` below is the only place any check is written down. A workflow reads this table at runtime and
names no command of its own, so a workflow cannot disagree with it. There is no switch that skips a
check and no way to mark one advisory, because a switch that exists becomes permanent. A run that
selects fewer groups than the full set prints the rows it did not run and why, so a short run is never
mistaken for a complete one.

`--write` turns a group's checks into the commands that fix them. Every `build_*.py --check` in the
group runs as `--write` instead, the commands that prepare the machine run as they are, and a
command that only judges is left out. The write commands are read from the same rows, so the one
command that regenerates what a release made stale cannot forget a generator the check remembers.

`--prepare` runs only the commands at the head of a row that fetch what the tools cache keeps. CI
runs it before it saves that cache, so a cache is only ever saved from a fetch that finished.

`--setup` is what a new clone runs once. It holds this machine's Node to the line `.node-version`
names, runs every row's preparation once and installs the git hooks, so the clone is ready for every
row and no second place spells a command this table owns.

The first run may download headless Chromium and ffmpeg through `decktalk install`, once per machine.
No check a pull request or a push gates on needs an ElevenLabs key. The `live` row is the one
exception: it buys one sentence from the real service, it runs only weekly or when a person starts
it, and without a key its one test skips. After `--setup`, a row needs the network only when it
names the `network` need, and the table prints that need beside the row.
"""

from __future__ import annotations

import argparse
import ast
import functools
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "pyproject.toml"

PYTHON = ("python",)
"""Every Python command runs on the interpreter of the environment the run is in, so uv.lock decides
what it imports."""

PYTEST = (*PYTHON, "-m", "pytest", "-q", "-rs")
"""How every suite is run. `-rs` prints the reason of every skip, so a skipped test is never silent in a log."""

PARALLEL = ("-n", "auto")
"""What a suite adds to run on every core, which pytest-xdist reads and the unit and scaffold rows pass.

The suites that drive a real tool on every pull request stay serial, because a build already records
its sections across the machine's cores, so two builds at once would only wait on each other. The
scaffold row is the exception: each of its tests builds and records a whole project, and run one
after another they outgrow the row's limit, so it spreads them across workers.
"""

MEASURE = ("--cov", "--cov-report=")
"""What a suite adds to measure itself, which is the data file and no report of its own."""

REPORTS = ROOT / "tests" / "out" / "junit"
"""Where every measuring suite writes the JUnit report of what it ran, one file named after the group.

Coverage data says which lines a suite reached, and a suite whose every test skipped still reaches
the lines its imports run, so the data alone would call such a suite reporting. The report says
how many tests ran and how many skipped, which is what `check_coverage.py` needs to call it silent.
"""


@dataclass(frozen=True)
class Run:
    """One command a row runs as it is written, such as a script or a tool."""

    argv: tuple[str, ...]

    @property
    def shown(self) -> str:
        """The command as a person reads it in a log or in the table."""
        return shell(self.argv)


@dataclass(frozen=True)
class Suite:
    """One run of pytest: the suite a marker selects, or the suite that needs no tool when `marker` is None.

    `measured` names the group whose coverage the suite writes and whose report of what it ran it
    leaves for `check_coverage.py`, or is None for a suite the coverage floor does not read.
    """

    marker: str | None = None
    parallel: bool = False
    measured: str | None = None

    @property
    def argv(self) -> tuple[str, ...]:
        selection = ("-m", self.marker) if self.marker else ()
        spread = PARALLEL if self.parallel else ()
        measure = (*MEASURE, f"--junitxml={REPORTS / f'{self.measured}.xml'}") if self.measured else ()
        return (*PYTEST, *spread, *selection, *measure)

    @property
    def shown(self) -> str:
        return shell(self.argv)


def measured(name: str) -> tuple[tuple[str, str], ...]:
    """The data file one group writes, named after the group so that no two groups overwrite each other.

    `coverage combine` reads every `.coverage.*` beside it, so naming each group's file is what lets
    a whole run on one machine be combined at the end. One shared `.coverage` would hold only the
    suite that finished last.

    The path is absolute because a suite that drives the command line starts its subprocesses in the
    project they are building, and a relative name would leave each subprocess writing its measure
    into a temporary directory nothing ever reads.
    """
    return (("COVERAGE_FILE", str(ROOT / f".coverage.{name}")),)


LINUX, MACOS, WINDOWS = "ubuntu-26.04", "macos-26", "windows-2025"
"""The runner images every leg runs on, each the newest image GitHub hosts for its system.

Each is named by its image rather than by a `-latest` label. A label that moves to a new image would
change the machine under every row with no change to this repository, and the tools cache key, which
names the runner, would then restore what another image fetched. So a new image is a change to this
line. Every leg reads its runner from the matrix this table writes. A job that runs outside the
matrix, such as the plan job that reads the table, names the Linux image itself, and a test holds
each of those to `LINUX`.
"""

EVERY_PLATFORM = (LINUX, MACOS, WINDOWS)


@functools.cache
def manifest() -> dict[str, Any]:
    """pyproject.toml as data, which names the Pythons DeckTalk supports and the uv that CI installs."""
    return tomllib.loads(MANIFEST.read_text(encoding="utf-8"))


PYTHON_LINE = re.compile(r"Programming Language :: Python :: (3\.\d+)")
"""A classifier that names one Python line, such as 3.13, and not the language or the major version alone."""


def supported() -> tuple[str, ...]:
    """Every Python line DeckTalk supports, the floor first, read from the classifiers of pyproject.toml.

    `requires-python` names the floor and no ceiling, so the classifiers are the one list of the
    lines. The unit row runs on each of them, and a test holds the first to the floor
    `requires-python` and `.python-version` name.
    """
    lines = [found[1] for name in manifest()["project"]["classifiers"] if (found := PYTHON_LINE.fullmatch(name))]
    if not lines:
        raise SystemExit("pyproject.toml lists no Python line among its classifiers, so no leg has a Python to run on.")
    return tuple(sorted(lines, key=lambda line: tuple(int(part) for part in line.split("."))))


FLOOR = supported()[0]
"""The lowest Python DeckTalk supports. `.python-version` names it, so a bare `uv run` builds the environment on it."""

FLOORS_ENVIRONMENT = ".venv-floors"
"""The directory of the environment the floors row runs in, beside the `.venv` that uv.lock decides."""

BUILD_FLOORS = (
    ("uv", "venv", "--clear", "--python", FLOOR, FLOORS_ENVIRONMENT),
    (
        "uv",
        "pip",
        "install",
        "--python",
        FLOORS_ENVIRONMENT,
        "--resolution",
        "lowest-direct",
        "--editable",
        ".",
        "--group",
        "dev",
    ),
)
"""How the floors environment is built: the floor Python, with every direct dependency at its lowest version.

uv.lock holds one resolution, the newest, and `uv sync --resolution lowest-direct` would write the
lowest one over it. So this environment is solved by `uv pip install`, which reads pyproject.toml and
never reads or writes uv.lock. Nothing pins it, so each build solves it again from the package
index: the direct dependencies land on their floors and what they depend on lands on its newest
release. The directory is cleared first, because an install into an environment that already holds
a newer release keeps it when a floor moves down.
"""

IN_FLOORS = ("uv", "run", "--no-project", "--python", FLOORS_ENVIRONMENT)
"""How a command runs in the floors environment. `--no-project` keeps uv from syncing it to uv.lock."""


PLATFORM_HEADROOM = 15
"""Calibration: the minutes a macOS or Windows row gets beyond its Linux row, as Windows e2e took 28 of 30."""

RUNTIME_TESTS = "tests/decktalk/runtime/src/*.test.ts"
"""Every test of the runtime, named as a pattern so that the runner runs the test files and no other module.

`node --test` expands the pattern itself, so the row is the same on every platform and needs no shell
to expand it.
"""

SCRIPT_TESTS = "tests/scripts/*.test.mjs"
"""Every test of a Node script under `scripts/`, named the same way and run beside the runtime's."""

NPM_CI = Run(("npm", "ci"))
"""The pinned Node toolchain, which the runtime generator compiles with and the linters run from."""

INSTALL = Run(("decktalk", "install"))
"""Chromium and ffmpeg, fetched by the command a person runs, which is a no-op on a machine that has both."""


@dataclass(frozen=True)
class Need:
    """One thing a group needs on its runner, and what provides it.

    `prepare` is the commands at the head of the row that provide it, or empty when the workflow
    provides it before the row starts, which ci.yml does by reading the need's name from the matrix.
    A need that neither a command nor the workflow provides is a promise nothing keeps, and a row
    whose tools are missing passes in CI with every test skipped.
    """

    def __post_init__(self) -> None:
        if not self.prepare and not self.workflow and not self.runner:
            raise ValueError(f"nothing provides the need described as: {self.why}")

    why: str
    prepare: tuple[Run, ...] = ()
    cached: bool = False  # whether the workflow keeps what `prepare` downloaded, keyed by `tools_key`
    workflow: bool = False  # whether ci.yml acts on this need before the row starts
    runner: bool = False  # whether every runner and a contributor's machine has it before anything runs


NEEDS: dict[str, Need] = {
    "npm": Need(
        why="Node, on the line `.node-version` names, and the pinned packages, which the row installs.",
        prepare=(NPM_CI,),
    ),
    "chromium": Need(
        why="The headless Chromium the recorder drives.",
        prepare=(INSTALL,),
        cached=True,
    ),
    "ffmpeg": Need(
        why="The pinned ffmpeg and ffprobe every media measurement runs through.",
        prepare=(INSTALL,),
        cached=True,
    ),
    "floors": Need(
        why="The environment that holds every direct dependency at its lowest version, solved apart from uv.lock.",
        prepare=tuple(Run(command) for command in BUILD_FLOORS),
    ),
    "history": Need(
        why="Every commit and tag since the last release, which the workflow's checkout fetches in full.",
        workflow=True,
    ),
    "network": Need(
        why="The network, for a row that reads a package index or a service each time it runs.",
        runner=True,
    ),
    "elevenlabs": Need(
        why="An ElevenLabs key and a voice id, which the workflow hands the one row that buys speech and no other.",
        workflow=True,
    ),
}
"""Every need a row may declare. The project environment is not one of them, because every run starts in it."""

MOMENTS = ("pr", "main", "schedule")
"""The moments a row can gate at, which are the three ci.yml computes from the event that started it.

A pull request is `pr`, a push to `main` and a manual run are `main`, and the weekly run is
`schedule`. A release runs no check of its own, because release.yml consumes the verdict of the run
on the tip of `main`, so a release gates on exactly what `main` gates on and has no column here.
"""

FFMPEG_PIN = ROOT / "src" / "decktalk" / "toolchain" / "ffmpeg_fetch.py"
FFMPEG_VERSION = "FFMPEG_VERSION"
"""The name `ffmpeg_fetch.py` gives its pin, read from the source because this script imports no package."""

PLAYWRIGHT = "playwright"


def playwright_minor() -> str:
    """The Playwright minor `[project.dependencies]` names, which decides the Chromium revision it fetches.

    pyproject.toml holds Playwright to one minor, such as `>=1.64,<1.65`, so the floor of the range
    is the minor. It is read from the manifest, its one home, as the text of the requirement,
    because this script imports nothing outside the standard library.
    """
    for line in manifest()["project"]["dependencies"]:
        name, operator, rest = line.partition(">=")
        if name.strip() == PLAYWRIGHT and operator:
            return rest.split(",", 1)[0].strip()
    raise SystemExit(f"pyproject.toml holds {PLAYWRIGHT} to no floor, so no cache key can name its minor.")


def ffmpeg_pin() -> str:
    """The ffmpeg release `decktalk install` fetches, read from the assignment in `ffmpeg_fetch.py`."""
    tree = ast.parse(FFMPEG_PIN.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == FFMPEG_VERSION for target in node.targets
        ):
            return str(ast.literal_eval(node.value))
    raise SystemExit(f"{FFMPEG_PIN.relative_to(ROOT)} no longer assigns {FFMPEG_VERSION}, so no cache key can name it.")


def tools_key(group: Group, runner: str) -> str:
    """The cache key of the tools one leg fetches, or an empty string when the leg fetches nothing to keep.

    The key names the leg, its runner image and the two pins that decide what `decktalk install`
    downloads, and nothing else. A key shared by every leg would let whichever leg saved first decide
    the cache, and so how many tests every later leg could run. A key on the whole lockfile would
    throw the download away on every unrelated dependency bump.
    """
    if not any(NEEDS[tool].cached for tool in group.tools):
        return ""
    return f"tools-{group.name}-{runner}-playwright-{playwright_minor()}-ffmpeg-{ffmpeg_pin()}"


NODE_LOCKFILE = ROOT / "package-lock.json"


def npm_key(group: Group, runner: str) -> str:
    """The cache key of the packages `npm ci` downloads on one leg, or an empty string when the leg runs no npm.

    Every leg on one runner installs the same package-lock.json, so the legs share one key, and the
    key changes only when the lockfile does. setup-uv keeps uv's own download cache and nothing else,
    so npm's download cache needs a key of its own.
    """
    if "npm" not in group.tools:
        return ""
    return f"npm-{runner}-{hashlib.sha256(NODE_LOCKFILE.read_bytes()).hexdigest()}"


CHECK, WRITE, PREPARE, SETUP = "--check", "--write", "--prepare", "--setup"

GENERATES = "build_"
"""The prefix every generator's script carries, which is how the generated row finds a new one."""


@dataclass(frozen=True)
class Generator:
    """A generated file held to its source. Every generator takes `--check` and `--write` alike.

    The script runs on the environment's interpreter, where the package it generates from is
    installed from this checkout, so uv.lock decides what a generator sees, the same way it decides
    what a test sees.
    """

    name: str
    mode: str = CHECK

    @property
    def argv(self) -> tuple[str, ...]:
        return (*PYTHON, f"scripts/{self.name}.py", self.mode)

    @property
    def shown(self) -> str:
        return shell(self.argv)


Command = Run | Suite | Generator
"""Everything a row can run. Each renders the argv it runs and the line a person reads."""


FIRST_GENERATOR = "build_runtime"
"""The generator that runs before the others, because it writes `page.py`, which every generator that imports the
package reads."""

SAMPLES = "build_samples"
"""The generator that runs DeckTalk on a starter for the docs samples, which needs ffmpeg and Chromium and runs in the
e2e row."""

GENERATORS = (
    FIRST_GENERATOR,
    *sorted(
        path.stem for path in (ROOT / "scripts").glob(f"{GENERATES}*.py") if path.stem not in (FIRST_GENERATOR, SAMPLES)
    ),
)
"""Every generator the generated row runs, read from the directory so a new one gates from the commit that adds it.

A write runs each in a process of its own, in this order, so each one imports the `page.py` the
runtime's generator has just written rather than the one the run started with.
"""


def writing(command: Command) -> Generator | None:
    """The command that writes what `command` checks, or None when it only judges.

    A generator's write is the same generator with `--write`. A check that generates nothing, such as
    `check_docs_links.py` or `check_wheel.py`, has no write at all.
    """
    return replace(command, mode=WRITE) if isinstance(command, Generator) else None


def writer(group: Group) -> Group:
    """The same group with every generator writing and every check left out.

    The preparations stay where they are, because the row still declares the tools they fetch.
    """
    commands = tuple(written for command in group.commands if (written := writing(command)) is not None)
    if not commands:
        raise SystemExit(f"the group {group.name} generates nothing, so --write has nothing to write.")
    return replace(group, why=f"{group.why} This run writes what those checks judge.", commands=commands)


@dataclass(frozen=True)
class Group:
    """One check group: what it runs, where, what it needs and when it gates."""

    name: str
    why: str
    commands: tuple[Command, ...]
    runners: tuple[str, ...]
    tools: tuple[str, ...]  # names in NEEDS, each provided by a command at the head of the row or by the workflow
    timeout: int  # minutes, which is the CI job's timeout-minutes
    when: tuple[str, ...]
    pythons: tuple[str, ...] = (FLOOR,)  # the Python lines, each a leg on every runner
    inside: tuple[str, ...] = ()  # what puts each check in an environment other than the one the run is in
    env: tuple[tuple[str, str], ...] = ()  # what this group's commands need in the environment

    def __post_init__(self) -> None:
        unknown = [tool for tool in self.tools if tool not in NEEDS]
        if unknown:
            raise ValueError(f"the group {self.name} needs {', '.join(unknown)}, which no row can provide.")
        never = [moment for moment in self.when if moment not in MOMENTS]
        if never:
            raise ValueError(f"the group {self.name} gates at {', '.join(never)}, which no run of ci.yml is.")
        missing = [line for line in self.pythons if line not in supported()]
        if missing:
            raise ValueError(
                f"the group {self.name} runs on Python {', '.join(missing)}, which pyproject.toml does not list."
            )

    @property
    def preparations(self) -> tuple[Run, ...]:
        """The commands that provide what this row needs, once each, in the order the row names them."""
        return tuple(dict.fromkeys(command for tool in self.tools for command in NEEDS[tool].prepare))

    @property
    def steps(self) -> tuple[Command, ...]:
        """Everything a run of this row executes, which is its preparations and then its checks."""
        return (*self.preparations, *self.commands)


def elsewhere(group: Group) -> Group:
    """The same group on macOS and Windows, gating every pull request beside the Linux leg.

    A group that drives a real tool is the only kind a second platform can fail on its own. Gating
    only the merge found those failures on main, after the change had landed, and the repository is
    public, so the legs cost nothing but the wait, which runs beside Linux rather than after it. The
    two runners are slower than Linux, so the row waits longer before it is cut off.
    """
    return replace(
        group,
        name=f"{group.name}-platforms",
        why=f"{group.why} This row is macOS and Windows.",
        runners=(MACOS, WINDOWS),
        timeout=group.timeout + PLATFORM_HEADROOM,
    )


ON_A_REAL_TOOL: tuple[Group, ...] = (
    Group(
        name="browser",
        why="Everything that needs layout or a compositor, in the Chromium `decktalk install` fetches.",
        commands=(Suite(marker="browser", measured="browser"),),
        runners=(LINUX,),
        tools=("chromium",),
        timeout=25,
        when=("pr", "main"),
        env=measured("browser"),
    ),
    Group(
        name="media",
        why="Frame and audio measurement against the real ffmpeg, on synthetic files the tests build.",
        commands=(Suite(marker="media", measured="media"),),
        runners=(LINUX,),
        tools=("ffmpeg",),
        timeout=25,
        when=("pr", "main"),
        env=measured("media"),
    ),
    Group(
        name="e2e",
        why="The pipeline fixture built end to end, and the docs samples DeckTalk writes from a real run.",
        commands=(Suite(marker="e2e", measured="e2e"), Generator(SAMPLES)),
        runners=(LINUX,),
        tools=("chromium", "ffmpeg"),
        timeout=30,
        when=("pr", "main"),
        # This suite drives the command line as a subprocess, and a subprocess measures nothing
        # unless it is told where the configuration is. Without this the leg reports no coverage at
        # all, which reads exactly like a leg that passed.
        env=(*measured("e2e"), ("COVERAGE_PROCESS_START", str(MANIFEST))),
    ),
)
"""The three groups that drive a real tool, each written once and run on Linux and on the other two.

Every other group is the same on three platforms or is about one of them already, so these are the
only rows `elsewhere()` makes a second of.
"""


GROUPS: tuple[Group, ...] = (
    Group(
        name="lint",
        why="Style and types held to one set of rules, so no review spends a comment on them.",
        # The hooks config is the one place a lint rule, its arguments and its pin are written, so
        # this row runs every hook over every file and nothing else: ruff, ty, Biome, zizmor, the lock check and the
        # house rules for prose. A hook that fixes a file fails here and prints what it changed.
        commands=(Run(("prek", "run", "--all-files", "--show-diff-on-failure")),),
        runners=(LINUX,),
        tools=("npm",),
        timeout=10,
        when=("pr", "main"),
    ),
    Group(
        name="unit",
        why="Every test that needs no tool, which the collection hook makes the default suite.",
        # The suite runs on every core the runner has, which halves the leg every push waits on.
        # pytest-cov combines what each worker measured into the one data file the floor reads.
        commands=(Suite(parallel=True, measured="unit"),),
        runners=(LINUX,),
        pythons=supported(),
        tools=(),
        timeout=15,
        when=("pr", "main"),
        # The floor is one number over every suite, and this is the suite that reaches most of the
        # package, so a floor combined without it is a floor no complete run could meet.
        env=measured("unit"),
    ),
    Group(
        name="floors",
        why="The suite that needs no tool, with every direct dependency at the lowest version pyproject.toml allows.",
        # Every other row runs the newest versions uv.lock holds and passes whatever a floor says, so
        # this one judges the floors. Its preparation builds the floors environment and its suite runs
        # there, where one test holds each installed version to its floor. The build reads the
        # package index, so the row names the network.
        commands=(Suite(parallel=True),),
        runners=(LINUX,),
        inside=IN_FLOORS,
        tools=("floors", "network"),
        timeout=15,
        when=("pr", "main"),
    ),
    Group(
        name="node",
        why="The runtime's pure functions and the release's next version, under node --test, with no framework.",
        commands=(Run(("node", "--test", RUNTIME_TESTS, SCRIPT_TESTS)),),
        runners=(LINUX,),
        tools=("npm",),
        timeout=10,
        when=("pr", "main"),
    ),
    *ON_A_REAL_TOOL,
    *(elsewhere(group) for group in ON_A_REAL_TOOL),
    Group(
        name="platform",
        why="The short list only macOS or Windows can prove, plus the two commands every machine runs.",
        # `decktalk install` is this row's preparation, so every run of it proves the fetch works
        # unattended on all three platforms before the suite asserts what the fetch left behind.
        commands=(Suite(marker="platform"), Run(("decktalk", "doctor"))),
        runners=EVERY_PLATFORM,
        tools=("chromium", "ffmpeg"),
        timeout=20,
        when=("pr", "main"),
    ),
    Group(
        name="generated",
        why="Every generated file held to the source it is generated from, and every link in them.",
        # The runtime bundles are compiled by the pinned TypeScript, so the row needs npm. No
        # generator launches a browser, so the row fetches none.
        commands=(
            *(Generator(name) for name in GENERATORS),
            Run((*PYTHON, "scripts/check_docs_links.py")),
        ),
        runners=(LINUX,),
        tools=("npm",),
        timeout=20,
        when=("pr", "main"),
    ),
    Group(
        name="rehearsal",
        why="The version bump release-please makes, rehearsed in a copy that regenerates, checks and builds its wheel.",
        # The release path otherwise runs only on release-please's own pull request, which is the
        # last place a failure should surface. The script bumps a throwaway copy of
        # the checkout, so a contributor who runs this row locally keeps the tree they had. The next
        # version is computed by release-please's own code from the history since the last tag, so
        # the row needs the Node packages in the checkout and the whole history, which `history`
        # asks the workflow's checkout for. The copy runs the wheel row, which reads PyPI.
        commands=(Run((*PYTHON, "scripts/rehearse_release.py")),),
        runners=(LINUX,),
        tools=("npm", "history", "network"),
        timeout=20,
        when=("pr", "main"),
    ),
    Group(
        name="coverage",
        why="One floor, measured on Linux, failing when a suite it combines never reported.",
        commands=(
            # The data files are kept rather than consumed, because the check reads them to learn
            # which suites reported, and a suite that is missing is the one thing a combined total
            # cannot show: it looks exactly like a suite that passed. The report comes after the
            # check for the same reason, because measurement is parallel here and a report combines
            # every data file it finds, which consumes them.
            Run((*PYTHON, "-m", "coverage", "combine", "--keep")),
            Run((*PYTHON, "scripts/check_coverage.py", "--check")),
            Run((*PYTHON, "-m", "coverage", "report")),
        ),
        runners=(LINUX,),
        tools=(),
        timeout=10,
        when=("pr", "main"),
    ),
    Group(
        name="wheel",
        why="What `python -m build` writes, installed from PyPI on a machine that has only the wheel and the tag.",
        # The build uses the hatchling uv.lock pins rather than one it fetches. `--no-isolation`
        # still refuses a hatchling below the floor `[build-system]` names. check_wheel.py installs
        # the wheel as a user's installer does, with its dependencies from PyPI, so the row reads
        # the network.
        commands=(
            Run((*PYTHON, "-m", "build", "--no-isolation")),
            Suite(marker="wheel"),
            Run((*PYTHON, "scripts/check_wheel.py")),
        ),
        runners=EVERY_PLATFORM,
        tools=("network",),
        timeout=15,
        when=("pr", "main"),
    ),
    Group(
        name="scaffold",
        why="Every packaged project recorded again and again, held to the frames one recording of it holds.",
        # The row judges what was already released rather than gating the release: it runs weekly,
        # because it records every packaged project several times over, and `e2e` builds and
        # verifies each of them once on every pull request. A release is never more than a week from
        # its first scaffold run. A manual run of ci.yml that chooses the `schedule` moment runs it on
        # demand. Its tests run on every core, because one after another they outgrow the row's limit.
        commands=(Suite(marker="scaffold", parallel=True),),
        runners=(LINUX,),
        tools=("chromium", "ffmpeg"),
        timeout=30,
        when=("schedule",),
    ),
    Group(
        name="live",
        why="One sentence bought from the real ElevenLabs API and built into a film that verifies.",
        # Every other row answers the voice from a stand-in or a recorded reply, so this is the one
        # that would notice the service changing what it sends. It spends money, a few cents a run,
        # so it gates no pull request and no push: it runs weekly beside the scaffold row, and a
        # manual run of ci.yml that chooses the `schedule` moment runs it on demand. The workflow
        # hands the key and the voice id to this row alone, and never on a pull request. Its one
        # test skips where either is absent, so the row passes on a machine that holds no key.
        commands=(Suite(marker="live"),),
        runners=(LINUX,),
        tools=("chromium", "ffmpeg", "elevenlabs", "network"),
        timeout=20,
        when=("schedule",),
    ),
)

BY_NAME = {group.name: group for group in GROUPS}

FAST = ("lint", "unit")
"""What `--fast` expands to. It is an alias so that the first thing a contributor types teaches the
group vocabulary rather than hiding it."""

DEFAULT_WHEN = "pr"
"""A bare run is the pull request's set, which is every group that gates a change."""


def bare(word: str) -> str:
    """A word as a person reads it: a path into this checkout loses the checkout's own path where the path starts,
    which is the start of the word or of an option's value after `=`, and nowhere else, because a checkout at `/src`
    would otherwise clip the `src/` inside `runtime/src/*.test.ts`."""
    option, equals, value = word.partition("=")
    checkout = f"{ROOT}/"
    return f"{option.removeprefix(checkout)}{equals}{value.removeprefix(checkout)}"


def shell(argv: tuple[str, ...]) -> str:
    """One line a person reads, with this checkout's own path left out."""
    return " ".join(bare(part) for part in argv)


def legs(groups: tuple[Group, ...]) -> list[dict[str, Any]]:
    """One matrix row per group, runner and Python, which is what a workflow consumes."""
    return [
        {
            "group": group.name,
            "runs-on": runner,
            "python": python,
            "timeout-minutes": group.timeout,
            "tools": list(group.tools),
            "cache": tools_key(group, runner),
            "npm": npm_key(group, runner),
            "leg": f"{group.name} ({runner}, {python})",
        }
        for group in groups
        for runner in group.runners
        for python in group.pythons
    ]


def uv_version() -> str:
    """The uv every leg and every release job installs, which is the `required-version` floor of pyproject.toml.

    A workflow needs the version before any environment exists, so it asks this script with the
    runner's own Python and hands the answer to setup-uv. A uv below the floor refuses the project,
    so the floor is also the oldest uv a contributor can use.
    """
    required = manifest()["tool"]["uv"]["required-version"]
    floor = required.removeprefix(">=")
    if floor == required or not floor.replace(".", "").isdigit():
        raise SystemExit(f"required-version is {required!r}, and setup-uv is handed one floor, as >=X.Y.Z.")
    return floor


def selected(names: list[str], when: str | None) -> tuple[Group, ...]:
    """The groups a run asked for, by name or by the moment they gate."""
    if names:
        unknown = [name for name in names if name not in BY_NAME]
        if unknown:
            raise SystemExit(f"no such group: {', '.join(unknown)}. The groups are {', '.join(BY_NAME)}.")
        return tuple(BY_NAME[name] for name in names)
    return tuple(group for group in GROUPS if (when or DEFAULT_WHEN) in group.when)


def run(command: Command, extra: tuple[tuple[str, str], ...] = (), inside: tuple[str, ...] = ()) -> bool:
    argv = (*inside, *command.argv)
    print(f"\n$ {shell(argv)}", flush=True)
    started = time.monotonic()
    env = {**os.environ, **dict(extra)}
    tool, *rest = argv
    # The tool is looked up rather than handed to the process table, because Windows spells npm as
    # npm.cmd and a name it cannot resolve is a traceback out of subprocess rather than a sentence
    # about a tool this machine does not have.
    program = shutil.which(tool, path=env.get("PATH"))
    if program is None:
        print(f"{tool} is not on this machine's PATH, so nothing ran. Install it and run this group again.")
        print(f"FAILED (no {tool}) in {time.monotonic() - started:.1f}s", flush=True)
        return False
    code = subprocess.call((program, *rest), cwd=ROOT, env=env)
    print(f"{'ok' if code == 0 else f'FAILED (exit {code})'} in {time.monotonic() - started:.1f}s", flush=True)
    return code == 0


COMMAND = "uv run python scripts/check.py"
"""How a person starts this script, which every line that names a command to run again begins with."""

CHOOSES_PYTHON = "UV_PYTHON"
"""The variable that names the Python uv builds the environment on, which every uv a row starts reads too.

`uv run --python` chooses for one command only. A hook the lint row starts would then build the
environment again on the floor, under the run that is still using it.
"""


def running() -> str:
    """The Python line this run is on, such as 3.13."""
    return f"{sys.version_info.major}.{sys.version_info.minor}"


def reproduce(group: Group, mode: str = "") -> str:
    """The one local command that runs `group` again, on the Python this run is on.

    A leg on a later Python than the floor prints the command that picks that Python.
    """
    line = running()
    chosen = f"{CHOOSES_PYTHON}={line} " if line in supported() and line != FLOOR else ""
    return f"{chosen}{COMMAND} --group {group.name}{mode}"


def run_group(group: Group, mode: str = "") -> bool:
    """Run one group, opening with the name and the one local command that reproduces it.

    A preparation runs as it is written, and a check runs with what the row names in `inside`
    before it, so the floors row builds its environment from this one and then judges in its own.
    """
    print(f"\n== {group.name}: {reproduce(group, mode)}", flush=True)
    print(f"   {group.why}", flush=True)
    for name, value in group.env:
        print(f"   {name}={bare(value)}", flush=True)
    return all(run(command, group.env) for command in group.preparations) and all(
        run(command, group.env, group.inside) for command in group.commands
    )


NO_TOOLS = "nothing beyond uv"
"""What a row that fetches nothing says it needs, because an empty cell reads as a gap."""

PLATFORM_NAMES = {LINUX: "Linux", MACOS: "macOS", WINDOWS: "Windows"}
"""The runners as the words a contributor uses rather than the labels GitHub uses."""


def summary(group: Group) -> tuple[str, str, str, str]:
    """A row's first check with how many follow it, what it needs, where it runs and when it gates.

    The table below and the one `build_contributing.py` writes into CONTRIBUTING.md are two renderings
    of these four facts, so a person reading either reads the same row.
    """
    more = f", and {len(group.commands) - 1} more" if len(group.commands) > 1 else ""
    return (
        f"`{group.commands[0].shown}`{more}",
        ", ".join(group.tools) or NO_TOOLS,
        ", ".join(PLATFORM_NAMES[runner] for runner in group.runners),
        ", ".join(group.when),
    )


def table() -> str:
    """Every group with its first check, what it needs and the job that calls it.

    No wall time is printed. A time typed into this table would be a number nothing checks, so the
    time a group takes is read from the job that ran it rather than from here.
    """
    rows = []
    for group in GROUPS:
        runs, needs, where, when = summary(group)
        leg = f", run in ci as {group.name} (runner, python)" if group.when else ""
        rows.append(
            f"  {group.name}\n      {runs}\n      needs {needs} on {where}, gates on {when}{leg}\n      {group.why}"
        )
    return "\n".join(rows)


def epilog() -> str:
    return (
        "the groups:\n"
        + table()
        + f"\n\n--fast is an alias for --group {','.join(FAST)}."
        + "\nA group runs every command in its row. Nothing here can be skipped or made advisory."
    )


def arguments() -> argparse.ArgumentParser:
    """The command line, whose two modes that change what a row runs cannot be combined."""
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=epilog(),
    )
    parser.add_argument(
        "--group",
        action="append",
        default=[],
        metavar="NAME",
        help="run this group, repeatable and comma-separated",
    )
    parser.add_argument("--fast", action="store_true", help=f"an alias for --group {','.join(FAST)}")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        WRITE,
        action="store_true",
        help="run each named group's generators with --write instead of --check, and its other checks not at all",
    )
    mode.add_argument(
        PREPARE,
        action="store_true",
        help="run only the commands that fetch what each named group keeps in the tools cache",
    )
    mode.add_argument(
        SETUP,
        action="store_true",
        help="hold Node to .node-version, run every preparation any row names once and install the git hooks",
    )
    parser.add_argument("--list", action="store_true", help="print the table and run nothing")
    parser.add_argument("--json", action="store_true", help="print the matrix a workflow consumes, and run nothing")
    parser.add_argument(
        "--uv-version", action="store_true", help="print the uv version a workflow installs, and run nothing"
    )
    parser.add_argument(
        "--when",
        choices=MOMENTS,
        help=f"the groups that gate at this moment, default {DEFAULT_WHEN}",
    )
    return parser


def counted(groups: tuple[Group, ...]) -> str:
    """How many groups a run covered, as a reader says it."""
    return f"{len(groups)} group" + ("s" if len(groups) != 1 else "")


def run_writes(groups: tuple[Group, ...]) -> int:
    """Run every named group with its generators writing, which is what a release pull request needs."""
    writers = tuple(writer(group) for group in groups)
    started = time.monotonic()
    if not all(run_group(group, f" {WRITE}") for group in writers):
        return 1
    print(f"\nwrote every generated file of {counted(writers)} in {time.monotonic() - started:.0f}s", flush=True)
    return 0


def run_preparations(groups: tuple[Group, ...]) -> int:
    """Run only what fetches each named group's cached tools, which CI does before it saves the tools cache.

    A need the cache does not keep, such as the Node packages, is left to the row's own run, so a leg
    never installs it twice.
    """
    preparing = tuple(
        replace(group, tools=tuple(tool for tool in group.tools if NEEDS[tool].cached), commands=()) for group in groups
    )
    return 0 if all(run_group(group, f" {PREPARE}") for group in preparing) else 1


NODE_VERSION = ROOT / ".node-version"
"""The one home of the Node release. CI's setup action installs exactly it, and Renovate moves it inside its line."""

INSTALL_HOOKS = Run(("prek", "install", "--prepare-hooks"))
"""Writes the pre-commit and commit-msg hooks into the clone and fetches the hook repository, so a commit needs no
network. It runs after `npm ci`, because the Biome hook runs from node_modules."""


def node_line() -> str:
    """The major version `.node-version` names, which is the Node line every platform runs."""
    return NODE_VERSION.read_text(encoding="utf-8").strip().split(".")[0]


def node_problem() -> str | None:
    """Why this machine's Node cannot stand in for the one CI installs, or None when it can.

    uv installs no Node, so a person installs it, and a clone set up on another line would compile
    the runtime and run its tests on a Node no leg of CI runs. The line is held, and so is the minor
    as a floor, because package.json asks for it. The patch is not held, because a person's installer
    and CI's rarely land on the same one.
    """
    line = node_line()
    engines = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["engines"]["node"]
    floor = int(engines.removeprefix(">=").split(".")[1])
    install = f"Install Node {line}.{floor} or a later release of that line, and run this again."
    program = shutil.which("node")
    if program is None:
        return f"node is not on this machine's PATH. {install}"
    answered = subprocess.run((program, "--version"), capture_output=True, text=True, check=False)
    found = answered.stdout.strip().removeprefix("v")
    parts = found.split(".")
    if answered.returncode != 0 or parts[0] != line:
        return f"{program} is Node {found or 'of no version it will name'}, which is not on that line. {install}"
    if len(parts) < 2 or not parts[1].isdigit() or int(parts[1]) < floor:
        return f"{program} is Node {found}, which is older than package.json allows. {install}"
    return None


def setup_commands() -> tuple[Run, ...]:
    """Every preparation any row names, once each, in the order the table first names them, and then the git hooks."""
    preparations = (command for group in GROUPS for command in group.preparations)
    return (*dict.fromkeys(preparations), INSTALL_HOOKS)


def run_setup() -> int:
    """Ready a new clone for every row: the Node line, every row's preparation once, and the git hooks."""
    print(f"\n== setup: {COMMAND} {SETUP}", flush=True)
    print("   Every preparation the table names and the git hooks, so a clone is ready for every row.", flush=True)
    if (problem := node_problem()) is not None:
        print(f"\n{problem}", flush=True)
        return 1
    return 0 if all(run(command) for command in setup_commands()) else 1


def run_checks(groups: tuple[Group, ...]) -> int:
    """Run every named group in order, stopping at the first that fails, and name the rows not run."""
    started = time.monotonic()
    for group in groups:
        if not run_group(group):
            return 1
    print(f"\n{counted(groups)} passed in {time.monotonic() - started:.0f}s", flush=True)
    for group in GROUPS:
        if group not in groups:
            print(f"not run: {group.name:<10} {group.why}", flush=True)
    return 0


def main() -> int:
    parser = arguments()
    args = parser.parse_args()

    if args.uv_version:
        print(uv_version())
        return 0
    names = [name for value in args.group for name in value.split(",") if name]
    if args.fast:
        names = [*FAST, *names]
    if args.setup:
        if names:
            parser.error("--setup prepares the machine for every row, so it takes no --group.")
        return run_setup()
    if (args.write or args.prepare) and not names:
        parser.error("--write and --prepare change what a row runs, so they run only the groups --group names.")
    groups = selected(names, args.when)

    # `--list` and `--json` are the same answer in two renderings, so asking for both is asking for
    # the listing a workflow reads rather than for the table and then nothing.
    if args.list or args.json:
        print(json.dumps(legs(groups)) if args.json else epilog())
        return 0
    if args.prepare:
        return run_preparations(groups)
    if args.write:
        return run_writes(groups)
    return run_checks(groups)


if __name__ == "__main__":
    sys.exit(main())
