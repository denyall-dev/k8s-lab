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



class Unseal(unittest.TestCase):
    """Only a definite no from Vault may lead to `down && up`, which deletes its data."""

    cfg = SimpleNamespace(host=lambda s: f"{s}.lab", state_dir=Path("/state"), context="k3d-lab")
    keys = {"unseal_key": "k", "root_token": "t"}

    def unseal(self, answers):
        def fake(cfg, method, path, token=None, body=None):
            answer = answers[path]
            if isinstance(answer, Exception):
                raise answer
            return answer
        with mock.patch.object(vault, "seal_status", return_value={"initialized": True, "sealed": True}),                 mock.patch.object(vault, "load_init", return_value=self.keys),                 mock.patch.object(vault, "_call", side_effect=fake), mock.patch.object(vault, "info"),                 mock.patch.object(vault.time, "sleep"), mock.patch.object(vault.time, "time", side_effect=range(0, 10**6, 30)):
            return vault.unseal(self.cfg)

    def assert_error(self, answers, says, never):
        with self.assertRaises(vault.LabError) as err:
            self.unseal(answers)
        self.assertIn(says, str(err.exception))
        self.assertNotIn(never, str(err.exception))

    def test_ours(self):
        self.assertEqual(self.unseal({"sys/unseal": (200, {"sealed": False}),
                                      "auth/token/lookup-self": (200, {})}), self.keys)

    def test_a_wrong_key_is_foreign(self):
        self.assert_error({"sys/unseal": (400, {"errors": ["invalid key"]})}, "DELETES", "temporary")

    def test_a_rejected_token_is_foreign(self):
        self.assert_error({"sys/unseal": (200, {"sealed": False}),
                           "auth/token/lookup-self": (403, {"errors": ["permission denied"]})}, "DELETES", "temporary")

    def test_a_server_error_on_unseal_is_temporary(self):
        self.assert_error({"sys/unseal": (503, None)}, "temporary", "DELETES")

    def test_no_connection_on_unseal_is_temporary(self):
        self.assert_error({"sys/unseal": ConnectionResetError("reset")}, "temporary", "DELETES")

    def test_a_vault_that_keeps_failing_the_lookup_is_temporary(self):
        self.assert_error({"sys/unseal": (200, {"sealed": False}),
                           "auth/token/lookup-self": (500, None)}, "temporary", "DELETES")


if __name__ == "__main__":
    unittest.main()
