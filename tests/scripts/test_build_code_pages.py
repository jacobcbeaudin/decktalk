"""The two code pages carry every code as a row a printed URL lands on, read off the code's own enum member."""

from __future__ import annotations

import pytest
import yaml

import build_code_pages
import check_docs_links
from decktalk.errors import ErrorCode
from decktalk.findings import DOCS, Code


def row(code: Code | ErrorCode) -> str:
    """The one table row that anchors `code`, from the page of its kind."""
    page = build_code_pages.findings_page() if isinstance(code, Code) else build_code_pages.errors_page()
    [found] = [line for line in page.splitlines() if f'id="{code.value}"' in line]
    return found


@pytest.mark.parametrize("code", [*Code, *ErrorCode], ids=str)
def test_every_code_has_one_row_that_says_what_it_means_and_what_to_do(code: Code | ErrorCode) -> None:
    """A printed `docs:` link lands here first, so the row says what to change and not only what went wrong."""
    level = code.severity.value if isinstance(code, Code) else str(code.exit_code)
    assert row(code).endswith(f"`{code.value}` | {level} | {code.sentence} | {code.remedy} |")


def test_the_url_a_code_prints_lands_on_its_row() -> None:
    """The committed pages are what the site serves, so each URL is held to a page and an id that are there."""
    pages = check_docs_links.read_pages()
    for code in [*Code, *ErrorCode]:
        assert code.url.startswith(f"{DOCS}/"), code.name
        target = "/reference/" + code.url.removeprefix(f"{DOCS}/")
        assert check_docs_links.check_link(target, pages["index"], pages, {}) is None, code.name


def test_every_page_front_matter_reads_back_as_a_title_and_a_description() -> None:
    for path in (build_code_pages.ERRORS, build_code_pages.FINDINGS):
        front = yaml.safe_load(build_code_pages.documents()[path].split("---\n")[1])
        assert set(front) == {"title", "description"}, path.name
        assert all(isinstance(value, str) and value.strip() for value in front.values()), path.name
