"""Prove the platform answers on the same HTTPS hostnames from the host and from a pod.

The question it settles: an OIDC issuer must be one URL for browsers and for
in-cluster services. Both sides must see the same issuer and the same
certificate, signed by the local CA.
"""
import base64
import hashlib
import json
import socket
import ssl
import urllib.error
import urllib.request
from typing import Dict, Optional, Tuple

from . import secrets, vault
from .config import Config
from .sh import Kube, LabError, info, step

POD_SCRIPT = r"""
set -e
apk add -q --no-cache curl openssl >/dev/null
echo "$CA_B64" | base64 -d > /tmp/ca.crt
issuer=$(curl -sf --cacert /tmp/ca.crt "https://$KC_HOST/realms/master/.well-known/openid-configuration" \
  | sed -n 's/.*"issuer":"\([^"]*\)".*/\1/p')
fp=$(echo | openssl s_client -connect "$KC_HOST:443" -servername "$KC_HOST" 2>/dev/null \
  | openssl x509 -noout -fingerprint -sha256 | cut -d= -f2 | tr -d : | tr A-F a-f)
fga_noauth=$(curl -s -o /dev/null -w '%{http_code}' --cacert /tmp/ca.crt "https://$FGA_HOST/stores")
fga_forged=$(curl -s -o /dev/null -w '%{http_code}' --cacert /tmp/ca.crt -H "Authorization: Bearer $FGA_FORGED" "https://$FGA_HOST/stores")
printf '{"issuer":"%s","fingerprint":"%s","fga_noauth":"%s","fga_forged":"%s"}\n' "$issuer" "$fp" "$fga_noauth" "$fga_forged"
"""


def forged_token(cfg: Config) -> str:
    """A JWT with OpenFGA's issuer and audience but no valid signature: OpenFGA must refuse it.

    OpenFGA authenticates with OIDC against realm lab (platform/root/templates/openfga.yaml). A token it accepts needs a client's private key, which
    `./lab` does not hold; this proves the check is on, not that a client gets in.
    """
    def b64(obj: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")
    claims = {"iss": f"https://{cfg.host('keycloak')}/realms/lab", "aud": "openfga",
              "azp": "lab-verify", "sub": "lab-verify", "exp": 4102444800}
    return f"{b64({'alg': 'RS256', 'typ': 'JWT', 'kid': 'lab-verify'})}.{b64(claims)}.{b64({})}"


def from_host(cfg: Config, forged: str) -> Dict[str, str]:
    ctx = ssl.create_default_context(cafile=str(cfg.ca_dir / "ca.crt"))
    kc, fga = cfg.host("keycloak"), cfg.host("openfga")

    with urllib.request.urlopen(f"https://{kc}/realms/master/.well-known/openid-configuration",
                                context=ctx, timeout=15) as resp:
        issuer = json.load(resp)["issuer"]
    with socket.create_connection((kc, 443), timeout=15) as sock:
        with ctx.wrap_socket(sock, server_hostname=kc) as tls:
            fingerprint = hashlib.sha256(tls.getpeercert(binary_form=True)).hexdigest()

    def status(headers: Dict[str, str]) -> str:
        req = urllib.request.Request(f"https://{fga}/stores", headers=headers)
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=15) as resp:
                return str(resp.status)
        except urllib.error.HTTPError as err:
            return str(err.code)

    return {"issuer": issuer, "fingerprint": fingerprint,
            "fga_noauth": status({}), "fga_forged": status({"Authorization": f"Bearer {forged}"})}


def from_pod(cfg: Config, kube: Kube, forged: str) -> Dict[str, str]:
    result = kube.kubectl(
        "run", "lab-verify", "--rm", "-i", "--quiet", "--restart=Never",
        "--image=alpine:3.25.1", "--namespace=default",
        f"--env=CA_B64={secrets.ca_b64(cfg)}", f"--env=KC_HOST={cfg.host('keycloak')}",
        f"--env=FGA_HOST={cfg.host('openfga')}", f"--env=FGA_FORGED={forged}",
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
    own, other = apps_isolation(cfg, kube)
    return {
        "Vault is initialized and unsealed": status["initialized"] and not status["sealed"],
        "Vault accepts the root token in state_dir (we initialized it)": vault.owns(cfg) is True,
        f"ClusterSecretStore {vault.STORE} is Ready": store.returncode == 0,
        "an ExternalSecret syncs the value written to Vault":
            value == secrets.load_or_generate(cfg)["vault_verify"],
        f"an app namespace reads its own secret through {vault.APPS_STORE}":
            own == secrets.load_or_generate(cfg)["vault_verify"],
        "another app namespace is refused it": other,
    }


def apps_isolation(cfg: Config, kube: Kube) -> Tuple[Optional[str], bool]:
    """Two throwaway namespaces ask store vault-apps for apps/<first>/verify: the first gets
    the value, the second must not (Vault's templated policy, not a naming convention)."""
    a, b = vault.VERIFY_APP_NAMESPACE, vault.VERIFY_OTHER_NAMESPACE
    name = "lab-verify"
    objects = []
    for ns in (a, b):
        objects += [
            {"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": ns}},
            {"apiVersion": "v1", "kind": "ServiceAccount", "automountServiceAccountToken": False,
             "metadata": {"name": vault.APPS_SERVICE_ACCOUNT, "namespace": ns}},
            {"apiVersion": "external-secrets.io/v1", "kind": "ExternalSecret",
             "metadata": {"name": name, "namespace": ns},
             "spec": {"refreshInterval": "1h",
                      "secretStoreRef": {"kind": "ClusterSecretStore", "name": vault.APPS_STORE},
                      "target": {"name": name, "creationPolicy": "Owner"},
                      "data": [{"secretKey": "value",
                                "remoteRef": {"key": vault.VERIFY_APP_PATH, "property": "value"}}]}},
        ]
    kube.apply(*objects)
    try:
        kube.kubectl("-n", a, "wait", f"externalsecret/{name}", "--for=condition=Ready",
                     "--timeout=120s", check=False)
        refused = kube.kubectl("-n", b, "wait", f"externalsecret/{name}", "--for=condition=Ready=False",
                               "--timeout=120s", check=False).returncode == 0
        synced = kube.get_json("secret", "-n", a, name)
        leaked = kube.get_json("secret", "-n", b, name)
    finally:
        kube.kubectl("delete", "namespace", a, b, "--ignore-not-found", "--wait=false", check=False)
    own = base64.b64decode(synced.get("data", {}).get("value", "")).decode() if synced else None
    return own, refused and not leaked


def verify(cfg: Config, kube: Kube) -> None:
    step("Waiting for Keycloak to be ready")
    kube.kubectl("-n", "keycloak", "wait", "keycloaks.k8s.keycloak.org/keycloak",
                 "--for=condition=Ready", "--timeout=600s")
    # OpenFGA exits at start when it cannot read the issuer's OIDC configuration,
    # so Available also proves it reached Keycloak.
    fga_up = kube.kubectl("-n", "openfga", "wait", "deployment/openfga", "--for=condition=Available",
                          "--timeout=300s", check=False).returncode == 0
    forged = forged_token(cfg)

    step("Checking from this machine and from inside a pod")
    host, pod = from_host(cfg, forged), from_pod(cfg, kube, forged)
    expected_issuer = f"https://{cfg.host('keycloak')}/realms/master"
    checks: Tuple[Tuple[str, bool], ...] = (
        (f"host issuer == {expected_issuer}", host["issuer"] == expected_issuer),
        ("pod issuer == host issuer", pod["issuer"] == host["issuer"]),
        ("pod and host see the same certificate", pod["fingerprint"] == host["fingerprint"]),
        ("OpenFGA is up (it starts only after reading realm lab's OIDC configuration)", fga_up),
        ("OpenFGA rejects a request without a token (401)", host["fga_noauth"] == pod["fga_noauth"] == "401"),
        ("OpenFGA rejects a token without a valid signature (401)",
         host["fga_forged"] == pod["fga_forged"] == "401"),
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
