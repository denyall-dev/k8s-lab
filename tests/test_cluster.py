"""Run: python3 -m unittest discover tests"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from labenv import cluster  # noqa: E402
from labenv.sh import LabError  # noqa: E402


def cfg(agents, listen="127.0.0.1"):
    return SimpleNamespace(cluster_name="k8s-lab", k3s_image="rancher/k3s:test", agents=agents, listen=listen)


class K3dConfig(unittest.TestCase):
    def test_default_is_one_node(self):
        c = cluster.k3d_config(cfg(0))
        self.assertEqual((c["servers"], c["agents"]), (1, 0))

    def test_agents_are_worker_nodes(self):
        self.assertEqual(cluster.k3d_config(cfg(2))["agents"], 2)

    def test_ingress_ports_stay_on_the_load_balancer(self):
        ports = cluster.k3d_config(cfg(2))["ports"]
        self.assertTrue(all(p["nodeFilters"] == ["loadbalancer"] for p in ports))

    def test_api_is_on_loopback_at_a_fixed_port(self):
        self.assertEqual(cluster.k3d_config(cfg(0))["kubeAPI"], {"hostIP": "127.0.0.1", "hostPort": "6550"})

    def test_ingress_listens_on_loopback_by_default(self):
        self.assertEqual([p["port"] for p in cluster.k3d_config(cfg(0))["ports"]],
                         ["127.0.0.1:443:443", "127.0.0.1:80:80"])

    def test_listen_opens_it_on_request(self):
        self.assertEqual(cluster.k3d_config(cfg(0, "0.0.0.0"))["ports"][0]["port"], "0.0.0.0:443:443")

    def test_bound_address_is_read_from_docker(self):
        for stdout, expected in (("0.0.0.0:443\n[::]:443\n", "0.0.0.0"), ("127.0.0.1:443\n", "127.0.0.1")):
            with mock.patch.object(cluster, "run", return_value=SimpleNamespace(returncode=0, stdout=stdout)):
                self.assertEqual(cluster.listen_address(cfg(0)), expected)
        with mock.patch.object(cluster, "run", return_value=SimpleNamespace(returncode=1, stdout="")):
            self.assertIsNone(cluster.listen_address(cfg(0)))

    def test_negative_is_refused(self):
        with self.assertRaises(LabError):
            cluster.k3d_config(cfg(-1))

    def test_agent_count_reads_k3d_list(self):
        listed = {"nodes": [{"role": "server"}, {"role": "agent"}, {"role": "agent"}, {"role": "loadbalancer"}]}
        self.assertEqual(cluster.agent_count(listed), 2)


if __name__ == "__main__":
    unittest.main()


class Revision(unittest.TestCase):
    def test_release_checkout_pins_the_platform(self):
        from labenv import config
        done = lambda rc, out: mock.Mock(returncode=rc, stdout=out)  # noqa: E731
        with mock.patch.object(config.subprocess, "run", return_value=done(0, "v0.2.0\n")):
            self.assertEqual(config.default_revision(), "v0.2.0")
        with mock.patch.object(config.subprocess, "run", return_value=done(128, "")):
            self.assertEqual(config.default_revision(), "main")
        with mock.patch.object(config.subprocess, "run", side_effect=OSError):
            self.assertEqual(config.default_revision(), "main")


class WaitForPlatform(unittest.TestCase):
    NAMES = ("root", "cert-manager", "cert-manager-issuers", "cloudnative-pg", "postgres",
             "keycloak-operator", "keycloak", "openfga", "external-secrets", "vault", "secret-store")

    def run_wait(self, argo):
        """argo(apps, annotated) advances a fake Argo CD one step per poll."""
        apps = {n: {"metadata": {"name": n}, "status": {"sync": {"status": "Synced"},
                                                        "health": {"status": "Healthy"}}} for n in self.NAMES}
        polls = []

        def kubectl(*args, **kw):
            if args[0] == "annotate":
                for n in args[4:-2]:
                    apps[n]["metadata"].setdefault("annotations", {})[cluster.REFRESH] = "normal"

        def get_json(*args):
            argo(apps, len(polls))
            polls.append({n: cluster.state(a) for n, a in apps.items()})
            return {"items": list(apps.values())}

        kube = mock.Mock(kubectl=mock.Mock(side_effect=kubectl), get_json=mock.Mock(side_effect=get_json))
        with mock.patch.object(cluster, "step"), mock.patch.object(cluster, "info"), \
                mock.patch.object(cluster.time, "sleep"):
            cluster.wait_for_platform(kube)
        return polls

    def test_stale_synced_healthy_is_not_trusted(self):
        # Argo CD notices the new revision on its 3rd poll: root syncs, vault rolls out.
        def argo(apps, poll):
            if poll == 2:
                apps["root"]["metadata"]["annotations"].clear()
                apps["root"]["operation"] = {"sync": {}}
                apps["vault"]["status"]["sync"]["status"] = "OutOfSync"
            if poll == 4:
                del apps["root"]["operation"]
            if poll == 6:
                for a in apps.values():
                    a["metadata"].get("annotations", {}).clear()
            if poll == 8:
                apps["vault"]["status"]["sync"]["status"] = "Synced"
        polls = self.run_wait(argo)
        self.assertEqual(len(polls), 9)
        self.assertTrue(all(s == "Synced/Healthy" for s in polls[-1].values()))

    def test_unchanged_platform_returns_after_the_refreshes(self):
        def argo(apps, poll):
            for a in apps.values():
                a["metadata"].get("annotations", {}).clear()
        self.assertEqual(len(self.run_wait(argo)), 2)
