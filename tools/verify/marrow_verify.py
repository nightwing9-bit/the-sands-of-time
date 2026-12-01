#!/usr/bin/env python3
"""Verify an explicitly selected Marrow adoption target with owner-authorized test profiles."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import uuid
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "adopt"))
import marrow_adopt as adopt
import marrow_register as register
from marrow_adopt import Refusal, contents, digest, inventory, put, require, safe_path, sha
from marrow_power import TOOLKIT, validate_installation

SEED = "104729,130363"
PURE = {"Generated_transition_and_codecs_preserve_shelf_state": 200, "Strict_codecs_refuse_invalid_payloads": 0}
DATABASE = {"Generated_history_restores_compares_and_preserves_branches": 12, "Finite_history_survives_cold_composition": 0}
ORIGINAL = {"Reserve_cannot_exceed_available_units": 0}
INVARIANTS = ("INV-DET", "INV-ORDER", "INV-EXACT", "INV-CKPT", "INV-FORK", "INV-SOURCE",
              "INV-BRANCH", "INV-COMPARE", "INV-VERSIONS", "INV-INVALID", "INV-CAPTURE")
SHELF_DIR = "src/ShelfReservations.Marrow"
SHELF_FILES = ("ShelfAdapter.cs", "ShelfHost.cs", "ShelfReservations.Marrow.csproj")
TASKS = {
    "2": {
        "scope": "implemented-subset",
        "requirementEvidence": {
            "2.3": "Canonical state bytes are unchanged by reservation insertion order.",
            "2.4": "Rejects an unknown context schema, an incomplete state, duplicate input keys and trailing bytes.",
            "2.5": "Generated states and commands round-trip to equal values.",
        },
        "artifacts": [f"{SHELF_DIR}/ShelfAdapter.cs"],
        "tests": list(PURE),
    },
    "14": {
        "scope": "implemented-subset",
        "requirementEvidence": {
            "1.1": "The private Shelf host runs the shipped AddMarrowTimeline composition.",
            "4.1": "The engine captures a source with the host subject and empty genesis.",
            "5.2": "Recorded steps advance one position and apply one ordered domain command.",
            "8.1": "Replay and exact restores match the independent ShelfLog oracle.",
            "9.4": "Two distinct source-scoped fork keys create siblings at the selected prefix.",
            "10.3": "Aligned sibling states agree across the prefix and diverge after distinct commands.",
        },
        "artifacts": [f"{SHELF_DIR}/{name}" for name in SHELF_FILES],
        "tests": list(DATABASE),
    },
}
FRESHNESS = timedelta(minutes=30)
STATUSES = {"PLAN_ONLY": 0, "VERIFIED_INTEGRATION": 0, "PARTIALLY_IMPLEMENTED": 3, "FAILED": 1, "BLOCKED": 2}


def utc():
    return datetime.now(timezone.utc)


def private_base(path):
    register.clean_absolute(path)
    require(all(not register.overlaps(path, item)
            for item in (TOOLKIT, *register.protected_paths())) and path.resolve() == path, "Expected separate canonical private state.")
    return path


def require_private(path):
    require(not path.is_symlink() and path.exists() and register.owner_only(path.stat()),
            "Expected owner-only verification state.")


def state_for(base, target):
    private_base(base)
    require(not register.overlaps(base, target), "Keep private state outside the target.")
    path = base / sha(os.fsencode(target))
    for directory in (base, path):
        if directory.exists() or directory.is_symlink():
            require_private(directory)
            require(directory.is_dir(), "Expected private state directory.")
    return path


def read_json(path):
    require_private(path)
    return register.json_object(contents(path), "private verification record")


@contextmanager
def exclusive(directory):
    lock = directory / "verification.lock"
    try:
        lock.mkdir(mode=0o700)
    except FileExistsError:
        raise Refusal("Verification already in progress. Check the owner before clearing an abandoned lock.") from None
    try:
        yield
    finally:
        lock.rmdir()


def spec_fingerprint(target, spec, *, allow_progress=False):
    require(adopt.SPEC_PATH.fullmatch(spec), "Choose an explicit Marrow adoption specification.")
    spec_dir = safe_path(target, spec)
    files = {key: contents(safe_path(spec_dir, name)) for key, name in adopt.SPEC_FILES.items()}
    if allow_progress:
        files["tasks"] = re.sub(rb"(?m)^( *- )\[[xX]\]( (?=\d))", rb"\1[ ]\2", files["tasks"])
    return digest({key: sha(value) for key, value in files.items()})


def plan_reference(origin, run_id, spec, catalog):
    # The canonical adoption accept path validates the entire chain. Suppress its final identical receipt write.
    require(adopt.RUN_ID.fullmatch(run_id), "Invalid adoption run ID.")
    root, objective = adopt.selected_target(origin, read_only=True)
    audit = adopt.execute(root, objective, SimpleNamespace(command="accept", run=run_id, stage=None, attempt=None),
                          read_only=True)
    run = adopt.data(safe_path(root, f"{adopt.STATE}/{run_id}/run.json"))
    require(audit.get("verdict") == "PASS" and run["specDir"] == spec
            and run["engine"]["catalogSha256"] == catalog, "Plan audit is failed or does not match the selected spec/catalog.")
    return {"adoptionRun": run_id, "sourceSha256": run["sourceSnapshotSha256"],
            "specSha256": audit["specSha256"], "auditSha256": audit["sha256"],
            "origin": str(root), "targetId": run["targetId"], "attempt": audit["attempt"]}


def registered(target, registration_state):
    value = register.run(SimpleNamespace(command="status", toolkit=TOOLKIT, engine=None,
                                        target=target, state_dir=registration_state, objective=None))
    require(value["outcome"] == "registered", "Register the explicitly selected target before verification.")
    return value["registration"]


def projection(target, engine, config):
    source = inventory(target)
    scope = {name: inventory(safe_path(engine, name)) for name in
             ("src/Marrow.Kernel", "src/Marrow.Timeline", "src/Marrow.Infrastructure")}
    harness = {name: sha(contents(HERE / name)) for name in
               ("marrow_verify.py", "shelf/postgres.py", "shelf/ShelfReservations.Marrow.Tests.csproj",
                "shelf/ShelfVerificationTests.cs")}
    sdk = {}
    for start in {target, engine, TOOLKIT, HERE / "shelf"}:
        for path in (start, *start.parents):
            for name in ("global.json", "Directory.Build.props", "Directory.Build.targets",
                         "Directory.Packages.props", "NuGet.Config", "nuget.config"):
                item = path / name
                if item.is_file():
                    sdk[str(item)] = sha(contents(item))
    return {"source": digest(source), "engine": digest(scope), "harness": digest(harness),
            "buildInputs": digest(sdk), "spec": spec_fingerprint(target, config["spec"], allow_progress=True),
            "catalog": config["catalog"], "profile": config["profile"]}


def check_shelf_dependencies(target):
    def references(relative):
        project = ET.fromstring(contents(safe_path(target, relative)))
        return sorted(node.attrib["Include"] for node in project.iter("ProjectReference"))

    require(references("src/ShelfReservations/ShelfReservations.csproj") == [],
            "Shelf domain has an unexpected project dependency.")
    expected = ["../ShelfReservations/ShelfReservations.csproj"] + [
        f"$(MarrowCheckoutDir)/src/Marrow.{item}/Marrow.{item}.csproj"
        for item in ("Kernel", "Timeline", "Infrastructure")]
    require(references(f"{SHELF_DIR}/ShelfReservations.Marrow.csproj") == sorted(expected),
            "Shelf adapter project references differ from the shipped-engine profile.")


def configure(args, target, directory):
    require(args.spec and args.adoption_run and args.profile, "Choose a spec, adoption run and known profile.")
    if args.registration_state:
        binding = registered(target, args.registration_state)
        installation = binding["installation"]
        engine, catalog = Path(installation["engineRoot"]), installation["catalogSha256"]
        identity = binding["target"]
    else:
        require(args.profile == "plan-only" and args.plan_origin is None and not args.approve_build,
                "An implemented profile requires current owner-controlled registration.")
        engine, catalog = TOOLKIT, validate_installation(TOOLKIT, TOOLKIT)
        identity = directory_identity(target)
    origin = args.plan_origin or target
    register.clean_absolute(origin)
    require(origin == target or args.approve_derivation, "A derived fixture requires explicit owner approval.")
    original = plan_reference(origin, args.adoption_run, args.spec, catalog)
    config = {"schemaVersion": 1, "target": identity, "engine": str(engine), "catalog": catalog,
              "registration": binding["registrationId"] if args.registration_state else None,
              "registrationState": str(args.registration_state) if args.registration_state else None,
              "plan": original, "spec": args.spec, "profile": args.profile,
              "db": str(args.database) if args.database else None}
    require(spec_fingerprint(target, args.spec, allow_progress=True) == original["specSha256"], "Selected spec bytes differ from the audit.")
    if origin != target:
        base = inventory(origin)
        derived = inventory(target)
        require(all(derived.get(path) == key for path, key in base.items()),
                "Derived target does not preserve the audited source snapshot.")
    if args.profile == "shelf" and args.approve_build:
        check_shelf_dependencies(target)
        config["approvedBuild"] = projection(target, engine, config)
    if args.database:
        require(args.profile == "shelf", "Only the Shelf profile takes an owned database proof.")
        private_base(args.database)
        require_private(args.database.parent)
        require_private(args.database)
        require(args.database.name == "ready.json" and not register.overlaps(args.database, target),
                "Select the owned Stage 10 database readiness record.")
    put(directory / "binding.json", config)
    (directory / "current-full.json").unlink(missing_ok=True)
    (directory / "current-pure.json").unlink(missing_ok=True)
    return {"status": "CONFIGURED", "target": identity, "profile": args.profile, "plan": original}


def directory_identity(path):
    info = path.stat()
    return {"root": str(path), "device": info.st_dev, "inode": info.st_ino}


def validate_binding(target, config):
    engine = Path(config["engine"])
    if adopt.check_workspace(target, TOOLKIT, engine, allow_reference=True):
        require(config["profile"] == "plan-only" and not config["registrationState"]
                and not config["registration"] and "approvedBuild" not in config and not config.get("db"),
                "Read-only workspace requires an unregistered plan-only binding.")
    require(directory_identity(target) == config["target"], "Target directory identity changed.")
    if config["registrationState"]:
        binding = registered(target, Path(config["registrationState"]))
        require(binding["registrationId"] == config["registration"]
                and binding["installation"]["engineRoot"] == str(engine), "Target registration changed.")
        catalog = binding["installation"]["catalogSha256"]
    else:
        require(config["profile"] == "plan-only", "Missing verification registration.")
        catalog = validate_installation(TOOLKIT, engine)
    require(catalog == config["catalog"], "Engine catalog identity changed.")
    current = projection(target, engine, config)
    require(current["spec"] == config["plan"]["specSha256"], "Current specification no longer matches its audit.")
    if config["profile"] == "plan-only":
        require(current["source"] == config["plan"]["sourceSha256"], "Plan-only source changed since its audit.")
    return current


def run_process(command, cwd, env, timeout, logfile):
    with logfile.open("wb") as log:
        process = subprocess.Popen(command, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT,
                                   start_new_session=os.name != "nt")
        try:
            return process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                process.kill()
            else:
                os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            raise Refusal("The bounded test command timed out.") from None


def trx_results(path, expected):
    raw = path.read_bytes()
    require(len(raw) <= 1_000_000 and b"<!DOCTYPE" not in raw.upper(), "Unexpected TRX format or size.")
    root = ET.fromstring(raw)
    rows = {}
    for node in root.findall("./{*}Results/{*}UnitTestResult"):
        name = node.attrib["testName"].rsplit(".", 1)[-1]
        require(name in expected and name not in rows, "Unexpected or duplicate TRX test.")
        counts = node.findtext("./{*}Output/{*}StdOut") or ""
        cases = expected[name]
        row = {"outcome": node.attrib["outcome"], "duration": node.attrib.get("duration")}
        if cases:
            row["seed"] = SEED
            match = re.search(rf"^generated=({cases}); discarded=0; replay={SEED}$", counts, re.M)
            row["generated"] = int(match[1]) if match else None
        rows[name] = row
    counters = root.find("./{*}ResultSummary/{*}Counters")
    require(counters is not None, "TRX counters are missing.")
    summary = {key: int(counters.attrib[key]) for key in ("total", "executed", "passed", "failed", "notExecuted")}
    return rows, summary, sha(raw)


def run_tests(target, directory, config, mode):
    profile = config["profile"]
    require(profile == "shelf", "No executable test mapping for the profile.")
    sdk = shutil.which("dotnet")
    require(sdk, ".NET SDK unavailable.")
    env = {key: os.environ[key] for key in ("PATH", "HOME", "USERPROFILE", "SYSTEMROOT", "TMPDIR", "TMP", "TEMP")
           if key in os.environ}
    env.update({"DOTNET_CLI_TELEMETRY_OPTOUT": "1", "DOTNET_NOLOGO": "1"})
    database = None
    if mode == "full":
        require(config["db"], "Choose the owned Stage 10 database before running the full profile.")
        ready = Path(config["db"])
        require_private(ready)
        sys.path.insert(0, str(HERE / "shelf"))
        from postgres import owned
        binding = read_json(ready)
        owned(binding)
        database = {key: binding[key] for key in ("image", "container", "host", "port", "database", "username")}
        database["ownershipSha256"] = sha(binding["owner"].encode())
        env["MARROW_STAGE10_DATABASE"] = str(ready)
    expected = {**PURE, **(DATABASE | ORIGINAL if mode == "full" else {})}
    with tempfile.TemporaryDirectory(prefix="build-", dir=directory) as scratch:
        work = Path(scratch)
        project = HERE / "shelf/ShelfReservations.Marrow.Tests.csproj"
        command = [sdk, "test", str(project), f"-p:ShelfTarget={target}", f"-p:MarrowCheckoutDir={config['engine']}",
                   "--artifacts-path", str(work / "artifacts"), f"-p:RestoreSources={Path.home() / '.nuget/packages'}",
                   "-p:NuGetAudit=false", "--results-directory", str(work), "--logger", "trx;LogFileName=verify.trx"]
        if mode == "pure":
            command += ["--filter", "Profile=Pure"]
        start = time.monotonic()
        rc = run_process(command, TOOLKIT, env, 90 if mode == "pure" else 160, work / "build.log")
        path = work / "verify.trx"
        if not path.is_file():
            return ("FAILED" if rc else "PARTIALLY_IMPLEMENTED",
                    {"exitCode": rc, "reason": "Build or test did not produce structured results."})
        tests, counts, fingerprint = trx_results(path, expected)
    operation = {"command": "dotnet test", "profile": f"shelf/{mode}", "exitCode": rc,
                 "durationSeconds": round(time.monotonic() - start, 3), "expected": sorted(expected),
                 "counts": counts, "tests": tests, "trxSha256": fingerprint, "persistence": database}
    if rc or counts["failed"] or any(row["outcome"] == "Failed" for row in tests.values()):
        return "FAILED", operation
    complete = (set(tests) == set(expected) and counts["executed"] == counts["passed"] == counts["total"] == len(expected)
                and counts["notExecuted"] == 0 and all(row["outcome"] == "Passed" for row in tests.values())
                and all(tests[name].get("generated") == n for name, n in expected.items() if n))
    return ("VERIFIED_INTEGRATION" if complete and mode == "full" else "PARTIALLY_IMPLEMENTED"), operation


def current_result(target, directory, config, mode):
    pointer_path = directory / f"current-{mode}.json"
    require(pointer_path.is_file(), "No current verification result for this profile.")
    pointer = read_json(pointer_path)
    run_id = pointer["runId"]
    require(adopt.RUN_ID.fullmatch(run_id), "Invalid verification run ID.")
    path = directory / f"run-{run_id}.json"
    report = read_json(path)
    require(pointer["sha256"] == sha(contents(path)) and report["runId"] == run_id
            and report["target"] == config["target"] and report["registration"] == config["registration"]
            and report["plan"] == config["plan"] and report["mode"] == mode
            and timedelta(0) <= utc() - datetime.fromisoformat(report["time"]) <= FRESHNESS
            and report["inputs"] == validate_binding(target, config), "Verification evidence is stale or mismatched.")
    return report, pointer["sha256"]


def execute_run(target, directory, config, mode):
    run_id = uuid.uuid4().hex
    inputs, operation = None, {}
    try:
        inputs = validate_binding(target, config)
        if config["profile"] == "plan-only":
            status = "PLAN_ONLY"
        elif config.get("approvedBuild") != inputs:
            status, operation = "BLOCKED", {"reason": "Owner authorization is missing for these exact build inputs."}
        else:
            check_shelf_dependencies(target)
            status, operation = run_tests(target, directory, config, mode)
            require(inputs == validate_binding(target, config), "Target or engine changed during verification.")
    except (Refusal, OSError, ValueError, RuntimeError, ET.ParseError, subprocess.SubprocessError) as error:
        status, operation = "BLOCKED", {"reason": str(error) if isinstance(error, Refusal)
                                        else "Required verification resources or results are unavailable."}
    report = {"schemaVersion": 1, "runId": run_id, "time": utc().isoformat(), "mode": mode,
              "status": status, "target": config["target"], "registration": config["registration"],
              "plan": config["plan"], "inputs": inputs, "operation": operation,
              "invariants": list(INVARIANTS) if config["profile"] == "shelf" else [],
              "tasks": TASKS if config["profile"] == "shelf" else {}}
    path = directory / f"run-{run_id}.json"
    put(path, report)
    put(directory / f"current-{mode}.json", {"runId": run_id, "sha256": sha(contents(path))})
    return report


def review_input(target, directory, config):
    report, fingerprint = current_result(target, directory, config, "full")
    review_inventory = {
        "specFiles": {kind: f"{config['spec']}/{name}" for kind, name in adopt.SPEC_FILES.items()},
    }
    if config["profile"] == "shelf":
        review_inventory["sourceFiles"] = sorted(inventory(target))
        review_inventory["harnessFiles"] = [
            str(HERE / "shelf/ShelfVerificationTests.cs"),
            str(HERE / "shelf/ShelfReservations.Marrow.Tests.csproj"),
        ]
    return {**report, "evidenceSha256": fingerprint, "reviewInventory": review_inventory}


def review_check(target, directory, config, run_id):
    require(config["registration"], "Independent review writes require a registered workspace.")
    report, fingerprint = current_result(target, directory, config, "full")
    require(run_id in (None, report["runId"]), "Review does not select the current verification run.")
    run_id = report["runId"]
    path = safe_path(target, f".kiro/marrow-verify/review-{run_id}.json")
    review = register.json_object(contents(path), "independent audit review")
    require(set(review) == {"runId", "evidenceSha256", "verdict", "findings"}
            and review["runId"] == run_id and review["evidenceSha256"] == fingerprint
            and review["verdict"] in ("PASS", "NEEDS_REVISION", "BLOCKED")
            and isinstance(review["findings"], list) and 0 < len(review["findings"]) <= 20
            and all(isinstance(item, str) and 0 < len(item) <= 400 for item in review["findings"]),
            "Review is malformed or refers to different evidence.")
    require(review["verdict"] == "PASS" and report["status"] in ("VERIFIED_INTEGRATION", "PLAN_ONLY"),
            "Independent review or the deterministic result did not pass.")
    result = {"status": report["status"], "review": "PASS", "runId": run_id, "evidenceSha256": fingerprint,
              "reviewSha256": sha(contents(path))}
    put(safe_path(target, f".kiro/marrow-verify/accepted-{run_id}.json"), result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("configure", "run", "review-input", "review-check"))
    parser.add_argument("--target", type=Path, default=Path.cwd())
    parser.add_argument("--state", type=Path, default=os.environ.get("MARROW_VERIFY_STATE"))
    parser.add_argument("--registration-state", type=Path)
    parser.add_argument("--spec")
    parser.add_argument("--adoption-run")
    parser.add_argument("--plan-origin", type=Path)
    parser.add_argument("--approve-derivation", action="store_true")
    parser.add_argument("--profile", choices=("plan-only", "shelf"))
    parser.add_argument("--approve-build", action="store_true")
    parser.add_argument("--database", type=Path)
    parser.add_argument("--mode", choices=("full", "pure"), default="full")
    parser.add_argument("--run")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        require(args.state is not None, "Set an explicit private state directory.")
        target = args.target
        if adopt.check_workspace(target, TOOLKIT, allow_reference=True):
            require(args.command != "review-check" and args.profile in (None, "plan-only")
                    and not args.registration_state and not args.approve_build and not args.database,
                    "Read-only workspace requires unregistered plan-only verification.")
        directory = state_for(args.state, target)
        if args.command == "configure":
            args.state.mkdir(mode=0o700, exist_ok=True)
            directory.mkdir(mode=0o700, exist_ok=True)
            with exclusive(directory):
                result = configure(args, target, directory)
        elif args.command == "run":
            with exclusive(directory):
                result = execute_run(target, directory, read_json(directory / "binding.json"), args.mode)
        else:
            with exclusive(directory):
                config = read_json(directory / "binding.json")
                if args.command == "review-input":
                    result = review_input(target, directory, config)
                else:
                    require(args.run is None or adopt.RUN_ID.fullmatch(args.run), "Select one verification run.")
                    result = review_check(target, directory, config, args.run)
    except (Refusal, OSError, KeyError, TypeError, ValueError, RuntimeError, ET.ParseError, subprocess.SubprocessError) as error:
        result = {"status": "BLOCKED", "reason": str(error) if isinstance(error, Refusal)
                  else "Verification prerequisites or evidence are unavailable."}
    print(json.dumps(result, sort_keys=True))
    return STATUSES.get(result["status"], 0)


if __name__ == "__main__":
    sys.exit(main())
