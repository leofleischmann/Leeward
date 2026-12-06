# Contributing

Pull requests go to `dev`; `main` only takes releases. You need Python 3.11+; the Windows setup is
built with the C# compiler that ships with Windows.

## Check

```sh
python -I tools/check.py --fetch     # lint, build, unit, installer and compatibility tests
python -I tools/check.py --runtime   # plus a headless Thunderbird (--binary PATH or major)
```

`python -I tools/fetch_thunderbird.py` downloads Thunderbird versions for the runtime tests; their
screenshots land in `tests/runtime/out/`.

## Rules

Colours, sizes and radii are `--lw-*` tokens in `src/tokens/`. Thunderbird selectors live only in
`src/adapters/`, one file per area, each with a head naming its Thunderbird sources.
`tools/csslint.py` checks the tokens. Never add vertical padding to message-list rows (Thunderbird
computes their height), and guard selectors that move layout with `:has(...)`.

## New Thunderbird versions

Nothing to do while CI is green: the release channel (`"newer"` in `targets.json`) takes every
version from its lowest major on. CI checks the sources of the current release (`comm-release`) and
runs the runtime tests on the oldest supported release, the newest release and the newest ESR; the
weekly run also checks the next release (`comm-beta`, about four weeks ahead) and keeps GitHub from
pausing it after 60 days without commits. When CI fails:

1. `python -I tools/fetch_sources.py --repo comm-beta=releases/comm-beta`, then
   `python -I tests/static/test_static.py` (the beta: add `--channel release --against comm-beta`).
   Fix the selectors it names; keep the old ones as long as an older supported version needs them.
   Something Thunderbird removed goes in `tests/static/allowlist.json` with `"since": "<major>"`.
2. `python -I tools/fetch_thunderbird.py --version <version>` (the version in the failed job's
   name), then `python -I tools/check.py --runtime --binary <version>` and look at the screenshots.
3. `fetch_sources.py` reports "no new commit since": hg.mozilla.org no longer seems to get
   Thunderbird's changes (Thunderbird is moving to Git), so `tools/fetch_sources.py` has to fetch
   the sources from where they live now.

To drop old versions, pin the new lowest major to its release tag in `targets.json` and name it in
the channel's label and in README.md. A new ESR can join the release channel's majors with its
`releases/comm-esr<N>` repository, so it stays checked.

## Installers

The exe and `install.sh` behave the same; `tests/install` checks both. Every change to a profile is
recorded in `chrome/leeward/state.tsv`, so any later version removes exactly that. The folder and
the record never move.

## Release

Note changes under `## Unreleased` in `CHANGELOG.md`, then run on `dev`:

```sh
python -I tools/release.py prepare minor     # or patch, major, X.Y.Z
```

Merge the pull request into `main` once the checks are green; GitHub Actions publishes the release.
Once, after the first push: `python -I tools/github_setup.py`.
