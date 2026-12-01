"""Kiro V3 command hooks for the Ghost Lap launch profiles."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys
import time

import ghostlap_workflow as workflow
import marrow_local as local
import revenant_runtime as revenant

HOOKS = {
    "marrow-environment-discovery": ("SessionStart", "discover"),
    "marrow-installation-preflight": ("PreToolUse", "prepare"),
    "marrow-dependency-verification": ("PostToolUse", "prepare"),
    "marrow-runtime-readiness": ("PostToolUse", "ready"),
    "ghostlap-launch-completion-gate": ("PreToolUse", "open"),
}
SHELL_TOOLS = ("execute_bash", "execute_pwsh")
COMMAND = r"(?:python3|python|py -3) -B tools/bootstrap/ghostlap_workflow\.py "
RUN_ID = workflow.ID_PATTERN
BORROW = (
    rf"{COMMAND}authorize ({RUN_ID}) --path borrowed --project ({workflow.PROJECT_PATTERN}) "
    r"--url (http://(?:localhost|127\.0\.0\.1):[0-9]{1,5}/) --consent borrow-and-test"
)
OWNED = rf"{COMMAND}authorize ({RUN_ID}) --path fresh --consent (use-owned-and-test|provision-and-test)"
MAX_EVENT_BYTES = 262144


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def bad_constant(_):
    raise ValueError("Invalid JSON number")


def parse_json(text):
    return json.loads(text, object_pairs_hook=unique_object, parse_constant=bad_constant)


def validate_event(event, trigger):
    workflow.require(isinstance(event, dict) and event.get("hook_event_name") == trigger,
                     "Unexpected Kiro event.")
    session = event.get("session_id")
    cwd = event.get("cwd")
    workflow.require(isinstance(session, str) and re.fullmatch(workflow.SESSION_PATTERN, session),
                     "The native Kiro session identifier is missing or invalid.")
    workflow.require(isinstance(cwd, str) and Path(cwd).is_absolute() and Path(cwd).resolve() == local.ROOT
                     and Path.cwd().resolve() == local.ROOT, "Run this hook from the launch checkout.")
    return session


def operation_for(command, operation, trigger):
    if operation == "prepare" and trigger == "PreToolUse":
        match = re.fullmatch(BORROW, command)
        if match:
            return "authorize", match[1], argparse.Namespace(
                path="borrowed", project=match[2], url=local.local_url(match[3]), consent="borrow-and-test")
        match = re.fullmatch(rf"{COMMAND}authorize ({RUN_ID}) --path prepared --consent serve-and-test", command)
        if match:
            return "authorize", match[1], argparse.Namespace(
                path="prepared", project=None, url=None, consent="serve-and-test")
        match = re.fullmatch(OWNED, command)
        if match:
            return "authorize", match[1], argparse.Namespace(
                path="fresh", project=None, url=None, consent=match[2])
    suffix = r" --kiro-hooks" if operation == "prepare" else ""
    match = re.fullmatch(rf"{COMMAND}{operation} ({RUN_ID}){suffix}", command)
    if match:
        return operation, match[1], None
    if operation == "open" or (trigger == "PreToolUse" and
                               ("ghostlap_workflow" in command or "marrow_local" in command
                                or "marrow-local" in command)):
        workflow.require(False, "Use only the exact bounded launch command for this profile.")
    return None


def update_bounded(filename, key, value, limit):
    base = workflow.directory()
    for attempt in range(5):
        try:
            with local.lifecycle_lock(base, filename):
                file = base / (filename + ".json")
                records = (local.read_state(file) or {}).get("records", {})
                records.pop(key, None)
                records[key] = value
                local.write_state(file, {"schemaVersion": 1, "records": dict(list(records.items())[-limit:])})
                return
        except local.Failure as error:
            if error.code != "BUSY" or attempt == 4:
                raise
            time.sleep(0.025)


def environment(session):
    runtime = workflow.runtime_for("discover")
    runtime.discovery()
    machine = runtime.data["machine"]
    tools = machine["tools"]
    missing = [key for key in ("git", "dockerCli", "localDockerDaemon", "node", "npm") if not tools[key]]
    try:
        packages = workflow.package_readiness()
    except local.Failure:
        packages = ["node>=20"]
    update_bounded("hook-discovery", session, {"at": time.time(), "discovery": runtime.data}, 12)
    return {"scoutSession": session, "os": machine["os"], "architecture": machine["architecture"],
            "freeBytes": machine["storageFreeBytes"], "python": ".".join(map(str, sys.version_info[:3])),
            "docker": tools["dockerCli"], "daemon": tools["localDockerDaemon"], "compose": tools["composeVersion"],
            "node": tools["node"], "npm": tools["npm"], "packagesReady": not packages,
            "paths": runtime.data["supportedPaths"], "missing": missing + packages}


def preflight(record):
    runtime = workflow.prepare_preflight(record)
    path = record["selection"]["path"]
    if runtime is None:
        # A prepared application has no Docker dependencies.
        pass
    elif runtime.args.path == "borrowed":
        local.local_url(runtime.url)
        runtime.borrowed_containers()
    else:
        owner, rows = runtime.ownership()
        if not owner or runtime.needs_build(rows):
            workflow.require(runtime.args.allow_provision, "This run lacks authorization to provision an owned runtime.")
            runtime.owned_capacity(rows)
    packages = workflow.package_readiness()
    workflow.require(not packages or shutil.which("npm"),
                     "Pinned packages are missing and npm is unavailable. Restore the pinned toolkit packages.")
    return {"path": path, "packagesReady": not packages}


def tool_result(event, operation, run_id):
    response = event.get("tool_response")
    workflow.require(isinstance(response, str), "Kiro did not supply the shell result for this operation.")
    match = re.fullmatch(r"Output:\r?\n(.+)\r?\n\r?\nExit Code: 0\s*", response, re.DOTALL)
    workflow.require(match, "The shell operation did not return a successful result.")
    envelope = parse_json(match[1])
    workflow.require(isinstance(envelope, dict) and envelope.get("schemaVersion") == 1
                     and envelope.get("operation") == operation and envelope.get("ok") is True,
                     "The toolkit operation did not report success.")
    data = envelope.get("data")
    workflow.require(isinstance(data, dict) and data.get("runId") == run_id,
                     "The shell result does not belong to this launch run.")
    return data


def dependency_check(record):
    mode = record.get("packages")
    workflow.require(record.get("checkpoint") == "PREPARED" and mode in ("reused", "installed"),
                     "The current run has no successful pinned package preparation.")
    workflow.require(not workflow.package_readiness(),
                     "Pinned MCP package versions are missing or incompatible. Retry preparation.")
    if workflow.application(record) == "revenant" and record["selection"]["path"] == "prepared":
        build = record.get("preparedBuild", {})
        workflow.require(bool(build.get("id")) and bool(revenant.compatible(
            workflow.directory() / ("revenant-build-" + build["id"]))),
            "The prepared Revenant build is missing or incompatible.")
    return {"packages": mode, "pinnedVersionsReady": True}


def readiness_check(record, result):
    selection = workflow.validate_authorization(record)
    live = record["runtime"]
    readiness = record["readiness"]
    health = readiness["readiness"]
    if workflow.application(record) == "revenant":
        workflow.require(record["checkpoint"] == "RUNTIME_READY" and result["runtime"] == live
                         and result["readiness"] == readiness and live.get("application") == "revenant"
                         and live.get("ownership") == ("toolkit-owned" if selection["path"] == "prepared" else "borrowed")
                         and (selection["path"] == "prepared" or selection["url"] == live["url"])
                         and health.get("transport") == "prepared-static" and health["frontend"]["http"] == 200
                         and health["frontend"]["assets"] >= 2 and bool(live.get("configuration")),
                         "The prepared Revenant frontend or current binding failed.")
        return {"application": "revenant", "ownership": live["ownership"], "url": revenant.url(live["url"]),
                "frontend": health["frontend"], "transport": health["transport"]}
    routes = health["routing"]
    frontend = health["frontend"]
    borrowed = selection["path"] == "borrowed"
    workflow.require(record["checkpoint"] == "RUNTIME_READY" and result["runtime"] == live
                     and result["readiness"] == readiness and live["engine"] and live["configuration"]
                     and live["frontendFingerprint"] == frontend["fingerprint"],
                     "The current readiness result does not match the recorded runtime identity.")
    expected_project = selection["project"] if borrowed else local.PROJECT
    workflow.require(live["project"] == expected_project
                     and live["ownership"] == ("borrowed" if borrowed else "toolkit-owned")
                     and (not borrowed or live["url"] == selection["url"]),
                     "The readiness result targets a different authorized runtime or URL.")
    local.local_url(live["url"])
    workflow.require(local.CORE <= live["containerInstances"].keys()
                     and frontend["http"] == frontend["arenaAsset"] == 200
                     and routes["apiContract"] == "1.0.0" and routes["realtimeSchemaVersion"] == 1
                     and routes["unauthenticatedGuest"] == routes["unauthenticatedSolo"] == 401
                     and readiness["migration"] == "complete",
                     "Frontend, contract, recorder route, migration job or runtime readiness failed.")
    backends = health["backends"]
    for host in ("api", "realtime"):
        check = backends[host]
        if borrowed:
            valid = check["status"] == 200 and check["dependencies"] == {"postgres": "Healthy", "redis": "Healthy"}
        else:
            valid = check == "dependency_healthcheck"
        workflow.require(valid, "API or Realtime dependencies are unhealthy.")
    return {"ownership": live["ownership"], "url": live["url"], "apiContract": routes["apiContract"],
            "realtimeSchema": routes["realtimeSchemaVersion"], "migrationJob": readiness["migration"],
            "migrationAttestation": "unverified", "provenance": readiness["provenance"]["classification"]}


def post_check(event, operation, run_id, session, record, persist):
    result = tool_result(event, operation, run_id)
    attempt = record.get("hookAttempts", {}).get(operation, {})
    workflow.require(bool(attempt) and result.get("hookAttempt") == attempt.get("id")
                     and 0 <= time.time() - attempt["at"] <= workflow.MAX_HOOK_AGE,
                     "The shell result is stale or superseded. Retry the current launch step.")
    workflow.require(result.get("application", "ghostlap") == workflow.application(record),
                     "The shell result targets another application.")
    if operation == "prepare":
        workflow.require(result.get("packages") == record.get("packages"),
                         "The preparation result does not match the recorded package mode.")
        evidence = dependency_check(record)
    else:
        evidence = readiness_check(record, result)
    record.setdefault("hookChecks", {})[operation] = {"id": attempt["id"], "ok": True, "session": session}
    persist()
    workflow.mark(run_id, f"{operation}-hook")
    return evidence


def dispatch(hook, event, entry):
    trigger, operation = HOOKS[hook]
    session = validate_event(event, trigger)
    entry["sessionId"] = session
    if trigger == "SessionStart":
        entry["operation"] = operation
        return environment(session)
    tool = event.get("tool_name")
    workflow.require(isinstance(tool, str), "The native tool identifier is missing.")
    if tool not in SHELL_TOOLS:
        return None
    arguments = event.get("tool_input")
    workflow.require(isinstance(arguments, dict) and isinstance(arguments.get("command"), str),
                     "The native shell event has no command.")
    entry["tool"] = tool
    parsed = operation_for(arguments["command"], operation, trigger)
    if parsed is None:
        return None
    operation, run_id, authorization = parsed
    entry.update(operation=operation, runId=run_id)
    cwd = arguments.get("cwd")
    workflow.require((cwd in (None, "", ".") or (isinstance(cwd, str) and Path(cwd).resolve() == local.ROOT))
                     and arguments.get("run_in_background") in (None, False),
                     "Use a foreground tool call rooted in the launch checkout.")
    with workflow.run_state(run_id) as (record, persist):
        if trigger == "PostToolUse":
            return post_check(event, operation, run_id, session, record, persist)
        if operation == "authorize":
            workflow.authorize(record, authorization)
            return {"path": authorization.path, "selectionEligible": True}
        if operation == "prepare":
            return preflight(record)
        live = workflow.accept_open(record)
        return {"ownership": live["ownership"], "url": live["url"], "currentSentinelAccepted": True}


def main(hook, stream=sys.stdin):
    trigger, _ = HOOKS[hook]
    started = time.monotonic()
    entry = {"schemaVersion": 1, "timestamp": local.timestamp(), "hook": hook, "event": trigger}
    code = 0
    try:
        raw = stream.read(MAX_EVENT_BYTES + 1)
        if len(raw.encode("utf-8")) > MAX_EVENT_BYTES:
            raise ValueError("Oversized event")
        evidence = dispatch(hook, parse_json(raw), entry)
        if evidence is None:
            return 0
        entry.update(status="passed", evidence=evidence)
    except local.Failure as error:
        code = 2 if trigger == "PreToolUse" else 1
        entry.update(status="blocked" if code == 2 else "advisory_error", reason=str(error))
    except (OSError, RuntimeError, TypeError, ValueError, KeyError):
        code = 2 if trigger == "PreToolUse" else 1
        entry.update(status="blocked" if code == 2 else "advisory_error",
                     reason="Invalid hook input, result or private state. Check the launch step and retry.")
    entry.update(exitCode=code, durationMs=round(1000 * (time.monotonic() - started)))
    try:
        update_bounded("hook-events", os.urandom(12).hex(), entry, 64)
    except (local.Failure, OSError, TypeError, ValueError):
        if not code:
            code = 2 if trigger == "PreToolUse" else 1
            print(f"{hook}: Private hook evidence could not be recorded. Retry the current step.", file=sys.stderr)
            return code
    if code:
        print(f"{hook}: {entry['reason']}", file=sys.stderr)
    elif trigger != "PreToolUse":
        print(json.dumps(entry, separators=(",", ":")))
    return code


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in HOOKS:
        sys.exit("Pass a configured launch hook name.")
    sys.exit(main(sys.argv[1]))
