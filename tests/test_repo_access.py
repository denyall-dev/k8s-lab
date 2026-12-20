"""Run: python3 -m unittest discover tests"""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from labenv import repo_access  # noqa: E402
from labenv.sh import LabError  # noqa: E402

PUBLIC = "ssh-ed25519 AAAAPUBLIC"


class Urls(unittest.TestCase):
    def test_repo_name(self):
        for url in ("https://github.com/acme/deployment.git", "https://github.com/acme/deployment",
                    "git@github.com:acme/deployment.git", "ssh://git@github.com/acme/deployment.git"):
            self.assertEqual(repo_access.repo_name(url), "acme/deployment")
        with self.assertRaises(LabError):
            repo_access.repo_name("https://gitlab.com/acme/deployment.git")

    def test_only_deploy_key_switches_to_ssh(self):
        url = "https://github.com/acme/deployment.git"
        self.assertEqual(repo_access.argo_url(url, "deploy-key"), "git@github.com:acme/deployment.git")
        self.assertEqual(repo_access.argo_url(url, "gh"), url)
        self.assertEqual(repo_access.argo_url(url, "none"), url)


class EnsureDeployKey(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.cfg = SimpleNamespace(state_dir=self.tmp)
        self.calls = []

    def ensure(self, listed="", list_rc=0, add_rc=0):
        def fake_run(args, **kw):
            self.calls.append(args)
            if args[0] == "ssh-keygen":
                key = Path(args[args.index("-f") + 1])
                key.write_text("PRIVATE")
                key.with_suffix(".pub").write_text(PUBLIC + " comment\n")
                return SimpleNamespace(returncode=0, stdout="", stderr="")
            if args[:2] == ["gh", "api"]:
                return SimpleNamespace(returncode=list_rc, stdout=listed, stderr="HTTP 404")
            return SimpleNamespace(returncode=add_rc, stdout="", stderr="Deploy keys are disabled")

        with mock.patch.object(repo_access, "run", side_effect=fake_run), \
                mock.patch.object(repo_access, "require_tools"), mock.patch.object(repo_access, "info"):
            return repo_access.ensure_deploy_key(self.cfg, "acme/deployment")

    def added(self):
        return [c for c in self.calls if c[:4] == ["gh", "repo", "deploy-key", "add"]]

    def test_a_new_key_is_added_read_only(self):
        self.assertEqual(self.ensure(), "PRIVATE")
        (add,) = self.added()
        self.assertNotIn("--allow-write", add)
        self.assertEqual(add[-2:], ["-R", "acme/deployment"])

    def test_the_key_is_kept_and_not_added_twice(self):
        self.ensure()
        self.calls.clear()
        self.ensure(listed=f"{PUBLIC}\ttrue\n")
        self.assertEqual(self.added(), [])
        self.assertFalse(any(c[0] == "ssh-keygen" for c in self.calls))

    def test_a_key_with_write_access_is_refused(self):
        self.ensure()
        with self.assertRaisesRegex(LabError, "write access"):
            self.ensure(listed=f"{PUBLIC}\tfalse\n")

    def test_no_admin_rights(self):
        with self.assertRaisesRegex(LabError, "admin rights"):
            self.ensure(list_rc=1)

    def test_deploy_keys_turned_off_in_the_org(self):
        with self.assertRaisesRegex(LabError, "deploy_keys_enabled_for_repositories"):
            self.ensure(add_rc=1)


class Mode(unittest.TestCase):
    def test_unknown_mode_is_refused(self):
        with self.assertRaisesRegex(LabError, "none, deploy-key, gh"):
            repo_access.repository_secret(None, mock.Mock(), "x", "https://github.com/a/b.git", "token", "apps")

    def test_gh_warns_that_it_copies_your_token(self):
        with mock.patch.object(repo_access, "out", return_value="tok"), \
                mock.patch.object(repo_access, "info") as info:
            (secret,) = repo_access.repository_secret(None, mock.Mock(), "x", "https://github.com/a/b.git", "gh", "apps")
        self.assertEqual(secret["stringData"]["password"], "tok")
        self.assertIn("personal GitHub token", info.call_args[0][0])


if __name__ == "__main__":
    unittest.main()
