# Verify a Marrow integration

Use the existing registrar and select the target, spec, audited run, execution profile and private state. The verifier keeps source and workspace settings intact. [Verification contract](verification-contract.md) · [Property testing](property-testing.md) · [Registration](registration.md)

From an explicitly registered target, set `MARROW_VERIFY_STATE` to an absolute owner-only directory outside the target. The operator runs the following with the approved spec and an already isolated database.

```sh
verify=.kiro/marrow-toolkit/tools/verify/marrow_verify.py
python3 -B "$verify" configure --registration-state /private/registrations \
  --spec .kiro/specs/marrow-integration-v6 --adoption-run AUDITED_RUN --profile shelf \
  --plan-origin /absolute/accepted-fixture --approve-derivation --approve-build \
  --database /private/owned-db/ready.json
python3 -B "$verify" run
python3 -B "$verify" review-input
```

An ordinary registered target can use its own audit without derivation flags. With the authorized trust boundary and the exact inputs still present, `run --mode pure` executes the narrow profile. Use the full profile for database-backed evidence. The optional PostgreSQL helper has `setup --state ABSOLUTE_PRIVATE_DIRECTORY --port RESERVED_LOOPBACK_PORT --approved` and `remove --state ABSOLUTE_PRIVATE_DIRECTORY` operations. Obtain owner approval before setup for the single cached local Docker image. Remove checks the exact container ID, image and ownership label. No tooling installs are part of the runner.

Use `/workflow run marrow-verify` after the operator run, or use `/marrow-verify` with Workflows disabled. The named fallback can use a separate session from the same target with `kiro-cli --v3 chat --agent temporal-auditor` and request **VERIFY IMPLEMENTATION**. Only the Auditor writes the review. It can invoke the same review commands; the operator can recheck with `python3 -B "$verify" review-check --run RUN_ID`. [Native workflow](../../.kiro/workflows/marrow-verify.workflow.json) · [Named Skill](../../.kiro/skills/marrow-verify/SKILL.md)

| Hook | Scope | Deterministic operation |
| --- | --- | --- |
| H06 `marrow-contract-synchronizer` | Saved OpenAPI/generated artifacts or Shelf adapter project | Existing TypeScript generation into scratch and byte comparison, or dependency mapping and catalog validation |
| H07 `marrow-temporal-invariant-guard` | Saved Shelf adapter/host | Authorized pure test subset for the adapter or current full evidence for the host |
| H08 `marrow-integration-task-verification` | Post-task event for the bound spec | Check mapped requirement IDs, artifacts and exact fresh full-profile evidence |

CLI V3 documents its file and spec-task triggers. File events concern agent writes. Fixture tests cover the handler envelope and refusal on missing identity. Native behavior depends on the events supported by the installed Kiro client. [Kiro hook events](https://kiro.dev/docs/hooks/types/)
