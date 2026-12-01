#!/usr/bin/env python3
"""Local state, path checks and acceptance for the native Marrow adoption recipe."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import uuid

TOOLKIT = Path(__file__).resolve().parents[2]
CATALOG_DIR = TOOLKIT / "tools/marrow-runtime-mcp/intelligence"
STATE = ".kiro/marrow-adopt/runs"
BINDING = ".kiro/marrow-adopt-target.json"
SPEC_FILES = dict(requirements="requirements.md", design="design.md", tasks="tasks.md",
                  blueprint="integration-blueprint.md")
STAGES = ("cartographer", "architect", "designer", "composer")
FIELDS = {
    "cartographer": {
        "profile": dict, "runtime": list, "layers": list, "authority": dict, "history": dict,
        "storage": dict, "versions": dict, "goals": list, "evidence": list, "unknowns": list,
    },
    "architect": {
        "primaryPattern": str, "additionalPatterns": list, "reusedProjects": list,
        "reusedContracts": list, "dependencyProposal": dict, "dependencyVerdict": str,
        "adaptedComponents": list, "newAdapters": list, "newInfrastructure": list,
        "historyModel": dict, "domainGaps": list, "unsupported": list, "invariantIds": list,
        "risks": list, "unknowns": list, "targetEvidenceIds": list, "engineReferences": list,
        "engineCatalogVersion": str, "context7": dict,
    },
    "designer": {
        "stateShape": dict, "inputShape": dict, "contextShape": dict, "transitionRules": list,
        "coordinates": dict, "ordering": str, "checkpointPolicy": dict, "versionRegistration": dict,
        "restoreContract": str, "forkPolicy": str, "comparisonSemantics": str, "persistence": dict,
        "authorization": str, "retryAndConcurrency": str, "errors": list, "testScenarios": list,
        "proposedTypes": list, "invariantIds": list, "targetEvidenceIds": list,
        "engineReferences": list, "unknowns": list,
    },
    "composer": {"specDir": str, "files": dict, "engineReferences": list, "invariantIds": list,
                 "evidenceIds": list, "unresolved": list},
    "auditor": {"attempt": int, "verdict": str, "findings": list, "coverage": list,
                "residualUnknowns": list, "specSha256": str},
}
PROFILE_VALUES = {
    "language": "csharp javascript typescript python other unknown",
    "backend": "dotnet non-dotnet none unknown",
    "frontend": "react other none unknown",
    "history": "ordered partial none unknown",
    "state": "event-sourced mutable-crud simulation other unknown",
    "persistence": "postgres other none unknown",
    "versions": "pinned unpinned unknown",
}
FEATURES = set("record restore replay fork compare".split())
IGNORED = {".git", ".kiro", ".venv", "node_modules", "bin", "obj", "__pycache__", ".pytest_cache"}
SECRET = re.compile(r"(?i)(^\.env(?:$|\.)|^id_[a-z0-9]+|^\.(?:netrc|npmrc|pypirc)$|"
                    r"(?:credential|secret|password|token)|\.(?:pem|key|pfx|p12|jks|db|sqlite3?)(?:$|[-.]))")
RUN_ID = re.compile(r"[0-9a-f]{32}")
SPEC_PATH = re.compile(r"\.kiro/specs/marrow-integration(?:-v(?:[2-9]|[1-9][0-9]+))?")
MAX_BYTES = 2_000_000


class Refusal(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise Refusal(message)


def overlaps(a, b):
    if sys.platform in ("win32", "darwin"):
        a, b = (Path(os.fspath(path).casefold()) for path in (a, b))
    return a.is_relative_to(b) or b.is_relative_to(a)


def clean_absolute(path):
    require(path.is_absolute() and ".." not in path.parts, "Use an explicit absolute path without traversal.")


def workspace_policy():
    """Read local protections from the operator's home, never from the target."""
    path = Path.home() / ".marrow-workspace-policy.json"
    label = "Invalid local Marrow workspace policy."
    try:
        info = path.lstat()
    except FileNotFoundError:
        return (path,), ()
    reparse = getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    require(stat.S_ISREG(info.st_mode) and not reparse
            and (os.name == "nt" or (info.st_uid == os.getuid() and not info.st_mode & 0o077)),
            "Local Marrow workspace policy must be an owner-only regular file.")

    def unique(pairs):
        record = dict(pairs)
        require(len(record) == len(pairs), label)
        return record

    def roots(value):
        require(isinstance(value, list), label)
        result = []
        for entry in value:
            require(isinstance(entry, str) and "\0" not in entry, label)
            root = Path(entry)
            require(root.is_absolute() and root.parts[1:] and ".." not in root.parts
                    and str(root) == entry, "Use canonical absolute roots in the local Marrow workspace policy.")
            result.append(root)
        return tuple(result)

    def open_policy(filename, flags):
        return os.open(filename, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))

    try:
        with open(path, "rb", opener=open_policy) as stream:
            opened = os.fstat(stream.fileno())
            require(os.path.samestat(info, opened) and opened.st_mode == info.st_mode
                    and opened.st_uid == info.st_uid, label)
            raw = stream.read(65537)
        require(len(raw) <= 65536, label)
        record = json.loads(raw, object_pairs_hook=unique)
    except (ValueError, OSError, RecursionError) as error:
        if isinstance(error, Refusal):
            raise
        raise Refusal(label) from None
    require(isinstance(record, dict) and set(record) == {"protected", "readOnlyReferences"}, label)
    return (path, *roots(record["protected"])), roots(record["readOnlyReferences"])


def protected_paths():
    protected, references = workspace_policy()
    return (*protected, *references)


def check_workspace(path, *toolkits, allow_reference=False):
    clean_absolute(path)
    protected, references = workspace_policy()
    require(all(not overlaps(path, other) for other in (*toolkits, *protected)),
            "Protected or toolkit workspace.")
    reference = any(overlaps(path, root) for root in references)
    require(not reference or (allow_reference and any(path.is_relative_to(root) for root in references)),
            "Protected read-only workspace.")
    try:
        canonical = path.resolve(strict=True)
    except (OSError, RuntimeError):
        raise Refusal("Target workspace is unavailable.") from None
    require(canonical == path and path.is_dir(), "Noncanonical target workspace.")
    return reference


def safe_path(root, relative):
    parts = relative.split("/")
    require(not any(p in ("", ".", "..") or "\\" in p or ":" in p for p in parts),
            "Unsafe relative path.")
    path = root
    for part in parts:
        path /= part
        require(not path.is_symlink(), "Symbolic links are outside the adoption file boundary.")
    return path


def contents(path):
    info = path.stat()
    require(stat.S_ISREG(info.st_mode) and info.st_size <= MAX_BYTES,
            "Expected a bounded regular file.")
    return path.read_bytes()


def data(path):
    value = json.loads(contents(path))
    require(isinstance(value, dict), "Expected a JSON object.")
    return value


def sha(value):
    return hashlib.sha256(value).hexdigest()


def json_bytes(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False).encode()


def digest(value):
    return sha(json_bytes(value))


def put(path, value):
    fd, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(json_bytes(value) + b"\n")
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def inventory(root, base="", exclude=""):
    entries = {}
    def walk_error(error):
        raise error
    for directory, folders, files in os.walk(root / base, onerror=walk_error):
        directory = Path(directory)
        for name in sorted(folders + files):
            rel = (directory / name).relative_to(root).as_posix()
            if (rel == exclude or (base and rel == ".kiro/marrow-adopt")
                    or (base and rel == ".kiro/marrow-toolkit")
                    or (not base and name in IGNORED) or SECRET.search(name)
                    or name in {".DS_Store", ".git"}):
                if name in folders:
                    folders.remove(name)
                continue
            path = safe_path(root, rel)
            if name in files:
                entries[rel] = sha(contents(path))
                require(len(entries) <= 5000, "Target snapshot exceeds 5,000 files.")
    return entries


def selected_target(cwd, *, read_only=False):
    roots = [TOOLKIT]
    if (engine_root := os.environ.get("MARROW_ENGINE_ROOT")) and Path(engine_root).is_absolute():
        roots.append(Path(engine_root).resolve())
    check_workspace(cwd, *roots, allow_reference=read_only)
    root = cwd
    marker_path = safe_path(root, BINDING)
    require(marker_path.is_file(), "Missing explicit target identity and objective.")
    marker = data(marker_path)
    require(marker.get("schemaVersion") == 1 and marker.get("targetRoot") == str(root)
            and isinstance(marker.get("objective"), str) and marker["objective"].strip(),
            "Missing or invalid explicit target identity or objective.")
    if "installation" in marker:
        _, engine_root = bound_installation(marker)
        require(not overlaps(root, engine_root),
                "Protected or engine workspace.")
    return root, marker["objective"]


def bound_installation(marker):
    installation = marker["installation"]
    require(isinstance(installation, dict) and installation.get("toolkitRoot") == str(TOOLKIT)
            and isinstance(installation.get("engineRoot"), str),
            "Invalid toolkit binding. Check portable registration.")
    engine = Path(installation["engineRoot"])
    require(engine.is_absolute() and engine.is_dir() and engine.resolve() == engine,
            "Invalid engine binding. Check portable registration.")
    return TOOLKIT, engine


def engine_for_target(root):
    marker = data(safe_path(root, BINDING))
    if "installation" not in marker:
        return current_engine()
    toolkit, engine = bound_installation(marker)
    return current_engine((toolkit, engine))


def current_engine(installation=None):
    catalog = CATALOG_DIR / "catalog/engine.json"
    fingerprint = sha(contents(catalog))
    env = {**os.environ, "MARROW_ENGINE_ROOT": str(installation[1])} if installation else None
    result = subprocess.run(["node", str(CATALOG_DIR / "catalog-validation.mjs")],
                            cwd=TOOLKIT, env=env, capture_output=True, text=True, timeout=20)
    require(result.returncode == 0, "Catalog evidence is stale, missing or invalid.")
    model = data(catalog)
    require(sha(contents(catalog)) == fingerprint, "Catalog changed during validation.")
    identity = {
        "catalogSha256": fingerprint, "catalogVersion": model["metadata"]["catalogVersion"],
        "head": model["metadata"]["engine"]["head"],
    }
    if installation:
        identity.update(toolkitRoot=str(installation[0]), engineRoot=str(installation[1]))
    return model, identity


def begin(root, objective):
    _, engine = engine_for_target(root)
    source = inventory(root)
    require(source, "No target source evidence.")
    kiro = inventory(root, ".kiro")
    state = safe_path(root, STATE)
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    specs = safe_path(root, ".kiro/specs")
    specs.mkdir(exist_ok=True)
    for version in range(1, 1000):
        slug = "marrow-integration" + (f"-v{version}" if version > 1 else "")
        dest = specs / slug
        try:
            dest.mkdir()
            break
        except FileExistsError:
            continue
    else:
        raise Refusal("No unused specification destination.")
    rid = uuid.uuid4().hex
    folder = state / rid
    folder.mkdir(mode=0o700)
    record = dict(schemaVersion=1, runId=rid, targetId=sha(str(root).encode())[:32],
                  targetRoot=str(root), objective=objective, specDir=dest.relative_to(root).as_posix(),
                  sourceSnapshotSha256=digest(source), kiroBeforeSha256=digest(kiro), engine=engine)
    put(folder / "source-snapshot.json", source)
    put(folder / "kiro-before.json", kiro)
    put(folder / "run.json", record)
    return record


def stage_record(folder, run, stage, previous, catalog):
    value = data(safe_path(folder, stage + ".json"))
    role = "auditor" if stage.startswith("auditor-") else stage
    require(value.get("schemaVersion") == 1 and value.get("runId") == run["runId"]
            and value.get("targetId") == run["targetId"] and value.get("summary")
            and isinstance(value["summary"], str) and value.get("previousSha256") == previous,
            f"Invalid {role} handoff identity or predecessor.")
    require(all(type(value.get(name)) is kind for name, kind in FIELDS[role].items()),
            f"Invalid {role} handoff fields.")
    for field, catalog_group in (("engineReferences", "contracts"), ("reusedContracts", "contracts"),
                                 ("reusedProjects", "projects"), ("invariantIds", "invariants")):
        entries = value.get(field, [])
        allowed = {item["id"] for item in catalog[catalog_group]
                   if item.get("visibility") != "internal" and item.get("layer") not in {"domain", "host"}}
        if field == "engineReferences":
            allowed.update(item["id"] for item in catalog["capabilities"])
        require(all(isinstance(x, str) and x in allowed for x in entries), f"Unknown or nonpublic {field}.")
    return value


def check_profile(root, value, source):
    profile = value["profile"]
    require(set(profile) <= set(PROFILE_VALUES) | {"framework", "features"}
            and all(k not in profile or (isinstance(profile[k], str) and profile[k] in v.split())
                    for k, v in PROFILE_VALUES.items()), "Invalid target profile.")
    features = profile.get("features", [])
    require(isinstance(features, list) and len(features) <= 5
            and all(isinstance(f, str) and f in FEATURES for f in features), "Invalid adoption features.")
    require("framework" not in profile or (isinstance(profile["framework"], str)
            and re.fullmatch(r"[\w.-]{1,64}", profile["framework"])), "Invalid framework field.")
    ids = set()
    for item in value["evidence"]:
        require(isinstance(item, dict) and all(isinstance(item.get(k), str) and item[k].strip()
                for k in ("id", "path", "symbol", "lines", "observation")), "Invalid source evidence.")
        rel, eid = item["path"], item["id"]
        require(rel in source and eid not in ids, "Evidence path or ID is outside the source index.")
        match = re.fullmatch(r"(\d+)-(\d+)", item["lines"])
        require(match, "Invalid source line span.")
        start, end = map(int, match.groups())
        lines = contents(safe_path(root, rel)).decode().splitlines()
        if not (1 <= start <= end <= len(lines) and item["symbol"] in "\n".join(lines[start-1:end])):
            matching = [i for i, line in enumerate(lines, 1) if item["symbol"] in line][:8]
            raise Refusal(f"Evidence symbol is absent from the cited target lines for {eid} in {rel}. "
                          f"Matching literal line numbers: {matching or 'none'}.")
        ids.add(eid)
    require(ids and value["runtime"] and value["layers"] and value["goals"],
            "Missing essential target evidence.")
    for section in [*value["runtime"], *value["layers"], *value["goals"],
                    *(value[k] for k in ("authority", "history", "storage", "versions"))]:
        require(isinstance(section, dict), "Invalid profile section.")
        evidence = section.get("evidenceIds")
        require(isinstance(evidence, list) and all(isinstance(x, str) and x in ids for x in evidence),
                "Profile references unknown evidence.")
    return ids


def check_architecture(value, profile, catalog):
    native = profile.get("backend") == "dotnet" or profile.get("language") == "csharp"
    if native and profile.get("framework") == catalog["metadata"]["engine"]["framework"]:
        applicable = "P02" if profile.get("frontend") not in (None, "none", "unknown") else "P01"
    elif not native and (profile.get("backend") in {"non-dotnet", "none"}
                         or profile.get("language") in {"python", "typescript", "javascript", "other"}):
        applicable = "P03"
    else:
        applicable = "P06"
    require(applicable != "P06", "P06: insufficient target evidence or unsupported native compatibility. Planning blocked.")
    require(value["primaryPattern"] == applicable
            and value["dependencyVerdict"] in {"OK", "conditional"}
            and value["engineCatalogVersion"] == catalog["metadata"]["catalogVersion"],
            "Architecture decision is unsupported or engine evidence is stale.")
    required_patterns = set()
    if profile.get("history") == "ordered":
        required_patterns.add("P04")
    if profile.get("state") == "mutable-crud" or profile.get("history") in {"none", "partial"}:
        required_patterns.add("P05")
    patterns = value["additionalPatterns"]
    require(all(p in ("P04", "P05") for p in patterns) and required_patterns <= set(patterns),
            "Missing or unsupported ordered history or capture pattern.")
    proposal = value["dependencyProposal"]
    components = proposal.get("components", [])
    projects = {x["id"]: x for x in catalog["projects"] if x["layer"] in {"core", "infrastructure"}}
    require(proposal.get("mode") == ("proposed-service" if applicable == "P03" else "shipped-engine")
            and isinstance(components, list) and "Marrow.Infrastructure" in components
            and all(isinstance(c, str) and c in projects for c in components),
            "Architecture omits the shipped composition or asserts unsupported dependencies.")
    refs = proposal.get("references", [])
    require(isinstance(refs, list) and all(isinstance(e, dict) and e.get("from") in projects
            and e.get("to") in projects[e["from"]]["references"] for e in refs),
            "Unsupported engine project edge.")
    require(value["unsupported"] and value["engineReferences"] and value["reusedProjects"],
            "Missing reuse evidence or unsupported capability boundary.")


def specification(root, run, value, catalog, overrides=None):
    dest = run["specDir"]
    files = {k: f"{dest}/{v}" for k, v in SPEC_FILES.items()}
    require(value["specDir"] == dest and value["files"] == files, "Invalid specification inventory.")
    raw = {key: contents(safe_path(root, path)) for key, path in (overrides or files).items()}
    md = {key: blob.decode() for key, blob in raw.items()}
    require(all(text.strip() for text in md.values()), "Empty specification artifact.")
    reqs = re.split(r"(?m)^### Requirement (\d+)\b[^\n]*\n", md["requirements"])
    require(len(reqs) >= 3 and md["requirements"].startswith("# Requirements Document"),
            "Missing native requirements.")
    criteria = set()
    requirements = set()
    for req, body in zip(reqs[1::2], reqs[2::2]):
        items = re.findall(r"(?mi)^\s*(\d+)\.\s+.*\bSHALL\b", body)
        require(req not in requirements and items and len(set(items)) == len(items)
                and "#### Acceptance Criteria" in body, "Missing or duplicated requirement criteria.")
        requirements.add(req)
        criteria.update(f"{req}.{item}" for item in items)
    require(all(re.search(rf"(?m)^## {heading}$", md["design"]) for heading in
                ("Overview", "Architecture", "Components and Interfaces", "Data Models",
                 "Error Handling", "Testing Strategy")), "Missing native design sections.")
    require(md["tasks"].startswith("# Implementation Plan")
            and not re.search(r"(?m)^\s*[-*]\s+\[[^ ]\]", md["tasks"]), "Tasks must be native and unchecked.")
    tasks = re.split(r"(?m)^- \[ \] (\d+)\. [^\n]+\n", md["tasks"])
    require(len(tasks) >= 3 and len(set(tasks[1::2])) == len(tasks[1::2]), "Missing or duplicate native tasks.")
    linked = set()
    for task, body in zip(tasks[1::2], tasks[2::2]):
        ref = re.search(r"(?mi)^[ \t]*(?:-[ \t]+)?_Requirements:[ \t]*([^\r\n_]+)_[ \t]*$", body)
        require(ref, f"Implementation task {task} has no requirement links.")
        links = {x.strip() for x in ref[1].split(",")}
        require(links <= criteria, f"Implementation task {task} has broken requirement links.")
        linked.update(x.split(".")[0] for x in links)
    require(linked == requirements, "One or more requirements have no implementation task.")
    for label in ("Engine and catalog identity", "Source snapshot identity", "Source evidence"):
        require(f"## {label}" in md["blueprint"], "Blueprint is missing evidence sections.")
    require(run["sourceSnapshotSha256"] in md["blueprint"]
            and run["engine"]["catalogSha256"] in md["blueprint"], "Blueprint identity does not match the run.")
    engine = next(item for item in catalog["contracts"] if item["id"] == "ITimelineEngine")
    members = set(re.findall(r"\b([A-Za-z_]\w*Async)\s*\(", engine["declaration"]))
    invoked = set(re.findall(r"(?i)\b(?:timelineEngine|engine|ITimelineEngine)\s*\.\s*([A-Za-z_]\w*Async)\b",
                             "\n".join(md.values())))
    require(invoked <= members, "Specification invokes an unknown ITimelineEngine member.")
    return raw


def check_audit(value, catalog, expected, attempt):
    verdict = value["verdict"]
    require(value["attempt"] == attempt and value["specSha256"] == expected
            and verdict in {"PASS", "NEEDS_REVISION", "BLOCKED"}, "Audit does not match current specification.")
    invariants = {x["id"] for x in catalog["invariants"]}
    require(value["coverage"] and all(isinstance(c, dict) and c.get("invariantId") in invariants
            and c.get("state") == "proposed" and c.get("evidence") for c in value["coverage"]),
            "Missing or invalid independent verification coverage.")
    for finding in value["findings"]:
        require(isinstance(finding, dict) and all(finding.get(k) for k in
                ("id", "severity", "claim", "evidence", "affected", "requiredCorrection"))
                and finding["severity"] in {"critical", "high", "medium", "low"},
                "Invalid audit finding.")
        require(verdict != "PASS" or finding["severity"] not in {"critical", "high"}
                or finding.get("status") == "resolved", "Blocking audit finding.")
    return verdict


def execute(root, objective, args, *, read_only=False):
    require(not read_only or args.command == "accept", "Read-only adoption evidence supports acceptance checks only.")
    if args.command == "begin":
        return begin(root, objective)
    require(args.run and RUN_ID.fullmatch(args.run), "Missing or invalid run identifier.")
    folder = safe_path(root, f"{STATE}/{args.run}")
    run = data(safe_path(folder, "run.json"))
    require(run.get("runId") == args.run and run.get("targetRoot") == str(root)
            and run.get("targetId") == sha(str(root).encode())[:32] and run.get("objective") == objective
            and SPEC_PATH.fullmatch(run.get("specDir", "")), "Run identity or allocated destination mismatch.")
    dest = safe_path(root, run["specDir"])
    accepted = safe_path(folder, "accepted.json")
    source = inventory(root)
    require(digest(source) == run["sourceSnapshotSha256"], "Target source changed.")
    require(digest(inventory(root, ".kiro", exclude=run["specDir"])) == run["kiroBeforeSha256"],
            "Pre-existing Kiro files changed.")
    catalog, engine = engine_for_target(root)
    require(engine == run["engine"], "Run engine catalog identity changed.")
    if args.command == "entry":
        require(args.stage in STAGES[1:] + ("auditor",), "Invalid entry stage.")
        last = STAGES[-1] if args.stage == "auditor" else STAGES[STAGES.index(args.stage)-1]
    else:
        last = "composer" if args.stage == "auditor" or args.command in ("accept", "begin-revision", "authorize-recovery") else args.stage
    require(last in STAGES, "Invalid workflow stage.")
    if args.command == "validate" and args.stage in {"composer", "auditor"}:
        accepted.unlink(missing_ok=True)
    previous = None
    for stage in STAGES[:STAGES.index(last)+1]:
        handoff = stage_record(folder, run, stage, previous, catalog)
        payload = contents(safe_path(folder, stage + ".json"))
        receipt = dict(ok=True, runId=args.run, stage=stage, sha256=sha(payload))
        if stage == "cartographer":
            evidence = check_profile(root, handoff, source)
            profile = handoff["profile"]
        if stage == "architect":
            check_architecture(handoff, profile, catalog)
        if stage in ("architect", "designer", "composer"):
            refs = handoff["evidenceIds" if stage == "composer" else "targetEvidenceIds"]
            require(refs and all(isinstance(x, str) and x in evidence for x in refs),
                    "Handoff references unknown target evidence.")
        if stage == "designer":
            require(handoff["engineReferences"] and handoff["invariantIds"] and handoff["testScenarios"]
                    and handoff["proposedTypes"] and all(isinstance(t, dict) and t.get("exists") is False
                        and t.get("name") and t.get("kind") for t in handoff["proposedTypes"]),
                    "Adapter design lacks evidence or mislabels proposed types.")
        check = safe_path(folder, stage + ".check.json")
        if stage == "composer":
            writing = args.command == "validate" and args.stage == stage
            draft_paths = ({k: f"{STATE}/{args.run}/draft-{v}" for k, v in SPEC_FILES.items()} if writing else None)
            raw = specification(root, run, handoff, catalog, draft_paths)
            receipt["specSha256"] = digest({k: sha(blob) for k, blob in raw.items()})
            if writing:
                revision = safe_path(folder, "revision.json")
                already = check.exists()
                if already:
                    permission = data(revision)
                    old = specification(root, run, handoff, catalog)
                    old_digest = digest({k: sha(blob) for k, blob in old.items()})
                    require(permission.get("runId") == args.run
                            and permission.get("previousSpecSha256") == old_digest
                            and old_digest != receipt["specSha256"], "No authorized revision or unchanged content.")
                require(dest.is_dir() and {p.name for p in dest.iterdir()} ==
                        (set(SPEC_FILES.values()) if already else set()), "Allocated specification collided.")
                for key, blob in raw.items():
                    with safe_path(dest, SPEC_FILES[key]).open("wb" if already else "xb") as stream:
                        stream.write(blob)
                revision.unlink(missing_ok=True)
        if args.command == "validate" and args.stage == stage:
            put(check, receipt)
            return receipt
        require(data(check) == receipt, f"{stage} handoff is missing validation or has changed.")
        previous = receipt["sha256"]
    if args.command == "entry":
        return dict(runId=args.run, stage=args.stage, previousSha256=previous)
    recovery_path = safe_path(folder, "recovery.json")
    recovery = data(recovery_path) if recovery_path.exists() else None
    if args.command in ("begin-revision", "accept", "authorize-recovery"):
        attempt = next((n for n in (3, 2, 1)
                        if safe_path(folder, f"auditor-{n}.check.json").exists()), 1)
    else:
        attempt = args.attempt
    require(attempt in (1, 2, 3), "Invalid audit attempt.")
    if attempt == 3:
        prior = data(safe_path(folder, "auditor-2.check.json"))
        require(recovery and recovery.get("runId") == args.run and prior.get("verdict") == "NEEDS_REVISION"
                and recovery.get("auditSha256") == prior.get("sha256")
                and recovery.get("specSha256") == prior.get("specSha256")
                and recovery["specSha256"] != receipt["specSha256"],
                "Extra audit requires an explicitly authorized recovery and revised specification.")
    elif attempt == 2:
        require(not recovery or args.command != "validate", "Recovery preserves the second audit receipt.")
        prior = data(safe_path(folder, "auditor-1.check.json"))
        require(prior.get("verdict") == "NEEDS_REVISION"
                and prior.get("specSha256") != receipt["specSha256"],
                "Second audit requires a changed specification after a revision request.")
    stage = f"auditor-{attempt}"
    review = stage_record(folder, run, stage, previous, catalog)
    verdict = check_audit(review, catalog, receipt["specSha256"], attempt)
    audit_check = dict(ok=True, runId=args.run, stage=stage, attempt=attempt, verdict=verdict,
                       specSha256=receipt["specSha256"], sha256=sha(contents(safe_path(folder, stage + ".json"))))
    audit_path = safe_path(folder, stage + ".check.json")
    if args.command == "validate":
        put(audit_path, audit_check)
    else:
        require(data(audit_path) == audit_check, "Missing or stale audit validation.")
    if args.command == "authorize-recovery":
        require(attempt == 2 and verdict == "NEEDS_REVISION" and recovery is None,
                "Only one recovery is allowed after two completed, unresolved audits.")
        authorization = dict(runId=args.run, auditSha256=audit_check["sha256"],
                             specSha256=receipt["specSha256"])
        put(recovery_path, authorization)
        return authorization
    if args.command == "begin-revision":
        if verdict == "PASS":
            return dict(action="none", verdict=verdict)
        ordinary = attempt == 1 and not safe_path(folder, "auditor-2.json").exists()
        recovered = (attempt == 2 and recovery
                     and recovery.get("runId") == args.run
                     and recovery.get("auditSha256") == audit_check["sha256"]
                     and recovery.get("specSha256") == receipt["specSha256"]
                     and not safe_path(folder, "auditor-3.json").exists())
        require(verdict == "NEEDS_REVISION" and (ordinary or recovered),
                "Audit blocked or revision exhausted.")
        put(safe_path(folder, "revision.json"), dict(runId=args.run, previousSpecSha256=receipt["specSha256"]))
        return dict(action="revise", audit=stage + ".json")
    if args.command == "accept":
        require(verdict == "PASS", f"Independent audit returned {verdict}.")
    if verdict == "PASS":
        final = dict(**audit_check, specDir=run["specDir"], targetId=run["targetId"],
                     sourceSnapshotSha256=run["sourceSnapshotSha256"],
                     engineCatalogSha256=engine["catalogSha256"])
        if not read_only and (not accepted.exists() or contents(accepted) != json_bytes(final) + b"\n"):
            put(accepted, final)
    return audit_check


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("begin", "entry", "validate", "accept", "begin-revision", "authorize-recovery"))
    parser.add_argument("--run")
    parser.add_argument("--stage", choices=STAGES + ("auditor",))
    parser.add_argument("--attempt", type=int)
    args = parser.parse_args()
    try:
        root, objective = selected_target(Path.cwd())
        result = execute(root, objective, args)
        print(json.dumps({"ok": True, **result}))
    except (Refusal, OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        message = str(error) if isinstance(error, Refusal) else (
            "Required adoption artifact is missing, inaccessible or malformed.")
        print(json.dumps({"ok": False, "error": message}))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
