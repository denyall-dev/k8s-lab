"""Print the release's "What's inside" table: every pinned component version.

Read from lab.ini, the versions block of platform/root/values.yaml, the PostgreSQL
image in platform/infra/postgres/values.yaml and the image `./lab verify` runs, so
the table is always what this tag actually deploys and runs.
"""
import configparser
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

rows = []
ini = configparser.ConfigParser()
ini.read(ROOT / "lab.ini")
rows.append(("k3s (Kubernetes)", ini["versions"]["k3s_image"].split(":")[-1], "bundles Traefik and CoreDNS"))
rows.append(("Argo CD chart", ini["versions"]["argocd_chart"], ""))
rows.append(("Argo CD Redis", ini["versions"]["argocd_redis_tag"], "overrides the chart's"))

NAMES = {
    "certManager": "cert-manager chart", "cloudnativePg": "CloudNativePG chart",
    "keycloak": "Keycloak operator and server", "openfga": "OpenFGA chart",
    "openfgaImage": "OpenFGA server", "vault": "Vault chart", "vaultImage": "Vault server",
    "externalSecrets": "External Secrets Operator chart",
}
block = False
for line in (ROOT / "platform/root/values.yaml").read_text().splitlines():
    if line.startswith("versions:"):
        block = True
        continue
    if block and not line.startswith("  "):
        break
    m = re.match(r"\s+(\w+):\s*([^\s#]+)\s*(?:#\s*(.*))?", line) if block else None
    if m:
        key, value, note = m.groups()
        rows.append((NAMES.get(key, key), value.split("@")[0], note or ""))


def image(path: str, pattern: str) -> str:
    match = re.search(pattern, (ROOT / path).read_text())
    if not match:
        raise SystemExit(f"components.py: no image matching {pattern!r} in {path}")
    return match.group(1)


rows.append(("PostgreSQL", image("platform/infra/postgres/values.yaml", r"imageName:\s*\S+:(\S+)"),
             "CloudNativePG operand image"))
rows.append(("GitHub Actions runner", ini["runner"]["image"].split(":")[-1], "`./lab runner`"))
rows.append(("Alpine", image("labenv/verify.py", r"--image=alpine:([^\"\s]+)"),
             "the pod `./lab verify` probes from"))

print("\n## What's inside\n")
print("| Component | Version | Notes |")
print("| --- | --- | --- |")
for name, version, note in rows:
    print(f"| {name} | `{version}` | {note} |")
