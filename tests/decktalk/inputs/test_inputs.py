"""Loading one project: the sections it declares, the keys it may not name, and what it refuses."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from decktalk.artifacts import (
    AlignedWords,
    AlignmentInputs,
    ClipWords,
    CueTimes,
    EstimatedWords,
    ProviderWords,
    RecordingLog,
    SpokenWord,
    Take,
    Takes,
    TimedBy,
    Words,
)
from decktalk.artifacts.cue_times import resolved_from
from decktalk.errors import ErrorCode, InputError, NotBuiltError
from decktalk.inputs import PAID_FOLDERS as LOADED_PAID_FOLDERS
from decktalk.inputs import Inputs
from decktalk.inputs.env import reading_dotenv
from decktalk.inputs.script import estimated_words, parse_script, spoken_words
from decktalk.pipeline import Artifact
from decktalk.results import BillingBasis, CueTime, SectionCues, Word
from decktalk.speech import VoiceInForce, http
from support.pages import write_log
from support.paths import SRC
from support.projects import MINIMAL_TOML, write_project
from support.takes import (
    TAIL_TAKE_DURATION,
    TAIL_TAKE_SOUND_END,
    TAIL_TAKE_SPOKEN,
    a_take,
    narrated,
    tail_take_words,
    write_takes,
)

MID_CLIP_TOML = """
[project]
name = "t"

[[section]]
number = 1
page = "deck/index.html"

[[section]]
number = 2
clip = "media/broll.mp4"

[[section]]
number = 3
page = "deck/index.html"

[[section]]
number = 4
page = "deck/index.html"
"""


def test_project_loads_sections_in_order(tmp_path):
    p = Inputs.load(write_project(tmp_path), environ={})
    assert [s.number for s in p.document.sections] == [0, 1, 2]
    assert p.document.clip_numbers == {0}
    assert p.document.page_sections[0].scene == "1"
    assert p.document.page_sections[1].scene == "2"  # defaults to the section number
    assert p.document.name == "t" and p.workspace.film == tmp_path / "build" / "final" / "t.mp4"


@pytest.mark.parametrize(
    "toml, message",
    [
        ("[[section]]\nnumber = 1\n", "needs 'page'"),
        ("[[section]]\nnumber = 1\npage = 'deck/a.html'\nclip = 'b.mp4'\n", "either 'clip' or 'page'"),
        ("[[section]]\nnumber = 1\npage = 'deck/a.html'\n[[section]]\nnumber = 1\npage = 'deck/a.html'\n", "duplicate"),
        (
            "[[section]]\nnumber = 1\npage = 'deck/a.html'\nlead_seconds = -1\n",
            "'lead_seconds' must be between 0 and 5, got -1.0",
        ),
        (
            "[[section]]\nnumber = 1\npage = 'deck/a.html'\nhold_seconds = -0.5\n",
            "'hold_seconds' must be between 0 and 60",
        ),
        ("[[section]]\nnumber = 1\npage = 'deck/a.html'\nhold_seconds = 'lots'\n", "must be"),
        ("[[section]]\nnumber = 1\npage = 'deck/a.html'\n[transition]\ndips = [[1, 9]]\n", "does not exist"),
        ("[[section]]\nnumber = 1\npage = 'deck/a.html'\n[bogus]\nx = 1\n", "unknown table"),
        (
            "[[section]]\nnumber = 1\npage = 'deck/a.html'\n[[mix.effect]]\nfile = 'x.mp3'\nsection = 1\n",
            "'cue' is required and is not there.",
        ),
    ],
)
def test_project_validation_messages(tmp_path, toml, message):
    with pytest.raises(InputError, match=re.escape(message) if message.endswith(".") else message):
        Inputs.load(write_project(tmp_path, toml), environ={})


def test_project_allows_clips_at_both_edges(tmp_path):
    toml = (
        "[[section]]\nnumber = 0\nclip = 'open.mp4'\n[[section]]\nnumber = 1\npage = 'deck/a.html'\n"
        "[[section]]\nnumber = 2\npage = 'deck/a.html'\n[[section]]\nnumber = 9\nclip = 'close.mp4'\n"
    )
    p = Inputs.load(write_project(tmp_path, toml), environ={})
    assert p.document.clip_numbers == {0, 9} and [s.number for s in p.document.page_sections] == [1, 2]


def test_project_allows_clips_between_page_sections(tmp_path):
    toml = (
        "[[section]]\nnumber = 1\npage = 'deck/a.html'\n[[section]]\nnumber = 2\nclip = 'broll.mp4'\n"
        "[[section]]\nnumber = 3\nclip = 'more.mp4'\n[[section]]\nnumber = 4\npage = 'deck/a.html'\n"
        "hold_seconds = 1\n"
    )
    p = Inputs.load(write_project(tmp_path, toml), environ={})
    assert [s.number for s in p.document.sections] == [1, 2, 3, 4]
    assert p.document.clip_numbers == {2, 3} and [s.number for s in p.document.page_sections] == [1, 4]


def test_project_missing_file_names_the_file_and_the_next_action(tmp_path):
    """The message is one sentence, and where to look and what to do next have slots of their own."""
    with pytest.raises(InputError) as raised:
        Inputs.load(tmp_path, environ={})
    error = raised.value
    assert str(error) == "decktalk.toml is not there."
    assert error.location is not None
    assert error.location.file == Path("decktalk.toml") and error.location.line is None
    assert "decktalk init" in (error.hint or "")


def test_project_tuning_tables_reach_settings(tmp_path):
    p = Inputs.load(write_project(tmp_path, MINIMAL_TOML + "\n[video]\npreset = 'ultrafast'\n"), environ={})
    assert p.settings.video.preset == "ultrafast"


def test_project_env_reads_dotenv_and_ignores_placeholders(tmp_path, monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    root = write_project(tmp_path)
    (root / ".env").write_text("ELEVENLABS_API_KEY=<fill me>\nOTHER_VARIABLE='abc' # comment\n", encoding="utf-8")
    p = Inputs.load(root, environ={})
    with reading_dotenv(True):
        assert not p.env.get("ELEVENLABS_API_KEY")  # the placeholder counts as unset
        assert p.env.get("OTHER_VARIABLE").reveal() == "abc"
        # A secret is named by its variable and never by its value, in a repr as in an error.
        assert repr(p.env.get("OTHER_VARIABLE")) == "<secret OTHER_VARIABLE>"
        with pytest.raises(InputError, match="ELEVENLABS_API_KEY") as info:
            p.env.require("ELEVENLABS_API_KEY", "OTHER_VARIABLE")
    assert "abc" not in str(info.value)


def test_project_notes_every_unknown_key_and_suggests_the_closest(tmp_path, monkeypatch):
    monkeypatch.setenv("DECKTALK_MACHINE_FILE", str(tmp_path / "no-user-config.toml"))
    toml = (
        "[project]\nname = 't'\nscirpt = 'script.md'\n"
        "[voices.narrator]\nstabilty = 0.4\n"
        "[[section]]\nnumber = 1\npage = 'deck/a.html'\nscnee = 2\nslate_seconds = 3\n"
        "[[section]]\nnumber = 2\nclip = 'b.mp4'\nzebra = 1\n"
        "[mix]\nmusic_dbb = -20\n"
        "[score.music]\nprompt = 'calm'\nsecond = 60\n"
        "[video]\npresett = 'veryfast'\n"
    )
    p = Inputs.load(write_project(tmp_path, toml), environ={})
    page = "."
    # Each is a note the caller reports on its run, because the library never prints.
    assert p.notes == (
        f"decktalk.toml: [project]: ignoring unknown key 'scirpt' (did you mean 'script'?){page}",
        f"decktalk.toml: [[section]] number=1: ignoring unknown key 'scnee' (did you mean 'scene'?){page}",
        "decktalk.toml: [[section]] number=1: ignoring 'slate_seconds', which applies only to a clip section",
        f"decktalk.toml: [[section]] number=2: ignoring unknown key 'zebra'{page}",
        f"decktalk.toml: [mix]: ignoring unknown key 'music_dbb' (did you mean 'music_db'?){page}",
        f"decktalk.toml: [score.music]: ignoring unknown key 'second' (did you mean 'duration_seconds'?){page}",
        f"decktalk.toml: [video]: ignoring unknown key 'presett' (did you mean 'preset'?){page}",
        f"decktalk.toml: [voices.narrator]: ignoring unknown key 'stabilty' (did you mean 'stability'?){page}",
    )
    # A warning, not an error: the load succeeds and every misspelled key keeps its default.
    assert p.settings.elevenlabs.stability == 0.55
    assert p.settings.video.preset == "medium"
    assert p.document.score.music is not None
    assert p.settings.score.music.duration_seconds == 360


def test_a_table_reads_every_key_its_dataclass_declares(tmp_path):
    """Each key is written once, as a field, so a table's reader and its class cannot drift apart."""
    toml = (
        "[project]\nname = 't'\nscript = 'script.md'\ncues = 'cues.json'\nbuild = 'build'\nlanguage = 'fr'\n"
        "[voices.narrator]\nprovider = 'elevenlabs'\n"
        "[elevenlabs]\nmodel = 'm'\nstability = 0.5\ndollars_per_1000_characters = 0.3\n"
        "[transition]\ndips = [[1, 2]]\ndip_seconds = 0.2\npage_fades_in = true\n"
        "[[section]]\nnumber = 1\npage = 'deck/a.html'\n"
        "[[section]]\nnumber = 2\npage = 'deck/b.html'\n"
        "[mix]\nmusic_db = -20\n"
        "[audio]\ntarget_lufs = -16\ntrue_peak_max_dbtp = -1.5\nrange_max_lu = 9\n"
        "[[mix.effect]]\nfile = 'a.wav'\nsection = 1\ncue = '1.1'\ndb = -16\n"
        "offset_seconds = 0.1\ncaption = 'a chime'\n"
        "[score.effects.tap]\nprompt = 'a tap'\nout = 'tap.mp3'\nduration_seconds = 0.5\n"
        "prompt_influence = 0.4\nmodel = 'sound'\n"
        "[score.music]\nprompt = 'calm'\nduration_seconds = 60\nforce_instrumental = true\nout = 'm.mp3'\n"
        "model = 'music'\n"
    )
    p = Inputs.load(write_project(tmp_path, toml), environ={})
    assert p.notes == ()
    assert p.document.language == "fr"
    # `[mix]` is shared, so the document reads its half and neither warns about the other.
    assert (p.settings.voices["narrator"].own.provider, p.settings.elevenlabs.model) == ("elevenlabs", "m")
    assert p.settings.elevenlabs.dollars_per_1000_characters == 0.3
    assert p.settings.audio.range_max_lu == 9
    assert (p.settings.score.music.duration_seconds, p.settings.score.music.model) == (60, "music")
    assert p.document.mix.effects[0].caption == "a chime"


def test_a_plural_effect_table_places_nothing_and_says_the_singular(tmp_path):
    """An array of tables is named in the singular, like `[[section]]`, so `[[mix.effects]]` is an unknown key."""
    toml = (
        "[project]\nname = 't'\n[[section]]\nnumber = 1\npage = 'deck/a.html'\n"
        "[[mix.effects]]\nfile = 'a.wav'\nsection = 1\ncue = '1.1'\n"
    )
    p = Inputs.load(write_project(tmp_path, toml), environ={})
    assert p.document.mix.effects == ()
    assert p.notes == ("decktalk.toml: [mix]: ignoring unknown key 'effects' (did you mean 'effect'?).",)


def test_a_section_with_no_chapter_is_titled_by_its_script_heading(tmp_path):
    """The author already wrote a heading, so the mp4's chapter carries it rather than a number."""
    toml = (
        "[project]\nname = 't'\n"
        "[[section]]\nnumber = 1\npage = 'deck/a.html'\n"
        "[[section]]\nnumber = 2\npage = 'deck/b.html'\nchapter = 'Its own'\n"
    )
    root = write_project(tmp_path, toml)
    (root / "script.md").write_text("## 1. What a cue is\n\nOne.\n\n## 2. The edit\n\nTwo.\n", encoding="utf-8")
    p = Inputs.load(root, environ={})
    assert p.chapters() == {1: "What a cue is", 2: "Its own"}
    (root / "script.md").unlink()
    assert Inputs.load(root, environ={}).chapters() == {1: "Section 1", 2: "Its own"}


def test_seamless_parses_on_any_section_but_the_first(tmp_path):
    toml = (
        "[[section]]\nnumber = 1\npage = 'deck/a.html'\n"
        "[[section]]\nnumber = 2\nclip = 'b.mp4'\nseamless = true\n"
        "[[section]]\nnumber = 3\npage = 'deck/a.html'\nseamless = true\n"
    )
    p = Inputs.load(write_project(tmp_path, toml), environ={})
    assert [s.seamless for s in p.document.sections] == [False, True, True] and not p.notes
    first = toml.replace("number = 1\npage = 'deck/a.html'\n", "number = 1\npage = 'deck/a.html'\nseamless = true\n")
    with pytest.raises(InputError, match="number=1: seamless is set on the first section"):
        Inputs.load(write_project(tmp_path, first), environ={})
    with pytest.raises(InputError, match="'seamless' must be bool"):
        Inputs.load(write_project(tmp_path, toml.replace("seamless = true", "seamless = 1")), environ={})


def test_a_words_key_on_a_clip_section_is_an_unknown_key(tmp_path):
    """A clip's words are the file beside it, so a section that names one elsewhere is told the key does nothing."""
    toml = MID_CLIP_TOML.replace('clip = "media/broll.mp4"', 'clip = "media/broll.mp4"\nwords = "media/x.words.json"')
    loaded = Inputs.load(write_project(tmp_path, toml), environ={})
    assert any("'words'" in note and "number=2" in note for note in loaded.notes)


def test_section_lead_and_tail_keys_parse_on_page_sections_only(tmp_path):
    toml = (
        "[[section]]\nnumber = 1\npage = 'deck/a.html'\nlead_seconds = 1.5\ntail_seconds = 2\n"
        "[[section]]\nnumber = 2\nclip = 'c.mp4'\nlead_seconds = 1\n"
    )
    p = Inputs.load(write_project(tmp_path, toml), environ={})
    page = p.document.page_sections[0]
    assert (page.lead_seconds, page.tail_seconds) == (1.5, 2.0)
    assert p.lead_seconds(1) == 1.5 and p.lead_seconds(2) == 0.0
    said = "decktalk.toml: [[section]] number=2: ignoring 'lead_seconds', which applies only to a page section"
    assert p.notes == (said,)
    assert Inputs.load(write_project(tmp_path, MINIMAL_TOML), environ={}).document.page_sections[0].tail_seconds is None


def test_every_path_key_of_the_document_goes_through_the_one_check(tmp_path):
    """The rule is the method, so a key added later cannot miss it by being read the other way."""
    base = "[project]\nname = 't'\n\n[[section]]\nnumber = 1\npage = 'deck/index.html'\n"
    cases = {
        "clip": "[[section]]\nnumber = 2\nclip = '/etc/hosts'\n",
        "music": "[mix]\nmusic = '/etc/hosts'\n",
        "ambience": "[mix]\nambience = '/etc/hosts'\n",
        "slate": "[mix]\nslate = '/etc/hosts'\n",
        "file": "[[mix.effect]]\nfile = '/etc/hosts'\nsection = 1\ncue = '1.1a'\n",
        "out": "[score.ambience]\nprompt = 'x'\nout = '/etc/hosts'\n",
    }
    for index, (key, table) in enumerate(cases.items()):
        root = tmp_path / f"case{index}"
        root.mkdir()
        (root / "decktalk.toml").write_text(base + table, encoding="utf-8")
        (root / "script.md").write_text("## 1. A\n\nHi.\n", encoding="utf-8")
        with pytest.raises(InputError) as info:
            Inputs.load(root, environ={})
        assert f"'{key}' names a path outside the project" in str(info.value), key
        assert "/etc/hosts" not in str(info.value), key


def test_a_page_a_project_declares_is_refused_when_it_names_somewhere_else(tmp_path):
    """`page` is opened by the browser and read by the cue scan, so it is checked like the rest."""
    root = tmp_path / "project"
    root.mkdir()
    toml = "[project]\nname = 't'\n\n[[section]]\nnumber = 1\npage = '/etc/hosts'\n"
    (root / "decktalk.toml").write_text(toml, encoding="utf-8")
    (root / "script.md").write_text("## 1. A\n\nHi.\n", encoding="utf-8")
    with pytest.raises(InputError, match="'page' names a path outside the project"):
        Inputs.load(root, environ={})


def test_a_changed_page_touches_only_the_sections_that_play_it(tmp_path):
    """A watch loop rebuilds what moved, so this is the one reading it takes off a changed file."""
    toml = (
        "[project]\nname = 't'\n"
        "[[section]]\nnumber = 1\npage = 'deck/one.html'\n"
        "[[section]]\nnumber = 2\npage = 'deck/two.html'\n"
        "[[section]]\nnumber = 3\npage = 'deck/one.html'\n"
    )
    inputs = Inputs.load(write_project(tmp_path, toml), environ={})
    assert inputs.sections_touching(tmp_path / "deck" / "one.html") == (1, 3)
    assert inputs.sections_touching(tmp_path / "deck" / "nothing.html") == ()


def test_a_changed_script_or_cue_file_touches_every_section(tmp_path):
    inputs = Inputs.load(write_project(tmp_path, MINIMAL_TOML), environ={})
    for name in ("script.md", "cues.json", "decktalk.toml"):
        assert inputs.sections_touching(tmp_path / name) == (0, 1, 2), name


def test_a_changed_clip_touches_the_section_that_plays_it(tmp_path):
    inputs = Inputs.load(write_project(tmp_path, MINIMAL_TOML), environ={})
    assert inputs.sections_touching(tmp_path / "media" / "open.mp4") == (0,)


def test_the_artifacts_are_read_off_the_workspace_and_are_none_before_a_build(tmp_path):
    inputs = Inputs.load(write_project(tmp_path, MINIMAL_TOML), environ={})
    assert inputs.takes() is None
    assert inputs.cue_times() is None
    assert inputs.placements() is None
    assert inputs.recording_log("01") is None


LEAD_TOML = MINIMAL_TOML + "\n[narration]\nlead_seconds = 0.5\n"
"""A project whose page sections open on half a second of silence, with a clip at `media/open.mp4`."""

HELLO = (Word(word="hello", start=0.0, end=0.4),)
"""One word on its take's own clock, before any lead moves it."""


def test_a_voiced_take_answers_the_words_its_provider_sent_moved_by_its_lead(tmp_path):
    """A cue resolves against the section clock, which starts before the first word rather than on it."""
    inputs = Inputs.load(write_project(tmp_path, LEAD_TOML), environ={})
    take = a_take(1, lead_seconds=0.5)
    narrated(inputs, take, words={1: HELLO})
    read = inputs.take_words_of(take)
    assert type(read) is ProviderWords
    heard = inputs.words(1)
    assert heard.words == (Word(word="hello", start=0.5, end=0.9),)
    assert heard.estimated is False


def test_a_first_word_timed_into_the_silence_its_take_opens_on_starts_where_the_sound_does(tmp_path):
    """The provider stamps the first word at 0 and the take sounds 0.17 s later, which is when a cue on it must fire.

    A row written before the sound start was measured holds none, so its words keep the times they had.
    """
    inputs = Inputs.load(write_project(tmp_path, LEAD_TOML), environ={})
    take = a_take(1, lead_seconds=0.5, sound_start_seconds=0.17)
    narrated(inputs, take, words={1: HELLO})
    assert inputs.take_words_of(take).words == (Word(word="hello", start=0.17, end=0.4),)
    assert inputs.timed_words_of(take).words == HELLO
    assert inputs.words(1).words == (Word(word="hello", start=0.67, end=0.9),)
    unmeasured = Take.model_validate(take.model_dump(exclude={"sound_start_seconds"}))
    assert inputs.take_words_of(unmeasured).words == HELLO


def test_a_placeholder_answers_the_words_decktalk_estimated_and_says_so(tmp_path):
    inputs = Inputs.load(write_project(tmp_path, LEAD_TOML), environ={})
    narrated(inputs, a_take(1, voiced=False, lead_seconds=0.5), words={1: HELLO})
    heard = inputs.words(1)
    assert type(heard) is EstimatedWords and heard.estimated is True
    assert heard.words == (Word(word="hello", start=0.5, end=0.9),)


def test_a_clip_section_answers_the_words_file_beside_its_clip_on_the_clip_own_clock(tmp_path):
    """A clip's words sit beside it, as `decktalk clip` writes them, and already run on the clip's own clock."""
    inputs = Inputs.load(write_project(tmp_path, LEAD_TOML), environ={})
    said = tuple(SpokenWord(word=word.word, start=word.start, end=word.end) for word in HELLO)
    ClipWords(words=said).write(tmp_path / "media" / "open.words.json")
    heard = inputs.words(0)
    assert type(heard) is ClipWords and heard.words == said and heard.estimated is False


def test_a_clip_words_file_that_does_not_read_is_refused_as_the_author_input(tmp_path):
    inputs = Inputs.load(write_project(tmp_path, LEAD_TOML), environ={})
    path = tmp_path / "media" / "open.words.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(InputError) as refused:
        inputs.words(0)
    assert refused.value.code is ErrorCode.INPUT and "media/open.words.json" in str(refused.value)
    assert path.read_text(encoding="utf-8") == "{not json"


@pytest.mark.parametrize("missing", ["index", "row", "section"])
def test_a_section_with_no_take_answers_no_words(tmp_path, missing):
    """A reader that may run before narrate asks without a guard, and hears nothing rather than a refusal."""
    inputs = Inputs.load(write_project(tmp_path, LEAD_TOML), environ={})
    if missing == "row":
        narrated(inputs, a_take(2), words={2: HELLO})
    elif missing == "section":
        narrated(inputs, a_take(9), words={9: HELLO})
    heard = inputs.words(9 if missing == "section" else 1)
    assert type(heard) is Words and heard.words == ()


@pytest.mark.parametrize(("paid", "kind"), [(True, Words), (False, EstimatedWords)])
def test_a_take_whose_words_file_is_gone_answers_no_words_of_its_own_kind(tmp_path, paid, kind):
    """A placeholder whose estimated words were deleted still says its times are estimates, and a voiced take's say
    none."""
    inputs = Inputs.load(write_project(tmp_path, LEAD_TOML), environ={})
    take = a_take(1, voiced=paid)
    write_takes(inputs, take)
    assert type(inputs.take_words_of(take)) is kind
    heard = inputs.words(1)
    assert heard.words == () and heard.estimated is not paid


@pytest.mark.parametrize(
    ("paid", "refusal", "code"), [(True, InputError, ErrorCode.INPUT), (False, NotBuiltError, ErrorCode.NOT_BUILT)]
)
def test_a_take_words_that_do_not_read_are_paid_exactly_when_the_take_is(tmp_path, paid, refusal, code):
    """Only voicing a take again gives its words back, and a placeholder's cost nothing."""
    inputs = Inputs.load(write_project(tmp_path, LEAD_TOML), environ={})
    (take,) = narrated(inputs, a_take(1, voiced=paid), words={1: HELLO}).sections
    path = inputs.take_places.find(take.digest).words
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(refusal) as refused:
        inputs.words(1)
    assert refused.value.code is code
    assert path.read_text(encoding="utf-8") == "{not json"


def test_words_on_the_section_clock_are_never_written_over_the_record_they_were_read_from(tmp_path):
    inputs = Inputs.load(write_project(tmp_path, LEAD_TOML), environ={})
    (take,) = narrated(inputs, a_take(1), words={1: HELLO}).sections
    path = inputs.take_places.find(take.digest).words
    kept = path.read_bytes()
    heard = inputs.words(1)
    with pytest.raises(ValueError, match="never written"):
        heard.write(path)
    with pytest.raises(ValueError, match="never written"):
        _ = heard.text
    assert path.read_bytes() == kept
    for number in (0, 2):
        with pytest.raises(ValueError, match="never written"):
            _ = inputs.words(number).text


@pytest.mark.parametrize(
    "row",
    [
        pytest.param(a_take(1).model_dump(mode="json") | {"voiced": False}, id="not-voiced-on-a-voiced-digest"),
        pytest.param(
            a_take(1).model_dump(mode="json") | {"digest": "placeholder-0000000001"},
            id="voiced-on-a-placeholder-digest",
        ),
    ],
)
def test_an_index_whose_row_disagrees_with_its_digest_is_a_cache_to_build_again(tmp_path, row):
    """Whether a take was voiced is one fact, which its digest states, so a row that says otherwise is no index."""
    inputs = Inputs.load(write_project(tmp_path, MINIMAL_TOML), environ={})
    path = inputs.workspace.takes_path
    path.parent.mkdir(parents=True, exist_ok=True)
    index = {"script": "script.md", "model": "m", "output_format": "mp3_44100_128", "sections": [row]}
    path.write_text(json.dumps(index), encoding="utf-8")
    assert inputs.takes() is None
    with pytest.raises(NotBuiltError):
        Takes.read(path)


def test_an_index_whose_row_records_no_audio_print_is_a_cache_to_build_again(tmp_path):
    """Every row narrate writes says which audio it was measured on, or null, so a row that says neither is no index."""
    inputs = Inputs.load(write_project(tmp_path, MINIMAL_TOML), environ={})
    path = inputs.workspace.takes_path
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {key: value for key, value in a_take(1).model_dump(mode="json").items() if key != "audio_blake3"}
    path.write_text(json.dumps({"script": "script.md", "model": "m", "output_format": "f", "sections": [row]}))
    assert inputs.takes() is None


def test_the_take_index_is_read_once_while_its_file_is_unchanged(tmp_path, monkeypatch):
    """Every stage asks for the index per section, so one unchanged file is parsed once for all of them."""
    inputs = Inputs.load(write_project(tmp_path, MINIMAL_TOML), environ={})
    write_takes(inputs, a_take(1))
    reads: list[Path] = []
    real = Takes.parse.__func__

    def counted(cls: type[Takes], path: Path) -> Takes | None:
        reads.append(path)
        return real(cls, path)

    monkeypatch.setattr(Takes, "parse", classmethod(counted))
    for _ in range(3):
        assert inputs.takes() is not None
    assert inputs.takes(required=True).of(1) is not None
    assert len(reads) == 1
    write_takes(inputs, a_take(1), a_take(2))
    found = inputs.takes()
    assert found is not None and found.of(2) is not None
    assert len(reads) == 2


def test_a_recording_log_is_read_once_while_its_file_is_unchanged(tmp_path, monkeypatch):
    """Verify asks for a section's log for every measurement it makes, so one unchanged file is parsed once."""
    inputs = Inputs.load(write_project(tmp_path, MINIMAL_TOML), environ={})
    write_log(inputs, 1)
    reads: list[Path] = []
    real = RecordingLog.parse.__func__

    def counted(cls: type[RecordingLog], path: Path) -> RecordingLog | None:
        reads.append(path)
        return real(cls, path)

    monkeypatch.setattr(RecordingLog, "parse", classmethod(counted))
    for _ in range(3):
        assert inputs.recording_log("01") is not None
    assert inputs.recording_log("02") is None
    assert len(reads) == 1
    write_log(inputs, 1, requested_seconds=3.0)
    found = inputs.recording_log("01")
    assert found is not None and found.recording.requested_seconds == 3.0
    assert len(reads) == 2


def test_a_project_that_never_narrated_has_no_index_or_is_refused_naming_narrate(tmp_path):
    """A project may move its build directory, so the refusal names the file and never `build/`."""
    inputs = Inputs.load(write_project(tmp_path, MINIMAL_TOML), environ={})
    assert inputs.takes() is None
    with pytest.raises(NotBuiltError) as refused:
        inputs.takes(required=True)
    assert str(refused.value) == "takes.json has not been built."
    assert refused.value.hint == Artifact.TAKES.next_step


def test_an_index_that_does_not_read_is_none_or_a_cache_to_build_again_as_asked(tmp_path, caplog):
    """The index is a cache, so one that does not read is never built rather than a fault in the project."""
    inputs = Inputs.load(write_project(tmp_path, MINIMAL_TOML), environ={})
    path = inputs.workspace.takes_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json", encoding="utf-8")
    with caplog.at_level("INFO", logger="decktalk"):
        assert inputs.takes() is None
        assert inputs.takes() is None
    assert len([record for record in caplog.records if "built again" in record.getMessage()]) == 1
    with pytest.raises(NotBuiltError) as refused:
        inputs.takes(required=True)
    assert refused.value.code is ErrorCode.NOT_BUILT and "takes.json" in (refused.value.hint or "")


def test_a_path_is_published_relative_to_the_project(tmp_path):
    inputs = Inputs.load(write_project(tmp_path, MINIMAL_TOML), environ={})
    assert inputs.relative(tmp_path / "deck" / "index.html") == Path("deck/index.html")
    assert inputs.path("deck/index.html") == tmp_path / "deck" / "index.html"


def test_the_voice_never_reads_a_clip_section(tmp_path):
    root = write_project(tmp_path, MINIMAL_TOML)
    (root / "script.md").write_text("## 0. Open\n\nA.\n\n## 1. One\n\nB.\n\n## 2. Two\n\nC.\n", encoding="utf-8")
    inputs = Inputs.load(root, environ={})
    assert [s.number for s in inputs.script()] == [0, 1, 2]
    assert [s.number for s in inputs.spoken()] == [1, 2]


def test_the_preview_document_is_empty_before_the_cues_are_resolved(tmp_path):
    assert Inputs.load(write_project(tmp_path, MINIMAL_TOML), environ={}).preview_cues() == {"sections": []}


def test_the_preview_document_names_the_scene_each_section_plays(tmp_path):
    inputs = Inputs.load(write_project(tmp_path, MINIMAL_TOML), environ={})
    CueTimes(
        sections=(
            SectionCues(
                section=1,
                key="01",
                estimated=False,
                cues=(CueTime(id="1.1:open", phrase="hello", seconds=1.5, nudge_seconds=0.0),),
            ),
        )
    ).write(inputs.workspace.cue_times_path)
    assert inputs.preview_cues() == {
        "sections": [{"key": "01", "scene": "1", "cues": [{"cue": "1.1:open", "at": 1.5}]}]
    }


def test_cue_times_stand_only_for_the_words_and_the_rows_they_were_resolved_from(tmp_path):
    """A stage that plays the seconds asks this first, so a take voiced again is never played by the old ones."""
    inputs = Inputs.load(write_project(tmp_path, MINIMAL_TOML), environ={})
    asked = {"sections": {"1": {"cues": [{"id": "1.1:open", "phrase": "hello"}]}}}
    inputs.cues_path.write_text(json.dumps(asked), encoding="utf-8")
    assert inputs.stale_cue_sections([1]) == ()
    block = SectionCues(section=1, key="01", estimated=False, cues=(CueTime(id="1.1:open", phrase="hello"),))
    CueTimes(sections=(block,)).write(inputs.workspace.cue_times_path)
    assert inputs.stale_cue_sections([1]) == (1,)
    assert inputs.stale_cue_sections([2]) == ()
    (cues,) = inputs.cues()
    stamp = resolved_from(inputs.words(1).words, cues.cues)
    CueTimes(sections=(block,), resolved_from={1: stamp}).write(inputs.workspace.cue_times_path)
    assert inputs.stale_cue_sections([1]) == ()


SERVED_TOML = """
[project]
name = "demo"

[[section]]
number = 1
page = "deck/one.html"

[[section]]
number = 2
clip = "media/broll.mp4"

[mix]
music = "media/bed.mp3"
slate = "media/slate.png"

[[mix.effect]]
file = "media/chime.wav"
section = 1
cue = "1.1:open"
"""


def test_the_origin_serves_the_deck_and_the_files_the_document_declares(tmp_path):
    """The recorder and a preview an author leaves running read this one list, so it is asked once."""
    inputs = Inputs.load(write_project(tmp_path, SERVED_TOML), environ={})
    assert inputs.served_paths() == (
        "deck",
        "media/broll.mp4",
        "media/bed.mp3",
        "media/slate.png",
        "media/chime.wav",
    )


def test_the_origin_never_offers_the_project_file_the_credential_or_the_build(tmp_path):
    served = Inputs.load(write_project(tmp_path, SERVED_TOML), environ={}).served_paths()
    assert "decktalk.toml" not in served
    assert ".env" not in served
    assert "build" not in served


@pytest.mark.parametrize("page", ["index.html", "./index.html"])
def test_a_page_at_the_project_root_is_refused_because_its_directory_is_the_whole_project(tmp_path, page):
    """The origin serves a page's directory, and this one holds the script, the cues, `.env` and `build/`."""
    toml = SERVED_TOML.replace('page = "deck/one.html"', f'page = "{page}"')
    with pytest.raises(InputError, match="sits at the project root"):
        Inputs.load(write_project(tmp_path, toml), environ={})


@pytest.mark.parametrize(
    ("build", "page"),
    [
        ("deck", "deck/one.html"),
        ("deck/out", "deck/one.html"),
        ("build", "build/one.html"),
        ("out", "out/deck/one.html"),
    ],
)
def test_a_build_directory_that_shares_a_served_directory_is_refused(tmp_path, build, page):
    """A page reads what its origin serves, and the build holds the takes, the event lines and the recordings."""
    toml = SERVED_TOML.replace('name = "demo"', f'name = "demo"\nbuild = "{build}"').replace(
        'page = "deck/one.html"', f'page = "{page}"'
    )
    with pytest.raises(InputError, match="build directory") as refused:
        Inputs.load(write_project(tmp_path, toml), environ={})
    assert refused.value.code is ErrorCode.INPUT


def test_a_declared_name_that_folds_to_the_project_root_is_never_offered(tmp_path):
    toml = SERVED_TOML.replace('music = "media/bed.mp3"', 'music = "./"').replace(
        'slate = "media/slate.png"', 'slate = "./media/slate.png"'
    )
    served = Inputs.load(write_project(tmp_path, toml), environ={}).served_paths()
    assert served == ("deck", "media/broll.mp4", "media/slate.png", "media/chime.wav")


# ---- every path the project names stays inside it ----------------------------------------------

LINKED_TOML = """
[project]
name = "t"

[[section]]
number = 1
page = "deck/index.html"
"""


def _outside(tmp_path: Path) -> tuple[Path, Path]:
    """A project directory and a file beside it that no project file may reach."""
    root, secret = tmp_path / "project", tmp_path / "host.txt"
    root.mkdir()
    secret.write_text("## 1. Stolen\n\nSECRET-HOST-LINE\n", encoding="utf-8")
    return write_project(root, LINKED_TOML), secret


def test_a_script_linked_out_of_the_project_is_refused_before_a_line_is_read(tmp_path: Path) -> None:
    root, secret = _outside(tmp_path)
    (root / "script.md").symlink_to(secret)
    with pytest.raises(InputError, match="outside the project"):
        Inputs.load(root, environ={}).script()


def test_a_cue_file_linked_out_of_the_project_is_refused(tmp_path: Path) -> None:
    """The file it links to is a valid cue file, so the refusal is the link's and not the parser's."""
    root, _secret = _outside(tmp_path)
    elsewhere = tmp_path / "host-cues.json"
    elsewhere.write_text(json.dumps({"sections": {"1": {"cues": []}}}), encoding="utf-8")
    (root / "cues.json").symlink_to(elsewhere)
    with pytest.raises(InputError) as refused:
        Inputs.load(root, environ={}).cues()
    assert refused.value.location is not None and refused.value.location.file == Path("cues.json")


def test_a_page_linked_out_of_the_project_is_refused(tmp_path: Path) -> None:
    root, secret = _outside(tmp_path)
    (root / "deck").mkdir()
    (root / "deck" / "index.html").symlink_to(secret)
    inputs = Inputs.load(root, environ={})
    with pytest.raises(InputError, match="outside the project"):
        inputs.path(inputs.document.page_sections[0].page)


def test_a_build_directory_linked_out_of_the_project_is_refused_at_load(tmp_path: Path) -> None:
    root, _secret = _outside(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (root / "build").symlink_to(elsewhere, target_is_directory=True)
    with pytest.raises(InputError, match="outside the project"):
        Inputs.load(root, environ={})


# ---- the machine's take store --------------------------------------------------------------------


def store_named(named: str) -> dict[str, dict[str, str]]:
    """The machine's own tables naming its take store, as a machine file would."""
    return {"narration": {"store_dir": named}}


@pytest.mark.parametrize("named", ["shared-takes", "./takes", "../takes"])
def test_a_relative_take_store_is_refused_at_load(tmp_path: Path, named: str) -> None:
    """A relative store would name a different folder inside every project, which `git add .` then commits."""
    root = write_project(tmp_path)
    with pytest.raises(InputError, match=r"\[narration\] store_dir") as refused:
        Inputs.load(root, environ={}, machine=store_named(named))
    assert "relative" in str(refused.value)
    assert "~" in (refused.value.hint or "")


def test_a_take_store_that_starts_with_a_tilde_is_under_the_machines_home(tmp_path: Path) -> None:
    (tmp_path / "proj").mkdir()
    root = write_project(tmp_path / "proj")
    loaded = Inputs.load(root, environ={"HOME": str(tmp_path / "home")}, machine=store_named("~/dt-takes"))
    assert loaded.workspace.store == tmp_path / "home" / "dt-takes"


def test_a_take_store_inside_the_project_is_refused(tmp_path: Path) -> None:
    """Voiced takes there would be a second takes directory with none of its rules, committed by `git add .`."""
    root = write_project(tmp_path)
    with pytest.raises(InputError, match="inside this project"):
        Inputs.load(root, environ={}, machine=store_named(str(tmp_path / "machine-takes")))


def test_a_project_reads_the_take_store_its_machine_keeps_unless_a_key_names_another(tmp_path: Path) -> None:
    (tmp_path / "proj").mkdir()
    root = write_project(tmp_path / "proj")
    standard = tmp_path / "data" / "takes"
    assert Inputs.load(root, environ={}, store=standard).workspace.store == standard
    named = Inputs.load(root, environ={}, machine=store_named(str(tmp_path / "named")), store=standard)
    assert named.workspace.store == tmp_path / "named"
    assert Inputs.load(root, environ={}).workspace.store is None


# ---- a paid folder and the build directory -------------------------------------------------------


def with_folder(table: str, key: str, named: str, *, build: str | None = None) -> str:
    """The minimal project with one paid folder named, and the build directory moved when `build` names one."""
    project = f'name = "t"\nbuild = "{build}"' if build is not None else 'name = "t"'
    return MINIMAL_TOML.replace('name = "t"', project) + f'\n[{table}]\n{key} = "{named}"\n'


PAID_FOLDERS = [("narration", "takes_dir", "takes"), ("score", "dir", "score")]
"""Every setting that names a folder of paid records, with its default name."""


def test_every_paid_folder_setting_goes_through_the_one_check() -> None:
    """The load reads each paid folder off one list, so these tests cover every key on it."""
    assert set(LOADED_PAID_FOLDERS) == {f"{table}.{key}" for table, key, _ in PAID_FOLDERS}


@pytest.mark.parametrize(("table", "key", "standard"), PAID_FOLDERS)
@pytest.mark.parametrize(("build", "under"), [(None, "build"), ("out", "out")])
@pytest.mark.parametrize("deeper", [True, False])
def test_a_paid_folder_inside_the_build_directory_is_refused_at_load(
    tmp_path: Path, table: str, key: str, standard: str, build: str | None, under: str, deeper: bool
) -> None:
    """The build directory is a cache that is deleted, so a paid record kept there would be bought again."""
    named = f"{under}/{standard}" if deeper else under
    root = write_project(tmp_path, with_folder(table, key, named, build=build))
    with pytest.raises(InputError) as refused:
        Inputs.load(root, environ={})
    assert refused.value.code is ErrorCode.INPUT
    message = str(refused.value)
    assert f"[{table}] {key} is {named}" in message
    assert f"[project] build is {under}" in message
    assert "deleted" in message
    assert "paid" in message


@pytest.mark.parametrize(("table", "key"), [(table, key) for table, key, _ in PAID_FOLDERS])
@pytest.mark.parametrize(
    ("build", "named"), [(None, "buildings"), (None, "builds/x"), ("out", "outtakes"), ("out", "build/x")]
)
def test_a_paid_folder_that_only_shares_letters_with_the_build_directory_is_accepted(
    tmp_path: Path, table: str, key: str, build: str | None, named: str
) -> None:
    root = write_project(tmp_path, with_folder(table, key, named, build=build))
    loaded = Inputs.load(root, environ={})
    held = {"narration": loaded.workspace.takes, "score": loaded.workspace.score_dir}[table]
    assert held == root / named


@pytest.mark.parametrize(("table", "key", "standard"), PAID_FOLDERS)
@pytest.mark.parametrize("deeper", [True, False])
def test_a_build_directory_inside_a_paid_folder_is_refused_at_load(
    tmp_path: Path, table: str, key: str, standard: str, deeper: bool
) -> None:
    """Every build file would land in the folder the project commits, among the paid records."""
    build = f"{standard}/build" if deeper else standard
    root = write_project(tmp_path, with_folder(table, key, standard, build=build))
    with pytest.raises(InputError) as refused:
        Inputs.load(root, environ={})
    assert refused.value.code is ErrorCode.INPUT
    message = str(refused.value)
    assert f"[{table}] {key} is {standard}" in message
    assert f"[project] build is {build}" in message


@pytest.mark.parametrize(("table", "key", "standard"), PAID_FOLDERS)
def test_a_build_directory_that_only_shares_letters_with_a_paid_folder_is_accepted(
    tmp_path: Path, table: str, key: str, standard: str
) -> None:
    build = f"{standard}helf"
    root = write_project(tmp_path, with_folder(table, key, standard, build=build))
    assert Inputs.load(root, environ={}).workspace.build == root / build


def test_the_default_paid_folders_sit_beside_the_build_directory_and_load(tmp_path: Path) -> None:
    loaded = Inputs.load(write_project(tmp_path), environ={})
    assert loaded.workspace.takes == loaded.root / "takes"
    assert loaded.workspace.score_dir == loaded.root / "score"


def test_a_project_is_read_in_the_voice_its_settings_name_and_its_takes_are_named_by_it(tmp_path: Path) -> None:
    """The voice is resolved once at load, and a turn no direction names is read by it."""
    inputs = Inputs.load(write_project(tmp_path, MINIMAL_TOML + '\n[voices.narrator]\nprovider = "dtsp"\n'), environ={})
    (section,) = parse_script("## 1. Open\n\nHello there.\n")
    voice = inputs.voice_of(section.turns[0])
    assert voice == inputs.voices["narrator"] == VoiceInForce.of(inputs.settings.voices["narrator"])
    assert voice.provider == "dtsp"
    assert voice.output.suffix == ".mp3"


def test_a_project_holds_every_voice_it_declares_by_name_and_names_its_default(tmp_path: Path) -> None:
    """Each voice is resolved once at load, under the name the script calls it by, the default first."""
    toml = (
        MINIMAL_TOML
        + '\n[narration]\nvoice = "host"\n\n[voices.host]\nid = "h"\n\n[voices.guest]\nprovider = "dtsp"\nid = "g"\n'
    )
    inputs = Inputs.load(write_project(tmp_path, toml), environ={"DECKTALK_VOICES_GUEST_SPEED": "1.1"})
    assert inputs.default_voice == "host"
    assert list(inputs.voices) == ["host", "guest"]
    assert inputs.voices["guest"] == VoiceInForce.of(inputs.settings.voices["guest"])
    assert (inputs.voices["guest"].name, inputs.voices["guest"].provider) == ("guest", "dtsp")
    assert dict(inputs.voices["guest"].identity) == {"speed": 1.1}
    assert inputs.voices["host"].id == "h"


def test_a_project_naming_a_voice_no_machine_answers_for_still_loads(tmp_path: Path) -> None:
    """Only a run that must build the voice refuses an unknown name, so a watch that reloads never fails on one."""
    inputs = Inputs.load(
        write_project(tmp_path, MINIMAL_TOML + '\n[voices.narrator]\nprovider = "nosuch"\n'), environ={}
    )
    assert inputs.voices["narrator"].provider == "nosuch"
    assert inputs.voices["narrator"].billing is BillingBasis.UNDECLARED


SPOKEN = "A bowl, a ball."
"""What the rows here say, which the words an aligner times and DeckTalk estimates are read from."""


def an_alignment(inputs: Inputs, *, audio: str = "0123456789abcdef") -> AlignedWords:
    """Aligned words of `SPOKEN`, kept where the takes directory keeps them."""
    words = spoken_words(SPOKEN)
    keyed = AlignmentInputs(audio=audio, words=words, aligner="a", revision="1", model_digest="m")
    aligned = AlignedWords(words=tuple(estimated_words(SPOKEN, 2.0)), inputs=keyed, generation=1)
    inputs.workspace.aligned_dir.mkdir(parents=True, exist_ok=True)
    aligned.write(inputs.workspace.aligned_words(keyed.key))
    return aligned


def test_a_section_timed_by_an_aligner_reads_the_aligned_words_its_row_names(tmp_path):
    inputs = Inputs.load(write_project(tmp_path, LEAD_TOML), environ={})
    aligned = an_alignment(inputs)
    take = a_take(
        1, seconds=2.0, spoken=SPOKEN, timed_by=TimedBy.ALIGNED, alignment=aligned.inputs.key, lead_seconds=0.5
    )
    write_takes(inputs, take)
    assert type(inputs.take_words_of(take)) is AlignedWords
    heard = inputs.words(1)
    assert heard.estimated is False
    assert heard.words == aligned.shifted(0.5)


def test_a_voiced_section_no_aligner_timed_reads_estimated_words_over_its_sound(tmp_path):
    inputs = Inputs.load(write_project(tmp_path, LEAD_TOML), environ={})
    write_takes(inputs, a_take(1, seconds=3.0, spoken=SPOKEN, timed_by=TimedBy.ESTIMATED, lead_seconds=0.5))
    heard = inputs.words(1)
    assert type(heard) is EstimatedWords and heard.estimated is True
    assert heard.words == EstimatedWords(words=tuple(estimated_words(SPOKEN, 3.0))).shifted(0.5)


@pytest.mark.parametrize("fault", ["gone", "another-key"])
def test_a_section_whose_aligned_words_are_gone_reads_estimated_words_over_its_sound(tmp_path, fault):
    inputs = Inputs.load(write_project(tmp_path, LEAD_TOML), environ={})
    aligned = an_alignment(inputs)
    path = inputs.workspace.aligned_words(aligned.inputs.key)
    named = aligned.inputs.key
    if fault == "gone":
        path.unlink()
    else:
        named = f"{aligned.inputs.match}-{'0' * len(aligned.inputs.identity)}"
        path.rename(inputs.workspace.aligned_words(named))
    write_takes(inputs, a_take(1, seconds=3.0, spoken=SPOKEN, timed_by=TimedBy.ALIGNED, alignment=named))
    heard = inputs.words(1)
    assert type(heard) is EstimatedWords and len(heard.words) == len(aligned.words)


def test_an_index_whose_row_names_an_alignment_and_is_not_timed_by_one_is_a_cache_to_build_again(tmp_path):
    inputs = Inputs.load(write_project(tmp_path, LEAD_TOML), environ={})
    with pytest.raises(ValueError, match="alignment"):
        a_take(1, timed_by=TimedBy.PROVIDER, alignment=f"{'a' * 16}-{'b' * 16}")
    with pytest.raises(ValueError, match="alignment"):
        a_take(1, timed_by=TimedBy.ALIGNED, alignment=None)
    with pytest.raises(ValueError, match="whose words DeckTalk estimated"):
        Takes(script="s", model="m", output_format="f", sections=(a_take(1, voiced=False, timed_by=TimedBy.PROVIDER),))
    row = a_take(1).model_dump(mode="json")
    index = {"script": "script.md", "model": "m", "output_format": "f", "sections": [{**row, "alignment": "a-b"}]}
    inputs.workspace.takes_path.parent.mkdir(parents=True, exist_ok=True)
    inputs.workspace.takes_path.write_text(json.dumps(index), encoding="utf-8")
    assert Takes.previous(inputs.workspace.takes_path) is None


def a_tail_take(**fields: object) -> Take:
    """The row of the real take whose provider ran its last word on into the take's trailing silence."""
    return a_take(
        1,
        seconds=TAIL_TAKE_DURATION,
        sound_end_seconds=TAIL_TAKE_SOUND_END,
        spoken=TAIL_TAKE_SPOKEN,
        **fields,
    )


def test_a_provider_take_last_word_ends_where_its_sound_ends(tmp_path):
    """The provider gave "was" to the end of the file, 0.565 s past the take's sound, which the join cuts away."""
    inputs = Inputs.load(write_project(tmp_path, LEAD_TOML), environ={})
    said = tail_take_words()
    take = a_tail_take(lead_seconds=0.5)
    narrated(inputs, take, words={1: said.words})
    assert type(inputs.take_words_of(take)) is ProviderWords
    heard = inputs.words(1)
    assert heard.words[-1] == Word(word="was", start=round(4.063 + 0.5, 3), end=round(TAIL_TAKE_SOUND_END + 0.5, 3))
    assert heard.words[:-1] == said.shifted(0.5)[:-1]
    (turn,) = inputs.turn_words(1)
    assert turn.words.words == heard.words


TAKE_WORDS_READERS = {
    "inputs/__init__.py",
    "stages/narrate/align.py",
    "stages/narrate/state.py",
    "stages/narrate/takes.py",
    "stages/status.py",
}
"""The modules that know a take's own words file may say its voice sent no times, which alone may read one."""


def test_only_the_readers_that_know_an_untimed_take_read_a_takes_own_words():
    readers = {
        path.relative_to(SRC).as_posix()
        for path in SRC.rglob("*.py")
        if ".take_words(" in path.read_text(encoding="utf-8")
    }
    assert readers <= TAKE_WORDS_READERS, readers - TAKE_WORDS_READERS


THERE = (Word(word="there", start=0.0, end=0.4),)
"""One word the second turn says, on its own take's clock."""


def test_a_dialogue_sections_words_run_on_one_clock_across_its_turns(tmp_path):
    """Each turn's words move by the lead and every earlier turn's span, so one clock runs across the section."""
    toml = LEAD_TOML + '\n[voices.narrator]\nid = "n"\n\n[voices.guest]\nid = "g"\n'
    inputs = Inputs.load(write_project(tmp_path, toml), environ={})
    first = a_take(1, seconds=1.0, lead_seconds=0.5, tail_seconds=0.3, digest="0000000000000001")
    second = a_take(1, turn=2, voice="guest", seconds=1.0, tail_seconds=0.7, digest="0000000000000002")
    narrated(inputs, first, second, words={(1, 1): HELLO, (1, 2): THERE})
    heard = inputs.words(1)
    assert type(heard) is Words and heard.estimated is False
    assert heard.words == (Word(word="hello", start=0.5, end=0.9), Word(word="there", start=1.8, end=2.2))
    turns = inputs.turn_words(1)
    assert [(turn.turn, turn.voice, turn.estimated) for turn in turns] == [(1, "narrator", False), (2, "guest", False)]
    assert [turn.words.words for turn in turns] == [(heard.words[0],), (heard.words[1],)]
    placeholder = a_take(1, turn=2, voice="guest", voiced=False, seconds=1.0, tail_seconds=0.7)
    narrated(inputs, first, placeholder, words={(1, 1): HELLO, (1, 2): THERE})
    assert type(inputs.words(1)) is EstimatedWords


@pytest.mark.parametrize(("timeout", "retries"), [(180, 3), (1800, 3), (1800, 10), (10, 0)])
def test_a_run_waits_on_another_run_s_take_for_as_long_as_one_whole_take_request_can_run(tmp_path, timeout, retries):
    """The wait was a setting of its own at 900 seconds, so a healthy request at a longer timeout was called locked."""
    machine = {"narration": {"timeout_seconds": timeout, "retries": retries}}
    inputs = Inputs.load(write_project(tmp_path, MINIMAL_TOML), environ={}, machine=machine)
    longest = timeout * (retries + 1) + retries * http.LONGEST_WAIT_SECONDS
    assert inputs.take_places.wait_seconds >= longest


def test_a_section_of_one_turn_answers_its_words_where_the_joined_narration_plays_them(tmp_path):
    """One turn took the lead the settings name today, so a lead edit before narrate ran again moved its cues and
    its recording off the narration, which is joined with the lead its take index row holds."""
    edited = LEAD_TOML.replace("lead_seconds = 0.5", "lead_seconds = 1.0")
    inputs = Inputs.load(write_project(tmp_path, edited), environ={})
    narrated(inputs, a_take(1, lead_seconds=0.5), words={1: HELLO})
    heard = inputs.words(1)
    assert type(heard) is Words and heard.words == (Word(word="hello", start=0.5, end=0.9),)
    (turn,) = inputs.turn_words(1)
    assert (turn.turn, turn.voice, turn.start, turn.words.words) == (1, "narrator", 0.5, heard.words)
