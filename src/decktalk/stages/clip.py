"""A span of one built section, cut into its own file with its own sound and its own words.

    decktalk clip --section 3 --start 4 --end 9 --out media/answer.mp4

The picture is a run of whole frames of `build/sections/NN.mp4` and the sound is the finished film's
over the same span, so a clip is a piece of the film rather than a second render of it: it carries
the narration, every turn of a dialogue, the effects and the score, as the film mixed them. The
words file beside it lists every word wholly inside the span, in seconds after the clip starts,
which is what a `[[section]]` playing this clip needs to caption it.

The clock is the section's own: zero is where the section starts, and the silence a section's lead
puts before its first word is part of the span like anything else. It is read through `words`, so
the two commands can never disagree about where a word sits.

One noun names a short video file whoever made it, so a clip an author supplies and a clip DeckTalk
cuts are the same kind of thing under the same name.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from decktalk.artifacts import ClipWords, SpokenWord, words_beside
from decktalk.errors import InputError, NotBuiltError
from decktalk.events import Level
from decktalk.files import drafted
from decktalk.inputs import Inputs, RecordedSection
from decktalk.inputs.paths import at
from decktalk.machine.run import Run
from decktalk.media import ffmpeg
from decktalk.media.encode import Encoder
from decktalk.page import SECOND_DIGITS
from decktalk.pipeline import Artifact
from decktalk.results import ClipResult, SectionWords
from decktalk.stages.words import row_of

FRAME_SLACK = 0.5
"""Truth: half a frame, which is the most a span may pass the last frame by and still name it."""

EDGE_FADE_SECONDS = 0.01
"""Calibration: how long the clip's sound fades at each edge, which is short enough not to be heard as a fade.

A span cut inside a word ends on a sample that is not zero, and a cut straight to silence there is a
click. Ten milliseconds is under the shortest sound a listener can place, so the fade removes the
click without softening the word.
"""

WORD_SLACK_SECONDS = 0.001
"""Truth: how far outside the span a word may sit and still count as inside it, which is one millisecond.

A span is rounded to whole frames and a word time is rounded to milliseconds, so a word that ends
exactly where the span does can land a rounding step past it and would otherwise be dropped.
"""


def clip(
    inputs: Inputs,
    run: Run,
    *,
    section: int,
    start: float,
    end: float,
    out: Path,
    gain_db: float = 0.0,
    hold_seconds: float = 0.0,
) -> ClipResult:
    """Cut the span from `start` to `end` of one built page section into `out`, with its words beside it.

    Each end of the span is rounded to the nearest whole frame, because a clip that began mid-frame
    would play its first frame twice, and a span that rounds to no frame is refused. `hold_seconds`
    holds the last frame in silence after the span, which is how a clip ends on the picture it made
    rather than on the next thing the film did.
    """
    played = _page_section(inputs, section)
    video = _section_video(inputs, played)
    sound = _sound_of(inputs, section)
    settings = inputs.settings.video
    fps = settings.fps
    span = _span(inputs, video, start=start, end=end, hold_seconds=hold_seconds, fps=fps)
    film = _out_path(inputs, out, video)
    words_file = words_beside(film)

    said = row_of(inputs, inputs.takes(required=True), section)
    inside, cut = _clip_words(said, span.first_seconds, span.last_seconds)
    # The encode writes a draft, so a cut that fails or is stopped leaves the clip that was there whole.
    with drafted(film) as draft:
        _render(inputs, video, sound, draft, span=span, gain_db=gain_db, fps=fps)
    for word in cut:
        run.note(
            f"The span from {span.first_seconds:g}s to {span.last_seconds:g}s cuts the word {word!r} in two, "
            "so the words file leaves it out.",
            level=Level.WARNING,
        )
    if said.estimated:
        run.note(
            f"Section {section} carries placeholder narration, so every word time in this clip is an estimate.",
            level=Level.WARNING,
        )
    run.wrote(film)
    run.wrote(ClipWords(words=inside).write(words_file))
    return run.result(
        ClipResult,
        section=section,
        file=inputs.relative(film),
        words_file=inputs.relative(words_file),
        start_seconds=span.first_seconds,
        end_seconds=span.last_seconds,
        seconds=span.total_seconds,
        hold_seconds=span.hold_seconds,
        gain_db=gain_db,
        estimated=said.estimated,
    )


@dataclass(frozen=True)
class _Span:
    """The whole frames one clip plays, and the silence it holds after them."""

    first: int
    last: int
    hold: int
    fps: int

    @property
    def first_seconds(self) -> float:
        """Where the clip's first frame sits in its section, in seconds."""
        return round(self.first / self.fps, SECOND_DIGITS)

    @property
    def last_seconds(self) -> float:
        """Where the clip's last frame ends in its section, which is where the next frame would start."""
        return round(self.last / self.fps, SECOND_DIGITS)

    @property
    def hold_seconds(self) -> float:
        """How long the last frame is held after the span, rounded to the frames it really holds."""
        return round(self.hold / self.fps, SECOND_DIGITS)

    @property
    def total_seconds(self) -> float:
        """How long the clip runs, which is its span and its hold together."""
        return round((self.last - self.first + self.hold) / self.fps, SECOND_DIGITS)


def _page_section(inputs: Inputs, number: int) -> RecordedSection:
    """The page section this clip is cut from, or a refusal naming what that section really is."""
    found = inputs.document.section(number)
    if found is None:
        raise InputError(
            f"section {number} is not in {inputs.relative(inputs.root / 'decktalk.toml')}.",
            hint=f"The sections are {sorted(section.number for section in inputs.document.sections)}.",
        )
    if not isinstance(found, RecordedSection):
        raise InputError(
            f"section {number} plays a clip the project already has, so there is nothing to cut out of it.",
            hint="Cut a clip from a page section, which is one DeckTalk recorded.",
        )
    return found


def _section_video(inputs: Inputs, section: RecordedSection) -> Path:
    """The video of one section, or a refusal naming the command that makes it."""
    video = inputs.workspace.section_video(section.key)
    if not video.is_file():
        raise NotBuiltError(
            f"section {section.number} has no section video at {inputs.relative(video)}.",
            hint=Artifact.FINAL.next_step,
            location=at(video, inputs.root, section=section.number),
        )
    return video


@dataclass(frozen=True)
class _Sound:
    """Where a clip's sound is cut from: the finished film, and where the section starts in it."""

    path: Path
    at: float
    """Where the section's clock starts in `path`, in seconds."""


def _sound_of(inputs: Inputs, number: int) -> _Sound:
    """The finished film at the section's own place, or a refusal naming the command that makes it.

    The film's soundtrack is the one mix of everything the section plays, so a clip cut from it sounds
    as the film does there, and nothing is mixed a second time.
    """
    film = inputs.workspace.film
    placements = inputs.placements()
    placed = None if placements is None else next((row for row in placements.sections if row.section == number), None)
    if not film.is_file() or placed is None:
        raise NotBuiltError(
            f"section {number} has no place in a finished film at {inputs.relative(film)}.",
            hint=Artifact.FINAL.next_step,
            location=at(film, inputs.root, section=number),
        )
    return _Sound(path=film, at=placed.start)


def _span(inputs: Inputs, video: Path, *, start: float, end: float, hold_seconds: float, fps: int) -> _Span:
    """The whole frames the span names, refusing every span that names none."""
    if start < 0 or end <= start:
        raise InputError(
            f"the span runs from {start:g}s to {end:g}s, which starts before zero or ends before it starts.",
            hint="Write --start at 0 or later and --end after it.",
        )
    if hold_seconds < 0:
        raise InputError(
            f"--hold-seconds is {hold_seconds:g}s, which is less than no time at all.",
            hint="Write --hold-seconds 0 or more.",
        )
    length = ffmpeg.probe_duration(video)
    if end > length + FRAME_SLACK / fps:
        raise InputError(
            f"the span ends at {end:g}s and {inputs.relative(video)} runs for {length:g}s.",
            hint=f"Write --end {length:g} or earlier.",
            location=at(video, inputs.root),
        )
    first, last = round(start * fps), round(end * fps)
    if last <= first:
        raise InputError(
            f"the span from {start:g}s to {end:g}s holds no whole frame at {fps} frames per second.",
            hint=f"Make the span at least {1 / fps:.2f}s long.",
        )
    return _Span(first, last, round(hold_seconds * fps), fps)


def _out_path(inputs: Inputs, out: Path, video: Path) -> Path:
    """Where the clip is written, refusing a name that is the section video it reads."""
    film = out if out.is_absolute() else inputs.root / out
    if film.resolve() == video.resolve():
        raise InputError(
            f"--out names {inputs.relative(video)}, which is the section video this clip is read from.",
            hint="Write the clip somewhere else, such as under media/.",
            location=at(video, inputs.root),
        )
    film.parent.mkdir(parents=True, exist_ok=True)
    return film


def _render(inputs: Inputs, video: Path, sound: _Sound, film: Path, *, span: _Span, gain_db: float, fps: int) -> None:
    """Cut the picture and the sound of one span into one file, in a single pass.

    The picture passes through the frame rate filter before the hold, because ffmpeg clones only two
    frames after a trim otherwise, and the sound is the film's from the section's place plus the span.
    """
    rate = inputs.settings.audio.sample_rate
    begins = sound.at + span.first_seconds
    ends = sound.at + span.last_seconds
    played = span.last_seconds - span.first_seconds
    fade_out_at = max(played - EDGE_FADE_SECONDS, 0.0)
    total = span.total_seconds
    heard = (
        f"[1:a]aresample={rate},atrim=start={begins:.6f}:end={ends:.6f},asetpts=PTS-STARTPTS,volume={gain_db:g}dB,"
        f"afade=t=in:d={EDGE_FADE_SECONDS},afade=t=out:st={fade_out_at:.6f}:d={EDGE_FADE_SECONDS},"
        f"apad=whole_dur={total:.6f},atrim=duration={total:.6f}[a]"
    )
    picture = (
        f"[0:v]trim=start_frame={span.first}:end_frame={span.last},setpts=PTS-STARTPTS,fps={fps},"
        f"tpad=stop_mode=clone:stop={span.hold}[v]"
    )
    encoder = Encoder(inputs.settings.video, inputs.settings.audio)
    ffmpeg.run(
        *ffmpeg.source(video), *ffmpeg.source(sound.path),
        "-filter_complex", f"{picture};{heard}",
        "-map", "[v]", "-map", "[a]", "-r", str(fps), *encoder.venc, *encoder.aenc,
        "-t", f"{total:.6f}", "-movflags", "+faststart", str(film),
    )  # fmt: skip


def _clip_words(said: SectionWords, first: float, last: float) -> tuple[tuple[SpokenWord, ...], tuple[str, ...]]:
    """(the words wholly inside the span, from its start, with their voice and turn, the words it cuts in two)."""
    speakers = [(turn.voice, turn.turn) for turn in said.turns for _ in range(turn.word_count)]
    inside: list[SpokenWord] = []
    cut: list[str] = []
    for index, word in enumerate(said.words):
        voice, turn = speakers[index] if index < len(speakers) else (None, None)
        if word.start >= first - WORD_SLACK_SECONDS and word.end <= last + WORD_SLACK_SECONDS:
            inside.append(
                SpokenWord(
                    word=word.word,
                    start=round(max(0.0, word.start - first), SECOND_DIGITS),
                    end=round(min(last, word.end) - first, SECOND_DIGITS),
                    voice=voice,
                    turn=turn,
                )
            )
        elif word.start < last and word.end > first:
            cut.append(word.word)
    return tuple(inside), tuple(cut)


__all__ = ["EDGE_FADE_SECONDS", "clip"]
