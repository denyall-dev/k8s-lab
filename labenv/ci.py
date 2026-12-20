"""The credential CI uses to commit new image tags to the deployment repository.

A deploy key: an SSH key with write access to that one repository, nothing
else in the organization. The public half is added to the deployment
repository, the private half becomes the Actions secret DEPLOY_KEY of each app
repository. Both steps go through `gh`; the private key never touches disk
outside a temporary directory, and this machine keeps no copy.
"""
import json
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
        for app in apps:
            # One key pair per app: GitHub accepts a public key only once as a deploy key,
            # and each app's key can then be rotated or revoked on its own.
            key = Path(tmp) / app.replace("/", "_")
            run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", f"CI of {app} -> {deployment}",
                 "-f", str(key)])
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


RULESET = "protect main"


def ruleset(checks: List[str]) -> dict:
    """main only through squash-merged pull requests; org owners may bypass for pull requests only."""
    rules = [
        {"type": "deletion"},
        {"type": "non_fast_forward"},
        {"type": "pull_request", "parameters": {
            "required_approving_review_count": 0, "dismiss_stale_reviews_on_push": False,
            "require_code_owner_review": False, "require_last_push_approval": False,
            "required_review_thread_resolution": True, "allowed_merge_methods": ["squash"]}},
    ]
    if checks:
        rules.append({"type": "required_status_checks", "parameters": {
            "strict_required_status_checks_policy": False,
            "required_status_checks": [{"context": c} for c in checks]}})
    return {
        "name": RULESET, "target": "branch", "enforcement": "active",
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
        "bypass_actors": [{"actor_id": 1, "actor_type": "OrganizationAdmin", "bypass_mode": "pull_request"}],
        "rules": rules,
    }


def protect(cfg: Config, repos: List[str]) -> None:
    """Protect main of the given repositories the way the templates expect.

    The deployment repository ([apps] repo_url) gets no required checks: the
    pull requests its promote workflow opens are made with the workflow's own
    token, on which GitHub starts no workflow, so a required check would never
    report; promote renders the app itself before it opens one. App
    repositories require the template CI's `test` and `image` jobs.
    """
    if not cfg.github_org:
        raise LabError("Set [github] org in lab.local.ini first.")
    if not repos:
        raise LabError("Name the repositories, e.g. ./lab protect sample-app deployment")
    if not cfg.apps_repo_url:
        # Without it the deployment repository would get the app checks (test, image), which
        # never run there, and no pull request could be merged into it.
        raise LabError("Set [apps] repo_url (your deployment repository) in lab.local.ini first: "
                       "protect requires checks on app repositories and none on that one.")
    require_tools("gh")
    deployment = _repo_name(cfg.apps_repo_url).lower()
    for repo in (r if "/" in r else f"{cfg.github_org}/{r}" for r in repos):
        checks = [] if repo.lower() == deployment else ["test", "image"]
        step(f"Protecting main of {repo}" + (f" (required checks: {', '.join(checks)})" if checks else ""))
        if out(["gh", "api", f"repos/{repo}", "--jq", ".private"]) == "true":
            raise LabError(f"{repo} is private: a free organization has rulesets on public repositories only.")
        run(["gh", "api", "-X", "PATCH", f"repos/{repo}", "-F", "allow_squash_merge=true",
             "-F", "allow_merge_commit=false", "-F", "allow_rebase_merge=false", "-F", "delete_branch_on_merge=true",
             "-f", "squash_merge_commit_title=PR_TITLE", "-f", "squash_merge_commit_message=PR_BODY"])
        existing = out(["gh", "api", f"repos/{repo}/rulesets", "--jq",
                        f'.[] | select(.name == "{RULESET}") | .id'])
        method, path = ("PUT", f"repos/{repo}/rulesets/{existing}") if existing else ("POST", f"repos/{repo}/rulesets")
        run(["gh", "api", "-X", method, path, "--input", "-"], input=json.dumps(ruleset(checks)))
        info(f"{repo}: squash merge only; main needs a pull request, no force push or deletion")
    org = cfg.github_org
    if out(["gh", "api", f"orgs/{org}/actions/permissions/workflow", "--jq", ".can_approve_pull_request_reviews"]) != "true":
        info(f"NOTE: {org} does not let GitHub Actions create pull requests, which the deployment repository's")
        info("promote workflow needs. Organization settings > Actions > General > 'Allow GitHub Actions to")
        info(f"create and approve pull requests', or: gh api -X PUT orgs/{org}/actions/permissions/workflow \\")
        info("  -f default_workflow_permissions=read -F can_approve_pull_request_reviews=true")
