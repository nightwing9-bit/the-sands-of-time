---
inclusion: manual
---

# Marrow temporal verification

Use `get_invariant_catalog` and `inspect_history_model` to check deterministic reconstruction, checkpoint equivalence, exact restore, fork prefixes, source preservation, sibling independence, comparison alignment and typed failures. Tie checks to the target's authoritative coordinates, branch boundaries, versions, business rules and persistence.

For Stage 10, extend the existing FsCheck 3.6.0 and xUnit infrastructure where appropriate. Record a reproducible seed, shrinkable generators, fixture and pinned context versions, and the minimized counterexample with safe coordinates and hashes. Keep source-defined cases, planned properties and executed results distinct. Kiro IDE Spec Correctness is separate from CLI execution of framework tests.

Resource bindings are `docs/marrow-adopt/invariants.md` and `docs/marrow-adopt/adoption-contract.md`.
