"""Run: python3 -m unittest discover tests"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from labenv import cluster  # noqa: E402
from labenv.sh import LabError  # noqa: E402


def cfg(agents):
    return SimpleNamespace(cluster_name="k8s-lab", k3s_image="rancher/k3s:test", agents=agents)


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
