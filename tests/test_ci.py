"""Run: python3 -m unittest discover tests"""
import json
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

    def test_each_app_gets_its_own_key(self):
        # GitHub refuses a public key that is already a deploy key, so one shared pair
        # failed at the second app.
        keys, secrets = [], {}

        def fake_run(args, **kw):
            if args[0] == "ssh-keygen":
                key = Path(args[args.index("-f") + 1])
                key.write_text(f"PRIVATE {key.name}")
                key.with_suffix(".pub").write_text(f"PUBLIC {key.name}")
            if args[:4] == ["gh", "repo", "deploy-key", "add"]:
                keys.append(Path(args[4]).read_text())
            if args[:3] == ["gh", "secret", "set"]:
                secrets[args[-1]] = kw["input"]
            return SimpleNamespace(returncode=0, stdout="")

        cfg = SimpleNamespace(github_org="acme", apps_repo_url="https://github.com/acme/deployment.git")
        with mock.patch.object(ci, "run", side_effect=fake_run), mock.patch.object(ci, "out", return_value=""),                 mock.patch.object(ci, "require_tools"), mock.patch.object(ci, "info"), mock.patch.object(ci, "step"):
            ci.deploy_key(cfg, ["sample-app", "billing"])
        self.assertEqual(len(set(keys)), 2)
        self.assertNotEqual(secrets["acme/sample-app"], secrets["acme/billing"])



class Protect(unittest.TestCase):
    def run_protect(self, repos):
        calls = []
        outs = {".private": "false", ".id": "", ".can_approve_pull_request_reviews": "true"}

        def fake_out(args, **kw):
            return next((v for k, v in outs.items() if k in " ".join(args)), "")

        cfg = SimpleNamespace(github_org="acme", apps_repo_url="https://github.com/acme/deployment.git")
        with mock.patch.object(ci, "run", side_effect=lambda a, **kw: calls.append((a, kw))), \
                mock.patch.object(ci, "out", side_effect=fake_out), mock.patch.object(ci, "require_tools"), \
                mock.patch.object(ci, "info"), mock.patch.object(ci, "step"):
            ci.protect(cfg, repos)
        return [json.loads(kw["input"]) for a, kw in calls if "rulesets" in a[-3]]

    def test_app_requires_checks_deployment_does_not(self):
        app, dep = self.run_protect(["sample-app", "deployment"])
        types = lambda r: [x["type"] for x in r["rules"]]  # noqa: E731
        self.assertIn("required_status_checks", types(app))
        self.assertNotIn("required_status_checks", types(dep))
        self.assertEqual(app["bypass_actors"][0]["bypass_mode"], "pull_request")

    def test_refuses_without_the_deployment_repository(self):
        # It would otherwise give `deployment` the app checks, which never run there.
        with mock.patch.object(ci, "require_tools"), mock.patch.object(ci, "run") as run, \
                mock.patch.object(ci, "out", return_value="false") as out, mock.patch.object(ci, "step"), \
                mock.patch.object(ci, "info"):
            with self.assertRaises(LabError):
                ci.protect(SimpleNamespace(github_org="acme", apps_repo_url=""), ["sample-app", "deployment"])
        run.assert_not_called()
        out.assert_not_called()


if __name__ == "__main__":
    unittest.main()
