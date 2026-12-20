"""Cluster lifecycle: k3d, in-cluster DNS, secrets, Argo CD and the GitOps hand-off."""
import base64
import json
import re
import time
from typing import Dict, List, Optional

from . import repo_access, secrets, trust
from .config import Config
from .sh import Kube, LabError, info, out, require_tools, run, step

# Without this Argo CD reports every child Application as Healthy immediately,
# so sync waves in the app-of-apps would not wait for operators and CRDs.
APPLICATION_HEALTH = """
hs = {}
hs.status = "Progressing"
hs.message = ""
if obj.status ~= nil and obj.status.health ~= nil then
  hs.status = obj.status.health.status
  if obj.status.health.message ~= nil then
    hs.message = obj.status.health.message
  end
end
return hs
"""


def preflight(cfg: Config) -> None:
    step("Checking prerequisites")
    github = cfg.repo_auth != "none" or (cfg.apps_repo_url and cfg.apps_auth != "none")
    require_tools("docker", "k3d", "kubectl", "helm", "openssl", *(["gh"] if github else []))
    # Docker Desktop that is starting or stuck answers `docker info` slowly or never.
    if run(["docker", "info"], check=False, timeout=60).returncode != 0:
        raise LabError("Docker is not running. Start Docker Desktop (or your Docker engine) and retry.")
    mem_gb = int(out(["docker", "info", "--format", "{{.MemTotal}}"])) / 2**30
    if mem_gb < cfg.min_docker_memory_gb:
        raise LabError(f"Docker has {mem_gb:.1f} GB of memory; the lab needs {cfg.min_docker_memory_gb} GB. "
                       "Raise it in Docker Desktop > Settings > Resources.")
    if github and run(["gh", "auth", "status"], check=False).returncode != 0:
        raise LabError("A private repository ([platform] or [apps] auth) needs the GitHub CLI logged in: "
                       "run `gh auth login`.")
    info(f"docker {mem_gb:.1f} GB, tools present")


def _cluster(cfg: Config) -> Optional[dict]:
    clusters = json.loads(out(["k3d", "cluster", "list", "-o", "json"]))
    return next((c for c in clusters if c["name"] == cfg.cluster_name), None)


def cluster_exists(cfg: Config) -> bool:
    return _cluster(cfg) is not None


def agent_count(cluster: dict) -> int:
    return sum(1 for n in cluster.get("nodes", []) if n.get("role") == "agent")


# Below the dynamic port range (49152 and up on Windows, 32768 and up on Linux).
API_PORT = 6550


def k3d_config(cfg: Config) -> dict:
    """k3d's cluster config (k3d reads YAML; JSON is valid YAML)."""
    if cfg.agents < 0:
        raise LabError(f"[lab] agents must be 0 or more, not {cfg.agents}")
    return {
        "apiVersion": "k3d.io/v1alpha5",
        "kind": "Simple",
        "metadata": {"name": cfg.cluster_name},
        "servers": 1,
        "agents": cfg.agents,
        "image": cfg.k3s_image,
        # Without this k3d publishes the API on a random port on all interfaces. On Windows
        # that port comes from the range Hyper-V and WSL reserve blocks in, so creation can
        # fail with "address already in use"; and the API is no one else's business.
        "kubeAPI": {"hostIP": "127.0.0.1", "hostPort": str(API_PORT)},
        # Without a host address Docker publishes on every interface: the whole network
        # would reach the lab. [lab] listen chooses; the default is this machine only.
        "ports": [
            {"port": f"{cfg.listen}:443:443", "nodeFilters": ["loadbalancer"]},
            {"port": f"{cfg.listen}:80:80", "nodeFilters": ["loadbalancer"]},
        ],
        "options": {
            "k3d": {"wait": True, "timeout": "300s"},
            "kubeconfig": {"updateDefaultKubeconfig": True, "switchCurrentContext": False},
        },
    }


def listen_address(cfg: Config) -> Optional[str]:
    """The host address the running cluster publishes port 443 on, e.g. 0.0.0.0."""
    result = run(["docker", "port", f"k3d-{cfg.cluster_name}-serverlb", "443/tcp"], check=False)
    lines = result.stdout.split() if result.returncode == 0 else []
    return lines[0].rsplit(":", 1)[0].strip("[]") if lines else None


def create_cluster(cfg: Config, kube: Kube) -> None:
    step(f"Creating k3d cluster {cfg.cluster_name} ({cfg.k3s_image}, 1 server, {cfg.agents} agents)")
    existing = _cluster(cfg)
    if existing:
        info("already exists")
        if agent_count(existing) != cfg.agents:
            info(f"it has {agent_count(existing)} agents, lab.ini asks for {cfg.agents}: "
                 "the count applies when the cluster is created (`./lab down && ./lab up`)")
        run(["k3d", "cluster", "start", cfg.cluster_name])
        bound = listen_address(cfg)
        if bound and bound != cfg.listen:
            info(f"WARNING: ports 80/443 listen on {bound}, lab.ini asks for {cfg.listen}: "
                 "the address applies when the cluster is created (`./lab down && ./lab up`)")
        return
    path = cfg.state_dir / "k3d.json"
    cfg.state_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(k3d_config(cfg), indent=2))
    run(["k3d", "cluster", "create", "--config", str(path)], capture=False)


def configure_dns(cfg: Config, kube: Kube) -> None:
    """Make https://<service>.<domain> resolve to the ingress from inside pods too.

    On the host the domain resolves to 127.0.0.1; inside a pod that would be the
    pod itself. k3s's CoreDNS imports *.override files from this ConfigMap.
    """
    step(f"Routing *.{cfg.domain} to the ingress inside the cluster")
    pattern = r"(.+)\." + re.escape(cfg.domain)
    override = (
        "rewrite stop {\n"
        f"  name regex {pattern} traefik.kube-system.svc.cluster.local\n"
        "  answer auto\n"
        "}\n"
    )
    kube.apply({
        "apiVersion": "v1", "kind": "ConfigMap",
        "metadata": {"name": "coredns-custom", "namespace": "kube-system"},
        "data": {"lab.override": override},
    })
    kube.kubectl("-n", "kube-system", "rollout", "restart", "deployment/coredns")
    kube.kubectl("-n", "kube-system", "rollout", "status", "deployment/coredns", "--timeout=300s")


def create_secrets(cfg: Config, kube: Kube) -> None:
    step("Creating per-developer secrets and the local CA")
    crt = secrets.ensure_ca(cfg)
    if not trust.constrained(crt):
        info("WARNING: the local CA was created by an earlier release and can sign for any name; "
             "README, \"The local CA\", says how to replace it")
    values = secrets.load_or_generate(cfg)
    current = kube.get_json("secret", "-n", "keycloak", "keycloak-bootstrap-admin")
    current = base64.b64decode(current["data"]["password"]).decode() if current else None
    password = secrets.keycloak_admin_password(cfg, values, current)
    if password == "admin" and not cfg.keycloak_admin_password:
        info("WARNING: Keycloak's admin password is still `admin` (created by an earlier release); "
             "`./lab down && ./lab up` gives it a generated one")
    kube.apply(*secrets.manifests(cfg, values, password))


def install_argocd(cfg: Config, kube: Kube) -> None:
    step(f"Installing Argo CD (chart {cfg.argocd_chart})")
    values = {
        "global": {"domain": cfg.host("argocd")},
        "redis": {"image": {"tag": cfg.argocd_redis_tag}},
        "configs": {
            "params": {"server.insecure": True},
            "cm": {"resource.customizations.health.argoproj.io_Application": APPLICATION_HEALTH},
        },
        "server": {"ingress": {
            "enabled": True,
            "ingressClassName": "traefik",
            "annotations": {"cert-manager.io/cluster-issuer": "local-ca"},
            "tls": True,
        }},
        "dex": {"enabled": False},
        "notifications": {"enabled": False},
    }
    path = cfg.state_dir / "argocd-values.json"
    path.write_text(json.dumps(values, indent=2))
    # Helm's own repositories and cache, not the user's: with --repo, helm still loads
    # every repository the user added, and one with a missing index fails the install.
    helm_home = cfg.state_dir / "helm"
    kube.helm("upgrade", "--install", "argocd", "argo-cd",
              "--repository-config", str(helm_home / "repositories.yaml"),
              "--repository-cache", str(helm_home / "cache"),
              "--repo", "https://argoproj.github.io/argo-helm", "--version", cfg.argocd_chart,
              "--namespace", "argocd", "--create-namespace",
              "--values", str(path), "--wait", "--timeout", "10m")


def connect_platform_repo(cfg: Config, kube: Kube) -> None:
    """Create the root Application, after the read access [platform] auth asks for."""
    step(f"Pointing Argo CD at {cfg.repo_url}@{cfg.revision} ({cfg.repo_path})")
    objects = repo_access.repository_secret(cfg, kube, "platform-repo", cfg.repo_url, cfg.repo_auth, "platform")
    repo_url = repo_access.argo_url(cfg.repo_url, cfg.repo_auth)
    objects.append({
        "apiVersion": "argoproj.io/v1alpha1", "kind": "Application",
        "metadata": {"name": "root", "namespace": "argocd"},
        "spec": {
            "project": "default",
            "destination": {"server": "https://kubernetes.default.svc", "namespace": "argocd"},
            "source": {
                "repoURL": repo_url,
                "targetRevision": cfg.revision,
                "path": f"{cfg.repo_path}/root",
                "helm": {"valuesObject": {
                    "repoURL": repo_url,
                    "targetRevision": cfg.revision,
                    "path": cfg.repo_path,
                    "domain": cfg.domain,
                }},
            },
            "syncPolicy": {"automated": {"prune": True, "selfHeal": True}},
        },
    })
    kube.apply(*objects)


# Namespaces of the platform and of Kubernetes itself, which no app may deploy into.
# keycloak and openfga are on branch keycloak-openfga; listing them here costs nothing.
PLATFORM_NAMESPACES = ["argocd", "cert-manager", "cnpg-system", "default", "external-secrets",
                       "keycloak", "kube-node-lease", "kube-public", "kube-system", "openfga",
                       "postgres", "vault"]


def apps_project(cfg: Config, repo_url: str = "") -> dict:
    """What an app from the deployment repository may do: only that repository, only its own
    namespace's resources, never a cluster-scoped one, never a platform namespace.

    Argo CD's `default` project allows every repository, namespace and kind: a change merged
    into the deployment repository could create a ClusterRoleBinding or replace Vault."""
    return {
        "apiVersion": "argoproj.io/v1alpha1", "kind": "AppProject",
        "metadata": {"name": "apps", "namespace": "argocd"},
        "spec": {
            "description": "Apps from [apps] repo_url: their own namespaces only.",
            "sourceRepos": [repo_url or cfg.apps_repo_url],
            "destinations": [{"server": "https://kubernetes.default.svc", "namespace": f"!{ns}"}
                             for ns in PLATFORM_NAMESPACES]
                            + [{"server": "https://kubernetes.default.svc", "namespace": "*"}],
            # CreateNamespace=true needs Namespace; nothing else cluster-scoped.
            "clusterResourceWhitelist": [{"group": "", "kind": "Namespace"}],
        },
    }


def connect_apps_repo(cfg: Config, kube: Kube) -> None:
    """One Argo CD Application per directory under [apps] path, if a deployment repository is set."""
    if not cfg.apps_repo_url:
        disconnect_apps_repo(kube)
        return
    step(f"Pointing Argo CD at your apps: {cfg.apps_repo_url}@{cfg.apps_revision} ({cfg.apps_path}/*)")
    objects = repo_access.repository_secret(cfg, kube, "apps-repo", cfg.apps_repo_url, cfg.apps_auth, "apps")
    repo_url = repo_access.argo_url(cfg.apps_repo_url, cfg.apps_auth)
    objects.append(apps_project(cfg, repo_url))
    objects.append({
        "apiVersion": "argoproj.io/v1alpha1", "kind": "ApplicationSet",
        "metadata": {"name": "apps", "namespace": "argocd"},
        "spec": {
            "goTemplate": True,
            "goTemplateOptions": ["missingkey=error"],
            "generators": [{"git": {
                "repoURL": repo_url,
                "revision": cfg.apps_revision,
                "directories": [{"path": f"{cfg.apps_path}/*"}],
            }}],
            "template": {
                "metadata": {"name": "app-{{.path.basename}}"},
                "spec": {
                    "project": "apps",
                    "source": {"repoURL": repo_url, "targetRevision": cfg.apps_revision,
                               "path": "{{.path.path}}"},
                    "destination": {"server": "https://kubernetes.default.svc",
                                    "namespace": "{{.path.basename}}"},
                    "syncPolicy": {"automated": {"prune": True, "selfHeal": True},
                                   "syncOptions": ["CreateNamespace=true"]},
                },
            },
        },
    })
    kube.apply(*objects)


def disconnect_apps_repo(kube: Kube) -> None:
    """[apps] repo_url emptied: remove what connect_apps_repo made, if anything.

    Deleting the ApplicationSet deletes its Applications; their workloads stay
    (the Applications carry no finalizer), in namespaces you can delete yourself."""
    if not kube.get_json("applicationset", "-n", "argocd", "apps"):
        return
    step("[apps] repo_url is empty: disconnecting Argo CD from your deployment repository")
    kube.kubectl("-n", "argocd", "delete", "applicationset", "apps", "--ignore-not-found")
    kube.kubectl("-n", "argocd", "delete", "appproject", "apps", "--ignore-not-found")
    kube.kubectl("-n", "argocd", "delete", "secret", "apps-repo", "--ignore-not-found")
    info("removed ApplicationSet apps, AppProject apps and any repository credential; "
         "the apps' namespaces and workloads are left as they were")


REFRESH = "argocd.argoproj.io/refresh"


def applications(kube: Kube) -> Dict[str, dict]:
    apps = kube.get_json("applications.argoproj.io", "-n", "argocd") or {"items": []}
    return {a["metadata"]["name"]: a for a in apps["items"]}


def state(app: dict) -> str:
    status = app.get("status", {})
    return "{}/{}".format(status.get("sync", {}).get("status", "?"), status.get("health", {}).get("status", "?"))


def app_states(kube: Kube) -> Dict[str, str]:
    return {name: state(a) for name, a in applications(kube).items()}


def settled(app: dict) -> bool:
    """Argo CD has done the refresh we asked for and is not syncing: its status is current.
    Argo CD removes the refresh annotation once it has compared the app with Git again."""
    return (REFRESH not in app["metadata"].get("annotations", {}) and "operation" not in app
            and app.get("status", {}).get("operationState", {}).get("phase") != "Running")


def request_refresh(kube: Kube, names: List[str]) -> None:
    if names:
        kube.kubectl("annotate", "-n", "argocd", "applications.argoproj.io", *names,
                     f"{REFRESH}=normal", "--overwrite")


def wait_for_platform(kube: Kube, timeout_s: int = 1200) -> None:
    """Wait until every platform Application is Synced/Healthy at the revision just applied.

    On an existing cluster each one is Synced/Healthy at the old revision until Argo CD notices
    the new one, so a state is trusted only after a refresh we asked for: first root's, which
    rewrites the children for a new revision or chart version, then each child's."""
    step("Waiting for Argo CD to sync the platform (first run pulls images; ~5-10 min)")
    deadline, last = time.time() + timeout_s, None
    expected = {"root", "cert-manager", "cert-manager-issuers", "cloudnative-pg",
                "postgres", "keycloak-operator", "keycloak", "openfga",
                # Healthy even while Vault is sealed and the store cannot log in;
                # vault.bootstrap fixes both after this wait.
                "external-secrets", "vault", "secret-store"}
    request_refresh(kube, ["root"])
    children_refreshed = False
    while time.time() < deadline:
        apps = applications(kube)
        states = {name: state(a) for name, a in apps.items()}
        if states != last:
            info("  ".join(f"{k}={v}" for k, v in sorted(states.items())))
            last = states
        root = apps.get("root")
        if root and settled(root) and states["root"].startswith("Synced/"):
            if not children_refreshed:
                # A child root has not created yet starts fresh and needs no refresh.
                request_refresh(kube, sorted(n for n in apps if n != "root"))
                children_refreshed = True
            elif expected <= apps.keys() and all(settled(apps[n]) and states[n] == "Synced/Healthy"
                                                 for n in expected):
                return
        time.sleep(10)
    pending: List[str] = sorted(n for n in expected if (last or {}).get(n) != "Synced/Healthy")
    raise LabError("Timed out waiting for: " + ", ".join(pending) +
                   "\nInspect with `./lab status` or the Argo CD UI.")
