import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import ghostlap_workflow as workflow
import marrow_hooks as hooks
import marrow_local as local


class NativeHostTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="marrow host with spaces ")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.bin = self.base / "bin"
        self.bin.mkdir()
        self.script = self.base / "marrow-host.sh"
        shutil.copyfile(local.ROOT / "tools/bootstrap/marrow-host.sh", self.script)
        self.env = dict(os.environ, PATH=str(self.bin), MARROW_BROWSER_EXECUTABLE="")
        for name in ("awk", "df", "dirname", "id"):
            (self.bin / name).symlink_to(shutil.which(name))
        self.command("uname", 'case "$1" in -s) echo Linux ;; -m) echo aarch64 ;; esac')

    def command(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/bash\n" + body + "\n")
        path.chmod(0o700)

    def call(self, *args):
        run = subprocess.run(["/bin/bash", str(self.script), *args], env=self.env, capture_output=True, text=True)
        return run.returncode, [json.loads(row) for row in run.stdout.splitlines()]

    def test_host_discovery_works_without_interpreters_or_docker(self):
        code, (out,) = self.call("host-check", "revenant")
        self.assertEqual(code, 0)
        self.assertEqual(out["architecture"], "aarch64")
        self.assertIsNone(out["dockerCompose"])
        self.assertFalse(out["python310"])
        self.assertFalse(out["node20AndNpm"])

    def test_linux_install_checkpoints_are_resumable_and_bounded(self):
        self.command("apt-get", 'test "$*" = "install python3" && exit 11')
        self.command("sudo", 'exec "$@"')
        code, (plan,) = self.call("host-prepare", "ghostlap", "python")
        self.assertEqual((code, plan["checkpoint"], plan["method"]), (4, "AUTHORIZATION_REQUIRED", "apt"))
        code, (started, failed) = self.call("host-prepare", "ghostlap", "python", "--allow-install")
        self.assertEqual((code, started["checkpoint"], failed["checkpoint"]), (7, "INSTALL_STARTED", "INSTALL_INTERRUPTED"))
        self.command("python3", 'test "$1" = "-I"')
        code, (out,) = self.call("host-prepare", "ghostlap", "python", "--allow-install")
        self.assertEqual((code, out["checkpoint"]), (0, "VERIFIED"))

    def test_macos_arm64_and_intel_use_optional_brew_or_official_installers(self):
        for arch in ("arm64", "x86_64"):
            self.command("uname", 'case "$1" in -s) echo Darwin ;; -m) echo ' + arch + ' ;; esac')
            code, (out,) = self.call("host-prepare", "revenant", "node")
            self.assertEqual((code, out["checkpoint"]), (3, "MANUAL_ACTION_REQUIRED"))
            self.command("brew", "exit 99")
            code, (out,) = self.call("host-prepare", "revenant", "node")
            self.assertEqual((code, out["method"]), (4, "homebrew"))
            (self.bin / "brew").unlink()


class WindowsArgumentsTest(unittest.TestCase):
    def test_winget_node_npm_path_passed_as_one_argument(self):
        with tempfile.TemporaryDirectory(prefix="Windows Program Files ") as temp:
            root = Path(temp) / "nodejs"
            cli = root / "node_modules/npm/bin/npm-cli.js"
            cli.parent.mkdir(parents=True)
            cli.touch()
            with patch.object(workflow.shutil, "which", return_value=str(root / "npm.cmd")):
                command = workflow.package_prepare_command("win32")
            self.assertEqual(command[:2], ["node", str(cli)])
            self.assertEqual(command[2:], workflow.PREPARE[1:])

    def test_native_hook_accepts_fixed_windows_prefixes(self):
        run_id = "5" * 32
        for interpreter in ("py -3", "python"):
            command = f"{interpreter} -B tools/bootstrap/ghostlap_workflow.py prepare {run_id} --kiro-hooks"
            self.assertEqual(hooks.operation_for(command, "prepare", "PreToolUse"), ("prepare", run_id, None))
            with self.assertRaises(local.Failure):
                hooks.operation_for(command + " && other", "prepare", "PreToolUse")
