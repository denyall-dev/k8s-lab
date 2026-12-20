"""Running external tools and talking to the cluster."""
import json
import os
import platform
import shutil
import subprocess
import sys
from typing import Any, List, Optional

WINDOWS = platform.system() == "Windows"

TOOLS = {
    "docker": "https://docs.docker.com/get-docker/  |  winget install Docker.DockerDesktop",
    "k3d": "brew install k3d  |  winget install k3d.k3d  |  https://k3d.io/#installation",
    "kubectl": "brew install kubectl  |  winget install Kubernetes.kubectl",
    "helm": "brew install helm  |  winget install Helm.Helm",
    "gh": "brew install gh  |  winget install GitHub.cli",
    "openssl": "brew install openssl  |  Git for Windows ships it (winget install Git.Git)",
}

# The winget package of each tool, for one install line on Windows.
WINGET = {
    "docker": "Docker.DockerDesktop",
    "k3d": "k3d.k3d",
    "kubectl": "Kubernetes.kubectl",
    "helm": "Helm.Helm",
    "gh": "GitHub.cli",
    "openssl": "Git.Git",
}


def which(name: str) -> Optional[str]:
    """The tool's path. On Windows openssl is usually only inside Git for Windows, which
    PowerShell's PATH does not include; Git Bash's does."""
    found = shutil.which(name)
    if found or not (WINDOWS and name == "openssl"):
        return found
    git = shutil.which("git")
    if not git:
        return None
    # git.exe is in <Git>/cmd or <Git>/mingw64/bin; openssl.exe is in <Git>/mingw64/bin.
    root = os.path.dirname(os.path.dirname(git))
    for sub in ("mingw64/bin", "../mingw64/bin", "usr/bin"):
        candidate = os.path.normpath(os.path.join(root, sub, "openssl.exe"))
        if os.path.isfile(candidate):
            return candidate
    return None


class LabError(Exception):
    """A failure the user can act on; printed without a traceback."""


def step(message: str) -> None:
    print(f"\n==> {message}", flush=True)


def info(message: str) -> None:
    print(f"    {message}", flush=True)


def require_tools(*names: str) -> None:
    missing = [n for n in names if which(n) is None]
    if missing:
        hints = "\n".join(f"  {n}: {TOOLS.get(n, '')}" for n in missing)
        if WINDOWS:
            hints += "\n" + winget_hint(missing)
        raise LabError(f"Missing tools:\n{hints}")


def winget_hint(missing: List[str]) -> str:
    """One winget command for every missing tool that has a package, and what else Windows needs."""
    ids = [WINGET[n] for n in missing if n in WINGET]
    if not ids:
        return ""
    lines = ["Install them all with winget, then open a new terminal so PATH is updated:",
             "  winget install -e " + " ".join(ids)]
    if "docker" in missing:
        lines.append("Docker Desktop needs WSL2: run `wsl --install --no-distribution` as administrator and reboot.")
    lines.append("From an administrator shell add `--scope machine`. Full steps: README.md, \"Windows\".")
    return "\n".join(lines)


# No command of the lab should take longer; the slowest, `k3d cluster create` and the
# Argo CD install, take a few minutes. A hung Docker Desktop or network otherwise
# leaves `./lab` waiting forever with nothing on screen. A command that waits for a
# person (a sudo password, Windows' certificate dialog) passes timeout=None.
TIMEOUT = 20 * 60
DOCKER_TOOLS = ("docker", "k3d", "kubectl", "helm")


def run(args: List[str], *, input: Optional[str] = None, check: bool = True,
        capture: bool = True, timeout: Optional[float] = TIMEOUT) -> subprocess.CompletedProcess:
    if WINDOWS and args and args[0] == "openssl":
        args = [which("openssl") or "openssl", *args[1:]]
    # UTF-8, not the Windows code page: kubectl, helm and docker write UTF-8.
    try:
        result = subprocess.run(args, input=input, text=True, encoding="utf-8", errors="replace",
                                stdout=subprocess.PIPE if capture else None,
                                stderr=subprocess.PIPE if capture else None, timeout=timeout)
    except subprocess.TimeoutExpired:
        hint = ("Is Docker Desktop responding (`docker info`)? " if args[0] in DOCKER_TOOLS
                else "Is the network up? ")
        raise LabError(f"`{' '.join(args[:4])} ...` did not finish in {timeout:.0f} s and was stopped. "
                       f"{hint}Run the same ./lab command again: every step is safe to repeat.") from None
    if check and result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip() if capture else ""
        raise LabError(f"`{' '.join(args[:4])} ...` failed ({result.returncode})\n{detail}")
    return result


def out(args: List[str]) -> str:
    return run(args).stdout.strip()


class Kube:
    """kubectl and helm pinned to the lab cluster's context, never the user's current one."""

    def __init__(self, context: str):
        self.context = context

    def kubectl(self, *args: str, input: Optional[str] = None, check: bool = True):
        return run(["kubectl", "--context", self.context, *args], input=input, check=check)

    def apply(self, *manifests: Any) -> None:
        doc = {"apiVersion": "v1", "kind": "List", "items": list(manifests)}
        self.kubectl("apply", "--server-side", "--force-conflicts",
                     "--field-manager=lab", "-f", "-", input=json.dumps(doc))

    def get_json(self, *args: str) -> Any:
        result = self.kubectl("get", *args, "-o", "json", check=False)
        return json.loads(result.stdout) if result.returncode == 0 else None

    def helm(self, *args: str):
        return run(["helm", "--kube-context", self.context, *args])


def die(err: LabError) -> int:
    print(f"\nerror: {err}", file=sys.stderr)
    return 1
