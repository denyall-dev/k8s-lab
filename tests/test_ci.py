"""Run: python3 -m unittest discover tests"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from labenv import ci  # noqa: E402
from labenv.sh import LabError  # noqa: E402


class DeployKey(unittest.TestCase):
    def test_repo_name(self):
        self.assertEqual(ci._repo_name("https://github.com/acme/deployment.git"), "acme/deployment")
        self.assertEqual(ci._repo_name("https://github.com/acme/deployment"), "acme/deployment")

    def test_key_goes_to_deployment_and_secret_to_each_app(self):
        calls = []

        def fake_run(args, **kw):
            calls.append(args)
            if args[0] == "ssh-keygen":
                key = Path(args[args.index("-f") + 1])
                key.write_text("PRIVATE")
                key.with_suffix(".pub").write_text("PUBLIC")
            return SimpleNamespace(returncode=0, stdout="")

        cfg = SimpleNamespace(github_org="acme", apps_repo_url="https://github.com/acme/deployment.git")
        with mock.patch.object(ci, "run", side_effect=fake_run), mock.patch.object(ci, "out", return_value=""), \
                mock.patch.object(ci, "require_tools"), mock.patch.object(ci, "info"), mock.patch.object(ci, "step"):
            ci.deploy_key(cfg, ["sample-app"])
        add = next(c for c in calls if c[:4] == ["gh", "repo", "deploy-key", "add"])
        self.assertIn("--allow-write", add)
        self.assertEqual(add[-2:], ["-R", "acme/deployment"])
        secret = next(c for c in calls if c[:3] == ["gh", "secret", "set"])
        self.assertEqual(secret, ["gh", "secret", "set", "DEPLOY_KEY", "-R", "acme/sample-app"])

    def test_needs_org_and_repo(self):
        with self.assertRaises(LabError):
            ci.deploy_key(SimpleNamespace(github_org="", apps_repo_url="x"), ["a"])


if __name__ == "__main__":
    unittest.main()
