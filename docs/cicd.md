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
  dev([you]) -->|pull request| app
  subgraph gh["GitHub: your free organization"]
    app["sample-app<br/>code + CI"]
    dep["deployment<br/>what runs (GitOps)"]
    reg[("GHCR<br/>ghcr.io/&lt;org&gt;/sample-app")]
  end
  subgraph laptop["Your laptop: Docker"]
    runner["self-hosted runners<br/>(optional, ./lab runner)"]
    subgraph k8s["k8s-lab cluster"]
      argo["Argo CD"]
      platform["platform: Vault, ESO,<br/>Postgres, cert-manager"]
      apps["your apps<br/>app-sample-app"]
    end
  end
  app -->|"CI: test, build, push image"| reg
  app -->|"CI after merge: propose tag<br/>on deploy/app (deploy key)"| dep
  dep -->|"promote: PR deploy: app tag,<br/>merged"| dep
  argo -->|pull, every 3 min| dep
  argo -->|pull| k8srepo["denyall-dev/k8s-lab<br/>platform/"]
  argo --> platform
  argo --> apps
  apps -->|pull image| reg
  runner -. runs jobs of private repos .- app
```

1. You change `sample-app` through a **pull request**. Its checks, `test` and
   `image` (the image is built, not published), must pass; you squash-merge.
   Nobody pushes to `main`: a ruleset (`./lab protect`) refuses it.
2. The merge runs CI on `main`: tests, an image pushed to GitHub's container
   registry (GHCR) as `ghcr.io/<org>/sample-app:<sha>`.
3. CI does not write to `deployment`'s `main` either. With a **deploy key**
   (an SSH key for that one repository) it force-pushes the branch
   `deploy/sample-app` with the new tag: a *proposal*.
4. The `promote` workflow in `deployment` takes only the image name and tag
   from the proposal, checks them, applies them to the current `main`, renders
   the app, and opens the pull request `deploy: sample-app <sha>`. It merges it
   right away, or leaves it for a person when `AUTO_MERGE` is `false`.
5. Argo CD in your lab watches `deployment`. Every directory under `apps/`
   becomes an Application; it sees the merge and rolls out the new image.
6. CI never talks to the cluster. The cluster pulls; nothing outside can push
   into it. That is the GitOps model, and it is why a laptop behind NAT works.

Every change to what runs, by a person or by CI, is a pull request in
`deployment`: reviewable, revertable, and a record of who deployed what.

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
| Organization variables and secrets | yes | **not passed to runs** (observed; set them per repository) |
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
| Runs CI | GitHub-hosted runners, free | `./lab runner` on your laptop (free, unlimited), `RUNS_ON` set per repository |
| Security features | rulesets, environments, secret scanning, CodeQL | Dependabot only |
| Argo CD reads `deployment` | without credentials | with a read-only deploy key (`[apps] auth = deploy-key`) |
| Cluster pulls images | public package, without credentials | public package still works; a private one needs a pull secret (not automated yet) |

Track B is how teams with private code often work, and the runner on your
laptop is itself a topic: what a compromised job can reach from it.

## Set it up

You need: k8s-lab running (`./lab up`, see the [README](../README.md)), the
GitHub CLI logged in (`gh auth login`), and a GitHub account. Everything below
was run end to end on 2026-12-12 in the organization
[denyall-lab-demo](https://github.com/denyall-lab-demo), on an Apple Silicon Mac.
Allow about 20 minutes the first time.

Replace `alice-lab` with your organization's name everywhere below.

### 1. Create a free organization

[github.com/account/organizations/new?plan=free](https://github.com/account/organizations/new?plan=free):
a name, a contact email, **My personal account**, accept the terms. Use a
lowercase name: GHCR image names must be lowercase.

A new organization starts with three settings closed that this pipeline needs.
Open them once:

| Setting | Why | How |
| --- | --- | --- |
| Deploy keys | CI pushes to `deployment` with a deploy key | `gh api -X PATCH orgs/alice-lab -F deploy_keys_enabled_for_repositories=true`, or Organization settings → Repository → Deploy keys |
| Public packages | the cluster pulls the image without credentials | Organization settings → **Packages** → Package creation → tick **Public** → Save (browser only; there is no API for it) |
| Actions may create pull requests | `promote` turns CI's proposals into pull requests | `gh api -X PUT orgs/alice-lab/actions/permissions/workflow -f default_workflow_permissions=read -F can_approve_pull_request_reviews=true`, or Organization settings → Actions → General |

Then tell the lab which organization is yours and which repository will be
your deployment repository (you create it in step 2), in `lab.local.ini` of
your k8s-lab checkout:

```ini
[github]
org = alice-lab

[apps]
repo_url = https://github.com/alice-lab/deployment.git
```

### 2. Create your two repositories from the templates

```sh
gh repo create alice-lab/sample-app --public --template denyall-dev/sample-app
gh repo create alice-lab/deployment --public --template denyall-dev/deployment
```

(or **Use this template** on GitHub). Creating `sample-app` starts its CI
right away: tests, an image `ghcr.io/alice-lab/sample-app:<sha>`, and a deploy
job that only says *No DEPLOY_KEY secret* for now. That is expected.

### 3. Protect main, and let sample-app's CI propose deployments

```sh
./lab protect sample-app deployment
./lab deploy-key sample-app
```

`./lab protect` adds the ruleset *protect main* to both repositories (GitHub
does not copy rules from a template): changes reach `main` only as a
squash-merged pull request; no force push, no deletion; `sample-app` requires
its `test` and `image` checks. Organization owners may bypass the rules for a
pull request (never for a push). `deployment` requires no checks: the pull
requests `promote` opens are made with the workflow's own token, on which
GitHub starts no workflow, so a required check would never report; `promote`
renders the app itself before it opens one.

`./lab deploy-key` generates an SSH key pair in a temporary directory, adds the
public key to `alice-lab/deployment` as a deploy key with write access, and
stores the private key as the Actions secret `DEPLOY_KEY` of
`alice-lab/sample-app`. No copy stays on your machine. Run it again to rotate;
with several apps, name them all: `./lab deploy-key sample-app billing` (each
gets its own key). A deploy key can write to every branch of `deployment`;
`main` is protected, so it cannot change what runs without a pull request.
CI uses it only to push `deploy/sample-app`, and from that branch `promote`
takes two values. A leaked key could still push or delete other branches:
that is a lab exercise, not a guarantee.

Why a deploy key and not a personal access token: it is scoped to one
repository, belongs to no person, and is created without a browser. A token
would carry your identity and, unless carefully scoped, more access.

### 4. Run CI and make the image public

```sh
gh workflow run ci -R alice-lab/sample-app
gh run watch -R alice-lab/sample-app          # about 1.5 minutes
```

The deploy job pushes `deploy/sample-app` to `alice-lab/deployment`; its
`promote` workflow opens and merges the pull request `deploy: sample-app <sha>`,
which sets `newName`/`newTag` in `apps/sample-app/kustomization.yaml`
(`gh pr list -R alice-lab/deployment --state merged`).

A new package is **private**, whatever the repository's visibility. Make it
public once: github.com/orgs/alice-lab/packages/container/sample-app/settings
→ Danger Zone → **Change visibility** → Public → type `sample-app` → confirm.
(If Public is greyed out, step 1's package setting is still closed.) It stays
public for every later version.

### 5. Point the lab at your deployment repository

`[apps] repo_url` is set since step 1; now that the repository exists:

```sh
./lab apps     # also done by every ./lab up
```

This creates the Argo CD ApplicationSet `apps`; `apps/sample-app/` becomes the
Application `app-sample-app` in namespace `sample-app`. Then:

```sh
kubectl --context k3d-k8s-lab -n argocd get application app-sample-app   # Synced Healthy
curl --cacert ~/.local/share/k8s-lab/ca/ca.crt https://sample-app.127.0.0.1.nip.io/
# {"service":"sample-app","version":"<sha>"}
```

On Windows, add `--ssl-no-revoke` (see the README, "Windows").

### 6. The loop: a pull request to a running change

```sh
gh repo clone alice-lab/sample-app && cd sample-app
git switch -c feat/greeting
# edit main.go
go test ./...
git commit -am "feat: greeting" && git push -u origin feat/greeting
gh pr create --fill
gh pr checks --watch                 # test, image: about 1.5 minutes
gh pr merge --squash --delete-branch
```

The merge runs CI on `main` (about 1.5 minutes), which proposes the new image;
`promote` merges `deploy: sample-app <sha>` in `deployment`; Argo CD notices it
within its 3-minute poll, and the version in the reply changes. To skip the
wait:

```sh
kubectl --context k3d-k8s-lab -n argocd annotate application app-sample-app \
  argocd.argoproj.io/refresh=normal --overwrite
```

Rolling back is a pull request too: `git revert` the `deploy:` commit in
`deployment`. For a manual gate, as for production, set
`gh variable set AUTO_MERGE --body false -R alice-lab/deployment`: the
`deploy:` pull requests then wait until someone merges them.

### Track B: private repositories and your own runners

```sh
gh repo edit alice-lab/sample-app --visibility private --accept-visibility-change-consequences
gh repo edit alice-lab/deployment --visibility private --accept-visibility-change-consequences
gh auth refresh -h github.com -s admin:org     # registering org runners needs it
./lab runner                                    # one runner container; --count 3 for more
gh variable set RUNS_ON --body self-hosted -R alice-lab/sample-app
```

and in `lab.local.ini` add `auth = deploy-key` under `[apps]`, then `./lab apps`.
It makes an SSH key in `~/.local/share/k8s-lab/deploy-keys/`, adds its public
half to `deployment` as a **read-only** deploy key (*k8s-lab Argo CD (<host>)*),
and gives Argo CD the private half, which reads that one repository and writes
nothing. (`auth = gh` also works, but copies your own `gh` token into the
cluster, which can do whatever you can on GitHub.) The `admin:org` scope above
stays in your `gh` on this machine, for registering runners; it never reaches
the cluster.

Set `RUNS_ON` **on the repository**, not on the organization. On a free
organization, private repositories do not get organization variables or
secrets: `gh variable set --org … --visibility private` succeeds and the API
even lists the variable for the repository, but runs never see it, and the
jobs quietly go to GitHub-hosted runners. (Observed in the demo run; the same
holds for organization secrets, which is why `./lab deploy-key` sets a
repository secret.)

The runner is a Linux container named `k8s-lab-runner-<host>` with labels
`self-hosted,linux,lab` (GitHub adds the architecture, e.g. `ARM64`).
`./lab runner-status` shows it, `./lab stop`/`start` stop and start it with the
lab, `./lab runner-remove` deregisters it. Jobs reach your Docker through the
socket, so the image build runs on your laptop.

Images: a package made public in step 4 stays public when the repository turns
private, so the cluster still pulls it. Pulling a private image needs an image
pull secret, which is not automated yet; that is a lab of its own (registry
credentials in Vault, delivered by ESO).

Back to Track A: make both repositories public, `gh variable delete RUNS_ON -R
alice-lab/sample-app`, remove `auth = deploy-key` from `[apps]` and run `./lab apps`
(it deletes the key from the cluster; `gh repo deploy-key list -R alice-lab/deployment`
and `delete` remove it from GitHub), and `./lab runner-remove`. Emptying
`[apps] repo_url` and running `./lab apps` disconnects the lab from the
repository: the ApplicationSet, the AppProject and the credential go, the apps'
namespaces stay.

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

Keycloak and OpenFGA come with branch `keycloak-openfga` of k8s-lab
([README](../README.md#keycloak-and-openfga)).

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
| App CI | `sample-app/.github/workflows/ci.yml` | pull request: test, image build; main: test → image → propose on `deploy/<app>`; `RUNS_ON` picks the runner |
| CI → deployment | deploy key, one per app | `./lab deploy-key <app>`; secret `DEPLOY_KEY` in the app repo; writes any branch but `main`, which is protected |
| Promotion | `deployment/.github/workflows/promote.yml` | `deploy/<app>` → pull request `deploy: <app> <tag>`, merged unless `AUTO_MERGE=false` |
| Rules | ruleset *protect main* | `./lab protect <repo>…`: pull request only, squash, required checks |
| Images | GHCR `ghcr.io/<org>/<app>` | public package for Track A |
| Runners | containers `k8s-lab-runner-<host>[-N]` | `./lab runner`, registered to `[github] org`, refuse public-repo groups |
| TLS for apps | cert-manager `local-ca` ClusterIssuer | annotate the Ingress, as `apps/sample-app/ingress.yaml` does |

## Troubleshooting

- **`app-sample-app` Degraded, pods in `ImagePullBackOff`:**
  `kubectl --context k3d-k8s-lab -n sample-app describe pod` says why.
  - *401/403 or not found*: the package is still private (step 4).
  - *no match for platform in manifest*: the image was built for one
    architecture only; the template builds `linux/amd64,linux/arm64`, keep it.
  - image `ghcr.io/denyall-dev/sample-app:latest`: the template's placeholder;
    CI has not deployed yet (steps 3 and 4).
- **`CreateContainerConfigError` … *image has non-numeric user*:** `runAsNonRoot`
  needs a numeric `USER` in the image or `runAsUser` in the pod; the templates
  set 65532 in both.
- **The deploy job says "No DEPLOY_KEY secret":** run `./lab deploy-key sample-app`.
- **`./lab deploy-key` says deploy keys are turned off:** step 1.
- **`deploy/sample-app` exists but no `deploy:` pull request:** the `promote`
  run in `deployment` says why: Actions may not create pull requests (step 1),
  the image is not in `ghcr.io/<org>`, or the tag is `latest` or malformed.
- **A `deploy:` pull request stays open:** `AUTO_MERGE` is `false`, or a rule
  requires a review or a check; merge it yourself (`gh pr merge --squash`).
- **`./lab protect` says the repository is private:** a free organization has
  rulesets on public repositories only.
- **A push to main is rejected with GH013:** that is the ruleset; open a pull request.
- **Public is greyed out in the package's Change visibility:** step 1, public packages.
- **The deploy job fails to push `deploy/sample-app`:** the key lacks write
  access or is on another repository; run `./lab deploy-key sample-app` again.
- **No `app-…` Applications:** `[apps] repo_url` is empty or wrong; fix it and
  run `./lab apps`. A private repository needs `auth = deploy-key` under `[apps]`.
- **A new version takes minutes to appear:** Argo CD polls every 3 minutes;
  see step 6 to refresh now.
- **`./lab runner` refuses:** it needs `gh auth refresh -s admin:org`, and the
  Default runner group must not allow public repositories.
- **Jobs run on GitHub-hosted runners despite `RUNS_ON`:** the variable is set
  on the organization; set it on the repository (Track B).
- **Jobs wait for a runner forever:** `RUNS_ON` is `self-hosted` but no runner
  is online (`./lab runner-status`), or the repository is public and the
  runner group does not allow it, which is the point.
