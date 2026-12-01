---
name: ghostlap-launch
description: Verify and open an authorized local Ghost Lap runtime with a short authoritative gameplay check.
---

Execute these operations directly in this chat. Reuse the same run ID throughout. On Windows replace the python3 prefix with `py -3` or `python` for an installed Python 3.10+. Do not invoke a workflow.

1. Run `python3 -B tools/bootstrap/ghostlap_workflow.py discover --application ghostlap`. If Python is missing, run the Bash or PowerShell host check in `docs/marrow-local/platforms.md`, then resume at discovery.
2. Select only an explicitly authorized project and URL. If discovery has one matching candidate and URL, submit the scoped Kiro approval for borrowing and isolated guest testing with `python3 -B tools/bootstrap/ghostlap_workflow.py authorize RUN_ID --path borrowed --project PROJECT --url URL --consent borrow-and-test`. If ambiguous, ask which project and URL are authorized. For an explicitly chosen owned path use `--path fresh --consent use-owned-and-test`, or `--path fresh --consent provision-and-test` with authorization for fresh provisioning.
3. Run the same helper with `prepare RUN_ID` and `ready RUN_ID`. If the browser MCP packages were just installed and their server is absent, reconnect MCP or start a fresh chat and resume the same run from the ready checkpoint.
4. Use the workspace `playwright` MCP tool `bind_launch_run` with RUN_ID, and require the returned application to be ghostlap. Navigate once to the bound URL, use `browser_snapshot` to locate the Solo Run button, click its reference with `browser_click`, and take a snapshot confirming Choose your head and Begin run. Close the isolated browser with `browser_close` even on failure. Load each named MCP tool on demand if needed.
5. Run `python3 -B tools/bootstrap/ghostlap_workflow.py verify RUN_ID`. This creates only the short test guest/gameplay scenario and requires actual authoritative movement. After success run the same helper with `open RUN_ID`. Report the verified URL and actual opener result.

Stop on missing authorization or failed verification. Use only the guarded opener.
