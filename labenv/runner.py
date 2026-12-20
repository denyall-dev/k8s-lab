"""Self-hosted GitHub Actions runners for your organization, as Linux containers on this machine.

Linux rather than a native macOS runner: container actions and `container:`
jobs only run on Linux runners, and it keeps jobs portable to ubuntu-latest.
The job workspace is bind-mounted at the same path inside and outside the
container, so containers that jobs start through the shared Docker socket see
the same files.

On Windows (Docker Desktop) "outside" is the Docker Desktop VM, not Windows: a
Windows drive path (C:) cannot be the same path inside a Linux container. There the work
directory is a Linux path in the VM (/var/lib, the ext4 disk that also holds
/var/lib/docker, not the VM's tmpfs root). The Docker daemon creates it on the
bind mount, so if it is ever lost the runner still starts: only the job
workspace cache is gone, and the registration lives in the container.
"""
import json
import platform
import re
import shutil
import socket
from pathlib import Path, PurePosixPath
from typing import List, Optional, Union

from .config import Config
from .sh import LabError, info, out, require_tools, run, step

CONTAINER_SCRIPT = (
    '[ -f .runner ] || ./config.sh --unattended --replace --url "$ORG_URL" '
    '--token "$REG_TOKEN" --name "$RUNNER_NAME" --labels "$RUNNER_LABELS" --work "$RUNNER_WORK"; '
    "exec ./run.sh"
)


def _name() -> str:
    # On macOS gethostname() follows DHCP (it can be "192.168.1.165"), so a
    # restart would register a second runner; LocalHostName is stable. On
    # Windows gethostname() is the computer name, which DHCP does not change.
    host = ""
    if platform.system() == "Darwin":
        host = run(["scutil", "--get", "LocalHostName"], check=False).stdout.strip()
    # "k8s-lab-" keeps them apart from any other runner containers on the machine.
    return "k8s-lab-runner-" + (host or socket.gethostname()).split(".")[0].lower()


def _access_problem(cfg: Config) -> Optional[str]:
    """Why this org's runners must not run on this machine, or None."""
    if not cfg.github_org:
        return "[github] org is not set, so the runner group cannot be checked."
    if not shutil.which("gh"):
        return "The GitHub CLI (gh) is needed to check the runner group."
    groups = run(["gh", "api", f"orgs/{_org(cfg)}/actions/runner-groups"], check=False)
    if groups.returncode != 0:
        return ("Checking the org's runner group needs the admin:org scope:\n"
                "  gh auth refresh -h github.com -s admin:org")
    for group in json.loads(groups.stdout)["runner_groups"]:
        if group["default"] and group.get("allows_public_repositories"):
            return (f"Runner group '{group['name']}' allows public repositories. A pull request "
                    "from a fork of a public repository could run code on this machine, as root "
                    "with the Docker socket. Turn that off first: Organization settings > "
                    "Actions > Runner groups > Default.")
    return None


def _check_access(cfg: Config) -> None:
    problem = _access_problem(cfg)
    if problem:
        raise LabError(problem)


def _org(cfg: Config) -> str:
    if not cfg.github_org:
        raise LabError("Set your GitHub organization first: [github] org = <name> in lab.local.ini")
    return cfg.github_org


def _names(base: str, count: int) -> List[str]:
    # The first keeps the bare name (and its registration); the rest get -2, -3, ...
    return [base] + [f"{base}-{n}" for n in range(2, count + 1)]


# Windows only: the runners' work directories in the Docker Desktop VM (see the module docstring).
VM_WORK_ROOT = PurePosixPath("/var/lib/k8s-lab")


def _work_dir(cfg: Config, index: int) -> Union[Path, PurePosixPath]:
    # One work directory per runner: two runners must never share a workspace.
    name = "runner-work" if index == 1 else f"runner-work-{index}"
    return VM_WORK_ROOT / name if platform.system() == "Windows" else cfg.state_dir / name


def _existing(base: str) -> List[str]:
    """Runner containers on this machine: the base name and base-N, in order."""
    names = out(["docker", "ps", "-a", "--filter", f"name=^{base}", "--format", "{{.Names}}"]).split()
    pattern = re.compile(re.escape(base) + r"(-\d+)?$")
    return sorted((n for n in names if pattern.match(n)),
                  key=lambda n: int(n.rsplit("-", 1)[1]) if n != base else 1)


def start(cfg: Config, count: Optional[int] = None) -> None:
    count = cfg.runner_count if count is None else count
    if count < 1:
        raise LabError("--count must be at least 1")
    step(f"Registering {count} self-hosted runner(s) for {_org(cfg)}")
    require_tools("docker", "gh")
    checked = False
    token = ""
    for index, name in enumerate(_names(_name(), count), start=1):
        if run(["docker", "inspect", name], check=False).returncode == 0:
            run(["docker", "start", name])
            info(f"{name} already registered; started")
            continue
        if not checked:
            _check_access(cfg)
            token = out(["gh", "api", "-X", "POST", f"orgs/{_org(cfg)}/actions/runners/registration-token",
                         "--jq", ".token"])
            checked = True
        work = _work_dir(cfg, index)
        if isinstance(work, Path):  # a VM path is created by the daemon on the bind mount
            work.mkdir(parents=True, exist_ok=True)
        run(["docker", "run", "-d", "--name", name, "--restart", "unless-stopped",
             "--user", "root", "-e", "RUNNER_ALLOW_RUNASROOT=1",
             "-e", f"ORG_URL=https://github.com/{_org(cfg)}", "-e", f"REG_TOKEN={token}",
             "-e", f"RUNNER_NAME={name}", "-e", f"RUNNER_LABELS={cfg.runner_labels}",
             "-e", f"RUNNER_WORK={work}",
             "-v", "/var/run/docker.sock:/var/run/docker.sock", "-v", f"{work}:{work}",
             cfg.runner_image, "bash", "-c", CONTAINER_SCRIPT])
        info(f"{name} started with labels {cfg.runner_labels}")
    info(f"see https://github.com/organizations/{_org(cfg)}/settings/actions/runners")


def status(cfg: Config) -> None:
    step("Self-hosted runners on this machine")
    require_tools("docker")
    names = _existing(_name())
    if not names:
        info("none")
    for name in names:
        info(f"{name:36} {out(['docker', 'inspect', '-f', '{{.State.Status}}', name])}")


def remove(cfg: Config) -> None:
    step("Removing the self-hosted runners")
    names = _existing(_name())
    if not names:
        info("no runner container on this machine")
        return
    for name in names:
        token = out(["gh", "api", "-X", "POST", f"orgs/{_org(cfg)}/actions/runners/remove-token",
                     "--jq", ".token"])
        run(["docker", "exec", name, "./config.sh", "remove", "--token", token], check=False)
        run(["docker", "rm", "-f", name])
        info(f"{name} removed")


def start_existing(cfg: Config) -> None:
    """docker start the runner containers already here; never registers one."""
    names = _existing(_name())
    if not names:
        return
    step("Starting this machine's self-hosted runners")
    # The group setting can have changed since `./lab runner` checked it.
    problem = _access_problem(cfg)
    if problem:
        info(f"WARNING: left stopped: {', '.join(names)}. {problem}\n"
             "Then `./lab start` starts them, or `./lab runner-remove` removes them.")
        return
    for name in names:
        run(["docker", "start", name])
        info(f"{name} started")


def stop(cfg: Config) -> None:
    """docker stop every runner container here; the registration stays in the container."""
    names = _existing(_name())
    if not names:
        return
    step("Stopping this machine's self-hosted runners")
    for name in names:
        # The grace period lets a job's step finish its cleanup; the job itself is aborted.
        run(["docker", "stop", "-t", str(STOP_GRACE_S), name])
        info(f"{name} stopped (offline in GitHub until the next start)")


STOP_GRACE_S = 60
