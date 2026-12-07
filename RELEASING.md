# Releasing

This file says how CI judges a change and how a judged change becomes a release.
[CONTRIBUTING.md](CONTRIBUTING.md) covers setup, the checks and the commit rules.

## What CI runs

`.github/workflows/ci.yml` is the only workflow that runs a check. A `plan` job runs
`scripts/check.py --json --when <moment>`. A `run` job takes its runner, its timeout and its one
command from each row. A ruleset names a required check by a literal string, and the legs of a
generated matrix have no fixed names. The workflow ends with a static job named `ci` that aggregates every leg.
**`ci` is the one required check on `main`**, and only a pull request it judged reaches `main`.

`.github/workflows/release.yml` never runs a check. It starts from a completed run of `ci` and
releases only when that run was a green push on `main`. The tag goes on the merge commit of the
release pull request, and only the `ci` run of that commit creates it. A run for any other commit
keeps the release pull request up to date and tags nothing.

PyPI is the one place a release goes. The `wheel` row of `scripts/check.py` runs on every pull
request. It builds the wheel and the sdist and installs the wheel on its own. The upload uses
trusted publishing, so no PyPI token is stored anywhere. The upload skips a file PyPI already
has. The files are attached to the GitHub release after the upload.

Every leg requires each reveal to land on its exact frame. That covers the hosted macOS and Windows
rows, the weekly `scaffold` row and the Linux rows. The recorder steps the section clock, and a slower runner records the same
frames. `tests/support/timing_policy.py` holds that rule and the time budgets.

Coverage has one floor, measured on Linux. `uv run python scripts/check_coverage.py --write` writes
it, and nobody edits it by hand. The floor only rises, and a run fails when it measures more than
one point below it.
Every suite that measures has to leave a data file with something in it. A leg that never ran
fails by name.

## One-time setup

- On PyPI, under your account, Publishing, add a pending publisher: project `decktalk`, owner
  `jacobcbeaudin`, repository `decktalk`, workflow `release.yml`, environment `pypi`.
- On GitHub, under Settings, Environments, make the environment `pypi` with Jacob Beaudin as its
  required reviewer, because a PyPI version can never be uploaded again.
- On GitHub, under Settings, Actions, General, Workflow permissions, allow GitHub Actions to create
  and approve pull requests.

The names `release.yml` and `pypi` are registered with the trusted publisher. Neither may be
renamed. Every action is pinned to a commit SHA with its version in a comment. Every workflow
grants `contents: read` at the top and more only per job. The `zizmor` hook audits every workflow
and the local action at every commit and in the `lint` group.

## How the version moves

release-please keeps a release pull request open against `main`. It bumps the version in
`pyproject.toml`, `src/decktalk/runtime/src/index.ts` and the pinned blocks of `README.md`, and
writes `CHANGELOG.md`. It picks the bump from the commits since the last release.

That pull request runs `ci` like any other. A job in `ci.yml` runs
`scripts/check.py --group generated --write` on its branch and commits every file that changed, so
no bot writes to `main`. The `rehearsal` group runs the same release path on every pull request
first. The docstring of `scripts/rehearse_release.py` says what it bumps and what it refuses.

| Commit | Bump while the version is below 1.0 | Bump from 1.0 |
|---|---|---|
| `fix:` | patch | patch |
| `feat:` | minor | minor |
| A `BREAKING CHANGE:` footer | minor, because `bump-minor-pre-major` is set | major |

The wheel is `src/decktalk` alone. `exclude-paths` in `release-please-config.json` lists `docs`,
`assets`, `scripts`, `site`, `tests` and `.github`, and a commit confined to those bumps nothing.
The option matches directory prefixes only. A commit that edits a root file such as `README.md`
counts in full under its own type.

## Candidates and finals

Every release is a candidate until a person names the final one. The package in
`release-please-config.json` stays in the series for good, with `"versioning": "prerelease"`,
`"prerelease-type": "rc1"` and `"prerelease": true`. Nobody edits those settings to release.

| On `main` since the last release | release-please proposes |
|---|---|
| Any fix, feature or breaking change after `0.5.0-rc2` | `0.5.0-rc3` |
| A commit with a `Release-As: 0.5.0` footer | `0.5.0` |
| A feature after the final `0.5.0` | `0.6.0-rc1` |
| A fix after the final `0.5.0` | `0.5.1-rc1` |
| A feature after `0.5.1-rc1` | `0.6.0-rc1` |
| Only hidden types, such as `docs:` or `chore:` | nothing |

`tests/scripts/next_version.test.mjs` runs each row through release-please's own code.

A final release is one pull request. Its commit carries a `Release-As: 0.5.0` footer as the last line
of the message. It also changes a file outside every entry of `exclude-paths`, such as `README.md`. On
merge, the release workflow marks it the latest release and replaces its notes with the notes of the
whole series from `scripts/release_notes.py`.

The tag is semver and the package is PEP 440. The tag is `v0.5.0-rc2`, the wheel is
`decktalk-0.5.0rc2-py3-none-any.whl` and its metadata says `0.5.0rc2`. The bump also writes uv.lock,
which records the version of the package itself. `tests/contract/test_release_versions.py` accepts
both spellings as long as every file names one version. Both uv and pip pass over a candidate
unless it is named: `uv tool install decktalk==0.5.0rc2`.

## To release

1. Merge the release pull request. release-please creates the tag and the GitHub release.
2. Wait for the release workflow. It builds the wheel and the sdist from the tag with the `wheel`
   row and checks that the tag and the packaged version agree.
3. Approve the `pypi` environment, then check PyPI. A PyPI version can never be uploaded again.
4. The workflow attaches the wheel and the sdist to the GitHub release.

If another commit reached `main` before the `ci` run of the release commit ended, that run was
cancelled and no run tags the release. Run the cancelled `ci` run of the release commit again. The
release follows when it is green.

If a job fails after the tag exists, fix the cause and use **Re-run failed jobs** on the release
run. It runs the failed job and every job after it again, with the files the run already built,
and asks for the approval again. Never use **Re-run all jobs**. It starts again at release-please,
which finds the release it already made. Every later job is then skipped, the run is green and
nothing is uploaded.
