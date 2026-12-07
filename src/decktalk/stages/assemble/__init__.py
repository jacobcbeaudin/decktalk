"""Stage 5: the recordings, the narration, the clips and the score become one film.

    cut.py        every section as one silent mp4, and the placements
    mix.py        the whole soundtrack as one filter graph, one `MixInput` per layer
    loudness.py   the two-pass normalization and what it measured
    publish.py    captions, chapters, the transcript, the poster and the atomic final file
    captioned.py  the captioned copy, whose captions the page draws over the finished film

The order is fixed. Each section is cut to its span and the sections are joined with no gaps. The
soundtrack is mixed over a silent anchor of the picture's length. The mix is normalized to the EBU
R128 target unless any take is a placeholder, whose clicks the a/v check listens for, or the run
asks for no loudness pass. Then the captions, the chapters, the placements and the transcript are
drafted, the finished film is renamed into place in one step, the drafts are moved in beside it, the
captioned copy of the film that was replaced is removed, and the poster is drawn. When `[output]
captioned` asks for it, the captioned copy is drawn over the finished film last, and a project with
no page to draw it is refused before anything is cut.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

from decktalk.artifacts import Placements, Takes
from decktalk.captions import CaptionCue
from decktalk.errors import ToolError
from decktalk.events import Level, Unit
from decktalk.inputs import Inputs
from decktalk.inputs.timeline import narration_offsets
from decktalk.machine.run import Run
from decktalk.media import audio, ffmpeg
from decktalk.page import SECOND_DIGITS
from decktalk.pipeline import Stage
from decktalk.results import AssembleResult, RenderedSection, counted
from decktalk.stages.assemble.captioned import remove_captioned, require_a_drawing_page, write_captioned
from decktalk.stages.assemble.cut import Rendered, placements_of, remove_stray_videos, render_sections, rendered_starts
from decktalk.stages.assemble.loudness import loudness_findings, measured, normalize_loudness
from decktalk.stages.assemble.mix import MixPlan, encode_soundtrack, mix_soundtrack
from decktalk.stages.assemble.publish import (
    build_captions,
    build_chapters,
    clip_words,
    film_words,
    narrated_turns,
    publish,
    render_poster,
    sound_captions,
    spoken_cues,
    uncaptioned_sounds,
    with_sound_captions,
    write_caption_files,
    write_transcript_page,
)
from decktalk.stages.record import refuse_stale_cue_times, stale_recording

ENCODE_PASS = "encode the soundtrack"
CAPTIONS_PASS = "write the captions"
PUBLISH_PASS = "publish the film"
"""Truth: the passes after the mix, each named by the label a renderer prints beside its count."""

DELIVERY_PASSES: tuple[str, ...] = ("mix the soundtrack", ENCODE_PASS, CAPTIONS_PASS, PUBLISH_PASS)
"""Truth: the passes that follow the section videos, in the order the encoder and the writers run them.

They are named rather than counted, so the count a renderer reads and the label it prints beside it
come from one list and a pass added here reaches both. The mix is labelled with how many layers it
mixed.
"""

BESIDE_THE_FILM: tuple[str, ...] = ("srt", "vtt", "chapters", "placements", "transcript", "words")
"""Truth: the deliverables that describe one cut of the film, which are published with it or not at all."""

CAPTIONED_PASS = "draw the captioned copy"
"""Truth: the pass that follows the others when `[output] captioned` asks for the captioned copy."""


class Passes:
    """How far through its own passes one assemble is, counted in the passes themselves.

    A renderer never works out a fraction, so the stage counts what it has finished rather than
    naming each step's number where it happens, which is how the count and the plan stay equal.
    """

    def __init__(self, run: Run, sections: int, *, captioned: bool) -> None:
        self.run = run
        self.total = sections + len(DELIVERY_PASSES) + captioned
        self.done = sections

    def finished(self, label: str) -> None:
        """One more pass is behind this run, which is the line a renderer draws its bar from."""
        self.done += 1
        self.run.progress(Stage.ASSEMBLE, done=self.done, total=self.total, unit=Unit.PASS, label=label)


def assemble(
    inputs: Inputs,
    run: Run,
    *,
    only: Sequence[int] | None = None,
    score: bool = True,
    loudness: bool = True,
    strict: bool = False,
) -> AssembleResult:
    """Cut, mix, normalize and publish the whole film, with everything a viewer receives beside it."""
    takes = inputs.takes(required=True)
    refuse_stale_cue_times(inputs, [section.number for section in inputs.document.sections])
    _say_which_recordings_are_stale(inputs, run)
    require_a_drawing_page(inputs)
    remove_stray_videos(inputs)
    captioned = inputs.settings.output.captioned
    passes = Passes(run, len(inputs.document.sections), captioned=captioned)
    rows = render_sections(
        inputs, run, takes, only=list(only) if only is not None else None, strict=strict, passes=passes.total
    )

    work = inputs.workspace.work_file("tmp.mp4")
    mixed = inputs.workspace.work_file("mix.mov")
    for path in (work, mixed):
        path.unlink(missing_ok=True)

    plan = mix_soundtrack(inputs, run, rows, takes, mixed, score=score)
    passes.finished(f"mix {len(plan.inputs)} audio layers")
    try:
        after = _deliver(inputs, run, mixed, work, takes, loudness=loudness, strict=strict)
    finally:
        mixed.unlink(missing_ok=True)
    passes.finished(ENCODE_PASS)

    # Everything that describes the film is drafted and moved in after it, so a run that stops before
    # the film is in place leaves the last film beside its own captions, placements and captioned copy.
    paths = inputs.workspace.deliverables()
    drafts = {name: inputs.workspace.work_file(f"draft.{paths[name].name}") for name in BESIDE_THE_FILM}
    placements, cues = _write_deliverables(inputs, run, rows, takes, drafts)
    passes.finished(CAPTIONS_PASS)
    stamped = publish(inputs, work, drafts)
    remove_captioned(inputs)
    for name in (*BESIDE_THE_FILM, "film"):
        run.wrote(paths[name])
    if stamped is not None:
        run.wrote(stamped)
    # The poster is drawn last, because it is one picture beside a film that is already finished.
    poster = render_poster(inputs, run, inputs.workspace.deliverables()["poster"])
    if poster is not None:
        run.wrote(poster)
    passes.finished(PUBLISH_PASS)
    if captioned:
        run.wrote(write_captioned(inputs, run, cues, placements))
        passes.finished(CAPTIONED_PASS)

    return run.result(
        AssembleResult,
        film=inputs.relative(inputs.workspace.film),
        film_seconds=ffmpeg.probe_duration(inputs.workspace.film),
        sections=_rendered_rows(inputs, rows),
        loudness=None if after is None else measured(inputs, after),
    )


def _say_which_recordings_are_stale(inputs: Inputs, run: Run) -> None:
    """Name every page section whose recording no longer matches the project, by the rule `record` skips one by.

    The film is cut from whatever recordings are on disk, and one made before its words, its cues or
    its page last changed is trimmed or padded to the new length and plays, so it is said here.
    """
    for section in inputs.document.recorded_sections:
        if not inputs.workspace.recording(section.key).exists():
            continue
        why = stale_recording(inputs, section)
        if why is not None:
            run.note(f"{why}, so the film plays the picture recorded before.", level=Level.WARNING)


def _deliver(inputs: Inputs, run: Run, mixed: Path, work: Path, takes: Takes, *, loudness: bool, strict: bool
             ) -> audio.Loudness | None:  # fmt: skip
    """Encode the mixed soundtrack to its delivery codec, normalized when there is speech to normalize.

    The encode happens exactly once, here or inside the loudness pass, so nothing a viewer hears has
    been through AAC twice.
    """
    if takes.estimated or not loudness:
        # A placeholder take is clicks and silence, and normalizing a narration that holds one would move
        # the clicks the a/v check listens for, so the pass is skipped and the result reports no loudness.
        why = "a take is a placeholder" if takes.estimated else "the run asked for no loudness pass"
        run.note(f"The loudness pass is skipped because {why}, so the soundtrack is encoded as it was mixed.")
        encode_soundtrack(inputs, mixed, work)
        return None
    after = normalize_loudness(inputs, mixed, work)
    missed = loudness_findings(inputs, run, after)
    if missed and strict:
        raise ToolError(
            f"the mix missed the loudness it was mastered to in {counted(len(missed), 'way')}.",
            hint="Publish it as it is, or change the loudness keys of [audio] to what this film is for.",
        )
    return after


def _write_deliverables(inputs: Inputs, run: Run, rows: list[Rendered], takes: Takes, paths: Mapping[str, Path]
                        ) -> tuple[Placements, list[CaptionCue]]:  # fmt: skip
    """Write the captions, the chapters, the placements and the transcript to `paths`, and give back the placements
    and the captions written."""
    starts = rendered_starts(rows)
    offsets = narration_offsets([row.section for row in rows], takes, starts)
    uncaptioned_sounds(inputs, run)
    narrated = narrated_turns(inputs, takes, offsets)
    inside = clip_words(inputs, rows)
    clips = [cue for words in inside for cue in spoken_cues(words)]
    spoken = sorted(build_captions(inputs, narrated) + clips, key=lambda cue: cue.start)
    cues = with_sound_captions(spoken, sound_captions(inputs, starts))
    chapters = build_chapters(rows, inputs.chapters())
    write_caption_files(paths, cues, chapters)
    placements = placements_of(inputs, rows)
    placements.write(paths["placements"])
    write_transcript_page(inputs, paths["transcript"], placements, takes, narrated=narrated, inside=inside)
    film_words(narrated, inside).write(paths["words"])
    return placements, cues


def _rendered_rows(inputs: Inputs, rows: list[Rendered]) -> tuple[RenderedSection, ...]:
    """Every section as the result publishes it, which is where it plays and what stood in for it."""
    starts = rendered_starts(rows)
    return tuple(
        RenderedSection(
            section=row.number,
            key=row.key,
            file=inputs.relative(row.path),
            start_seconds=round(starts[row.number], SECOND_DIGITS),
            seconds=round(row.seconds, SECOND_DIGITS),
            substitute=row.substitute,
        )
        for row in rows
    )


__all__ = ["MixPlan", "Rendered", "assemble"]
