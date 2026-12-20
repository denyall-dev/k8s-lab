"""Per-developer secrets and the local root CA.

Generated once into state_dir and reused on every `lab up`, so a re-created
cluster gets the same passwords and the CA only has to be trusted once.
Nothing here is ever committed.
"""
import base64
import json
import os
import secrets
import socket
from pathlib import Path
from typing import Dict, List

from .config import Config
from .sh import info, run

GENERATED = ["vault_verify"]


def load_or_generate(cfg: Config) -> Dict[str, str]:
    path = cfg.state_dir / "secrets.json"
    values = json.loads(path.read_text()) if path.exists() else {}
    missing = [k for k in GENERATED if k not in values]
    for key in missing:
        values[key] = secrets.token_urlsafe(24)
    if missing or not path.exists():
        cfg.state_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(values, indent=2))
        os.chmod(path, 0o600)
        info(f"generated {', '.join(missing)} in {path}")
    return values


def ensure_ca(cfg: Config) -> Path:
    crt, key = cfg.ca_dir / "ca.crt", cfg.ca_dir / "ca.key"
    if crt.exists() and key.exists():
        return crt
    cfg.ca_dir.mkdir(parents=True, exist_ok=True)
    run(["openssl", "req", "-x509", "-new", "-nodes", "-days", "3650",
         "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
         "-keyout", str(key), "-out", str(crt),
         "-subj", f"/O=k8s-lab/CN=k8s-lab local CA ({socket.gethostname()})",
         "-addext", "basicConstraints=critical,CA:TRUE",
         "-addext", "keyUsage=critical,keyCertSign,cRLSign",
         # It can sign only for the lab's names: a leaked key cannot impersonate other sites
         # to a machine that trusts it. A new [lab] domain needs a new CA (README, "The local CA").
         "-addext", f"nameConstraints=critical,permitted;DNS:{cfg.domain},permitted;IP:127.0.0.0/255.0.0.0"])
    os.chmod(key, 0o600)
    info(f"created root CA {crt} (run `./lab trust-ca` once to trust it)")
    return crt


def manifests(cfg: Config, values: Dict[str, str]) -> List[dict]:
    """Namespaces and Secrets the platform references by name."""
    def ns(name: str) -> dict:
        return {"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": name}}

    def secret(namespace: str, name: str, data: Dict[str, str], type_: str = "Opaque") -> dict:
        return {"apiVersion": "v1", "kind": "Secret", "type": type_,
                "metadata": {"name": name, "namespace": namespace,
                             "labels": {"app.kubernetes.io/managed-by": "lab"}},
                "stringData": data}

    ca = cfg.ca_dir
    return [
        ns("cert-manager"), ns("postgres"),
        secret("cert-manager", "local-ca",
               {"tls.crt": (ca / "ca.crt").read_text(), "tls.key": (ca / "ca.key").read_text()},
               "kubernetes.io/tls"),
        # The certificate alone, never the key: ClusterSecretStore lab-ca hands it to pods
        # that call https://<service>.<domain> (platform/infra/secret-store/templates/lab-ca.yaml).
        secret("cert-manager", "lab-ca-public", {"ca.crt": (ca / "ca.crt").read_text()}),
    ]


def ca_b64(cfg: Config) -> str:
    return base64.b64encode((cfg.ca_dir / "ca.crt").read_bytes()).decode()
