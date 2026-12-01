"""Local Ghost Lap lifecycle. Only the browser verifier performs application-level writes on a borrowed runtime."""
import argparse
from contextlib import contextmanager
import csv
from datetime import datetime, timezone
import errno
import hashlib
import http.client
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "deploy/marrow-local/compose.yaml"
VERIFIER = ROOT / "tests/E2E/marrow-local-ghostlap.mjs"
PROJECT = "marrow-kiro-local"
CORE = {"postgres", "redis", "migrate", "api", "realtime"}
OWNED_SERVICES = CORE | {"gateway"}
VOLUMES = {"postgres-data", "redis-data"}
OWNER_LABEL = "io.marrow.local.runtime"
CONFIG_LABEL = "io.marrow.local.configuration"
MIN_FREE = 12 * 1024**3
PORT = 5280
OPERATIONS = ("discover", "preflight", "plan", "status", "verify", "launch", "open", "stop", "restart")
SECRET_KEYS = ("POSTGRES_PASSWORD", "API_DB_PASSWORD", "REALTIME_DB_PASSWORD",
               "REALTIME_SOLO_DB_PASSWORD", "REDIS_PASSWORD", "IDENTITY_MASTER_SECRET")
CONFIG_FILES = (COMPOSE, COMPOSE.with_name("nginx.conf"),
                ROOT / "web/Dockerfile.marrow-ghostlap", ROOT / "web/Dockerfile.marrow-ghostlap.dockerignore")
EXIT = {"INVALID_ARGUMENT": 2, "MISSING_PREREQUISITE": 3, "AUTHORIZATION_REQUIRED": 4,
        "OWNERSHIP_REFUSED": 4, "INCOMPATIBLE": 5, "NOT_READY": 5, "VERIFICATION_FAILED": 5,
        "PORT_OCCUPIED": 6, "INSUFFICIENT_STORAGE": 6, "BUSY": 6, "PROVISION_FAILED": 7,
        "BROWSER_OPEN_FAILED": 7, "STATE_ERROR": 7}


class Failure(Exception):
    def __init__(self, code, message, recovery, missing=()):
        super().__init__(message)
        self.code = code
        self.recovery = recovery
        self.missing = list(missing)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Failure("INVALID_ARGUMENT", "Invalid operation or arguments.", "Run with --help for supported arguments.")


def run(argv, *, timeout=10, env=None):
    try:
        return subprocess.run(argv, cwd=ROOT, env=env, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None


def output(argv, **kwargs):
    result = run(argv, **kwargs)
    return result.stdout.strip() if result and result.returncode == 0 else None


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def configuration_id(revision):
    digest = hashlib.sha256(revision.encode())
    for file in CONFIG_FILES:
        digest.update(file.name.encode())
        digest.update(hashlib.sha256(file.read_bytes()).digest())
    return digest.hexdigest()


def local_url(value):
    match = re.fullmatch(r"http://(?:localhost|127\.0\.0\.1):([1-9][0-9]{0,4})/", value or "")
    if not match or not 1024 <= int(match[1]) <= 65535:
        raise Failure("INVALID_ARGUMENT", "Supply an HTTP loopback root URL with an explicit port (1024–65535).",
                      "Use http://localhost:<port>/ or http://127.0.0.1:<port>/.")
    return value


def read_http(url, route, address="127.0.0.1"):
    target = urlsplit(url)
    connection = http.client.HTTPConnection(address, target.port, timeout=4)
    try:
        connection.request("GET", route, headers={"Host": target.netloc, "Accept-Encoding": "identity"})
        response = connection.getresponse()
        return response.status, response.read(1024 * 1024)
    except (OSError, http.client.HTTPException):
        return None, b""
    finally:
        connection.close()


def json_http(url, route):
    code, body = read_http(url, route)
    try:
        value = json.loads(body) if code == 200 else {}
        return code, value if isinstance(value, dict) else {}
    except (ValueError, UnicodeError):
        return code, {}


def port_available(port):
    for family, address in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            with socket.socket(family) as sock:
                if os.name == "nt":
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                sock.bind((address, port))
        except OSError as exc:
            if family != socket.AF_INET6 or exc.errno not in (
                    errno.EAFNOSUPPORT, errno.EPROTONOSUPPORT, errno.EADDRNOTAVAIL, 10047, 10049):
                return False
    return True


def state_location():
    home = Path.home()
    if sys.platform == "darwin":
        base = home / "Library/Application Support"
    elif sys.platform == "win32":
        base = Path(os.getenv("LOCALAPPDATA", str(home / "AppData/Local")))
    else:
        base = Path(os.getenv("XDG_STATE_HOME", str(home / ".local/state")))
    if not base.is_absolute() or base.resolve().is_relative_to(ROOT):
        raise Failure("STATE_ERROR", "The runtime state location is unsafe.", "Use an absolute user-state directory outside the checkout.")
    state = base / "marrow-local"
    if state.resolve().is_relative_to(ROOT):
        raise Failure("STATE_ERROR", "The runtime state resolves into the checkout.", "Restore a private user-state directory outside the checkout.")
    return state


def require_private(path):
    if path.is_symlink():
        raise Failure("STATE_ERROR", "A runtime state path is a symbolic link.", "Restore a private non-linked state path.")
    if os.name != "nt":
        info = path.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise Failure("STATE_ERROR", "Runtime state permissions are too broad.", "Use owner-only permissions on runtime state.")


def private_directory(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    require_private(path)
    if os.name == "nt":
        who = output(["whoami", "/user", "/fo", "csv", "/nh"])
        sid = next(csv.reader([who or ""]), [""])[-1]
        if not re.fullmatch(r"S-1-[0-9-]+", sid):
            raise Failure("STATE_ERROR", "The current Windows SID could not be resolved.", "Run from the developer's Windows account.")
        result = run(["icacls", str(path), "/inheritance:r", "/grant:r", f"*{sid}:(OI)(CI)F"])
        if not result or result.returncode:
            raise Failure("STATE_ERROR", "Windows state ACL setup failed.", "Restore a user-owned local NTFS state directory.")


def read_state(path):
    if not path.exists() and not path.is_symlink():
        return None
    require_private(path.parent)
    require_private(path)
    if not stat.S_ISREG(path.stat().st_mode):
        raise Failure("STATE_ERROR", "Expected a regular runtime state file.", "Restore the original runtime state.")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Failure("STATE_ERROR", "Runtime state could not be parsed.", "Restore the original runtime state.")
    if not isinstance(value, dict) or value.get("schemaVersion") != 1:
        raise Failure("STATE_ERROR", "Unsupported runtime state format.", "Restore a version 1 state file.")
    return value


def write_state(path, value):
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".stage-")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            json.dump(value, file, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


@contextmanager
def lifecycle_lock(directory, key):
    private_directory(directory)
    lock = directory / (key + ".lock")
    # OS advisory locks disappear when the process exits, including on crashes. Keep the inode.
    if lock.is_symlink():
        raise Failure("STATE_ERROR", "The lifecycle lock is a symbolic link.", "Restore private state.")
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(lock, flags, 0o600), "r+b") as file:
        require_private(lock)
        if os.name == "nt":
            import msvcrt
            if os.fstat(file.fileno()).st_size == 0:
                file.write(b"\0")
                file.flush()
            file.seek(0)
            acquire = lambda: msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            acquire = lambda: fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            acquire()
        except OSError:
            raise Failure("BUSY", "A runtime operation already holds the lifecycle lock.", "Retry after the current operation completes.")
        yield


def new_owner(revision, configuration, engine, port):
    return {"schemaVersion": 1, "runtimeId": secrets.token_hex(16), "source": str(ROOT),
            "revision": revision, "configuration": configuration, "engineId": engine, "port": port,
            "checkpoint": "allocated", "secrets": {key: secrets.token_hex(32) for key in SECRET_KEYS}}


def owner_env(owner):
    # Compose gives shell values precedence over dotenv. Use only this instance's values and disable
    # automatic dotenv loading. Preserve the CLI's ordinary user configuration and credentials helpers.
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith(("COMPOSE_", "DOCKER_", "BUILDX_")) or key.upper() == "DOCKER_CONFIG"}
    env.update(owner["secrets"], MARROW_PORT=str(owner["port"]), MARROW_RUNTIME_ID=owner["runtimeId"],
               MARROW_CONFIG_ID=owner["configuration"], COMPOSE_DISABLE_ENV_FILE="1")
    return env


# Docker format strings enumerate only approved metadata. Never collect Config.Env or raw inspect JSON.
CONTAINER = ('{{json .Id}}|{{json .Image}}|{{json .Config.Image}}|{{json .Name}}|'
             '{{json (index .Config.Labels "com.docker.compose.project")}}|'
             '{{json (index .Config.Labels "com.docker.compose.service")}}|'
             '{{json (index .Config.Labels "io.marrow.local.runtime")}}|'
             '{{json (index .Config.Labels "io.marrow.local.configuration")}}|'
             '{{json .State.Status}}|{{json .State.ExitCode}}|{{if index .State "Health"}}{{json .State.Health.Status}}{{else}}null{{end}}|'
             '{{json .State.StartedAt}}|{{json .NetworkSettings.Ports}}|{{json .Config.Entrypoint}}')
FIELDS = ("id", "imageId", "image", "name", "project", "service", "owner", "configuration",
          "state", "exitCode", "health", "startedAt", "ports", "entrypoint")
LABEL_FORMAT = f'{{{{.Label "{OWNER_LABEL}"}}}}|{{{{.Label "{CONFIG_LABEL}"}}}}'
PROJECT_FORMAT = '{{.Label "com.docker.compose.project"}}'


class Docker:
    def __init__(self):
        self.cli = bool(shutil.which("docker"))
        self.context = output(["docker", "context", "show"]) if self.cli else None
        self.endpoint = output(["docker", "context", "inspect", self.context,
                                "--format", "{{.Endpoints.docker.Host}}"]) if self.context else None
        self.local = bool(self.endpoint and self.endpoint.startswith(("unix:///", "npipe:////./pipe/")))
        self.prefix = ["docker", "--context", self.context] if self.local else []
        self.compose = output(self.prefix + ["compose", "version", "--short"]) if self.local else None
        self.compose_supported = bool(self.compose and re.match(r"^v?(?:2\.(?:2[4-9]|[3-9][0-9]|[1-9][0-9]{2,})|[3-9][0-9]*|[1-9][0-9]+)\.", self.compose))
        info = output(self.prefix + ["info", "--format", "{{.ID}}|{{.OSType}}|{{.Architecture}}"]) if self.local else None
        parts = info.split("|") if info else []
        self.engine, self.os, self.arch = parts if len(parts) == 3 else (None, None, None)

    def query(self, *args):
        result = output(self.prefix + list(args))
        if result is None:
            raise Failure("NOT_READY", "Docker metadata query failed.", "Check the selected local Docker daemon and retry.")
        return result

    def projects(self):
        rows = self.query("ps", "-a", "--filter", "label=com.docker.compose.project",
                          "--format", PROJECT_FORMAT + '|{{.Label "com.docker.compose.service"}}')
        grouped = {}
        for row in rows.splitlines():
            project, service = row.split("|", 1)
            grouped.setdefault(project, set()).add(service)
        return grouped

    def containers(self, project, *, reserved=False):
        args = ["ps", "-aq", "--no-trunc"]
        if not reserved:
            args += ["--filter", f"label=com.docker.compose.project={project}"]
        else:
            args += ["--filter", f"name=^{project}-"]
        ids = set(self.query(*args).splitlines())
        if reserved:
            ids.update(self.query("ps", "-aq", "--no-trunc", "--filter",
                                  f"label=com.docker.compose.project={project}").splitlines())
        if not ids:
            return []
        rows = self.query("inspect", "--type", "container", "--format", CONTAINER, *sorted(ids)).splitlines()
        return [dict(zip(FIELDS, map(json.loads, row.split("|", len(FIELDS) - 1)))) for row in rows]

    def owned_storage(self):
        resources = []
        for kind, names in (("network", {"default"}), ("volume", VOLUMES)):
            rows = self.query(kind, "ls", "--format", "{{.Name}}|" + PROJECT_FORMAT + "|" + LABEL_FORMAT)
            for row in rows.splitlines():
                name, project, owner, configuration = row.split("|")
                if name.startswith(PROJECT + "_") or project == PROJECT:
                    resources.append({"kind": kind, "name": name, "project": project, "owner": owner,
                                      "configuration": configuration,
                                      "expected": name in {f"{PROJECT}_{item}" for item in names}})
        names = [(item["kind"], item["name"]) for item in resources]
        if len(names) != len(set(names)):
            raise Failure("OWNERSHIP_REFUSED", "Duplicate names match the reserved toolkit project.",
                          "Resolve foreign network or volume names before using the toolkit lifecycle.")
        return resources

    def revision(self, image):
        # The allowed projection omits all image environment and build-argument values.
        value = self.query("image", "inspect", "--format", '{{index .Config.Labels "org.opencontainers.image.revision"}}', image)
        return value if re.fullmatch(r"[a-f0-9]{40}", value) else None

    def compose_run(self, owner, args, timeout=120):
        command = self.prefix + ["compose", "--project-directory", str(COMPOSE.parent), "-p", PROJECT, "-f", str(COMPOSE)]
        build_result = run(command + args, timeout=timeout, env=owner_env(owner))
        if not build_result or build_result.returncode:
            raise Failure("PROVISION_FAILED", "An owned Compose step failed or timed out.",
                          "Inspect the checkpoint and the owned service status. Retry the same launch after resolving the cause.")


def reportable_containers(rows):
    return [{key: row[key] for key in ("id", "imageId", "service", "state", "health", "startedAt", "exitCode")}
            for row in sorted(rows, key=lambda row: row["service"] or "")]


def check_ownership(owner, rows, storage, engine, revision, configuration):
    if owner is None:
        if not rows and not storage:
            return
    elif (owner.get("engineId") == engine and owner.get("source") == str(ROOT)
          and owner.get("revision") == revision and owner.get("configuration") == configuration
          and re.fullmatch(r"[0-9a-f]{32}", str(owner.get("runtimeId")))
          and type(owner.get("port")) is int and 1024 <= owner["port"] <= 65535
          and isinstance(owner.get("secrets"), dict) and set(owner["secrets"]) == set(SECRET_KEYS)
          and all(re.fullmatch(r"[0-9a-f]{64}", str(owner["secrets"][key])) for key in SECRET_KEYS)):
        services = set()
        for row in rows:
            service = row["service"]
            if (service not in OWNED_SERVICES or service in services
                    or row["name"] != f"/{PROJECT}-{service}-1"
                    or row["project"] != PROJECT or row["owner"] != owner["runtimeId"]
                    or row["configuration"] != configuration):
                break
            services.add(service)
        else:
            if all(item["expected"] and item["project"] == PROJECT
                   and item["owner"] == owner["runtimeId"] and item["configuration"] == configuration
                   for item in storage):
                return
    raise Failure("OWNERSHIP_REFUSED", "The reserved project or its persisted state does not match this toolkit instance.",
                  "Use the original checkout and Docker engine, and resolve foreign project resources separately.")


def published_port(row, inside):
    bindings = (row["ports"] or {}).get(inside)
    if (not bindings or len(bindings) != 1 or bindings[0].get("HostIp") != "127.0.0.1"
            or not str(bindings[0].get("HostPort", "")).isdigit()):
        return None
    return int(bindings[0]["HostPort"])


def migration_status(row):
    return "missing" if not row else ("complete" if row["state"] == "exited" and row["exitCode"] == 0 else row["state"])


def assert_health(rows, names):
    if any(name not in rows or rows[name]["state"] != "running" or rows[name]["health"] != "healthy"
           for name in names):
        raise Failure("NOT_READY", "One or more required Ghost Lap services are not healthy.",
                      "Check the selected runtime service statuses and retry.")


def verify_frontend(url):
    code, page = read_http(url, "/")
    entry = re.search(rb'<script\b[^>]*\bsrc="(/(?:src/main\.tsx|assets/[^" /]+\.js)(?:\?[^"]*)?)"', page)
    if urlsplit(url).hostname == "localhost":
        # The ordinary system browser may prefer IPv6. Refuse a different service on that address.
        try:
            ipv6 = socket.create_connection(("::1", urlsplit(url).port), timeout=1)
        except OSError:
            ipv6 = None
        if ipv6:
            ipv6.close()
            if read_http(url, "/", "::1") != (code, page):
                raise Failure("INCOMPATIBLE", "The localhost URL resolves to different IPv4 and IPv6 frontends.",
                              "Use the explicitly verified IPv4 URL for borrowing, or free the conflicting IPv6 port.")
    if code != 200 or b"<title>Ghost Lap" not in page or not entry:
        raise Failure("NOT_READY", "The selected URL did not serve the Ghost Lap entry page.", "Check the explicit loopback frontend URL.")
    entry_code, script = read_http(url, entry[1].decode("ascii"))
    asset_code, arena = read_http(url, "/game-assets/backgrounds/snow_arena.webp")
    if entry_code != 200 or not script or asset_code != 200 or arena[:4] != b"RIFF" or arena[8:12] != b"WEBP":
        raise Failure("NOT_READY", "The Ghost Lap entry module or arena asset is unavailable.", "Check frontend assets and routing.")
    vite = entry[1].startswith(b"/src/")
    content = page + script
    if vite:
        # Vite rewrites its 13-digit HMR timestamps without changing entry code.
        # Keep backend routing and production asset content in the binding.
        content = re.sub(rb"""[?&]t=[0-9]{13}(?=["'])""", b"", content)
    return {"http": 200, "entry": "vite" if vite else "production",
            "arenaAsset": 200, "fingerprint": hashlib.sha256(content).hexdigest()}


def verify_routes(url):
    code, metadata = json_http(url, "/meta/contracts")
    api, realtime = metadata.get("apiContract"), metadata.get("realtimeSchemaVersion")
    if code != 200 or api != "1.0.0" or type(realtime) is not int or realtime != 1:
        raise Failure("INCOMPATIBLE", "The selected frontend did not expose API 1.0.0 and Realtime schema 1.",
                      "Select a Ghost Lap runtime that matches this checkout's browser contracts.")
    guest_code, _ = read_http(url, "/auth/guest/me")
    library_code, _ = read_http(url, "/api/ghostlap/solo/originals")
    if (guest_code, library_code) != (401, 401):
        raise Failure("NOT_READY", "The guest or solo recorder route did not present its authentication gate.",
                      "Check the runtime's proxy routes and solo recorder connection.")
    return {"apiContract": api, "realtimeSchemaVersion": realtime, "unauthenticatedGuest": guest_code,
            "unauthenticatedSolo": library_code}, metadata


def browser_verify(url, history):
    if not shutil.which("node"):
        raise Failure("MISSING_PREREQUISITE", "Browser verification requires Node and the existing Playwright test tooling.",
                      "Follow the repository's E2E setup on an authorized machine.", ["node", "playwright"])
    process = run(["node", str(VERIFIER), url, "--allow-test-guest", "history" if history else "smoke"], timeout=230)
    try:
        result = json.loads(process.stdout) if process else {}
    except ValueError:
        result = {}
    if not isinstance(result, dict):
        result = {}
    if not process or process.returncode or result.get("ok") is not True:
        if result.get("step") == "browser":
            raise Failure("MISSING_PREREQUISITE", "Playwright or a compatible browser could not be loaded.",
                          "Point MARROW_PLAYWRIGHT_MODULE at an installed package and use a supported installed browser.",
                          ["playwright/browser"])
        error = Failure("VERIFICATION_FAILED", "The isolated Ghost Lap browser gate failed.",
                        "Review verification.step and fix the selected runtime or its browser tooling before opening.")
        error.verification = result
        raise error
    return result


def memory_bytes():
    if sys.platform == "darwin":
        value = output(["sysctl", "-n", "hw.memsize"])
        return int(value) if value and value.isdigit() else None
    if sys.platform.startswith("linux"):
        info = Path("/proc/meminfo")
        match = re.search(r"^MemTotal:\s+(\d+) kB", info.read_text(), re.MULTILINE) if info.exists() else None
        return int(match[1]) * 1024 if match else None
    if sys.platform == "win32":
        import ctypes
        amount = ctypes.c_ulonglong()
        if ctypes.windll.kernel32.GetPhysicallyInstalledSystemMemory(ctypes.byref(amount)):
            return amount.value * 1024
    return None


def browser_support():
    if sys.platform == "darwin":
        return shutil.which("open")
    if sys.platform == "win32":
        return "os.startfile"
    if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        return shutil.which("xdg-open")
    return None


def open_browser(url):
    method = browser_support()
    if method is None:
        return "no_graphical_browser"
    if os.name == "nt":
        try:
            os.startfile(url)
            return "requested"
        except OSError:
            pass
    else:
        process = run([method, url], timeout=15)
        if process and process.returncode == 0:
            return "requested"
    raise Failure("BROWSER_OPEN_FAILED", "The system browser opener failed.", "Open the verified frontend URL manually.")


def installation_plan():
    desktop = "https://docs.docker.com/desktop/setup/install/"
    if sys.platform == "darwin":
        return {"documentation": [desktop + "mac-install/"],
                "manualActions": ["Install or start Docker Desktop for this Mac architecture and finish its setup."]}
    if sys.platform == "win32":
        return {"documentation": [desktop + "windows-install/"],
                "manualActions": ["Install or start Docker Desktop with Linux containers. Enable the supported virtualization backend, approve elevation and reboot if requested."]}
    return {"documentation": ["https://docs.docker.com/engine/install/", "https://docs.docker.com/compose/install/linux/"],
            "manualActions": ["Install and start Docker Engine plus the Compose plugin for this distribution. Obtain authorized access to the local daemon."]}


class Runtime:
    def __init__(self, args, result):
        self.args = args
        self.data = result["data"]
        self.result = result
        self.docker = Docker()
        self.revision = output(["git", "rev-parse", "HEAD"])
        self.config = configuration_id(self.revision) if self.revision else None
        self.state = state_location()
        self.owner_path = self.state / "owned.json"
        self.state_port = args.port or PORT
        self.url = args.url

    def discovery(self):
        docker = self.docker
        machine = {"os": platform.system(), "architecture": platform.machine(), "memoryBytes": memory_bytes(),
                   "storageFreeBytes": shutil.disk_usage(ROOT).free,
                   "stateStorageFreeBytes": self.state_free_bytes(), "minimumFreshStorageBytes": MIN_FREE,
                   "tools": {"git": bool(self.revision), "dockerCli": docker.cli, "localDockerDaemon": bool(docker.engine),
                             "dockerArchitecture": docker.arch, "dockerContext": docker.context if docker.local else None,
                             "composeVersion": docker.compose, "composeSupported": docker.compose_supported,
                             "node": bool(shutil.which("node")), "npm": bool(shutil.which("npm")),
                             "browserOpening": bool(browser_support())},
                   "source": str(ROOT), "revision": self.revision, "configuration": self.config}
        self.data.update(machine=machine, freshPort={"port": self.state_port, "available": port_available(self.state_port)},
                         stateDirectory=str(self.state), installation=installation_plan())
        candidates = []
        if docker.engine:
            for project, services in sorted(docker.projects().items()):
                kind = ("ownership_unverified" if project == PROJECT else
                        "candidate_requires_authorization" if CORE <= services else "unrelated")
                candidates.append({"project": project, "classification": kind, "services": sorted(services)})
        self.data["candidates"] = candidates
        self.data["supportedPaths"] = {
            "borrowed": bool(docker.engine and any(row["classification"] == "candidate_requires_authorization" for row in candidates)),
            "fresh": bool(self.revision and docker.engine and docker.os == "linux" and docker.compose_supported
                          and min(machine["storageFreeBytes"], machine["stateStorageFreeBytes"]) >= MIN_FREE)
        }

    def prerequisites(self):
        docker = self.docker
        missing = []
        if not self.revision:
            missing.append("git checkout")
        if not docker.cli:
            missing.append("Docker CLI")
        elif not docker.engine or docker.os != "linux":
            missing.append("local Linux Docker daemon")
        if self.args.path == "fresh" and not docker.compose_supported:
            missing.append("Docker Compose >= 2.24")
        if missing:
            raise Failure("MISSING_PREREQUISITE", "Required local tools or the Docker daemon are unavailable.",
                          "Complete the platform installation actions, then rerun preflight.", missing)

    def state_free_bytes(self):
        existing = self.state
        while not existing.exists():
            existing = existing.parent
        return shutil.disk_usage(existing).free

    def borrowed_containers(self):
        args = self.args
        if not args.allow_borrow or not args.project or not self.url:
            raise Failure("AUTHORIZATION_REQUIRED", "Borrowing requires the project, URL and explicit borrowing authorization.",
                          "Supply --project, --url and --allow-borrow for a known existing Ghost Lap runtime.")
        if args.project == PROJECT:
            raise Failure("OWNERSHIP_REFUSED", "The reserved toolkit project cannot be selected as borrowed.",
                          "Inspect it through --path fresh.")
        rows = self.docker.containers(args.project)
        self.data["project"] = args.project
        self.data["frontendUrl"] = self.url
        self.data["containers"] = reportable_containers(rows)
        if not rows:
            self.result["ownership"] = "missing"
            raise Failure("NOT_READY", "The selected Compose project was not found.", "Run discover and select the authorized project.")
        by_name = {row["service"]: row for row in rows}
        if (not CORE <= by_name.keys() or any(row["owner"] for row in rows)
                or ["dotnet", "Hosts.Api.dll"] != by_name["api"]["entrypoint"]
                or ["dotnet", "Hosts.Realtime.dll"] != by_name["realtime"]["entrypoint"]):
            self.result["ownership"] = "unrelated"
            raise Failure("OWNERSHIP_REFUSED", "The selected project's services do not identify the existing Sands Ghost Lap stack.",
                          "Select the authorized Ghost Lap Compose project.")
        if any(sum(row["service"] == service for row in rows) != 1 for service in CORE):
            raise Failure("INCOMPATIBLE", "Expected exactly one container for each required service.",
                          "Select a compatible stack with one Realtime authority.")
        return rows, by_name

    def borrowed_status(self):
        rows, by_name = self.borrowed_containers()
        self.result["ownership"] = "borrowed"
        self.data["migration"] = migration_status(by_name["migrate"])
        if self.data["migration"] != "complete":
            raise Failure("NOT_READY", "The borrowed migration job has no successful completion evidence.",
                          "Have the runtime owner resolve the migration status.")
        assert_health(by_name, CORE - {"migrate"})
        front = verify_frontend(self.url)
        routes, frontend_contract = verify_routes(self.url)
        checks = {}
        revisions = {}
        for host in ("api", "realtime"):
            row = by_name[host]
            port = published_port(row, "8080/tcp")
            if not port:
                raise Failure("INCOMPATIBLE", "The selected project's backend lacks an unambiguous loopback-only port.",
                              "Select a runtime with the existing Ghost Lap local deployment topology.")
            backend_url = f"http://127.0.0.1:{port}/"
            code, health = json_http(backend_url, "/health/ready")
            dependencies = {item.get("name"): item.get("status") for item in health.get("checks", []) if isinstance(item, dict)}
            if (code != 200 or health.get("status") != "Healthy" or health.get("service") != f"hosts-{host}"
                    or any(dependencies.get(name) != "Healthy" for name in ("postgres", "redis"))):
                raise Failure("NOT_READY", "A backend readiness endpoint did not confirm its service and dependencies.",
                              "Check API and Realtime /health/ready on the authorized stack.")
            checks[host] = {"status": code, "port": port, "dependencies": {"postgres": "Healthy", "redis": "Healthy"}}
            revisions[host] = self.docker.revision(row["imageId"])
            if host == "api" and json_http(backend_url, "/meta/contracts") != (200, frontend_contract):
                raise Failure("INCOMPATIBLE", "Frontend and direct API contract metadata disagree.", "Check the frontend proxy target.")
        self.data["readiness"] = {"frontend": front, "routing": routes, "backends": checks}
        self.data["provenance"] = {"classification": "matching_revision_labels" if set(revisions.values()) == {self.revision}
                                   else "exact_revision_unverified", "imageRevisions": revisions}
        return rows

    def assert_clean_build_context(self):
        tracked = run(["git", "diff", "--quiet", "HEAD", "--", "src", "scripts/db", "web", "global.json", ".dockerignore"])
        extra = output(["git", "ls-files", "--others", "--exclude-standard", "--", "src", "scripts/db", "web"])
        allowed = {file.relative_to(ROOT).as_posix() for file in CONFIG_FILES}
        if (not tracked or tracked.returncode or extra is None or set(extra.splitlines()) - allowed):
            raise Failure("INCOMPATIBLE", "The owned build requires the checkout's Git revision and the Stage 02 deployment files.",
                          "Use the original checkout with a clean application build context.")

    def ownership(self):
        owner = read_state(self.owner_path)
        rows = self.docker.containers(PROJECT, reserved=True)
        storage = self.docker.owned_storage()
        check_ownership(owner, rows, storage, self.docker.engine, self.revision, self.config)
        self.result["ownership"] = "toolkit-owned" if owner else "missing"
        self.data.update(project=PROJECT, containers=reportable_containers(rows),
                         migration=migration_status(next((row for row in rows if row["service"] == "migrate"), None)),
                         storage=[{"kind": item["kind"], "name": item["name"]} for item in storage])
        if owner:
            self.data["checkpoint"] = owner["checkpoint"]
            if self.args.port and self.args.port != owner["port"]:
                raise Failure("INVALID_ARGUMENT", "The instance already has a pinned port.",
                              "Use the recorded port or omit --port.")
            self.state_port = owner["port"]
            self.url = f"http://localhost:{self.state_port}/"
            self.data["frontendUrl"] = self.url
        return owner, rows

    @staticmethod
    def needs_build(rows):
        return not {"api", "realtime", "gateway"} <= {row["service"] for row in rows}

    def owned_capacity(self, rows, *, need_space=True):
        gateway = next((row for row in rows if row["service"] == "gateway"), None)
        claimed = bool(gateway and gateway["state"] == "running" and published_port(gateway, "8080/tcp") == self.state_port)
        available = not claimed and port_available(self.state_port)
        self.data["freshPort"] = {"port": self.state_port, "available": available, "claimedBySelectedRuntime": claimed}
        if not (claimed or available):
            raise Failure("PORT_OCCUPIED", "The selected loopback port is occupied.",
                          "Choose an unused --port before initial allocation, or restore the existing instance's pinned port.")
        if need_space and min(shutil.disk_usage(ROOT).free, self.state_free_bytes()) < MIN_FREE:
            raise Failure("INSUFFICIENT_STORAGE", "Fresh builds require at least 12 GiB free on the source and state filesystems.",
                          "Use a suitable machine or restore available space without touching unrelated runtime resources.")

    def owned_status(self, rows):
        by_name = {row["service"]: row for row in rows}
        assert_health(by_name, OWNED_SERVICES - {"migrate"})
        if self.data["migration"] != "complete":
            raise Failure("NOT_READY", "Owned migration completion is missing.", "Resume the owned launch.")
        if published_port(by_name["gateway"], "8080/tcp") != self.state_port:
            raise Failure("INCOMPATIBLE", "The gateway does not publish the pinned loopback port.", "Restore the owned gateway configuration.")
        front = verify_frontend(self.url)
        if front["entry"] != "production":
            raise Failure("INCOMPATIBLE", "The owned gateway did not serve a production entry.", "Restore the owned gateway configuration.")
        routes, _ = verify_routes(self.url)
        self.data["readiness"] = {"frontend": front, "routing": routes,
                                  "backends": {"api": "dependency_healthcheck", "realtime": "dependency_healthcheck"}}
        self.data["provenance"] = {"classification": "owned_configuration_labels",
                                   "imageRevisions": {}}

    def owned_command(self, owner, options, timeout=120):
        current, _ = self.ownership()
        if current is None or current["runtimeId"] != owner["runtimeId"]:
            raise Failure("OWNERSHIP_REFUSED", "The owned runtime identity changed.", "Inspect status and restore the original state.")
        self.docker.compose_run(current, options, timeout)

    def advance(self, owner, step):
        owner["checkpoint"] = step
        write_state(self.owner_path, owner)
        self.data["checkpoint"] = step

    def wait_migrator(self):
        end = time.monotonic() + 180
        while time.monotonic() < end:
            _, rows = self.ownership()
            row = next((item for item in rows if item["service"] == "migrate"), None)
            if row and row["state"] == "exited":
                if row["exitCode"] == 0:
                    return
                break
            time.sleep(2)
        raise Failure("PROVISION_FAILED", "The owned migrator failed or timed out.",
                      "Inspect the owned migrator and retry launch using the same credentials and state.")

    def start_owned(self, owner, rows):
        self.assert_clean_build_context()
        if owner is None:
            owner = new_owner(self.revision, self.config, self.docker.engine, self.state_port)
            write_state(self.owner_path, owner)
        self.owned_command(owner, ["config", "--quiet"])
        self.advance(owner, "data_services")
        self.owned_command(owner, ["up", "-d", "--no-deps", "--no-recreate", "--wait", "--wait-timeout", "115", "postgres", "redis"], 180)
        # A successful one-shot container is a durable checkpoint. Compose up on a completed
        # job can start it again, so only invoke that service if it has no verified completion.
        self.advance(owner, "migration")
        _, current = self.ownership()
        migrate = next((row for row in current if row["service"] == "migrate"), None)
        if migration_status(migrate) != "complete":
            if not migrate or migrate["state"] != "running":
                self.owned_command(owner, ["up", "-d", "--no-deps", "--no-recreate", "migrate"])
            self.wait_migrator()
        names = {row["service"] for row in rows}
        self.advance(owner, "backend_services")
        build = ["--no-build"] if {"api", "realtime"} <= names else ["--build"]
        self.owned_command(owner, ["up", "-d", "--no-deps", "--no-recreate", "--wait", "--wait-timeout", "115", *build, "api", "realtime"], 1200)
        self.advance(owner, "gateway")
        build = ["--no-build"] if "gateway" in names else ["--build"]
        self.owned_command(owner, ["up", "-d", "--no-deps", "--no-recreate", "--wait", "--wait-timeout", "75", *build, "gateway"], 900)
        self.advance(owner, "ready")
        return self.ownership()

    def manifest_path(self):
        key = self.docker.engine + "|" + self.data["project"] + "|" + self.url
        return self.state / (hashlib.sha256(key.encode()).hexdigest()[:24] + ".json")

    def bind_readiness(self, rows):
        return {"containerInstances": {row["service"]: [row["id"], row["startedAt"]]
                                       for row in rows if row["service"] in OWNED_SERVICES},
                "frontendFingerprint": self.data["readiness"]["frontend"]["fingerprint"]}

    def persist_manifest(self, owner, state, evidence=None):
        path = self.manifest_path()
        previous = read_state(path) if evidence is None else None
        manifest = {
            "schemaVersion": 1, "runtimeId": owner["runtimeId"] if owner else "borrowed-" + path.stem,
            "ownership": self.result["ownership"], "selectedPath": self.args.path,
            "source": str(ROOT), "expectedRevision": self.revision, "expectedConfiguration": self.config,
            "provenance": self.data.get("provenance", {"classification": "owned_configuration_labels", "imageRevisions": {}}),
            "composeProject": self.data["project"], "containers": self.data["containers"],
            "frontendUrl": self.url, "loopbackPort": urlsplit(self.url).port, "lifecycleState": state,
            "lastSuccessfulReadiness": evidence or (previous or {}).get("lastSuccessfulReadiness"),
            "updatedAt": timestamp(), "pendingPrerequisites": [],
            "checkpoint": owner["checkpoint"] if owner else "borrowed-verified",
        }
        write_state(path, manifest)
        self.data["manifest"] = str(path)

    def previous_verification(self, path, rows):
        try:
            manifest = read_state(path) or {}
            evidence = manifest.get("lastSuccessfulReadiness") or {}
            verified_at = evidence.get("verifiedAt")
            if not verified_at or evidence.get("functional", {}).get("ok") is not True:
                return {"status": "unavailable"}
            datetime.fromisoformat(verified_at)
            return {
                "status": "previously_verified",
                "verifiedAt": verified_at,
                "matchesCurrentRuntime": (
                    evidence.get("binding") == self.bind_readiness(rows)
                    and manifest.get("expectedConfiguration") == self.config
                    and manifest.get("ownership") == self.result["ownership"]
                ),
            }
        except (Failure, OSError, ValueError, TypeError, AttributeError):
            return {"status": "unreadable"}

    def observe(self, rows, owner):
        self.result["code"] = "READY"
        path = self.manifest_path()
        if self.args.prepare_only:
            self.persist_manifest(owner, "ready")
        elif self.args.operation == "status":
            self.data["previousVerification"] = self.previous_verification(path, rows)
        elif self.args.operation == "open":
            manifest = read_state(path)
            evidence = (manifest or {}).get("lastSuccessfulReadiness") or {}
            try:
                recent = 0 <= time.time() - datetime.fromisoformat(evidence["verifiedAt"]).timestamp() <= 900
            except (KeyError, ValueError, TypeError):
                recent = False
            if (not recent or evidence.get("binding") != self.bind_readiness(rows)
                    or manifest.get("lifecycleState") != "verified"
                    or manifest.get("expectedConfiguration") != self.config
                    or manifest.get("ownership") != self.result["ownership"]
                    or evidence.get("functional", {}).get("ok") is not True):
                raise Failure("AUTHORIZATION_REQUIRED", "A current functional verification is required before opening the browser.",
                              "Run verify or launch with --allow-test-guest on this runtime, then retry open.")
            self.data["browser"] = open_browser(self.url)
        elif self.args.operation in ("verify", "launch", "restart") and not self.args.prepare_only:
            if not self.args.allow_test_guest:
                raise Failure("AUTHORIZATION_REQUIRED", "Functional verification creates an isolated application guest.",
                              "Supply --allow-test-guest to authorize the narrowly scoped browser smoke test.")
            try:
                self.data["verification"] = browser_verify(self.url, self.args.complete_history)
            except Failure as error:
                self.data["verification"] = getattr(error, "verification", {})
                raise
            binding = self.bind_readiness(rows)
            if owner:
                _, current = self.ownership()
                self.owned_status(current)
            else:
                current = self.borrowed_status()
            if binding != self.bind_readiness(current):
                raise Failure("NOT_READY", "The runtime changed during verification.", "Re-run verify against the current runtime.")
            verified_at = timestamp()
            evidence = {"verifiedAt": verified_at, "binding": binding,
                        "transport": self.data["readiness"], "functional": self.data["verification"]}
            self.persist_manifest(owner, "verified", evidence)
            self.result["code"] = "VERIFIED"
            if self.args.operation in ("launch", "restart") and not self.args.no_open:
                self.data["browser"] = open_browser(self.url)

    def execute(self):
        args = self.args
        if args.operation in ("discover", "preflight", "plan"):
            self.discovery()
            if args.operation == "discover":
                return
        if args.path == "borrowed" and args.operation in ("stop", "restart"):
            self.result["ownership"] = "borrowed" if args.allow_borrow else None
            raise Failure("OWNERSHIP_REFUSED", "Borrowed lifecycle mutation is prohibited.",
                          "Use stop or restart only for a positively identified toolkit-owned runtime.")
        self.prerequisites()
        if args.path is None:
            if args.operation == "preflight":
                return
            raise Failure("INVALID_ARGUMENT", "Select a runtime path.", "Supply --path borrowed or --path fresh.")
        if args.path == "borrowed":
            rows = self.borrowed_status()
            if args.operation == "plan":
                self.data["steps"] = ["inspect", "check-readiness", "verify-isolated-guest", "open-verified-url"]
            if args.operation in ("verify", "launch"):
                if not args.allow_test_guest:
                    raise Failure("AUTHORIZATION_REQUIRED", "The browser gate requires isolated guest authorization.",
                                  "Supply --allow-test-guest for the selected runtime.")
                key = "borrowed-" + self.manifest_path().stem
                with lifecycle_lock(self.state, key):
                    self.observe(rows, None)
            elif args.operation in ("status", "open"):
                self.observe(rows, None)
            return

        owner, rows = self.ownership()
        if args.operation in ("preflight", "plan"):
            self.owned_capacity(rows, need_space=self.needs_build(rows))
            self.data["steps"] = ["allocate", "data_services", "migration", "backend_services", "gateway", "verify", "open"]
            self.data["provisioningAuthorized"] = args.allow_provision
            return
        if args.operation in ("status", "verify", "open"):
            if owner is None:
                raise Failure("NOT_READY", "No toolkit-owned instance is allocated.", "Run a fresh plan.")
            self.owned_status(rows)
            if args.operation == "verify":
                with lifecycle_lock(self.state, "owned"):
                    _, rows = self.ownership()
                    self.owned_status(rows)
                    self.observe(rows, owner)
            else:
                self.observe(rows, owner)
            return
        if not args.allow_provision:
            raise Failure("AUTHORIZATION_REQUIRED", "Owned lifecycle operations require explicit provisioning authorization.",
                          "After reviewing plan, use --allow-provision on a suitable machine.")
        if args.operation != "stop" and not args.prepare_only and not args.allow_test_guest:
            raise Failure("AUTHORIZATION_REQUIRED", "Launch and restart require isolated guest authorization.",
                          "Supply --allow-test-guest, or use fresh launch --prepare-only for a running service without browser acceptance.")
        with lifecycle_lock(self.state, "owned"):
            owner, rows = self.ownership()
            if args.operation in ("stop", "restart"):
                if owner is None or not rows:
                    raise Failure("OWNERSHIP_REFUSED", "There is no identified owned runtime to stop or restart.", "Run owned status.")
                if args.operation == "restart":
                    self.owned_capacity(rows, need_space=self.needs_build(rows))
                self.owned_command(owner, ["stop", "--timeout", "10"], 90)
                self.advance(owner, "stopped")
                owner, rows = self.ownership()
                self.persist_manifest(owner, "stopped")
                if args.operation == "stop":
                    self.result["code"] = "STOPPED"
                    return
            self.owned_capacity(rows, need_space=self.needs_build(rows))
            owner, rows = self.start_owned(owner, rows)
            self.owned_status(rows)
            self.observe(rows, owner)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    operation = argv[0] if argv and argv[0] in OPERATIONS else "unknown"
    result = {"schemaVersion": 1, "operation": operation, "ok": False, "code": "STATE_ERROR",
              "ownership": None, "path": None, "data": {}, "missingPrerequisites": [], "error": None, "recovery": None}
    parser = Parser(allow_abbrev=False, description="Discover, inspect and launch Ghost Lap on the local machine.")
    parser.add_argument("operation", choices=OPERATIONS)
    parser.add_argument("--path", choices=("borrowed", "fresh"))
    parser.add_argument("--project")
    parser.add_argument("--url", type=local_url)
    parser.add_argument("--port", type=int)
    for flag in ("json", "allow-borrow", "allow-provision", "allow-test-guest", "complete-history", "no-open", "prepare-only"):
        parser.add_argument("--" + flag, action="store_true")
    try:
        args = parser.parse_args(argv)
        result["operation"] = args.operation
        result["path"] = args.path
        if ((args.project and (args.path != "borrowed" or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", args.project)))
                or (args.url and args.path != "borrowed")
                or (args.allow_provision and args.path != "fresh")
                or (args.port is not None and (args.path != "fresh" or not 1024 <= args.port <= 65535))
                or (args.prepare_only and (args.path, args.operation) != ("fresh", "launch"))):
            raise Failure("INVALID_ARGUMENT", "Options do not match the selected path or operation.", "Run with --help.")
        result["code"] = "OK"
        Runtime(args, result).execute()
        result["ok"] = True
    except (OSError, ValueError, TypeError, AttributeError, KeyError, ImportError):
        result.update(code="STATE_ERROR", error={"message": "A local state, metadata or I/O operation failed."},
                      recovery="Check the runtime state directory and Docker availability, then rerun status.")
    except Failure as error:
        if error.code == "INCOMPATIBLE":
            result["ownership"] = "incompatible"
        result.update(code=error.code, error={"message": str(error)}, recovery=error.recovery,
                      missingPrerequisites=error.missing)
    if "--json" in argv:
        print(json.dumps(result, separators=(",", ":")))
    else:
        print(json.dumps(result, indent=2))
    return 0 if result["ok"] else EXIT[result["code"]]


if __name__ == "__main__":
    sys.exit(main())
