"""Run: python3 -m unittest discover tests"""
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from labenv import cli, config, sh  # noqa: E402
from labenv.sh import LabError  # noqa: E402


class Mistakes(unittest.TestCase):
    """A typo in lab.local.ini is an `error:` line naming it, not a Python traceback."""

    def load_with(self, **env):
        with mock.patch.dict(os.environ, env):
            return config.load()

    def test_defaults_load(self):
        cfg = self.load_with()
        self.assertEqual(cfg.listen, "127.0.0.1")

    def test_a_count_that_is_not_a_number(self):
        with self.assertRaisesRegex(LabError, r"\[lab\] agents .* 'two'"):
            self.load_with(LAB_LAB_AGENTS="two")

    def test_a_runner_count_below_one(self):
        with self.assertRaisesRegex(LabError, r"\[runner\] count"):
            self.load_with(LAB_RUNNER_COUNT="0")

    def test_listen_must_be_an_address(self):
        with self.assertRaisesRegex(LabError, r"\[lab\] listen"):
            self.load_with(LAB_LAB_LISTEN="localhost")

    def test_a_broken_ini_file(self):
        with mock.patch.object(config, "_load", side_effect=config.configparser.DuplicateOptionError("lab", "agents")):
            with self.assertRaisesRegex(LabError, "lab.local.ini"):
                config.load()

    def test_main_reports_it_as_an_error(self):
        with mock.patch.dict(os.environ, {"LAB_LAB_AGENTS": "two"}), mock.patch.object(cli, "die", return_value=1) as die:
            self.assertEqual(cli.main(["version"]), 1)
        self.assertIsInstance(die.call_args[0][0], LabError)


class Timeout(unittest.TestCase):
    def test_a_hung_command_is_stopped_with_a_message(self):
        with mock.patch.object(sh.subprocess, "run", side_effect=subprocess.TimeoutExpired(["docker"], 5)):
            with self.assertRaisesRegex(LabError, "did not finish in 5 s"):
                sh.run(["docker", "info"], timeout=5)

    def test_every_command_has_one(self):
        with mock.patch.object(sh.subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, "", "")
            sh.run(["kubectl", "version"])
        self.assertEqual(run.call_args.kwargs["timeout"], sh.TIMEOUT)

    def test_only_docker_tools_blame_docker(self):
        with mock.patch.object(sh.subprocess, "run", side_effect=subprocess.TimeoutExpired(["gh"], 5)):
            with self.assertRaises(LabError) as err:
                sh.run(["gh", "api", "x"], timeout=5)
        self.assertNotIn("Docker", str(err.exception))

    def test_trust_store_prompts_wait_for_the_person(self):
        # Windows' certificate dialog and sudo wait for a click or a password, however long.
        from labenv import trust
        calls = []
        with mock.patch.object(trust.platform, "system", return_value="Windows"), \
                mock.patch.object(trust, "run", side_effect=lambda args, **kw: calls.append(kw)), \
                mock.patch.object(trust, "step"), mock.patch.object(trust, "info"), \
                mock.patch.object(trust, "is_trusted", return_value=True), \
                mock.patch.object(trust, "fingerprint", return_value="AB"):
            trust.trust(Path("ca.crt"))
            trust.untrust(Path(__file__))
        self.assertEqual([kw["timeout"] for kw in calls], [None, None])


if __name__ == "__main__":
    unittest.main()
