"""decktalk-probe.js, the instrumentation a DeckTalk command injects into the page it opens.

Every page here is the same page `tests/contract/test_runtime.py` writes, opened through the hook
`media/browser.py` uses, so what these tests measure is what the probe adds and nothing the deck
carries. The cover, the wait helper, the measured boxes, the one report and the freeze that stops at
one cue live here, and none of them may reach a page that no command is driving.

    uv run pytest -m browser tests/contract/test_probe.py
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from contract.test_runtime import MARKUP_SCENE, deck, stepped
from decktalk.findings import Code
from decktalk.media.origin import Allowed, page_url, route_pages
from decktalk.media.pages import DEADLINE_SECONDS
from decktalk.page import ATTENTION, BACK_OPACITY, REPORT
from decktalk.toolchain.assets import PROBE_FILE, package_file, probe_path
from support.browser_pages import Tab, chromium_tab, opened, settled, write_page

if TYPE_CHECKING:
    from playwright.sync_api import Page

pytestmark = pytest.mark.browser


def instrument(page):
    """Add decktalk-probe.js to every page this one loads, which is what every command does.

    The recorder reaches the same bundle through `media/browser.py`, and that module's own test holds
    the hook. This file holds what the bundle does once it is there, so it adds it for itself.
    """
    page.add_init_script(probe_path().read_text(encoding="utf-8"))
    return page


@pytest.fixture(scope="module")
def tab():
    """The page a command opens: decktalk-probe.js added as an init script, as the recorder adds it."""
    yield from chromium_tab(instrument)


@pytest.fixture
def page(tab: Tab) -> Page:
    tab.errors.clear()
    return tab.page


@pytest.fixture
def errors(tab: Tab) -> list[str]:
    """What the page threw during this test, which `page` cleared before it began."""
    return tab.errors


# ---- the probe is the recorder's and nobody else's ----------------------------------------


def test_no_page_references_the_probe():
    """The probe is injected, so it is never a file a deck loads and never a file init copies."""
    template = package_file("template")
    loaded = [p for p in template.rglob("*.html") if PROBE_FILE in p.read_text(encoding="utf-8")]
    assert loaded == []
    assert not list(template.rglob(PROBE_FILE))


def test_the_probe_imports_the_contract_and_the_seam_and_nothing_else():
    """The split is only honest while the probe knows the vocabulary and the sink and no DOM the runtime owns."""
    source = (package_file("runtime") / "src" / "probe" / "probe.ts").read_text(encoding="utf-8")
    imported = {line.split('"')[1] for line in source.splitlines() if line.startswith("import ")}
    assert imported == {"../contract.ts", "../telemetry.ts"}


def test_a_page_without_the_probe_still_freezes_lists_and_plays(page, tmp_path):
    """The split is only safe while a deck that no command drives keeps every mode it had."""
    # A second page of the same browser, opened the way a person opens one, with no init script.
    bare = page.context.browser.new_page(viewport={"width": 1920, "height": 1080})
    try:
        url = deck(tmp_path, "bare.html")
        settled(bare, f"{url}?freeze=1.1")
        assert bare.evaluate("() => window.__decktalk.fired") == ["1.1:ball", "1.1:step"]
        opened(bare, url)
        assert bare.evaluate("() => !!document.getElementById('dt-index')")
        # Nothing measures the boxes, which is the one thing a page loses with no probe.
        assert bare.evaluate("() => window.__decktalk.catalog.every((c) => c.elements === undefined)")
        assert bare.evaluate("() => !window.__decktalkProbe")
    finally:
        bare.close()


# ---- the stepped clock -------------------------------------------------------------------------


def test_a_step_moves_the_section_clock_to_the_second_the_recorder_names(page, errors, tmp_path):
    """The recorder's one call moves the page, so a recorded frame is the page at the second it asked for."""
    page.goto(f"{deck(tmp_path, 'step.html')}?scene=1&t0=signal&cues=1.1:ball@0.1")
    page.wait_for_function("() => window.__decktalk.ready")
    assert page.evaluate("() => window.__decktalk.started()") is False
    page.evaluate("(wait) => window.__decktalkProbe.step(0.12, wait)", DEADLINE_SECONDS)
    assert page.evaluate("() => window.__decktalk.now()") == 0.12
    assert page.evaluate("() => window.__decktalk.fired") == ["1.1:ball"]
    assert page.evaluate("() => document.getElementById('dt-cover')") is None
    assert not errors


def test_the_wait_helper_waits_for_the_pages_own_condition(page, errors, tmp_path):
    """The recorder waits with one call, and what it waits for is the fonts and the runtime's promise."""
    body = (
        "<script>DeckTalk.waitFor(new Promise((r) => setTimeout(() => { window.__late = true; r(); }, 300)));</script>"
    )
    page.goto(deck(tmp_path, "wait.html", body + MARKUP_SCENE))
    assert page.evaluate("() => window.__decktalkProbe.ready()") is True
    assert page.evaluate("() => window.__late") is True
    assert not errors


# ---- the measured catalog -------------------------------------------------


def test_the_catalog_measures_every_cued_element(page, errors, tmp_path):
    """In index mode each slide is laid out once, so every element carries a box in canvas pixels."""
    head = "<style>.title { position: absolute; left: 120px; top: 80px; width: 600px; height: 90px; margin: 0 }</style>"
    opened(page, write_page(tmp_path, "boxes.html", MARKUP_SCENE, head=head))
    rows = page.evaluate("() => window.__decktalk.catalog[0].elements['1.1']")
    by_cue = {row["moments"].get("data-in"): row for row in rows}
    assert set(by_cue) == {"1.1:ball", "1.1:step", None}
    ball = by_cue["1.1:ball"]
    assert ball["attrs"]["data-describe"] == "a ball rests in the bowl"
    assert ball["attrs"]["data-in-style"] == "pop"
    assert ball["text"] == "A ball"
    assert ball["box"]["w"] > 0 and ball["box"]["h"] > 0
    assert 0 <= ball["box"]["x"] < 1920 and 0 <= ball["box"]["y"] < 1080
    # A moment other than an arrival is qualified exactly like one, so every moment carries its cue id.
    assert by_cue["1.1:step"]["moments"]["data-back"] == "1.1:ball"
    # The title has no moment, so it is on screen from the mount, and the scan measures it all the same.
    uncued = by_cue[None]
    assert uncued["text"] == "A bowl"
    assert uncued["box"] == {"x": 120, "y": 80, "w": 600, "h": 90}
    # The equation's TeX travels with its row, so a check can read it without opening the page.
    tex = page.evaluate("() => window.__decktalk.catalog[0].elements['1.2'][0]")
    assert tex["attrs"]["data-tex"] == "\\sum_{i=1}^{n} x_i"
    assert tex["moments"]["data-in"] == "1.2:sum"
    assert page.evaluate("() => window.__decktalk.mode") == "index"
    assert page.evaluate("() => !!document.getElementById('dt-index')")
    assert not errors


def test_a_staggered_container_publishes_how_many_children_it_reveals(page, errors, tmp_path):
    """The static span of a stagger is its count of children, and no attribute carries that count."""
    scene = """
    <div data-scene="6">
      <template data-slide="6.1">
        <ul data-in="tiles" data-stagger="0.08" data-describe="the three tiles"><li>a</li><li>b</li><li>c</li></ul>
        <p data-in="line" data-describe="a line">x</p>
      </template>
    </div>
    """
    opened(page, write_page(tmp_path, "stagger-count.html", scene))
    rows = page.evaluate("() => window.__decktalk.catalog[0].elements['6.1']")
    counts = {row["moments"].get("data-in"): row["children"] for row in rows}
    assert counts == {"6.1:tiles": 3, "6.1:line": 0}
    assert not errors


def test_measuring_leaves_nothing_on_the_stage(page, tmp_path):
    """The measuring layer is hidden while it is used and gone when the index page shows."""
    opened(page, deck(tmp_path, "clean.html"))
    assert page.evaluate("() => !document.getElementById('dt-measure')")
    assert page.evaluate("() => !document.getElementById('dt-spans')")
    assert page.evaluate("() => document.querySelectorAll('#dt-pan .dt-slide').length") == 0
    assert page.evaluate("() => getComputedStyle(document.getElementById('dt-canvas')).display") == "none"


def test_a_played_scene_is_not_measured(page, tmp_path):
    """Measuring mounts every slide, so it never runs in a mode a recording could be made in."""
    opened(page, f"{deck(tmp_path, 'unmeasured.html')}?scene=1&t0=0&cues=1.1:ball@0.1")
    assert page.evaluate("() => window.__decktalk.catalog.every((c) => c.elements === undefined)")
    assert page.evaluate("() => document.querySelectorAll('#dt-pan .dt-slide').length") == 1


# ---- the one report ------------------------------------------------------------------------


def test_the_recorder_reads_the_whole_page_back_in_one_call(page, tmp_path):
    """Six round trips into one call is what the seam bought, so the report carries every published field."""
    url = deck(tmp_path, "report.html")
    page.goto(f"{url}?scene=1&t0=0&cues=1.1:ball@0.1,1.1:step@0.3")
    page.wait_for_function("() => window.__decktalk.fired.length === 2")
    report = page.evaluate("() => window.__decktalkProbe.report()")
    assert set(report) == set(REPORT)
    assert report["mode"] == "record"
    assert report["scene"] == "1"
    assert report["slide"] == "1.1"
    assert [row["id"] for row in report["cues"]] == ["1.1:ball", "1.1:step"]
    assert report["cues"][0]["due"] == 0.1
    assert report["cues"][0]["ran"] >= 0.1
    # The transcript is composed by the runtime, one sentence per cue, in document order.
    assert report["cues"][0]["describe"] == "a ball rests in the bowl appears. A ball"
    assert report["version"] == page.evaluate("() => window.__decktalk.version")


TICKS = """
<div data-scene="5">
  <template data-slide="5.1">
    <i class="tick" data-class="a:hit" data-describe-class="a:its tick lights"></i>
    <i class="tick" data-class="b:hit" data-describe-class="b:its tick lights"></i>
    <p data-in="b" data-describe="the second line">two</p>
    <i class="tick" data-class="c:hit" data-describe-class="c:its tick lights"></i>
  </template>
  <template data-slide="5.2">
    <i class="tick" data-class="d:hit" data-describe-class="d:its tick lights"></i>
  </template>
</div>
"""


def test_a_slide_writes_each_sentence_once_where_it_first_applies(page, tmp_path):
    """Forty ticks that each say "its tick lights" read forty times say nothing new after the first.

    The sentence is written at the first cue of a slide that says it, and a later cue of the same slide
    says only what it adds. The next slide is new to the reader, so it may say the sentence again.
    """
    url = write_page(tmp_path, "ticks.html", TICKS)
    page.goto(f"{url}?scene=5&t0=0&cues=5.1:a@0.1,5.1:b@0.2,5.1:c@0.3,5.2:d@0.5")
    page.wait_for_function("() => window.__decktalk.fired.length === 4")
    report = page.evaluate("() => window.__decktalkProbe.report()")
    assert [row["describe"] for row in report["cues"]] == [
        "its tick lights",
        "the second line appears. two",
        None,
        "its tick lights",
    ]
    # A cue that ran its moments and had nothing new to say is still a cue the slide declares.
    assert Code.PAGE_CUE_UNKNOWN.value not in [row["code"] for row in report["warnings"]]


def test_a_synced_line_reports_itself_through_the_seam(page, tmp_path):
    """One word is far under the change floor, so the only record of it is the row the seam carries."""
    scene = """
    <div data-scene="20">
      <template data-slide="20.1">
        <p data-in="say" data-words data-describe="the line the voice reaches">alpha beta</p>
      </template>
    </div>
    """
    url = write_page(tmp_path, "spoken.html", scene)
    page.goto(f"{url}?scene=20&t0=0&cues=20.1:say@0.05&words=alpha@0.4,beta@0.8")
    page.wait_for_function("() => window.__decktalkProbe.report().words.length === 1")
    row = page.evaluate("() => window.__decktalkProbe.report().words[0]")
    assert row["text"] == "alpha beta"
    assert row["count"] == 2
    assert row["spokenAt"] == 0.4
    # This page plays on the wall clock, where a busy machine draws a frame or two late, so the row
    # is allowed 50 ms. A recording steps the clock itself and has no such lateness.
    assert row["firstShown"] <= row["spokenAt"] + 0.05


# ---- freezing at one cue ------------------------------------------------------------------


def test_freeze_at_and_before_one_cue(page, errors, tmp_path):
    """?after=ID stops after that cue, ?before=ID stops just before it, and after wins over before."""
    url = deck(tmp_path, "freezecue.html")
    on = "(sel) => document.querySelector(sel).classList.contains('dt-shown')"
    for query, fired, shown in (
        ("after=1.1:ball", ["1.1:ball"], {".ball": True, ".step": False}),
        ("before=1.1:step", ["1.1:ball"], {".step": False}),
        ("before=1.1:ball", [], {".ball": False}),
        ("after=1.1:step&before=1.1:ball", ["1.1:ball", "1.1:step"], {}),
    ):
        settled(page, f"{url}?freeze=1.1&{query}")
        assert page.evaluate("() => window.__decktalk.fired") == fired, query
        assert {selector: page.evaluate(on, selector) for selector in shown} == shown, query

    settled(page, f"{url}?freeze=1.1&after=nope")
    reported = page.evaluate("() => window.__decktalk.warnings")
    assert [row["code"] for row in reported] == ["PAGE_FREEZE_CUE_UNKNOWN"]
    assert (reported[0]["slide"], reported[0]["cue"]) == ("1.1", "nope")
    assert not errors


RETURNS = """
<style>
  .panel { position: absolute; left: 120px; top: 360px; width: 820px; height: 280px; background: #222 }
  .code { position: absolute; left: 1000px; top: 360px; width: 800px; height: 280px; background: #222 }
</style>
<div data-scene="4" data-name="Returns">
  <template data-slide="4.4">
    <div class="panel" data-in="formula" data-in-style="fade" data-back="code" data-front="waited"
         data-describe="the formula"></div>
    <div class="code" data-in="code" data-in-style="rise" data-describe="the code"></div>
  </template>
</div>
"""
"""A panel that fades in, steps back when a second arrives beside it, and returns to the front on a cue of its own."""

RETURNS_CUES = "4.4:formula@0.05,4.4:code@0.4,4.4:waited@1.2"
"""When each cue of the returning panel is due, each a whole attention span after the one before it."""

SETTLED_SECONDS = 0.1
"""How long past the end of a span a recorded frame is taken, so the frame is the state the span lands in."""


@pytest.mark.parametrize(
    ("cue", "due", "span", "opacity"),
    [
        pytest.param("4.4:code", 0.4, ATTENTION["back"].seconds, BACK_OPACITY, id="stepped back"),
        pytest.param("4.4:waited", 1.2, ATTENTION["front"].seconds, 1.0, id="returned"),
    ],
)
def test_a_still_draws_the_page_as_the_recorded_frame_at_its_second_draws_it(page, tmp_path, cue, due, span, opacity):
    """A still after a step back or a return shows the panel as the film shows it once the span has landed.

    `check`, `storyboard`, the poster and the caption bands all draw stills, so a return a still never
    drew would be a cue `check` measured as no change at all while the film played it plainly.
    """
    url = write_page(tmp_path, "returns.html", RETURNS)
    panel = "() => getComputedStyle(document.querySelector('.panel')).opacity"
    opened(page, f"{url}?scene=4&t0=signal&cues={RETURNS_CUES}")
    stepped(page, due + span + SETTLED_SECONDS)
    assert float(page.evaluate(panel)) == pytest.approx(opacity)
    recorded = page.screenshot()

    settled(page, f"{url}?freeze=4.4&after={cue}")
    assert float(page.evaluate(panel)) == pytest.approx(opacity)
    assert page.screenshot() == recorded


def starter_deck(page: Page, tmp_path: Path) -> str:
    """The deck `decktalk init` writes, opened at the origin that serves it the runtime and KaTeX."""
    shutil.copytree(package_file("template") / "starter" / "deck", tmp_path / "deck")
    route_pages(page, Allowed.of(tmp_path, ["deck"]), trusted=True)
    return page_url("deck/index.html")


def test_the_frame_before_a_cue_and_the_frame_at_it_are_two_pictures(page, errors, tmp_path):
    """The two stills a check compares are the reveal itself, so an arrival held back stays hidden.

    This is the whole of what `check` measures: it freezes the starter's own slide either side of one
    cue and reads the share of the frame that changed. A page that drew both stills the same way
    would answer every cue of every project with CUE_NO_CHANGE while the film played the reveal
    perfectly, so the two files are compared here as bytes rather than as classes alone.
    """
    url = starter_deck(page, tmp_path)
    shown = "() => getComputedStyle(document.querySelector('.end')).opacity"
    settled(page, f"{url}?freeze=3.1&before=3.1:make")
    assert page.evaluate("() => window.__decktalk.fired") == ["3.1:idea", "3.1:again"]
    assert float(page.evaluate(shown)) == 0
    before = page.screenshot()

    settled(page, f"{url}?freeze=3.1&after=3.1:make")
    assert page.evaluate("() => window.__decktalk.fired") == ["3.1:idea", "3.1:again", "3.1:make"]
    assert float(page.evaluate(shown)) == 1
    assert page.evaluate("() => document.querySelector('.end').classList.contains('dt-shown')") is True
    after = page.screenshot()

    assert before != after
    assert not errors
