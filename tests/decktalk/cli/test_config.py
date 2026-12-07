"""The five config verbs, driven against a real project file so a write is judged by the loader."""

from __future__ import annotations

import json

import pytest

from decktalk import settings
from decktalk.cli import config as commands
from decktalk.results import ConfigGetResult, ConfigListResult, Layer
from support.links import link
from support.projects import write_project


@pytest.fixture
def project_dir(tmp_path, monkeypatch):
    """A project directory the config verbs act on, which is where a write lands."""
    monkeypatch.setenv("DECKTALK_MACHINE_FILE", str(tmp_path / "machine.toml"))
    return write_project(tmp_path)


def test_list_prints_every_key_with_its_value_and_its_layer(run, project_dir) -> None:
    ran = run("-p", str(project_dir), "config", "list", "--json")
    assert ran.exit_code == 0
    written = ConfigListResult.model_validate_json(ran.out)
    assert len(written.keys) > 50
    assert {row.layer for row in written.keys} <= set(Layer)


def test_list_takes_one_table_at_a_time(run, project_dir) -> None:
    written = ConfigListResult.model_validate_json(run("-p", str(project_dir), "config", "list", "video", "--json").out)
    assert written.keys
    assert all(row.key.startswith("video.") for row in written.keys)


def test_list_refuses_a_table_that_is_not_one(run, project_dir) -> None:
    ran = run("-p", str(project_dir), "config", "list", "nope")
    assert ran.exit_code == 2
    assert "is not a table" in ran.err


def test_get_prints_one_key(run, project_dir) -> None:
    written = ConfigGetResult.model_validate_json(
        run("-p", str(project_dir), "config", "get", "video.crf", "--json").out
    )
    assert written.setting.key == "video.crf"


def test_get_refuses_a_key_that_is_not_one(run, project_dir) -> None:
    ran = run("-p", str(project_dir), "config", "get", "video.crfff")
    assert ran.exit_code == 2
    assert "not a settings key" in ran.err


@pytest.mark.parametrize(
    ("key", "value"),
    [("narration.sound_end_noise_dbfs", "-25"), ("audio.target_lufs", "-16.5"), ("verify.cut_max_dbfs", "-35")],
)
def test_set_takes_a_negative_number_as_a_value(run, project_dir, key: str, value: str) -> None:
    """Every legal value of these keys is negative, so a word that reads as one is the value and not a flag."""
    ran = run("-p", str(project_dir), "config", "set", key, value, "--json")
    assert ran.exit_code == 0, ran.err
    assert json.loads(ran.out)["value"] == float(value)
    name = key.split(".")[1]
    assert f"{name} = {value}" in (project_dir / "decktalk.toml").read_text(encoding="utf-8")


def test_set_still_reads_a_flag_after_a_negative_value_and_refuses_one_it_does_not_take(run, project_dir) -> None:
    dry = run("-p", str(project_dir), "config", "set", "audio.target_lufs", "-18", "--dry-run", "--json")
    assert dry.exit_code == 0, dry.err
    assert "target_lufs" not in (project_dir / "decktalk.toml").read_text(encoding="utf-8")
    refused = run("-p", str(project_dir), "config", "set", "audio.target_lufs", "-18", "--bogus")
    assert refused.exit_code == 2
    assert "--bogus is not a flag of this command" in refused.err
    short = run("-p", str(project_dir), "config", "set", "audio.target_lufs", "-x")
    assert short.exit_code == 2 and "is not a flag of this command" in short.err


def test_set_writes_the_project_file_through_the_loader(run, project_dir) -> None:
    ran = run("-p", str(project_dir), "config", "set", "video.crf", "20", "--json")
    assert ran.exit_code == 0
    assert json.loads(ran.out)["value"] == 20
    assert "crf = 20" in (project_dir / "decktalk.toml").read_text(encoding="utf-8")


def test_set_refuses_a_value_the_loader_would_refuse(run, project_dir) -> None:
    ran = run("-p", str(project_dir), "config", "set", "video.crf", "99")
    assert ran.exit_code == 2
    assert "must be between 0 and 32" in ran.err
    assert "crf" not in (project_dir / "decktalk.toml").read_text(encoding="utf-8")


def test_set_refuses_a_project_file_that_links_out_of_the_project(run, project_dir, tmp_path_factory) -> None:
    victim = tmp_path_factory.mktemp("elsewhere") / "victim.toml"
    victim.write_text("[video]\ncrf = 18\n", encoding="utf-8")
    (project_dir / "decktalk.toml").unlink()
    link(project_dir / "decktalk.toml", victim)
    ran = run("-p", str(project_dir), "config", "set", "video.crf", "20")
    assert ran.exit_code != 0
    assert "leads outside the project" in ran.err
    assert victim.read_text(encoding="utf-8") == "[video]\ncrf = 18\n"


def test_an_out_of_range_refusal_is_two_sentences(run, project_dir) -> None:
    """The loader's refusal ends on the value it got, and the reason it was refused is a new sentence."""
    said = " ".join(run("-p", str(project_dir), "config", "set", "video.crf", "99").err.split())
    assert "got 99 in config set. " in said


def test_unset_refuses_a_name_that_is_neither_a_key_nor_a_table(run, project_dir) -> None:
    """A slip in the name is a usage error, the way get and set refuse it, and not a file that lacks it."""
    ran = run("-p", str(project_dir), "config", "unset", "video.crff")
    assert ran.exit_code == 2
    assert "Did you mean 'video.crf'?" in " ".join(ran.err.split())


def test_get_names_the_nearest_key(run, project_dir) -> None:
    assert "Did you mean 'video.crf'?" in " ".join(
        run("-p", str(project_dir), "config", "get", "video.crff").err.split()
    )


def test_set_on_a_dry_run_reports_the_change_and_writes_nothing(run, project_dir) -> None:
    ran = run("-p", str(project_dir), "config", "set", "video.crf", "20", "--dry-run", "--json")
    assert json.loads(ran.out)["dry_run"] is True
    assert "crf" not in (project_dir / "decktalk.toml").read_text(encoding="utf-8")


def test_a_project_write_names_its_file_project_relative(run, project_dir) -> None:
    """`written` and `file` are project-relative like every other result's, wherever the command runs from."""
    written = json.loads(run("-p", str(project_dir), "config", "set", "video.crf", "20", "--json").out)
    assert (written["written"], written["file"]) == (["decktalk.toml"], "decktalk.toml")
    removed = json.loads(run("-p", str(project_dir), "config", "unset", "video.crf", "--json").out)
    assert (removed["written"], removed["file"]) == (["decktalk.toml"], "decktalk.toml")


def test_a_machine_write_names_the_machine_file_by_its_absolute_path(run, project_dir, tmp_path) -> None:
    """The machine file sits outside every project, so no project-relative path could name it."""
    machine = (tmp_path / "machine.toml").absolute().as_posix()
    argv = ("-p", str(project_dir), "config")
    written = json.loads(run(*argv, "set", "record.concurrency", "2", "--scope", "machine", "--json").out)
    assert (written["written"], written["file"]) == ([machine], machine)
    removed = json.loads(run(*argv, "unset", "record.concurrency", "--scope", "machine", "--json").out)
    assert (removed["written"], removed["file"]) == ([machine], machine)


def test_unset_takes_one_key_back_out(run, project_dir) -> None:
    run("-p", str(project_dir), "config", "set", "video.crf", "20")
    ran = run("-p", str(project_dir), "config", "unset", "video.crf", "--json")
    assert ran.exit_code == 0
    assert json.loads(ran.out)["keys"] == ["video.crf"]
    assert "crf" not in (project_dir / "decktalk.toml").read_text(encoding="utf-8")


def test_unset_prints_the_value_that_now_applies_and_the_layer_it_comes_from(run, project_dir) -> None:
    """The settings panel has the remover say what decides the key now, which the library measures."""
    run("-p", str(project_dir), "config", "set", "video.crf", "20")
    written = json.loads(run("-p", str(project_dir), "config", "unset", "video.crf", "--json").out)
    assert written["previous"] == 20
    assert written["effective"] == settings.BY_ID["video.crf"].default
    assert written["layer"] == Layer.DEFAULT.value


def test_unset_of_one_key_on_a_terminal_asks_nothing(run, project_dir) -> None:
    """One key needs no permission, so only a whole table is confirmed."""
    run("-p", str(project_dir), "config", "set", "video.crf", "20")
    ran = run("-p", str(project_dir), "config", "unset", "video.crf", tty=True, stdin="n\n")
    assert ran.exit_code == 0, ran.err
    assert "Remove everything" not in ran.err
    assert "crf" not in (project_dir / "decktalk.toml").read_text(encoding="utf-8")


def test_unset_of_a_key_the_file_does_not_set_says_so(run, project_dir) -> None:
    ran = run("-p", str(project_dir), "config", "unset", "video.crf")
    assert ran.exit_code == 3
    assert "decktalk.toml sets nothing under 'video.crf'." in ran.err


def test_unset_of_a_whole_table_without_a_terminal_refuses_and_names_all(run, project_dir) -> None:
    run("-p", str(project_dir), "config", "set", "video.crf", "20")
    ran = run("-p", str(project_dir), "config", "unset", "video")
    assert ran.exit_code == 3
    assert "--table" in ran.err


def test_unset_of_a_whole_table_with_all_takes_every_key_it_set(run, project_dir) -> None:
    run("-p", str(project_dir), "config", "set", "video.crf", "20")
    ran = run("-p", str(project_dir), "config", "unset", "video", "--table", "--json")
    assert ran.exit_code == 0
    assert json.loads(ran.out)["keys"] == ["video.crf"]


def test_explain_reads_one_setting_whole(run, project_dir) -> None:
    ran = run("-p", str(project_dir), "config", "explain", "video.crf", "--json")
    assert ran.exit_code == 0
    written = json.loads(ran.out)
    assert written["key"] == "video.crf"
    assert written["range"]
    assert written["environment"] == "DECKTALK_VIDEO_CRF"
    assert written["docs"].endswith("/configuration#video")


def test_explain_reads_the_projects_takes_dir(run, project_dir) -> None:
    ran = run("-p", str(project_dir), "config", "explain", "narration.takes_dir", "--json")
    assert ran.exit_code == 0
    written = json.loads(ran.out)
    assert written["key"] == "narration.takes_dir"
    assert written["scope"] == "project"
    assert written["environment"] == "DECKTALK_NARRATION_TAKES_DIR"


def test_explain_holds_a_candidate_to_the_same_range(run, project_dir) -> None:
    ran = run("-p", str(project_dir), "config", "explain", "video.crf", "--candidate", "99")
    assert ran.exit_code == 2


def test_the_five_verbs_are_registered_on_the_one_nested_group() -> None:
    assert {"list", "get", "set", "unset", "explain"} == {
        registered.name for registered in commands.config.registered_commands
    }


@pytest.mark.parametrize(
    "verb", [("list",), ("get", "video.crf"), ("set", "video.size", "square"), ("explain", "video.crf")]
)
def test_every_config_verb_says_a_project_key_is_misspelled(run, project_dir, verb) -> None:
    """The command that says which layer set a key is the one that must say a typo left it at its default."""
    toml = project_dir / "decktalk.toml"
    toml.write_text(toml.read_text(encoding="utf-8") + "\n[video]\ncrff = 20\n", encoding="utf-8")
    ran = run("-p", str(project_dir), "config", *verb)
    assert ran.exit_code == 0, ran.err
    assert "ignoring unknown key 'crff' (did you mean 'crf'?)" in ran.err


def test_a_config_verb_says_a_decktalk_variable_is_misspelled(run, project_dir, monkeypatch) -> None:
    monkeypatch.setenv("DECKTALK_VIDEO_CRFF", "20")
    ran = run("-p", str(project_dir), "config", "get", "video.crf")
    assert ran.exit_code == 0, ran.err
    assert "DECKTALK_VIDEO_CRFF" in ran.err and "DECKTALK_VIDEO_CRF" in ran.err.replace("DECKTALK_VIDEO_CRFF", "")
