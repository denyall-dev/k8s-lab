"""Run: python3 -m unittest discover tests"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from labenv import sh  # noqa: E402


class MissingTools(unittest.TestCase):
    def missing(self, windows, *names):
        with mock.patch.object(sh, "WINDOWS", windows), mock.patch.object(sh, "which", return_value=None):
            with self.assertRaises(sh.LabError) as e:
                sh.require_tools(*names)
        return str(e.exception)

    def test_windows_gets_one_winget_line(self):
        msg = self.missing(True, "k3d", "kubectl", "helm")
        self.assertIn("winget install -e k3d.k3d Kubernetes.kubectl Helm.Helm", msg)
        self.assertNotIn("WSL2", msg)

    def test_docker_on_windows_mentions_wsl(self):
        self.assertIn("wsl --install", self.missing(True, "docker"))

    def test_tool_without_package_gets_no_winget_line(self):
        self.assertNotIn("winget install -e", self.missing(True, "ssh-keygen"))

    def test_other_platforms_unchanged(self):
        self.assertNotIn("winget install -e", self.missing(False, "k3d"))


if __name__ == "__main__":
    unittest.main()
