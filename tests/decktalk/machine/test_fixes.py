"""The fix applier: what it applies, what it refuses, and that a refused fix changes no file."""

from __future__ import annotations

from pathlib import Path

import pytest

from decktalk.events import Event, Level, RunLog
from decktalk.findings import (
    Applicability,
    Code,
    Edit,
    EditFix,
    Finding,
    Location,
)
from decktalk.machine import Machine
from decktalk.machine.fixes import apply_fix, apply_fixes, fixes_of
from support.links import link
from support.runs import a_machine

# ---- applying a fix ---------------------------------------------------------------------------


def edit_fix(*edits: Edit, applicability: Applicability = Applicability.SAFE) -> EditFix:
    """A fix of these edits, made in order, which is safe unless a test says otherwise."""
    return EditFix(title="t", applicability=applicability, edits=edits)


def an_edit(file: str | Path, **locator: object) -> EditFix:
    """A safe fix of one edit, which is the shape a finding read from JSON hands `apply`."""
    return edit_fix(Edit.model_validate({"file": file, "new": "written by a fix", **locator}))


def a_finding(fix: EditFix | None) -> Finding:
    return Finding(code=Code.CUE_UNLISTED, message="x", location=Location(where="a"), fix=fix)


def applied(here: Machine, fix: EditFix, root: Path, *, unsafe: bool = False) -> tuple[bool, str]:
    with here._run() as run:
        outcome = apply_fix(run, Code.CUE_UNLISTED, fix, root=root, unsafe=unsafe)
    return outcome.applied, outcome.why or ""


def test_a_fix_is_taken_from_the_finding_whose_code_it_resolves() -> None:
    fix = an_edit("notes.txt", line=1)
    assert fixes_of(a_finding(fix)) == ((Code.CUE_UNLISTED, fix),)
    assert fixes_of([a_finding(None), a_finding(fix)]) == ((Code.CUE_UNLISTED, fix),)


def test_a_fix_only_a_person_can_make_is_reported_and_never_applied(tmp_path: Path) -> None:
    fix = edit_fix(Edit(file=Path("notes.txt"), line=1, new="x"), applicability=Applicability.DISPLAY)
    done, why = applied(a_machine(tmp_path), fix, tmp_path)
    assert not done and "only a person" in why
    assert not (tmp_path / "notes.txt").exists()


def test_a_fix_left_alone_is_a_warning_that_says_why(tmp_path: Path) -> None:
    """`check --fix` prints the stream, not the result, so the reason has to be a line."""
    here = a_machine(tmp_path)
    (tmp_path / "notes.txt").write_text("moved\n", encoding="utf-8")
    seen: list[Event] = []
    with here.events.subscribe(seen.append), here._run() as run:
        apply_fixes(run, a_finding(an_edit("notes.txt", line=1, old="one")), root=tmp_path, unsafe=False)
    warned = [line.message for line in seen if isinstance(line, RunLog) and line.level is Level.WARNING]
    assert any("t was not applied" in message and "no longer reads" in message for message in warned)


def test_a_fix_that_can_lose_work_is_applied_only_on_request(tmp_path: Path) -> None:
    here = a_machine(tmp_path)
    fix = edit_fix(Edit(file=Path("notes.txt"), line=1, new="x"), applicability=Applicability.UNSAFE)
    done, why = applied(here, fix, tmp_path)
    assert not done and "only on request" in why
    assert applied(here, fix, tmp_path, unsafe=True)[0]


@pytest.mark.parametrize("escape", ["../outside.txt", "deeper/../../outside.txt"])
def test_an_edit_that_climbs_out_of_the_project_is_refused(tmp_path: Path, escape: str) -> None:
    root = tmp_path / "project"
    root.mkdir()
    done, why = applied(a_machine(tmp_path), an_edit(escape, line=1), root)
    assert not done and "outside the project" in why
    assert not (tmp_path / "outside.txt").exists()


def test_an_edit_that_names_an_absolute_path_is_refused(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    target = tmp_path / "elsewhere.txt"
    done, why = applied(a_machine(tmp_path), an_edit(target, line=1), root)
    assert not done and "outside the project" in why
    assert not target.exists()


def test_an_edit_through_a_link_that_leaves_the_project_is_refused(tmp_path: Path) -> None:
    """A link spells a path inside the project and writes outside it, so the check follows the link."""
    root = tmp_path / "project"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "notes.txt").write_text("mine\n", encoding="utf-8")
    link(root / "shared", outside)
    done, why = applied(a_machine(tmp_path), an_edit("shared/notes.txt", line=1, old="mine"), root)
    assert not done and "outside the project" in why
    assert (outside / "notes.txt").read_text(encoding="utf-8") == "mine\n"


def test_a_fix_with_one_refused_edit_writes_none_of_its_edits(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    fix = edit_fix(Edit(file=Path("inside.txt"), line=1, new="x"), Edit(file=Path("../outside.txt"), line=1, new="x"))
    done, _why = applied(a_machine(tmp_path), fix, root)
    assert not done
    assert not (root / "inside.txt").exists()


def test_a_fix_whose_second_edit_is_stale_leaves_its_first_file_whole(tmp_path: Path) -> None:
    """Every edit is checked before any file is written, so a fix changes all of its files or none."""
    (tmp_path / "first.txt").write_text("one\n", encoding="utf-8")
    (tmp_path / "second.txt").write_text("moved\n", encoding="utf-8")
    fix = edit_fix(
        Edit(file=Path("first.txt"), line=1, old="one", new="changed"),
        Edit(file=Path("second.txt"), line=1, old="two", new="changed"),
    )
    done, why = applied(a_machine(tmp_path), fix, tmp_path)
    assert not done and "no longer reads" in why
    assert (tmp_path / "first.txt").read_text(encoding="utf-8") == "one\n"
    assert sorted(p.name for p in tmp_path.iterdir() if p.name.endswith(".fixing")) == []


def test_two_edits_to_one_file_are_made_in_order_and_written_once(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("one\ntwo\n", encoding="utf-8")
    fix = edit_fix(
        Edit(file=Path("notes.txt"), line=1, old="one", new="first"),
        Edit(file=Path("notes.txt"), line=2, old="two", new="second"),
    )
    done, _why = applied(a_machine(tmp_path), fix, tmp_path)
    assert done
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "first\nsecond\n"


def test_a_link_planted_where_a_fix_writes_its_draft_is_a_refusal_and_is_never_written_through(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A draft's name is random, and a name a project did plant is refused in a sentence, never followed."""
    monkeypatch.setattr("decktalk.files.secrets.token_hex", lambda _size: "planted")
    root = tmp_path / "project"
    root.mkdir()
    (root / "notes.txt").write_text("one\n", encoding="utf-8")
    elsewhere = tmp_path / "elsewhere.txt"
    elsewhere.write_text("mine\n", encoding="utf-8")
    link(root / ".notes.txt.planted.draft", elsewhere)
    done, why = applied(a_machine(tmp_path), an_edit("notes.txt", line=1, old="one"), root)
    assert not done and "could not be read or written" in why
    assert elsewhere.read_text(encoding="utf-8") == "mine\n"
    assert (root / "notes.txt").read_text(encoding="utf-8") == "one\n"
    assert (root / ".notes.txt.planted.draft").is_symlink()


def test_a_file_the_system_refuses_to_replace_puts_back_every_file_already_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A second move that fails, as a full disk or an editor holding a file open makes it, is a refusal."""
    (tmp_path / "first.txt").write_text("one\n", encoding="utf-8")
    (tmp_path / "second.txt").write_text("two\n", encoding="utf-8")
    moves: list[Path] = []
    real = Path.replace

    def full(self: Path, target: Path) -> Path:
        moves.append(Path(target))
        if len(moves) == 2:
            raise OSError(28, "No space left on device", str(target))
        return real(self, target)

    monkeypatch.setattr(Path, "replace", full)
    fix = edit_fix(
        Edit(file=Path("first.txt"), line=1, old="one", new="changed"),
        Edit(file=Path("second.txt"), line=1, old="two", new="changed"),
    )
    done, why = applied(a_machine(tmp_path), fix, tmp_path)
    assert (
        not done
        and why
        == "second.txt could not be read or written (No space left on device), so every file was left as it was."
    )
    assert (tmp_path / "first.txt").read_text(encoding="utf-8") == "one\n"
    assert (tmp_path / "second.txt").read_text(encoding="utf-8") == "two\n"
    assert sorted(p.name for p in tmp_path.iterdir() if p.name.endswith(".draft")) == []


def test_a_line_that_no_longer_reads_what_the_fix_expected_is_left_alone(tmp_path: Path) -> None:
    """A file edited after its finding was raised has moved its lines, and line n is now another line."""
    (tmp_path / "notes.txt").write_text("one\ninserted\ntwo\n", encoding="utf-8")
    done, why = applied(a_machine(tmp_path), an_edit("notes.txt", line=2, old="two"), tmp_path)
    assert not done and "no longer reads" in why
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "one\ninserted\ntwo\n"


def test_a_line_past_the_end_of_the_file_is_left_alone(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("one\n", encoding="utf-8")
    done, why = applied(a_machine(tmp_path), an_edit("notes.txt", line=5, old="five"), tmp_path)
    assert not done and "no longer reads" in why
