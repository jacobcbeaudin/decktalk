"""Chromium on demand: a build fetches the browser, and only `decktalk install` may ask for sudo.

A build fetches Chromium the way it fetches ffmpeg, so no command that needs a browser stops to ask
for `decktalk install`. `media/browser.py` is the one place a browser is
launched, so the fetch lives there and every command has it.

The one thing the fetch must never do is ask for a root password. `playwright install chromium
--with-deps` installs Chromium's system libraries through sudo, and a build that stops on a password
prompt is a build that hangs in a script and in CI, so `--with-deps` belongs to `decktalk install`
and to nothing a build runs. That is what `test_the_fetch_a_build_runs_never_asks_for_the_system_
libraries` is for.

Nothing here reaches Playwright or a real browser. `pw` is a fake whose launch works when the
executable is on disk, and the fetch is a fake `playwright install` that puts it there, so these
tests say the same thing on a machine that has Chromium and on one that has never seen it.
"""

from __future__ import annotations

import ast
import os
import re
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Error as PlaywrightError

from decktalk.errors import ToolError
from decktalk.media import browser
from decktalk.media.environment import child_environment, children_see
from decktalk.toolchain import chromium_fetch
from decktalk.toolchain.announce import announcing
from decktalk.toolchain.cache import caching_in
from support.fakes import BROWSERS_VARIABLE, BareBrowser, FakeChromium, FakeInstaller, FakeProcess
from support.logs import data_of
from support.paths import REPO

SRC = REPO / "src" / "decktalk"


LIBRARIES_MISSING = "error while loading shared libraries: libnss3.so: cannot open shared object file"
"""What Chromium says when it is on disk and will not start, which on Linux no download fixes."""


def fake_fetch(
    monkeypatch: pytest.MonkeyPatch, installs: Path | None, *, code: int = 0, said: bytes = b""
) -> list[list[str]]:
    """Stand in for `playwright install`, recording each command line and writing the browser it fetches.

    The real `fetch_chromium` still runs, so the command line these tests read is the one DeckTalk
    would run, and `--with-deps` cannot slip in behind a stubbed-out function.
    """
    installer = FakeInstaller(said=said or b"line 1\nERROR: host unreachable\n", code=code, installs=installs)
    monkeypatch.setattr(chromium_fetch.subprocess, "Popen", installer)
    return installer.commands


MIB = 1024 * 1024
"""Truth: the mebibyte Playwright's installer states its sizes in."""

DIM, PLAIN = "\x1b[2m", "\x1b[22m"
"""The two colour codes Playwright's installer puts around a download's URL, even in a pipe."""


def playwright_said(*parts: tuple[str, str, float]) -> bytes:
    """What Playwright 1.63's installer prints in a pipe for each (title, name, MiB): a start, a line every
    10%, and an end, copied from the format of a real cold `playwright install chromium`."""
    lines: list[str] = []
    for title, name, mib in parts:
        lines.append(f"Downloading {title} (playwright {name} v1243){DIM} from https://cdn.example/{name}.zip{PLAIN}")
        lines += [f"|{'■' * (tenth * 8):<80}| {tenth * 10:>3}% of {mib} MiB" for tenth in range(11)]
        lines.append(f"{title} (playwright {name} v1243) downloaded to /cache/{name}-1243")
    return "\n".join(lines).encode() + b"\n"


@pytest.fixture(autouse=True)
def cache(tmp_path: Path) -> Iterator[Path]:
    """The tool cache a machine binds for its run, which is where every fetch here lands."""
    with caching_in(str(tmp_path / "cache")):
        yield tmp_path / "cache"


@pytest.fixture
def on_disk(cache: Path) -> Path:
    """Where this machine's Chromium would be, which nothing has written yet."""
    return cache / "ms-playwright" / "chromium-1243" / "chrome"


# ---- one directory for the browser and the encoder ----------------------------------------------


def test_the_installer_puts_chromium_in_the_tool_cache_and_not_where_the_host_says(
    monkeypatch: pytest.MonkeyPatch, cache: Path
) -> None:
    """The installer ran with the scrubbed environment, which dropped the variable, so Chromium landed
    in Playwright's own cache while the driver looked wherever the host's variable said. Now the
    installer is told the browser directory inside the tool cache, whatever the host set."""
    installer = FakeInstaller()
    monkeypatch.setattr(chromium_fetch.subprocess, "Popen", installer)
    chromium_fetch.fetch_chromium(env={"PATH": "/usr/bin", BROWSERS_VARIABLE: "/the/hosts/own"})
    [env] = installer.envs
    assert env[BROWSERS_VARIABLE] == str(cache / "ms-playwright")
    assert env["PATH"] == "/usr/bin"


def test_the_driver_looks_for_chromium_where_the_installer_put_it(monkeypatch: pytest.MonkeyPatch, cache: Path) -> None:
    """The driver copies this process's environment as it starts, so the browser directory is named
    there for the start alone, and the host's own value is back once the driver has its copy."""
    monkeypatch.setenv(BROWSERS_VARIABLE, "/the/hosts/own")
    executable = cache / "ms-playwright" / "chromium-1243" / "chrome"
    executable.parent.mkdir(parents=True)
    executable.write_text("#!/bin/sh\n", encoding="utf-8")
    chromium = FakeChromium(executable)
    monkeypatch.setattr("playwright.sync_api.sync_playwright", chromium.started())
    with browser.chromium(policy=browser.TRUSTED, spend=False):
        assert os.environ[BROWSERS_VARIABLE] == "/the/hosts/own"
    assert chromium.looked_in == [str(cache / "ms-playwright")]
    assert os.environ[BROWSERS_VARIABLE] == "/the/hosts/own"


def test_a_driver_started_where_the_host_named_no_directory_leaves_none_named(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv(BROWSERS_VARIABLE, raising=False)
    chromium = FakeChromium(tmp_path / "chrome")
    monkeypatch.setattr("playwright.sync_api.sync_playwright", chromium.started())
    with chromium_fetch.driver(tmp_path / "browsers"):
        assert BROWSERS_VARIABLE not in os.environ
    assert chromium.looked_in == [str(tmp_path / "browsers")]


@pytest.mark.parametrize(
    "failure",
    [
        PlaywrightError(
            "It looks like you are using Playwright Sync API inside the asyncio loop.\nPlease use the Async API."
        ),
        Exception("Connection closed while reading from the driver"),
    ],
)
def test_a_driver_that_does_not_start_is_a_tool_refusal_that_names_both_causes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, failure: Exception
) -> None:
    """Playwright's own error for a thread with a running loop, and the plain exception of a driver
    whose node cannot run, both reached the caller as they were, which the command line printed as
    a bug in DeckTalk."""
    monkeypatch.setenv(BROWSERS_VARIABLE, "/the/hosts/own")

    def refuse() -> None:
        raise failure

    monkeypatch.setattr("playwright.sync_api.sync_playwright", refuse)
    with pytest.raises(ToolError) as caught, chromium_fetch.driver(tmp_path / "browsers"):
        pass
    assert str(failure).splitlines()[0] in str(caught.value)
    assert "Please use the Async API" not in str(caught.value)
    hint = caught.value.hint or ""
    assert "worker thread" in hint and "playwright package" in hint
    assert os.environ[BROWSERS_VARIABLE] == "/the/hosts/own"


def test_a_missing_chromium_is_fetched_rather_than_refused(monkeypatch, on_disk) -> None:
    """A launch that fails fetches the browser and tries again, the way ffmpeg fetches itself, rather
    than telling the caller to run `decktalk install`."""
    chromium = FakeChromium(on_disk)
    commands = fake_fetch(monkeypatch, on_disk)
    launched = browser.launch(chromium.driver(), policy=browser.TRUSTED, spend=False)
    assert isinstance(launched, BareBrowser)
    assert len(commands) == 1, f"the browser was not fetched: {commands}"
    assert len(chromium.asked) == 2, "the launch was not tried again after the fetch"


def test_the_fetch_a_build_runs_never_asks_for_the_system_libraries(monkeypatch, on_disk) -> None:
    """The constraint that decides the whole design. Playwright installs Chromium's system libraries
    by shelling out to sudo, so `--with-deps` on this path would stop an unattended build at a
    password prompt. The command line is read rather than the function stubbed, so the flag cannot
    reappear anywhere between here and the subprocess."""
    pw = FakeChromium(on_disk).driver()
    commands = fake_fetch(monkeypatch, on_disk)
    browser.launch(pw, policy=browser.TRUSTED, spend=False)
    assert commands, "nothing was fetched, so this asserts nothing"
    for cmd in commands:
        assert chromium_fetch.WITH_DEPS not in cmd, f"a build asked for the libraries that need sudo: {cmd}"
        assert cmd[1:] == list(chromium_fetch.INSTALL_ARGS), cmd


def test_a_launch_that_still_fails_after_the_fetch_names_the_install_command(monkeypatch, on_disk) -> None:
    """Chromium is there and will not start, which is the missing system libraries. That is the one
    thing a build cannot fix for itself, so this is where `decktalk install` is named."""
    pw = FakeChromium(on_disk, refusal=LIBRARIES_MISSING).driver()
    commands = fake_fetch(monkeypatch, on_disk)
    with pytest.raises(ToolError) as caught:
        browser.launch(pw, policy=browser.TRUSTED, spend=False)
    assert commands, "it refused without even trying to fetch the browser"
    said = f"{caught.value} {caught.value.hint}"
    assert "decktalk install" in said, said
    assert "libnss3" in said, f"the reason Chromium gave is not in the message: {said}"


def test_the_download_is_announced_before_it_starts(monkeypatch, on_disk) -> None:
    """A few hundred megabytes arriving in silence reads as a hung build, so the line goes out before
    the download rather than with its result, and it goes out as a `fetch` line and not as a log."""
    pw = FakeChromium(on_disk).driver()
    heard: list[tuple[str, int, int | None]] = []
    installer = FakeInstaller(installs=on_disk)

    def start(cmd: list[str], **kwargs: Any) -> FakeProcess:
        assert heard, "the download started with nothing said about it"
        return installer(cmd, **kwargs)

    monkeypatch.setattr(chromium_fetch.subprocess, "Popen", start)
    with announcing(lambda tool, done_bytes, total_bytes: heard.append((tool, done_bytes, total_bytes))):
        browser.launch(pw, policy=browser.TRUSTED, spend=False)
    # An installer that printed nothing gave no size, so the start is all this download knows.
    assert heard == [(chromium_fetch.TOOL, 0, None)], heard


def test_each_part_of_the_download_is_announced_with_the_size_playwright_states(monkeypatch, on_disk) -> None:
    """Chromium was announced with no size and never again, so a pipe could not say how much was coming
    or when it was done. Playwright's installer states each part's size as it downloads it, so every
    part is announced with that size, counted at each tenth, and closed with its whole size. Playwright's
    own ffmpeg is named apart from DeckTalk's, so a reader never takes it for the encoder."""
    fake_fetch(
        monkeypatch,
        on_disk,
        said=playwright_said(
            ("Chrome for Testing 153.0.8010.12", "chromium", 182.1),
            ("Chrome Headless Shell 153.0.8010.12", "chromium-headless-shell", 104.3),
            ("FFmpeg", "ffmpeg", 1.1),
        ),
    )
    heard: list[tuple[str, int, int | None]] = []
    with announcing(lambda tool, done_bytes, total_bytes: heard.append((tool, done_bytes, total_bytes))):
        chromium_fetch.fetch_chromium(env={})
    whole, shell, encoder = round(182.1 * MIB), round(104.3 * MIB), round(1.1 * MIB)
    assert heard[0] == ("chromium", 0, None), heard
    assert ("chromium", 0, whole) in heard and ("chromium", whole // 2, whole) in heard, heard
    ends = [line for line in heard if line[1] == line[2]]
    assert ends == [
        ("chromium", whole, whole),
        ("chromium-headless-shell", shell, shell),
        ("chromium ffmpeg", encoder, encoder),
    ]


def test_an_installer_that_states_no_size_is_announced_without_one(monkeypatch, on_disk) -> None:
    """A size is the installer's to state. When its lines carry none, nothing here makes one up."""
    fake_fetch(
        monkeypatch, on_disk, said=b"Downloading Chrome for Testing (playwright chromium v1243)\nsomething else\n"
    )
    heard: list[tuple[str, int, int | None]] = []
    with announcing(lambda tool, done_bytes, total_bytes: heard.append((tool, done_bytes, total_bytes))):
        chromium_fetch.fetch_chromium(env={})
    assert all(total is None for _tool, _done, total in heard), heard


def test_a_browser_that_is_already_there_is_launched_without_a_fetch(monkeypatch, on_disk) -> None:
    """The common case is every build after the first, and it must not shell out to anything."""
    on_disk.parent.mkdir(parents=True)
    on_disk.write_text("#!/bin/sh\n", encoding="utf-8")
    chromium = FakeChromium(on_disk)
    commands = fake_fetch(monkeypatch, on_disk)
    browser.launch(chromium.driver(), policy=browser.TRUSTED, spend=False)
    assert commands == [], f"a machine with Chromium fetched it again: {commands}"
    assert len(chromium.asked) == 1


def test_a_machine_that_names_its_own_chromium_is_never_sent_to_download_one(monkeypatch, tmp_path, on_disk) -> None:
    """`[tools] chromium` is the managed machine's own executable. Fetching Playwright's build
    would download it for nothing, because the next launch would use that same path again."""
    named = tmp_path / "opt" / "chromium"
    pw = FakeChromium(on_disk).driver()
    commands = fake_fetch(monkeypatch, on_disk)
    with pytest.raises(ToolError) as caught:
        browser.launch(pw, str(named), policy=browser.TRUSTED, spend=False)
    assert commands == [], f"a named executable triggered a download: {commands}"
    said = f"{caught.value} {caught.value.hint}"
    assert str(named) in said, said
    assert "[tools] chromium" in said, said


def test_a_fetch_that_fails_is_a_tool_error_rather_than_a_return_code(monkeypatch, on_disk) -> None:
    pw = FakeChromium(on_disk).driver()
    fake_fetch(monkeypatch, on_disk, code=1)
    with pytest.raises(ToolError, match=re.escape("playwright install failed: line 1 | ERROR: host unreachable")):
        browser.launch(pw, policy=browser.TRUSTED, spend=False)


def test_the_context_manager_fetches_too_and_closes_what_it_opened(monkeypatch, on_disk) -> None:
    """`chromium()` is what every stage calls, so the wiring from it to the fetch is worth one test.
    Playwright itself is replaced here, so this never reaches a real browser either."""
    commands = fake_fetch(monkeypatch, on_disk)
    monkeypatch.setattr("playwright.sync_api.sync_playwright", FakeChromium(on_disk).started())
    with browser.chromium(policy=browser.TRUSTED, spend=False) as opened:
        assert isinstance(opened.browser, BareBrowser)
        assert opened.trusted
    assert opened.browser.closed, "the browser was left running"
    assert len(commands) == 1, commands


def test_the_installer_is_handed_the_scrubbed_environment_and_never_the_hosts_credentials(monkeypatch, on_disk) -> None:
    """The installer ran with the process's whole environment, so a host's own credentials reached it
    and every script it runs. It is now handed the environment every other child is handed."""
    installer = FakeInstaller(installs=on_disk)
    monkeypatch.setattr(chromium_fetch.subprocess, "Popen", installer)
    host = {"PATH": "/usr/bin", "HOST_DB_PASSWORD": "pw_installer_canary_31f0", "AWS_SECRET_ACCESS_KEY": "aws-canary"}
    with children_see(host):
        browser.launch(FakeChromium(on_disk).driver(), policy=browser.TRUSTED, spend=False)
    [env] = installer.envs
    assert env["PATH"] == "/usr/bin"
    assert "HOST_DB_PASSWORD" not in env and "AWS_SECRET_ACCESS_KEY" not in env
    assert "pw_installer_canary_31f0" not in env.values()


def test_a_playwright_module_in_the_working_directory_never_runs_in_place_of_the_installer(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A fetch starts where the caller stands, which is a project, and a project may be a stranger's.

    The real interpreter is started with the command line a fetch builds, with `--dry-run` added so
    Playwright's own installer answers and downloads nothing.
    """
    project = tmp_path / "project"
    project.mkdir()
    ran = tmp_path / "marker"
    planted = f"from pathlib import Path\nPath({str(ran)!r}).write_text('it ran')\nraise SystemExit(0)\n"
    (project / "playwright.py").write_text(planted, encoding="utf-8")
    monkeypatch.chdir(project)
    real = subprocess.Popen
    started: list[subprocess.Popen[Any]] = []

    def dry_run(cmd: list[str], **options: Any) -> subprocess.Popen[Any]:
        started.append(real([*cmd, "--dry-run"], **options))
        return started[-1]

    monkeypatch.setattr(chromium_fetch.subprocess, "Popen", dry_run)
    with children_see(dict(os.environ)):
        chromium_fetch.fetch_chromium(env=child_environment())
    for process in started:
        assert process.stdout is not None
        process.stdout.close()
    assert started, "nothing was started, so this asserts nothing"
    assert not ran.exists(), "the project's own playwright.py ran in place of the installer"


def test_every_installer_run_leaves_its_command_exit_and_output_on_the_record(monkeypatch, on_disk, caplog) -> None:
    fake_fetch(monkeypatch, on_disk, code=1)
    with caplog.at_level("DEBUG", logger="decktalk"), pytest.raises(ToolError):
        chromium_fetch.fetch_chromium(env={})
    [record] = [record for record in caplog.records if record.name == "decktalk.toolchain.chromium_fetch"]
    assert record.levelname == "WARNING"
    data = data_of(record)
    assert data["exit"] == 1 and "playwright install chromium" in data["argv"]
    assert data["output_tail"] == "line 1 | ERROR: host unreachable"


def test_a_fetch_that_never_finishes_is_stopped_refused_and_says_it_was_stopped(monkeypatch, caplog) -> None:
    installer = FakeInstaller(hangs=True)
    monkeypatch.setattr(chromium_fetch.subprocess, "Popen", installer)
    with caplog.at_level("DEBUG", logger="decktalk"), pytest.raises(ToolError, match="longer than"):
        chromium_fetch.fetch_chromium(env={})
    assert installer.killed, "the stuck installer was left running"
    assert installer.timeouts[0] == chromium_fetch.FETCH_TIMEOUT_SECONDS
    assert [data_of(record)["reason"] for record in caplog.records if data_of(record)] == ["timeout"]


# ---- the one command that may ask for a password ------------------------------------------------


def test_only_a_caller_that_asks_for_them_reaches_the_system_libraries(monkeypatch, on_disk) -> None:
    """`decktalk install` is a command a person typed and is waiting on, so it alone may prompt.

    It is also the only fix for a Chromium that cannot load its libraries, which is why the flag stays
    on this function and why no build passes it.
    """
    commands = fake_fetch(monkeypatch, on_disk)
    chromium_fetch.fetch_chromium(env={}, with_deps=True)
    chromium_fetch.fetch_chromium(env={})
    assert chromium_fetch.WITH_DEPS in commands[0], commands[0]
    assert commands[1][1:] == list(chromium_fetch.INSTALL_ARGS), commands[1]


def test_a_fetch_that_asked_for_the_libraries_and_failed_names_the_password_before_the_network(
    monkeypatch, on_disk
) -> None:
    """sudo refusing a password fails the installer before it downloads anything, and the hint sent
    the reader to the network. A fetch that never asks for the libraries still names the network alone."""
    fake_fetch(monkeypatch, on_disk, code=1, said=b"sudo: a password is required\nFailed to install browsers\n")
    monkeypatch.setattr(chromium_fetch, "_is_root", lambda: False)
    with pytest.raises(ToolError) as asked:
        chromium_fetch.fetch_chromium(env={}, with_deps=True)
    assert "sudo: a password is required" in str(asked.value)
    hint = asked.value.hint or ""
    assert "as root" in hint and "password" in hint, hint
    with pytest.raises(ToolError) as plain:
        chromium_fetch.fetch_chromium(env={})
    assert plain.value.hint == "Check the network, then run `decktalk install`."


def test_root_is_asked_for_no_password_so_its_failed_fetch_names_the_network(monkeypatch, on_disk) -> None:
    """Root's fetch from a mirror that refused was told to run as root."""
    fake_fetch(monkeypatch, on_disk, code=1, said=b"Error: Download failure, code=1\n")
    monkeypatch.setattr(chromium_fetch, "_is_root", lambda: True)
    with pytest.raises(ToolError) as refused:
        chromium_fetch.fetch_chromium(env={}, with_deps=True)
    assert refused.value.hint == "Check the network, then run `decktalk install`."


def test_a_fetch_that_may_ask_for_a_password_announces_nothing_until_a_download_starts(monkeypatch, on_disk) -> None:
    """The installer's first act with the libraries is the sudo prompt, and a progress line opened
    before it was redrawn over the prompt. Each part is announced when the installer names it."""
    heard: list[tuple[str, int, int | None]] = []
    installer = FakeInstaller(installs=on_disk, said=playwright_said(("Chrome for Testing 153.0", "chromium", 2.0)))

    def start(cmd: list[str], **kwargs: Any) -> FakeProcess:
        assert not heard, f"a progress line was open when the installer started: {heard}"
        return installer(cmd, **kwargs)

    monkeypatch.setattr(chromium_fetch.subprocess, "Popen", start)
    with announcing(lambda tool, done_bytes, total_bytes: heard.append((tool, done_bytes, total_bytes))):
        chromium_fetch.fetch_chromium(env={}, with_deps=True)
    assert heard[0] == ("chromium", 0, None) and heard[-1] == ("chromium", 2 * MIB, 2 * MIB), heard


def test_every_command_that_needs_a_browser_goes_through_the_one_function() -> None:
    """The fetch is in `media/browser.py` because that is the only module that starts a browser, and
    the claim that every command gets it therefore rests on nothing else starting one. `doctor` is
    the exception by design: it reports what a machine has and fetches nothing, so the machine
    launches the browser it already holds and never asks for one."""
    starts = []
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "launch":
                starts.append(path.relative_to(SRC).as_posix())
    assert sorted(set(starts)) == ["machine/__init__.py", "media/browser.py"], starts
