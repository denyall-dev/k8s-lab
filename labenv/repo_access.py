"""How Argo CD reads a private GitHub repository: [platform] auth and [apps] auth.

none        a public repository; any Secret an earlier mode left is deleted.
deploy-key  an SSH key made for this repository, registered on it as a read-only
            deploy key. Argo CD holds that key and nothing else: it can read
            this one repository, and write none. The private key stays in
            state_dir/deploy-keys, so a recreated cluster reuses it.
gh          your own `gh auth token`, copied into the cluster. It can do whatever
            you can, on every repository you can reach: kept for compatibility,
            not recommended.
"""
import re
import socket
from pathlib import Path
from typing import List

from .config import Config
from .sh import Kube, LabError, info, out, require_tools, run

MODES = ("none", "deploy-key", "gh")


def repo_name(url: str) -> str:
    """owner/repo of a GitHub URL, https or SSH."""
    match = re.match(r"^(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([^/]+/[^/]+?)(?:\.git)?/?$",
                     url.strip())
    if not match:
        raise LabError(f"{url!r} is not a GitHub repository URL (https://github.com/<owner>/<repo>.git)")
    return match.group(1)


def argo_url(url: str, auth: str) -> str:
    """The URL Argo CD uses: SSH for a deploy key, as given otherwise."""
    return f"git@github.com:{repo_name(url)}.git" if auth == "deploy-key" else url


def _key_file(cfg: Config, repo: str) -> Path:
    return cfg.state_dir / "deploy-keys" / repo.replace("/", "_")


def _title() -> str:
    # One key per machine and repository: two laptops of one student get two keys.
    return f"k8s-lab Argo CD ({socket.gethostname().split('.')[0].lower()})"


def ensure_deploy_key(cfg: Config, repo: str) -> str:
    """The private key Argo CD reads `repo` with, registered read-only on GitHub if not yet."""
    key = _key_file(cfg, repo)
    if not key.exists():
        require_tools("ssh-keygen")
        key.parent.mkdir(parents=True, exist_ok=True)
        run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", f"{_title()} -> {repo}", "-f", str(key)])
        key.chmod(0o600)
    public = " ".join(key.with_suffix(".pub").read_text().split()[:2])
    require_tools("gh")
    listed = run(["gh", "api", f"repos/{repo}/keys", "--jq", ".[] | [.key, (.read_only|tostring)] | @tsv"],
                 check=False)
    if listed.returncode != 0:
        raise LabError(f"Cannot list the deploy keys of {repo}: you need admin rights on it, and `gh` "
                       f"logged in.\n{listed.stderr.strip()}")
    registered = dict(line.split("\t") for line in listed.stdout.splitlines() if "\t" in line)
    if public in registered:
        if registered[public] != "true":
            raise LabError(f"The deploy key in {key.with_suffix('.pub')} has write access to {repo}; "
                           "Argo CD needs only read. Delete it there (`gh repo deploy-key list -R "
                           f"{repo}`) and run this again.")
        return key.read_text()
    added = run(["gh", "repo", "deploy-key", "add", str(key.with_suffix(".pub")), "--title", _title(),
                 "-R", repo], check=False)
    if added.returncode != 0:
        owner = repo.split("/")[0]
        raise LabError(f"Could not add a read-only deploy key to {repo}.\n{added.stderr.strip()}\n"
                       "New organizations start with deploy keys turned off: Organization settings > "
                       f"Repository > Deploy keys, or\n  gh api -X PATCH orgs/{owner} "
                       "-F deploy_keys_enabled_for_repositories=true")
    info(f"added a read-only deploy key '{_title()}' to {repo}")
    return key.read_text()


def repository_secret(cfg: Config, kube: Kube, name: str, url: str, auth: str, section: str) -> List[dict]:
    """The Argo CD repository Secret `name` for `url`, or none (deleting an old one)."""
    if auth not in MODES:
        raise LabError(f"[{section}] auth must be one of {', '.join(MODES)}, not {auth!r}")
    if auth == "none":
        # Back to a public repository: no credential stays behind in the cluster.
        kube.kubectl("-n", "argocd", "delete", "secret", name, "--ignore-not-found")
        return []
    data = {"url": argo_url(url, auth)}
    if auth == "deploy-key":
        data["sshPrivateKey"] = ensure_deploy_key(cfg, repo_name(url))
    else:
        info(f"WARNING: [{section}] auth = gh copies your personal GitHub token into the cluster; "
             "auth = deploy-key gives Argo CD read access to this one repository only")
        data.update({"username": "x-access-token", "password": out(["gh", "auth", "token"])})
    return [{
        "apiVersion": "v1", "kind": "Secret", "type": "Opaque",
        "metadata": {"name": name, "namespace": "argocd",
                     "labels": {"argocd.argoproj.io/secret-type": "repository"}},
        "stringData": data,
    }]

