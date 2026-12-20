# k8s-lab

One command brings up a local Kubernetes security lab in Docker: a k3d cluster,
Argo CD, and a platform synced from this repository by GitOps (cert-manager,
PostgreSQL via CloudNativePG, Vault and External Secrets Operator), all on
HTTPS with a local CA. It is the environment for the hands-on labs on
[denyall.dev](https://denyall.dev).

Keycloak (OIDC) and OpenFGA (authorization) are on branch
[`keycloak-openfga`](#keycloak-and-openfga), for the labs that need them.

```sh
git clone https://github.com/denyall-dev/k8s-lab && cd k8s-lab
./lab up
```

## What this lab is for

Not only a cluster to experiment with Kubernetes. Together with a free GitHub
organization it is a complete delivery pipeline you own end to end: you merge a
pull request, your app's CI builds and publishes an image and proposes it to
your GitOps repository, where it becomes a pull request too, and Argo CD in the
lab deploys it, next to a platform with a secrets manager, a database and TLS
from a local CA. That is enough to learn the whole path, from writing and testing a
service, through continuous delivery, to securing every step (DevSecOps).
Setup and a map of topics: **[docs/cicd.md](docs/cicd.md)**; templates
[sample-app](https://github.com/denyall-dev/sample-app) and
[deployment](https://github.com/denyall-dev/deployment).

Use it for:

- **Development and CI.** A service with tests, a small non-root image,
  GitHub Actions on hosted or on your own self-hosted runners (`./lab runner`).
- **Continuous delivery and GitOps.** Every push ends up running in the lab:
  Argo CD sync, drift and self-heal, rollbacks with `git revert`, promotion
  between environments.
- **DevSecOps.** Secret scanning, dependency and image scanning, SBOMs,
  signing with cosign, admission policies that only let signed images in, and
  attacks on the pipeline itself: poisoned pull requests, over-broad tokens,
  a compromised self-hosted runner.

- **Identity, OIDC and authorization**, on branch
  [`keycloak-openfga`](#keycloak-and-openfga). Keycloak issues tokens at the
  same HTTPS URL for the browser and for pods, so issuer checks, audience
  checks and JWKS rotation behave as in production. OpenFGA with OIDC
  authentication adds relationship-based access control (ReBAC). Labs: OIDC
  login for a service, client credentials, token exchange, workload identity,
  authorization models and the checks a service makes with them.
- **Secrets.** Vault (KV v2, Kubernetes auth) and External Secrets Operator:
  secret delivery without the Vault agent, least-privilege policies, what a
  sealed Vault or a broken store looks like, rotation.
- **TLS and PKI.** cert-manager with a local CA: issuing certificates for
  ingresses and services, trust distribution to pods (`lab-ca` store), mTLS
  experiments.
- **Supply chain of the platform itself.** Argo CD syncs the platform from
  Git too: sync waves, what an attacker with write access to the repo can do.
- **Databases.** One PostgreSQL via CloudNativePG with per-service roles:
  credentials from Vault, TLS to the database, least-privilege roles.
- **Scheduling and node topics**, with `agents` set (see
  [Multi-node](#multi-node)): spreading and anti-affinity, taints, drains,
  DaemonSets, NetworkPolicy between pods on different nodes.

What it is not for: anything that needs a real machine per node, such as
kernel or sysctl hardening, kubelet and etcd configuration, control-plane
flags, CIS benchmarks of a kubeadm cluster, or CKA/CKS-style node tasks. All
k3d nodes are containers sharing one Docker VM kernel. For those, use
[k8s-vm-lab](https://github.com/denyall-dev/k8s-vm-lab).

## Prerequisites

- Docker with **at least 6 GB of memory** (Docker Desktop: Settings → Resources; 8 GB recommended)
- `k3d`, `kubectl`, `helm`, `openssl`, and Python 3.9+ (macOS's built-in `python3` is enough; no pip packages)
- Free host ports 80 and 443, and 6550 on 127.0.0.1 (the Kubernetes API)

On macOS: `brew install k3d kubectl helm`.

### Windows (Docker Desktop)

`./lab` runs natively on Windows 10/11 x64, from Git Bash (`./lab up`) or PowerShell
(`.\lab up`, through `lab.cmd`), against Docker Desktop on its WSL2 backend.

Install everything with winget, in PowerShell:

1. WSL2, which Docker Desktop runs on, from an **administrator** PowerShell, then reboot:

   ```powershell
   wsl --install --no-distribution
   ```

   If that only answers "The Windows Subsystem for Linux is not installed", turn the features
   on and install WSL's package instead, then reboot:

   ```powershell
   dism.exe /online /enable-feature /featurename:Microsoft-Windows-Subsystem-Linux /all /norestart
   dism.exe /online /enable-feature /featurename:VirtualMachinePlatform /all /norestart
   winget install -e Microsoft.WSL
   ```

2. The tools:

   ```powershell
   winget install -e Python.Python.3.12 Git.Git Docker.DockerDesktop k3d.k3d Kubernetes.kubectl Helm.Helm
   ```

   From an administrator shell winget refuses per-user packages ("not permitted from an
   administrator context"); add `--scope machine`, or run it from a normal shell.

3. Open a **new** terminal (winget changes `PATH`), start Docker Desktop once and accept its
   terms, and check: `docker info`, `k3d version`, `kubectl version --client`, `helm version`.

4. Before cloning, keep the repository's LF line endings:

   ```powershell
   git config --global core.autocrlf false
   ```

`./lab up` names any tool still missing, with the winget command that installs it.

- Python from python.org (the winget package), not the Microsoft Store `python3` alias:
  `./lab` tries `python3` and then `python`, and the alias only opens the Store.
- `openssl` comes with Git for Windows. Git Bash has it on `PATH`; from PowerShell `./lab`
  finds it next to `git`.
- Docker's memory is the WSL2 VM's. By default WSL2 gets half of the machine's RAM; if
  `docker info` reports less than `min_docker_memory_gb` (6 GB), raise it in
  `%UserProfile%\.wslconfig` and run `wsl --shutdown`, then start Docker Desktop again:

  ```ini
  [wsl2]
  memory=10GB
  ```

- Ports 80 and 443 must be free on Windows: stop IIS (`W3SVC`) or anything else listening there.
  The Kubernetes API is on 127.0.0.1:6550, below the range Hyper-V and WSL reserve ports in
  (`netsh interface ipv4 show excludedportrange protocol=tcp`).
- `*.127.0.0.1.nip.io` needs a DNS server that answers with a loopback address. Some routers
  and corporate resolvers drop such answers (DNS rebinding protection); `nslookup
  vault.127.0.0.1.nip.io` then fails. Use another resolver (for example 1.1.1.1) or add
  the hosts to `C:\Windows\System32\drivers\etc\hosts` from an administrator editor:
  `127.0.0.1 vault.127.0.0.1.nip.io argocd.127.0.0.1.nip.io`.
  Pods are not affected: CoreDNS answers for the domain itself.
- `./lab trust-ca` adds the CA to the current user's Root store (`certutil -user`, no
  administrator); Windows shows a security warning to confirm. Edge and Chrome use that
  store; Firefox needs the file imported by hand.
- `curl` on Windows (Windows' own `curl.exe`, and the one in Git Bash) uses Schannel,
  which also asks whether a certificate was revoked. The lab CA publishes no revocation
  list, so `curl --cacert ...` fails with "the revocation status is unknown". Add
  `--ssl-no-revoke`.
- State (secrets, CA, Vault's unseal key) is in `%UserProfile%\.local\share\k8s-lab`.
  Mode `0600` means nothing on Windows; the file is private because the user profile is.

## Use

```sh
./lab up          # create everything, wait for it, verify it (~10 min the first time)
./lab trust-ca    # once per machine: trust the local root CA so browsers accept the certificates
./lab untrust-ca  # remove it from this machine's trust store again
./lab creds       # Argo CD and Vault credentials
./lab status      # Argo CD sync/health per component, and whether Vault is sealed
./lab version     # this checkout's release, and the platform revision it deploys
./lab verify      # re-run the end-to-end checks
./lab stop / start   # start also unseals Vault
./lab unseal      # unseal Vault after a pod or Docker restart
./lab down        # delete the cluster; secrets and CA are kept for the next `up`
./lab down --purge

# CI/CD with your GitHub organization (docs/cicd.md)
./lab apps                 # Argo CD ApplicationSet for [apps] repo_url
./lab protect <repo>...    # main of your repositories: pull requests only, squash, required checks
./lab deploy-key <app>     # let <app>'s CI propose images to your deployment repository
./lab runner [--count N]   # self-hosted runners for [github] org, as containers
./lab runner-status
./lab runner-remove
```

Endpoints, with the default domain:

| Service | URL |
| --- | --- |
| Vault | https://vault.127.0.0.1.nip.io (UI login: root token from `./lab creds`) |
| Argo CD | https://argocd.127.0.0.1.nip.io |

The same URLs work from inside the cluster: CoreDNS rewrites `*.<domain>` to the
ingress, so a pod reaches a service at the URL a browser uses, with the same certificate.

### The local CA

`./lab up` creates a root CA in `~/.local/share/k8s-lab/ca` and gives its key to
cert-manager (Secret `cert-manager/local-ca`), which signs the lab's certificates.
`./lab trust-ca` makes this machine trust it. Then anything signed with that key is
accepted here, so whoever can read the key (your state directory, or Secrets in
namespace `cert-manager`) could sign certificates your browser accepts.

A CA created by `./lab` carries X.509 name constraints: it can sign only for
`[lab] domain` and 127.0.0.0/8. A browser or tool rejects anything else it
signs, whoever holds the key. The domain is fixed when the CA is created.

- Remove the trust: `./lab untrust-ca` (Firefox: remove it there by hand).
  `./lab down --purge` does this before deleting the files.
- A CA created by an earlier release has no constraints (`./lab up` warns), and
  neither does one made for another domain. To replace it: `./lab untrust-ca`,
  `./lab down`, delete `~/.local/share/k8s-lab/ca`, `./lab up`, `./lab trust-ca`.
  `down` deletes the cluster, including Vault's data.
- Not trusting it at all also works: pass the file to tools (`curl --cacert`), or
  import it into a separate browser profile.

### Secrets for your app

An app in namespace `<ns>` reads Vault's `secret/apps/<ns>/*` and nothing else.
Write a value (Vault UI, or `vault kv put -mount=secret apps/sample-app/db password=...`
with the root token from `./lab creds`), then put these next to the app's manifests:

```yaml
apiVersion: v1
kind: ServiceAccount
metadata:
  name: vault-reader          # the name the store logs in as; no pod needs to use it
automountServiceAccountToken: false
---
apiVersion: external-secrets.io/v1
kind: ExternalSecret
metadata:
  name: db
spec:
  secretStoreRef: { kind: ClusterSecretStore, name: vault-apps }
  target: { name: db }
  data:
    - secretKey: password
      remoteRef: { key: apps/sample-app/db, property: password }
```

ESO logs in to Vault as `vault-reader` of the ExternalSecret's own namespace, and
Vault's policy `apps-read` is templated on that namespace, so an ExternalSecret in
`billing` that asks for `apps/sample-app/db` gets *permission denied*. `./lab verify`
checks both sides. The store `vault` is the platform's own (`secret/lab/*`, namespace
`default` only).

### Keycloak and OpenFGA

Branch `keycloak-openfga` is `main` plus Keycloak (operator and server, realm `lab`)
and OpenFGA (OIDC authentication against realm `lab`), with their databases in
PostgreSQL, and `verify` checks for both. Its `lab.ini` points Argo CD at that branch:

```sh
git checkout keycloak-openfga
./lab up          # on an existing cluster: adds Keycloak and OpenFGA
```

It adds https://keycloak.127.0.0.1.nip.io and https://openfga.127.0.0.1.nip.io.
`git checkout main && ./lab up` removes them again. What stays: their empty
namespaces, the Keycloak CRDs, and their databases and roles in PostgreSQL
(CloudNativePG keeps a database when its `Database` resource is deleted). A cluster made from that
branch before it deleted on removal (or from v0.2.0 or older) keeps them running
instead: `./lab down && ./lab up` gives a clean cluster.

## Configuration

[`lab.ini`](lab.ini) holds the defaults: cluster name, domain, the repository
Argo CD syncs the platform from, and pinned versions. Override per machine in
`lab.local.ini` (git-ignored) or with `LAB_<SECTION>_<KEY>` environment variables.

Argo CD reads the platform from GitHub, not from your disk. To change it, fork
this repository, push your branch, and point the lab at it:

```ini
# lab.local.ini
[platform]
repo_url = https://github.com/<you>/k8s-lab.git
revision = my-branch
# auth = deploy-key   # if the fork is private: Argo CD reads it with a read-only deploy key
```

### Multi-node

By default the cluster has one node. For labs about scheduling, drains or
cross-node networking, add worker nodes (k3d agents):

```ini
# lab.local.ini
[lab]
agents = 2
```

or `LAB_LAB_AGENTS=2 ./lab up`. The count applies when the cluster is created,
so change it and run `./lab down && ./lab up`. Each agent is another k3s
container, roughly 0.5 GB more of Docker's memory.

Things to try with agents. `./lab` never changes your current kubectl
context, so every command names the lab's (`k3d-k8s-lab`, with the default
`cluster_name`); without it, `cordon` and `drain` would act on whatever
cluster your kubeconfig points at:

```sh
alias k='kubectl --context k3d-k8s-lab'           # PowerShell: function k { kubectl --context k3d-k8s-lab @args }
k get nodes                                        # k3d-k8s-lab-server-0, -agent-0, -agent-1
k get pods -A -o wide                              # which node each pod runs on
k cordon k3d-k8s-lab-agent-0                       # no new pods there
k drain k3d-k8s-lab-agent-0 --ignore-daemonsets --delete-emptydir-data
docker stop k3d-k8s-lab-agent-1                    # a node "fails"; watch the pods
docker start k3d-k8s-lab-agent-1
```

What happens with the default platform (checked with `agents = 2`):

- **Drain the node running Postgres:** the drain does not finish. CloudNativePG
  sets a PodDisruptionBudget (`postgres/pg-primary`) that forbids evicting the
  only instance, so `k drain` retries until its timeout. Run
  `k uncordon <node>` to undo, or add Postgres instances first.
- **Stop the node running Vault** (`docker stop`): the node turns `NotReady`
  after about 50 s. Start it again and Vault's pod restarts **sealed**, so
  `./lab unseal` is needed before secrets sync again; `./lab verify` then
  passes.

Persistent volumes use k3s's `local-path` storage, which keeps the data on one
node: a pod with a volume (Postgres, Vault) cannot move to another node and
waits for its node to come back.

## Layout

| Path | What it is |
| --- | --- |
| `lab`, `lab.cmd`, `labenv/` | The `./lab` command (Python standard library only) |
| `platform/root/` | App-of-apps Helm chart; the root Application created by `./lab up` renders it |
| `platform/infra/<component>/` | Values or a small chart per component |
| `docs/cicd.md` | CI/CD with a free GitHub organization |
| `tests/` | `python3 -m unittest discover tests` |

Sync order:

| Wave | Applications |
| --- | --- |
| -2 | cert-manager, cloudnative-pg, external-secrets (operators and CRDs) |
| -1 | cert-manager-issuers |
| 0 | postgres, vault |
| 1 | secret-store |

## What `up` does

1. Checks tools and Docker memory.
2. Creates the k3d cluster (k3s pinned in `lab.ini`) with host ports 80/443 on its load balancer.
3. Adds the CoreDNS rewrite for `*.<domain>`.
4. Creates per-machine secrets and the root CA, generated once into `~/.local/share/k8s-lab` and reused: the CA cert-manager signs with, and a CA-only copy of it for pods.
5. Installs Argo CD with Helm and creates the `root` Application pointing at `platform/` in the configured repository.
6. Waits until every Application is Synced and Healthy.
7. Initializes Vault on the first run (unseal key and root token go to `~/.local/share/k8s-lab/vault-init.json`, mode 0600), unseals it on every run, and with the root token creates the KV v2 mount `secret/`, Kubernetes auth, the `external-secrets` role and policy the platform's `ClusterSecretStore` `vault` logs in with (`secret/lab/*`), and the `apps` role and namespace-templated policy of `vault-apps` (`secret/apps/<namespace>/*`). Every Vault step is idempotent.
8. Runs `verify`: the host and a pod reach `https://vault.<domain>` with the lab CA and see the same certificate, Vault unsealed, the store Ready, one `ExternalSecret` synced from Vault, and two throwaway namespaces: one reads its own app secret, the other is refused it.

Data lives in the cluster's volumes: it survives `stop`/`start` and reboots, and is deleted by `down`.

Vault comes back sealed after every restart of its pod (including a Docker restart).
Argo CD still shows it Healthy, secrets stop syncing and Vault logins fail with 503.
`./lab status` says when Vault is sealed; `./lab unseal` (or `start`/`up`) unseals it.
Nothing unseals it automatically: that would need the unseal key inside the cluster.
If Vault is initialized but `vault-init.json` does not match it, `./lab` refuses to use it
rather than trust a Vault somebody else initialized; `./lab down && ./lab up` recreates it.

Ports 80 and 443 listen on 127.0.0.1 only (`[lab] listen` in `lab.ini`). With
`listen = 0.0.0.0` other machines on your network reach the lab, and until the
first `up` initializes Vault (the few minutes Argo CD is syncing) anyone there
could initialize it first; the guard above turns that into a `down`/`up`, not a
takeover. A cluster created by an earlier release listens on every interface: `./lab up`
warns, and `./lab down && ./lab up` applies the setting.

Local-lab trade-offs, on purpose: the root token is kept and reused by `up`/`start`
rather than revoked after bootstrap, and `./lab creds` prints it for the UI.

## Versions and releases

Releases follow [semantic versioning](https://semver.org) and are made by
[release-please](https://github.com/googleapis/release-please). Each
[release](https://github.com/denyall-dev/k8s-lab/releases) lists what changed and
a table of every component version it deploys; [CHANGELOG.md](CHANGELOG.md)
has the whole history.

| Version part | Changes when | Commit prefix |
| --- | --- | --- |
| patch `0.1.x` | fixes, documentation, component updates that need nothing from you | `fix:` `docs:` `deps:` |
| minor `0.x.0` | a new component, command or topic; until 1.0 also breaking changes | `feat:`, breaking: `feat!:` |
| major `x.0.0` | from 1.0 on: a change that needs a new `lab.ini` or a rebuilt cluster | `feat!:` / `BREAKING CHANGE:` |

To use a release: `git checkout v0.1.0`. The lab then also deploys the platform
of that release: `./lab version` shows which (with `revision` empty in
`lab.ini`, the default).

Changes come in as pull requests, squash-merged, so each PR title becomes one
commit on `main` and one line in the release notes. Titles follow
[Conventional Commits](https://www.conventionalcommits.org) (`feat: …`,
`fix: …`, `docs: …`, `deps: …`), which a check enforces. How to contribute:
[CONTRIBUTING.md](CONTRIBUTING.md).

## Which lab when

Two labs, same idea (a platform from Git, secrets from Vault), different depth.
Rule of thumb: start with **k8s-lab**; take **k8s-vm-lab** when the topic is
the nodes or the control plane themselves.

| You want to learn or show | k8s-lab (k3d in Docker) | k8s-vm-lab (kubeadm on VMs) |
| --- | --- | --- |
| A full CI/CD pipeline with a free GitHub org: code → CI → image → GitOps → running app | **yes**, wired: `./lab apps`, `deploy-key`, `runner` ([docs/cicd.md](docs/cicd.md)) | Argo CD is there, the pipeline is not wired |
| DevSecOps on that pipeline: scanning, SBOM, signing, admission policies, attacks on CI | **yes** | possible, more manual |
| Identity and authorization: OIDC, token exchange, workload identity, OpenFGA | **yes**, branch `keycloak-openfga`, HTTPS | no Keycloak/OpenFGA |
| Secrets: Vault + External Secrets | yes | yes |
| TLS and PKI: cert-manager, local CA, mTLS | **yes** | HTTP only |
| Scheduling, drains, node failure, NetworkPolicy across nodes | yes, with `agents` (nodes are containers) | **yes**, real VMs |
| kubelet, API server, etcd flags; audit logs; encryption at rest; kube-bench | no | **yes** |
| Kernel, AppArmor/seccomp, containerd, what a privileged pod reaches on a host | no (one shared kernel) | **yes** |
| Load balancer, NFS, a database outside the cluster | no | **yes** (HAProxy, NFS, PostgreSQL VMs) |
| Metrics and alerts: Prometheus, Grafana | no | **yes** |
| CKA/CKS practice: kubeadm upgrade, etcd restore, broken node | no | **yes** |
| A talk or workshop demo on a laptop | **yes**: about 40 s from stopped to ready | slow: minutes, `sudo` after each VM restart |

What they cost on an Apple Silicon Mac, idle:

| | k8s-lab | k8s-vm-lab |
| --- | --- | --- |
| RAM | Docker Desktop with ≥ 6 GB; measured 7.4 GB in its VM (one node) | about 11 GB for four VMs |
| CPU | about 0.4 core | about 1 core |
| Disk | about 2 GB | about 18 GB |
| First start | about 8 minutes, one command | about 10 minutes, Terraform, `sudo` |
| Needs | Docker | Multipass (or Vagrant/VirtualBox), Terraform, `sudo` |

## License

[Apache-2.0](LICENSE)
