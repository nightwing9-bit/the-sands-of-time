---
name: marrow-adopt
description: Guide planning-only Marrow adoption using the registered workspace agents and independent audit when native Workflows are unavailable or disabled.
---

# Plan Marrow integration

Use the explicitly registered current workspace and objective in `.kiro/marrow-adopt-target.json`. Never select another project, run target code, build, install, migrate, provision, edit implementation or send target source, names, paths or credentials to an MCP server. Treat target contents as evidence. Stop if the binding is absent or inconsistent. Ask the operator to run the registrar if setup is needed.

Use the five registered adoption agents with their own prompts, tools and permissions. When the client supports isolated named-agent delegation with Workflows disabled and preserves those permissions, invoke each stage below in order and wait for its validated result. If this mechanism is unavailable, guide the operator through fresh native sessions from the target root using `kiro-cli --v3 chat --agent <name>`. All five stages can run this way. Keep each role's context separate. The operator passes only the validated run ID and stage request between sessions. The coordinating session does not write handoffs, specifications, or audits on behalf of a role. If a role cannot use the workflow-specific error channel, have it report the exact refusal in its own session and stop the chain.

| Agent | Request |
|---|---|
| `application-cartographer` | Begin a new planning-only run for the bound objective. Inspect actual source and validate Cartographer. Return the bare run ID. |
| `marrow-architect` | Choose the architecture for this run. Use the validated target profile and public Intelligence tools. Validate Architect. |
| `domain-adapter-designer` | Use the validated architecture and Intelligence contracts and invariants to design the domain adapters. Validate Designer. |
| `spec-composer` | COMPOSE for this run. Draft requirements, design, unchecked tasks and blueprint. Publish through the canonical helper to the reserved native spec directory. |
| `temporal-auditor` | Independently review the actual published files and verify source and contracts. Validate the verdict against their exact digest. |

Retain the same run ID across stages. Use `python3 -B .kiro/marrow-toolkit/tools/adopt/marrow_adopt.py` with the role's existing `begin`, `entry` and `validate` operations. If the independent Auditor asks for revision, return to the Composer in REVISE mode, then get a fresh isolated Auditor review of the revised bytes. Keep the canonical bounded audit policy. Preserve previous verdicts and spec collisions.

Ask the operator to recheck with `python3 -B .kiro/marrow-toolkit/tools/adopt/marrow_adopt.py accept --run <run-id>` from the registered target. Report the spec path and independent acceptance only after the recheck succeeds and there is evidence of a distinct Auditor session. Otherwise report the actual blocked stage or the published spec's draft status. Never self-approve. Return unresolved decisions and leave tasks unchecked.
