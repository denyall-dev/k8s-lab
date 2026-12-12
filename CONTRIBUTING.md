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

Releases are made by release-please: it keeps a "release" pull request up to
date with the next version and the changelog, and a maintainer merges it to
publish. See [Versions and releases](README.md#versions-and-releases).
