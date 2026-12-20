"""Run: /usr/bin/python3 -m unittest discover tests"""
import contextlib
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from labenv import cli  # noqa: E402
from labenv.sh import LabError  # noqa: E402


class Status(unittest.TestCase):
    def lines(self, seal):
        printed = []
        with mock.patch.object(cli.cluster, "app_states", return_value={"vault": "Synced/Healthy"}), \
                mock.patch.object(cli.vault, "seal_status", side_effect=seal), \
                mock.patch.object(cli, "info", side_effect=printed.append), \
                mock.patch.object(cli, "step"):
            cli.status(None, None, None)
        return printed

    def test_sealed_names_the_fix(self):
        out = self.lines(lambda cfg, timeout_s: {"initialized": True, "sealed": True})
        self.assertIn("./lab unseal", out[-1])
        self.assertIn("SEALED", out[-1])

    def test_unsealed(self):
        self.assertEqual(self.lines(lambda cfg, timeout_s: {"initialized": True, "sealed": False})[-1], "unsealed")

    def test_unreachable_is_reported_not_raised(self):
        def down(cfg, timeout_s):
            raise LabError("Vault is not reachable")
        self.assertIn("not reachable", self.lines(down)[-1])


class TrustCa(unittest.TestCase):
    def test_says_what_trusting_means_first(self):
        said = []
        with mock.patch.object(cli.secrets, "ensure_ca", return_value=Path("ca.crt")),                 mock.patch.object(cli.trust, "constrained", return_value=True),                 mock.patch.object(cli.trust, "trust", side_effect=lambda crt: said.append("TRUST") or True),                 mock.patch.object(cli, "info", side_effect=said.append):
            cli.trust_ca(SimpleNamespace(domain="127.0.0.1.nip.io"), None, None)
        self.assertLess(said.index(cli.trust.RISK), said.index("TRUST"))

    def test_purge_untrusts_before_deleting_the_ca(self):
        events = []
        cfg = SimpleNamespace(cluster_name="k8s-lab", state_dir=Path("state"), ca_dir=Path("state/ca"))
        with mock.patch.object(cli.runner, "stop"), mock.patch.object(cli, "run"),                 mock.patch.object(cli.trust, "untrust", side_effect=lambda crt: events.append(("untrust", crt))),                 mock.patch.object(cli.shutil, "rmtree", side_effect=lambda p, **kw: events.append(("rm", p))),                 mock.patch.object(cli, "info"), mock.patch.object(cli, "step"):
            cli.down(cfg, None, SimpleNamespace(purge=True))
        self.assertEqual(events, [("untrust", Path("state/ca/ca.crt")), ("rm", Path("state"))])


class Lifecycle(unittest.TestCase):
    def test_up_runs_every_step_in_order(self):
        events = []
        names = ("preflight", "create_cluster", "configure_dns", "create_secrets", "install_argocd",
                 "connect_platform_repo", "wait_for_platform", "connect_apps_repo")
        patches = [mock.patch.object(cli.cluster, n, side_effect=lambda *a, n=n: events.append(n)) for n in names]
        patches += [mock.patch.object(cli.vault, "bootstrap", side_effect=lambda *a: events.append("unseal")),
                    mock.patch.object(cli.verify, "verify", side_effect=lambda *a: events.append("verify")),
                    mock.patch.object(cli.runner, "start_existing", side_effect=lambda c: events.append("runners")),
                    mock.patch.object(cli, "urls")]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        cli.up(None, None, None)
        self.assertEqual(events, list(names[:-1]) + ["unseal", "verify", "connect_apps_repo", "runners"])


@contextlib.contextmanager
def github_mocked():
    """No real gh, ssh-keygen or output: a token "tok" and a deploy key "KEY"."""
    ra = cli.cluster.repo_access
    with mock.patch.object(ra, "out", return_value="tok"), \
            mock.patch.object(ra, "ensure_deploy_key", return_value="KEY"), \
            mock.patch.object(ra, "info"), mock.patch.object(cli.cluster, "info"), \
            mock.patch.object(cli.cluster, "step"):
        yield


class AppsRepo(unittest.TestCase):
    def applied(self, url, auth="none"):
        cfg = SimpleNamespace(apps_repo_url=url, apps_revision="main", apps_path="apps", apps_auth=auth)
        self.kube = kube = mock.Mock()
        kube.get_json.return_value = None
        with github_mocked():
            cli.cluster.connect_apps_repo(cfg, kube)
        return kube.apply.call_args.args if kube.apply.called else None

    def test_deploy_key_reads_over_ssh_everywhere(self):
        secret, project, appset = self.applied("https://github.com/me/deployment.git", "deploy-key")
        ssh = "git@github.com:me/deployment.git"
        self.assertEqual(secret["stringData"], {"url": ssh, "sshPrivateKey": "KEY"})
        self.assertEqual(project["spec"]["sourceRepos"], [ssh])
        self.assertEqual(appset["spec"]["generators"][0]["git"]["repoURL"], ssh)
        self.assertEqual(appset["spec"]["template"]["spec"]["source"]["repoURL"], ssh)

    def test_public_again_deletes_the_credential(self):
        self.applied("https://github.com/me/deployment.git", "none")
        self.kube.kubectl.assert_any_call("-n", "argocd", "delete", "secret", "apps-repo", "--ignore-not-found")

    def test_emptied_repo_url_disconnects(self):
        kube = mock.Mock()
        kube.get_json.return_value = {"kind": "ApplicationSet"}
        with github_mocked():
            cli.cluster.connect_apps_repo(SimpleNamespace(apps_repo_url=""), kube)
        deleted = [c.args[3] for c in kube.kubectl.call_args_list]
        self.assertEqual(deleted, ["applicationset", "appproject", "secret"])

    def test_no_repo_no_apps(self):
        self.assertIsNone(self.applied(""))

    def test_one_application_per_directory(self):
        _, appset = self.applied("https://github.com/me/deployment.git")
        gen = appset["spec"]["generators"][0]["git"]
        self.assertEqual(gen["directories"], [{"path": "apps/*"}])
        self.assertEqual(appset["spec"]["template"]["spec"]["destination"]["namespace"], "{{.path.basename}}")

    def test_apps_get_their_own_project(self):
        project, appset = self.applied("https://github.com/me/deployment.git")
        self.assertEqual(appset["spec"]["template"]["spec"]["project"], "apps")
        spec = project["spec"]
        self.assertEqual(spec["sourceRepos"], ["https://github.com/me/deployment.git"])
        self.assertEqual(spec["clusterResourceWhitelist"], [{"group": "", "kind": "Namespace"}])
        denied = {d["namespace"] for d in spec["destinations"] if d["namespace"].startswith("!")}
        self.assertTrue({"!argocd", "!kube-system", "!vault", "!external-secrets"} <= denied)
        self.assertEqual(spec["destinations"][-1]["namespace"], "*")

    def test_private_repo_gets_a_credential(self):
        secret, _, _ = self.applied("https://github.com/me/deployment.git", "gh")
        self.assertEqual(secret["stringData"]["url"], "https://github.com/me/deployment.git")


class PlatformRepo(unittest.TestCase):
    def applied(self, auth):
        cfg = SimpleNamespace(repo_url="https://github.com/me/k8s-lab.git", revision="main",
                              repo_path="platform", repo_auth=auth, domain="127.0.0.1.nip.io")
        self.kube = kube = mock.Mock()
        with github_mocked():
            cli.cluster.connect_platform_repo(cfg, kube)
        return kube.apply.call_args.args

    def test_deploy_key_points_root_and_children_at_ssh(self):
        secret, app = self.applied("deploy-key")
        ssh = "git@github.com:me/k8s-lab.git"
        self.assertEqual(secret["stringData"]["url"], ssh)
        self.assertEqual(app["spec"]["source"]["repoURL"], ssh)
        self.assertEqual(app["spec"]["source"]["helm"]["valuesObject"]["repoURL"], ssh)

    def test_public_again_deletes_the_credential(self):
        self.applied("none")
        self.kube.kubectl.assert_any_call("-n", "argocd", "delete", "secret", "platform-repo", "--ignore-not-found")

    def test_public_repo_needs_no_credentials(self):
        objs = self.applied("none")
        self.assertEqual([o["kind"] for o in objs], ["Application"])
        self.assertEqual(objs[0]["spec"]["source"]["path"], "platform/root")

    def test_gh_adds_a_credential_for_this_repo_only(self):
        secret, app = self.applied("gh")
        self.assertEqual(secret["stringData"]["url"], "https://github.com/me/k8s-lab.git")
        self.assertEqual(app["spec"]["source"]["helm"]["valuesObject"]["path"], "platform")

    def test_unknown_auth_is_refused(self):
        with self.assertRaises(LabError):
            self.applied("token")


if __name__ == "__main__":
    unittest.main()
