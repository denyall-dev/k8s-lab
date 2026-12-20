"""Run: python3 -m unittest discover tests"""
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from labenv import runner  # noqa: E402

CFG = SimpleNamespace(github_org="acme")


def groups(public):
    return SimpleNamespace(returncode=0, stdout=json.dumps(
        {"runner_groups": [{"name": "Default", "default": True, "allows_public_repositories": public}]}))


class StartExisting(unittest.TestCase):
    """`./lab up` and `start` restart runners; the group may have been opened to public repos since."""

    def start(self, gh_result):
        calls = []

        def fake_run(args, **kw):
            calls.append(args)
            return gh_result if args[0] == "gh" else SimpleNamespace(returncode=0, stdout="")

        with mock.patch.object(runner, "_existing", return_value=["k8s-lab-runner-pc"]), \
                mock.patch.object(runner, "_name", return_value="k8s-lab-runner-pc"), \
                mock.patch.object(runner.shutil, "which", return_value="gh"), \
                mock.patch.object(runner, "run", side_effect=fake_run), \
                mock.patch.object(runner, "step"), mock.patch.object(runner, "info") as info:
            runner.start_existing(CFG)
        return [c for c in calls if c[0] == "docker"], " ".join(str(a) for c in info.call_args_list for a in c[0])

    def test_private_only_group_starts_them(self):
        docker, _ = self.start(groups(False))
        self.assertEqual(docker, [["docker", "start", "k8s-lab-runner-pc"]])

    def test_a_group_open_to_public_repositories_leaves_them_stopped(self):
        docker, said = self.start(groups(True))
        self.assertEqual(docker, [])
        self.assertIn("allows public repositories", said)

    def test_an_unverifiable_group_leaves_them_stopped(self):
        docker, said = self.start(SimpleNamespace(returncode=1, stdout=""))
        self.assertEqual(docker, [])
        self.assertIn("admin:org", said)

    def test_no_org_leaves_them_stopped_without_failing(self):
        with mock.patch.object(runner, "_existing", return_value=["r"]), mock.patch.object(runner, "_name"), \
                mock.patch.object(runner, "run") as run, mock.patch.object(runner, "step"), \
                mock.patch.object(runner, "info"):
            runner.start_existing(SimpleNamespace(github_org=""))
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
