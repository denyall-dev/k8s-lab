# k8s-lab

One command brings up a local Kubernetes security lab in Docker: a k3d cluster,
Argo CD, and a platform synced from this repository by GitOps (cert-manager,
PostgreSQL via CloudNativePG, Keycloak, OpenFGA, Vault and External Secrets
Operator), all on HTTPS with a local CA. It is the environment for the hands-on
labs on [denyall.dev](https://denyall.dev).

```sh
git clone https://github.com/denyall-dev/k8s-lab && cd k8s-lab
./lab up
```

## Prerequisites

- Docker with **at least 6 GB of memory** (Docker Desktop: Settings → Resources; 8 GB recommended)
- `k3d`, `kubectl`, `helm`, `openssl`, and Python 3.9+ (macOS's built-in `python3` is enough; no pip packages)
- Free host ports 80 and 443

On macOS: `brew install k3d kubectl helm`.

### Windows (Docker Desktop)

`./lab` runs natively on Windows 10/11 x64, from Git Bash (`./lab up`) or PowerShell
(`.\lab up`, through `lab.cmd`), against Docker Desktop on its WSL2 backend.

```powershell
winget install Python.Python.3.12 Git.Git Docker.DockerDesktop k3d.k3d Kubernetes.kubectl Helm.Helm
git config --global core.autocrlf false   # before cloning: keep the repository's LF line endings
```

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
- `*.127.0.0.1.nip.io` needs a DNS server that answers with a loopback address. Some routers
  and corporate resolvers drop such answers (DNS rebinding protection); `nslookup
  keycloak.127.0.0.1.nip.io` then fails. Use another resolver (for example 1.1.1.1) or add
  the hosts to `C:\Windows\System32\drivers\etc\hosts` from an administrator editor:
  `127.0.0.1 keycloak.127.0.0.1.nip.io openfga.127.0.0.1.nip.io vault.127.0.0.1.nip.io argocd.127.0.0.1.nip.io`.
  Pods are not affected: CoreDNS answers for the domain itself.
- `./lab trust-ca` adds the CA to the current user's Root store (`certutil -user`, no
  administrator); Windows shows a security warning to confirm. Edge and Chrome use that
  store; Firefox needs the file imported by hand.
- State (secrets, CA, Vault's unseal key) is in `%UserProfile%\.local\share\k8s-lab`.
  Mode `0600` means nothing on Windows; the file is private because the user profile is.

## Use

```sh
./lab up          # create everything, wait for it, verify it (~10 min the first time)
./lab trust-ca    # once per machine: trust the local root CA so browsers accept the certificates
./lab creds       # Keycloak, Argo CD and Vault credentials
./lab status      # Argo CD sync/health per component, and whether Vault is sealed
./lab verify      # re-run the end-to-end checks
./lab stop / start   # start also unseals Vault
./lab unseal      # unseal Vault after a pod or Docker restart
./lab down        # delete the cluster; secrets and CA are kept for the next `up`
./lab down --purge
```

Endpoints, with the default domain:

| Service | URL |
| --- | --- |
| Keycloak | https://keycloak.127.0.0.1.nip.io (realm `lab` is yours to add clients and users to) |
| OpenFGA API | https://openfga.127.0.0.1.nip.io (OIDC: a Keycloak token from realm `lab` with `aud` `openfga`) |
| Vault | https://vault.127.0.0.1.nip.io (UI login: root token from `./lab creds`) |
| Argo CD | https://argocd.127.0.0.1.nip.io |

The same URLs work from inside the cluster: CoreDNS rewrites `*.<domain>` to the
ingress, so a service validating Keycloak tokens uses the issuer URL a browser sees.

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
# auth = gh   # if the fork is private: Argo CD reads it with your `gh auth token`
```

## Layout

| Path | What it is |
| --- | --- |
| `lab`, `lab.cmd`, `labenv/` | The `./lab` command (Python standard library only) |
| `platform/root/` | App-of-apps Helm chart; the root Application created by `./lab up` renders it |
| `platform/infra/<component>/` | Values or a small chart per component |
| `tests/` | `python3 -m unittest discover tests` |

Sync order:

| Wave | Applications |
| --- | --- |
| -2 | cert-manager, cloudnative-pg, external-secrets (operators and CRDs) |
| -1 | cert-manager-issuers, keycloak-operator |
| 0 | postgres, vault |
| 1 | keycloak, openfga, secret-store |

## What `up` does

1. Checks tools and Docker memory.
2. Creates the k3d cluster (k3s pinned in `lab.ini`) with host ports 80/443 on its load balancer.
3. Adds the CoreDNS rewrite for `*.<domain>`.
4. Creates per-machine secrets and the root CA, generated once into `~/.local/share/k8s-lab` and reused: Postgres role passwords and the CA cert-manager signs with.
5. Installs Argo CD with Helm and creates the `root` Application pointing at `platform/` in the configured repository.
6. Waits until every Application is Synced and Healthy.
7. Initializes Vault on the first run (unseal key and root token go to `~/.local/share/k8s-lab/vault-init.json`, mode 0600), unseals it on every run, and with the root token creates the KV v2 mount `secret/`, Kubernetes auth, and the `external-secrets` role and policy the `ClusterSecretStore` logs in with. Every Vault step is idempotent.
8. Runs `verify`: same issuer and certificate from host and pod, OpenFGA refuses requests without a valid token, Vault unsealed, the store Ready, and one `ExternalSecret` synced from Vault.

Data lives in the cluster's volumes: it survives `stop`/`start` and reboots, and is deleted by `down`.

Vault comes back sealed after every restart of its pod (including a Docker restart).
Argo CD still shows it Healthy, secrets stop syncing and Vault logins fail with 503.
`./lab status` says when Vault is sealed; `./lab unseal` (or `start`/`up`) unseals it.
Nothing unseals it automatically: that would need the unseal key inside the cluster.
If Vault is initialized but `vault-init.json` does not match it, `./lab` refuses to use it
rather than trust a Vault somebody else initialized; `./lab down && ./lab up` recreates it.

Local-lab trade-offs, on purpose: the load balancer listens on all interfaces, so
until the first `up` initializes Vault (the few minutes Argo CD is syncing) anyone
on your network could initialize it first; the guard above turns that into a
`down`/`up`, not a takeover. The root token is kept and reused by `up`/`start`
rather than revoked after bootstrap, and `./lab creds` prints it for the UI.

## Heavier alternative

For a multi-node cluster on real VMs (kubeadm, HAProxy in front, Multipass or
Vagrant), see [k8s-vm-lab](https://github.com/denyall-dev/k8s-vm-lab).

## License

[Apache-2.0](LICENSE)
