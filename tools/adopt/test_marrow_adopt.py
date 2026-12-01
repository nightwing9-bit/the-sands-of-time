"""Focused tests for the native workflow's local adoption boundary."""
import argparse
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import marrow_adopt as adopt


class AdoptionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = adopt.current_engine()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="adoption fixture ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.objective = "Record and restore stock"
        self.write("Stock.cs", "class Stock {}\n")
        (self.root / ".kiro").mkdir()
        adopt.put(self.root / adopt.BINDING, dict(schemaVersion=1, targetRoot=str(self.root),
                                                    objective=self.objective))
        engine = patch.object(adopt, "current_engine", return_value=self.engine)
        engine.start()
        self.addCleanup(engine.stop)

    def write(self, relative, content):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path

    def start(self):
        root, objective = adopt.selected_target(self.root)
        self.run = adopt.begin(root, objective)
        self.folder = root / adopt.STATE / self.run["runId"]
        self.previous = None

    def call(self, command, stage=None, attempt=None, run_id=None):
        args = argparse.Namespace(command=command, stage=stage, attempt=attempt,
                                  run=self.run["runId"] if run_id is None else run_id)
        return adopt.execute(self.root, self.objective, args)

    def handoff(self, stage, **overrides):
        role = stage.split("-")[0]
        value = {k: typ() for k, typ in adopt.FIELDS[role].items()}
        evidence = ["E1"]
        if stage == "cartographer":
            value.update(profile=dict(language="csharp", backend="dotnet", framework="net10.0",
                                      history="ordered", features=["record", "restore"]),
                         evidence=[dict(id="E1", path="Stock.cs", lines="1-1",
                                        symbol="class Stock", observation="Domain class")])
            for key in ("runtime", "layers", "goals"):
                value[key] = [dict(evidenceIds=evidence)]
            for key in ("authority", "history", "storage", "versions"):
                value[key] = dict(evidenceIds=evidence)
        elif stage == "architect":
            value.update(primaryPattern="P01", additionalPatterns=["P04"],
                         reusedProjects=["Marrow.Infrastructure"], engineReferences=["ITimelineEngine"],
                         engineCatalogVersion=self.engine[1]["catalogVersion"], targetEvidenceIds=evidence,
                         unsupported=["Shipped Python binding"], dependencyVerdict="conditional",
                         dependencyProposal=dict(mode="shipped-engine", components=["Marrow.Infrastructure"],
                                                 references=[{"from": "Marrow.Infrastructure", "to": "Marrow.Timeline"}]))
        elif stage == "designer":
            value.update(targetEvidenceIds=evidence, engineReferences=["ITimelineEngine"],
                         invariantIds=["INV-DET"], testScenarios=["Fold"],
                         proposedTypes=[dict(name="StockTransition", kind="adapter", exists=False)])
        elif stage == "composer":
            value.update(evidenceIds=evidence, specDir=self.run["specDir"],
                         files={k: f'{self.run["specDir"]}/{f}' for k, f in adopt.SPEC_FILES.items()})
        else:
            check = adopt.data(self.folder / "composer.check.json")
            value.update(attempt=int(stage[-1]), verdict="PASS", specSha256=check["specSha256"],
                         coverage=[dict(invariantId="INV-DET", state="proposed", evidence="Task 1")])
        value.update(schemaVersion=1, runId=self.run["runId"], targetId=self.run["targetId"], summary="Stock history")
        if role == "auditor":
            value["previousSha256"] = check["sha256"]
        elif self.previous:
            value["previousSha256"] = self.previous
        value.update(overrides)
        adopt.put(self.folder / f"{stage}.json", value)

    def validate(self, stage, **overrides):
        self.handoff(stage, **overrides)
        attempt = int(stage[-1]) if stage.startswith("auditor-") else None
        result = self.call("validate", "auditor" if attempt else stage, attempt)
        self.previous = result["sha256"]
        return result

    def drafts(self, link="1.1", task="Implement recorded stock"):
        files = {
            "requirements": "# Requirements Document\n\n### Requirement 1\n"
                            "#### Acceptance Criteria\n1. WHEN recording THE SYSTEM SHALL retain stock.\n",
            "design": "\n".join(f"## {name}" for name in
                      ("Overview", "Architecture", "Components and Interfaces", "Data Models",
                       "Error Handling", "Testing Strategy")) + "\n",
            "tasks": f"# Implementation Plan\n\n- [ ] 1. {task}\n  _Requirements: {link}_\n",
            "blueprint": ("## Engine and catalog identity\n" + self.run["engine"]["catalogSha256"]
                          + "\n## Source snapshot identity\n" + self.run["sourceSnapshotSha256"]
                          + "\n## Source evidence\nStock.cs\n"),
        }
        for key, markdown in files.items():
            (self.folder / f"draft-{adopt.SPEC_FILES[key]}").write_text(markdown)

    def plan(self, compose=True):
        self.start()
        for stage in adopt.STAGES[:-1]:
            self.validate(stage)
        self.drafts()
        if compose:
            self.validate("composer")

    def test_explicit_target_with_spaces(self):
        self.start()
        self.assertIn(" ", self.run["targetRoot"])
        self.assertEqual(self.run["specDir"], ".kiro/specs/marrow-integration")

    def test_protected_toolkit_refused(self):
        with self.assertRaisesRegex(adopt.Refusal, "Protected"):
            adopt.selected_target(adopt.TOOLKIT)

    def test_unbound_target_refused(self):
        (self.root / adopt.BINDING).unlink()
        with self.assertRaises((adopt.Refusal, FileNotFoundError)):
            adopt.selected_target(self.root)

    def test_different_target_identity_refused(self):
        adopt.put(self.root / adopt.BINDING, dict(schemaVersion=1, targetRoot="/somewhere-else",
                                                   objective=self.objective))
        with self.assertRaisesRegex(adopt.Refusal, "target identity"):
            adopt.selected_target(self.root)

    def test_traversal_and_symlink_refused(self):
        with self.assertRaisesRegex(adopt.Refusal, "relative"):
            adopt.safe_path(self.root, "../../outside")
        (self.root / "outside.cs").symlink_to("/dev/null")
        with self.assertRaisesRegex(adopt.Refusal, "Symbolic"):
            self.start()

    def test_irrelevant_secret_is_excluded_from_source(self):
        self.write(".env.testing", "only a placeholder")
        self.write("private/client-secret.json", "{}")
        self.start()
        self.assertEqual(set(adopt.data(self.folder / "source-snapshot.json")), {"Stock.cs"})

    def test_existing_spec_and_kiro_files_preserved(self):
        spec = self.write(".kiro/specs/marrow-integration/requirements.md", "Original")
        steering = self.write(".kiro/steering/team.md", "Owner conventions")
        self.plan()
        self.validate("auditor-1")
        receipt = self.folder / "accepted.json"
        before = (receipt.read_bytes(), receipt.stat().st_ino, receipt.stat().st_mtime_ns)
        self.assertTrue(self.call("accept")["ok"])
        self.assertEqual((receipt.read_bytes(), receipt.stat().st_ino, receipt.stat().st_mtime_ns), before)
        self.assertEqual(self.run["specDir"], ".kiro/specs/marrow-integration-v2")
        self.assertEqual(spec.read_text(), "Original")
        self.assertEqual(steering.read_text(), "Owner conventions")

    def test_collision_after_allocation_preserves_occupant(self):
        self.plan(compose=False)
        sentinel = self.write(self.run["specDir"] + "/requirements.md", "Other plan")
        with self.assertRaisesRegex(adopt.Refusal, "collided"):
            self.validate("composer")
        self.assertEqual(sentinel.read_text(), "Other plan")

    def test_invalid_structured_handoff_refused(self):
        self.start()
        with self.assertRaisesRegex(adopt.Refusal, "fields"):
            self.validate("cartographer", runtime="not an array")

    def test_mismatched_run_id_refused(self):
        self.start()
        with self.assertRaisesRegex(adopt.Refusal, "handoff identity"):
            self.validate("cartographer", runId="0" * 32)
        with self.assertRaisesRegex(adopt.Refusal, "run identifier"):
            self.call("validate", "cartographer", run_id="../outside")

    def test_literal_source_anchor_required(self):
        self.start()
        with self.assertRaisesRegex(adopt.Refusal, "symbol is absent"):
            self.validate("cartographer", evidence=[dict(id="E1", path="Stock.cs", lines="1-1",
                                                           symbol="Invented", observation="Claim")])

    def test_unsupported_architecture_explicit(self):
        self.start()
        self.validate("cartographer", profile=dict(language="unknown", history="unknown"))
        with self.assertRaisesRegex(adopt.Refusal, "P06"):
            self.validate("architect", primaryPattern="P06")

    def test_nonexistent_engine_api_refused(self):
        self.start()
        self.validate("cartographer")
        with self.assertRaisesRegex(adopt.Refusal, "engineReferences"):
            self.validate("architect", engineReferences=["TimeTravelAsync"])

    def test_unknown_engine_invocation_in_spec_is_refused(self):
        self.plan(compose=False)
        draft = self.folder / "draft-design.md"
        draft.write_text(draft.read_text() + "\nCall engine.TimeTravelAsync() to restore.\n")
        with self.assertRaisesRegex(adopt.Refusal, "unknown ITimelineEngine member"):
            self.validate("composer")

    def test_stale_engine_source_and_catalog_identity_refused(self):
        self.start()
        self.handoff("cartographer")
        with patch.object(adopt, "current_engine", return_value=(self.engine[0], {"stale": True})):
            with self.assertRaisesRegex(adopt.Refusal, "identity changed"):
                self.call("validate", "cartographer")
        with patch.dict(os.environ, {"MARROW_ENGINE_ROOT": str(self.root)}):
            real = self.__class__.__dict__["real_current_engine"]
            with self.assertRaisesRegex(adopt.Refusal, "Catalog evidence"):
                real()

    def test_missing_required_spec_file_fails_acceptance(self):
        self.plan()
        self.validate("auditor-1")
        (self.root / self.run["specDir"] / "design.md").unlink()
        with self.assertRaises(FileNotFoundError):
            self.call("accept")

    def test_broken_task_references(self):
        self.plan(compose=False)
        self.drafts(link="1.9")
        with self.assertRaisesRegex(adopt.Refusal, "broken requirement"):
            self.validate("composer")

    def test_indented_requirement_subbullet_is_recognized(self):
        self.plan(compose=False)
        path = self.folder / "draft-tasks.md"
        path.write_text(path.read_text().replace("  _Requirements:", "  - _Requirements:"))
        self.assertTrue(self.validate("composer")["ok"])

    def test_missing_or_failed_audit(self):
        self.plan()
        with self.assertRaises(FileNotFoundError):
            self.call("accept")
        self.validate("auditor-1", verdict="BLOCKED")
        with self.assertRaisesRegex(adopt.Refusal, "BLOCKED"):
            self.call("accept")
        self.assertFalse((self.folder / "accepted.json").exists())

    def test_spec_edit_invalidates_audit(self):
        self.plan()
        self.validate("auditor-1")
        path = self.root / self.run["specDir"] / "design.md"
        path.write_text(path.read_text() + "\nChanged after audit.\n")
        with self.assertRaisesRegex(adopt.Refusal, "handoff.*changed"):
            self.call("accept")

    def test_read_only_audit_recheck_preserves_the_spec_and_receipts(self):
        self.plan()
        self.validate("auditor-1")
        accept = argparse.Namespace(command="accept", run=self.run["runId"], stage=None, attempt=None)
        receipt = self.folder / "accepted.json"
        before = self.call("accept")
        original = receipt.read_bytes()
        metadata = receipt.stat()
        roots = ((), (self.root,))
        with patch.object(adopt, "workspace_policy", return_value=roots):
            with self.assertRaisesRegex(adopt.Refusal, "read-only"):
                adopt.selected_target(self.root)
            root, objective = adopt.selected_target(self.root, read_only=True)
            self.assertEqual(adopt.execute(root, objective, accept, read_only=True), before)
            self.assertEqual(receipt.read_bytes(), original)
            self.assertEqual((receipt.stat().st_ino, receipt.stat().st_mtime_ns),
                             (metadata.st_ino, metadata.st_mtime_ns))
            # Rechecking the evidence is still read-only if its final receipt is absent.
            receipt.unlink()
            self.assertEqual(adopt.execute(root, objective, accept, read_only=True), before)
            self.assertFalse(receipt.exists())
            changed_spec = root / self.run["specDir"] / "design.md"
            changed_spec.write_text(changed_spec.read_text() + "\nUnreviewed edit.\n")
            with self.assertRaises(adopt.Refusal):
                adopt.execute(root, objective, accept, read_only=True)

    def test_different_audit_digest_refused(self):
        self.plan()
        with self.assertRaisesRegex(adopt.Refusal, "does not match"):
            self.validate("auditor-1", specSha256="0" * 64)

    def test_target_source_or_kiro_change_invalidates_run(self):
        self.write(".kiro/steering/team.md", "Original")
        self.plan()
        self.validate("auditor-1")
        self.write(".kiro/steering/team.md", "Changed")
        with self.assertRaisesRegex(adopt.Refusal, "Kiro files changed"):
            self.call("accept")
        self.write(".kiro/steering/team.md", "Original")
        self.write("Stock.cs", "class ChangedStock {}\n")
        with self.assertRaisesRegex(adopt.Refusal, "source changed"):
            self.call("accept")

    def test_one_revision_requires_changed_bytes_and_new_audit(self):
        self.plan()
        prior = adopt.data(self.folder / "designer.check.json")["sha256"]
        first = self.validate("auditor-1", verdict="NEEDS_REVISION")
        self.assertEqual(self.call("begin-revision")["action"], "revise")
        self.previous = prior
        self.drafts(task="Implement corrected recorded stock")
        self.validate("composer")
        self.assertFalse((self.folder / "accepted.json").exists())
        with self.assertRaisesRegex(adopt.Refusal, "does not match"):
            self.validate("auditor-2", specSha256=first["specSha256"])
        second = self.validate("auditor-2")
        self.assertNotEqual(first["specSha256"], second["specSha256"])
        self.assertEqual(self.call("begin-revision")["action"], "none")
        self.assertEqual(self.call("accept")["attempt"], 2)

    def exhausted_plan(self):
        self.plan()
        designer = adopt.data(self.folder / "designer.check.json")["sha256"]
        self.validate("auditor-1", verdict="NEEDS_REVISION")
        self.call("begin-revision")
        self.previous = designer
        self.drafts(task="First correction")
        self.validate("composer")
        self.validate("auditor-2", verdict="NEEDS_REVISION")
        return designer

    def test_recovery_requires_two_unresolved_audits_and_revised_content(self):
        self.plan()
        self.validate("auditor-1", verdict="NEEDS_REVISION")
        with self.assertRaisesRegex(adopt.Refusal, "two completed"):
            self.call("authorize-recovery")
        with self.assertRaises((adopt.Refusal, FileNotFoundError)):
            self.validate("auditor-3")

    def test_one_explicit_recovery_preserves_audit_and_rechecks_new_bytes(self):
        designer = self.exhausted_plan()
        with self.assertRaisesRegex(adopt.Refusal, "exhausted"):
            self.call("begin-revision")
        old = (self.folder / "auditor-2.json").read_bytes()
        self.call("authorize-recovery")
        with self.assertRaisesRegex(adopt.Refusal, "Only one recovery"):
            self.call("authorize-recovery")
        self.assertEqual(self.call("begin-revision")["audit"], "auditor-2.json")
        with self.assertRaisesRegex(adopt.Refusal, "revised specification"):
            self.validate("auditor-3")
        (self.folder / "auditor-3.json").unlink()
        self.previous = designer
        self.drafts(task="Explicit recovery correction")
        self.validate("composer")
        self.validate("auditor-3")
        self.assertEqual(self.call("accept")["attempt"], 3)
        self.assertEqual(self.call("begin-revision")["action"], "none")
        self.assertEqual((self.folder / "auditor-2.json").read_bytes(), old)

    real_current_engine = staticmethod(adopt.current_engine)


if __name__ == "__main__":
    unittest.main()
