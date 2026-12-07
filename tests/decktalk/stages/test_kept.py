"""The record a build keeps of its last assemble and verify, and whether the film on disk still stands."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from decktalk.artifacts import file_digest
from decktalk.inputs import Inputs
from decktalk.pipeline import Artifact
from decktalk.stages import kept
from support.pages import SCENE_ONE
from support.projects import load_project

TOML = """
[project]
name = "demo"

[[section]]
number = 1
page = "deck/index.html"
scene = "1"
"""
"""One page section, which is enough for a film to be assembled from."""

OPTIONS = {"only": None}
"""The options a whole build passes both stages, which the record keeps beside each digest."""


def a_film(tmp_path: Path) -> Inputs:
    """A project with a film on disk and the record of the assemble that wrote it."""
    inputs = load_project(tmp_path, TOML, page=SCENE_ONE)
    inputs.workspace.film.parent.mkdir(parents=True, exist_ok=True)
    inputs.workspace.film.write_bytes(b"film")
    film = inputs.relative(inputs.workspace.film).as_posix()
    made = kept.assemble_digest(inputs, OPTIONS)
    kept.Kept(
        assemble=kept.KeptStage(digest=made, options=OPTIONS, outputs={film: file_digest(inputs.workspace.film)})
    ).write(inputs.workspace.kept_path)
    return inputs


def test_every_artifact_the_pipeline_declares_says_when_it_is_built() -> None:
    """A stage added to the pipeline reaches the build and the report, so a new artifact may not be left out."""
    assert set(kept.BUILT) == set(Artifact)


def test_a_take_index_with_no_joined_track_is_not_the_takes_built(tmp_path: Path) -> None:
    """A narrate that stops part-way leaves the index it reached and no track, and a build must not start past it."""
    inputs = load_project(tmp_path, TOML, page=SCENE_ONE)
    inputs.workspace.narrate_dir.mkdir(parents=True)
    inputs.workspace.takes_path.write_text("{}", encoding="utf-8")
    assert not kept.BUILT[Artifact.TAKES](inputs)
    inputs.workspace.narration_path.write_bytes(b"")
    assert kept.BUILT[Artifact.TAKES](inputs)


def test_the_film_the_last_build_assembled_still_stands(tmp_path: Path) -> None:
    inputs = a_film(tmp_path)
    record = kept.read_kept(inputs)
    assert kept.assembled(inputs, record) == kept.assemble_digest(inputs, OPTIONS)


def test_a_film_rewritten_outside_the_build_no_longer_stands(tmp_path: Path) -> None:
    """A stage run on its own rewrites the film without the record, which a keeping build must not trust."""
    inputs = a_film(tmp_path)
    inputs.workspace.film.write_bytes(b"another film")
    assert kept.assembled(inputs, kept.read_kept(inputs)) is None


def test_a_record_this_version_cannot_read_keeps_nothing(tmp_path: Path) -> None:
    """Keeping nothing costs one assemble and one verify and is never wrong."""
    inputs = a_film(tmp_path)
    inputs.workspace.kept_path.write_text("{not json", encoding="utf-8")
    assert kept.read_kept(inputs) == kept.Kept()


CLIP_TOML = (
    TOML
    + """
[[section]]
number = 2
clip = "media/b-roll.mp4"
"""
)
"""A page section and a clip section, so the film reads a recording, a served page and a clip with its words."""

READ: dict[str, Callable[[Inputs], Path]] = {
    "the project file": lambda inputs: inputs.root / "decktalk.toml",
    "the script": lambda inputs: inputs.script_path,
    "the cue file": lambda inputs: inputs.cues_path,
    "a served deck file": lambda inputs: inputs.root / "deck/style.css",
    "the clip": lambda inputs: inputs.root / "media/b-roll.mp4",
    "the words beside the clip": lambda inputs: inputs.root / "media/b-roll.words.json",
    "the take index": lambda inputs: inputs.workspace.takes_path,
    "the joined narration": lambda inputs: inputs.workspace.narration_path,
    "the cue times": lambda inputs: inputs.workspace.cue_times_path,
    "a recording": lambda inputs: inputs.workspace.recording("01"),
    "a generated sound": lambda inputs: inputs.workspace.score_dir / "music.mp3",
    "a joined sound": lambda inputs: inputs.workspace.joined_dir / "music.mp3",
}
"""Each file an assemble reads, by what it is, which is every input a kept film has to answer to."""


def a_built_tree(tmp_path: Path) -> Inputs:
    """A project in which every file an assemble reads is on disk, so a change to one is a change of bytes."""
    inputs = load_project(tmp_path, CLIP_TOML, page=SCENE_ONE, script="# One\n", cues={}, media=("media/b-roll.mp4",))
    for path in (find(inputs) for find in READ.values()):
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_bytes(b"as built")
    return inputs


@pytest.mark.parametrize("what", READ)
def test_a_change_to_any_file_the_film_was_made_from_changes_the_digest(tmp_path: Path, what: str) -> None:
    """A digest that missed one of these would keep a film its inputs no longer describe."""
    inputs = a_built_tree(tmp_path)
    before = kept.assemble_digest(inputs, OPTIONS)
    with READ[what](inputs).open("ab") as handle:
        handle.write(b" and edited")
    assert kept.assemble_digest(inputs, OPTIONS) != before


def test_a_file_the_film_never_reads_leaves_the_digest_alone(tmp_path: Path) -> None:
    inputs = a_built_tree(tmp_path)
    before = kept.assemble_digest(inputs, OPTIONS)
    (inputs.root / "notes.md").write_text("A note to self.", encoding="utf-8")
    (inputs.root / "media/unused.mp4").write_bytes(b"spare")
    assert kept.assemble_digest(inputs, OPTIONS) == before
