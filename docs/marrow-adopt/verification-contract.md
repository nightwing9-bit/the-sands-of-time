# Marrow Verify v1

The owner selects the registered target by canonical absolute path and chooses its spec, accepted adoption run, verification profile and external owner-only state. A trusted operator can mark preserved plan workspaces as read-only references in the local workspace policy. Their audited evidence remains readable. Running verification on a reference requires an unregistered `plan-only` binding and writes reports only to separate private state. The verifier does not write review receipts in a preserved workspace. A derived implementation requires explicit derivation approval, exact original source files and a matching audited spec. The plan review remains evidence of the original design.

`configure` accepts only known profiles. `--approve-build` authorizes the exact source, engine, spec, harness and SDK/build-configuration fingerprints presented at configuration. Apply a new authorization after review of changes. The Shelf profile checks direct project dependencies and uses the built-in test project. Registration alone permits no code execution. The runner invokes .NET with an argument array, a bounded process lifetime, a limited inherited environment, the local NuGet cache and isolated build artifacts. The runtime verifies the isolated database marker and role before engine operations. Provisioning is a separate owner action.

| State | Exit | Meaning |
| --- | --- | --- |
| `PLAN_ONLY` | 0 | Current source matches the audited plan, with no executed integration |
| `VERIFIED_INTEGRATION` | 0 | Exact current full-profile test names and generated case counts passed |
| `FAILED` | 1 | A bounded build or actual test failed |
| `BLOCKED` | 2 | Authorization, registration, resource or evidence unavailable or stale |
| `PARTIALLY_IMPLEMENTED` | 3 | Evidence is incomplete, including a successful narrow pure run |

`run-<id>.json` in private state is the canonical report. `schemaVersion`, `runId`, `time`, `target`, `registration`, `plan`, `inputs`, `mode`, `operation`, `status`, `invariants` and `tasks` are stable v1 fields. Operation evidence includes command identity, result code, duration, exact test names, TRX SHA-256 and counters, outcomes, generated case counts and seed when applicable. Raw test streams and credentials are excluded from reports. Reports and current pointers are written atomically under a target-scoped lock. A current pointer is valid for thirty minutes, while all bound inputs continue to match. Checkbox-only progress in the derived target does not change execution validity. The audited spec bytes and original adoption audit remain independently recoverable.

`review-input` exposes current full-profile evidence for the selected workspace. A separate Temporal Auditor writes `.kiro/marrow-verify/review-<id>.json` with `runId`, `evidenceSha256`, `verdict` and `findings`. `review-check` rechecks identity, freshness, digest and deterministic status before writing the workflow gate. The native session or workflow record supplies reviewer provenance. In an ordinary same-user shell the owner controls private state and the trusted toolchain.

H06–H08 are advisory. The hook input must match the current working directory and session. H07 can run an already authorized narrow profile or reuse exact current evidence. H08 binds mapped task ID, current task bytes, artifacts and passing test evidence. Check event support on the installed Kiro client. A missing task or file identity fails closed.
