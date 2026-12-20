"""The local root CA in this machine's trust store: add, find, remove.

Whoever holds the CA key (state_dir and Secret cert-manager/local-ca, so anything
that can read Secrets in that namespace) can sign certificates this machine
trusts. A CA created by ./lab carries X.509 name constraints, so it can sign only
for [lab] domain and 127.0.0.0/8; browsers and OS verifiers reject anything else
it signs. One created by an earlier release has none.
"""
import platform
import shutil
from pathlib import Path

from .sh import info, run, step

LINUX_PATH = "/usr/local/share/ca-certificates/k8s-lab.crt"
MAC_KEYCHAIN = "/Library/Keychains/System.keychain"

RISK = ("Trusting it means: anything signed with its key is accepted by this machine's browsers "
        "and tools. The key is in your state_dir and in the cluster (Secret cert-manager/local-ca).")


def fingerprint(crt: Path) -> str:
    """SHA-1 thumbprint, as certutil and `security -Z` name certificates: 40 hex digits."""
    text = run(["openssl", "x509", "-in", str(crt), "-noout", "-fingerprint", "-sha1"]).stdout
    return text.strip().split("=", 1)[1].replace(":", "").upper()


def constrained(crt: Path) -> bool:
    """True if the CA can sign only for the names in its Name Constraints extension."""
    text = run(["openssl", "x509", "-in", str(crt), "-noout", "-ext", "nameConstraints"], check=False).stdout
    return "Permitted" in text


def is_trusted(crt: Path) -> bool:
    system = platform.system()
    if system == "Windows":
        return run(["certutil", "-user", "-store", "Root", fingerprint(crt)], check=False).returncode == 0
    if system == "Darwin":
        listed = run(["security", "find-certificate", "-a", "-Z", MAC_KEYCHAIN], check=False).stdout
        return fingerprint(crt) in listed.replace(" ", "").upper()
    return Path(LINUX_PATH).exists()


def trust(crt: Path) -> bool:
    """Add crt to the OS trust store; False if this OS has no store ./lab knows."""
    system = platform.system()
    if system == "Windows":
        # The current user's Root store: no administrator needed. Windows shows a
        # security warning naming the CA's thumbprint; answer Yes.
        step(f"Trusting {crt} for the current Windows user (Windows asks you to confirm)")
        run(["certutil", "-user", "-addstore", "-f", "Root", str(crt)], capture=False, timeout=None)
    elif system == "Darwin":
        step(f"Trusting {crt} system-wide (asks for your password)")
        run(["sudo", "security", "add-trusted-cert", "-d", "-r", "trustRoot", "-k", MAC_KEYCHAIN, str(crt)],
            capture=False, timeout=None)
    elif system == "Linux" and shutil.which("update-ca-certificates"):
        step(f"Trusting {crt} system-wide (asks for your password)")
        run(["sudo", "cp", str(crt), LINUX_PATH], capture=False, timeout=None)
        run(["sudo", "update-ca-certificates"], capture=False, timeout=None)
    else:
        return False
    return True


def untrust(crt: Path) -> None:
    """Remove crt from the OS trust store, if it is there."""
    if not crt.exists():
        info(f"{crt} does not exist; nothing to untrust")
        return
    if not is_trusted(crt):
        info(f"{crt} is not in this machine's trust store")
        return
    thumbprint = fingerprint(crt)
    system = platform.system()
    if system == "Windows":
        step(f"Removing the lab CA ({thumbprint}) from the current Windows user's Root store "
             "(Windows asks you to confirm)")
        run(["certutil", "-user", "-delstore", "Root", thumbprint], capture=False, timeout=None)
    elif system == "Darwin":
        step(f"Removing the lab CA ({thumbprint}) from the System keychain (asks for your password)")
        run(["sudo", "security", "delete-certificate", "-Z", thumbprint, MAC_KEYCHAIN], capture=False, timeout=None)
    else:
        step(f"Removing {LINUX_PATH} (asks for your password)")
        run(["sudo", "rm", "-f", LINUX_PATH], capture=False, timeout=None)
        run(["sudo", "update-ca-certificates", "--fresh"], capture=False, timeout=None)
    info("done. Firefox keeps its own store: remove it there yourself "
         "(Settings > Privacy & Security > Certificates > View Certificates > Authorities).")
