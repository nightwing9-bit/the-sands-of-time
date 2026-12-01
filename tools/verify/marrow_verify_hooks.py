"""Advisory Kiro verification hooks. Event fields are data, never executable commands."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from marrow_verify import (TOOLKIT, Refusal, contents, current_result, exclusive, execute_run, put, read_json,
                           register, require, safe_path, sha, state_for, utc, validate_binding,
                           check_shelf_dependencies, SHELF_DIR, SHELF_FILES, TASKS)
from marrow_power import validate_installation

EVENTS = {"H06": "PostFileSave", "H07": "PostFileSave", "H08": "PostTaskExec"}
SANDS = "web/packages/contracts"
SANDS_FILES = {f"{SANDS}/openapi/hosts-api.json", f"{SANDS}/src/generated/hosts-api.ts",
               f"{SANDS}/src/generated/contract-version.ts", f"{SANDS}/scripts/generate-ts.mjs"}
SHELF_CONTRACT = {f"{SHELF_DIR}/{SHELF_FILES[2]}"}
SHELF_INVARIANT = {f"{SHELF_DIR}/{name}" for name in SHELF_FILES[:2]}


def change_path(root, raw):
    require(isinstance(raw, str) and raw and len(raw) < 4096, "File-save event has no supported file identity.")
    path = Path(raw)
    if path.is_absolute():
        require(path.is_relative_to(root), "File-save path is outside the selected workspace.")
        path = path.relative_to(root)
    require(".." not in path.parts, "Unsafe file-save path.")
    rel = path.as_posix()
    safe_path(root, rel)
    return rel


def sands_contract(root, document=None):
    validate_installation(TOOLKIT, root)
    node = shutil.which("node")
    require(node, "The pinned contract generator requires Node.")
    generator = safe_path(root, f"{SANDS}/scripts/generate-ts.mjs")
    document = document or safe_path(root, f"{SANDS}/openapi/hosts-api.json")
    with tempfile.TemporaryDirectory(prefix="marrow-contract-") as scratch:
        result = subprocess.run([node, str(generator), str(document), scratch], cwd=root,
                                env={k: os.environ[k] for k in ("PATH", "SYSTEMROOT") if k in os.environ},
                                capture_output=True, timeout=20)
        require(result.returncode == 0, "The shipped generator could not check the committed OpenAPI document.")
        mismatches = [file for file in ("hosts-api.ts", "contract-version.ts")
                      if contents(Path(scratch) / file) != contents(safe_path(root, f"{SANDS}/src/generated/{file}"))]
        return {"status": "FAILED" if mismatches else "PASSED", "mismatches": mismatches,
                "check": "committed OpenAPI to generated TypeScript", "inputSha256": sha(contents(document))}


def task_evidence(root, directory, config, event):
    spec_path = event.get("spec_name")
    task_name = event.get("task_name")
    require(isinstance(spec_path, str) and isinstance(task_name, str)
            and 0 < len(task_name) <= 512 and type(event.get("task_success")) is bool,
            "Post-task event lacks a supported spec and task identity. Use the direct verification runner.")
    if change_path(root, spec_path) != f'{config["spec"]}/tasks.md':
        return {"status": "IGNORED", "reason": "Event concerns a different specification."}
    require(event["task_success"], "Kiro reported that this task execution failed.")
    require(config["profile"] != "plan-only", "Planning evidence cannot verify an implementation task.")
    tasks = contents(safe_path(root, f'{config["spec"]}/tasks.md'))
    rows = re.findall(r"(?m)^ *- \[([ xX])\] (\d+(?:\.\d+)*)\. +(.*?) *$", tasks.decode())
    matches = [(mark, ident) for mark, ident, title in rows if task_name in (title, f"{ident}. {title}")]
    require(len(matches) == 1, "Native task name does not identify a unique current specification task.")
    mark, task_id = matches[0]
    task = TASKS.get(task_id)
    require(task, "No deterministic evidence mapping for this task.")
    artifacts = {rel: sha(contents(safe_path(root, rel))) for rel in task["artifacts"]}
    report, fingerprint = current_result(root, directory, config, "full")
    require(report["status"] == "VERIFIED_INTEGRATION"
            and all(report["operation"]["tests"].get(name, {}).get("outcome") == "Passed" for name in task["tests"]),
            "The task's required current tests have not passed.")
    return {"status": "PASSED", "task": task_id, "scope": task["scope"],
            "requirements": list(task["requirementEvidence"]), "requirementEvidence": task["requirementEvidence"],
            "nativeTaskSuccess": True, "markedComplete": mark.lower() == "x", "artifacts": artifacts,
            "taskFileSha256": sha(tasks), "runId": report["runId"], "evidenceSha256": fingerprint}


def dispatch(hook, event, root, state):
    if event.get("hook_event_name") != EVENTS[hook]:
        return {"status": "IGNORED", "reason": "Different event."}
    require(event.get("cwd") == str(root) and isinstance(event.get("session_id"), str)
            and 0 < len(event["session_id"]) <= 128, "Event workspace or session identity is ambiguous.")
    relative = None
    if hook in ("H06", "H07"):
        relative = change_path(root, event.get("file_path"))
        accepted = SANDS_FILES if root == TOOLKIT and hook == "H06" else (
            SHELF_CONTRACT if hook == "H06" else SHELF_INVARIANT)
        if relative not in accepted:
            return {"status": "IGNORED", "reason": "Outside the verification hook scope."}
    if root == TOOLKIT and hook == "H06" and relative in SANDS_FILES:
        return sands_contract(root)
    require(state is not None, "Set MARROW_VERIFY_STATE to the owner-configured private state directory.")
    directory = state_for(state, root)
    config = read_json(directory / "binding.json")
    require(register.target_identity(root, TOOLKIT, Path(config["engine"])) == config["target"],
            "Configured target identity changed.")
    with exclusive(directory):
        try:
            if hook == "H06":
                require(config["profile"] == "shelf", "No contract mapping for this target.")
                inputs = validate_binding(root, config)
                check_shelf_dependencies(root)
                result = {"status": "PASSED", "file": relative, "catalog": inputs["catalog"],
                          "inputSha256": sha(contents(safe_path(root, relative)))}
            elif hook == "H08":
                result = task_evidence(root, directory, config, event)
            elif relative == f"{SHELF_DIR}/ShelfHost.cs":
                report, fingerprint = current_result(root, directory, config, "full")
                require(report["status"] == "VERIFIED_INTEGRATION", "Run the authorized full profile for the host change.")
                result = {"status": "PASSED", "file": relative, "runId": report["runId"], "evidenceSha256": fingerprint}
            else:
                try:
                    report, _ = current_result(root, directory, config, "pure")
                    cached = True
                except (OSError, Refusal):
                    report = execute_run(root, directory, config, "pure")
                    cached = False
                passed = (report["status"] == "PARTIALLY_IMPLEMENTED"
                          and report["operation"].get("counts", {}).get("passed") == 2
                          and all(report["operation"].get("tests", {}).get(name, {}).get("outcome") == "Passed"
                                  for name in ("Generated_transition_and_codecs_preserve_shelf_state",
                                               "Strict_codecs_refuse_invalid_payloads"))
                          and report["operation"]["tests"]["Generated_transition_and_codecs_preserve_shelf_state"]
                              .get("generated") == 200)
                result = {"status": "PASSED" if passed else report["status"], "runId": report["runId"],
                          "cached": cached, "file": relative, "scope": "pure", "operation": report["operation"]}
        except (OSError, Refusal, ValueError, subprocess.SubprocessError) as error:
            result = {"status": "BLOCKED", "reason": str(error) if isinstance(error, Refusal)
                      else "Current artifacts or test evidence are unavailable."}
        receipt = {"schemaVersion": 1, "hook": hook, "event": EVENTS[hook], "target": config["target"],
                   "sessionSha256": sha(event["session_id"].encode()), "time": utc().isoformat(), **result}
        put(directory / f"receipt-{hook}.json", receipt)
    return receipt


def main():
    os.umask(0o077)
    try:
        require(len(sys.argv) == 2 and sys.argv[1] in EVENTS, "Select a supported verification hook.")
        raw = sys.stdin.buffer.read(32769)
        require(0 < len(raw) <= 32768, "Hook payload is missing or too large.")
        event = register.json_object(raw, "hook event")
        state = Path(os.environ["MARROW_VERIFY_STATE"]) if os.environ.get("MARROW_VERIFY_STATE") else None
        result = dispatch(sys.argv[1], event, Path.cwd(), state)
    except (Refusal, OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        result = {"status": "BLOCKED", "reason": str(error) if isinstance(error, Refusal)
                  else "Hook prerequisites are unavailable."}
    encoded = json.dumps(result, sort_keys=True)
    print(encoded, file=sys.stdout if result["status"] in ("PASSED", "IGNORED") else sys.stderr)
    return 0 if result["status"] in ("PASSED", "IGNORED") else 1


if __name__ == "__main__":
    sys.exit(main())
