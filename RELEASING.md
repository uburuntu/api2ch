# Publishing api2ch

Merging a version increase into `master` publishes the wheel and source distribution to [PyPI](https://pypi.org/project/api2ch/). A direct push to `master` with the same change also triggers publishing. The workflow needs no GitHub release, tag or stored PyPI token.

## One-time setup

In the project's [PyPI publishing settings](https://pypi.org/manage/project/api2ch/settings/publishing/), configure a GitHub Trusted Publisher for this exact workflow.

| Field | Value |
|---|---|
| Owner | `uburuntu` |
| Repository | `api2ch` |
| Workflow filename | `pythonpublish.yml` |
| Environment | `pypi` |

Use the GitHub [environment settings](https://github.com/uburuntu/api2ch/settings/environments) to restrict the `pypi` deployment environment to the `master` branch. Leave required reviewers off for unattended publishing. Only the upload job in the publishing workflow receives `id-token: write`. It downloads the verified artifacts and uses PyPI Trusted Publishing via OIDC.

## Release

1. Bump `version` in `pyproject.toml` and `VERSION` in `api2ch/config.py` together. Run `uv lock` and commit the updated lockfile.
2. Merge the PR after the offline checks pass. The [live suite](.github/workflows/live.yml) is available on demand.
3. Check [Publish to PyPI](https://github.com/uburuntu/api2ch/actions/workflows/pythonpublish.yml) for the merge commit. It compares versions, runs offline tests, builds the distributions, checks metadata and installs both files before uploading.

The 1.x branch used `setup.py`, so the first merge introducing `pyproject.toml` checks the version against PyPI directly. Later pushes without a version increase skip publishing.

## Recovery

After correcting a publisher or network problem, rerun the failed job on the original commit to reuse its artifacts. Alternatively, manually run **Publish to PyPI** on `master` to retry the current version. Manual runs still check the package identity, installed version and PyPI index. An existing version or a newer PyPI release prevents a fresh upload. If a release was only partially uploaded, inspect its files on PyPI before deciding how to recover.
