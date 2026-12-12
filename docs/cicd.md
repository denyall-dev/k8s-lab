# A full CI/CD pipeline on a free GitHub organization

k8s-lab is more than a cluster. Together with a free GitHub organization it is
a complete delivery pipeline you own end to end: code, CI, an image registry,
GitOps and a running platform. That is enough to learn the whole path, from
writing and testing a service, through continuous delivery, to securing every
step of it (DevSecOps).

This page explains how the pieces fit, sets it up step by step, and maps what
you can learn on it.

## The picture

```mermaid
flowchart LR
  dev([you]) -->|git push| app
  subgraph gh["GitHub: your free organization"]
    app["sample-app<br/>code + CI"]
    dep["deployment<br/>what runs (GitOps)"]
    reg[("GHCR<br/>ghcr.io/&lt;org&gt;/sample-app")]
  end
  subgraph laptop["Your laptop: Docker"]
    runner["self-hosted runners<br/>(optional, ./lab runner)"]
    subgraph k8s["k8s-lab cluster"]
      argo["Argo CD"]
      platform["platform: Keycloak, OpenFGA,<br/>Vault, ESO, Postgres, cert-manager"]
      apps["your apps<br/>app-sample-app"]
    end
  end
  app -->|"CI: test, build, push image"| reg
  app -->|"CI: commit new tag<br/>(deploy key)"| dep
  argo -->|pull, every 3 min| dep
  argo -->|pull| k8srepo["denyall-dev/k8s-lab<br/>platform/"]
  argo --> platform
  argo --> apps
  apps -->|pull image| reg
  runner -. runs jobs of private repos .- app
```

1. You push to `sample-app`. GitHub Actions tests it, builds an image and pushes
   it to GitHub's container registry (GHCR) as `ghcr.io/<org>/sample-app:<sha>`.
2. The same workflow commits the new tag to your `deployment` repository. It can
   do that with a **deploy key**: an SSH key that may write to that one
   repository and nothing else.
3. Argo CD in your lab watches `deployment`. Every directory under `apps/`
   becomes an Application; it sees the commit and rolls out the new image.
4. CI never talks to the cluster. The cluster pulls; nothing outside can push
   into it. That is the GitOps model, and it is why a laptop behind NAT works.

Two levels of GitOps run side by side: the **platform** (`platform/` in
k8s-lab, the same for everyone) and **your apps** (your `deployment`
repository).

## What a free organization gives you

GitHub Free for organizations, as documented on
[github.com/pricing](https://github.com/pricing) and in GitHub's docs
(checked 2026-12-12; plans change, check again):

| Feature | Public repositories | Private repositories |
| --- | --- | --- |
| GitHub-hosted Actions runners | free, no limit | $12/month of compute included (2,000 minutes on standard Linux), then blocked without a payment method ([billing](https://docs.github.com/en/billing/managing-billing-for-your-products/managing-billing-for-github-actions/about-billing-for-github-actions)) |
| Self-hosted runners | free, but **not recommended** (see below) | free, do not use the included minutes |
| GHCR (container images) | free | 500 MB storage, 1 GB transfer per month for private packages; container storage currently free ([packages billing](https://docs.github.com/en/billing/managing-billing-for-your-products/managing-billing-for-github-packages/about-billing-for-github-packages)) |
| Rulesets (branch protection, required checks) | yes | no (Team plan) |
| Environments, protection rules, environment secrets | yes | no ([environments](https://docs.github.com/en/actions/deployment/targeting-different-environments/using-environments-for-deployment)) |
| Secret scanning, push protection, code scanning (CodeQL) | yes | no |
| Dependency graph, Dependabot alerts and updates | yes | yes |
| Runner groups | only the Default group ([runner groups](https://docs.github.com/en/actions/hosting-your-own-runners/managing-self-hosted-runners/managing-access-to-self-hosted-runners-using-groups)) | |

The conclusion for a learning setup: **make your repositories public.** On a
free organization, public repositories get almost every security feature and
unlimited CI; private ones get almost none of them. Nothing in this lab is
secret; secrets live in the lab's Vault and in GitHub's encrypted secrets, not
in the code.

### Self-hosted runners and public repositories

GitHub's own warning: use self-hosted runners only with private repositories,
because a pull request from a fork of a public repository can run its code on
your runner machine
([about self-hosted runners](https://docs.github.com/en/actions/hosting-your-own-runners/managing-self-hosted-runners/about-self-hosted-runners)).
The lab's runner runs jobs as root with access to Docker on your laptop, so
`./lab runner` refuses to register while the organization's runner group allows
public repositories.

That gives two ways to run the pipeline:

| | Track A: public (recommended) | Track B: private |
| --- | --- | --- |
| Repositories | public | private |
| Runs CI | GitHub-hosted runners, free | `./lab runner` on your laptop (free, unlimited) |
| Security features | rulesets, environments, secret scanning, CodeQL | Dependabot only |
| Argo CD reads `deployment` | without credentials | with your `gh` token (`[apps] auth = gh`) |
| Cluster pulls images | public package, without credentials | needs registry credentials (not automated yet) |

Track B is how teams with private code often work, and the runner on your
laptop is itself a topic: what a compromised job can reach from it.

## Set it up

You need: k8s-lab running (`./lab up`, see the [README](../README.md)), the
GitHub CLI logged in (`gh auth login`), and a GitHub account.

### 1. Create a free organization

[github.com/organizations/plan](https://github.com/organizations/plan) →
**Free**. Pick a lowercase name (image names in GHCR must be lowercase), for
example `alice-lab`. Then in `lab.local.ini` in your k8s-lab checkout:

```ini
[github]
org = alice-lab
```

### 2. Create your two repositories from the templates

```sh
gh repo create alice-lab/sample-app --public --template denyall-dev/sample-app
gh repo create alice-lab/deployment --public --template denyall-dev/deployment
```

(or **Use this template** on GitHub). In your `deployment`, change
`newName:` in `apps/sample-app/kustomization.yaml` to
`ghcr.io/alice-lab/sample-app`; the first CI run does it for you anyway.

### 3. Point the lab at your deployment repository

```ini
# lab.local.ini
[apps]
repo_url = https://github.com/alice-lab/deployment.git
```

```sh
./lab apps     # or ./lab up: creates the ApplicationSet `apps`
```

### 4. Let sample-app's CI write to deployment

```sh
./lab deploy-key sample-app
```

This generates an SSH key pair in a temporary directory, adds the public key to
`alice-lab/deployment` as a deploy key with write access, and stores the
private key as the Actions secret `DEPLOY_KEY` of `alice-lab/sample-app`. No
copy stays on your machine. Run it again to rotate.

Why a deploy key and not a personal access token: it is scoped to one
repository, belongs to no person, and is created without a browser. A token
would carry your identity and, unless carefully scoped, more access.

### 5. Push and watch

```sh
gh workflow run ci -R alice-lab/sample-app     # or push a commit
gh run watch -R alice-lab/sample-app
```

The first run publishes `ghcr.io/alice-lab/sample-app`. New container packages
are **private** by default: on GitHub, open the package → **Package settings**
→ **Change visibility** → Public, once (Track A). Then:

```sh
./lab status                                   # app-sample-app Synced/Healthy
curl --cacert ~/.local/share/k8s-lab/ca/ca.crt https://sample-app.127.0.0.1.nip.io/
```

returns `{"service":"sample-app","version":"<sha>"}`. Change the code, push, and
the version changes within a few minutes.

### Track B: private repositories and your own runners

```sh
gh repo edit alice-lab/sample-app --visibility private --accept-visibility-change-consequences
gh repo edit alice-lab/deployment --visibility private --accept-visibility-change-consequences
gh auth refresh -h github.com -s admin:org     # registering org runners needs it
./lab runner                                    # one runner container; --count 3 for more
gh variable set RUNS_ON --body self-hosted --org alice-lab --visibility private
```

and in `lab.local.ini` set `[apps] auth = gh`, then `./lab apps`. The runner is a
Linux container named `k8s-lab-runner-<host>` with labels
`self-hosted,linux,lab`; `./lab runner-status` shows it, `./lab stop`/`start`
stop and start it with the lab, `./lab runner-remove` deregisters it.

Pulling private images into the cluster is not automated yet: until it is, keep
the package public or add an image pull secret yourself (that is a lab of its
own: registry credentials in Vault, delivered by ESO).

## What you can learn on it

The same setup carries a whole curriculum. Each line is a lab you can build on
it, roughly in the order a team meets them.

### Development and CI

- A service with tests, a container image that is small, non-root and
  read-only (`sample-app` already is), multi-stage builds.
- Workflow design: jobs, needs, outputs, caching, matrix builds, reusable
  workflows, `workflow_dispatch`.
- Pull request checks: required status checks and rulesets (public repos).
- Self-hosted runners: labels, scaling with `--count`, ephemeral runners.

### Continuous delivery and GitOps

- GitOps with Argo CD: sync, drift and self-heal (change something with
  `kubectl` and watch it revert), prune, sync waves, rollbacks with `git revert`.
- Environments: a `staging` and a `prod` directory or branch, promotion by pull
  request, environment protection rules with required reviewers (public repos).
- Progressive delivery: readiness, rolling updates, Argo Rollouts canaries.
- Configuration and secrets: ConfigMaps, then secrets from Vault through
  External Secrets instead of GitHub secrets or plain manifests.
- Databases: a CloudNativePG database per app, migrations, credentials from Vault.

### Identity and access in the pipeline and the app

- OIDC login for the app with Keycloak; service-to-service tokens, audiences.
- Authorization with OpenFGA: ReBAC in the app, policy as code, tests for it.
- Workload identity: Kubernetes service account tokens accepted by Vault and
  Keycloak, no static secrets in pods.
- Least privilege for CI: what `GITHUB_TOKEN` can do, `permissions:` blocks,
  deploy keys vs tokens vs GitHub Apps.

### DevSecOps: securing every step

| Step | Labs |
| --- | --- |
| Code | secret scanning and push protection, pre-commit with gitleaks, CodeQL |
| Dependencies | Dependabot, `govulncheck`, dependency review, pinning actions by SHA |
| Build | SBOM (Syft), image scanning (Trivy, Grype), reproducible builds |
| Provenance | signing images with cosign (keyless through GitHub OIDC), SLSA provenance, attestations |
| Delivery | admission policies (Kyverno or Gatekeeper): only signed images, non-root, no `latest`; policy tests in CI |
| Runtime | NetworkPolicies, Pod Security Admission, Falco, audit logs |
| Secrets | Vault + ESO, rotation, what leaks when a secret is in Git |
| The pipeline itself | poisoned pull requests and `pull_request_target`, script injection through `${{ }}`, over-broad tokens, a compromised self-hosted runner reaching Docker and the cluster, tag vs SHA pinning of actions, dependency confusion |
| DAST | ZAP against the deployed app in the lab |

Every one of these can be shown as a broken setup first and fixed second,
which is how the labs on [denyall.dev](https://denyall.dev) are written.

## How the pieces are wired (reference)

| Piece | Where | Notes |
| --- | --- | --- |
| Platform | `denyall-dev/k8s-lab`, `platform/` | Argo CD Application `root`, created by `./lab up` |
| Your apps | `[apps] repo_url`, `apps/*` | ApplicationSet `apps`, one Application `app-<dir>` per directory, namespace `<dir>` |
| App CI | `sample-app/.github/workflows/ci.yml` | test → image → commit tag; `RUNS_ON` picks the runner |
| CI → deployment | deploy key | `./lab deploy-key <app>`; secret `DEPLOY_KEY` in the app repo |
| Images | GHCR `ghcr.io/<org>/<app>` | public package for Track A |
| Runners | containers `k8s-lab-runner-<host>[-N]` | `./lab runner`, registered to `[github] org`, refuse public-repo groups |
| TLS for apps | cert-manager `local-ca` ClusterIssuer | annotate the Ingress, as `apps/sample-app/ingress.yaml` does |

## Troubleshooting

- **`app-sample-app` is Degraded, pods in `ImagePullBackOff`:** the package is
  still private. Make it public (step 5) or add a pull secret.
- **CI's deploy job says "No DEPLOY_KEY secret":** run `./lab deploy-key sample-app`.
- **Deploy job fails on push:** the deploy key was added without write access,
  or to another repository. Run `./lab deploy-key sample-app` again.
- **No `app-…` Applications:** `[apps] repo_url` is empty or wrong; fix it and
  run `./lab apps`. A private repository needs `[apps] auth = gh`.
- **`./lab runner` refuses:** it needs `gh auth refresh -s admin:org`, and the
  Default runner group must not allow public repositories.
- **Jobs wait for a runner forever:** `RUNS_ON` is `self-hosted` but no runner
  is online (`./lab runner-status`), or the repository is public and the group
  does not allow it, which is the point.
