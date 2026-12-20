"""Prove the platform answers on the same HTTPS hostnames from the host and from a pod.

The question it settles: a service must be one URL for browsers and for
in-cluster workloads. Both sides must reach it by the same hostname and see the
same certificate, signed by the local CA. Vault's ingress is the probe.
"""
import base64
import hashlib
import json
import socket
import ssl
import urllib.request
from typing import Dict, Tuple

from . import secrets, vault
from .config import Config
from .sh import Kube, LabError, info, step

# Vault answers its health endpoint with 200 even while sealed or uninitialized,
# with these parameters, so this checks the route and TLS, not Vault's state.
HEALTH = "/v1/sys/health?standbyok=true&sealedcode=200&uninitcode=200"

POD_SCRIPT = r"""
set -e
apk add -q --no-cache curl openssl >/dev/null
echo "$CA_B64" | base64 -d > /tmp/ca.crt
code=$(curl -s -o /dev/null -w '%{http_code}' --cacert /tmp/ca.crt "https://$HOST$HEALTH_PATH")
fp=$(echo | openssl s_client -connect "$HOST:443" -servername "$HOST" 2>/dev/null \
  | openssl x509 -noout -fingerprint -sha256 | cut -d= -f2 | tr -d : | tr A-F a-f)
printf '{"status":"%s","fingerprint":"%s"}\n' "$code" "$fp"
"""


def from_host(cfg: Config) -> Dict[str, str]:
    ctx = ssl.create_default_context(cafile=str(cfg.ca_dir / "ca.crt"))
    host = cfg.host("vault")
    with urllib.request.urlopen(f"https://{host}{HEALTH}", context=ctx, timeout=15) as resp:
        status = str(resp.status)
    with socket.create_connection((host, 443), timeout=15) as sock:
        with ctx.wrap_socket(sock, server_hostname=host) as tls:
            fingerprint = hashlib.sha256(tls.getpeercert(binary_form=True)).hexdigest()
    return {"status": status, "fingerprint": fingerprint}


def from_pod(cfg: Config, kube: Kube) -> Dict[str, str]:
    result = kube.kubectl(
        "run", "lab-verify", "--rm", "-i", "--quiet", "--restart=Never",
        "--image=alpine:3.25.1", "--namespace=default",
        f"--env=CA_B64={secrets.ca_b64(cfg)}", f"--env=HOST={cfg.host('vault')}",
        f"--env=HEALTH_PATH={HEALTH}",
        "--command", "--", "sh", "-c", POD_SCRIPT, check=False)
    lines = [l for l in result.stdout.splitlines() if l.startswith("{")]
    if result.returncode != 0 or not lines:
        raise LabError(f"in-cluster check failed:\n{result.stdout}\n{result.stderr}")
    return json.loads(lines[-1])


def vault_via_eso(cfg: Config, kube: Kube) -> Dict[str, bool]:
    """Seal state, the store's Ready condition, and one ExternalSecret synced end to end.

    Argo CD shows none of these: Vault is Healthy while sealed and the store's
    health is ignored (see platform/infra/secret-store/templates/clustersecretstore.yaml).
    """
    status = vault.seal_status(cfg)
    store = kube.kubectl("wait", f"clustersecretstore/{vault.STORE}", "--for=condition=Ready",
                         "--timeout=180s", check=False)
    name = "lab-verify"
    kube.apply({
        "apiVersion": "external-secrets.io/v1", "kind": "ExternalSecret",
        "metadata": {"name": name, "namespace": "default"},
        "spec": {
            "refreshInterval": "1h",
            "secretStoreRef": {"kind": "ClusterSecretStore", "name": vault.STORE},
            "target": {"name": name, "creationPolicy": "Owner"},
            "data": [{"secretKey": "value",
                      "remoteRef": {"key": vault.VERIFY_PATH, "property": "value"}}],
        },
    })
    try:
        kube.kubectl("-n", "default", "wait", f"externalsecret/{name}", "--for=condition=Ready",
                     "--timeout=120s", check=False)
        synced = kube.get_json("secret", "-n", "default", name)
    finally:
        kube.kubectl("-n", "default", "delete", f"externalsecret/{name}", "--ignore-not-found", check=False)
    value = base64.b64decode(synced.get("data", {}).get("value", "")).decode() if synced else None
    return {
        "Vault is initialized and unsealed": status["initialized"] and not status["sealed"],
        "Vault accepts the root token in state_dir (we initialized it)": vault.owns(cfg),
        f"ClusterSecretStore {vault.STORE} is Ready": store.returncode == 0,
        "an ExternalSecret syncs the value written to Vault":
            value == secrets.load_or_generate(cfg)["vault_verify"],
    }


def verify(cfg: Config, kube: Kube) -> None:
    step("Checking from this machine and from inside a pod")
    url = f"https://{cfg.host('vault')}"
    host, pod = from_host(cfg), from_pod(cfg, kube)
    checks: Tuple[Tuple[str, bool], ...] = (
        (f"host reaches {url} with the lab CA", host["status"] == "200"),
        ("a pod reaches the same URL with the lab CA", pod["status"] == "200"),
        ("pod and host see the same certificate", pod["fingerprint"] == host["fingerprint"]),
    )
    for name, ok in checks:
        info(f"{'PASS' if ok else 'FAIL'}  {name}")
    info(f"certificate sha256 {host['fingerprint']}")

    step("Checking Vault and External Secrets")
    secret_checks = vault_via_eso(cfg, kube)
    for name, ok in secret_checks.items():
        info(f"{'PASS' if ok else 'FAIL'}  {name}")
    if not all(ok for _, ok in checks):
        raise LabError(f"verification failed\n  host: {host}\n  pod:  {pod}")
    if not all(secret_checks.values()):
        raise LabError(f"Vault/ESO verification failed: `kubectl --context {cfg.context} describe clustersecretstore vault`, "
                       "and `./lab up` unseals and re-bootstraps Vault")
