# Releasing

This file says how CI checks a change and how a checked change becomes a release.
[CONTRIBUTING.md](CONTRIBUTING.md) covers setup, the checks and the commit rules.

## What CI runs

`.github/workflows/ci.yml` is the only workflow that runs a check. A `plan` job runs
`scripts/check.py --json --when <moment>`, and a `run` job takes its runner, its timeout and its
command from each row. The legs of that matrix have no fixed names, and a ruleset requires a check
by its exact name. The workflow therefore ends with a static job named `ci` that passes only when
every leg passed. **`ci` is the one required check on `main`.**

`.github/workflows/release.yml` runs no check. It starts from a completed run of `ci` and releases
only when that run was a green push on `main`. The tag goes on the merge commit of the release pull
request, and the `ci` run of that commit creates it. A run for any other commit updates the release
pull request and tags nothing.

Releases go to PyPI. The `wheel` row of `scripts/check.py` runs on every pull request. It builds
the wheel and the sdist and installs the wheel on its own. The upload uses trusted publishing, so
no PyPI token is stored, and it skips a file PyPI already has. The files are attached to the GitHub
release after the upload.

Every leg requires each reveal to land on its exact frame. That covers the hosted macOS and Windows
rows, the weekly `scaffold` row and the Linux rows. A slower runner records the same frames,
because the recorder steps the section clock. `tests/support/timing_policy.py` has that rule and
the time budgets.

The `scaffold` and `live` rows gate no pull request and no push. They run weekly, or when a manual
run of `ci.yml` chooses the `schedule` moment. `scaffold` records every packaged project several
times. `live` buys one sentence from the real ElevenLabs API and builds a film from it. It is the
one check that would notice the service changing what it sends. Only its step is given the key,
and that step names the two events it may run on, so no pull request can reach it.

Coverage has one floor, measured on Linux. `uv run python scripts/check_coverage.py --write` writes
it, and nobody edits it by hand. The floor only rises, and a run fails when it measures more than
one point below it. A suite that left no coverage data fails by name.

## One-time setup

- On PyPI, under your account, Publishing, add a pending publisher: project `decktalk`, owner
  `jacobcbeaudin`, repository `decktalk`, workflow `release.yml`, environment `pypi`.
- On GitHub, under Settings, Environments, make the environment `pypi` with Jacob Beaudin as its
  required reviewer.
- On GitHub, under Settings, Actions, General, Workflow permissions, allow GitHub Actions to create
  and approve pull requests.
- On GitHub, under Settings, Secrets and variables, Actions, add the secret `ELEVENLABS_API_KEY` and
  the variable `ELEVENLABS_VOICE_ID`. Only the weekly `live` row reads them, and without them its
  test skips.

The names `release.yml` and `pypi` are registered with the trusted publisher, so neither may be
renamed. Every action is pinned to a commit SHA with its version in a comment. Every workflow
grants `contents: read` at the top and more only per job. The `zizmor` hook audits every workflow
and the local action at every commit and in the `lint` group.

## How the version moves

release-please keeps a release pull request open against `main`. It bumps the version in
`pyproject.toml`, `src/decktalk/runtime/src/index.ts` and the pinned blocks of `README.md`, and
writes `CHANGELOG.md`. It picks the bump from the commits since the last release.

That pull request runs `ci` like any other. A job in `ci.yml` runs
`scripts/check.py --group generated --write` on its branch and commits every file that changed, so
no bot writes to `main`. The `rehearsal` group runs the same release path on every pull request.
The docstring of `scripts/rehearse_release.py` says what it bumps and what it refuses.

| Commit | Bump while the version is below 1.0 | Bump from 1.0 |
|---|---|---|
| `fix:` | patch | patch |
| `feat:` | minor | minor |
| A `BREAKING CHANGE:` footer | minor, because `bump-minor-pre-major` is set | major |

The wheel is `src/decktalk` alone. `exclude-paths` in `release-please-config.json` lists `docs`,
`assets`, `scripts`, `site`, `tests` and `.github`, and a commit confined to those bumps nothing.
The option matches directory prefixes only, so a commit that edits a root file such as `README.md`
counts under its own type.

## Candidates and finals

Every release is a candidate until a person names the final one. The package in
`release-please-config.json` always has `"versioning": "prerelease"`, `"prerelease-type": "rc1"`
and `"prerelease": true`. Nobody edits those settings to release.

| On `main` since the last release | release-please proposes |
|---|---|
| Any fix, feature or breaking change after `0.5.0-rc2` | `0.5.0-rc3` |
| A commit with a `Release-As: 0.5.0` footer | `0.5.0` |
| A feature after the final `0.5.0` | `0.6.0-rc1` |
| A fix after the final `0.5.0` | `0.5.1-rc1` |
| A feature after `0.5.1-rc1` | `0.6.0-rc1` |
| Only hidden types, such as `docs:` or `chore:` | nothing |

`tests/scripts/next_version.test.mjs` runs each row through release-please's own code.

A final release is one pull request. Its commit has a `Release-As: 0.5.0` footer as the last line
of the message. It also changes a file outside every entry of `exclude-paths`, such as `README.md`.
On merge, the release workflow marks it the latest release and replaces its notes with the notes of
the whole series from `scripts/release_notes.py`.

The tag is semver and the package is PEP 440. The tag is `v0.5.0-rc2`, the wheel is
`decktalk-0.5.0rc2-py3-none-any.whl` and its metadata says `0.5.0rc2`. The bump also writes uv.lock,
which records the version of the package itself. `tests/contract/test_release_versions.py` accepts
both spellings as long as every file has the same version. uv and pip install a candidate only when
it is named: `uv tool install decktalk==0.5.0rc2`.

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
run. It runs the failed job and every job that depends on it again. Never use **Re-run all jobs**.
It starts again at release-please, which finds the release it already made. Every later job is
then skipped, the run is green and nothing is uploaded.
