"""The arithmetic that turns a cue phrase into a second, with no project and no file behind it."""

from __future__ import annotations

from pathlib import Path

import pytest

from decktalk.findings import Applicability, Code, EditFix, Severity
from decktalk.inputs.cues import Cue, CuedSection, Spoken
from decktalk.pipeline import Stage
from decktalk.results import Word
from decktalk.stages.cue.resolve import (
    ambiguity,
    anchor_time,
    nearest_phrase,
    occurrences,
    phrase_fix,
    resolve_cue,
    resolve_sections,
    short_section,
)

WORDS = (
    Word(word="Hello", start=0.5, end=0.9),
    Word(word="one", start=1.0, end=1.2),
    Word(word="in", start=1.3, end=1.4),
    Word(word="ten", start=1.5, end=1.8),
    Word(word="one", start=2.1, end=2.3),
)
"""One section's words, which every case here resolves against."""

SPOKEN = Spoken.of(WORDS)
"""The same words with their matched forms worked out once, which is what one cue is resolved against."""


def heard(cue: Cue, spoken: Spoken) -> tuple[Cue, Spoken, list[int]]:
    """A cue, its section's words and the one scan of them for its phrase, which every reading takes."""
    return cue, spoken, occurrences(cue, spoken)


def test_a_phrase_resolves_to_the_start_of_the_word_it_names() -> None:
    assert anchor_time(*heard(Cue(id="1.1:a", phrase="in ten"), SPOKEN)) == 1.3
    assert resolve_cue(*heard(Cue(id="1.1:a", phrase="in ten", offset_seconds=0.1), SPOKEN)) == 1.4


def test_an_occurrence_chooses_between_two_of_the_same_phrase() -> None:
    assert resolve_cue(*heard(Cue(id="1.1:a", phrase="one", occurrence=2), SPOKEN)) == 2.1


def test_the_two_edges_are_the_section_start_and_the_last_word() -> None:
    assert resolve_cue(*heard(Cue(id="1.1:a", phrase="$start"), SPOKEN)) == 0.0
    assert resolve_cue(*heard(Cue(id="1.1:a", phrase="$end"), SPOKEN)) == 2.3


def test_a_phrase_that_is_not_spoken_resolves_to_nothing() -> None:
    assert resolve_cue(*heard(Cue(id="1.1:a", phrase="missing phrase"), SPOKEN)) is None


def test_a_nudge_never_pulls_a_cue_in_front_of_its_own_section() -> None:
    """A second before the section starts has nowhere to play, so it lands on the section's start."""
    assert resolve_cue(*heard(Cue(id="1.1:a", phrase="Hello", offset_seconds=-9.0), SPOKEN)) == 0.0


def test_a_cue_on_the_section_start_is_a_warning_with_its_second_in_it() -> None:
    """The null-offset case: the second is the section's own start and not a word's."""
    block = CuedSection(number=1, cues=(Cue(id="1.1:a", phrase="$start"),))
    sections, found, _notes = resolve_sections([block], {1: WORDS}, clips=set(), estimated=set(), stage=Stage.CUE)
    assert sections[0].cues[0].seconds == 0.0
    (judged,) = found
    assert judged.code is Code.CUE_NO_ONSET
    assert judged.severity is Severity.WARNING
    assert "0.00s" in judged.message and judged.location.cue == "1.1:a"
    assert judged.stage is Stage.CUE


def test_an_unresolved_phrase_is_an_error_and_names_the_phrase_and_the_count() -> None:
    block = CuedSection(number=1, cues=(Cue(id="1.1:a", phrase="nowhere"),))
    sections, found, _notes = resolve_sections([block], {1: WORDS}, clips=set(), estimated=set())
    assert sections[0].cues[0].seconds is None
    (judged,) = found
    assert judged.code is Code.CUE_UNRESOLVED
    assert judged.severity is Severity.ERROR
    assert "'nowhere'" in judged.message and f"{len(WORDS)} words" in judged.message


def test_a_page_section_with_no_take_reports_its_cues_rather_than_dropping_them() -> None:
    """A cue nobody resolved must be counted, because the recorder would otherwise play that section blind."""
    block = CuedSection(number=1, cues=(Cue(id="1.1:a", phrase="Hello"),))
    sections, found, _notes = resolve_sections([block], {}, clips=set(), estimated=set())
    assert sections[0].cues[0].seconds is None
    assert [one.code for one in found] == [Code.CUE_UNRESOLVED]
    assert "has no take" in found[0].message


def test_a_clip_section_with_no_take_is_the_plain_skip_it_should_be() -> None:
    """The voice never reads a clip section, so its cue was never going to resolve against words."""
    block = CuedSection(number=1, cues=(Cue(id="1.1:a", phrase="$start"),))
    sections, found, _notes = resolve_sections([block], {}, clips={1}, estimated=set())
    assert found == []
    assert sections[0].cues[0].seconds is None


def test_a_row_carries_its_phrase_and_its_nudge_so_the_word_behind_it_is_arithmetic() -> None:
    block = CuedSection(number=1, cues=(Cue(id="1.1:a", phrase="ten", offset_seconds=0.25),))
    sections, _found, _notes = resolve_sections([block], {1: WORDS}, clips=set(), estimated=set())
    (row,) = sections[0].cues
    assert (row.id, row.phrase, row.seconds, row.nudge_seconds) == ("1.1:a", "ten", 1.75, 0.25)
    assert row.seconds is not None
    assert round(row.seconds - row.nudge_seconds, 3) == 1.5


def test_a_section_is_estimated_only_when_its_own_words_were_estimated() -> None:
    blocks = [CuedSection(number=1, cues=()), CuedSection(number=2, cues=())]
    sections, _found, _notes = resolve_sections(blocks, {}, clips=set(), estimated={2})
    assert [(one.section, one.key, one.estimated) for one in sections] == [(1, "01", False), (2, "02", True)]


def test_a_finding_carries_the_cue_file_it_is_about_when_the_caller_names_one() -> None:
    block = CuedSection(number=1, cues=(Cue(id="1.1:a", phrase="nowhere"),))
    _sections, found, _notes = resolve_sections(
        [block], {1: WORDS}, clips=set(), estimated=set(), cues_file=Path("cues.json")
    )
    assert found[0].location.file == Path("cues.json")


def test_a_repeated_phrase_names_the_section_and_the_cue_rather_than_the_slide() -> None:
    """A cue id begins with its slide, such as 1.2, which is not the section the phrase is spoken in."""
    said = ambiguity(*heard(Cue(id="1.2:a", phrase="one"), SPOKEN), section=1)
    assert said is not None
    assert "in section 1," in said and "section 1.2" not in said
    assert "cue 1.2:a takes the first" in said


def test_a_repeated_phrase_is_ambiguous_only_when_the_cue_names_no_occurrence() -> None:
    said = ambiguity(*heard(Cue(id="1.1:a", phrase="one"), SPOKEN), section=1)
    assert said is not None and "occurs 2 times" in said and "1.00s, 2.10s" in said
    assert (
        ambiguity(*heard(Cue(id="1.1:a", phrase="one", occurrence=1, occurrence_set=True), SPOKEN), section=1) is None
    )
    assert ambiguity(*heard(Cue(id="1.1:a", phrase="ten"), SPOKEN), section=1) is None
    assert ambiguity(*heard(Cue(id="1.1:a", phrase="$start"), SPOKEN), section=1) is None


def test_resolving_a_section_says_which_occurrence_a_cue_took_and_matches_each_cue_once(monkeypatch) -> None:
    """The anchor and the ambiguity are read off one scan, so a long section is not matched twice per cue."""
    scans: list[str] = []
    matches = Spoken.matches

    def counted(self: Spoken, phrase: str, case_sensitive: bool = False) -> list[int]:
        scans.append(phrase)
        return matches(self, phrase, case_sensitive)

    monkeypatch.setattr(Spoken, "matches", counted)
    block = CuedSection(number=1, cues=(Cue(id="1.1:a", phrase="one"), Cue(id="1.1:b", phrase="ten")))
    sections, found, notes = resolve_sections([block], {1: WORDS}, clips=set(), estimated=set())
    assert [row.seconds for row in sections[0].cues] == [1.0, 1.5] and found == []
    assert list(notes) == [1] and len(notes[1]) == 1 and "'one' occurs 2 times" in notes[1][0]
    assert scans == ["one", "ten"]


def test_a_section_shorter_than_its_visuals_need_is_said_once_with_both_numbers() -> None:
    block = CuedSection(number=1, cues=(), min_seconds=9.0)
    said = short_section(block, WORDS)
    assert said is not None and "2.3s" in said and "6.7s" in said and "9.0s" in said
    assert short_section(CuedSection(number=1, cues=(), min_seconds=1.0), WORDS) is None
    assert short_section(CuedSection(number=1, cues=()), WORDS) is None


def test_a_section_that_speaks_exactly_as_long_as_its_visuals_need_is_not_short() -> None:
    assert short_section(CuedSection(number=1, cues=(), min_seconds=WORDS[-1].end), WORDS) is None
    assert short_section(CuedSection(number=1, cues=(), min_seconds=WORDS[-1].end + 0.1), WORDS) is not None


def test_a_cue_whose_phrase_is_not_written_yet_says_so_rather_than_naming_an_empty_phrase() -> None:
    """A scaffolded row carries an empty `phrase`, and telling its author that no word of the section is
    `''` reads as a defect where the truth is that nobody has written the phrase yet."""
    block = CuedSection(number=1, cues=(Cue(id="1.1:a", phrase=""),))
    sections, found, _notes = resolve_sections([block], {1: WORDS}, clips=set(), estimated=set())
    assert sections[0].cues[0].seconds is None
    (judged,) = found
    assert judged.code is Code.CUE_UNRESOLVED
    assert "has no phrase yet" in judged.message and "''" not in judged.message


# ---- the nearest phrase, offered as a fix -------------------------------------------------------

CUES_TEXT = '{"sections": {"1": {"cues": [\n  {"id": "1.1:a", "phrase": "in tin"}\n]}}}\n'
"""A cue file whose one row waits for a phrase an edit moved one letter away from."""


def test_an_edited_phrase_is_offered_the_nearest_phrase_its_section_speaks() -> None:
    assert nearest_phrase(Cue(id="1.1:a", phrase="in tin"), SPOKEN) == "in ten"


def test_a_phrase_the_section_never_came_near_is_offered_nothing() -> None:
    assert nearest_phrase(Cue(id="1.1:a", phrase="quantum chromodynamics"), SPOKEN) is None


def test_a_phrase_exactly_as_alike_as_the_floor_is_not_offered_and_one_more_alike_is() -> None:
    """Three letters of five in common is a ratio of 0.6, which must be passed rather than reached."""
    spoken = Spoken.of((Word(word="abcde", start=0.5, end=0.9),))
    assert nearest_phrase(Cue(id="1.1:a", phrase="abcxy"), spoken) is None
    assert nearest_phrase(Cue(id="1.1:a", phrase="abcdy"), spoken) == "abcde"


def test_the_offered_phrase_keeps_the_case_it_was_spoken_in_so_a_case_sensitive_cue_resolves() -> None:
    cue = Cue(id="1.1:a", phrase="Helo", case_sensitive=True)
    offered = nearest_phrase(cue, SPOKEN)
    assert offered == "Hello"
    assert resolve_cue(*heard(Cue(id="1.1:a", phrase=offered, case_sensitive=True), SPOKEN)) == 0.5


def test_an_unresolved_cue_names_its_line_and_carries_the_edit_that_resolves_it() -> None:
    block = CuedSection(number=1, cues=(Cue(id="1.1:a", phrase="in tin", line=2),))
    _sections, (found,), _notes = resolve_sections(
        [block], {1: WORDS}, clips=set(), estimated=set(), cues_file=Path("cues.json"), cues_text=CUES_TEXT
    )
    assert found.code is Code.CUE_UNRESOLVED
    assert found.location.line == 2
    assert "'in ten'" in found.message
    assert isinstance(found.fix, EditFix) and found.fix.applicability is Applicability.UNSAFE
    (edit,) = found.fix.edits
    assert (edit.line, edit.old) == (2, '  {"id": "1.1:a", "phrase": "in tin"}')
    assert edit.new == '  {"id": "1.1:a", "phrase": "in ten"}'


def test_a_phrase_written_with_accents_is_found_on_its_line_and_offered_its_edit() -> None:
    """An author writes the letter itself, and a search that escaped it as \\u00eb never found the row."""
    line = '  {"id": "1.1:a", "phrase": "Zoë in tin"}'
    fix = phrase_fix(Cue(id="1.1:a", phrase="Zoë in tin", line=1), "Zoë in ten", Path("cues.json"), [line])
    assert fix is not None
    (edit,) = fix.edits
    assert (edit.old, edit.new) == (line, '  {"id": "1.1:a", "phrase": "Zoë in ten"}')


def test_no_edit_is_offered_when_the_row_is_not_on_the_line_it_was_read_from() -> None:
    """A fix worked out against a file that has since moved would rewrite the wrong line."""
    block = CuedSection(number=1, cues=(Cue(id="1.1:a", phrase="in tin", line=1),))
    _sections, (found,), _notes = resolve_sections(
        [block], {1: WORDS}, clips=set(), estimated=set(), cues_file=Path("cues.json"), cues_text=CUES_TEXT
    )
    assert found.fix is None
    assert "'in ten'" in found.message


def test_an_edit_is_offered_for_a_row_on_the_last_line_and_never_for_a_line_outside_the_file() -> None:
    """A line counted from one that names no line of the file must not wrap round to the last one."""
    lines = ['{"sections": {"1": {"cues": [', '  {"id": "1.1:a", "phrase": "in tin"}']
    for line, offered in ((len(lines), True), (0, False), (len(lines) + 1, False)):
        fix = phrase_fix(Cue(id="1.1:a", phrase="in tin", line=line), "in ten", Path("cues.json"), lines)
        assert (fix is not None) is offered, line


# ---- a section that speaks a symbol as a word of its own ----------------------------------------

SYMBOLS = Spoken.of(
    (
        Word(word="Our", start=0.0, end=0.2),
        Word(word="R", start=0.3, end=0.4),
        Word(word="&", start=0.5, end=0.6),
        Word(word="D", start=0.7, end=0.8),
        Word(word="teams", start=0.9, end=1.2),
        Word(word="state-of-the-art", start=1.3, end=2.0),
    )
)
"""A section whose voice gave back `&` as its own word and said one hyphenated word."""


def test_a_phrase_with_a_symbol_or_a_hyphenated_word_resolves_to_its_first_word() -> None:
    assert anchor_time(*heard(Cue(id="1.1:a", phrase="R & D"), SYMBOLS)) == 0.3
    assert anchor_time(*heard(Cue(id="1.1:a", phrase="state of the art"), SYMBOLS)) == 1.3


def test_the_phrase_offered_for_a_symbol_or_a_hyphenated_word_resolves_on_its_first_word() -> None:
    offered = nearest_phrase(Cue(id="1.1:a", phrase="R & D team"), SYMBOLS)
    assert offered is not None
    assert anchor_time(*heard(Cue(id="1.1:a", phrase=offered), SYMBOLS)) == 0.3
    offered = nearest_phrase(Cue(id="1.1:a", phrase="teams state of the arts"), SYMBOLS)
    assert offered is not None
    assert anchor_time(*heard(Cue(id="1.1:a", phrase=offered), SYMBOLS)) == 0.9


@pytest.mark.parametrize(("offset", "codes"), [(0.1, []), (0.2, [Code.CUE_PAST_END]), (1.0, [Code.CUE_PAST_END])])
def test_a_cue_at_or_past_the_end_of_its_section_is_an_error(offset: float, codes: list[Code]) -> None:
    """The film cuts the section away at its length, so a cue that resolves there or later is never seen."""
    block = CuedSection(number=1, cues=(Cue(id="1.1:a", phrase="$end", offset_seconds=offset),))
    _sections, found, _notes = resolve_sections(
        [block], {1: WORDS}, clips=set(), estimated=set(), spans={1: 2.5}, stage=Stage.CUE
    )
    assert [one.code for one in found] == codes
    if found:
        assert found[0].severity is Severity.ERROR
        assert f"{2.3 + offset:.2f}s" in found[0].message and "2.50s" in found[0].message
