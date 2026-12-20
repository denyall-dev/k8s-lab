"""Run: python3 -m unittest discover tests

The CA tests run the real openssl (it is required by ./lab anyway); nothing touches
a trust store.
"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from labenv import secrets, trust  # noqa: E402

OPENSSL = shutil.which("openssl")


@unittest.skipUnless(OPENSSL, "needs openssl")
class NameConstraints(unittest.TestCase):
    """A leaked CA key must not be able to sign for names outside the lab."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cfg = SimpleNamespace(ca_dir=cls.tmp / "ca", domain="127.0.0.1.nip.io")
        with mock.patch.object(secrets, "info"):
            cls.crt = secrets.ensure_ca(cfg)
        cls.key = cls.tmp / "ca" / "ca.key"

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def sign(self, name):
        key, csr, crt = (self.tmp / f"{name}.{ext}" for ext in ("key", "csr", "crt"))
        subprocess.run([OPENSSL, "req", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
                        "-nodes", "-keyout", str(key), "-out", str(csr), "-subj", f"/CN={name}"],
                       check=True, capture_output=True)
        ext = self.tmp / f"{name}.ext"
        ext.write_text(f"subjectAltName=DNS:{name}\n")
        subprocess.run([OPENSSL, "x509", "-req", "-in", str(csr), "-CA", str(self.crt), "-CAkey", str(self.key),
                        "-CAcreateserial", "-out", str(crt), "-days", "1", "-extfile", str(ext)],
                       check=True, capture_output=True)
        return subprocess.run([OPENSSL, "verify", "-CAfile", str(self.crt), str(crt)],
                              capture_output=True, text=True)

    def test_the_new_ca_is_constrained(self):
        self.assertTrue(trust.constrained(self.crt))

    def test_it_signs_for_lab_names(self):
        self.assertEqual(self.sign("vault.127.0.0.1.nip.io").returncode, 0)

    def test_what_it_signs_for_other_names_is_rejected(self):
        result = self.sign("www.example.com")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("subtree", result.stdout + result.stderr)


class Untrust(unittest.TestCase):
    def test_windows_deletes_by_thumbprint_from_the_user_root_store(self):
        calls = []
        crt = Path(__file__)  # exists; its content is never read here
        with mock.patch.object(trust.platform, "system", return_value="Windows"), \
                mock.patch.object(trust, "is_trusted", return_value=True), \
                mock.patch.object(trust, "fingerprint", return_value="AB12"), \
                mock.patch.object(trust, "run", side_effect=lambda args, **kw: calls.append(args)), \
                mock.patch.object(trust, "info"), mock.patch.object(trust, "step"):
            trust.untrust(crt)
        self.assertEqual(calls, [["certutil", "-user", "-delstore", "Root", "AB12"]])

    def test_nothing_to_do_when_not_trusted(self):
        with mock.patch.object(trust, "is_trusted", return_value=False), \
                mock.patch.object(trust, "run") as run, mock.patch.object(trust, "info"):
            trust.untrust(Path(__file__))
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
