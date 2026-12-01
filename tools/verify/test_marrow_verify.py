from contextlib import redirect_stdout
import io
import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import marrow_verify as verify
import marrow_verify_hooks as hooks


class VerificationTests(unittest.TestCase):
    def setUp(self):
        private = tempfile.TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.state = Path(private.name).resolve()
        self.target = self.state / "Relocated Reference"
        self.target.mkdir()
        self.spec = ".kiro/specs/marrow-integration-v6"
        (self.target / self.spec).mkdir(parents=True)
        for name in verify.adopt.SPEC_FILES.values():
            (self.target / self.spec / name).write_text(f"{name}\n- [ ] 14. Demonstrate the finite history\n")
        self.config = {"target": verify.directory_identity(self.target), "registration": "test-registration",
                       "plan": {"specSha256": verify.spec_fingerprint(self.target, self.spec)},
                       "spec": self.spec, "profile": "shelf"}
        self.inputs = {"source": "source-fingerprint", "spec": self.config["plan"]["specSha256"]}
        self.config["approvedBuild"] = self.inputs
        self.directory = self.state / "reports"
        self.directory.mkdir()

    def run_report(self, status="VERIFIED_INTEGRATION", days_old=0):
        with (patch.object(verify, "validate_binding", return_value=self.inputs),
              patch.object(verify, "check_shelf_dependencies"),
              patch.object(verify, "run_tests", return_value=(status, {
                  "tests": {name: {"outcome": "Passed"} for name in verify.DATABASE}
              })),
              patch.object(verify, "utc", return_value=verify.utc() - timedelta(days=days_old))):
            return verify.execute_run(self.target, self.directory, self.config, "full")

    def test_unapproved_source_never_runs_build(self):
        with (patch.object(verify, "validate_binding", return_value={"source": "changed"}),
              patch.object(verify, "run_tests") as run):
            result = verify.execute_run(self.target, self.directory, self.config, "full")
        self.assertEqual(result["status"], "BLOCKED")
        run.assert_not_called()

    def test_plan_only_ignores_test_configuration(self):
        self.config["profile"] = "plan-only"
        with (patch.object(verify, "validate_binding", return_value=self.inputs),
              patch.object(verify, "run_tests") as run):
            result = verify.execute_run(self.target, self.directory, self.config, "full")
        self.assertEqual(result["status"], "PLAN_ONLY")
        self.assertEqual(result["operation"], {})
        run.assert_not_called()

    def test_read_only_reference_accepts_plan_binding_and_refuses_execution_or_review_writes(self):
        base = self.state / "Private Reports"
        scope = ((), (self.target,))
        profile = {"engine": str(verify.TOOLKIT), "registration": None, "registrationState": None,
                   "profile": "plan-only", "catalog": "catalog", "db": None}
        config = {**self.config, **profile}
        config.pop("approvedBuild")
        config["plan"]["sourceSha256"] = self.inputs["source"]
        projection = {**self.inputs, "catalog": "catalog"}
        with (patch.object(verify.adopt, "workspace_policy", return_value=scope),
              patch.object(verify, "validate_installation", return_value="catalog"),
              patch.object(verify, "projection", return_value=projection),
              patch.object(verify, "run_tests") as build):
            self.assertEqual(verify.execute_run(self.target, self.directory, config, "full")["status"], "PLAN_ONLY")
            for change in ({"profile": "shelf"}, {"registration": "stale"}, {"approvedBuild": projection}):
                result = verify.execute_run(self.target, self.directory, {**config, **change}, "full")
                self.assertEqual(result["status"], "BLOCKED")
            for options in (["configure", "--profile", "shelf"], ["configure", "--approve-build"], ["review-check"]):
                with (patch("sys.argv", ["verify", *options, "--target", str(self.target), "--state", str(base)]),
                      redirect_stdout(io.StringIO())):
                    self.assertEqual(verify.main(), 2)
            build.assert_not_called()
        self.assertFalse(base.exists())
        self.assertFalse((self.target / ".kiro/marrow-verify").exists())

    def test_zero_or_skipped_tests_with_successful_process_cannot_verify(self):
        zero = '<TestRun><ResultSummary><Counters total="0" executed="0" passed="0" failed="0" notExecuted="0"/></ResultSummary></TestRun>'
        skipped = '<TestRun><ResultSummary><Counters total="1" executed="0" passed="0" failed="0" notExecuted="1"/></ResultSummary></TestRun>'
        for xml in (zero, skipped):
            def publish(command, cwd, env, timeout, log):
                (log.parent / "verify.trx").write_text(xml)
                return 0
            with patch.object(verify, "run_process", side_effect=publish):
                status, operation = verify.run_tests(self.target, self.directory,
                                                     {**self.config, "engine": str(verify.TOOLKIT)}, "pure")
            self.assertEqual(status, "PARTIALLY_IMPLEMENTED")
            self.assertEqual(operation["counts"]["executed"], 0)

    def test_review_input_names_exact_spec_and_harness_without_changing_evidence(self):
        report = self.run_report()
        canonical_bytes = (self.directory / f'run-{report["runId"]}.json').read_bytes()
        with patch.object(verify, "validate_binding", return_value=self.inputs):
            result = verify.review_input(self.target, self.directory, self.config)
        self.assertEqual(result["evidenceSha256"], verify.sha(canonical_bytes))
        self.assertEqual(result["reviewInventory"]["specFiles"], {
            key: f"{self.spec}/{name}" for key, name in verify.adopt.SPEC_FILES.items()
        })
        self.assertEqual(
            [Path(path).name for path in result["reviewInventory"]["harnessFiles"]],
            ["ShelfVerificationTests.cs", "ShelfReservations.Marrow.Tests.csproj"],
        )
        self.assertNotIn("reviewInventory", json.loads(canonical_bytes))

    def test_review_rejects_stale_and_changed_inputs(self):
        self.run_report(days_old=1)
        with patch.object(verify, "validate_binding", return_value=self.inputs):
            with self.assertRaisesRegex(verify.Refusal, "stale"):
                verify.current_result(self.target, self.directory, self.config, "full")
        self.run_report()
        with patch.object(verify, "validate_binding", return_value={"source": "changed"}):
            with self.assertRaisesRegex(verify.Refusal, "stale"):
                verify.current_result(self.target, self.directory, self.config, "full")

    def test_review_cannot_elevate_plan_only_or_failed_evidence(self):
        path = self.target / ".kiro/marrow-verify"
        path.mkdir()
        for status in ("PLAN_ONLY", "FAILED", "VERIFIED_INTEGRATION"):
            report = self.run_report(status)
            saved = self.directory / f'run-{report["runId"]}.json'
            review = {"runId": report["runId"], "evidenceSha256": verify.sha(saved.read_bytes()),
                      "verdict": "PASS", "findings": ["Synthetic review fixture."]}
            verify.put(path / f'review-{report["runId"]}.json', review)
            with patch.object(verify, "validate_binding", return_value=self.inputs):
                if status == "FAILED":
                    with self.assertRaisesRegex(verify.Refusal, "did not pass"):
                        verify.review_check(self.target, self.directory, self.config, report["runId"])
                else:
                    result = verify.review_check(self.target, self.directory, self.config, report["runId"])
                    self.assertEqual(result["status"], status)
                    self.assertEqual(result["review"], "PASS")

    def test_changed_report_or_other_registration_cannot_be_reviewed(self):
        report = self.run_report()
        saved = self.directory / f'run-{report["runId"]}.json'
        original = saved.read_bytes()
        verify.put(saved, {**report, "status": "PLAN_ONLY"})
        with self.assertRaisesRegex(verify.Refusal, "mismatched"):
            verify.current_result(self.target, self.directory, self.config, "full")
        saved.write_bytes(original)
        with self.assertRaisesRegex(verify.Refusal, "mismatched"):
            verify.current_result(self.target, self.directory, {**self.config, "registration": "other"}, "full")

    def test_checkbox_progress_cannot_change_audited_task_text(self):
        tasks = self.target / self.spec / "tasks.md"
        tasks.write_text(tasks.read_text().replace("- [ ] 14.", "- [x] 14."))
        self.assertEqual(verify.spec_fingerprint(self.target, self.spec, allow_progress=True), self.inputs["spec"])
        tasks.write_text(tasks.read_text() + "Different requirement")
        self.assertNotEqual(verify.spec_fingerprint(self.target, self.spec, allow_progress=True), self.inputs["spec"])

    def test_task_evidence_distinguishes_events_artifacts_and_real_tests(self):
        event = {"spec_name": str(self.target / self.spec / "tasks.md"),
                 "task_name": "Demonstrate the finite history", "task_success": True}
        self.assertEqual(hooks.task_evidence(self.target, self.directory, self.config,
                                            {**event, "spec_name": "unrelated"})["status"], "IGNORED")
        with self.assertRaisesRegex(verify.Refusal, "task execution failed"):
            hooks.task_evidence(self.target, self.directory, self.config, {**event, "task_success": False})
        with self.assertRaisesRegex(verify.Refusal, "unique current"):
            hooks.task_evidence(self.target, self.directory, self.config, {**event, "task_name": "unknown"})
        with self.assertRaisesRegex(verify.Refusal, "Planning evidence"):
            hooks.task_evidence(self.target, self.directory, {**self.config, "profile": "plan-only"}, event)
        with self.assertRaises(FileNotFoundError):
            hooks.task_evidence(self.target, self.directory, self.config, event)
        for rel in verify.TASKS["14"]["artifacts"]:
            path = self.target / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("Representative artifact")
        with self.assertRaisesRegex(verify.Refusal, "No current verification"):
            hooks.task_evidence(self.target, self.directory, self.config, event)
        self.run_report("FAILED")
        with patch.object(verify, "validate_binding", return_value=self.inputs):
            with self.assertRaisesRegex(verify.Refusal, "not passed"):
                hooks.task_evidence(self.target, self.directory, self.config, event)
        self.run_report()
        with patch.object(verify, "validate_binding", return_value=self.inputs):
            evidence = hooks.task_evidence(self.target, self.directory, self.config, event)
        self.assertEqual(evidence["status"], "PASSED")
        self.assertEqual(evidence["scope"], "implemented-subset")
        self.assertEqual(set(evidence["requirements"]), set(evidence["requirementEvidence"]))
        self.assertNotIn("7.3", evidence["requirements"])
        self.assertNotIn("14.2", evidence["requirements"])
        self.assertFalse(evidence["markedComplete"])
        self.assertEqual(set(evidence["artifacts"]), set(verify.TASKS["14"]["artifacts"]))

    def test_scope_never_executes_commands_from_events(self):
        event = {"hook_event_name": "PostFileSave", "cwd": str(self.target),
                 "session_id": "fixture", "file_path": "README.md", "command": "foreign command"}
        with patch.object(hooks, "execute_run") as run:
            self.assertEqual(hooks.dispatch("H07", event, self.target, None)["status"], "IGNORED")
            with self.assertRaisesRegex(verify.Refusal, "outside"):
                hooks.dispatch("H07", {**event, "file_path": "/outside"}, self.target, None)
            run.assert_not_called()

    def test_nonempty_exact_trx_inventory_and_declared_seed(self):
        trx = self.directory / "test.trx"
        trx.write_text('''<TestRun><Results><UnitTestResult testName="Namespace.Generator" outcome="Passed">
            <Output><StdOut>generated=12; discarded=0; replay=104729,130363</StdOut></Output>
            </UnitTestResult></Results><ResultSummary><Counters total="1" executed="1" passed="1" failed="0" notExecuted="0"/>
            </ResultSummary></TestRun>''')
        tests, counts, sha = verify.trx_results(trx, {"Generator": 12})
        self.assertEqual(tests["Generator"]["generated"], 12)
        self.assertEqual(counts["executed"], 1)
        self.assertEqual(len(sha), 64)
        with self.assertRaisesRegex(verify.Refusal, "Unexpected"):
            verify.trx_results(trx, {})


if __name__ == "__main__":
    unittest.main()
