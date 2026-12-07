"""The three commands about this machine, driven through the real parser against a faked machine."""

from __future__ import annotations

import json
import subprocess

import pytest

from decktalk.cli import machine as commands
from decktalk.findings import Threshold

from .conftest import ANSWERS, Fake, finding

MISSING = ANSWERS["doctor"].model_copy(update={"ok": False, "findings": (finding(),)})
"""A doctor that found a tool missing, which it exits 1 for and offers to fix."""


def test_init_writes_the_project_and_reports_what_it_chose(run, machine, monkeypatch, tmp_path) -> None:
    made = Fake()
    monkeypatch.setattr(commands.machines, "init", lambda *args, **keywords: _record(made, *args, **keywords))
    machine()
    ran = run("--no-input", "init", str(tmp_path / "demo"))
    assert ran.exit_code == 0
    assert made.called("init")["skills"] is True
    assert "Wrote" in ran.out


def _record(fake: Fake, *args: object, **keywords: object) -> object:
    """Stand in for the one module function `init` calls, and answer with a real result."""
    fake.calls.append(("init", args, keywords))
    return ANSWERS["init"]


def test_init_takes_the_flags_it_was_given_over_the_defaults(run, machine, monkeypatch, tmp_path) -> None:
    made = Fake()
    monkeypatch.setattr(commands.machines, "init", lambda *args, **keywords: _record(made, *args, **keywords))
    machine()
    run("--no-input", "init", str(tmp_path / "demo"), "--name", "lesson", "--example", "lesson", "--no-skills")
    asked = made.called("init")
    assert asked["name"] == "lesson"
    assert asked["example"] == "lesson"
    assert asked["skills"] is False


def test_init_into_a_directory_that_holds_files_refuses_and_names_overwrite(run, machine, tmp_path) -> None:
    (tmp_path / "already.txt").write_text("here", encoding="utf-8")
    machine()
    ran = run("init", str(tmp_path))
    assert ran.exit_code == 2
    assert "error[APPROVAL]" in ran.err
    assert "--overwrite" in ran.err


def test_install_fetches_and_reports_the_cache(run, machine, answers) -> None:
    made = machine(install=answers["install"])
    ran = run("install")
    assert ran.exit_code == 0
    assert "cache" in ran.out
    assert made.called("install")


def test_install_asks_before_a_password_is_asked_for(run, machine, answers, monkeypatch) -> None:
    monkeypatch.setattr(commands.machines, "asks_for_password", lambda: True)
    made = machine(install=answers["install"])
    ran = run("install", stdin="n\n", tty=True)
    assert "asks for your password. Carry on?" in ran.err
    assert ran.exit_code == 2 and "error[APPROVAL]" in ran.err
    assert not made.calls


def test_install_asks_root_nothing_because_root_is_asked_for_no_password(run, machine, answers, monkeypatch) -> None:
    """Root on Linux on a terminal was asked to agree to a password prompt that root never sees."""
    monkeypatch.setattr(commands.machines, "installs_system_libraries", lambda: True)
    monkeypatch.setattr(commands.machines.os, "geteuid", lambda: 0, raising=False)
    made = machine(install=answers["install"])
    ran = run("install", stdin="n\n", tty=True)
    assert "Carry on?" not in ran.err, ran.err
    assert ran.exit_code == 0
    assert made.called("install")


def test_doctor_reports_the_machine_and_fetches_nothing(run, machine, answers) -> None:
    made = machine(doctor=answers["doctor"])
    ran = run("doctor")
    assert ran.exit_code == 0
    assert "threshold" in made.called("doctor")
    assert "Python" in ran.out


def test_doctor_is_judged_by_the_threshold_its_flags_name(run, machine) -> None:
    """The machine is handed the session's threshold, so `ok` and the exit code agree on doctor too."""
    made = machine(doctor=MISSING)
    ran = run("doctor", "--json", "--fail-on", "never")
    assert made.called("doctor")["threshold"] == Threshold(stop_on=None)
    assert ran.exit_code == 0
    assert json.loads(ran.out)["ok"] is True


def test_doctor_fetches_nothing_without_a_terminal_and_without_the_flag(run, machine) -> None:
    made = machine(doctor=MISSING, install=None)
    ran = run("doctor")
    assert ran.exit_code == 1
    assert [name for name, _, _ in made.calls] == ["doctor"]


def test_doctor_fix_installs_in_this_process_and_reads_the_machine_again(run, machine) -> None:
    made = machine(doctor=MISSING, install=None)
    run("doctor", "--fix")
    assert [name for name, _, _ in made.calls] == ["doctor", "install", "doctor"]


def test_doctor_fix_starts_no_process(run, machine, monkeypatch: pytest.MonkeyPatch) -> None:
    """A second interpreter would import `decktalk` from the directory it stands in, which may be a stranger's."""
    started: list[object] = []
    monkeypatch.setattr(subprocess, "Popen", lambda *args, **_: started.append(args))
    made = machine(doctor=MISSING, install=None)
    run("doctor", "--fix")
    assert made.called("install")
    assert not started, f"doctor --fix started a process: {started}"


def test_doctor_help_says_when_it_fetches(run) -> None:
    """The help is the contract a person reads first, so it names the offer a terminal makes and the flags."""
    said = " ".join(run("doctor", "--help").out.split())
    assert "fetches nothing, and writes nothing" not in said, said
    assert "offers once to fetch what is missing" in said, said
    assert "--fix fetches it without asking, under --json or --no-input too" in said, said
    assert "--no-input and --json without --fix" in said, said


@pytest.mark.parametrize("flag", ["--json", "--no-input"])
def test_doctor_fix_fetches_under_json_and_no_input_as_its_help_says(run, machine, flag: str) -> None:
    made = machine(doctor=MISSING, install=None)
    run(flag, "doctor", "--fix")
    assert [name for name, _, _ in made.calls] == ["doctor", "install", "doctor"]


# ---- the packaged project init writes -------------------------------------------------------------


def test_init_on_a_terminal_taking_every_default_writes_the_starter(run, tmp_path) -> None:
    """The README's second line, run by a person who presses Enter at each prompt, makes a project."""
    ran = run("init", str(tmp_path / "tty-lesson"), stdin="\n\n\n", tty=True)
    assert ran.exit_code == 0, ran.err
    assert "Example (starter, lesson, interview, motion) [starter]" in ran.err
    assert (tmp_path / "tty-lesson" / "decktalk.toml").is_file()
    assert "from the starter example" in ran.out


def test_init_takes_the_starter_by_name(run, tmp_path) -> None:
    """The name the report prints is a name the flag takes."""
    ran = run("--no-input", "init", str(tmp_path / "named"), "--example", "starter", "--no-skills")
    assert ran.exit_code == 0, ran.err
    assert "from the starter example" in ran.out


def test_init_refuses_an_example_nobody_ships_as_a_refused_command_line(run, tmp_path) -> None:
    """A wrong flag value is a refused command line, exit 2, naming the examples there are."""
    ran = run("--no-input", "init", str(tmp_path / "wrong"), "--example", "product")
    assert ran.exit_code == 2
    assert "error[USAGE]" in ran.err
    assert "starter, lesson, interview, motion" in ran.err
    assert not (tmp_path / "wrong").exists()


def test_init_help_names_only_the_examples_that_exist(run) -> None:
    shown = run("init", "--help").out
    assert "starter, lesson, interview, motion" in " ".join(shown.split())
    assert "reserved" not in shown
    assert "product" not in shown


def test_init_on_a_terminal_asks_again_until_the_example_is_one_there_is(run, tmp_path) -> None:
    ran = run("init", str(tmp_path / "again"), stdin="\nproduct\nlesson\n\n", tty=True)
    assert ran.exit_code == 0, ran.err
    assert "from the lesson example" in ran.out


@pytest.mark.parametrize(
    ("name", "next_step"),
    [
        ("starter", "decktalk build --no-spend\n"),
        ("motion", "decktalk build --no-spend --set record.programs=run\n"),
    ],
)
def test_init_names_a_next_step_that_builds_the_project_it_wrote(run, tmp_path, name: str, next_step: str) -> None:
    """A project that names a program builds only with programs allowed, so its next step says so."""
    ran = run("--no-input", "init", str(tmp_path / name), "--example", name, "--no-skills")
    assert ran.exit_code == 0, ran.err
    assert f"&& {next_step}" in ran.out
