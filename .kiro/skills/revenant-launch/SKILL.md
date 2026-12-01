---
name: revenant-launch
description: Verify and open the local Revenant prepared scenario and its policy comparison.
---

Execute these operations directly in this chat. Reuse the same run ID throughout. On Windows replace the python3 prefix with `py -3` or `python` for an installed Python 3.10+. Do not invoke a workflow.

1. Run `python3 -B tools/bootstrap/ghostlap_workflow.py discover --application revenant`. If Python is missing, use the Bash or PowerShell host check in `docs/marrow-local/platforms.md` and resume at discovery.
2. Obtain scoped authorization to serve the prepared frontend and run its isolated demo checks. Submit `python3 -B tools/bootstrap/ghostlap_workflow.py authorize RUN_ID --path prepared --consent serve-and-test` via the Kiro permission prompt. Use the same helper for `prepare RUN_ID` and `ready RUN_ID`. This application needs only the prepared static assets.
3. Use the workspace `playwright` MCP `bind_launch_run` with RUN_ID and confirm it reports revenant. Call `verify_prepared_revenant` with no arguments. It completes and closes the isolated browser. Load these named MCP tools on demand if needed. If the pinned packages were just installed and the server is absent, reconnect it or start a fresh chat and resume the same run.
4. After the prepared scenario passes, run `python3 -B tools/bootstrap/ghostlap_workflow.py verify RUN_ID` followed by the same helper with `open RUN_ID`. Report the verified URL, 09:00 policy comparison and actual opener result.

Stop on missing authorization or failed verification. Use only the guarded opener.
