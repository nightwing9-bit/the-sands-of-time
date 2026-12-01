import copy
from contextlib import contextmanager, redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import ghostlap_workflow as workflow
import marrow_hooks as hooks
import marrow_local as local

H01, H02, H03, H04, H05 = hooks.HOOKS
SESSION = "sess_11111111-2222-3333-4444-555555555555"
OTHER_SESSION = "sess_21111111-2222-3333-4444-555555555555"
RUN = "a" * 32
OTHER_RUN = "b" * 32
PREFIX = "python3 -B tools/bootstrap/ghostlap_workflow.py "
URL = "http://localhost:5174/"


class HookTests(unittest.TestCase):
    def setUp(self):
        self.cwd = Path.cwd().resolve()
        self.root = patch.object(local, "ROOT", self.cwd)
        self.root.start()
        self.addCleanup(self.root.stop)
        self.now = time.time()
        self.record = {"runId": RUN, "createdAt": self.now - 30, "authorizedAt": self.now - 20,
                       "source": str(self.cwd), "checkpoint": "PREPARED", "packages": "reused",
                       "selection": {"path": "borrowed", "permission": "borrow-and-test", "project": "sands", "url": URL},
                       "kiroHooks": True, "hookAttempts": {"prepare": {"id": "1" * 32, "at": self.now},
                                                          "ready": {"id": "2" * 32, "at": self.now}}}
        self.persist = Mock()
        self.patch(workflow, "mark")
        self.log = []
        self.states = {RUN: self.record, OTHER_RUN: dict(self.record, runId=OTHER_RUN)}
        self.patch(workflow, "run_state", self.state)
        self.patch(hooks, "update_bounded", lambda name, key, value, limit: self.log.append((name, key, value, limit)))

    def patch(self, obj, name, replacement=None):
        patcher = patch.object(obj, name) if replacement is None else patch.object(obj, name, replacement)
        self.addCleanup(patcher.stop)
        return patcher.start()

    @contextmanager
    def state(self, run_id):
        workflow.require(run_id in self.states, "The run is missing or belongs to another checkout.")
        yield self.states[run_id], self.persist

    def event(self, hook, command=None, session=SESSION):
        event = {"hook_event_name": hooks.HOOKS[hook][0], "session_id": session, "cwd": str(self.cwd)}
        if command is not None:
            event.update(tool_name="execute_bash", tool_input={"command": command})
        return event

    def invoke(self, hook, event):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = hooks.main(hook, io.StringIO(json.dumps(event) if isinstance(event, dict) else event))
        return code, stdout.getvalue(), stderr.getvalue()

    def response(self, operation, run_id=RUN, **extra):
        data = {"runId": run_id, "hookAttempt": self.record["hookAttempts"][operation]["id"], **extra}
        return "Output:\n" + json.dumps({"schemaVersion": 1, "ok": True, "operation": operation,
                                           "data": data}) + "\n\nExit Code: 0"

    def test_discovery_is_advisory_and_session_scoped(self):
        machine = {"os": "Darwin", "architecture": "arm64", "storageFreeBytes": 123,
                   "tools": {"git": True, "dockerCli": True, "localDockerDaemon": True, "composeVersion": "5",
                             "node": True, "npm": True}}
        runtime = self.patch(workflow, "runtime_for").return_value
        runtime.data = {"machine": machine, "supportedPaths": {"borrowed": True, "fresh": False}}
        packages = self.patch(workflow, "package_readiness")
        packages.return_value = []
        code, out, _ = self.invoke(H01, self.event(H01))
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)["evidence"]["packagesReady"])
        self.assertEqual(self.log[0][1], SESSION)
        self.assertNotIn("runId", self.log[1][2])
        machine["tools"]["npm"] = False
        packages.return_value = ["zod@4.6.7"]
        code, out, _ = self.invoke(H01, self.event(H01, session=OTHER_SESSION))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["evidence"]["missing"], ["npm", "zod@4.6.7"])
        self.assertEqual(self.log[2][1], OTHER_SESSION)

    def test_discovery_cache_uses_only_requested_fresh_session(self):
        cached = {"supportedPaths": {"borrowed": False, "fresh": False}}
        runtime = self.patch(workflow, "runtime_for").return_value
        runtime.data = {"supportedPaths": {"borrowed": False, "fresh": True}}
        self.patch(workflow, "directory", lambda: self.cwd)
        self.patch(local, "read_state", lambda _: {"records": {SESSION: {"at": self.now, "discovery": cached},
                                                                OTHER_SESSION: {"at": self.now - 61, "discovery": cached}}})
        for session, expected in [(SESSION, cached), (OTHER_SESSION, runtime.data), (None, runtime.data)]:
            record = {}
            workflow.discover(record, session)
            self.assertEqual(record["discovery"], expected)
            self.assertEqual(record.get("scoutSession"), SESSION if session == SESSION else None)
        self.assertEqual(runtime.discovery.call_count, 2)

    def test_preflight_validates_warm_borrow_without_mutating(self):
        runtime = self.patch(workflow, "prepare_preflight").return_value
        runtime.args.path = "borrowed"
        runtime.url = URL
        self.patch(workflow, "package_readiness").return_value = []
        self.assertEqual(self.invoke(H02, self.event(H02, PREFIX + f"prepare {RUN} --kiro-hooks")), (0, "", ""))
        runtime.borrowed_containers.assert_called_once()
        runtime.execute.assert_not_called()
        self.persist.assert_not_called()
        self.assertTrue(self.log[-1][2]["evidence"]["packagesReady"])

    def test_preflight_rejects_missing_authorization_and_fresh_provisioning(self):
        command = self.event(H02, PREFIX + f"prepare {RUN} --kiro-hooks")
        self.record["selection"]["permission"] = "unapproved"
        self.assertEqual(self.invoke(H02, command)[0], 2)
        self.record.update(checkpoint="DISCOVERED", discovery={"supportedPaths": {"fresh": False}})
        fresh = self.event(H02, PREFIX + f"authorize {RUN} --path fresh --consent provision-and-test")
        self.assertEqual(self.invoke(H02, fresh)[0], 2)
        self.persist.assert_not_called()

    def test_preflight_blocks_unsafe_shell_shapes_and_ignores_inspection(self):
        for command in (PREFIX + f"prepare {RUN} --kiro-hooks; touch forbidden",
                        PREFIX + f"prepare {'c' * 32} --kiro-hooks",
                        PREFIX.replace("tools/", "/tmp/") + f"prepare {RUN} --kiro-hooks",
                        f"bash tools/bootstrap/marrow-local.sh restart --path borrowed --project sands"):
            with self.subTest(command=command):
                self.assertEqual(self.invoke(H02, self.event(H02, command))[0], 2)
        count = len(self.log)
        self.assertEqual(self.invoke(H02, self.event(H02, "pwd")), (0, "", ""))
        self.assertEqual(len(self.log), count)

    def test_post_preparation_checks_success_and_pinned_versions_without_installing(self):
        command = self.event(H03, PREFIX + f"prepare {RUN} --kiro-hooks")
        command["tool_response"] = self.response("prepare", packages="reused")
        packages = self.patch(workflow, "package_readiness")
        install = self.patch(workflow, "prepare_packages")
        for missing in (["zod@4.6.7"], ["@playwright/mcp@0.0.86"], []):
            packages.return_value = missing
            code, _, _ = self.invoke(H03, command)
            self.assertEqual(code, int(bool(missing)))
        workflow.require_hook(self.record, "prepare")
        install.assert_not_called()
        self.assertEqual(self.record["hookChecks"]["prepare"]["session"], SESSION)
        self.assertNotIn("hookChecks", self.states[OTHER_RUN])

    def test_post_preparation_rejects_failed_missing_and_superseded_evidence(self):
        command = self.event(H03, PREFIX + f"prepare {RUN} --kiro-hooks")
        for response in (None, "Output:\nerror\n\nExit Code: 5", self.response("prepare", OTHER_RUN)):
            command["tool_response"] = response
            self.assertEqual(self.invoke(H03, command)[0], 1)
        command["tool_response"] = self.response("prepare", packages="reused")
        self.record["hookAttempts"]["prepare"]["id"] = "superseded"
        self.assertEqual(self.invoke(H03, command)[0], 1)
        with self.assertRaises(local.Failure):
            workflow.require_hook(self.record, "prepare")
        count = len(self.log)
        self.assertEqual(self.invoke(H03, self.event(H03, "pwd")), (0, "", ""))
        self.assertEqual(len(self.log), count)

    def ready(self):
        backends = {host: {"status": 200, "dependencies": {"postgres": "Healthy", "redis": "Healthy"}}
                    for host in ("api", "realtime")}
        self.record.update(checkpoint="RUNTIME_READY",
                           runtime={"engine": "engine", "configuration": "config", "project": "sands",
                                    "url": URL, "ownership": "borrowed", "frontendFingerprint": "hash",
                                    "containerInstances": {name: ["id", "start"] for name in local.CORE}},
                           readiness={"migration": "complete", "provenance": {"classification": "exact_revision_unverified"},
                                      "readiness": {"frontend": {"http": 200, "arenaAsset": 200, "fingerprint": "hash"},
                                                    "routing": {"apiContract": "1.0.0", "realtimeSchemaVersion": 1,
                                                                "unauthenticatedGuest": 401, "unauthenticatedSolo": 401},
                                                    "backends": backends}})
        return self.record["runtime"], self.record["readiness"]

    def test_runtime_readiness_validates_authorized_binding_and_preserves_limits(self):
        runtime, readiness = self.ready()
        event = self.event(H04, PREFIX + f"ready {RUN}", OTHER_SESSION)
        event["tool_response"] = self.response("ready", runtime=runtime, readiness=readiness)
        code, out, _ = self.invoke(H04, event)
        self.assertEqual(code, 0)
        evidence = json.loads(out)["evidence"]
        self.assertEqual(evidence["migrationAttestation"], "unverified")
        self.assertNotIn("sentinel", self.record)
        workflow.require_hook(self.record, "ready")
        self.assertEqual(self.record["hookChecks"]["ready"]["session"], OTHER_SESSION)

    def test_runtime_readiness_rejects_mismatch_stale_and_unhealthy_evidence(self):
        event = self.event(H04, PREFIX + f"ready {RUN}")
        for field, invalid in (("project", "other"), ("url", "http://localhost:5175/"), ("ownership", "toolkit-owned")):
            runtime, readiness = self.ready()
            event["tool_response"] = self.response("ready", runtime=dict(runtime, **{field: invalid}), readiness=readiness)
            self.assertEqual(self.invoke(H04, event)[0], 1)
        for case in ("health", "contract", "age"):
            runtime, readiness = self.ready()
            if case == "health":
                readiness["readiness"]["backends"]["api"]["dependencies"]["postgres"] = "Unhealthy"
            elif case == "contract":
                readiness["readiness"]["routing"]["apiContract"] = "2.0.0"
            else:
                self.record["hookAttempts"]["ready"]["at"] -= 121
            event["tool_response"] = self.response("ready", runtime=runtime, readiness=readiness)
            self.assertEqual(self.invoke(H04, event)[0], 1)

    def test_completion_gate_reuses_real_acceptance_and_never_opens(self):
        runtime, _ = self.ready()
        self.record.update(checkpoint="VERIFIED",
                           sentinel={"ok": True, "runId": RUN, "binding": runtime, "verifiedAt": self.now,
                                     "functional": {"ok": True}},
                           browser={"ok": True, "runId": RUN, "binding": runtime, "passedAt": self.now - 2})
        current = self.patch(workflow, "current")
        current.return_value = (None, copy.deepcopy(runtime))
        opener = self.patch(local, "open_browser")
        event = self.event(H05, PREFIX + f"open {RUN}")
        self.assertEqual(self.invoke(H05, event), (0, "", ""))
        for key, change in (("ok", False), ("runId", OTHER_RUN), ("verifiedAt", self.now - 301),
                            ("binding", dict(runtime, url="http://localhost:5175/")),
                            ("binding", dict(runtime, engine="other"))):
            with self.subTest(key=key, change=change):
                original = self.record["sentinel"][key]
                self.record["sentinel"][key] = change
                code, out, error = self.invoke(H05, event)
                self.assertEqual((code, out), (2, ""))
                self.assertTrue(error.startswith(H05))
                self.record["sentinel"][key] = original
        self.record["selection"]["permission"] = "unapproved"
        self.assertEqual(self.invoke(H05, event)[0], 2)
        self.record["selection"]["permission"] = "borrow-and-test"
        self.record.pop("sentinel")
        self.assertEqual(self.invoke(H05, event)[0], 2)
        self.assertEqual(self.invoke(H05, self.event(H05, "open https://example.test"))[0], 2)
        opener.assert_not_called()

    def test_malformed_events_are_bounded_and_do_not_leak_payloads(self):
        secret = "synthetic-cookie-secret"
        invalid = self.event(H05, PREFIX + f"open {RUN}")
        commands = [invalid | {"cwd": "/tmp"}, invalid | {"session_id": secret},
                    invalid | {"hook_event_name": "PostToolUse"}, invalid | {"tool_input": {"command": secret}},
                    invalid | {"tool_input": {"description": secret}}, invalid | {"tool_input": None},
                    '{"cwd": 1, "cwd": 2}', 'NaN', 'x' * (hooks.MAX_EVENT_BYTES + 1)]
        for event in commands:
            self.assertEqual(self.invoke(H05, event)[0], 2)
        self.assertNotIn(secret, json.dumps(self.log))
        self.assertEqual(self.invoke(H05, invalid | {"tool_name": "read_file"}), (0, "", ""))

    def test_native_profiles_configure_five_bounded_actions(self):
        project = Path(__file__).resolve().parents[2]
        found = {}
        for path in (project / ".kiro/agents").glob("*.json"):
            for hook in json.loads(path.read_text()).get("hooks", []):
                if hook["name"] in hooks.HOOKS:
                    self.assertNotIn(hook["name"], found)
                    found[hook["name"]] = hook
        self.assertEqual(set(found), set(hooks.HOOKS))
        for name, hook in found.items():
            self.assertIn(hook["timeout"], range(1, 61))
            self.assertEqual(hook["trigger"], hooks.HOOKS[name][0])


class BoundedLogTests(unittest.TestCase):
    def test_rollover_keeps_latest_fixed_number_of_entries(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(workflow, "directory", return_value=Path(tmp)):
            for index in range(5):
                hooks.update_bounded("hook-events", str(index), {"test": index}, 3)
            entries = local.read_state(Path(tmp) / "hook-events.json")
            self.assertEqual(list(entries["records"]), ["2", "3", "4"])


if __name__ == "__main__":
    unittest.main()
