"""Configuration: lab.ini, then lab.local.ini, then LAB_<SECTION>_<KEY> env vars."""
import configparser
import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Config:
    cluster_name: str
    domain: str
    repo_url: str
    revision: str
    repo_path: str
    repo_auth: str
    state_dir: Path
    agents: int
    min_docker_memory_gb: int
    keycloak_admin_user: str
    keycloak_admin_password: str
    k3s_image: str
    github_org: str
    apps_repo_url: str
    apps_revision: str
    apps_path: str
    apps_auth: str
    runner_image: str
    runner_labels: str
    runner_count: int
    argocd_chart: str

    @property
    def context(self) -> str:
        return f"k3d-{self.cluster_name}"

    @property
    def ca_dir(self) -> Path:
        return self.state_dir / "ca"

    def host(self, service: str) -> str:
        return f"{service}.{self.domain}"


def load() -> Config:
    parser = configparser.ConfigParser()
    parser.read([ROOT / "lab.ini", ROOT / "lab.local.ini"])

    def get(section: str, key: str) -> str:
        env = os.environ.get(f"LAB_{section}_{key}".upper())
        return env if env is not None else parser.get(section, key)

    return Config(
        cluster_name=get("lab", "cluster_name"),
        domain=get("lab", "domain"),
        repo_url=get("platform", "repo_url"),
        revision=get("platform", "revision"),
        repo_path=get("platform", "path"),
        repo_auth=get("platform", "auth").strip().lower(),
        state_dir=Path(os.path.expanduser(get("lab", "state_dir"))),
        agents=int(get("lab", "agents")),
        min_docker_memory_gb=int(get("lab", "min_docker_memory_gb")),
        keycloak_admin_user=get("keycloak", "admin_user"),
        keycloak_admin_password=get("keycloak", "admin_password"),
        k3s_image=get("versions", "k3s_image"),
        github_org=get("github", "org").strip(),
        apps_repo_url=get("apps", "repo_url").strip(),
        apps_revision=get("apps", "revision"),
        apps_path=get("apps", "path"),
        apps_auth=get("apps", "auth").strip().lower(),
        runner_image=get("runner", "image"),
        runner_labels=get("runner", "labels"),
        runner_count=int(get("runner", "count")),
        argocd_chart=get("versions", "argocd_chart"),
    )
