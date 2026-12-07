"""One terminal that serves the deck and rebuilds the section a save changed.

The loop is the draft loop. It starts the local origin itself and prints the URL, builds once
without buying, playing every take on disk, making each missing one with a voice that bills
nothing, and playing a placeholder for each one a voice that bills would sell, and on every save
rebuilds only the sections the changed file touches. It never spends, whatever the settings say,
and it says so when a save leaves a voiced take behind. The explicit spend is a different command,
`decktalk narrate --section 3 --spend`, because the safe default is the rule and the named escape
is a separate act.

Files are watched by their modification times rather than by an operating-system channel, because a
poll under half a second long is indistinguishable to an author and costs no dependency that three
platforms would each have to be proved on.
"""

from __future__ import annotations

import time
from collections.abc import Iterable, Sequence
from pathlib import Path

from decktalk.cli import session as sessions
from decktalk.errors import Cancelled, DeckTalkError, ErrorInfo
from decktalk.pipeline import Stage
from decktalk.project import Project
from decktalk.results import UNPRICED, BuildResult, TakeState

POLL_SECONDS = 0.4
"""Calibration: how long the loop sleeps between two readings of the tree, which is under an author's own pause."""


def loop(
    session: sessions.Session,
    project: Project,
    *,
    skip: Sequence[Stage] = (),
    only: Sequence[int] | None = None,
    force: bool = False,
) -> BuildResult:
    """Serve the project, build it once, and rebuild what each save touches until the caller stops.

    The result given back is the last build made, so a caller that stopped the loop still receives
    the run it was watching rather than nothing, and one stopped during its first build receives the
    interruption as a result with no film. The first build sits under the same handling as every
    rebuild, so an interrupt anywhere says "Stopped." and closes the origin. A selection the
    project refuses ends the loop before it serves, because no save could make a section that is not
    there.
    """
    project.select(only)
    origin = project.serve()
    session.say(f"Serving {origin.result.url}")
    session.say(
        "Watching for saves. Nothing here spends: a free provider reads each change once a voice is named, "
        "and a take a voice bills for goes stale rather than being bought again."
    )
    built: BuildResult | None = None
    try:
        # The tree is read before the first build as it is before every rebuild, so a save made
        # while a build runs is still a change once that build ends.
        seen = _stamps(project)
        built = _once(session, project, skip=skip, only=only, force=force)
        while True:
            time.sleep(POLL_SECONDS)
            fresh = _stamps(project)
            changed = [path for path in fresh.keys() | seen.keys() if fresh.get(path) != seen.get(path)]
            seen = fresh
            if not changed:
                continue
            project = project.reload()
            # The stale takes are read before the rebuild, because the rebuild's unpaid narrate
            # replaces a stale take's index row with a placeholder's and the take then reads as
            # a placeholder.
            _stale(session, project)
            built = _once(session, project, skip=skip, only=_touched(project, changed) or only, force=force)
    except (KeyboardInterrupt, Cancelled) as stopped:
        # silent: an interrupt is how a person ends the watch loop, and one that lands in a build's
        # narrate arrives as `Cancelled`.
        session.say("Stopped.")
        if built is None:
            built = _nothing(ErrorInfo.of_failure(stopped))
    finally:
        origin.close()
    return built


def _once(
    session: sessions.Session,
    project: Project,
    *,
    skip: Sequence[Stage],
    only: Sequence[int] | None,
    force: bool,
) -> BuildResult:
    """One unpaid build, whose refusal is reported and whose loop carries on.

    A watch loop that stopped on the first broken file would make an author restart it to see the
    next error, so a refusal is printed as the one error block and the loop keeps watching.
    """
    try:
        with session.watching(project.events):
            return project.build(
                skip=tuple(skip),
                only=only,
                spend=False,
                force=force,
                cancel=session.cancel,
            )
    except Cancelled:
        raise
    except DeckTalkError as refused:
        refusal = ErrorInfo.of(refused)
        session.reported(refusal)
        return _nothing(refusal)


def _nothing(refusal: ErrorInfo) -> BuildResult:
    """The result a refused rebuild or an interrupted first build leaves behind, which carries why and no film.

    A run that never opened bought nothing and asked no voice how it bills, so its price is nothing
    on a bill nobody declared, at a rate nobody stated.
    """
    return BuildResult(
        ok=False,
        error=refusal,
        run="",
        stages=(),
        spend=False,
        cost=UNPRICED,
        elapsed_seconds=0.0,
    )


def _touched(project: Project, changed: Iterable[Path]) -> tuple[int, ...] | None:
    """Every section the saved files touch, or None when a save touched the whole project."""
    sections: list[int] = []
    for path in changed:
        found = project.sections_touching(path)
        if not found:
            return None
        sections.extend(found)
    return tuple(dict.fromkeys(sections)) or None


def _stale(session: sessions.Session, project: Project) -> None:
    """Say which sections hold a stale voiced take, with the clause that says what moved.

    A section of several turns of which exactly one is stale names that turn, and the command that
    voices it alone, so the hint buys the one take the save left behind.
    """
    reported = project.status()
    for row in reported.sections:
        if row.take_state is not TakeState.STALE:
            continue
        number = row.section
        stale = [one for one in row.turns if one.take_state is TakeState.STALE]
        if len(row.turns) > 1 and len(stale) == 1:
            [one] = stale
            session.say(
                f"Turn {one.turn} of section {number}, which {one.voice} reads, has a stale voiced take, because "
                f"{one.take_reason}. Run decktalk narrate --turn {number}.{one.turn} --spend to voice it again."
            )
            continue
        session.say(
            f"Section {number} has a stale voiced take, because {row.take_reason}. "
            f"Run decktalk narrate --section {number} --spend to voice it again."
        )


def _stamps(project: Project) -> dict[Path, float]:
    """Every file an author edits under the project, with when it was last written."""
    found: dict[Path, float] = {}
    for path in project.authored_files():
        try:
            found[path] = path.stat().st_mtime
        except OSError:
            # silent: a file removed between the listing and its stat is not there to watch.
            continue
    return found


__all__ = ["loop"]
