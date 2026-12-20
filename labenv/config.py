"""Configuration: lab.ini, then lab.local.ini, then LAB_<SECTION>_<KEY> env vars."""
import configparser
import ipaddress
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .sh import LabError

ROOT = Path(__file__).resolve().parent.parent


def checkout_tag() -> str:
    """The release tag this checkout is exactly at, or "" (a branch, or no git at all)."""
    try:
        result = subprocess.run(["git", "-C", str(ROOT), "describe", "--tags", "--exact-match", "--match", "v*"],
                                capture_output=True, text=True, check=False)
    except OSError:
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def default_revision() -> str:
    """A release checkout deploys the platform of that release; anything else follows main."""
    return checkout_tag() or "main"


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
    listen: str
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
    argocd_redis_tag: str

    @property
    def context(self) -> str:
        return f"k3d-{self.cluster_name}"

    @property
    def ca_dir(self) -> Path:
        return self.state_dir / "ca"

    def host(self, service: str) -> str:
        return f"{service}.{self.domain}"


def load() -> Config:
    """lab.ini, lab.local.ini and LAB_* variables; any mistake in them is a LabError naming it."""
    try:
        return _load()
    except configparser.Error as err:
        raise LabError(f"lab.ini / lab.local.ini: {err}".replace("\n", " ")) from None


def _load() -> Config:
    parser = configparser.ConfigParser()
    parser.read([ROOT / "lab.ini", ROOT / "lab.local.ini"])

    def number(section: str, key: str, minimum: int = 0) -> int:
        value = get(section, key).strip()
        if not value.isdigit() or int(value) < minimum:
            raise LabError(f"[{section}] {key} must be a whole number of at least {minimum}, not {value!r} "
                           f"(lab.local.ini, or LAB_{section.upper()}_{key.upper()})")
        return int(value)

    def address(section: str, key: str) -> str:
        value = get(section, key).strip()
        try:
            ipaddress.ip_address(value)
        except ValueError:
            raise LabError(f"[{section}] {key} must be an IP address such as 127.0.0.1 or 0.0.0.0, "
                           f"not {value!r}") from None
        return value

    def get(section: str, key: str) -> str:
        env = os.environ.get(f"LAB_{section}_{key}".upper())
        return env if env is not None else parser.get(section, key)

    return Config(
        cluster_name=get("lab", "cluster_name"),
        domain=get("lab", "domain"),
        repo_url=get("platform", "repo_url"),
        revision=get("platform", "revision").strip() or default_revision(),
        repo_path=get("platform", "path"),
        repo_auth=get("platform", "auth").strip().lower(),
        state_dir=Path(os.path.expanduser(get("lab", "state_dir"))),
        agents=number("lab", "agents"),
        listen=address("lab", "listen"),
        min_docker_memory_gb=number("lab", "min_docker_memory_gb"),
        keycloak_admin_user=get("keycloak", "admin_user"),
        keycloak_admin_password=get("keycloak", "admin_password").strip(),
        k3s_image=get("versions", "k3s_image"),
        github_org=get("github", "org").strip(),
        apps_repo_url=get("apps", "repo_url").strip(),
        apps_revision=get("apps", "revision"),
        apps_path=get("apps", "path"),
        apps_auth=get("apps", "auth").strip().lower(),
        runner_image=get("runner", "image"),
        runner_labels=get("runner", "labels"),
        runner_count=number("runner", "count", 1),
        argocd_chart=get("versions", "argocd_chart"),
        argocd_redis_tag=get("versions", "argocd_redis_tag"),
    )
