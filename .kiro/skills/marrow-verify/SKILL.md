---
name: marrow-verify
description: Verify current Marrow integration evidence with the deterministic runner and an independent Temporal Auditor when Workflows are unavailable.
---

# Verify Marrow implementation

Use the current registered workspace and the owner-selected verification profile. Have the operator configure the private state, authorize any exact build inputs, and run the deterministic verifier as described in the [verification guide](../../marrow-toolkit/docs/marrow-adopt/verification.md). Use the resulting report even when it is blocked, partial or failed. Plan-only means the accepted plan was validated against the source and catalog.

Use a separate Temporal Auditor session in **VERIFY IMPLEMENTATION** mode. Use native isolated delegation only when the client preserves the named agent's permissions. Otherwise the operator launches a separate session from the registered workspace with `kiro-cli --v3 chat --agent temporal-auditor` and requests **VERIFY IMPLEMENTATION**. Keep the original and Auditor sessions separate. The Auditor uses the four applicable Intelligence tools and the runner's `review-input` and `review-check` commands. The coordinating session does not author the Auditor's review.

Have the Auditor open the exact files named in `reviewInventory`, including all four specification files, the applicable implementation and oracle, and the trusted harness. For `implemented-subset` tasks, assess each `requirementEvidence` claim against the actual results and keep remaining accepted plan work open. A substantive gap in the mapped proof prevents independent PASS.

Report the exact deterministic status and the independent outcome. A failed verification, stale report, or unavailable independent session remains pending or failed as applicable. Keep existing specs and source intact.
