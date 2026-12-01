import argparse
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import ghostlap_workflow as workflow
import marrow_local as local


RUN = "a" * 32
URL = "http://localhost:5174/"
LIVE = {"url": URL, "containerInstances": {"api": ["container-1", "started-1"]}}
SELECTION = {"path": "borrowed", "project": "sands", "url": URL, "permission": "borrow-and-test"}


class GateTest(unittest.TestCase):
    def setUp(self):
        self.run = {
            "runId": RUN, "createdAt": 10, "authorizedAt": 11, "checkpoint": "VERIFIED",
            "selection": deepcopy(SELECTION), "runtime": deepcopy(LIVE),
            "browser": {"ok": True, "runId": RUN, "binding": deepcopy(LIVE), "passedAt": 20},
            "sentinel": {"ok": True, "runId": RUN, "binding": deepcopy(LIVE), "verifiedAt": 25,
                         "functional": {"ok": True}},
        }

    def gate(self, now=30, live=LIVE):
        return workflow.check_evidence(self.run, live, now)

    def test_current_run(self):
        self.gate()

    def test_missing_and_failed_sentinel(self):
        for evidence in ({}, {"ok": False, "runId": RUN}):
            with self.subTest(evidence=evidence):
                self.run["sentinel"] = evidence
                with self.assertRaisesRegex(local.Failure, "no successful Sentinel"):
                    self.gate()

    def test_stale(self):
        with self.assertRaisesRegex(local.Failure, "stale"):
            self.gate(now=326)

    def test_different_run(self):
        self.run["sentinel"]["runId"] = "b" * 32
        with self.assertRaisesRegex(local.Failure, "another run"):
            self.gate()

    def test_different_url_and_replaced_runtime(self):
        for live in ({"url": "http://localhost:5280/"}, {"url": URL, "containerInstances": {"api": ["other"]}}):
            with self.subTest(live=live), self.assertRaisesRegex(local.Failure, "identity or URL"):
                self.gate(live=live)

    def test_denied_authorization(self):
        self.run["selection"]["permission"] = None
        with self.assertRaisesRegex(local.Failure, "no applicable"):
            workflow.validate_authorization(self.run)

    def test_open_is_guarded_and_idempotent(self):
        with patch.object(workflow, "current", return_value=(None, LIVE)), patch.object(workflow, "mark"), \
                patch.object(workflow.time, "time", return_value=30), patch.object(local, "open_browser", return_value="requested") as opener:
            args = argparse.Namespace(operation="open")
            self.run["checkpoint"] = "RUNTIME_READY"
            with self.assertRaises(local.Failure):
                workflow.execute(self.run, args, Mock())
            opener.assert_not_called()
            self.run["checkpoint"] = "VERIFIED"
            workflow.execute(self.run, args, Mock())
            workflow.execute(self.run, args, Mock())
            opener.assert_called_once_with(URL)

    def test_browser_target_without_ready_fails(self):
        self.run["checkpoint"] = "AUTHORIZED"
        with self.assertRaisesRegex(local.Failure, "no current readiness checkpoint"):
            workflow.execute(self.run, argparse.Namespace(operation="browser-target"), Mock())

    def test_concurrent_same_run_refused_other_run_available(self):
        with tempfile.TemporaryDirectory() as tmp:
            private = Path(tmp)
            with local.lifecycle_lock(private, RUN):
                with self.assertRaisesRegex(local.Failure, "already holds"):
                    with local.lifecycle_lock(private, RUN):
                        self.fail("Duplicate lock was acquired")
                with local.lifecycle_lock(private, "b" * 32):
                    self.assertEqual(len(list(private.glob("*.lock"))), 2)


class PreparationTest(unittest.TestCase):
    def test_prepared_and_missing_packages(self):
        npm = Mock(return_value=Mock(returncode=0))
        self.assertEqual(workflow.prepare_packages(lambda: [], npm), "reused")
        npm.assert_not_called()
        self.assertEqual(workflow.prepare_packages(Mock(side_effect=[["pinned"], []]), npm), "installed")
        npm.assert_called_once_with(workflow.PREPARE, timeout=90)

    def test_missing_node_has_actionable_state(self):
        with patch.object(local, "output", return_value=None), self.assertRaises(local.Failure) as error:
            workflow.package_readiness()
        self.assertEqual(error.exception.code, "MISSING_PREREQUISITE")
        self.assertEqual(error.exception.missing, ["node>=20"])

    def test_failed_preparation_has_actionable_state(self):
        with self.assertRaises(local.Failure) as error:
            workflow.prepare_packages(lambda: ["pinned"], Mock(return_value=Mock(returncode=1)))
        self.assertEqual(error.exception.missing, ["marrow-runtime-mcp"])


class FrontendBindingTest(unittest.TestCase):
    def test_vite_hmr_timestamps_are_ignored_but_entry_code_is_hashed(self):
        def fingerprint(timestamp, code):
            asset = b"RIFF1234WEBP"
            page = f'<title>Ghost Lap</title><script src="/src/main.tsx?t={timestamp}"></script>'.encode()
            script = f'import "/src/scene.ts?t={timestamp}";\n{code}'.encode()
            with patch.object(local, "read_http", side_effect=[(200, page), (200, script), (200, asset)]):
                return local.verify_frontend("http://127.0.0.1:5174/")["fingerprint"]

        first = fingerprint(1111111111111, "render();")
        self.assertEqual(first, fingerprint(2222222222222, "render();"))
        self.assertNotEqual(first, fingerprint(2222222222222, "renderNew();"))
