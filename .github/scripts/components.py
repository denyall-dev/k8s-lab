"""Print the release's "What's inside" table: every pinned component version.

Read from lab.ini [versions] and the versions block of platform/root/values.yaml,
so the table is always what this tag actually deploys.
"""
import configparser
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

rows = []
ini = configparser.ConfigParser()
ini.read(ROOT / "lab.ini")
rows.append(("k3s (Kubernetes)", ini["versions"]["k3s_image"].split(":")[-1], ""))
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

print("\n## What's inside\n")
print("| Component | Version | Notes |")
print("| --- | --- | --- |")
for name, version, note in rows:
    print(f"| {name} | `{version}` | {note} |")
