"""Private per-run state and acceptance boundary for the native Ghost Lap workflow."""
import argparse
import hashlib
import json
import re
import secrets
import shutil
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

import marrow_local as local
import revenant_runtime as revenant

APPLICATIONS = ("ghostlap", "revenant")
MAX_RUN_AGE = 3600
MAX_VERIFICATION_AGE = 300
MAX_HOOK_AGE = 120
SESSION_PATTERN = r"sess_[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}"
PROJECT_PATTERN = r"[a-z0-9][a-z0-9_-]{0,62}"
ID_PATTERN = r"[a-f0-9]{32}"
OUTPUT = local.ROOT / "tools/bootstrap/.launch-output"
PREPARE = ["npm", "--prefix", "tools/marrow-runtime-mcp", "run", "prepare-local"]
OPERATIONS = ("discover", "authorize", "prepare", "ready", "browser-target", "browser-pass", "verify", "open", "runtime-url")


def fail(code, message, recovery, missing=()):
    raise local.Failure(code, message, recovery, missing)


def require(condition, message):
    if not condition:
        fail("VERIFICATION_FAILED", message, "Resume the required step or start a fresh ghostlap-launch workflow.")


def application(record):
    value = record.get("application", "ghostlap")
    require(value in APPLICATIONS, "Invalid launch application.")
    return value


def envelope(operation, data=None):
    return {"schemaVersion": 1, "operation": operation, "ok": False, "code": "STATE_ERROR",
            "ownership": None, "path": None, "data": data or {}, "missingPrerequisites": [],
            "error": None, "recovery": None}


def runtime_for(operation, selection=None):
    selection = selection or {}
    args = argparse.Namespace(operation=operation, path=selection.get("path"),
                              project=selection.get("project"), url=selection.get("url"),
                              port=None, allow_borrow=selection.get("path") == "borrowed",
                              allow_provision=selection.get("permission") == "provision",
                              allow_test_guest=operation == "verify", prepare_only=operation == "launch",
                              complete_history=False, no_open=True)
    return local.Runtime(args, envelope(operation))


def directory():
    state = local.state_location()
    private = state / ("launch-" + hashlib.sha256(str(local.ROOT).encode()).hexdigest()[:24])
    local.private_directory(state)
    local.private_directory(private)
    return private


@contextmanager
def run_state(run_id):
    require(re.fullmatch(ID_PATTERN, run_id), "Invalid run identifier.")
    base = directory()
    with local.lifecycle_lock(base, run_id):
        file = base / f"{run_id}.json"
        record = local.read_state(file) or {}
        require(record.get("runId") == run_id and record.get("source") == str(local.ROOT),
                "The run is missing or belongs to another checkout.")
        require(0 <= time.time() - record["createdAt"] <= MAX_RUN_AGE, "The launch run expired.")
        application(record)
        yield record, lambda: local.write_state(file, record)


def package_readiness():
    result = local.output(["node", "--input-type=module", "-e",
                           "import { missingPackages } from './tools/marrow-runtime-mcp/dependencies.mjs';"
                           "if (Number(process.versions.node.split('.')[0]) < 20) process.exit(1);"
                           "console.log(JSON.stringify(missingPackages()));"])
    if result is None:
        fail("MISSING_PREREQUISITE", "Node.js 20+ is required for the pinned MCP tools.",
             "Install a supported Node.js version and retry preparation.", ["node>=20"])
    return json.loads(result)


def package_prepare_command(platform=sys.platform):
    if platform != "win32":
        return PREPARE
    npm = shutil.which("npm.cmd")
    if npm:
        executable = Path(npm).parent / "node_modules/npm/bin/npm-cli.js"
        if executable.is_file():
            return ["node", str(executable), *PREPARE[1:]]
    fail("MISSING_PREREQUISITE", "The Windows npm CLI is unavailable.",
         "Install Node.js with npm or use the native PowerShell host-prepare mcp command.", ["npm"])


def prepare_packages(check=package_readiness, run=local.run):
    if not check():
        return "reused"
    if shutil.disk_usage(local.ROOT / "tools/marrow-runtime-mcp").free < 128 * 1024**2:
        fail("INSUFFICIENT_STORAGE", "Pinned MCP preparation requires 128 MiB free.",
             "Free storage on the checkout filesystem and resume pinned package preparation.")
    result = run(package_prepare_command(), timeout=90)
    if not result or result.returncode or check():
        fail("MISSING_PREREQUISITE", "The pinned local MCP package could not be prepared.",
             "Check npm and registry access, then retry the Provisioner.", ["marrow-runtime-mcp"])
    return "installed"


def discover(record, session_id=None):
    if application(record) == "revenant":
        record.update(discovery=revenant.discovery(directory()), checkpoint="DISCOVERED")
        return
    discovery = None
    if session_id and re.fullmatch(SESSION_PATTERN, session_id):
        try:
            cache = local.read_state(directory() / "hook-discovery.json") or {}
            cached = cache.get("records", {}).get(session_id, {})
            if 0 <= time.time() - cached.get("at", 0) <= 60:
                discovery = cached["discovery"]
                record["scoutSession"] = session_id
        except (local.Failure, OSError, TypeError, KeyError):
            pass
    if discovery is None:
        runtime = runtime_for("discover")
        runtime.discovery()
        discovery = runtime.data
    record["discovery"] = discovery
    if discovery["supportedPaths"]["borrowed"]:
        # The existing dev and toolkit gateway ports are bounded suggestions. Selection
        # for any other loopback port is explicit. Discovery never grants permission.
        urls = []
        for port in (5174, 5173, local.PORT):
            url = f"http://localhost:{port}/"
            code, html = local.read_http(url, "/")
            if code is None and local.port_available(port) is False:
                code, html = local.read_http(url, "/")
            if code == 200 and b"<title>Ghost Lap" in html:
                urls.append(url)
        record["catalogUrls"] = urls
    record["checkpoint"] = "DISCOVERED"


def authorize(record, args):
    if record["checkpoint"] != "DISCOVERED":
        fail("AUTHORIZATION_REQUIRED", "Runtime selection is already recorded.",
             "Start a new workflow to select another runtime.")
    if application(record) == "revenant":
        if args.path == "prepared":
            require(args.consent == "serve-and-test" and not args.project and not args.url,
                    "Prepared Revenant requires explicit local serving and browser-test consent.")
            record["selection"] = {"path": "prepared", "permission": "serve-and-test"}
        else:
            require(args.path == "borrowed" and args.consent == "borrow-prepared-and-test"
                    and not args.project and args.url, "Borrowing requires an authorized prepared Revenant URL.")
            record["selection"] = {"path": "borrowed", "url": revenant.url(args.url),
                                   "permission": "borrow-prepared-and-test"}
    elif args.path == "borrowed":
        require(args.consent == "borrow-and-test" and bool(args.project and args.url),
                "Borrowing requires the project, URL and explicit guest-test consent.")
        kinds = {row["project"]: row["classification"] for row in record["discovery"]["candidates"]}
        if kinds.get(args.project) != "candidate_requires_authorization":
            fail("OWNERSHIP_REFUSED", "The selected project was not a borrowable candidate.",
                 "Choose an authorized Ghost Lap project from discovery.")
        record["selection"] = {"path": args.path, "project": args.project,
                               "url": local.local_url(args.url), "permission": "borrow-and-test"}
    else:
        require(args.path == "fresh" and args.consent in ("use-owned-and-test", "provision-and-test")
                and not args.project and not args.url, "Owned use requires explicit authorization.")
        if args.consent == "provision-and-test" and not record["discovery"]["supportedPaths"]["fresh"]:
            fail("INSUFFICIENT_STORAGE", "Discovery did not establish support for fresh provisioning.",
                 "Use an approved existing runtime or rerun discovery on a suitable machine.")
        record["selection"] = {"path": args.path,
                               "permission": "provision" if args.consent == "provision-and-test" else "use-owned"}
    record["authorizedAt"] = time.time()
    record["checkpoint"] = "AUTHORIZED"


def validate_authorization(record):
    selection = record.get("selection", {})
    allowed = {"borrowed": ("borrow-and-test",), "fresh": ("use-owned", "provision")}
    if application(record) == "revenant":
        allowed = {"borrowed": ("borrow-prepared-and-test",), "prepared": ("serve-and-test",)}
    if (selection.get("permission") not in allowed.get(selection.get("path"), ())
            or not record["createdAt"] <= record.get("authorizedAt", 0) <= time.time()):
        fail("AUTHORIZATION_REQUIRED", "The run has no applicable runtime and test authorization.",
             "Authorize the selected project and isolated guest test in the Provisioner.")
    return selection


def binding(runtime):
    rows = runtime.data["containers"]
    live = {"engine": runtime.docker.engine, "ownership": runtime.result["ownership"],
            "configuration": runtime.config, "project": runtime.data["project"], "url": runtime.url,
            **runtime.bind_readiness(rows)}
    if sys.platform == "darwin" and runtime.data["readiness"]["frontend"]["entry"] == "vite":
        port = urlsplit(runtime.url).port
        listeners = local.output(["lsof", "-nP", "-t", f"-i4TCP:{port}", "-sTCP:LISTEN"]) or ""
        live["frontendListeners"] = {
            pid: local.output(["ps", "-p", pid, "-o", "lstart="])
            for pid in listeners.splitlines() if pid.isdecimal()
        }
    return live


def current(record, operation="status"):
    selection = validate_authorization(record)
    if application(record) == "revenant":
        live, health = revenant.readiness(directory(), selection, record.get("preparedBuild"),
                                          launch=operation == "launch")
        return argparse.Namespace(data=health), live
    attempts = 3 if operation == "status" and selection["path"] == "borrowed" else 1
    for attempt in range(attempts):
        runtime = runtime_for(operation, selection)
        try:
            runtime.execute()
            return runtime, binding(runtime)
        except local.Failure as error:
            if error.code != "NOT_READY" or attempt == attempts - 1:
                raise
            time.sleep(0.5)


def check_evidence(record, live, now):
    evidence = record.get("sentinel", {})
    browser = record.get("browser", {})
    ready = record.get("runtime", {})
    require(record.get("checkpoint") == "VERIFIED" and evidence.get("ok") is True,
            "The current run has no successful Sentinel result.")
    require(evidence.get("runId") == record["runId"] == browser.get("runId"), "Evidence belongs to another run.")
    require(ready == live == evidence.get("binding") == browser.get("binding"),
            "The verified runtime identity or URL no longer matches.")
    kind = application(record)
    require(evidence.get("application", "ghostlap") == browser.get("application", "ghostlap") == kind,
            "Verification belongs to another application.")
    functional = evidence.get("functional", {})
    require(functional.get("ok") is True and browser.get("ok") is True,
            "Application-specific functional and isolated browser checks must pass.")
    if kind == "revenant":
        require(functional.get("prepared") == browser.get("prepared") == revenant.RESULT,
                "Prepared Revenant functional evidence is incomplete.")
    require(record["createdAt"] <= browser.get("passedAt", 0) <= evidence.get("verifiedAt", 0) <= now
            and now - evidence["verifiedAt"] <= MAX_VERIFICATION_AGE,
            "Sentinel evidence is stale.")


def accept_open(record):
    validate_authorization(record)
    require(record.get("checkpoint") == "VERIFIED", "The current run has no successful Sentinel result.")
    _, live = current(record)
    check_evidence(record, live, time.time())
    return live


def prepare_preflight(record):
    selection = validate_authorization(record)
    require(record["checkpoint"] in ("AUTHORIZED", "PREPARED"), "Preparation requires authorization.")
    if application(record) == "revenant":
        return None
    runtime = runtime_for("preflight", selection)
    runtime.prerequisites()
    return runtime


def require_hook(record, operation):
    if record.get("kiroHooks"):
        attempt = record.get("hookAttempts", {}).get(operation, {})
        check = record.get("hookChecks", {}).get(operation, {})
        require(bool(attempt) and check.get("id") == attempt.get("id")
                and check.get("ok") is True and 0 <= time.time() - attempt["at"] <= MAX_HOOK_AGE,
                f"The current {operation} operation has no fresh successful Kiro hook verdict.")


def mark(run_id, operation):
    local.private_directory(OUTPUT)
    local.write_state(OUTPUT / f"{run_id}-{operation}.json", {"schemaVersion": 1, "ok": True, "runId": run_id})


def execute(record, args, persist):
    operation = args.operation
    kind = application(record)
    if record.get("kiroHooks") and operation in ("prepare", "ready"):
        record.get("hookAttempts", {}).pop(operation, None)
        record.get("hookChecks", {}).pop(operation, None)
        (OUTPUT / f"{record['runId']}-{operation}-hook.json").unlink(missing_ok=True)
        persist()
    if operation == "authorize":
        authorize(record, args)
    elif operation == "prepare":
        prepare_preflight(record)
        if getattr(args, "kiro_hooks", False):
            record["kiroHooks"] = True
        with local.lifecycle_lock(directory(), "prepare-packages"):
            record["packages"] = prepare_packages()
        if kind == "revenant" and record["selection"]["path"] == "prepared":
            record["preparedBuild"] = revenant.prepare(directory())
        record["checkpoint"] = "PREPARED"
    elif operation == "ready":
        require(record["checkpoint"] in ("PREPARED", "RUNTIME_READY"), "Runtime selection requires preparation.")
        require_hook(record, "prepare")
        selection = validate_authorization(record)
        # A previously provisioned stack follows status on retry/repeat. Provision only
        # with explicit consent and only through the existing prepare-only path.
        if kind == "revenant":
            runtime, live = current(record, "launch")
        elif selection["permission"] == "provision":
            try:
                runtime, live = current(record)
            except local.Failure as error:
                if error.code != "NOT_READY":
                    raise
                runtime, live = current(record, "launch")
        else:
            runtime, live = current(record)
        record["runtime"] = live
        record["readiness"] = {key: runtime.data[key] for key in ("migration", "readiness", "provenance")
                               if key in runtime.data}
        record.pop("browser", None)
        record["checkpoint"] = "RUNTIME_READY"
    elif operation == "runtime-url":
        require(kind == "revenant" and record["checkpoint"] in ("RUNTIME_READY", "VERIFIED", "COMPLETE"),
                "Use a current ready Revenant run.")
        if record["checkpoint"] == "RUNTIME_READY":
            require_hook(record, "ready")
        _, live = current(record)
        require(record.get("runtime") == live, "The authorized runtime changed.")
        return
    elif operation == "browser-target":
        require(record["checkpoint"] == "RUNTIME_READY", "The selected runtime has no current readiness checkpoint.")
        require_hook(record, "ready")
        _, live = current(record)
        require(live == record.get("runtime"), "The selected runtime changed before browser verification.")
        record["browser"] = {"runId": record["runId"], "application": kind, "binding": live,
                             "ticket": secrets.token_hex(16), "ok": False}
    elif operation == "browser-pass":
        require(record["checkpoint"] == "RUNTIME_READY", "The selected runtime is outside the browser verification phase.")
        browser = record.get("browser", {})
        require(bool(args.ticket) and secrets.compare_digest(args.ticket, browser.get("ticket", "")),
                "The browser session is no longer active for this run.")
        validate_authorization(record)
        prepared = getattr(args, "prepared_result", None)
        require((kind == "revenant" and prepared == revenant.RESULT) or (kind == "ghostlap" and prepared is None),
                "Browser verification does not match the application.")
        if prepared:
            browser["prepared"] = prepared
        browser.update(ok=True, passedAt=time.time())
        browser.pop("ticket")
    elif operation == "verify":
        require(record["checkpoint"] in ("RUNTIME_READY", "VERIFIED"), "The run has no readiness checkpoint.")
        _, live = current(record)
        browser = record.get("browser", {})
        require(browser.get("ok") is True and browser.get("runId") == record["runId"]
                and browser.get("binding") == live == record.get("runtime"), "The isolated Playwright menu check has not passed for this runtime.")
        require(0 <= time.time() - browser.get("passedAt", 0) <= MAX_VERIFICATION_AGE, "The isolated Playwright check is stale.")
        record.pop("sentinel", None)
        record["checkpoint"] = "RUNTIME_READY"
        (OUTPUT / f"{record['runId']}-verify.json").unlink(missing_ok=True)
        persist()
        require(browser.get("application", "ghostlap") == kind, "Browser evidence belongs to another application.")
        if kind == "revenant":
            require(browser.get("prepared") == revenant.RESULT, "The prepared browser scenario did not pass.")
            functional = {"ok": True, "prepared": browser["prepared"]}
            verified = live
        else:
            runtime, verified = current(record, "verify")
            functional = runtime.data["verification"]
            require(runtime.result["code"] == "VERIFIED" and verified == live and functional.get("ok") is True
                    and functional.get("history", {}).get("mode") == "smoke", "The authoritative smoke did not verify this runtime.")
        record["sentinel"] = {"runId": record["runId"], "application": kind, "ok": True, "binding": verified,
                              "verifiedAt": time.time(), "functional": functional}
        record["checkpoint"] = "VERIFIED"
    elif operation == "open":
        if record["checkpoint"] != "COMPLETE":
            live = accept_open(record)
            browser = local.open_browser(live["url"])
            record["launch"] = {"browser": browser, "url": live["url"], "openedAt": time.time()}
            record["checkpoint"] = "COMPLETE"
    if record.get("kiroHooks") and operation in ("prepare", "ready"):
        record.setdefault("hookAttempts", {})[operation] = {"id": secrets.token_hex(16), "at": time.time()}
    persist()
    if operation in ("verify", "open"):
        mark(record["runId"], operation)


def summary(record, operation):
    data = {key: record[key] for key in ("runId", "checkpoint", "selection", "packages", "preparedBuild", "runtime", "readiness", "sentinel", "launch")
            if key in record}
    data["application"] = application(record)
    if operation == "discover":
        data.update(discovery=record["discovery"], catalogUrls=record.get("catalogUrls", []),
                    scoutSession=record.get("scoutSession"))
    if operation in ("prepare", "ready") and record.get("kiroHooks"):
        data["hookAttempt"] = record["hookAttempts"][operation]["id"]
    if operation == "runtime-url":
        return {key: data[key] for key in ("application", "runId", "runtime", "readiness")}
    if operation == "browser-target":
        data["ticket"] = record["browser"]["ticket"]
    return data


def main(argv=None):
    parser = local.Parser(allow_abbrev=False, description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    for operation in OPERATIONS:
        command = commands.add_parser(operation, allow_abbrev=False)
        if operation == "discover":
            command.add_argument("--scout-session")
            command.add_argument("--application", choices=APPLICATIONS, default="ghostlap")
        else:
            command.add_argument("runId")
        if operation == "prepare":
            command.add_argument("--kiro-hooks", action="store_true")
        if operation == "authorize":
            command.add_argument("--path", required=True, choices=("borrowed", "fresh", "prepared"))
            command.add_argument("--project")
            command.add_argument("--url")
            command.add_argument("--consent", required=True)
        if operation == "browser-pass":
            command.add_argument("ticket")
            command.add_argument("--prepared-result", type=json.loads)
    result = envelope("unknown")
    try:
        args = parser.parse_args(argv)
        result["operation"] = args.operation
        base = directory()
        if args.operation == "discover":
            run_id = secrets.token_hex(16)
            record = {"schemaVersion": 1, "runId": run_id, "source": str(local.ROOT),
                      "application": args.application, "createdAt": time.time()}
            discover(record, args.scout_session)
            local.write_state(base / f"{run_id}.json", record)
        else:
            run_id = args.runId
            result["data"]["runId"] = run_id
            with run_state(run_id) as (record, persist):
                result["data"]["checkpoint"] = record["checkpoint"]
                execute(record, args, persist)
        result["data"] = summary(record, args.operation)
        result.update(ok=True, code="OK", path=record.get("selection", {}).get("path"),
                      ownership=record.get("runtime", {}).get("ownership"))
    except local.Failure as error:
        result.update(code=error.code, error={"message": str(error)}, recovery=error.recovery,
                      missingPrerequisites=error.missing)
    except (OSError, ValueError, TypeError, KeyError):
        result.update(error={"message": "A local launch-run state or I/O operation failed."},
                      recovery="Check directory permissions and retry the current workflow step.")
    print(json.dumps(result, separators=(",", ":")))
    return 0 if result["ok"] else local.EXIT[result["code"]]


if __name__ == "__main__":
    sys.exit(main())
