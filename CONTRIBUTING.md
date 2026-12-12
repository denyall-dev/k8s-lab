# Contributing to k8s-lab

Changes come in through pull requests, from a fork or a branch.

1. Fork the repository and create a branch.
2. Make the change. Run what CI runs before you push:
   \`python3 -m unittest discover tests\`; if you touched the platform, also
   \`./lab up\` and \`./lab verify\` on your machine (CI does not start a cluster).
3. Open a pull request. **Its title is the commit message** on `main`
   (pull requests are squash-merged), so it follows
   [Conventional Commits](https://www.conventionalcommits.org):

   | Title | Goes to the release notes under | Next version |
   | --- | --- | --- |
   | `feat: add Kyverno policies` | Features | minor |
   | `fix(vault): unseal after a node restart` | Bug Fixes | patch |
   | `deps: Argo CD chart 10.11.0` | Component Updates | patch |
   | `docs: …` | Documentation | patch |
   | `feat!: …` (breaking: lab.ini, commands, a rebuilt cluster) | Features, marked breaking | minor until 1.0, then major |
   | `ci: …`, `test: …`, `chore: …`, `refactor: …` | not listed | none |

   The `pr-title` check fails a title without one of these types.

`main` is protected by a ruleset: changes reach it only through a squash-merged
pull request whose required checks pass (`conventional` (PR title) and `unit`); no direct
pushes, force pushes or deletion.

Releases are made by release-please: it keeps a "release" pull request up to
date with the next version and the changelog, and a maintainer merges it to
publish. See [Versions and releases](README.md#versions-and-releases).

For maintainers: GitHub does not run workflows on a pull request opened with
the workflow's own token, so the release pull request never gets the required
checks. Merge it as an organization owner, bypassing the rules (the bypass
works for pull requests only, never for a direct push):

```sh
gh pr merge <number> --squash --admin
```
