"""What the document derives from its own tables: the fade of every cut and the length of a dip."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

from decktalk.errors import InputError
from decktalk.inputs import Inputs
from decktalk.inputs.document import (
    ClipSection,
    Document,
    Mix,
    PageSection,
    RenderSection,
    Transition,
    content_keys,
    frame_dip,
)
from support.projects import MINIMAL_TOML, write_project


def test_fade_flags_follow_dips_and_page_fade_in(tmp_path):
    p = Inputs.load(
        write_project(tmp_path, MINIMAL_TOML + "\n[transition]\ndips = [[0, 1]]\npage_fades_in = true\n"), environ={}
    )
    flags = p.document.fade_flags
    assert flags["00"] == (False, True)  # clip fades out into the dip
    assert flags["01"] == (False, False)  # page fades itself in, with no dip after
    assert flags["02"] == (False, False)
    p2 = Inputs.load(write_project(tmp_path, MINIMAL_TOML), environ={})  # no dips key: every cut dips
    assert p2.document.fade_flags["01"] == (False, True)
    p3 = Inputs.load(write_project(tmp_path, MINIMAL_TOML + "\n[transition]\ndips = []\n"), environ={})
    assert set(p3.document.fade_flags.values()) == {(False, False)}  # an empty list is straight cuts


def test_frame_dip_quantizes_to_whole_frames():
    assert frame_dip(0.15, 25) == 0.16  # 3.75 frames rounds up to 4
    assert frame_dip(0.15, 30) == 0.1333  # 4.5 frames rounds to the even 4
    assert frame_dip(0.001, 25) == 0.04  # never shorter than one frame
    assert frame_dip(0.0, 25) == 0.0


def test_a_project_that_writes_no_value_gets_the_default_its_field_declares() -> None:
    """The parse call and the field spell every default once, so the two cannot disagree."""
    doc = Document.from_toml(
        {
            "section": [{"number": 1, "clip": "a.mp4"}, {"number": 2, "page": "deck/a.html"}],
            "mix": {},
            "transition": {},
        },
        default_name="t",
    )
    clip, page = doc.sections
    assert isinstance(clip, ClipSection) and clip.slate_seconds == ClipSection(number=1, clip="a.mp4").slate_seconds
    assert isinstance(page, PageSection) and page.hold_seconds == PageSection(1, "a", "1").hold_seconds
    assert doc.mix == Mix() and doc.transition == Transition()


def test_an_effect_row_and_a_section_bed_are_read_under_their_singular_names() -> None:
    """Arrays of tables are singular, like `[[section]]`, and a section asks for the bed `with_ambience`."""
    doc = Document.from_toml(
        {
            "section": [{"number": 1, "page": "deck/a.html", "scene": "1", "with_ambience": True}],
            "mix": {"effect": [{"file": "media/tick.wav", "section": 1, "cue": "now"}]},
        },
        default_name="t",
    )
    (page,) = doc.sections
    assert isinstance(page, PageSection) and page.with_ambience
    assert [effect.cue for effect in doc.mix.effects] == ["now"]
    assert doc.notes == ()


def test_the_plural_effect_table_is_named_as_unknown() -> None:
    doc = Document.from_toml(
        {
            "section": [{"number": 1, "page": "deck/a.html", "scene": "1"}],
            "mix": {"effects": [{"file": "media/tick.wav", "section": 1, "cue": "now"}]},
        },
        default_name="t",
    )
    assert doc.mix.effects == ()
    assert any("effects" in note for note in doc.notes), doc.notes


def test_an_unknown_table_is_refused_with_the_nearest_one() -> None:
    """The one-voice table of an older file meets the shape that replaced it, by its nearest name."""
    with pytest.raises(InputError) as refused:
        Document.from_toml({"voice": {"provider": "elevenlabs"}}, default_name="t")
    said = str(refused.value)
    assert said.startswith("decktalk.toml: unknown table(s) ['voice']. The known tables are [")
    assert said.endswith("]. Did you mean 'voices'?")


# ---- a section whose picture an external command renders ----------------------------------------


def test_a_render_section_is_narrated_and_names_the_command_that_draws_its_picture() -> None:
    """The voice reads it like a page section, so the narration runs through it, and a command draws its picture."""
    doc = Document.from_toml(
        {
            "section": [
                {"number": 1, "page": "deck/index.html", "scene": "1"},
                {"number": 2, "render_command": ["{python}", "render/bars.py", "{motion}", "{out}"]},
            ]
        },
        default_name="t",
    )
    rendered = doc.section(2)
    assert isinstance(rendered, RenderSection)
    assert rendered.render_command == ("{python}", "render/bars.py", "{motion}", "{out}")
    assert not rendered.is_clip
    assert [one.number for one in doc.recorded_sections] == [1, 2]
    assert [one.number for one in doc.page_sections] == [1]


def test_a_render_section_refuses_the_page_keys_it_cannot_play() -> None:
    """A render section has no page, so a scene or params written on it would vanish, and each is a note instead."""
    doc = Document.from_toml(
        {
            "section": [
                {"number": 1, "render_command": ["make"], "scene": "intro", "params": {"theme": "dark"}},
            ]
        },
        default_name="t",
    )
    assert isinstance(doc.section(1), RenderSection)
    assert doc.notes == (
        "decktalk.toml: [[section]] number=1: ignoring 'params', which applies only to a page section",
        "decktalk.toml: [[section]] number=1: ignoring 'scene', which applies only to a page section",
    )


def test_a_render_command_that_is_not_a_list_of_words_is_refused() -> None:
    with pytest.raises(InputError, match="render_command"):
        Document.from_toml({"section": [{"number": 1, "render_command": "make film"}]}, default_name="t")


PAGE = {"number": 1, "page": "deck/index.html", "scene": "1"}
"""One page section, which is all a document needs to be whole."""


def test_a_clip_table_is_a_table_the_document_does_not_know() -> None:
    """A project makes no clip at build time, so `[[clip]]` is refused as any unknown table is."""
    with pytest.raises(InputError, match=r"unknown table\(s\) \['clip'\]"):
        Document.from_toml(
            {"section": [PAGE], "clip": [{"file": "deck/clips/tone.mp4", "command": ["{python}", "make", "{out}"]}]},
            default_name="t",
        )


def test_a_section_cannot_be_both_a_page_and_a_render() -> None:
    with pytest.raises(InputError, match="render_command"):
        Document.from_toml(
            {"section": [{"number": 1, "page": "deck/index.html", "render_command": ["make"]}]}, default_name="t"
        )


# ---- every number a project writes is held to its range -----------------------------------------

OUT_OF_RANGE = [
    ("[[section]]\nnumber = 3\nclip = 'media/b.mp4'\nslate_seconds = -3\n", "section.slate_seconds", 22),
    ("[transition]\ndip_seconds = 99\n", "transition.dip_seconds", 20),
    ("[transition]\ndip_seconds = 0\n", "transition.dip_seconds", 20),
    ("[mix]\nmusic_db = 40\n", "mix.music_db", 20),
    ("[mix]\nmusic_fade_out_seconds = 0\n", "mix.music_fade_out_seconds", 20),
    ("[[mix.effect]]\nfile = 'media/t.wav'\nsection = 1\ncue = 'now'\ndb = 12\n", "mix.effect.db", 23),
    ("[[section]]\nnumber = 3\npage = 'deck/b.html'\nhold_seconds = -1\n", "section.hold_seconds", 22),
]
"""The audit's probe values and their neighbours: each loaded silently before, and each sits on its own line."""


@pytest.mark.parametrize(("table", "key", "line"), OUT_OF_RANGE, ids=[key for _t, key, _l in OUT_OF_RANGE])
def test_a_number_outside_its_range_is_refused_at_its_file_and_line(tmp_path, table: str, key: str, line: int) -> None:
    """A typo reaches ffmpeg otherwise, as a negative slate or a music bed louder than the voice."""
    with pytest.raises(InputError) as refused:
        Inputs.load(write_project(tmp_path, MINIMAL_TOML + "\n" + table), environ={})
    error = refused.value
    assert f"'{key.rsplit('.', 1)[-1]}' must be" in str(error), str(error)
    assert error.location is not None
    assert error.location.file == Path("decktalk.toml") and error.location.line == line, error.location


def test_the_line_of_a_refused_section_is_the_line_in_that_section() -> None:
    """Two sections can write the same key, and the refusal opens the one that is wrong."""
    text = (
        "[[section]]\nnumber = 1\nclip = 'a.mp4'\nslate_seconds = 2\n\n"
        "[[section]]\nnumber = 2\nclip = 'b.mp4'\nslate_seconds = -2\n"
    )
    with pytest.raises(InputError) as refused:
        Document.from_toml(tomllib.loads(text), default_name="t", text=text)
    assert refused.value.location is not None and refused.value.location.line == 9


UNREAD_PARAMS = [
    ('\n[section.params]\nbogus = "1"\n', 20),
    ('params = { bogus = "1" }\n', 18),
    ('params.bogus = "1"\n', 18),
]
"""The three ways a project writes a section's params, each on the last section of the minimal project."""


@pytest.mark.parametrize(("written", "line"), UNREAD_PARAMS, ids=["table", "inline", "dotted"])
def test_a_param_no_page_reads_is_refused_where_the_project_file_is_read(tmp_path, written: str, line: int) -> None:
    """A check that passed it would let a narration be bought before the first page address refused the project."""
    with pytest.raises(InputError) as refused:
        Inputs.load(write_project(tmp_path, MINIMAL_TOML + written), environ={})
    error = refused.value
    assert "'params' names bogus, which no DeckTalk page reads." in str(error), str(error)
    assert error.location is not None
    assert error.location.file == Path("decktalk.toml") and error.location.line == line, error.location


def test_a_param_a_page_reads_is_kept(tmp_path) -> None:
    inputs = Inputs.load(write_project(tmp_path, MINIMAL_TOML + '\n[section.params]\nhud = "1"\n'), environ={})
    section = inputs.document.section(2)
    assert isinstance(section, PageSection)
    assert dict(section.params) == {"hud": "1"}


def test_the_dip_hazard_says_which_sections_a_long_dip_leaves_dark() -> None:
    """A page section fades in from the cut only when `page_fades_in` is false, so the warning names that case."""
    hazard = next(key.hazard for key in content_keys() if key.id == "transition.dip_seconds")
    assert hazard is not None and "when `page_fades_in` is false" in hazard


def test_every_bounded_content_default_sits_inside_its_own_range() -> None:
    """A default outside its range would be refused the moment a project wrote it back."""
    keys = content_keys()
    assert {"section.slate_seconds", "transition.dip_seconds", "mix.music_db", "mix.effect.db"} <= {
        key.id for key in keys
    }
    for key in keys:
        assert key.bounds is not None, key.id
        assert key.default is None or key.bounds.holds(key.default), key.id


HOSTILE_NAMES = ["x/../../../../Movies/holiday", "../holiday", "/Users/Shared/x", "a/b", "a\\b", "..", ".hidden", ""]
"""Names that would put the film outside `build/final`, or that no file name on every platform accepts."""


@pytest.mark.parametrize("name", HOSTILE_NAMES)
def test_a_project_name_that_is_more_than_a_file_name_is_refused_at_its_line(tmp_path: Path, name: str) -> None:
    """The name is joined into every path `assemble` writes and removes, so no project loads with one that leaves."""
    toml = MINIMAL_TOML.replace('name = "t"', f"name = {json.dumps(name)}")
    assert toml != MINIMAL_TOML, "the project file these tests share no longer writes the name this replaces"
    with pytest.raises(InputError) as refused:
        Inputs.load(write_project(tmp_path, toml), environ={})
    error = refused.value
    assert "'name' must be" in str(error), str(error)
    assert error.location is not None and error.location.file == Path("decktalk.toml")
    assert error.location.line == toml.splitlines().index(f"name = {json.dumps(name)}") + 1


def test_a_project_that_writes_no_name_is_called_after_its_directory() -> None:
    """A directory may be called anything a person likes, and its name holds no separator."""
    document = Document.from_toml({"section": [{"number": 1, "page": "deck/index.html"}]}, default_name="My Talk")
    assert document.name == "My Talk"
