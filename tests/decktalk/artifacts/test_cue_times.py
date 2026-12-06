"""Every cue resolved to a second on its own section's clock."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from decktalk.artifacts.cue_times import CueTimes, resolved_from
from decktalk.inputs.cues import Cue
from decktalk.results import CueTime, SectionCues, Word

RESOLVED = CueTimes(
    sections=(
        SectionCues(
            section=3,
            key="03",
            estimated=False,
            cues=(
                CueTime(id="3.1:expand", phrase="On a typical", seconds=1.2, nudge_seconds=0.0),
                CueTime(id="3.2:zero", phrase="Zero", seconds=2.5, nudge_seconds=0.3),
                CueTime(id="3.3:never", phrase="nowhere", seconds=None, nudge_seconds=0.0),
            ),
        ),
    )
)


def test_a_section_nothing_resolved_has_no_rows() -> None:
    assert RESOLVED.rows(9) == ()
    assert RESOLVED.query(9) is None


def test_the_query_carries_every_resolved_cue_and_leaves_the_rest_out() -> None:
    """A cue with no second behind it is left out rather than passed as a null the page must read."""
    assert RESOLVED.query(3) == "3.1:expand@1.2,3.2:zero@2.5"


def test_the_times_are_keyed_by_cue_id() -> None:
    assert RESOLVED.times(3) == {"3.1:expand": 1.2, "3.2:zero": 2.5}


def test_one_cue_is_found_by_its_section_and_its_cue_id() -> None:
    assert RESOLVED.at(3, "3.1:expand") == 1.2
    assert RESOLVED.at(3, "3.3:never") is None
    assert RESOLVED.at(3, "nothing") is None


def test_the_cue_times_round_trip_through_their_own_file(tmp_path: Path) -> None:
    path = RESOLVED.write(tmp_path / "cue-times.json")
    assert CueTimes.read(path) == RESOLVED


def test_the_preview_document_carries_each_section_with_its_scene() -> None:
    """A previewed page has no recorder to put its seconds in its URL, so it asks for them."""
    assert RESOLVED.preview({3: "three"}) == {
        "sections": [
            {
                "key": "03",
                "scene": "three",
                "cues": [{"cue": "3.1:expand", "at": 1.2}, {"cue": "3.2:zero", "at": 2.5}],
            }
        ]
    }


def test_a_section_the_project_no_longer_plays_is_left_out_of_the_preview() -> None:
    assert RESOLVED.preview({}) == {"sections": []}


WORDS = (Word(word="On", start=1.2, end=1.4), Word(word="Zero", start=2.2, end=2.5))
"""The words section three speaks, on its section clock."""

ASKED = (Cue(id="3.1:expand", phrase="On"), Cue(id="3.2:zero", phrase="Zero", offset_seconds=0.3))
"""What `cues.json` asks of section three's cues."""


def test_seconds_stand_while_the_words_and_the_rows_behind_them_are_the_same() -> None:
    stamped = RESOLVED.model_copy(update={"resolved_from": {3: resolved_from(WORDS, ASKED)}})
    assert stamped.stands(3, WORDS, ASKED)


def test_a_word_that_moved_leaves_the_seconds_standing_no_longer() -> None:
    """A take voiced again times its words afresh, and the seconds on disk belong to the take before it."""
    stamped = RESOLVED.model_copy(update={"resolved_from": {3: resolved_from(WORDS, ASKED)}})
    moved = (WORDS[0], Word(word="Zero", start=4.0, end=4.3))
    assert not stamped.stands(3, moved, ASKED)


def test_a_row_that_picks_another_occurrence_leaves_the_seconds_standing_no_longer() -> None:
    stamped = RESOLVED.model_copy(update={"resolved_from": {3: resolved_from(WORDS, ASKED)}})
    assert not stamped.stands(3, WORDS, (ASKED[0], replace(ASKED[1], occurrence=2)))


def test_where_a_row_is_written_in_the_cue_file_moves_nothing() -> None:
    """A row's line is where a fix would edit it and no part of what its second is resolved from."""
    assert resolved_from(WORDS, ASKED) == resolved_from(WORDS, [replace(row, line=9) for row in ASKED])


def test_a_section_with_no_digest_does_not_stand() -> None:
    """Seconds nothing vouches for may be older than the words, so they are never taken on trust."""
    assert not RESOLVED.stands(3, WORDS, ASKED)


def test_the_digests_round_trip_through_the_file_by_section_number(tmp_path: Path) -> None:
    stamped = RESOLVED.model_copy(update={"resolved_from": {3: resolved_from(WORDS, ASKED)}})
    read = CueTimes.read(stamped.write(tmp_path / "cue-times.json"))
    assert read is not None and read.stands(3, WORDS, ASKED)
