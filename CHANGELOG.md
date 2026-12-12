# Changelog

Every release of k8s-lab, newest first. Since 0.1.0 this file is written by
[release-please](https://github.com/googleapis/release-please) from the commit
messages; the component versions of each release are on its
[GitHub release](https://github.com/denyall-dev/k8s-lab/releases).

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
