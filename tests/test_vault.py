"""Run: /usr/bin/python3 -m unittest discover tests"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from labenv import vault  # noqa: E402


class FakeVault:
    """Just enough of Vault's HTTP API: mounts, ACL policies and Kubernetes auth roles."""

    def __init__(self):
        self.mounts, self.policies, self.roles, self.writes = {"secret/": {}}, {}, {}, []
        self.kv_config = {}

    def call(self, cfg, method, path, token=None, body=None):
        if method == "GET" and path == "sys/mounts":
            return 200, {"data": dict(self.mounts)}
        if method == "GET" and path == "sys/auth":
            return 200, {"data": {"kubernetes/": {"accessor": "auth_kubernetes_abc"}}}
        if path == "auth/kubernetes/config" or path.startswith("secret/data/"):
            self.writes.append((method, path))
            return 204, None
        if method == "POST" and path.startswith("sys/mounts/"):
            self.mounts[path[len("sys/mounts/"):] + "/"] = body
        elif path.startswith("sys/policies/acl/"):
            name = path.rsplit("/", 1)[1]
            if method == "GET":
                return (200, {"data": {"policy": self.policies[name]}}) if name in self.policies else (404, None)
            self.policies[name] = body["policy"]
        elif path.endswith("/config") and path[:-len("config")] in self.mounts:
            mount = path[:-len("/config")]
            if method == "GET":
                return 200, {"data": dict(self.kv_config.get(mount, {"cas_required": False}))}
            self.kv_config[mount] = dict(body)
        elif path.startswith("auth/kubernetes/role/"):
            name = path.rsplit("/", 1)[1]
            if method == "GET":
                return (200, {"data": self.roles[name]}) if name in self.roles else (404, None)
            self.roles[name] = dict(body)
        else:
            raise AssertionError(f"unexpected {method} {path}")
        self.writes.append((method, path))
        return 204, None


class Configure(unittest.TestCase):
    def setUp(self):
        self.fake = FakeVault()
        patches = [mock.patch.object(vault, "_call", side_effect=self.fake.call),
                   mock.patch.object(vault.secrets, "load_or_generate", return_value={"vault_verify": "v"}),
                   mock.patch.object(vault, "info")]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_creates_only_what_eso_needs(self):
        vault.configure(SimpleNamespace(), "root")
        self.assertEqual(set(self.fake.policies), {vault.POLICY, vault.APPS_POLICY})
        self.assertEqual(set(self.fake.roles), {vault.ROLE, vault.APPS_ROLE})
        self.assertEqual(self.fake.roles[vault.ROLE]["bound_service_account_names"], [vault.ESO_SERVICE_ACCOUNT])

    def test_platform_store_reads_only_lab_secrets(self):
        vault.configure(SimpleNamespace(), "root")
        self.assertIn('"secret/data/lab/*"', self.fake.policies[vault.POLICY])
        self.assertNotIn('"secret/data/*"', self.fake.policies[vault.POLICY])

    def test_an_app_reads_only_its_own_namespace(self):
        vault.configure(SimpleNamespace(), "root")
        policy = self.fake.policies[vault.APPS_POLICY]
        self.assertIn('"secret/data/apps/{{identity.entity.aliases.auth_kubernetes_abc.'
                      'metadata.service_account_namespace}}/*"', policy)
        role = self.fake.roles[vault.APPS_ROLE]
        self.assertEqual(role["bound_service_account_names"], [vault.APPS_SERVICE_ACCOUNT])
        self.assertEqual(role["token_policies"], [vault.APPS_POLICY])


if __name__ == "__main__":
    unittest.main()
