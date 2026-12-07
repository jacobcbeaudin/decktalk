"""One voiced build bought from the real ElevenLabs API, which is the one test that spends.

    ELEVENLABS_API_KEY=... DECKTALK_VOICES_NARRATOR_ID=... uv run pytest -m live

Every other test answers the voice from a stand-in or from a recorded reply, so none of them can say
whether today's service still answers the request DeckTalk sends with a reply DeckTalk can build a
film from. This one buys a single sentence of about a hundred characters, a few cents, and runs every
stage after it on the take that came back.

It runs only when a run names its marker, and its row in `scripts/check.py` gates no pull request and
no push: the row runs weekly and when a person starts it. It reads the key and the voice id from the
environment and skips when either is absent, so a machine without a key reports a skip with its
reason and never a failure. Neither value is written to a file, an assertion or a message here.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from decktalk.results import CostState
from decktalk.speech import DECLARED
from decktalk.speech.elevenlabs import NAME
from decktalk.tomlmap import variable
from support.commands import HOSTILE_DIRECTORY, clean_environ, errors, flat, run
from support.timing_policy import FIRST_FETCH_SECONDS, budget

KEY_VARIABLE = str(DECLARED[NAME].key_variable)
"""The variable the key is read from, which is the one a voiced run reads."""

VOICE_VARIABLE = variable("voices.narrator.id")
"""The variable the voice id is read from, which is the settings key `voices.narrator.id` as a machine sets it."""

STORE_VARIABLE = variable("narration.store_dir")
"""The variable that names the take store, set here so the take is bought and never found on this machine."""

MISSING = [name for name in (KEY_VARIABLE, VOICE_VARIABLE) if not os.environ.get(name)]
"""The variables this machine does not set, which is every reason the test has to skip."""

pytestmark = [
    pytest.mark.live,
    pytest.mark.timeout(budget() + FIRST_FETCH_SECONDS),
    pytest.mark.skipif(
        bool(MISSING),
        reason=f"{' and '.join(MISSING)} not set, so no speech is bought. The live row sets both, weekly and by hand.",
    ),
]

SENTENCE = "One real voice reads this one sentence aloud, and the block lands on its own word as it is spoken."
"""Everything the test buys, which is 98 characters."""

MAX_COST_DOLLARS = "0.25"
"""Calibration: the most the one sentence may cost, several times its price at the rate the project states."""

TOML = """
[project]
name = "live"

[video]
preset = "veryfast"

[voices.narrator]
provider = "elevenlabs"

[elevenlabs]
dollars_per_1000_characters = 0.30

[[section]]
number = 1
page = "deck/index.html"
scene = "1"
"""

CUES = {"sections": {"1": {"cues": [{"id": "1.1:block", "phrase": "block"}]}}}

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Live</title>
<script src="/__decktalk/decktalk-runtime.js"></script>
<style>
  html, body { margin: 0; background: #ffffff; }
  body { width: 100vw; height: 100vh; overflow: hidden; }
  .block { position: absolute; left: 120px; top: 260px; width: 480px; height: 300px; background: #2c1fea; }
</style>
</head>
<body>
<div data-scene="1" data-name="Live">
  <template data-slide="1.1" data-preview-seconds="8" data-describe="one block, on its word">
    <div class="block" data-in="block" data-in-style="cut" data-describe="the block"></div>
  </template>
</div>
</body>
</html>
"""


def written(root: Path) -> Path:
    """The smallest project a voiced build can be: one section, one sentence and one cue."""
    (root / "deck").mkdir(parents=True)
    (root / "decktalk.toml").write_text(TOML, encoding="utf-8")
    (root / "script.md").write_text(f"## 1. Live\n\n{SENTENCE}\n", encoding="utf-8")
    (root / "cues.json").write_text(json.dumps(CUES), encoding="utf-8")
    (root / "deck" / "index.html").write_text(PAGE, encoding="utf-8")
    return root


def voiced_environ(home: Path) -> dict[str, str]:
    """The suite's clean environment with the key, the voice id and a take store of this test's own.

    The store is a fresh directory outside the project, so the take is never found from an earlier run
    and the test always buys what it prices.
    """
    store = home / "store"
    store.mkdir()
    carried = {name: os.environ[name] for name in (KEY_VARIABLE, VOICE_VARIABLE)}
    return {**clean_environ(home), **carried, STORE_VARIABLE: str(store)}


def test_one_sentence_is_bought_and_built_into_a_film_that_verifies(tmp_path: Path) -> None:
    home = tmp_path / HOSTILE_DIRECTORY
    home.mkdir()
    root = written(home / "live")
    env = voiced_environ(home)

    def stage(*args: str) -> dict[str, Any]:
        ran = run("--no-input", "--project", str(root), *args, "--json", cwd=home, env=env)
        assert ran.stdout.strip(), ran.stderr
        doc = flat(ran.stdout, args)
        assert doc["ok"], (args, doc["error"], doc["findings"])
        assert errors(doc) == [], (args, doc["findings"])
        return doc

    priced = stage("check")["cost"]
    assert priced["characters"] == len(SENTENCE)
    narrated = stage("narrate", "--spend", "--max-cost", MAX_COST_DOLLARS)
    assert narrated["cost"]["state"] == CostState.CHARGED.value
    assert narrated["cost"]["characters"] == priced["characters"]
    for name in ("cue", "record", "assemble"):
        stage(name)
    verified = stage("verify")
    film = root / verified["film"]
    assert film.is_file() and film.stat().st_size > 0
