"""The watch loop: what it rebuilds when a file is saved, and what it never does."""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

import pytest

from decktalk.cli import watch
from decktalk.cli.session import Globals, Session
from decktalk.errors import Cancelled, ErrorCode, InputError
from decktalk.project import Project
from decktalk.results import (
    UNPRICED,
    BuildResult,
    SectionKind,
    SectionStatus,
    ServeResult,
    StatusResult,
    TakeState,
    TurnStatus,
)
from decktalk.stages.narrate.state import CHANGED, HELD
from support.costs import a_cost

from .conftest import Fake

BUILT = BuildResult(ok=True, run="r", stages=(), spend=False, cost=a_cost(), elapsed_seconds=1.0)


class Origin:
    """A local origin that is already there, which is what the loop starts before it builds."""

    result = ServeResult(ok=True, run="r", url="http://127.0.0.1:8000", port=8000)

    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        """Stop serving, which the loop does however it ends."""
        self.closed = True


def session() -> Session:
    """One session with no terminal, which is what a watch loop under test writes through."""
    return Session(Globals(quiet=True), command="build")


def test_the_loop_serves_builds_once_and_never_voices(monkeypatch) -> None:
    monkeypatch.setattr(watch.time, "sleep", _stop)
    origin = Origin()
    project = Fake(serve=origin, build=BUILT, status=_status(), authored_files=())
    built = watch.loop(session(), project.project())
    assert built is BUILT
    assert project.called("build")["spend"] is False
    assert origin.closed


def test_a_rebuild_stopped_by_an_interrupt_ends_the_loop_as_the_interrupt_does(monkeypatch) -> None:
    """An interrupted narrate reaches the loop as `Cancelled`, which ends the watch rather than escaping it."""

    def interrupted(_seconds: float) -> None:
        raise Cancelled("The run was interrupted.")

    monkeypatch.setattr(watch.time, "sleep", interrupted)
    origin = Origin()
    project = Fake(serve=origin, build=BUILT, status=_status(), authored_files=())
    assert watch.loop(session(), project.project()) is BUILT
    assert origin.closed


@pytest.mark.parametrize("stop", [Cancelled("The run was interrupted."), KeyboardInterrupt()])
def test_a_first_build_stopped_by_an_interrupt_ends_the_loop_as_a_rebuild_does(stop, capsys) -> None:
    """The first build sits under the same handling as every rebuild: it says "Stopped." and closes the origin."""
    origin = Origin()
    project = Fake(serve=origin, build=stop, status=_status(), authored_files=())
    built = watch.loop(Session(Globals(), command="build"), project.project())
    assert built.ok is False
    assert built.error is not None
    assert built.error.code is ErrorCode.CANCELLED
    assert "Stopped." in capsys.readouterr().err
    assert origin.closed


class Saving(Fake):
    """A project whose builds each run a step of their own, which is how a test saves a file mid-build."""

    def __init__(self, during: list[Callable[[], object]], **answers: object) -> None:
        super().__init__(**answers)
        self.during = during

    def reload(self) -> Project:
        """The project read again, which is this same fake because its answers do not change."""
        return self.project()

    def authored_files(self) -> tuple[Path, ...]:
        """Every file under the root, read afresh each time as the real project reads them."""
        return tuple(self.root.iterdir())

    def build(self, **keywords: object) -> BuildResult:
        self.calls.append(("build", (), keywords))
        if self.during:
            self.during.pop(0)()
        return BUILT


def _builds(project: Fake) -> int:
    """How many builds the loop asked the project for."""
    return sum(name == "build" for name, _, _ in project.calls)


def _two_pauses(monkeypatch) -> None:
    """Let the loop read the tree twice after its first build, and stop it at the third pause."""
    pauses = iter((None, None))

    def pause(_seconds: float) -> None:
        if next(pauses, _stop) is _stop:
            raise KeyboardInterrupt

    monkeypatch.setattr(watch.time, "sleep", pause)


def test_a_file_saved_during_the_first_build_is_rebuilt(monkeypatch, tmp_path) -> None:
    """The first build read the page before the save, so the film it made is of the page as it was."""
    page = tmp_path / "slides.html"
    page.write_text("one", encoding="utf-8")
    os.utime(page, (1, 1))
    _two_pauses(monkeypatch)
    project = Saving([lambda: os.utime(page, (2, 2))], serve=Origin(), status=_status(), sections_touching=(2,))
    project.root = tmp_path
    watch.loop(session(), project.project())
    assert _builds(project) == 2
    assert [keywords["only"] for name, _, keywords in project.calls if name == "build"] == [None, (2,)]


def test_a_save_s_stale_takes_are_read_before_its_rebuild(monkeypatch, tmp_path) -> None:
    """The rebuild's unpaid narrate indexes a placeholder over a stale take, so reading afterwards finds none."""
    page = tmp_path / "slides.html"
    page.write_text("one", encoding="utf-8")
    os.utime(page, (1, 1))
    _two_pauses(monkeypatch)
    project = Saving([lambda: os.utime(page, (2, 2))], serve=Origin(), status=_status(), sections_touching=(2,))
    project.root = tmp_path
    watch.loop(session(), project.project())
    after_the_save = [name for name, _, _ in project.calls if name in ("status", "build")][1:]
    assert after_the_save == ["status", "build"]


def test_a_file_deleted_after_a_build_is_rebuilt(monkeypatch, tmp_path) -> None:
    """A page that is gone changes the film as much as a page that was edited."""
    page = tmp_path / "slides.html"
    page.write_text("one", encoding="utf-8")
    project = Saving([], serve=Origin(), status=_status(), sections_touching=())
    project.root = tmp_path
    seen: list[int] = []

    def pause(_seconds: float) -> None:
        seen.append(_builds(project))
        if len(seen) == 1:
            page.unlink()
        if len(seen) == 3:
            raise KeyboardInterrupt

    monkeypatch.setattr(watch.time, "sleep", pause)
    watch.loop(session(), project.project())
    assert seen == [1, 2, 2]


def test_a_refused_rebuild_is_reported_and_the_loop_keeps_watching(monkeypatch, capsys) -> None:
    monkeypatch.setattr(watch.time, "sleep", _stop)
    project = Fake(serve=Origin(), build=InputError("script.md is not there."), status=_status(), authored_files=())
    built = watch.loop(session(), project.project())
    assert built.ok is False
    assert "error[INPUT]" in capsys.readouterr().err
    assert built.cost == UNPRICED
    assert all(name != "price" for name, _, _ in project.calls), "a refused rebuild was priced"


def test_a_selection_the_project_refuses_ends_the_loop_before_it_serves(monkeypatch) -> None:
    """The one selection rule holds for the loop too, so it neither serves nor watches a section that is not there."""
    monkeypatch.setattr(watch.time, "sleep", _stop)
    refused = InputError("no section carries the number 99, so the run would select nothing.")
    project = Fake(select=refused, serve=Origin(), build=BUILT, status=_status(), authored_files=())
    with pytest.raises(InputError):
        watch.loop(session(), project.project(), only=(99,))
    assert [name for name, _, _ in project.calls] == ["select"]


def test_a_saved_file_names_the_sections_it_touches(tmp_path) -> None:
    project = Fake()
    project.answers["sections_touching"] = (2,)
    assert watch._touched(project.project(), [tmp_path / "script.md"]) == (2,)


def test_a_saved_file_that_touches_nothing_named_rebuilds_everything(tmp_path) -> None:
    project = Fake()
    project.answers["sections_touching"] = ()
    assert watch._touched(project.project(), [tmp_path / "decktalk.toml"]) is None


def test_the_loop_stamps_the_files_the_project_says_an_author_edits(tmp_path) -> None:
    """A file removed between the listing and its stat is left out rather than stopping the loop."""
    (tmp_path / "script.md").write_text("one", encoding="utf-8")
    project = Fake(authored_files=(tmp_path / "script.md", tmp_path / "gone.md"))
    assert set(watch._stamps(project.project())) == {tmp_path / "script.md"}


def test_a_stale_take_is_named_with_the_command_that_voices_it(capsys, tmp_path) -> None:
    project = Fake(status=_status(stale=True))
    project.root = tmp_path
    made = Session(Globals(), command="build")
    watch._stale(made, project.project())
    said = capsys.readouterr().err
    assert "has a stale voiced take" in said
    assert "decktalk narrate --section 2 --spend" in said


def test_a_voice_change_is_announced_with_the_row_s_reason(capsys, tmp_path) -> None:
    """The row says why its take is stale, so the line names the input that moved rather than guessing."""
    project = Fake(status=_status(stale=True))
    project.root = tmp_path
    watch._stale(Session(Globals(), command="build"), project.project())
    said = capsys.readouterr().err
    assert f"because {CHANGED}." in said


def test_one_stale_turn_of_a_dialogue_is_named_with_the_command_that_voices_it_alone(capsys, tmp_path) -> None:
    """A save that moved one turn of a dialogue leaves one take behind, so the hint buys that turn and nothing else."""
    turns = (
        TurnStatus(turn=1, voice="narrator", take_state=TakeState.VOICED, take_reason=HELD),
        TurnStatus(turn=2, voice="guest", take_state=TakeState.STALE, take_reason=CHANGED),
    )
    project = Fake(status=_status(stale=True, turns=turns))
    project.root = tmp_path
    watch._stale(Session(Globals(), command="build"), project.project())
    said = capsys.readouterr().err
    assert f"Turn 2 of section 2, which guest reads, has a stale voiced take, because {CHANGED}." in said
    assert "decktalk narrate --turn 2.2 --spend" in said


def test_two_stale_turns_of_a_dialogue_are_named_by_their_section(capsys, tmp_path) -> None:
    turns = tuple(
        TurnStatus(turn=number, voice="narrator", take_state=TakeState.STALE, take_reason=CHANGED) for number in (1, 2)
    )
    project = Fake(status=_status(stale=True, turns=turns))
    project.root = tmp_path
    watch._stale(Session(Globals(), command="build"), project.project())
    assert "decktalk narrate --section 2 --spend" in capsys.readouterr().err


def test_a_current_take_is_not_announced(capsys, tmp_path) -> None:
    project = Fake(status=_status(stale=False))
    project.root = tmp_path
    watch._stale(Session(Globals(), command="build"), project.project())
    assert "stale" not in capsys.readouterr().err


def _stop(_seconds: float) -> None:
    """Stand in for the pause between two readings, and stop the loop on the first one."""
    raise KeyboardInterrupt


def _status(*, stale: bool = False, turns: tuple[TurnStatus, ...] = ()) -> StatusResult:
    """What `status` answers with, with one section whose take is stale when a test asks for one."""
    return StatusResult(
        ok=True,
        run="r",
        name="demo",
        script=Path("script.md"),
        cues_file=Path("cues.json"),
        sections=(
            SectionStatus(
                section=2,
                key="02",
                kind=SectionKind.PAGE,
                source="deck/index.html",
                take_state=TakeState.STALE if stale else TakeState.VOICED,
                take_reason=CHANGED if stale else HELD,
                turns=turns,
                voices=("narrator",),
                recorded=True,
                assembled=True,
                recording_stale=False,
            ),
        ),
        voices=(),
    )
