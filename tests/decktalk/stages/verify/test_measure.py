"""The ffmpeg calls behind the cue plan, and the row each cue comes out with."""

from __future__ import annotations

from collections.abc import Callable
from fractions import Fraction

import pytest

from decktalk.events import Event, Level, RunLog
from decktalk.findings import Code
from decktalk.inputs import Inputs
from decktalk.inputs.document import frame_dip
from decktalk.machine.run import Run
from decktalk.media import audio, frames
from decktalk.media.frames import Decoded
from decktalk.media.pagereport import PageReport
from decktalk.page import ENTRANCES
from decktalk.results import SkipReason, Word
from decktalk.settings import CLICK_LEVEL_DBFS
from decktalk.stages.verify.measure import (
    Probed,
    best_probe,
    click_offsets,
    click_seconds,
    cue_checks,
    declared_spans,
    film_starts,
    fitted_note,
    neighbours_of,
    planned_cues,
)
from support.pages import elements, write_log
from support.takes import a_take, narrated

from .conftest import SECTION_SECONDS, Measurements, opened

STARTS = {1: 0.0, 2: SECTION_SECONDS}
"""Where the two sections of the test film sit."""

CUES = {1: {"1.1:a": 2.0}}
"""One cue, well inside its section, so nothing is skipped for want of room."""


# ---- where the film's sections sit ---------------------------------------------------------------


def test_the_section_starts_are_read_from_the_placements(assembled: Callable[..., Inputs]) -> None:
    """The placements are the film's own record of its shape, so nothing adds the files up again."""
    inputs = assembled(CUES)
    starts, total = film_starts(inputs, inputs.workspace.film)
    assert starts == STARTS
    assert total == pytest.approx(2 * SECTION_SECONDS)


def test_a_film_with_no_placements_falls_back_to_the_section_files(
    assembled: Callable[..., Inputs], measured: Measurements
) -> None:
    inputs = assembled(CUES)
    inputs.workspace.placements_path.unlink()
    measured.duration = 4.0
    starts, total = film_starts(inputs, inputs.workspace.film)
    assert starts == {1: 0.0, 2: 4.0}
    assert total == pytest.approx(8.0)


def test_a_start_a_millisecond_past_its_frame_is_moved_onto_that_frame(assembled: Callable[..., Inputs]) -> None:
    """At 30 frames a second a 200 frame section ends at 6.667 s once rounded, which is past frame 200."""
    inputs = assembled(CUES)
    placed = inputs.placements()
    assert placed is not None
    first, second = placed.sections
    cut = round(200 / 30, 3)
    placed.model_copy(
        update={
            "fps": 30,
            "sections": (first.model_copy(update={"end": cut}), second.model_copy(update={"start": cut, "end": 12.0})),
        }
    ).write(inputs.workspace.placements_path)
    starts, _total = film_starts(inputs, inputs.workspace.film)
    assert frames.frame_index(cut, Fraction(30), 400) == 201, "the rounded start names the section's second frame"
    assert frames.frame_index(starts[2], Fraction(30), 400) == 200


# ---- the spans the page declares ------------------------------------------------------------------


def test_a_cues_forward_span_is_read_from_the_catalog_the_page_published(assembled: Callable[..., Inputs]) -> None:
    """The catalog says what each effect is, so the forward allowance is the page's own arithmetic."""
    inputs = assembled(CUES)
    [drawn] = elements({"1.1": ["1.1:a"]}, text="")["1.1"]
    drawn["attrs"]["data-in-style"] = "draw"
    report = PageReport.model_validate({"catalog": [{"scene": "1", "elements": {"1.1": [drawn]}}]})
    write_log(inputs, 1, report=report, requested_seconds=SECTION_SECONDS)
    assert declared_spans(inputs, 1) == {"1.1:a": pytest.approx(ENTRANCES["draw"].seconds)}


def test_a_section_that_was_never_recorded_declares_no_span(assembled: Callable[..., Inputs]) -> None:
    inputs = assembled(CUES)
    assert declared_spans(inputs, 1) == {}


def test_every_other_cue_of_the_section_becomes_a_neighbour_on_the_films_clock() -> None:
    rows = neighbours_of({"a": 1.0, "b": 2.0}, {"b": 0.3}, 10.0, "a")
    assert [(row.at, row.span) for row in rows] == [(12.0, 0.3)]


# ---- the probes and the click ------------------------------------------------------------------------


def test_the_probe_with_the_largest_margin_wins(assembled: Callable[..., Inputs], measured: Measurements) -> None:
    inputs = assembled(CUES)
    measured.shares = iter([1.0, 0.5, 0.5, 9.0, 0.5, 0.5])
    best = best_probe(decoded(inputs), 1.9, 0.0, 2.0, [0.1, 0.2], inputs)
    assert best is not None
    assert best[0] == pytest.approx(8.5)
    assert best[1] == pytest.approx(9.0)
    assert best[3] == pytest.approx(2.2)


def test_no_probe_at_all_measures_nothing(assembled: Callable[..., Inputs]) -> None:
    inputs = assembled(CUES)
    assert best_probe(decoded(inputs), 1.9, 0.0, 2.0, [], inputs) is None


def test_the_click_is_the_loudest_sample_in_the_window(
    assembled: Callable[..., Inputs], measured: Measurements
) -> None:
    inputs = assembled(CUES)
    rate = inputs.settings.audio.sample_rate
    measured.samples = [0] * rate
    measured.samples[rate // 4] = 20000
    heard = click_seconds(inputs.workspace.film, 2.0, inputs)
    assert heard == pytest.approx(2.0 - inputs.settings.verify.click_search_seconds + 0.25, abs=1e-3)


def test_a_window_with_nothing_loud_enough_in_it_finds_no_click(
    assembled: Callable[..., Inputs], measured: Measurements
) -> None:
    """The floor sits under the level DeckTalk writes its own click at, which the key's hazard names."""
    inputs = assembled(CUES)
    assert inputs.settings.verify.click_floor_dbfs < CLICK_LEVEL_DBFS
    measured.samples = [1] * 100
    assert click_seconds(inputs.workspace.film, 2.0, inputs) is None


def test_the_click_search_reads_the_narration_on_the_narrations_own_clock(
    assembled: Callable[..., Inputs], measured: Measurements, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The film mixes music and effects over the clicks, so the loudest sample of the mix need not be one."""
    inputs = assembled(CUES)
    rate = inputs.settings.audio.sample_rate
    search = inputs.settings.verify.click_search_seconds
    read: list[tuple[object, float]] = []

    def span(path: object, start: float, seconds: float, **_kw: object) -> list[int]:
        read.append((path, start))
        samples = [0] * round(seconds * rate)
        samples[round((search + 0.05) * rate)] = 20000
        return samples

    monkeypatch.setattr(audio, "pcm_span", span)
    measured.changed = 9.0
    measured.series = [(1.9, 0.0), (2.06, 9.0)]
    rows, found = judged(inputs)
    assert read == [(inputs.workspace.narration_path, pytest.approx(2.0 - search))]
    assert found == []
    assert rows[0].spoken == pytest.approx(2.05)
    assert rows[0].offset_seconds == pytest.approx(0.01)


def test_a_voiced_section_is_never_searched_for_a_click_while_another_section_plays_a_placeholder(
    assembled: Callable[..., Inputs], measured: Measurements
) -> None:
    """The loudest sample near a cue of a voiced section is speech, which says nothing about where its word starts."""
    inputs = assembled(CUES)
    narrated(
        inputs,
        a_take(1, seconds=SECTION_SECONDS),
        a_take(2, seconds=SECTION_SECONDS, voiced=False),
        words={1: [Word(word="hello", start=2.0, end=2.2)]},
    )
    takes = inputs.takes()
    assert takes is not None and takes.estimated, "one placeholder is enough to call the whole index estimated"
    rate = inputs.settings.audio.sample_rate
    measured.samples = [20000] + [0] * rate
    measured.changed = 9.0
    measured.series = [(1.9, 0.0), (2.02, 9.0)]
    rows, found = judged(inputs)
    assert found == []
    assert rows[0].spoken == pytest.approx(2.0)
    assert click_offsets(inputs, STARTS) == {2: 0.0}


# ---- the row each cue comes out with -------------------------------------------------------------------


def decoded(inputs: Inputs) -> Decoded:
    """The film as the stage decodes it, which the autouse fixture answers with the test's own numbers."""
    return frames.decode(inputs.workspace.film, frames.Wanted())


def checked(inputs: Inputs, run: Run, opted: set[tuple[int, str]]) -> tuple:
    """Both passes of the cue loop over the one cue the test film declares."""
    planned = planned_cues(inputs, run, STARTS, 2 * SECTION_SECONDS, [(1, "1.1:a")], opted, {})
    return cue_checks(inputs, run, inputs.workspace.film, planned, decoded(inputs))


def judged(inputs: Inputs) -> tuple[tuple, list]:
    """Run the cue loop over the one cue the test film declares, and hand back its rows and findings."""
    with opened(inputs.root) as run:
        rows = checked(inputs, run, set())
        return rows, list(run.findings)


def test_a_cue_nothing_happened_at_is_an_error(assembled: Callable[..., Inputs], measured: Measurements) -> None:
    inputs = assembled(CUES)
    measured.changed = 0.0
    rows, found = judged(inputs)
    assert [row.code for row in found] == [Code.CUE_NO_CHANGE]
    assert "0.00 percent" in found[0].message
    assert rows[0].shown is None


def test_a_cue_that_passed_by_a_thin_margin_is_a_warning(
    assembled: Callable[..., Inputs], measured: Measurements
) -> None:
    inputs = assembled(CUES)
    measured.changed = 0.2
    measured.series = [(1.9, 0.0), (1.94, 0.0), (2.0, 9.0)]
    _rows, found = judged(inputs)
    assert Code.CUE_THIN_CHANGE in [row.code for row in found]


def test_a_cue_whose_onset_no_frame_shows_is_reported_and_never_passed_over(
    assembled: Callable[..., Inputs], measured: Measurements
) -> None:
    """A null offset never reads as a passing row: CUE_NO_ONSET flags it."""
    inputs = assembled(CUES)
    measured.changed = 9.0
    measured.series = []
    rows, found = judged(inputs)
    assert [row.code for row in found] == [Code.CUE_NO_ONSET]
    assert rows[0].skipped is SkipReason.NO_ONSET
    assert rows[0].change_percent == pytest.approx(9.0)
    assert "9.00 percent" in found[0].message
    assert "no second to compare with the word" in found[0].message
    assert "section's start" not in found[0].message


def test_a_reveal_outside_the_offset_limit_names_the_milliseconds_and_the_limit(
    assembled: Callable[..., Inputs], measured: Measurements
) -> None:
    inputs = assembled(CUES)
    measured.changed = 9.0
    measured.series = [(1.9, 0.0), (2.4, 9.0)]
    rows, found = judged(inputs)
    assert [row.code for row in found] == [Code.CUE_OFF]
    assert "+400 ms" in found[0].message
    assert f"{inputs.settings.verify.cue_offset_max_ms:.0f} ms" in found[0].message
    assert rows[0].offset_seconds == pytest.approx(0.4)


def test_a_reveal_on_its_word_says_nothing_and_reports_where_it_landed(
    assembled: Callable[..., Inputs], measured: Measurements
) -> None:
    inputs = assembled(CUES)
    measured.changed = 9.0
    measured.series = [(1.9, 0.0), (2.02, 9.0)]
    rows, found = judged(inputs)
    assert found == []
    assert rows[0].shown == pytest.approx(2.02)
    assert rows[0].spoken == pytest.approx(2.0)


LIMIT_SECONDS = 0.1
"""The 80 ms offset limit with the half frame at 25 fps beside it, which a reveal may land on and pass."""


@pytest.mark.parametrize(
    ("onset", "off"),
    [
        pytest.param(2.0 + LIMIT_SECONDS, False, id="late on the limit"),
        pytest.param(2.001 + LIMIT_SECONDS, True, id="late one ms past it"),
        pytest.param(2.0 - LIMIT_SECONDS, False, id="early on the limit"),
        pytest.param(1.999 - LIMIT_SECONDS, True, id="early one ms past it"),
    ],
)
def test_a_reveal_on_the_offset_limit_passes_and_one_millisecond_past_it_is_off(
    assembled: Callable[..., Inputs], measured: Measurements, onset: float, off: bool
) -> None:
    """The limit is the configured milliseconds and half a frame more, so its own rounding never fails it."""
    inputs = assembled(CUES)
    assert inputs.settings.verify.cue_offset_max_ms == 80.0
    assert inputs.settings.video.fps == 25
    measured.changed = 9.0
    measured.series = [(onset - 0.04, 0.0), (onset, 9.0)]
    rows, found = judged(inputs)
    assert rows[0].offset_seconds == pytest.approx(onset - 2.0)
    assert ([row.code for row in found] == [Code.CUE_OFF]) is off, found


@pytest.mark.parametrize(
    ("control", "no_change"),
    [pytest.param(0.15, False, id="margin on the floor"), pytest.param(0.16, True, id="margin under the floor")],
)
def test_a_reveal_whose_margin_reaches_its_floor_changed_and_one_under_it_did_not(
    assembled: Callable[..., Inputs], measured: Measurements, control: float, no_change: bool
) -> None:
    """The changed share alone is well over its floor, so only the margin over the control decides."""
    inputs = assembled(CUES)
    floor = inputs.settings.verify.margin_min_points
    measured.changed, measured.control = 0.25, control
    assert measured.changed > 2 * inputs.settings.verify.changed_share_min_percent
    assert (measured.changed - control == floor) is not no_change
    measured.series = [(1.9, 0.0), (2.02, 9.0)]
    _rows, found = judged(inputs)
    assert (Code.CUE_NO_CHANGE in [row.code for row in found]) is no_change


def test_a_cue_the_author_opted_out_of_is_skipped_and_never_measured(assembled: Callable[..., Inputs]) -> None:
    inputs = assembled(CUES)
    with opened(inputs.root) as run:
        rows = checked(inputs, run, {(1, "1.1:a")})
        assert run.findings == []
    assert rows[0].skipped is SkipReason.OPTED_OUT


def test_a_cue_near_the_end_of_its_section_is_measured_rather_than_skipped(
    assembled: Callable[..., Inputs], measured: Measurements
) -> None:
    """A cue on a section's last word sits closer to the cut than any configured delay, and still has a reveal."""
    at = SECTION_SECONDS - 0.5
    inputs = assembled({1: {"1.1:a": at}})
    measured.shares = iter([9.0, 0.0, 0.0])
    measured.series = [(at - 0.1, 0.0), (at + 0.02, 9.0)]
    rows, found = judged(inputs)
    assert found == []
    assert rows[0].skipped is None
    assert rows[0].shown == pytest.approx(at + 0.02)


def test_a_cue_near_the_end_of_a_section_that_fades_out_is_probed_before_the_fade(
    assembled: Callable[..., Inputs],
) -> None:
    """A frame in the fade to black differs from the frame before the cue whether or not the cue fired."""
    at = SECTION_SECONDS - 0.5
    faded = assembled({1: {"1.1:a": at}})
    dip = frame_dip(faded.document.transition.dip_seconds, faded.settings.video.fps)
    assert faded.document.fade_flags["01"] == (False, True) and dip > 0
    with opened(faded.root) as run:
        (probed,) = planned_cues(faded, run, STARTS, 2 * SECTION_SECONDS, [(1, "1.1:a")], set(), {})
    assert isinstance(probed, Probed)
    assert probed.delays and at + max(probed.delays) < SECTION_SECONDS - dip


def test_a_cue_with_no_frame_left_after_it_is_said_to_be_unmeasured(assembled: Callable[..., Inputs]) -> None:
    """A skipped row with no finding beside it reads as a pass to anyone who counts findings."""
    inputs = assembled({1: {"1.1:a": SECTION_SECONDS - 0.06}})
    rows, found = judged(inputs)
    assert rows[0].skipped is SkipReason.TOO_CLOSE_TO_END
    assert [row.code for row in found] == [Code.CUE_NO_ONSET]
    assert "60 ms before section 1 ends" in found[0].message
    assert found[0].location.cue == "1.1:a"


@pytest.mark.parametrize("past", [0.0, 0.3], ids=["on the cut", "past it"])
def test_a_cue_at_or_past_the_end_of_its_section_never_shows_and_is_an_error(
    assembled: Callable[..., Inputs], past: float
) -> None:
    """The film cuts the section away before the cue fires, so the reveal it promised is not in the film."""
    inputs = assembled({1: {"1.1:a": SECTION_SECONDS + past}})
    rows, found = judged(inputs)
    assert rows[0].skipped is SkipReason.TOO_CLOSE_TO_END
    assert [row.code for row in found] == [Code.CUE_PAST_END]
    assert f"{SECTION_SECONDS + past:.2f}s into section 1" in found[0].message
    assert f"plays for {SECTION_SECONDS:.2f}s" in found[0].message


def test_a_cue_fitted_between_its_neighbours_is_a_detail_that_says_nothing_is_wrong(
    assembled: Callable[..., Inputs],
) -> None:
    """Four such lines on the clean starter read to a first-time user as four problems."""
    inputs = assembled({1: {"1.1:a": 2.0, "1.1:b": 2.3}})
    lines: list[Event] = []
    with opened(inputs.root) as run, run.machine.events.subscribe(lines.append):
        planned_cues(inputs, run, STARTS, 2 * SECTION_SECONDS, [(1, "1.1:a")], set(), {})
    notes = [line for line in lines if isinstance(line, RunLog)]
    assert notes and all(line.level is Level.DEBUG for line in notes)
    assert notes[0].message[0].isupper()
    assert "s after its word" in notes[0].message and "not a problem" in notes[0].message


def test_the_fitted_line_names_each_delay_as_seconds():
    said = fitted_note(1, "1.1:title", [0.7, 1.281])
    assert said.startswith("Cue 1.1:title in section 1 ")
    assert "0.7 s and 1.281 s after its word" in said
