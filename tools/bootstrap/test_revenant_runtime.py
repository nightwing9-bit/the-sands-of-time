import argparse
import json
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

import ghostlap_workflow as workflow
import marrow_hooks as hooks
import marrow_local as local
import revenant_runtime as runtime

ID = "a" * 64
RUN = "b" * 32


def bundle(folder):
    assets = folder / "assets"
    assets.mkdir(parents=True)
    (folder / "index.html").write_text('<title>Revenant</title><script src="./assets/demo.js"></script>'
                                      '<link href="./assets/demo.css" rel="stylesheet">')
    (assets / "demo.js").write_text('const label = "Demo · Prepared Scenario";', encoding="utf-8")
    (assets / "demo.css").write_text('body { color: black; }')
    (assets / "demo.woff2").write_bytes(b"fixture")


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="marrow prepared runtime ")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.build = self.base / f"revenant-build-{ID}"
        self.selection = {"path": "prepared"}
        self.artifact = {"id": ID}
        bundle(self.build)
        self.addCleanup(self.stop_own_server)

    def stop_own_server(self):
        owner = local.read_state(runtime.owner_file(self.base))
        if owner and runtime.identified(owner):
            runtime.stop(self.base, owner)

    def start(self):
        return runtime.readiness(self.base, self.selection, self.artifact, launch=True)[0]

    def test_static_manifest_rejects_non_demo_and_symlinks(self):
        expected = runtime.manifest(self.build)
        self.assertEqual(len(expected), 4)
        script = self.build / "assets/demo.js"
        script.write_text("const live = true;")
        self.assertIsNone(runtime.compatible(self.build))
        script.unlink()
        script.symlink_to(self.build / "index.html")
        self.assertIsNone(runtime.compatible(self.build))

    def test_owned_repeat_stop_and_restart(self):
        first = self.start()
        self.assertEqual(first, self.start())
        owner = local.read_state(runtime.owner_file(self.base))
        self.assertTrue(runtime.identified(owner))
        self.assertEqual(local.read_http(first["url"], "/.git/config")[0], 404)
        self.assertEqual(local.read_http(first["url"], "/assets/../index.html")[0], 404)
        runtime.stop(self.base, owner)
        self.assertFalse(runtime.identified(owner))
        second = self.start()
        self.assertNotEqual(first["instance"], second["instance"])
        self.assertNotEqual(first["pid"], second["pid"])

    def test_occupied_preferred_port_and_reused_pid_are_safe(self):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            port = listener.getsockname()[1]
            with patch.object(runtime, "PORT", port):
                first = self.start()
            self.assertNotEqual(runtime.urlsplit(first["url"]).port, port)
            owner = local.read_state(runtime.owner_file(self.base))
            impostor = dict(owner, key="1" * 64)
            with self.assertRaises(local.Failure) as error:
                runtime.stop(self.base, impostor)
            self.assertEqual(error.exception.code, "OWNERSHIP_REFUSED")
            self.assertTrue(runtime.identified(owner))

    def test_retry_uses_cached_build_even_without_node(self):
        with patch.object(runtime, "source_identity", return_value=ID), patch.object(runtime, "build") as build:
            result = runtime.prepare(self.base)
        self.assertEqual(result, {"id": ID, "origin": "cache", "assets": 4})
        build.assert_not_called()

    def test_direct_borrowed_lifecycle_refuses(self):
        for operation in ("stop", "restart"):
            call = subprocess.run(["python3", "-B", str(local.ROOT / "tools/bootstrap/revenant_runtime.py"),
                                   operation, "--path", "borrowed", "--allow-owned-lifecycle"],
                                  capture_output=True, text=True, check=False)
            self.assertEqual(call.returncode, 4)
            self.assertEqual(json.loads(call.stdout)["code"], "OWNERSHIP_REFUSED")


class GateTest(unittest.TestCase):
    def test_discovery_has_no_docker_dependency(self):
        with patch.object(workflow, "runtime_for", side_effect=AssertionError("Docker used")), \
                patch.object(runtime, "build_available", return_value=False):
            record = {"application": "revenant"}
            workflow.discover(record)
        self.assertFalse(record["discovery"]["dockerRequired"])
        self.assertEqual(record["checkpoint"], "DISCOVERED")

    def test_discriminator_and_exact_url(self):
        with self.assertRaises(local.Failure):
            workflow.application({"application": "Revenant"})
        base = "http://127.0.0.1:5281"
        self.assertEqual(runtime.url(base + runtime.QUERY), base + runtime.QUERY)
        for invalid in (base, base + "/?demo=1&view=r8", base + "/x?view=r8&demo=1",
                        "http://localhost:5281" + runtime.QUERY, "http://127.0.0.1:99999" + runtime.QUERY,
                        "http://example.test:5281" + runtime.QUERY):
            with self.subTest(invalid=invalid), self.assertRaises(local.Failure):
                runtime.url(invalid)

    def test_approvals_are_application_specific(self):
        record = {"application": "revenant", "createdAt": time.time() - 1, "checkpoint": "DISCOVERED"}
        with self.assertRaises(local.Failure):
            workflow.authorize(record, argparse.Namespace(path="fresh", consent="use-owned-and-test", url=None))
        workflow.authorize(record, argparse.Namespace(path="prepared", consent="serve-and-test", url=None, project=None))
        self.assertEqual(workflow.validate_authorization(record)["path"], "prepared")

    def test_current_run_prepared_evidence_and_cross_application_refusals(self):
        now = time.time()
        live = {"application": "revenant", "ownership": "toolkit-owned",
                "url": "http://127.0.0.1:5281" + runtime.QUERY}
        record = {"runId": RUN, "application": "revenant", "checkpoint": "VERIFIED", "createdAt": now - 10,
                  "runtime": live,
                  "browser": {"runId": RUN, "application": "revenant", "ok": True, "binding": live,
                              "passedAt": now - 4, "prepared": runtime.RESULT},
                  "sentinel": {"runId": RUN, "application": "revenant", "ok": True, "binding": live,
                               "verifiedAt": now - 2, "functional": {"ok": True, "prepared": runtime.RESULT}}}
        workflow.check_evidence(record, live, now)
        for modified in (dict(record, sentinel={}), dict(record, application="ghostlap"),
                         dict(record, sentinel=dict(record["sentinel"], application="ghostlap")),
                         dict(record, browser=dict(record["browser"], runId="c" * 32))):
            with self.assertRaises(local.Failure):
                workflow.check_evidence(modified, live, now)
        with self.assertRaises(local.Failure):
            workflow.check_evidence(record, live, now + workflow.MAX_VERIFICATION_AGE)

    def test_revenant_readiness_hook_checks_static_transport_only(self):
        live = {"application": "revenant", "configuration": "hash", "ownership": "toolkit-owned",
                "url": "http://127.0.0.1:5281" + runtime.QUERY}
        readiness = {"readiness": {"frontend": {"http": 200, "assets": 6}, "transport": "prepared-static"}}
        record = {"application": "revenant", "createdAt": time.time() - 1, "authorizedAt": time.time(),
                  "selection": {"path": "prepared", "permission": "serve-and-test"}, "checkpoint": "RUNTIME_READY",
                  "runtime": live, "readiness": readiness}
        result = hooks.readiness_check(record, {"runtime": live, "readiness": readiness})
        self.assertEqual(result["application"], "revenant")
        self.assertNotIn("migrationJob", result)
        with self.assertRaises(local.Failure):
            hooks.readiness_check(record, {"runtime": dict(live, application="ghostlap"), "readiness": readiness})
