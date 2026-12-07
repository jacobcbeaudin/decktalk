"""Writing one take, placing it, and joining every take into one narration track."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from pydantic import ValidationError

from decktalk.artifacts import (
    AlignedWords,
    AlignmentInputs,
    AudioPrint,
    EstimatedWords,
    Placed,
    ProviderWords,
    Take,
    Takes,
    TimedBy,
    TurnKey,
    Words,
    take_file,
    words_file,
)
from decktalk.events import TakeCharged
from decktalk.inputs import Inputs
from decktalk.media import audio, ffmpeg
from decktalk.results import TakeOutcome, Word
from decktalk.speech import SpeechFactory, canonical_text
from decktalk.stages.cost import Buy
from decktalk.stages.narrate import narrate, take_states
from decktalk.stages.narrate.plan import placeholder_inputs
from decktalk.stages.narrate.takes import (
    PLACEHOLDER_CLOSE_SECONDS,
    charge_take,
    first_words,
    join_takes,
    place,
    retimed,
    take_row,
    write_placeholder_take,
)
from support.fakes import FakeFfmpeg, FakeVoice
from support.runs import Watched
from support.takes import (
    TAIL_TAKE_DURATION,
    TAIL_TAKE_SOUND_END,
    TAKE_SUFFIX,
    a_take,
    tail_take_words,
)

from .conftest import DIALOGUE, WITH_A_GUEST, a_paid_take


def test_placing_a_row_reads_its_own_section_and_keeps_its_sound_end(inputs: Inputs) -> None:
    """Placing is arithmetic over the row and its section's settings, so it never reads a take."""
    placed = place(inputs, a_paid_take().model_copy(update={"sound_end_seconds": 0.8}), gap=None)
    assert placed.sound_end_seconds == pytest.approx(0.8)
    assert placed.lead_seconds == pytest.approx(0.5)
    assert placed.tail_seconds == pytest.approx(0.7)
    assert placed.span_seconds == pytest.approx(2.0)


@pytest.mark.usefixtures("fake_ffmpeg")
def test_a_placeholder_take_writes_its_audio_and_its_words(inputs: Inputs) -> None:
    inputs.workspace.narrate_dir.mkdir(parents=True, exist_ok=True)
    (section,) = [s for s in inputs.spoken() if s.number == 1]
    digest = placeholder_inputs(inputs, section).digest
    row, written = write_placeholder_take(inputs, section, section.turns[0], "Open", digest)
    assert [path.name for path in written] == [take_file(digest, TAKE_SUFFIX), words_file(digest)]
    assert all(path.exists() for path in written)
    assert row.voiced is False
    assert row.section == 1
    words = Words.read(inputs.workspace.narrate_dir / words_file(digest))
    assert words is not None
    assert [word.word for word in words.words] == ["A", "bowl", "A", "ball"]


@pytest.mark.usefixtures("fake_ffmpeg")
def test_a_placeholder_take_closes_on_silence_so_its_sound_end_can_be_read(
    inputs: Inputs, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[float] = []
    monkeypatch.setattr(audio, "write_clicks", lambda path, duration, times, **_k: asked.append(duration))
    inputs.workspace.takes.mkdir(parents=True, exist_ok=True)
    (section,) = [s for s in inputs.spoken() if s.number == 1]
    (inputs.workspace.takes / take_file("000000000000000d", TAKE_SUFFIX)).write_bytes(b"")
    write_placeholder_take(inputs, section, section.turns[0], "Open", "000000000000000d")
    assert asked == [pytest.approx(section.placeholder_seconds(inputs.settings.narration) + PLACEHOLDER_CLOSE_SECONDS)]


@pytest.mark.usefixtures("fake_ffmpeg")
def test_a_placeholder_made_again_and_stopped_while_it_encodes_leaves_the_one_it_had(
    inputs: Inputs, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A `--force` remake stopped mid-encode keeps the old audio whole beside its words, rather than a half file that
    `find` would call held and every later run would play."""
    inputs.workspace.narrate_dir.mkdir(parents=True, exist_ok=True)
    (section,) = [s for s in inputs.spoken() if s.number == 1]
    digest = placeholder_inputs(inputs, section).digest
    _row, (made, _words) = write_placeholder_take(inputs, section, section.turns[0], "Open", digest)
    made.write_bytes(b"the whole placeholder")

    def stopped(*args: str) -> None:
        Path(args[-1]).write_bytes(b"half")
        raise KeyboardInterrupt

    monkeypatch.setattr(ffmpeg, "run", stopped)
    with pytest.raises(KeyboardInterrupt):
        write_placeholder_take(inputs, section, section.turns[0], "Open", digest)
    assert made.read_bytes() == b"the whole placeholder"
    assert sorted(path.name for path in inputs.workspace.narrate_dir.iterdir()) == sorted(
        [made.name, words_file(digest)]
    )


def test_a_voiced_take_is_charged_on_the_stream_once(inputs: Inputs, watched: Watched) -> None:
    """The line a host's ledger reads carries the section, the take, its characters and its price."""
    (section,) = [s for s in inputs.spoken() if s.number == 1]
    buy = Buy(
        characters=len(canonical_text(section.pieces)),
        seconds=section.estimated_seconds(inputs.settings.narration),
        sections=(1,),
        voice=inputs.voices["narrator"],
    )
    charge_take(inputs, watched.run, section, section.turns[0], "00000000000000af", buy)
    (charged,) = watched.of(TakeCharged)
    assert charged.section == 1
    assert charged.digest == "00000000000000af"
    assert charged.characters == len(canonical_text(section.pieces))
    assert charged.dollars == pytest.approx(len(canonical_text(section.pieces)) / 1000 * 0.30)


@pytest.mark.usefixtures("fake_ffmpeg")
def test_the_narration_is_joined_in_the_order_the_index_holds(inputs: Inputs, monkeypatch: pytest.MonkeyPatch) -> None:
    """The index is the one order the narration plays in, so the join never reads the script."""
    placed: list[audio.Placement] = []
    monkeypatch.setattr(audio, "concat_audio", lambda parts, _out, **_k: placed.extend(parts))
    index = Takes(
        script="script.md",
        model="m",
        output_format="mp3_44100_128",
        sections=(
            a_paid_take(1, digest="0000000000000001").model_copy(
                update={"sound_end_seconds": 0.8, "lead_seconds": 0.5, "tail_seconds": 0.7}
            ),
            a_paid_take(2, digest="0000000000000002").model_copy(
                update={"sound_end_seconds": 0.4, "lead_seconds": 0.1, "tail_seconds": 0.2}
            ),
        ),
    )
    join_takes(inputs, index)
    assert [part.path.name for part in placed] == [
        take_file("0000000000000001", TAKE_SUFFIX),
        take_file("0000000000000002", TAKE_SUFFIX),
    ]
    assert [part.lead for part in placed] == [0.5, 0.1]
    assert [part.play for part in placed] == [0.8, 0.4]
    assert [part.tail for part in placed] == [0.7, 0.2]


@pytest.mark.usefixtures("fake_ffmpeg")
def test_a_join_stopped_while_it_encodes_leaves_no_short_track(inputs: Inputs, monkeypatch: pytest.MonkeyPatch) -> None:
    """A later stage mixes whatever track it finds, so a join that did not finish must not leave one."""

    def stopped(_parts: object, out: Path, **_settings: object) -> None:
        out.write_bytes(b"half")
        raise KeyboardInterrupt

    monkeypatch.setattr(audio, "concat_audio", stopped)
    index = Takes(script="script.md", model="m", output_format="mp3_44100_128", sections=(a_paid_take(1),))
    narration = inputs.workspace.narration_path
    with pytest.raises(KeyboardInterrupt):
        join_takes(inputs, index)
    assert list(narration.parent.iterdir()) == []


VOICED = "0000000000000abc"
"""A voiced take's digest, held in the takes directory by the tests that read its words."""

SAID = (Word(word="A", start=0.0, end=0.3), Word(word="bowl", start=0.3, end=0.7))


def hold(inputs: Inputs, said: ProviderWords) -> None:
    """Hold the voiced take `VOICED` with `said` as the words its voice sent."""
    inputs.workspace.takes.mkdir(parents=True, exist_ok=True)
    (inputs.workspace.takes / take_file(VOICED, TAKE_SUFFIX)).write_bytes(b"take")
    said.write(inputs.workspace.takes / words_file(VOICED))


SOUND_END = 1.0
"""Where every take's sound ends in these tests, which the fake measurement answers."""


@pytest.fixture
def measured(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every take whose sound end was measured, by file name, each measurement answering `SOUND_END`."""
    asked: list[str] = []
    monkeypatch.setattr(audio, "sound_end", lambda path, **_levels: asked.append(path.name) or SOUND_END)
    return asked


@pytest.mark.usefixtures("fake_ffmpeg", "measured")
def test_a_row_says_who_timed_its_words_and_the_model_that_spoke(inputs: Inputs) -> None:
    (section,) = [s for s in inputs.spoken() if s.number == 1]
    hold(
        inputs, ProviderWords(words=SAID, model_digest="sha256:5eed", audio=AudioPrint.of(b"take", suffix=TAKE_SUFFIX))
    )
    row = take_row(inputs, section, section.turns[0], "Open", VOICED)
    assert (row.voiced, row.timed_by, row.alignment, row.model_digest) == (True, TimedBy.PROVIDER, None, "sha256:5eed")
    assert row.speech_end_seconds == SAID[-1].end
    keyed = AlignmentInputs(audio="a" * 16, words=("A", "bowl"), aligner="x", revision="1", model_digest="m")
    aligned = AlignedWords(words=SAID, inputs=keyed, generation=1)
    moved = retimed(row, aligned)
    assert (moved.timed_by, moved.alignment, moved.model_digest) == (TimedBy.ALIGNED, keyed.key, "sha256:5eed")
    assert retimed(moved, EstimatedWords(words=SAID)).alignment is None
    inputs.workspace.narrate_dir.mkdir(parents=True, exist_ok=True)
    placeholder = placeholder_inputs(inputs, section).digest
    row, _written = write_placeholder_take(inputs, section, section.turns[0], "Open", placeholder)
    assert (row.voiced, row.timed_by, row.model_digest) == (False, TimedBy.ESTIMATED, None)


@pytest.mark.usefixtures("fake_ffmpeg", "measured")
def test_a_row_holds_where_its_take_sound_starts_and_its_first_word_starts_there(
    inputs: Inputs, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The voice timed "A" from the take's first sample, and the take is silent for its first 0.12 s."""
    monkeypatch.setattr(audio, "sound_start", lambda _path, **_levels: 0.12)
    hold(inputs, ProviderWords(words=SAID, audio=AudioPrint.of(b"take", suffix=TAKE_SUFFIX)))
    (section,) = [s for s in inputs.spoken() if s.number == 1]
    row = take_row(inputs, section, section.turns[0], "Open", VOICED)
    assert row.sound_start_seconds == 0.12
    heard = inputs.take_words_of(row).words
    assert SAID[0].start == 0.0
    assert heard[0] == Word(word=SAID[0].word, start=0.12, end=SAID[0].end)
    assert heard[1:] == SAID[1:]
    assert all(word.start <= word.end for word in heard)
    # The record the voice sent is read and never rewritten, so no later reading moves the word again.
    kept = ProviderWords.read(inputs.workspace.takes / words_file(VOICED))
    assert kept is not None and kept.words == SAID


def test_a_row_ends_its_speech_where_the_take_sound_ends_when_its_last_word_runs_on(
    inputs: Inputs, fake_ffmpeg: FakeFfmpeg, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The real take's provider gave its last word to the end of the file, past the sound the join plays."""
    fake_ffmpeg.duration_seconds = TAIL_TAKE_DURATION
    monkeypatch.setattr(audio, "sound_end", lambda _path, **_levels: TAIL_TAKE_SOUND_END)
    said = tail_take_words()
    hold(inputs, said)
    (section,) = [s for s in inputs.spoken() if s.number == 1]
    row = take_row(inputs, section, section.turns[0], "Open", VOICED)
    assert (row.sound_end_seconds, row.speech_end_seconds) == (TAIL_TAKE_SOUND_END, TAIL_TAKE_SOUND_END)
    keyed = AlignmentInputs(
        audio="a" * 16, words=tuple(w.word for w in said.words), aligner="x", revision="1", model_digest="m"
    )
    moved = retimed(row, AlignedWords(words=said.words, inputs=keyed, generation=1))
    assert moved.speech_end_seconds == TAIL_TAKE_SOUND_END


@pytest.mark.usefixtures("fake_ffmpeg")
def test_a_take_with_no_word_times_keeps_the_model_its_voice_served_on_its_row(
    inputs: Inputs, measured: list[str]
) -> None:
    """The served model belongs to the take, so it reaches the row even while DeckTalk estimates its words.

    The words are estimated over the take's sound, and that sound end is the row's, measured once.
    """
    held = ProviderWords(timed=False, model_digest="sha256:5eed", audio=AudioPrint.of(b"take", suffix=TAKE_SUFFIX))
    hold(inputs, held)
    (section,) = [s for s in inputs.spoken() if s.number == 1]
    words, said = first_words(inputs, section.spoken, VOICED, SOUND_END)
    assert said == held
    assert type(words) is EstimatedWords and [w.word for w in words.words] == ["A", "bowl", "A", "ball"]
    assert (words.end or 0.0) <= SOUND_END
    measured.clear()
    row = take_row(inputs, section, section.turns[0], "Open", VOICED)
    assert (row.timed_by, row.model_digest, row.alignment) == (TimedBy.ESTIMATED, "sha256:5eed", None)
    assert (row.sound_end_seconds, measured) == (SOUND_END, [take_file(VOICED, TAKE_SUFFIX)])


def test_a_take_with_its_own_words_plays_them_first(inputs: Inputs) -> None:
    own = ProviderWords(words=(Word(word="A", start=0.0, end=0.4),), audio=AudioPrint.of(b"take", suffix=TAKE_SUFFIX))
    hold(inputs, own)
    assert first_words(inputs, "A.", VOICED, SOUND_END) == (own, own)


# ---- turns on the section clock -----------------------------------------------------------------


def turn_row(section: int, turn: int, *, sound: float, lead: float, tail: float, voice: str = "narrator") -> Take:
    """One take index row of one turn, placed by hand at these numbers."""
    return a_take(
        section,
        turn=turn,
        voice=voice,
        seconds=sound,
        digest=f"{section:08x}{turn:08x}",
        lead_seconds=lead,
        tail_seconds=tail,
    )


DIALOGUE_INDEX = Takes(
    script="script.md",
    model="m",
    output_format="mp3_44100_128",
    sections=(
        turn_row(1, 1, sound=2.0, lead=0.5, tail=0.7),
        turn_row(2, 1, sound=1.0, lead=0.5, tail=0.3),
        turn_row(2, 2, sound=1.5, lead=0.0, tail=0.4, voice="guest"),
        turn_row(2, 3, sound=0.5, lead=0.0, tail=0.7),
    ),
)
"""A one-turn section, then a dialogue of three turns: the narrator, the guest, the narrator."""


def test_a_section_runs_for_its_lead_its_turns_their_gaps_and_its_tail() -> None:
    assert DIALOGUE_INDEX.span_seconds(2) == round(0.5 + 1.0 + 0.3 + 1.5 + 0.4 + 0.5 + 0.7, 3)
    assert DIALOGUE_INDEX.placed[2] == Placed(start=3.2, end=8.1, speech_end=7.4)
    assert DIALOGUE_INDEX.placed_turns[TurnKey(2, 2)] == Placed(start=5.0, end=6.9, speech_end=6.5)
    assert DIALOGUE_INDEX.of(2) == DIALOGUE_INDEX.sections[1]
    assert [row.turn for row in DIALOGUE_INDEX.turns_of(2)] == [1, 2, 3]
    assert DIALOGUE_INDEX.numbers == (1, 2)
    assert DIALOGUE_INDEX.total_seconds == 8.1


def test_a_section_of_one_turn_is_placed_as_before() -> None:
    """The rows of a film no voice direction touches place exactly as the clock always added them."""
    index = Takes(
        script="script.md",
        model="m",
        output_format="mp3_44100_128",
        sections=(
            a_take(1, seconds=2.0, lead_seconds=0.5, tail_seconds=0.7),
            a_take(2, seconds=3.0, lead_seconds=0.5, tail_seconds=0.7),
        ),
    )
    assert index.placed == {1: Placed(0.0, 3.2, 2.5), 2: Placed(3.2, 7.4, 6.7)}
    assert index.placed_turns == {TurnKey(1, 1): index.placed[1], TurnKey(2, 1): index.placed[2]}
    assert index.span_seconds(1) == index.sections[0].span_seconds


def test_only_the_first_turn_of_a_section_has_a_lead() -> None:
    with pytest.raises(ValidationError, match="only its first turn has a lead"):
        Takes(
            script="script.md",
            model="m",
            output_format="mp3_44100_128",
            sections=(turn_row(1, 1, sound=1.0, lead=0.5, tail=0.3), turn_row(1, 2, sound=1.0, lead=0.5, tail=0.7)),
        )


@pytest.mark.parametrize(
    "keys",
    [[(1, 2)], [(1, 1), (1, 1)], [(2, 1), (1, 1)], [(1, 1), (1, 3)]],
    ids=["not-from-one", "twice", "out-of-order", "a-gap"],
)
def test_turns_ascend_and_count_from_one(keys: list[tuple[int, int]]) -> None:
    rows = tuple(turn_row(section, turn, sound=1.0, lead=0.5 if turn == 1 else 0.0, tail=0.3) for section, turn in keys)
    with pytest.raises(ValidationError, match="turn"):
        Takes(script="script.md", model="m", output_format="mp3_44100_128", sections=rows)


@pytest.mark.usefixtures("fake_ffmpeg")
def test_the_join_puts_each_gap_between_two_turns_and_one_lead_and_one_tail_around_the_section(
    make_inputs: Callable[..., Inputs],
    make_run: Callable[..., Watched],
    monkeypatch: pytest.MonkeyPatch,
    voices: dict[str, SpeechFactory],
) -> None:
    """The pause written where the voice changes is the gap, the default gap fills the other, and only the
    section's edges carry its lead and its tail."""
    guest = FakeVoice(name="dtsp")
    voices["dtsp"] = lambda _context: guest
    placed: list[audio.Placement] = []
    monkeypatch.setattr(audio, "concat_audio", lambda parts, _out, **_k: placed.extend(parts))
    project = make_inputs(toml=WITH_A_GUEST, script=DIALOGUE)
    narrate(project, make_run(project).run)
    cfg = project.settings.narration
    assert [(part.lead, part.tail) for part in placed] == [
        (cfg.lead_seconds, cfg.tail_seconds),
        (cfg.lead_seconds, 1.0),
        (0.0, cfg.turn_gap_seconds),
        (0.0, cfg.tail_seconds),
        (cfg.lead_seconds, cfg.tail_seconds),
    ]
    index = project.takes(required=True)
    assert [(row.section, row.turn, row.voice) for row in index.sections] == [
        (1, 1, "narrator"),
        (2, 1, "narrator"),
        (2, 2, "guest"),
        (2, 3, "narrator"),
        (3, 1, "narrator"),
    ]


@pytest.mark.usefixtures("fake_ffmpeg")
def test_retiming_the_pause_where_the_voice_changes_moves_the_rows_and_buys_nothing(
    make_inputs: Callable[..., Inputs], make_run: Callable[..., Watched], fake_voice: FakeVoice
) -> None:
    project = make_inputs(
        toml=WITH_A_GUEST.replace('provider = "dtsp"\nid = "af_heart"', 'id = "guest-voice"'), script=DIALOGUE
    )
    narrate(project, make_run(project, spend=True).run)
    sent = len(fake_voice.requests)
    longer = make_inputs(
        toml=WITH_A_GUEST.replace('provider = "dtsp"\nid = "af_heart"', 'id = "guest-voice"'),
        script=DIALOGUE.replace("[pause 1]", "[pause 2.5]"),
    )
    assert not take_states(longer).plan(spend=True).cost.buys
    result = narrate(longer, make_run(longer, spend=True).run)
    assert len(fake_voice.requests) == sent
    assert {row.outcome for row in result.sections} == {TakeOutcome.KEPT}
    (first, *_rest) = longer.takes(required=True).turns_of(2)
    assert first.tail_seconds == 2.5
