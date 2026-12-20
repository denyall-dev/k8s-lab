# Changelog

Every release of k8s-lab, newest first. Since 0.1.0 this file is written by
[release-please](https://github.com/googleapis/release-please) from the commit
messages; the component versions of each release are on its
[GitHub release](https://github.com/denyall-dev/k8s-lab/releases).

## [0.5.1](https://github.com/denyall-dev/k8s-lab/compare/v0.5.0...v0.5.1) (2026-12-20)


### Bug Fixes

* a certificate dialog or sudo prompt may wait as long as it takes ([#31](https://github.com/denyall-dev/k8s-lab/issues/31)) ([932d890](https://github.com/denyall-dev/k8s-lab/commit/932d890362c63ee2843595502c53e5644b274473))

## [0.5.0](https://github.com/denyall-dev/k8s-lab/compare/v0.4.0...v0.5.0) (2026-12-20)


### Features

* auth = deploy-key reads a private repository with a read-only key ([#30](https://github.com/denyall-dev/k8s-lab/issues/30)) ([3de7392](https://github.com/denyall-dev/k8s-lab/commit/3de7392fa9bebfd7148b33a7d0bdbfe19a884cac))
* the lab CA signs only for the lab's names, and ./lab untrust-ca removes it ([#29](https://github.com/denyall-dev/k8s-lab/issues/29)) ([f6e7fa4](https://github.com/denyall-dev/k8s-lab/commit/f6e7fa44141e88fa4388a98d137567a966c2007a))


### Bug Fixes

* a mistake in lab.ini is an error message, and no command hangs forever ([#24](https://github.com/denyall-dev/k8s-lab/issues/24)) ([935e711](https://github.com/denyall-dev/k8s-lab/commit/935e7118e04a7c56507c8a060e02308277747685))
* a Vault that does not answer is not called foreign ([#27](https://github.com/denyall-dev/k8s-lab/issues/27)) ([7d71ae2](https://github.com/denyall-dev/k8s-lab/commit/7d71ae2328ce0e75c6ad30c0ef94b77a55759f86))
* runners restart only after the runner group is checked again ([#25](https://github.com/denyall-dev/k8s-lab/issues/25)) ([50c1502](https://github.com/denyall-dev/k8s-lab/commit/50c1502b24b4ad943aade69355e59dcaec0e07bf))


### Documentation

* the release table lists every image the lab runs, and curl on Windows needs --ssl-no-revoke ([#28](https://github.com/denyall-dev/k8s-lab/issues/28)) ([05283d8](https://github.com/denyall-dev/k8s-lab/commit/05283d84cd4dba23f8ff2343d2f7ab834a5de9c7))

## [0.4.0](https://github.com/denyall-dev/k8s-lab/compare/v0.3.1...v0.4.0) (2026-12-20)


### Bug Fixes

* an app reads only its own namespace's Vault secrets ([#22](https://github.com/denyall-dev/k8s-lab/issues/22)) ([8597898](https://github.com/denyall-dev/k8s-lab/commit/859789853a0f2f73562af51e03fe8c8c9d590dd0))
* apps from the deployment repository get their own Argo CD project ([#21](https://github.com/denyall-dev/k8s-lab/issues/21)) ([07c0678](https://github.com/denyall-dev/k8s-lab/commit/07c06781696faf12a91ce9e4d91e7cfabd73b5bd))
* ports 80 and 443 listen on 127.0.0.1 unless [lab] listen says otherwise ([#20](https://github.com/denyall-dev/k8s-lab/issues/20)) ([452f331](https://github.com/denyall-dev/k8s-lab/commit/452f3316f65cc5a52e804f3c5e6d787a8e9af9f4))
* the CI/CD setup works in the order docs/cicd.md gives it ([#17](https://github.com/denyall-dev/k8s-lab/issues/17)) ([0b75be9](https://github.com/denyall-dev/k8s-lab/commit/0b75be99018a5ab65b06ed5fad36215be436e971))


### Documentation

* every kubectl in the exercises names the lab's context ([#19](https://github.com/denyall-dev/k8s-lab/issues/19)) ([fa43b41](https://github.com/denyall-dev/k8s-lab/commit/fa43b4197b97a24dbd96e45bf9d64ab75a607696))


### Chores

* release 0.4.0 ([#23](https://github.com/denyall-dev/k8s-lab/issues/23)) ([93ab259](https://github.com/denyall-dev/k8s-lab/commit/93ab259dd2f00dd8cfac45cae55cb7b15a545193))

## [0.3.1](https://github.com/denyall-dev/k8s-lab/compare/v0.3.0...v0.3.1) (2026-12-19)


### Component Updates

* images with fewer known vulnerabilities ([#14](https://github.com/denyall-dev/k8s-lab/issues/14)) ([119c6a6](https://github.com/denyall-dev/k8s-lab/commit/119c6a648a42ff7a2c40a9d61ffecb25d0b97d38))

## [0.3.0](https://github.com/denyall-dev/k8s-lab/compare/v0.2.0...v0.3.0) (2026-12-19)


### ⚠ BREAKING CHANGES

* Keycloak and OpenFGA move to branch keycloak-openfga ([#11](https://github.com/denyall-dev/k8s-lab/issues/11))

### Features

* Keycloak and OpenFGA move to branch keycloak-openfga ([#11](https://github.com/denyall-dev/k8s-lab/issues/11)) ([a22a49d](https://github.com/denyall-dev/k8s-lab/commit/a22a49da546fde09cb7758b6b0a5e323cca64db4))


### Bug Fixes

* ./lab up waits for an upgrade to reach the cluster ([#8](https://github.com/denyall-dev/k8s-lab/issues/8)) ([9be304b](https://github.com/denyall-dev/k8s-lab/commit/9be304b7df2647dc2a9582a67b8b8ef3e15b0ef3))
* the Kubernetes API listens on 127.0.0.1:6550 ([#10](https://github.com/denyall-dev/k8s-lab/issues/10)) ([c127929](https://github.com/denyall-dev/k8s-lab/commit/c127929671d0cdb60ae35d8926c782726260f7c6))


### Component Updates

* update every component to its latest stable release ([#9](https://github.com/denyall-dev/k8s-lab/issues/9)) ([4bd76d4](https://github.com/denyall-dev/k8s-lab/commit/4bd76d4b153e534bcea1ddf227476dc773d7f720))


### Documentation

* install everything on Windows with winget ([#7](https://github.com/denyall-dev/k8s-lab/issues/7)) ([8833088](https://github.com/denyall-dev/k8s-lab/commit/8833088c618bef764155b602ec28adbedfe2e42e))

## [0.2.0](https://github.com/denyall-dev/k8s-lab/compare/v0.1.2...v0.2.0) (2026-12-12)


### Features

* ./lab protect; pull requests all the way from code to running app ([#5](https://github.com/denyall-dev/k8s-lab/issues/5)) ([2327a2a](https://github.com/denyall-dev/k8s-lab/commit/2327a2a7d79dd81ffc1463a4c8dd347d02f61efa))

## [0.1.2](https://github.com/denyall-dev/k8s-lab/compare/v0.1.1...v0.1.2) (2026-12-12)


### Documentation

* main is protected; how to merge the release PR ([#3](https://github.com/denyall-dev/k8s-lab/issues/3)) ([6f6549c](https://github.com/denyall-dev/k8s-lab/commit/6f6549cfea8deca94122cb9e05db100a86bff712))

## [0.1.1](https://github.com/denyall-dev/k8s-lab/compare/v0.1.0...v0.1.1) (2026-12-12)


### Documentation

* contributing guide; PR titles follow Conventional Commits ([#1](https://github.com/denyall-dev/k8s-lab/issues/1)) ([3ca1b5e](https://github.com/denyall-dev/k8s-lab/commit/3ca1b5e0815d553370841c60c7efd6ad63b10243))

## 0.1.0 (2026-12-12)

The first release: everything the lab could do on that date.

### Features

* `./lab up`: a k3d cluster and the whole platform from Git through Argo CD (app of apps, sync waves): cert-manager with a local CA, CloudNativePG, Keycloak (realm `lab`), OpenFGA with OIDC, Vault (KV v2, Kubernetes auth), External Secrets Operator; HTTPS on `*.127.0.0.1.nip.io`
* `./lab verify`: 10 end-to-end checks of the platform; `status`, `start`, `stop`, `down [--purge]`, `unseal`, `trust-ca`
* Worker nodes: `[lab] agents` in `lab.ini`
* CI/CD with a free GitHub organization: `./lab apps` (an Argo CD ApplicationSet over your deployment repository), `./lab deploy-key`, self-hosted runners with `./lab runner`, `runner-status`, `runner-remove`; templates `denyall-dev/sample-app` and `denyall-dev/deployment`
* Windows support (`lab.cmd`)

### Documentation

* `docs/cicd.md`: the pipeline end to end, the limits of the free plan, Track A (public) and Track B (private with own runners), what to learn on it from CI to DevSecOps
* README: what this lab is for, multi-node behaviour as observed, which lab when
