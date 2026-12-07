"""The stage as a whole: what it refuses, what it measures, and what it repeats."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

import pytest

from decktalk.artifacts import CueTimes
from decktalk.errors import Cancelled, NotBuiltError
from decktalk.events import Event, StageProgress, Unit
from decktalk.findings import Code, Finding, Location, judge
from decktalk.inputs import Inputs
from decktalk.media.pagereport import MotionLane
from decktalk.pipeline import Stage
from decktalk.results import CueTime, SectionCues, Substitute, VerifyResult, Word
from decktalk.stages.verify import motion as verify_motion
from decktalk.stages.verify import verify
from support.pages import write_log
from support.takes import narrated

from .conftest import PAGES_TOML, SECTION_SECONDS, Measurements, opened

CUES = {1: {"1.1:a": 2.0}}
"""One cue, well inside its section."""


def measure(inputs: Inputs) -> VerifyResult:
    """Run the stage the way the facade would, on a run that read nothing."""
    with opened(inputs.root) as run:
        return verify(inputs, run)


# ---- what it refuses ------------------------------------------------------------------------------


def test_a_film_that_was_never_assembled_is_refused_with_the_stage_that_makes_it(
    assembled: Callable[..., Inputs],
) -> None:
    inputs = assembled(CUES)
    inputs.workspace.film.unlink()
    with pytest.raises(NotBuiltError) as refused:
        measure(inputs)
    assert "decktalk assemble" in (refused.value.hint or "")


def test_a_project_with_no_placements_and_no_section_files_is_refused(assembled: Callable[..., Inputs]) -> None:
    inputs = assembled(CUES)
    inputs.workspace.placements_path.unlink()
    for section in inputs.document.sections:
        inputs.workspace.section_video(section.key).unlink()
    with pytest.raises(NotBuiltError):
        measure(inputs)


def test_the_refusal_names_the_build_directory_the_project_chose(assembled: Callable[..., Inputs]) -> None:
    """The message spelled `build/final` whatever `[project] build` said."""
    inputs = assembled(CUES, toml=PAGES_TOML.replace('name = "t"', 'name = "t"\nbuild = "out"'))
    inputs.workspace.placements_path.unlink()
    for section in inputs.document.sections:
        inputs.workspace.section_video(section.key).unlink()
    with pytest.raises(NotBuiltError, match="^out/final holds no placements file"):
        measure(inputs)


# ---- what it measures -----------------------------------------------------------------------------


def test_the_result_carries_the_film_it_measured_and_how_long_it_runs(assembled: Callable[..., Inputs]) -> None:
    inputs = assembled(CUES)
    result = measure(inputs)
    assert result.film.as_posix() == "build/final/t.mp4"
    assert result.film_seconds == pytest.approx(2 * SECTION_SECONDS)
    assert result.elapsed_seconds >= 0


def test_every_section_gets_a_start_a_cut_and_a_cue_row(assembled: Callable[..., Inputs]) -> None:
    inputs = assembled(CUES)
    result = measure(inputs)
    assert [row.section for row in result.starts] == [1, 2]
    assert [row.section for row in result.cuts] == [1, 2]
    assert [row.cue for row in result.cues] == ["1.1:a"]


def test_a_run_that_names_one_section_measures_that_section_alone(assembled: Callable[..., Inputs]) -> None:
    inputs = assembled({1: {"1.1:a": 2.0}, 2: {"2.1:b": 2.0}})
    with opened(inputs.root) as run:
        result = verify(inputs, run, only=[2])
    assert [row.section for row in result.starts] == [2]
    assert [row.cue for row in result.cues] == ["2.1:b"]


def test_the_stage_writes_nothing_at_all(assembled: Callable[..., Inputs]) -> None:
    """`verify` is the one read-only stage, so its result declares no written files."""
    inputs = assembled(CUES)
    assert "written" not in measure(inputs).model_dump()


# ---- what it repeats ------------------------------------------------------------------------------


def test_a_recording_logs_own_judgement_is_reported_again(assembled: Callable[..., Inputs]) -> None:
    """A page that threw is still a finding after the build that recorded it, and after a rebuild."""
    inputs = assembled(CUES)
    write_log(
        inputs,
        1,
        requested_seconds=SECTION_SECONDS,
        findings=[
            judge(
                Code.PAGE_RENDER_THREW,
                "a slide's render threw, so the slide is not on screen.",
                Location(where="1.1", section=1),
                stage=Stage.RECORD,
            )
        ],
    )
    result = measure(inputs)
    assert Code.PAGE_RENDER_THREW in [row.code for row in result.findings]


def test_each_section_s_lanes_are_read_once_however_many_cues_it_has(
    assembled: Callable[..., Inputs], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every section's recording log is read into lanes once a verify, not once for every cue measured in it."""
    inputs = assembled({1: {"1.1:a": 2.0, "1.1:b": 3.0, "1.1:c": 4.0}, 2: {"2.1:a": 2.0}})
    for section in (1, 2):
        write_log(inputs, section, requested_seconds=SECTION_SECONDS)
    asked: list[float] = []
    lanes_of = verify_motion.lanes_of

    def counted(rows: Iterable[MotionLane], **sizes: Any) -> list[verify_motion.Lane]:
        asked.append(sizes["start"])
        return lanes_of(rows, **sizes)

    monkeypatch.setattr(verify_motion, "lanes_of", counted)
    measure(inputs)
    assert len(asked) == 2, "one read for each of the two sections"


def test_a_section_whose_recording_judged_nothing_repeats_nothing(assembled: Callable[..., Inputs]) -> None:
    inputs = assembled(CUES)
    assert [row.code for row in measure(inputs).findings if row.stage is Stage.RECORD] == []


def test_a_film_handed_over_without_its_recording_logs_is_refused(assembled: Callable[..., Inputs]) -> None:
    """With no logs verify repeats no recording's findings and measures no motion, which is not a pass."""
    inputs = assembled(CUES)
    inputs.workspace.recording_log("02").unlink()
    with pytest.raises(NotBuiltError) as refused:
        measure(inputs)
    assert "section 2" in str(refused.value) and "build/recordings/02.json" in str(refused.value)
    assert refused.value.hint is not None and "decktalk record" in refused.value.hint


def test_a_refusal_for_several_missing_logs_counts_them_in_its_grammar(assembled: Callable[..., Inputs]) -> None:
    """One sentence names every missing log, so its nouns and verbs agree with how many there are."""
    inputs = assembled(CUES)
    inputs.workspace.recording_log("02").unlink()
    with pytest.raises(NotBuiltError, match="plays section 2 as recorded, and build/recordings/02.json is not there"):
        measure(inputs)
    inputs.workspace.recording_log("01").unlink()
    with pytest.raises(NotBuiltError) as refused:
        measure(inputs)
    assert str(refused.value).startswith(
        "the film plays sections 1 and 2 as recorded, and build/recordings/01.json and build/recordings/02.json "
        "are not there, so verify would repeat none of their recordings' findings and measure none of their motion."
    )


def test_a_section_that_played_black_needs_no_recording_log(assembled: Callable[..., Inputs]) -> None:
    """Nothing was recorded for a section the film filled with black, so there is nothing of it to repeat."""
    inputs = assembled(CUES)
    inputs.workspace.recording_log("02").unlink()
    placed = inputs.placements()
    assert placed is not None
    rows = tuple(
        row.model_copy(update={"substitute": Substitute.BLACK}) if row.section == 2 else row for row in placed.sections
    )
    placed.model_copy(update={"sections": rows}).write(inputs.workspace.placements_path)
    measure(inputs)


# ---- the cues the film never played ----------------------------------------------------------------


def placed(inputs: Inputs, rows: dict[str, tuple[str, float | None]]) -> None:
    """Section 1's cue times on disk, as the cue stage last wrote them: each cue's phrase and second."""
    CueTimes(
        sections=(
            SectionCues(
                section=1,
                key="01",
                estimated=True,
                cues=tuple(CueTime(id=cue, phrase=phrase, seconds=at) for cue, (phrase, at) in rows.items()),
            ),
        )
    ).write(inputs.workspace.cue_times_path)


def codes(inputs: Inputs) -> list[tuple[Code, str | None]]:
    return [
        (row.code, row.location.cue)
        for row in measure(inputs).findings
        if row.code in (Code.CUE_UNRESOLVED, Code.CUE_STALE)
    ]


def test_a_cue_that_never_resolved_is_an_error_against_the_film(assembled: Callable[..., Inputs]) -> None:
    inputs = assembled(
        CUES, cues={"1": {"cues": [{"id": "1.1:a", "phrase": "hello"}, {"id": "1.1:z", "phrase": "nowhere"}]}}
    )
    placed(inputs, {"1.1:a": ("hello", 2.0), "1.1:z": ("nowhere", None)})
    found = [row for row in measure(inputs).findings if row.code is Code.CUE_UNRESOLVED]
    assert len(found) == 1
    assert found[0].location.cue == "1.1:z"
    assert "nowhere" in found[0].message
    assert codes(inputs) == [(Code.CUE_UNRESOLVED, "1.1:z")]


def test_a_cue_the_run_resolved_is_never_reported_as_unresolved(assembled: Callable[..., Inputs]) -> None:
    inputs = assembled(CUES, cues={"1": {"cues": [{"id": "1.1:a", "phrase": "hello"}]}})
    assert codes(inputs) == []


def test_cue_times_placed_from_an_older_cue_file_are_stale_and_never_blamed_on_the_script(
    assembled: Callable[..., Inputs],
) -> None:
    """A build stopped at the cue stage, and the cue file put back, left verify blaming the script."""
    inputs = assembled(CUES, cues={"1": {"cues": [{"id": "1.1:a", "phrase": "in code"}]}})
    placed(inputs, {"1.1:a": ("in cod", None)})
    assert codes(inputs) == [(Code.CUE_STALE, "1.1:a")]
    stale = next(row for row in measure(inputs).findings if row.code is Code.CUE_STALE)
    assert "decktalk build" in stale.message and "'in cod'" in stale.message


def test_a_cue_the_times_never_placed_and_a_second_for_a_cue_now_gone_are_both_stale(
    assembled: Callable[..., Inputs],
) -> None:
    inputs = assembled(
        CUES, cues={"1": {"cues": [{"id": "1.1:a", "phrase": "hello"}, {"id": "1.1:new", "phrase": "there"}]}}
    )
    placed(inputs, {"1.1:a": ("hello", 2.0), "1.1:old": ("there", 3.0)})
    assert codes(inputs) == [(Code.CUE_STALE, "1.1:new"), (Code.CUE_STALE, "1.1:old")]


def test_cue_times_placed_against_a_take_since_voiced_again_are_stale(assembled: Callable[..., Inputs]) -> None:
    """A section narrated again and recorded with no `cue` run between shows its reveal where the old take spoke."""
    inputs = assembled(CUES, cues={"1": {"cues": [{"id": "1.1:a", "phrase": "hello"}]}})
    assert codes(inputs) == []
    takes = inputs.takes()
    assert takes is not None
    narrated(inputs, *takes.sections, words={1: [Word(word="hello", start=3.0, end=3.2)]})
    assert codes(inputs) == [(Code.CUE_STALE, "1.1:a")]
    stale = next(row for row in measure(inputs).findings if row.code is Code.CUE_STALE)
    assert "at 3.000s" in stale.message and "hold 2.000s" in stale.message
    assert "older than the narration" in stale.message and "decktalk build" in stale.message


def test_a_cue_the_words_now_speak_is_stale_and_never_blamed_on_the_script(assembled: Callable[..., Inputs]) -> None:
    """The times say the phrase was found nowhere, and the take on disk speaks it."""
    inputs = assembled(CUES, cues={"1": {"cues": [{"id": "1.1:a", "phrase": "hello"}]}})
    placed(inputs, {"1.1:a": ("hello", None)})
    assert codes(inputs) == [(Code.CUE_STALE, "1.1:a")]


# ---- what it says while it works ---------------------------------------------------------------------


def test_one_progress_line_is_emitted_for_every_probe(assembled: Callable[..., Inputs]) -> None:
    inputs = assembled({1: {"1.1:a": 2.0}, 2: {"2.1:b": 2.0}})
    lines: list[Event] = []
    with opened(inputs.root) as run:
        with run.machine.events.subscribe(lines.append):
            verify(inputs, run)
    probes = [line for line in lines if isinstance(line, StageProgress)]
    assert [(line.done, line.total, line.unit) for line in probes] == [(1, 2, Unit.PROBE), (2, 2, Unit.PROBE)]
    assert all(line.stage is Stage.VERIFY for line in probes)


def test_a_cancelled_run_stops_inside_the_cue_loop(assembled: Callable[..., Inputs]) -> None:
    inputs = assembled(CUES)
    with pytest.raises(Cancelled), opened(inputs.root) as run:
        run.cancel.cancel()
        verify(inputs, run)


def test_a_film_with_no_placements_says_where_its_shape_came_from(assembled: Callable[..., Inputs]) -> None:
    inputs = assembled(CUES)
    inputs.workspace.placements_path.unlink()
    lines: list[Event] = []
    with opened(inputs.root) as run:
        with run.machine.events.subscribe(lines.append):
            verify(inputs, run)
    said = [getattr(line, "message", "") for line in lines]
    assert any("placements file" in message for message in said)


def test_every_finding_names_the_film_it_judged(assembled: Callable[..., Inputs], measured: Measurements) -> None:
    """A reader dispatching on a finding is told which file to open without knowing a path."""
    inputs = assembled(CUES)
    measured.luma = 1.0
    black = [row for row in measure(inputs).findings if row.code is Code.RECORD_BLACK]
    assert black and all(row.location.file is not None for row in black)
    assert isinstance(black[0], Finding)
