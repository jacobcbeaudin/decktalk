"""The check table in `scripts/check.py`, held to what its rows promise a run does.

The release pull request regenerates with `--group generated --write`, and the rehearsal runs the
same command on every pull request. A write that skipped a generator the check runs would leave a
file stale on the one branch nobody else pushes to, so the derivation is held here row by row. A row
that declares a tool has to fetch it before its checks run, and a suite that still finds no tool has
to fail, because a declared need with nothing behind it lets a suite pass with every test skipped.
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import tomllib
from dataclasses import replace
from importlib import metadata
from pathlib import Path
from typing import Any

import pytest
import yaml
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.version import Version

import check
from support import tools
from support.paths import REPO


def suites(group: check.Group) -> list[check.Suite]:
    """Every pytest run one row makes."""
    return [command for command in group.steps if isinstance(command, check.Suite)]


def scripts(commands: tuple[check.Command, ...]) -> list[str]:
    """The script each command runs, in order, for the commands that run one."""
    return [Path(part).name for command in commands for part in command.argv if part.startswith("scripts/")]


def test_every_generator_the_check_runs_is_written() -> None:
    group = check.BY_NAME["generated"]
    checked = [name for name in scripts(group.commands) if name.startswith(check.GENERATES)]
    assert scripts(check.writer(group).commands) == checked


def test_a_write_passes_write_where_the_check_passed_check() -> None:
    for command in check.writer(check.BY_NAME["generated"]).commands:
        assert command.argv[-1] == check.WRITE
        assert check.CHECK not in command.argv


def test_a_write_keeps_what_prepares_the_machine_in_its_place() -> None:
    group = check.BY_NAME["generated"]
    written = check.writer(group).steps
    assert written[: len(group.preparations)] == group.preparations
    assert check.NPM_CI in group.preparations


@pytest.mark.parametrize(
    "command",
    [
        check.BY_NAME["generated"].commands[-1],
        check.Run((*check.PYTHON, "scripts/build_example.py", "--check")),
        check.Suite(),
    ],
    ids=["docs links", "a script named like a generator", "a suite"],
)
def test_a_command_that_only_judges_has_no_write(command: check.Command) -> None:
    """Only a `Generator` writes, so a command is never made a writer by how its script is named."""
    assert check.writing(command) is None


@pytest.mark.parametrize("name", ["lint", "unit", "wheel"])
def test_a_group_that_generates_nothing_refuses_to_write(name: str) -> None:
    with pytest.raises(SystemExit, match="generates nothing"):
        check.writer(check.BY_NAME[name])


def test_the_rehearsal_row_has_the_node_packages_and_the_history_it_reads() -> None:
    # The rehearsal asks scripts/next_version.mjs, which imports release-please from node_modules and
    # reads every commit since the last tag, so a fresh runner needs both before the script starts.
    rehearsal = check.BY_NAME["rehearsal"]
    assert rehearsal.steps[0] == check.NPM_CI
    assert "history" in rehearsal.tools


@pytest.mark.parametrize("script", sorted((REPO / "scripts").glob("build_*.py")), ids=lambda path: path.name)
def test_every_generator_is_checked_in_a_row_that_prepares_what_it_runs(script: Path) -> None:
    """A generator no row runs is never held, and the samples' generator runs DeckTalk, which needs ffmpeg."""
    rows = [group for group in check.GROUPS for command in group.commands if f"scripts/{script.name}" in command.argv]
    assert rows, f"no row checks {script.name}"
    if script.stem == check.SAMPLES:
        assert all("ffmpeg" in group.tools for group in rows), [group.name for group in rows]


@pytest.mark.parametrize(
    "group", [check.BY_NAME["generated"], check.BY_NAME["rehearsal"]], ids=lambda group: group.name
)
def test_a_row_that_runs_the_generators_fetches_chromium_only_when_one_launches_it(group) -> None:
    # Both rows run every generator, and the rehearsal through `--group generated` itself. Fetching a
    # browser no generator launches costs every pull request the download, and leaving out one a
    # generator launches fails the row on a fresh runner.
    launches = any(imports_playwright(check.ROOT / "scripts" / f"{name}.py") for name in check.GENERATORS)
    assert ("chromium" in group.tools) == launches


def imports_playwright(script: Path) -> bool:
    """Whether a script imports Playwright, which is how a generator would launch Chromium."""
    tree = ast.parse(script.read_text(encoding="utf-8"))
    names = [alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names]
    names += [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
    return any(name.split(".")[0] == "playwright" for name in names)


# ---- every need a row declares has something behind it ------------------------------------------


@pytest.mark.parametrize("group", check.GROUPS, ids=lambda group: group.name)
def test_every_tool_a_row_declares_is_prepared_before_its_checks(group) -> None:
    """A declared tool with no command behind it would leave a row's suite to skip every test it holds."""
    prepared = group.steps[: len(group.preparations)]
    for tool in group.tools:
        missing = [command for command in check.NEEDS[tool].prepare if command not in prepared]
        assert not missing, f"{group.name} declares {tool} and never fetches it"


def test_setup_runs_every_preparation_of_every_row_once_and_then_installs_the_hooks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`check.py --setup` readies a new clone for every row, and the hooks come last, after the Node packages."""
    ran: list[check.Command] = []
    monkeypatch.setattr(check, "run", lambda command, _env=(): ran.append(command) or True)
    monkeypatch.setattr(check, "node_problem", lambda: None)
    monkeypatch.setattr("sys.argv", ["check.py", check.SETUP])
    assert check.main() == 0
    every = {command for group in check.GROUPS for command in group.preparations}
    assert {check.NPM_CI, check.INSTALL, *check.NEEDS["floors"].prepare} <= every
    assert set(ran[:-1]) == every and len(ran) == len(every) + 1
    assert ran[-1] == check.Run(("prek", "install", "--prepare-hooks"))
    assert ran.index(check.NPM_CI) < ran.index(check.INSTALL_HOOKS)


def node_answers(monkeypatch: pytest.MonkeyPatch, version: str | None) -> None:
    """Make this machine's `node --version` print `version`, or take Node off PATH when it is None."""
    monkeypatch.setattr(check.shutil, "which", lambda _tool, path=None: None if version is None else "/bin/node")

    def answer(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args=(), returncode=0, stdout=f"{version}\n", stderr="")

    monkeypatch.setattr(check.subprocess, "run", answer)


@pytest.mark.parametrize(
    ("version", "said"),
    [
        pytest.param(None, "not on this machine's PATH", id="no Node"),
        pytest.param("v26.13.1", "is Node 26.13.1", id="another line"),
        pytest.param(f"v{check.node_line()}.0.0", "older than package.json allows", id="below the floor"),
        pytest.param(f"v{check.node_line()}.99.0", None, id="a later release of the line"),
    ],
)
def test_setup_refuses_a_machine_whose_node_is_missing_or_on_another_line(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], version: str | None, said: str | None
) -> None:
    """uv installs no Node, so setup says which line to install before a row fails on the wrong one."""
    node_answers(monkeypatch, version)
    problem = check.node_problem()
    if said is None:
        assert problem is None
        return
    assert problem is not None and said in problem and f"Install Node {check.node_line()}" in problem
    ran: list[check.Command] = []
    monkeypatch.setattr(check, "run", lambda command, _env=(): ran.append(command) or True)
    assert check.run_setup() == 1
    assert ran == [] and problem in capsys.readouterr().out


def test_the_node_ci_installs_is_one_release_at_or_above_the_floor_package_json_sets() -> None:
    """setup-node reads `.node-version` whole, so it names one release, and npm refuses one below `engines`."""
    named = check.NODE_VERSION.read_text(encoding="utf-8").strip()
    assert re.fullmatch(r"\d+\.\d+\.\d+", named), named
    floor = json.loads((REPO / "package.json").read_text(encoding="utf-8"))["engines"]["node"]
    assert Version(named) in SpecifierSet(floor)
    assert Version(named).major == Version(floor.removeprefix(">=")).major == int(check.node_line())


def test_a_group_opens_with_the_command_that_runs_it_again_on_its_python(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    group = check.BY_NAME["unit"]
    later = check.supported()[-1]
    monkeypatch.setattr(check, "running", lambda: check.FLOOR)
    assert check.reproduce(group) == "uv run python scripts/check.py --group unit"
    monkeypatch.setattr(check, "running", lambda: later)
    assert (
        check.reproduce(group, " --write") == f"UV_PYTHON={later} uv run python scripts/check.py --group unit --write"
    )


def test_the_floors_row_builds_its_environment_from_this_one_and_runs_its_suite_in_its_own(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The floors row run in the project environment would otherwise judge the newest versions as the floors."""
    started: list[tuple[str, ...]] = []
    monkeypatch.setattr(check.shutil, "which", lambda tool, path=None: tool)
    monkeypatch.setattr(check.subprocess, "call", lambda argv, **_kwargs: started.append(tuple(argv)) or 0)
    floors = check.BY_NAME["floors"]
    assert check.run_group(floors)
    assert started == [*check.BUILD_FLOORS, *((*check.IN_FLOORS, *command.argv) for command in floors.commands)]
    assert all(command[0] == "uv" and "--locked" not in command for command in started)


def test_no_command_that_builds_or_enters_the_floors_environment_can_write_the_lock() -> None:
    """`uv sync`, `uv lock` and a `uv run` in the project would each solve uv.lock again at the lowest versions."""
    venv, install = check.BUILD_FLOORS
    assert venv[:2] == ("uv", "venv") and check.FLOOR in venv and venv[-1] == check.FLOORS_ENVIRONMENT
    assert install[:3] == ("uv", "pip", "install")
    assert install[install.index("--resolution") + 1] == "lowest-direct"
    assert install[install.index("--python") + 1] == check.FLOORS_ENVIRONMENT
    assert check.IN_FLOORS == ("uv", "run", "--no-project", "--python", check.FLOORS_ENVIRONMENT)
    assert [group.name for group in check.GROUPS if group.inside] == ["floors"]


def test_a_preparation_fetches_only_what_the_tools_cache_keeps(monkeypatch: pytest.MonkeyPatch) -> None:
    """The row's own run installs the Node packages, so a preparation that did too installed them twice."""
    ran: list[check.Command] = []
    monkeypatch.setattr(check, "run", lambda command, _env, _inside=(): ran.append(command) or True)
    both = replace(check.BY_NAME["generated"], tools=("npm", "chromium"))
    assert check.run_preparations((both,)) == 0
    assert ran == [check.INSTALL]


def test_a_shown_command_drops_the_checkout_only_where_a_path_starts(monkeypatch: pytest.MonkeyPatch) -> None:
    """A checkout at `/src` leaves `runtime/src/` inside a glob alone, which CONTRIBUTING.md would otherwise lose."""
    monkeypatch.setattr(check, "ROOT", Path("/src"))
    root = check.ROOT
    command = ("node", "tests/decktalk/runtime/src/*.test.ts", f"{root}/scripts/x.sh", f"--junitxml={root}/out/u.xml")
    assert check.shell(command) == "node tests/decktalk/runtime/src/*.test.ts scripts/x.sh --junitxml=out/u.xml"


def test_a_shown_environment_value_drops_the_checkout_only_from_its_start(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The values a group prints follow the same rule as its commands."""
    monkeypatch.setattr(check, "ROOT", Path("/src"))
    monkeypatch.setattr(check, "run", lambda _command, _env, _inside=(): True)
    env = (("COVERAGE_FILE", f"{check.ROOT}/.coverage"), ("GLOB", "tests/runtime/src/*.ts"))
    assert check.run_group(replace(check.BY_NAME["lint"], env=env))
    shown = capsys.readouterr().out
    assert "   COVERAGE_FILE=.coverage\n" in shown
    assert "   GLOB=tests/runtime/src/*.ts\n" in shown


@pytest.mark.parametrize("marker", tools.INSTALLED)
def test_every_suite_that_needs_a_tool_runs_after_the_install(marker: str) -> None:
    rows = [group for group in check.GROUPS if any(suite.marker == marker for suite in suites(group))]
    assert rows, f"no row runs the {marker} suite"
    for group in rows:
        assert check.INSTALL in group.preparations, f"{group.name} runs -m {marker} with nothing that fetches its tools"


def test_every_suite_prints_the_reason_of_every_skip() -> None:
    every = [suite for group in check.GROUPS for suite in suites(group)]
    assert every
    assert all("-rs" in suite.argv for suite in every)


@pytest.mark.parametrize(
    ("tools", "when", "match"),
    [
        pytest.param(("kubernetes",), (), "no row can provide", id="a need nothing provides"),
        pytest.param((), ("release",), "no run of ci.yml is", id="a moment no run is"),
    ],
)
def test_a_row_that_names_what_nothing_answers_is_refused(
    tools: tuple[str, ...], when: tuple[str, ...], match: str
) -> None:
    with pytest.raises(ValueError, match=match):
        check.Group(name="x", why="x.", commands=(), runners=(), tools=tools, timeout=1, when=when)


def test_a_row_that_runs_on_a_python_pyproject_does_not_list_is_refused() -> None:
    with pytest.raises(ValueError, match="does not list"):
        check.Group(name="x", why="x.", commands=(), runners=(), tools=(), timeout=1, when=(), pythons=("3.99",))


# ---- the tools cache belongs to one leg -----------------------------------------------------------


def test_every_leg_that_fetches_a_tool_keeps_it_under_a_key_of_its_own() -> None:
    rows = check.legs(check.GROUPS)
    keyed = {(row["group"], row["runs-on"]): row["cache"] for row in rows if row["cache"]}
    assert keyed, "no leg caches the tools it fetches"
    assert len(set(keyed.values())) == len(keyed), "two legs share one tools cache"


def test_a_leg_that_fetches_nothing_to_keep_has_no_cache() -> None:
    for row in check.legs(check.GROUPS):
        cached = any(check.NEEDS[tool].cached for tool in row["tools"])
        assert bool(row["cache"]) == cached, row["leg"]


def test_the_key_names_the_runner_image_and_the_two_pins_that_decide_the_download() -> None:
    key = check.tools_key(check.BY_NAME["e2e"], check.LINUX)
    assert f"-playwright-{check.playwright_minor()}-" in key
    assert check.ffmpeg_pin() in key
    assert "e2e" in key and check.LINUX in key
    assert "," not in key, "actions/cache refuses a key with a comma in it"


def test_the_playwright_minor_is_the_floor_of_the_range_pyproject_names() -> None:
    """The cache key reads the one home of the Playwright minor, so a Renovate bump of it moves the key."""
    [playwright] = [
        Requirement(line) for line in manifest()["project"]["dependencies"] if line.startswith("playwright")
    ]
    assert f">={check.playwright_minor()}" in {str(spec) for spec in playwright.specifier}


def test_the_npm_key_moves_when_the_lockfile_does(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    lockfile = tmp_path / "package-lock.json"
    monkeypatch.setattr(check, "NODE_LOCKFILE", lockfile)
    group = check.BY_NAME["lint"]
    lockfile.write_text("{}")
    before = check.npm_key(group, check.LINUX)
    lockfile.write_text('{"lockfileVersion": 3}')
    assert check.npm_key(group, check.LINUX) != before


# ---- the workflow reads the table and adds nothing of its own -------------------------------------

WORKFLOW = REPO / ".github" / "workflows" / "ci.yml"
TOOLS_READ = re.compile(r"contains\(matrix\.tools, '([^']+)'\)")
MOMENT_CHOSEN = re.compile(r"(?:&&|\|\|) '([a-z]+)'")
"""A moment the plan job's expression can yield, which is a quoted word after `&&` or `||`."""


def workflow() -> dict[str, Any]:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def steps() -> list[dict[str, Any]]:
    return [step for job in workflow()["jobs"].values() for step in job.get("steps", [])]


def test_the_workflow_acts_on_exactly_the_needs_the_table_says_it_provides() -> None:
    read = set(TOOLS_READ.findall(WORKFLOW.read_text(encoding="utf-8")))
    assert read == {name for name, need in check.NEEDS.items() if need.workflow}


# ---- every leg runs on a Python pyproject.toml lists, in the environment uv.lock pins ------------

RELEASE = REPO / ".github" / "workflows" / "release.yml"
MANIFEST = REPO / "pyproject.toml"
LOCK = REPO / "uv.lock"


def manifest() -> dict[str, Any]:
    return tomllib.loads(MANIFEST.read_text(encoding="utf-8"))


SETUP_ACTION = "$/.github/actions/setup"
ACTION = REPO / ".github" / "actions" / "setup" / "action.yml"


def action() -> dict[str, Any]:
    return yaml.safe_load(ACTION.read_text(encoding="utf-8"))


def setups() -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
    """Every step of ci.yml and release.yml that installs uv, with the name of its job and the job itself."""
    found = []
    for path in (WORKFLOW, RELEASE):
        for name, job in yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"].items():
            found += [
                (name, step, job) for step in job.get("steps", []) if step.get("uses", "").startswith(SETUP_ACTION)
            ]
    return found


INSTALLERS = ("astral-sh/setup-uv", "actions/setup-node", "actions/setup-python")
"""Every action that installs a Python, a Node or the tool that builds the environment."""


def installers(path: Path) -> list[str]:
    """Every installer one workflow or action file names, by the action's name."""
    return [name for name in re.findall(r"uses: ([\w./-]+)@", path.read_text(encoding="utf-8")) if name in INSTALLERS]


def test_the_setup_action_is_the_one_place_node_and_uv_are_installed() -> None:
    """Four jobs install them, and one action holds the two pins and the rules the jobs share.

    No file installs a Python of its own, because uv provides the Python each leg names.
    """
    found = {path.name: installers(path) for path in sorted((REPO / ".github").rglob("*.yml")) if installers(path)}
    assert found == {ACTION.name: ["actions/setup-node", "astral-sh/setup-uv"]}
    assert len(setups()) == 4


def test_every_action_the_setup_action_names_is_pinned_by_commit_with_its_tag_beside_it() -> None:
    """A tag can move to other code after review, and the comment is what Renovate reads to move the pin."""
    lines = [line.strip() for line in ACTION.read_text(encoding="utf-8").splitlines() if "uses:" in line]
    assert len(lines) == len(action()["runs"]["steps"])
    assert all(re.fullmatch(r"- uses: [\w./-]+@[a-f0-9]{40} # v\d+\.\d+\.\d+", line) for line in lines), lines


def steps_by_action() -> dict[str, dict[str, Any]]:
    """What the setup action hands each action it uses, by the action's name."""
    return {step["uses"].split("@")[0]: step["with"] for step in action()["runs"]["steps"]}


def test_the_setup_action_installs_the_node_the_one_file_names_and_keeps_no_cache_of_its_own() -> None:
    """ci.yml keeps npm's downloads under a key the table writes, so a second cache would be a second key."""
    node = steps_by_action()["actions/setup-node"]
    assert node == {"node-version-file": check.NODE_VERSION.name, "package-manager-cache": False}


def test_the_setup_action_hands_setup_uv_what_each_job_gave_it() -> None:
    """The uv version, the Python and the two cache switches are each an input, so no job's choice is lost."""
    assert steps_by_action()["astral-sh/setup-uv"] == {
        "version": "${{ inputs.uv-version }}",
        "python-version": "${{ inputs.python }}",
        "enable-cache": "${{ inputs.cache }}",
        "save-cache": "${{ inputs.cache-write }}",
        "cache-dependency-glob": LOCK.name,
    }
    inputs = action()["inputs"]
    assert inputs["uv-version"]["required"] is True
    assert {name: spec.get("default") for name, spec in inputs.items()} == {
        "uv-version": None,
        "python": "",
        "cache": "true",
        "cache-write": "false",
    }
    for _, caller, _ in setups():
        assert set(caller["with"]) <= set(inputs)


@pytest.mark.parametrize("job", sorted({job for job, _, _ in setups()}))
def test_every_job_checks_out_before_it_sets_up_and_enters_the_environment_locked(job: str) -> None:
    """The setup action reads `.node-version` from the checkout, and it installs no environment.

    So every later step that runs a command of the project enters the environment with
    `uv run --locked`, which builds it from uv.lock and refuses a stale lock rather than solving one.
    """
    [(caller, steps_of_job)] = [(step, job_["steps"]) for name, step, job_ in setups() if name == job]
    at = steps_of_job.index(caller)
    assert any(step.get("uses", "").startswith("actions/checkout@") for step in steps_of_job[:at])
    after = [step["run"] for step in steps_of_job[at + 1 :] if "run" in step]
    entered = [line.strip() for run in after for line in run.splitlines() if re.search(r"\b(python3?|decktalk) ", line)]
    assert entered, f"{job} sets up an environment and runs nothing in it"
    assert all("uv run --locked " in line and line.count("uv run") == line.count("--locked") for line in entered), (
        entered
    )


def test_only_a_matrix_leg_names_its_python_and_every_other_job_runs_on_the_floor() -> None:
    """A job that names no Python leaves uv to read `.python-version`, which names the floor."""
    named = {name: caller["with"].get("python") for name, caller, _ in setups()}
    assert named == {
        "run": "${{ matrix.python }}",
        "coverage": "${{ matrix.python }}",
        "regenerate": None,
        "build": None,
    }
    assert (REPO / ".python-version").read_text(encoding="utf-8").strip() == check.FLOOR


def test_only_main_saves_a_cache_and_the_release_build_reads_none() -> None:
    """A pull request reads the caches and adds none, and nothing a cache holds reaches the wheel PyPI publishes."""
    given = {name: (caller["with"].get("cache"), caller["with"].get("cache-write")) for name, caller, _ in setups()}
    assert given == {
        "run": (None, "${{ env.SAVE_CACHES }}"),
        "coverage": (None, "${{ env.SAVE_CACHES }}"),
        "regenerate": (None, None),
        "build": (False, None),
    }


@pytest.mark.parametrize(
    ("required", "read"),
    [pytest.param(">=9.8.7", "9.8.7", id="a floor"), pytest.param(">=9.8.7,<10", None, id="a range")],
)
def test_the_uv_version_is_the_floor_required_version_names_and_nothing_else(
    monkeypatch: pytest.MonkeyPatch, required: str, read: str | None
) -> None:
    """setup-uv is handed one version, so a range in `required-version` is refused rather than cut."""
    monkeypatch.setattr(check, "manifest", lambda: {"tool": {"uv": {"required-version": required}}})
    if read is None:
        with pytest.raises(SystemExit, match="one floor"):
            check.uv_version()
    else:
        assert check.uv_version() == read


def test_every_uv_a_job_installs_is_read_from_required_version() -> None:
    """No job writes the uv version: each hands on what `check.py --uv-version` read from pyproject.toml."""
    named = {step["with"]["uv-version"] for _, step, _ in setups()}
    assert named == {
        "${{ needs.plan.outputs.uv }}",
        "${{ steps.uv.outputs.version }}",
    }
    readers = [
        step["run"]
        for path in (WORKFLOW, RELEASE)
        for _, step in steps_of(path)
        if "--uv-version" in step.get("run", "")
    ]
    assert len(readers) == 2 and all("python3 scripts/check.py --uv-version" in run for run in readers)


def steps_of(path: Path) -> list[tuple[str, dict[str, Any]]]:
    jobs = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]
    return [(name, step) for name, job in jobs.items() for step in job.get("steps", [])]


def test_the_release_builds_the_wheel_with_the_wheel_row_and_names_no_command_of_its_own() -> None:
    job = yaml.safe_load(RELEASE.read_text(encoding="utf-8"))["jobs"]["build"]
    runs = [step for step in job["steps"] if "run" in step and "check.py --group" in step["run"]]
    assert [step["run"] for step in runs] == ["uv run --locked python scripts/check.py --group wheel"]
    assert set(runs[0]["env"]) == {"RELEASE_TAG"}


def release_jobs() -> dict[str, Any]:
    return yaml.safe_load(RELEASE.read_text(encoding="utf-8"))["jobs"]


def test_a_merged_release_is_tagged_only_by_the_ci_run_of_its_own_commit() -> None:
    """PyPI cannot take a version back, so a run ci made for another commit never tags the merged release."""
    steps = release_jobs()["release-please"]["steps"]
    [pending] = [at for at, step in enumerate(steps) if step.get("id") == "pending"]
    [action] = [at for at, step in enumerate(steps) if "googleapis/release-please-action" in step.get("uses", "")]
    assert pending < action
    assert "${{ github.event.workflow_run.head_sha }}" in steps[pending]["env"].values()
    listed = steps[pending]["run"]
    assert "gh pr list --state merged" in listed and "--label 'autorelease: pending'" in listed
    assert steps[action]["with"]["skip-github-release"] == "${{ steps.pending.outputs.skip }}"


JUDGED = "a" * 40
OTHER = "b" * 40


@pytest.mark.parametrize(
    ("merged", "skip"),
    [
        pytest.param("", "false", id="no merged release waits"),
        pytest.param(JUDGED, "false", id="the merged release is the judged commit"),
        pytest.param(OTHER, "true", id="the merged release is another commit"),
    ],
)
def test_the_pending_step_skips_the_tag_unless_ci_judged_the_merge_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, merged: str, skip: str
) -> None:
    """The step's own script is run against a `gh` that lists `merged`, so a script that never skips fails here."""
    [step] = [step for step in release_jobs()["release-please"]["steps"] if step.get("id") == "pending"]
    gh = tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    gh.write_text(f"#!/bin/sh\nprintf '%s\\n' '{merged}'\n", encoding="utf-8")
    gh.chmod(0o755)
    output = tmp_path / "output"
    monkeypatch.setenv("PATH", str(gh.parent), prepend=":")
    monkeypatch.setenv("JUDGED", JUDGED)
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    subprocess.run(["bash", "-e", "-c", step["run"]], check=True, cwd=tmp_path)
    assert output.read_text(encoding="utf-8") == f"skip={skip}\n"


def ancestors(jobs: dict[str, Any], name: str) -> set[str]:
    """Every job `name` waits on, directly or through another job."""
    needs = jobs[name].get("needs", [])
    direct = {needs} if isinstance(needs, str) else set(needs)
    return direct.union(*(ancestors(jobs, job) for job in direct))


STATUS = re.compile(r"\b(success|failure|always|cancelled)\(\)")
FACT = re.compile(r"\b(?:needs|github)\.[\w.-]+")
SUCCESS = "success"
"""The one result of a job, and the one conclusion of a run, that a condition of release.yml asks for."""
ASKED_OTHERWISE = re.compile(rf"\.(?:result|conclusion)(?! == '{SUCCESS}')")


def decided(condition: str, facts: dict[str, str]) -> bool:
    """Whether a condition is true in a run where each name in `facts` has its value.

    The condition is read as Python once each fact is written as its value: `&&`, `||`, `==` and
    `!=` read as they do in a workflow, and a run that nobody cancelled makes `!cancelled()` true. A
    name that is not in `facts`, such as an output of a job that did not run, is the empty string.
    """
    python = condition.removeprefix("${{").removesuffix("}}").replace("!cancelled()", "True")
    if leftover := STATUS.search(python):
        raise AssertionError(f"{leftover[0]} is a status function this test cannot read")
    if ASKED_OTHERWISE.search(python):
        raise AssertionError(
            f"{condition} asks a result for more than whether it is {SUCCESS}, which this test cannot read"
        )
    python = FACT.sub(lambda name: repr(facts.get(name[0], "")), python)
    python = python.replace("&&", " and ").replace("||", " or ")
    return bool(eval(python, {"__builtins__": {}}))


TRIGGER = {
    "github.event.workflow_run.conclusion": SUCCESS,
    "github.event.workflow_run.head_branch": "main",
    "github.event.workflow_run.event": "push",
}
"""The `ci` run that starts a release: green, a push, on `main`."""


def ran(tag: str, failing: frozenset[str] = frozenset()) -> set[str]:
    """The jobs of release.yml that GitHub runs for `tag`, when the jobs in `failing` fail.

    A job with no status function in its `if:` (or no `if:`) gets GitHub's implicit `success()`,
    which is true only when every job before it succeeded, the ones it does not name included. That
    rule is why a job after a job that may be skipped needs `!cancelled()` and its own test of
    `result`. A job that ran holds its result, and one that did not run holds None, which a
    condition reads as the empty string: every condition asks only whether a result is a success.
    """
    jobs = release_jobs()
    outputs = {
        "needs.release-please.outputs.release_created": "true",
        "needs.release-please.outputs.tag_name": tag,
        "needs.build.outputs.prerelease": "true" if "-" in tag else "false",
    }
    results: dict[str, str | None] = {}
    while len(results) < len(jobs):
        for name, job in jobs.items():
            needs = job.get("needs", [])
            needs = [needs] if isinstance(needs, str) else needs
            if name in results or not set(needs) <= set(results):
                continue
            facts = TRIGGER | {f"needs.{need}.result": results[need] or "" for need in needs}
            facts |= {key: value for key, value in outputs.items() if results.get(key.split(".")[1]) == SUCCESS}
            condition = str(job.get("if", ""))
            runs = decided(condition, facts) if condition else True
            if not STATUS.search(condition):
                runs = runs and all(results[before] == SUCCESS for before in ancestors(jobs, name))
            results[name] = None if not runs else "failure" if name in failing else SUCCESS
    return {name for name, result in results.items() if result is not None}


EVERY_JOB = {"release-please", "build", "publish", "attach"}


@pytest.mark.parametrize(
    ("tag", "failing", "expected"),
    [
        pytest.param("v0.7.0-rc1", frozenset(), EVERY_JOB, id="a candidate goes to PyPI and is attached"),
        pytest.param("v0.7.0", frozenset(), EVERY_JOB, id="a final goes to PyPI and is attached"),
        pytest.param(
            "v0.7.0",
            frozenset({"build"}),
            {"release-please", "build"},
            id="a wheel that failed its row stops before PyPI",
        ),
        pytest.param(
            "v0.7.0",
            frozenset({"publish"}),
            {"release-please", "build", "publish"},
            id="a final PyPI refused is not attached",
        ),
    ],
)
def test_each_release_runs_exactly_the_jobs_it_needs(tag: str, failing: frozenset[str], expected: set[str]) -> None:
    """Every job's `needs` and `if:` together decide what a release does, so the test reads them all."""
    assert set(release_jobs()) == EVERY_JOB
    assert ran(tag, failing) == expected


def test_pypi_offers_the_package_to_the_pythons_ci_tests_from_the_floor() -> None:
    """A floor Python dropped from the classifiers and left here would still be offered the package on PyPI."""
    assert SpecifierSet(manifest()["project"]["requires-python"]) == SpecifierSet(f">={check.FLOOR}")


def test_the_matrix_is_every_group_on_each_of_its_runners_on_each_of_its_pythons() -> None:
    """A leg the matrix lost is a Python or a platform no pull request runs, with every remaining leg green."""
    legs = [(row["group"], row["runs-on"], row["python"]) for row in check.legs(check.GROUPS)]
    product = [(g.name, runner, python) for g in check.GROUPS for runner in g.runners for python in g.pythons]
    assert sorted(legs) == sorted(product)
    assert {python for group, _, python in legs if group == "unit"} == set(check.supported())


def test_the_unit_row_runs_on_every_supported_python_the_floor_first() -> None:
    supported = check.supported()
    assert supported[0] == check.FLOOR and len(supported) > 1
    assert check.BY_NAME["unit"].pythons == supported
    assert [group.name for group in check.GROUPS if group.pythons != (check.FLOOR,)] == ["unit"]


def test_the_supported_pythons_are_the_lines_the_classifiers_name_lowest_first(monkeypatch: pytest.MonkeyPatch) -> None:
    """The classifiers are the one list of the lines, and 3.9 sorts below 3.10 as a version does."""
    named = [
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.9",
        "Programming Language :: Python :: 3 :: Only",
    ]
    monkeypatch.setattr(check, "manifest", lambda: {"project": {"classifiers": named}})
    assert check.supported() == ("3.9", "3.10")


def test_the_lock_is_solved_for_every_python_from_the_floor() -> None:
    """uv.lock is one resolution for every Python `requires-python` admits, so each leg's Python reads the same file."""
    lock = tomllib.loads(LOCK.read_text(encoding="utf-8"))
    assert SpecifierSet(lock["requires-python"]) == SpecifierSet(manifest()["project"]["requires-python"])
    assert "resolution-mode" not in lock.get("options", {}), "uv.lock was solved at something other than the newest"


def test_check_imports_only_the_standard_library_so_the_plan_job_needs_no_uv() -> None:
    tree = ast.parse((REPO / "scripts" / "check.py").read_text(encoding="utf-8"))
    imported = {
        alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names
    }
    imported |= {
        node.module.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0
    }
    assert imported - {"__future__"} <= sys.stdlib_module_names


def test_the_plan_job_reads_the_table_with_the_runners_python() -> None:
    plan = workflow()["jobs"]["plan"]
    assert not [step for step in plan["steps"] if step.get("uses", "").startswith(SETUP_ACTION)]
    table = next(step for step in plan["steps"] if step.get("id") == "table")["run"]
    assert "python3 scripts/check.py --json" in table


def test_every_moment_the_workflow_computes_is_one_the_table_gates_at() -> None:
    plan = workflow()["jobs"]["plan"]
    moment = next(step for step in plan["steps"] if step.get("id") == "table")["env"]["MOMENT"]
    assert set(MOMENT_CHOSEN.findall(moment)) == set(check.MOMENTS)
    assert {when for group in check.GROUPS for when in group.when} <= set(check.MOMENTS)


def test_a_manual_run_can_plan_the_weekly_rows_apart_from_the_tips_run() -> None:
    """A dispatch may choose the weekly plan, which runs in a concurrency group of its own.

    YAML 1.1 reads the key `on` as true, which is the key PyYAML hands back for it.
    """
    document: dict[Any, Any] = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    moment = document[True]["workflow_dispatch"]["inputs"]["moment"]
    assert moment["options"] == [when for when in check.MOMENTS if when != "pr"]
    assert moment["default"] == "main"
    plan = next(step for step in document["jobs"]["plan"]["steps"] if step.get("id") == "table")["env"]["MOMENT"]
    assert "inputs.moment" in plan
    group = document["concurrency"]["group"]
    assert "github.event_name == 'schedule'" in group and "inputs.moment == 'schedule'" in group, group


def test_every_runner_a_workflow_names_is_the_one_the_table_names() -> None:
    """A job outside the matrix cannot read the table before it starts, so it names the Linux image the table names."""
    named = {
        (path.name, name): job["runs-on"]
        for path in sorted((REPO / ".github" / "workflows").glob("*.yml"))
        for name, job in yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"].items()
        if not job["runs-on"].startswith("${{")
    }
    assert named and set(named.values()) == {check.LINUX}, named
    pattern = next(step["with"]["pattern"] for step in steps() if "download-artifact" in step.get("uses", ""))
    assert pattern == "coverage-*-${{ matrix['runs-on'] }}-*"
    assert {row["runs-on"] for row in check.legs((check.BY_NAME["coverage"],))} == {check.LINUX}


def caches(key: str) -> list[dict[str, Any]]:
    """The cache steps of the workflow that use the key the matrix carries in `key`, in order."""
    return [
        step
        for step in steps()
        if "actions/cache/" in step.get("uses", "") and step["with"]["key"] == f"${{{{ matrix.{key} }}}}"
    ]


@pytest.mark.parametrize("key", ["cache", "npm"])
def test_every_cache_is_saved_to_the_key_it_is_restored_from(key: str) -> None:
    """The tools cache and npm's download cache each have one restore and one save, under one key the table writes."""
    found = caches(key)
    assert [step["uses"].split("@")[0] for step in found] == ["actions/cache/restore", "actions/cache/save"]
    restore, save = found
    assert restore["with"] == save["with"]
    every = [step for step in steps() if "actions/cache/" in step.get("uses", "")]
    assert len(every) == 2 * len(["cache", "npm"])


def test_npm_downloads_are_kept_on_every_leg_that_runs_npm_and_no_other() -> None:
    for row in check.legs(check.GROUPS):
        assert bool(row["npm"]) == ("npm" in row["tools"]), row["leg"]


def test_the_tools_cache_is_the_one_directory_doctor_names() -> None:
    """Chromium and ffmpeg both live in the directory `doctor --json` names, so a leg on any platform keeps one."""
    restore, _ = caches("cache")
    assert restore["with"]["path"] == "${{ env.TOOLS_CACHE }}"
    named = [step for step in steps() if "TOOLS_CACHE=" in step.get("run", "")]
    assert len(named) == 1, "no step names the directory the tools are kept in"
    assert "decktalk doctor" in named[0]["run"] and '["cache"]' in named[0]["run"]
    assert named[0]["if"] == restore["if"]


def test_the_scaffold_build_judges_a_release_after_it_is_cut() -> None:
    assert check.BY_NAME["scaffold"].when == ("schedule",)


# ---- the one row that buys speech ----------------------------------------------------------------

LIVE_NEED = "elevenlabs"
KEY_SECRET = "secrets.ELEVENLABS_API_KEY"
SPENDING_EVENTS = "(github.event_name == 'schedule' || github.event_name == 'workflow_dispatch')"
"""The two events a run may spend on, as the workflow's condition spells them."""


def test_the_live_row_gates_no_pull_request_and_no_push() -> None:
    """It spends money on every run, so it is planned weekly and by hand, exactly as the scaffold row is."""
    live = check.BY_NAME["live"]
    assert live.when == check.BY_NAME["scaffold"].when == ("schedule",)
    assert live.commands == (check.Suite(marker=tools.LIVE),)
    assert check.INSTALL in live.preparations


@pytest.mark.parametrize("when", ["pr", "main"])
def test_no_row_a_change_gates_on_runs_the_live_test_or_is_handed_a_key(when: str) -> None:
    gating = check.selected([], when)
    assert gating
    for group in gating:
        assert LIVE_NEED not in group.tools, group.name
        assert not [suite for suite in suites(group) if suite.marker == tools.LIVE], group.name
    assert not [row for row in check.legs(gating) if LIVE_NEED in row["tools"]]


def test_the_live_test_runs_in_the_live_row_and_in_no_other() -> None:
    rows = [group.name for group in check.GROUPS if any(suite.marker == tools.LIVE for suite in suites(group))]
    assert rows == ["live"]
    assert [group.name for group in check.GROUPS if LIVE_NEED in group.tools] == ["live"]


def test_the_key_reaches_one_step_which_runs_only_weekly_or_by_hand_for_the_row_that_needs_it() -> None:
    """Every workflow is read, so a second step that names the secret anywhere fails here."""
    holding = [
        step
        for path in sorted((REPO / ".github").rglob("*.yml"))
        for job in (yaml.safe_load(path.read_text(encoding="utf-8")).get("jobs") or {}).values()
        for step in job.get("steps", [])
        if KEY_SECRET in json.dumps(step)
    ]
    assert len(holding) == 1
    (step,) = holding
    assert step["env"]["ELEVENLABS_API_KEY"] == f"${{{{ {KEY_SECRET} }}}}"
    condition = " ".join(step["if"].split())
    assert condition == f"${{{{ contains(matrix.tools, '{LIVE_NEED}') && {SPENDING_EVENTS} }}}}"
    for path in sorted((REPO / ".github").rglob("*.yml")):
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert KEY_SECRET not in json.dumps(document.get("env") or {}), path.name
        for name, job in (document.get("jobs") or {}).items():
            assert KEY_SECRET not in json.dumps(job.get("env") or {}), (path.name, name)


def test_every_leg_still_runs_its_group_when_the_spending_step_is_skipped() -> None:
    """The two steps that run a group are each other's complement, so no leg passes having run nothing."""
    running = [step for step in steps() if step.get("run", "").endswith('check.py --group "$GROUP"')]
    plain = [step for step in running if KEY_SECRET not in json.dumps(step) and "contains" in step.get("if", "")]
    assert len(plain) == 1
    condition = " ".join(plain[0]["if"].split())
    assert condition == (
        f"${{{{ !contains(matrix.tools, '{LIVE_NEED}') "
        "|| (github.event_name != 'schedule' && github.event_name != 'workflow_dispatch') }}"
    )


# ---- one row per contract ------------------------------------------------------------------------


HOOKS = REPO / ".pre-commit-config.yaml"


def hook_entries() -> dict[str, str]:
    """Every local hook of the hooks config, by id, with the command it runs."""
    config = yaml.safe_load(HOOKS.read_text(encoding="utf-8"))
    return {hook["id"]: hook["entry"] for repo in config["repos"] if repo["repo"] == "local" for hook in repo["hooks"]}


def test_the_lint_row_runs_the_hooks_and_nothing_else() -> None:
    """A rule the row ran beside the hooks would pass a commit and fail CI."""
    assert check.BY_NAME["lint"].commands == (check.Run(("prek", "run", "--all-files", "--show-diff-on-failure")),)


@pytest.mark.parametrize(
    "rule",
    ["ruff check", "ruff format", "biome", "ty check", "uv lock --check", "zizmor", "tests/house_rules.py"],
)
def test_every_lint_rule_is_a_hook(rule: str) -> None:
    assert [hook for hook, entry in hook_entries().items() if rule in entry], f"no hook runs {rule}"


def test_the_house_rules_run_in_a_hook_and_in_no_row() -> None:
    rows = [group.name for group in check.GROUPS for suite in suites(group) if suite.marker == tools.LINT]
    assert rows == []


def test_every_hook_that_enters_the_environment_refuses_to_change_the_lock() -> None:
    """A commit never rewrites uv.lock, so a hook runs `uv run --locked` and the lock hook only checks."""
    entries = hook_entries()
    through_uv = {hook: entry for hook, entry in entries.items() if entry.startswith("uv ")}
    assert set(entries) - set(through_uv) == {"biome-check"}
    lock = through_uv.pop("uv-lock")
    assert lock == "uv lock --check"
    assert all(entry.startswith("uv run --locked ") for entry in through_uv.values()), through_uv


def test_every_hook_starts_a_program_every_platform_can_run() -> None:
    """npm writes `node_modules/.bin/<tool>` as a sh script on Windows, which a Windows commit cannot run."""
    assert not [hook for hook, entry in hook_entries().items() if "node_modules/.bin/" in entry]


@pytest.mark.parametrize("marker", tools.BUILT)
def test_a_suite_that_reads_a_build_runs_in_one_row_right_after_the_build(marker: str) -> None:
    rows = [group for group in check.GROUPS if any(suite.marker == marker for suite in suites(group))]
    assert [group.name for group in rows] == ["wheel"]
    [wheel] = rows
    assert wheel.commands[0] == check.Run((*check.PYTHON, "-m", "build", "--no-isolation"))
    assert wheel.commands[1] == check.Suite(marker=marker)


def test_only_the_unit_floors_and_scaffold_rows_run_in_parallel() -> None:
    """Scaffold is the one tool row whose tests are whole builds, each its own work, so it spreads them too."""
    parallel = [group.name for group in check.GROUPS for suite in suites(group) if suite.parallel]
    assert parallel == ["unit", "floors", "scaffold"]


def test_the_floors_row_runs_the_suite_in_the_environment_solved_at_the_lowest_versions() -> None:
    floors = check.BY_NAME["floors"]
    assert floors.inside == check.IN_FLOORS
    assert floors.commands == (check.Suite(parallel=True),)
    assert floors.preparations == check.NEEDS["floors"].prepare
    assert {"floors", "network"} <= set(floors.tools)
    assert "pr" in floors.when


def floors() -> dict[str, Version]:
    """Every direct dependency with a floor, runtime and dev group alike, by name, with its floor.

    A requirement with no `>=` names no floor, such as `hatchling`, whose floor has its one home in
    `[build-system]`.
    """
    lines = [*manifest()["project"]["dependencies"], *manifest()["dependency-groups"]["dev"]]
    found = {}
    for line in lines:
        requirement = Requirement(line)
        named = [Version(spec.version) for spec in requirement.specifier if spec.operator == ">="]
        if named:
            [found[requirement.name]] = named
    return found


def test_every_direct_dependency_names_a_floor_or_leaves_it_to_the_build_system() -> None:
    """A dependency with no floor installs at its first release in the floors environment, which judges nothing."""
    lines = [*manifest()["project"]["dependencies"], *manifest()["dependency-groups"]["dev"]]
    assert {Requirement(line).name for line in lines} - set(floors()) == {"hatchling"}


def test_the_floors_environment_holds_every_direct_dependency_at_its_floor() -> None:
    """The floors row judges a floor only while the release it installs is the floor itself.

    The installed version is the floor: `>=9.1` holds 9.1.0 and refuses 9.1.1 and 9.2.0, so a floor
    written with fewer parts, `>=9`, is refused too, and so is a floor that names a release PyPI
    never had or yanked. Every floor names a release an installer installs. The test reads the
    environment it runs in, so it judges in the floors row and is skipped in every other.
    """
    if Path(sys.prefix).name != check.FLOORS_ENVIRONMENT:
        pytest.skip("this run is not in the floors environment, and the floors row runs this test there")
    moved = [
        f"{name} {metadata.version(name)} for the floor {floor}"
        for name, floor in floors().items()
        if Version(metadata.version(name)) != floor
    ]
    assert moved == []


# ---- a suite the run named fails when its tool is missing -----------------------------------------
#
# The rows above fetch every tool before a suite starts, and `tests/support/tools.py` is what makes a
# suite that still finds no tool fail rather than skip, so the two halves of the promise sit together.


def doctor_reports(monkeypatch: pytest.MonkeyPatch, rows: list[dict[str, object]]) -> None:
    """Make `decktalk doctor --json` answer with these tool rows and nothing else."""

    def run(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args=(), returncode=0, stdout=json.dumps({"tools": rows}), stderr="")

    monkeypatch.setattr(tools.subprocess, "run", run)


@pytest.mark.parametrize(
    ("rows", "wanted", "missing"),
    [
        pytest.param(
            [{"tool": "chromium", "version": None}, {"tool": "ffmpeg", "version": "8.1.2"}],
            ("chromium", "ffmpeg"),
            ["chromium"],
            id="reported with no version",
        ),
        pytest.param([], ("ffmpeg",), ["ffmpeg"], id="never named"),
        pytest.param(
            [{"tool": "chromium", "version": "153"}, {"tool": "ffmpeg", "version": "8.1.2"}],
            ("chromium", "ffmpeg"),
            [],
            id="every tool held",
        ),
    ],
)
def test_a_tool_is_missing_exactly_when_doctor_cannot_vouch_for_it(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    rows: list[dict[str, object]],
    wanted: tuple[str, ...],
    missing: list[str],
) -> None:
    doctor_reports(monkeypatch, rows)
    assert tools.missing(wanted, tmp_path) == missing


def test_a_missing_tool_fails_the_run_and_names_the_command_that_fetches_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    doctor_reports(monkeypatch, [{"tool": "chromium", "version": "153"}])
    with pytest.raises(pytest.fail.Exception, match="ffmpeg") as failed:
        tools.require(("chromium", "ffmpeg"), tmp_path)
    assert tools.FETCH in str(failed.value)


def test_a_named_suite_whose_fixture_finds_no_tool_fails_rather_than_skips(pytester: pytest.Pytester) -> None:
    """The collection hook admits a marked test only when the run named its marker, so the fixture fails it."""
    pytester.makepyfile(
        """
        import pytest

        from support.tools import absent

        @pytest.fixture
        def page():
            pytest.fail(absent("chromium", "no executable"))

        @pytest.mark.browser
        def test_a_page(page):
            pass
        """
    )
    result = pytester.runpytest_inprocess("-p", "no:cacheprovider")
    result.assert_outcomes(errors=1)
    result.stdout.fnmatch_lines(["*chromium is not usable on this machine*decktalk install*"])


def test_biome_json_names_the_schema_of_the_biome_package_json_pins() -> None:
    """Biome is pinned once, in `package.json`, and a schema of another release validates other rules."""
    pinned = json.loads((REPO / "package.json").read_text(encoding="utf-8"))["devDependencies"]["@biomejs/biome"]
    schema = json.loads((REPO / "biome.json").read_text(encoding="utf-8"))["$schema"]
    assert schema == f"https://biomejs.dev/schemas/{pinned}/schema.json"
