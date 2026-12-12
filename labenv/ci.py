"""The credential CI uses to commit new image tags to the deployment repository.

A deploy key: an SSH key with write access to that one repository, nothing
else in the organization. The public half is added to the deployment
repository, the private half becomes the Actions secret DEPLOY_KEY of each app
repository. Both steps go through `gh`; the private key never touches disk
outside a temporary directory, and this machine keeps no copy.
"""
import tempfile
from pathlib import Path
from typing import List

from .config import Config
from .sh import LabError, info, out, require_tools, run, step

SECRET = "DEPLOY_KEY"


def _repo_name(url: str) -> str:
    """owner/name from https://github.com/owner/name(.git)."""
    path = url.split("github.com/", 1)[-1].strip("/")
    return path[:-4] if path.endswith(".git") else path


def deploy_key(cfg: Config, app_repos: List[str]) -> None:
    if not cfg.github_org:
        raise LabError("Set [github] org in lab.local.ini first.")
    if not cfg.apps_repo_url:
        raise LabError("Set [apps] repo_url (your deployment repository) in lab.local.ini first.")
    if not app_repos:
        raise LabError("Name the app repositories whose CI may push, e.g. ./lab deploy-key sample-app")
    deployment = _repo_name(cfg.apps_repo_url)
    apps = [r if "/" in r else f"{cfg.github_org}/{r}" for r in app_repos]
    step(f"Deploy key: {', '.join(apps)} may push to {deployment}, and to nothing else")
    require_tools("gh", "ssh-keygen")
    owner = deployment.split("/")[0]
    enabled = run(["gh", "api", f"orgs/{owner}", "--jq", ".deploy_keys_enabled_for_repositories"], check=False)
    if enabled.returncode == 0 and enabled.stdout.strip() == "false":
        raise LabError(f"Deploy keys are turned off in the organization {owner} (new organizations "
                       "start that way). Turn them on: Organization settings > Repository > "
                       "Deploy keys > Enabled, or:\n"
                       f"  gh api -X PATCH orgs/{owner} -F deploy_keys_enabled_for_repositories=true")
    with tempfile.TemporaryDirectory() as tmp:
        key = Path(tmp) / "deploy_key"
        run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", f"ci -> {deployment}", "-f", str(key)])
        for app in apps:
            title = f"CI of {app}"
            # Replace an older key of the same app, so rotation is just running this again.
            for line in out(["gh", "repo", "deploy-key", "list", "-R", deployment]).splitlines():
                fields = line.split("\t")
                if len(fields) > 1 and fields[1] == title:
                    run(["gh", "repo", "deploy-key", "delete", fields[0], "-R", deployment])
            run(["gh", "repo", "deploy-key", "add", str(key.with_suffix(".pub")), "--allow-write",
                 "--title", title, "-R", deployment])
            run(["gh", "secret", "set", SECRET, "-R", app], input=key.read_text())
            info(f"{app}: secret {SECRET} set; its public key is a write deploy key of {deployment}")
    info("Rotate: run the same command again (the old key is replaced).")
