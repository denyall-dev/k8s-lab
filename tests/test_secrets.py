"""Run: python3 -m unittest discover tests"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from labenv import secrets  # noqa: E402

VALUES = {"keycloak_admin": "generated"}


class KeycloakAdminPassword(unittest.TestCase):
    def pick(self, configured, current):
        return secrets.keycloak_admin_password(SimpleNamespace(keycloak_admin_password=configured), VALUES, current)

    def test_a_new_keycloak_gets_a_generated_one(self):
        self.assertEqual(self.pick("", None), "generated")

    def test_a_running_keycloak_keeps_the_one_it_was_created_with(self):
        # Keycloak reads the bootstrap Secret only once; changing it would make creds lie.
        self.assertEqual(self.pick("", "admin"), "admin")

    def test_lab_ini_wins(self):
        self.assertEqual(self.pick("mine", "admin"), "mine")

    def test_it_is_generated_with_the_others(self):
        self.assertIn("keycloak_admin", secrets.GENERATED)


if __name__ == "__main__":
    unittest.main()
