"""The docs link check reads every link a page holds, including one whose text wraps onto a second line."""

from __future__ import annotations

from pathlib import Path

import pytest

import check_docs_links


def test_a_link_whose_text_wraps_onto_a_second_line_is_still_read() -> None:
    """A page wraps a link's text wherever its line runs out, so the pattern takes a newline inside it."""
    body = "See [the reference for\nthe card](/reference/card) and [one line](/quickstart)."
    assert [m["target"] for m in check_docs_links.MD_LINK.finditer(body)] == ["/reference/card", "/quickstart"]


def test_a_markdown_page_must_be_in_the_navigation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The site serves a .md file under docs/ as a page, so one left out of the navigation fails like an .mdx."""
    (tmp_path / "decisions").mkdir()
    (tmp_path / "decisions" / "a-choice.md").write_text("---\ntitle: A choice\ndescription: Why.\n---\n\nBody.\n")
    (tmp_path / "index.mdx").write_text("---\ntitle: Home\ndescription: Start.\n---\n\nBody.\n")
    monkeypatch.setattr(check_docs_links, "DOCS", tmp_path)
    pages = check_docs_links.read_pages()
    assert set(pages) == {"index", "decisions/a-choice"}
    assert check_docs_links.navigation_problems(pages, ["index"]) == [
        "docs/docs.json: decisions/a-choice is a page and is in no navigation group"
    ]


def test_a_link_reaches_an_element_by_the_id_the_page_gives_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A code's row is no heading, so the page anchors it with an id and a link to that id resolves."""
    row = '| <span id="INPUT" />`INPUT` | Bad. |'
    (tmp_path / "errors.mdx").write_text(f"---\ntitle: Errors\ndescription: All.\n---\n\n{row}\n")
    monkeypatch.setattr(check_docs_links, "DOCS", tmp_path)
    pages = check_docs_links.read_pages()
    assert check_docs_links.check_link("/errors#INPUT", pages["errors"], pages, {}) is None
    assert check_docs_links.check_link("#INPUT", pages["errors"], pages, {}) is None
    assert (
        check_docs_links.check_link("/errors#TOOL", pages["errors"], pages, {}) == "/errors has no heading or id #TOOL"
    )


def test_a_redirect_may_leave_the_site_and_may_not_name_a_page_that_is_gone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The changelog lives on GitHub, so its old path redirects there, which is no page of this site."""
    (tmp_path / "index.mdx").write_text("---\ntitle: Home\ndescription: Start.\n---\n\nBody.\n")
    monkeypatch.setattr(check_docs_links, "DOCS", tmp_path)
    redirects = {"changelog": "https://example.invalid/CHANGELOG.md", "old": "gone"}
    assert check_docs_links.redirect_problems(check_docs_links.read_pages(), redirects) == [
        "docs/docs.json: /old redirects to /gone, which is not a page"
    ]
