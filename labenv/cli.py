"""Command line: ./lab <command>."""
import argparse
import platform
import shutil
from typing import List, Optional

from . import ci, cluster, runner, secrets, vault, verify
from .config import load
from .sh import Kube, LabError, die, info, run, step


def version(cfg) -> None:
    from . import __version__
    from .config import checkout_tag
    tag = checkout_tag()
    print(f"k8s-lab {__version__}" + ("" if tag else " (+ unreleased changes from a branch)"))
    print(f"platform: {cfg.repo_url}@{cfg.revision}")


def up(cfg, kube: Kube, args) -> None:
    cluster.preflight(cfg)
    cluster.create_cluster(cfg, kube)
    cluster.configure_dns(cfg, kube)
    cluster.create_secrets(cfg, kube)
    cluster.install_argocd(cfg, kube)
    cluster.connect_platform_repo(cfg, kube)
    cluster.wait_for_platform(kube)
    vault.bootstrap(cfg, kube)
    verify.verify(cfg, kube)
    cluster.connect_apps_repo(cfg, kube)
    runner.start_existing(cfg)
    urls(cfg, kube, args)


def urls(cfg, kube: Kube, args) -> None:
    step("Endpoints")
    for svc in ("keycloak", "openfga", "vault", "argocd"):
        info(f"https://{cfg.host(svc)}")
    info(f"kubectl context: {cfg.context}")
    info("credentials: ./lab creds")


def creds(cfg, kube: Kube, args) -> None:
    def secret_field(ns: str, name: str, field: str) -> str:
        import base64
        obj = kube.get_json("secret", "-n", ns, name)
        return base64.b64decode(obj["data"][field]).decode() if obj else "(not created yet)"

    step("Credentials (local lab only)")
    info(f"Keycloak admin: {cfg.keycloak_admin_user} / "
         f"{secret_field('keycloak', 'keycloak-bootstrap-admin', 'password')}")
    info(f"Argo CD admin:  admin / {secret_field('argocd', 'argocd-initial-admin-secret', 'password')}")
    keys = vault.load_init(cfg)
    info(f"Vault root:     {keys['root_token'] if keys else '(not initialized yet)'}")


def status(cfg, kube: Kube, args) -> None:
    step("Argo CD applications")
    for name, state in sorted(cluster.app_states(kube).items()):
        info(f"{name:24} {state}")
    # Argo CD shows Vault Healthy while it is sealed, so ask Vault itself.
    step("Vault")
    try:
        seal = vault.seal_status(cfg, timeout_s=10)
    except LabError as err:
        info(str(err))
        return
    if not seal["initialized"]:
        info("not initialized: run `./lab up`")
    elif seal["sealed"]:
        info("SEALED: secrets do not sync and Vault logins fail with 503. Fix: ./lab unseal")
    else:
        info("unsealed")


def trust_ca(cfg, kube: Kube, args) -> None:
    crt = secrets.ensure_ca(cfg)
    system = platform.system()
    if system == "Windows":
        # The current user's Root store: no administrator needed. Windows shows a
        # security warning naming the CA's thumbprint; answer Yes.
        step(f"Trusting {crt} for the current Windows user (Windows asks you to confirm)")
        run(["certutil", "-user", "-addstore", "-f", "Root", str(crt)], capture=False)
    elif system == "Darwin":
        step(f"Trusting {crt} system-wide (asks for your password)")
        run(["sudo", "security", "add-trusted-cert", "-d", "-r", "trustRoot",
             "-k", "/Library/Keychains/System.keychain", str(crt)], capture=False)
    elif system == "Linux" and shutil.which("update-ca-certificates"):
        step(f"Trusting {crt} system-wide (asks for your password)")
        run(["sudo", "cp", str(crt), "/usr/local/share/ca-certificates/k8s-lab.crt"], capture=False)
        run(["sudo", "update-ca-certificates"], capture=False)
    else:
        info(f"Import {crt} into your OS or browser trust store manually.")
        return
    info("done. Firefox keeps its own store: import the file there yourself "
         "(Settings > Privacy & Security > Certificates > View Certificates > Authorities > Import).")


def start(cfg, kube: Kube, args) -> None:
    run(["k3d", "cluster", "start", cfg.cluster_name], capture=False)
    vault.bootstrap(cfg, kube)
    runner.start_existing(cfg)


def stop(cfg, kube: Kube, args) -> None:
    runner.stop(cfg)
    run(["k3d", "cluster", "stop", cfg.cluster_name], capture=False)


def down(cfg, kube: Kube, args) -> None:
    runner.stop(cfg)
    step(f"Deleting cluster {cfg.cluster_name}")
    run(["k3d", "cluster", "delete", cfg.cluster_name], capture=False)
    if args.purge:
        shutil.rmtree(cfg.state_dir, ignore_errors=True)
        info(f"removed {cfg.state_dir} (secrets and CA); untrust the old CA yourself")
    else:
        info(f"kept {cfg.state_dir}: the next `./lab up` reuses its secrets and CA")


COMMANDS = {
    "up": (up, "create the cluster and the whole platform, then verify it"),
    "down": (down, "delete the cluster (keeps secrets and CA unless --purge)"),
    "stop": (stop, "stop the cluster, keeping its data"),
    "start": (start, "start a stopped cluster and unseal Vault"),
    "unseal": (lambda c, k, a: vault.bootstrap(c, k),
               "unseal Vault after a pod or Docker restart (and re-apply its configuration)"),
    "status": (status, "show Argo CD application sync/health"),
    "verify": (lambda c, k, a: verify.verify(c, k), "check TLS, issuer, OpenFGA auth and Vault/ESO from host and pod"),
    "urls": (urls, "print endpoints"),
    "creds": (creds, "print local admin credentials"),
    "trust-ca": (trust_ca, "trust the local root CA on this machine"),
    "version": (lambda c, k, a: version(c), "this checkout's version and the platform revision it deploys"),
    "apps": (lambda c, k, a: cluster.connect_apps_repo(c, k),
             "(re)create the Argo CD ApplicationSet for [apps] repo_url"),
    "runner": (lambda c, k, a: runner.start(c, a.count),
               "register and start self-hosted runners for [github] org on this machine"),
    "runner-status": (lambda c, k, a: runner.status(c), "show this machine's runner containers"),
    "runner-remove": (lambda c, k, a: runner.remove(c), "deregister and remove this machine's runners"),
    "protect": (lambda c, k, a: ci.protect(c, a.repos),
                "protect main of your repositories: pull requests only, squash, required checks"),
    "deploy-key": (lambda c, k, a: ci.deploy_key(c, a.repos),
                   "let the CI of the named app repositories push to your deployment repository"),
}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="lab", description="Local Kubernetes lab: k3d + Argo CD + Keycloak + OpenFGA + Vault")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, (_, help_text) in COMMANDS.items():
        p = sub.add_parser(name, help=help_text)
        if name == "runner":
            p.add_argument("--count", type=int, help="runner containers on this machine (default: [runner] count)")
        if name in ("deploy-key", "protect"):
            p.add_argument("repos", nargs="+", help="app repositories, e.g. sample-app or org/sample-app")
        if name == "down":
            p.add_argument("--purge", action="store_true", help="also delete generated secrets and the CA")
    args = parser.parse_args(argv)
    cfg = load()
    try:
        COMMANDS[args.command][0](cfg, Kube(cfg.context), args)
    except LabError as err:
        return die(err)
    except KeyboardInterrupt:
        return 130
    return 0
