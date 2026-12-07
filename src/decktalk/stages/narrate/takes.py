"""Writing a placeholder take, charging a voiced one, placing each, and joining every take into one narration track.

A take is the voice's own bytes and nothing else, and no stage ever rewrites it. Each take reads one
turn of a section. Where a take lands is placement, and placement is a pure function of the take and
its own section's settings and script: a section's first turn carries its lead, the section's
`lead_seconds` or `[narration] lead_seconds`, each take plays to where its sound ends, measured from
its own bytes, each turn but the last is followed by the gap the script writes where the voice
changes or `[narration] turn_gap_seconds`, and the last is followed by the section's `tail_seconds` or
`[narration] tail_seconds`. The join puts the lead before the first take, cuts each take at its
sound end and puts its gap or the tail after it, so whatever a take holds past its sound end, such as
a breath after its last word, never plays, and the silence across every cut is one tail plus one
lead. Nothing about a neighbouring section, and nothing about whether this run voiced the take or
found it on disk, reaches those numbers, which is what lets a change to one sentence rebuild one
section and no other. None of them is part of the input digest either, so changing a lead, a gap or
a tail voices nothing, and a section of one turn lands exactly as one take always has.

A run without voice writes a placeholder, click audio of the length the words and the declared pauses come to,
with evenly spaced estimated words, so cues resolve to plausible times and the whole pipeline runs
with no credential. It clicks at every word's start and once where the last word ends, then closes
on a moment of silence, so its sound ends where its words do and it is placed exactly as a voice is.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection
from pathlib import Path

from decktalk.artifacts import (
    PLACEHOLDER_SUFFIX,
    AlignedWords,
    EstimatedWords,
    ProviderWords,
    Take,
    Takes,
    TimedBy,
    TurnKey,
    Words,
    is_placeholder,
    take_file,
    words_file,
)
from decktalk.events import TakeCharged
from decktalk.files import drafted
from decktalk.findings import Code, Finding, Location, judge
from decktalk.inputs import Inputs
from decktalk.inputs.script import ScriptSection, Turn, estimated_words
from decktalk.machine.run import Run
from decktalk.media import audio, ffmpeg
from decktalk.pipeline import Stage
from decktalk.speech import canonical_text
from decktalk.stages.cost import Buy, charge_of

PLACEHOLDER_CLOSE_SECONDS = 0.1
"""Calibration: the silence a placeholder's click audio ends on, long enough to measure where its sound ends."""


def sound_end_of(inputs: Inputs, path: Path) -> float:
    """Where one take's sound ends, read from its own bytes at the levels `[narration]` names."""
    cfg = inputs.settings.narration
    return audio.sound_end(
        path,
        noise_dbfs=cfg.sound_end_noise_dbfs,
        min_run_seconds=cfg.sound_end_min_run_seconds,
    )


def sound_start_of(inputs: Inputs, path: Path) -> float:
    """Where one take's sound starts, read from its own bytes at the levels `[narration]` names."""
    cfg = inputs.settings.narration
    return audio.sound_start(
        path,
        noise_dbfs=cfg.sound_end_noise_dbfs,
        min_run_seconds=cfg.sound_end_min_run_seconds,
    )


def place(inputs: Inputs, row: Take, *, gap: float | None) -> Take:
    """The row with its placement filled in: its lead, and its tail or gap.

    It reads the section's own settings and nothing else, so the same row under the same settings
    lands the same way on every run, whichever path wrote it. A first turn takes the section's lead
    and any other none. `gap` is the silence after a turn that is not its section's last, and None for
    the last, which takes the section's tail. Where the take's sound ends is already on the row,
    measured once when `take_row` wrote it from the take's own bytes, so placing a row never reads a
    take another of narrate's workers is still making or setting aside.
    """
    return row.model_copy(
        update={
            "lead_seconds": inputs.lead_seconds(row.section) if row.turn == 1 else 0.0,
            "tail_seconds": inputs.tail_seconds(row.section) if gap is None else gap,
        }
    )


def gap_after(inputs: Inputs, section: ScriptSection, turn: Turn) -> float | None:
    """The silence after one turn of its section, or None for the last, which the section's tail follows."""
    return None if turn.number == len(section.turns) else inputs.gap_seconds(turn)


def _timing(words: Words) -> tuple[TimedBy, str | None]:
    """Who timed these words, and the key of the alignment they are when an aligner did."""
    if isinstance(words, AlignedWords):
        return TimedBy.ALIGNED, words.inputs.key
    return (TimedBy.ESTIMATED if words.estimated else TimedBy.PROVIDER), None


def first_words(inputs: Inputs, spoken: str, digest: str, sound_end: float) -> tuple[Words, ProviderWords | None]:
    """The words a take plays before any aligner is asked, and the take's own words file.

    A take's own words when its voice sent them, or words estimated over its sound, which ends at
    `sound_end`, when it sent none. A placeholder's own words file is its estimate, so it answers None
    for the second.
    """
    said = inputs.take_words(digest)
    own = said if isinstance(said, ProviderWords) else None
    if own is not None and not own.timed:
        return EstimatedWords(words=tuple(estimated_words(spoken, sound_end))), own
    if said is None:
        return (EstimatedWords() if is_placeholder(digest) else Words()), None
    return said, own


def take_row(inputs: Inputs, section: ScriptSection, turn: Turn, chapter: str, digest: str) -> Take:
    """The take index row for one turn whose take is on disk, placed, with the fields every kind of take shares.

    Where the take's sound starts and ends is measured here, once, from its own bytes. The row plays the take's
    `first_words`, which say who timed it and, cut at its sound end, where its last word ends. The
    take's own words file names the model its voice served and the BLAKE3 of the audio it came with,
    and a placeholder has none. The row names the voice that reads the turn, as a label.
    """
    audio_path = inputs.take_places.find(digest).audio
    end = sound_end_of(inputs, audio_path)
    words, said = first_words(inputs, turn.spoken, digest, end)
    timed_by, alignment = _timing(words)
    row = Take(
        section=section.number,
        turn=turn.number,
        key=section.key,
        chapter=chapter,
        digest=digest,
        voiced=not is_placeholder(digest),
        word_count=turn.word_count,
        characters=len(canonical_text(turn.pieces)),
        estimated_seconds=turn.estimated_seconds(inputs.settings.narration),
        duration_seconds=ffmpeg.probe_duration(audio_path),
        sound_end_seconds=end,
        sound_start_seconds=sound_start_of(inputs, audio_path),
        spoken=turn.spoken,
        voice=inputs.voice_of(turn).name,
        timed_by=timed_by,
        alignment=alignment,
        model_digest=said.model_digest if said is not None else None,
        audio_blake3=said.audio.blake3 if said is not None else None,
    )
    return retimed(place(inputs, row, gap=gap_after(inputs, section, turn)), words)


def retimed(row: Take, words: Words) -> Take:
    """The placed row playing `words` in place of what it played, which moves who timed it and where its last word
    ends.

    The last word ends where the words, cut at the row's sound end, say it does, so a word its voice gave
    to the take's trailing silence ends where the join cuts the take.
    """
    timed_by, alignment = _timing(words)
    end = words.cut_at(row.sound_seconds).end
    return row.model_copy(update={"timed_by": timed_by, "alignment": alignment, "speech_end_seconds": end})


def take_label(section: int, turn: int, *, several: bool) -> str:
    """How a finding names one turn's take: by its section alone, and by its turn as well in a section of several."""
    return f"Section {section}'s take of turn {turn}" if several else f"Section {section}'s take"


def silent_takes(inputs: Inputs, index: Takes, made: Collection[TurnKey]) -> list[Finding]:
    """A `TAKE_SILENT` finding for every voiced turn this run made whose take's sound ends where it starts.

    Such a take is silence, or speech quieter than `[narration] sound_end_noise_dbfs` all the way
    through, so the join plays it as silence of its placed length. Its voice was paid, so the finding
    names the turn to buy again rather than failing the join.
    """
    several = Counter(row.section for row in index.sections)
    found: list[Finding] = []
    for row in index.sections:
        if row.turn_key not in made or not row.voiced or row.sound_seconds > 0:
            continue
        number = row.section
        take = take_label(number, row.turn, several=several[number] > 1)
        found.append(
            judge(
                Code.TAKE_SILENT,
                f"{take}, {row.digest}, holds no sound above [narration] sound_end_noise_dbfs, so its turn plays "
                f"silence. Run decktalk narrate --turn {number}.{row.turn} --spend to buy it again, or lower "
                "[narration] sound_end_noise_dbfs if it holds quiet speech.",
                Location(where=f"section {number}", file=inputs.relative(inputs.script_path), section=number),
                stage=Stage.NARRATE,
            )
        )
    return found


WORD_PAST_SOUND_SECONDS = 0.15
"""Calibration: how far past its take's sound end a word may run before the cut is said to clip it.

A word's last letter and the measured end of its sound are two readings of one moment, and they
disagree by a little on every take. Across 92 voiced takes the last word ended from 0.45 s before
its take's sound end to 0.13 s past it, with the 95th percentile at 0.09 s. What lies past the
sound end is quieter than `[narration] sound_end_noise_dbfs` by definition, so an overrun that
small is the quiet tail of the last sound. The allowance sits just above the largest of them, so a
word reported here runs further past the cut than any of those takes did.
"""


def cut_words(inputs: Inputs, index: Takes) -> list[Finding]:
    """A `TAKE_WORD_CUT` finding for every voiced turn whose take's sound ends before its words do.

    The join cuts each take at its sound end. A word its provider or its aligner placed at or past
    it is never heard, and its words play it with no length at the sound end. A word that starts
    before it and runs more than `WORD_PAST_SOUND_SECONDS` past it may lose its end. Either says the
    sound end may have been measured early, on speech quieter than `[narration]
    sound_end_noise_dbfs`, and only a listener can say whether the word sounds whole, so the finding
    is a warning. The words are read as they were timed, before any reader cuts them at the sound
    end. A kept take is judged like one this run made, because the cut is made on every join. Words
    DeckTalk estimated are spread over the take's sound, so a take that plays them is never judged,
    and a take with no sound at all is `silent_takes`' to judge.
    """
    several = Counter(row.section for row in index.sections)
    found: list[Finding] = []
    for row in index.sections:
        end = row.sound_seconds
        if not row.voiced or row.timed_by is TimedBy.ESTIMATED or end <= 0:
            continue
        timed = inputs.timed_words_of(row).words
        lost = [word.word for word in timed if word.start >= end]
        clipped = [word for word in timed if word.start < end and word.end - end > WORD_PAST_SOUND_SECONDS]
        if not lost and not clipped:
            continue
        number = row.section
        take = take_label(number, row.turn, several=several[number] > 1)
        said = []
        if lost:
            named = ", ".join(f'"{word}"' for word in lost)
            said.append(f"places {named} after its sound ends at {end:g} s, where the narration cuts the take, so "
                        f"{'it is' if len(lost) == 1 else 'they are'} never heard")  # fmt: skip
        for word in clipped:
            said.append(f'runs "{word.word}" {word.end - end:.2f} s past its sound end at {end:g} s, where the '
                        "narration cuts the take, so the end of the word may be cut off")  # fmt: skip
        found.append(
            judge(
                Code.TAKE_WORD_CUT,
                f"{take} {', and '.join(said)}. Listen to the end of the take. If a word is cut, lower [narration] "
                f"sound_end_noise_dbfs and run decktalk narrate --section {number}, or run decktalk narrate --turn "
                f"{number}.{row.turn} --spend to buy the turn again.",
                Location(where=f"section {number}", file=inputs.relative(inputs.script_path), section=number),
                stage=Stage.NARRATE,
            )
        )
    return found


def write_placeholder_take(
    inputs: Inputs, section: ScriptSection, turn: Turn, chapter: str, digest: str
) -> tuple[Take, list[Path]]:
    """Write one turn's placeholder click audio and its estimated words, and give back the row and the files.

    The audio is encoded to a draft and moved into place whole, the way a recording is, so a remake
    stopped while it encodes leaves the placeholder it had rather than a half file `find` calls held.
    One digest's placeholder is written by one writer at a time, which is the caller's to arrange.
    """
    cfg = inputs.settings.narration
    home = inputs.workspace.narrate_dir
    out = home / take_file(digest, PLACEHOLDER_SUFFIX)
    duration = turn.placeholder_seconds(cfg)
    words = turn.estimated_words(duration)
    clicks = [word.start for word in words] + ([words[-1].end] if words else [])
    with drafted(out) as draft:
        audio.write_clicks(
            draft,
            duration + PLACEHOLDER_CLOSE_SECONDS,
            clicks,
            sample_rate=inputs.settings.audio.sample_rate,
            bitrate=cfg.mp3_bitrate,
        )
    written = home / words_file(digest)
    estimated = EstimatedWords(words=tuple(words))
    estimated.write(written)
    return take_row(inputs, section, turn, chapter, digest), [out, written]


def charge_take(
    inputs: Inputs, run: Run, section: ScriptSection, turn: Turn, digest: str, buy: Buy, *, possibly: bool = False
) -> None:
    """Put the charge for one voiced take on the stream, once its voice has answered.

    A provider that bills is paid the moment it answers, so the charge goes on the stream before
    anything that could fail writes the take. A host that keeps its own ledger then records every
    take it paid for, even one whose file never reached the disk. The charge is `buy` at the bill the
    provider declares, the same buy the run was priced and approved at, so a per-second bill is
    charged on the length the script gave the take. A provider that declares it bills nothing is paid
    nothing, so its take puts no charge on the stream, and every charge line is money paid, as
    `sound.charged` is, unless it is `possibly` charged: its request was sent and its reply broke,
    so the provider may have billed it, and the line says so.
    """
    dollars = charge_of(inputs, buy)
    if dollars is None or buy.voice is None:
        return
    run.emit(
        TakeCharged,
        section=section.number,
        turn=turn.number,
        digest=digest,
        voice=buy.voice.name,
        provider=buy.voice.provider,
        characters=buy.characters,
        dollars=dollars,
        possibly_charged=possibly,
    )


def join_takes(inputs: Inputs, takes: Takes) -> Path:
    """Join the takes into one narration track, in the order the index holds them.

    The index is the one order the narration plays in, so the join reads its rows rather than the
    script, and the two can never disagree about which take follows which. Each take follows its
    row's lead of silence, plays to its sound end and is cut there, and is followed by its tail or its
    gap, so the track is exactly the arithmetic `Takes` does over the rows. The track is encoded to a
    draft and moved into place whole, so a join stopped while it encodes leaves no track rather than
    a short one a later stage would mix.
    """
    cfg = inputs.settings.narration
    narration = inputs.workspace.narration_path
    with drafted(narration) as draft:
        audio.concat_audio(
            [
                audio.Placement(
                    inputs.take_places.find(row.digest).audio,
                    lead=row.lead_seconds,
                    play=row.sound_seconds,
                    tail=row.tail_seconds,
                )
                for row in takes.sections
            ],
            draft,
            bitrate=cfg.mp3_bitrate,
            sample_rate=inputs.settings.audio.sample_rate,
        )
    return narration


__all__ = [
    "PLACEHOLDER_CLOSE_SECONDS",
    "charge_take",
    "cut_words",
    "first_words",
    "gap_after",
    "join_takes",
    "place",
    "retimed",
    "silent_takes",
    "sound_end_of",
    "sound_start_of",
    "take_label",
    "take_row",
    "write_placeholder_take",
]
