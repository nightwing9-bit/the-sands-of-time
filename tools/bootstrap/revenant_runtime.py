"""Prepared Revenant build and owner-controlled IPv4 loopback server."""
import argparse
import hashlib
import hmac
from html.parser import HTMLParser
import http.server
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit

import marrow_local as local

WEB = local.ROOT / "web"
APP = Path("apps/revenant")
INPUTS = (APP, Path("packages/contracts"), Path("packages/timeline-ui"))
QUERY = "/?view=r8&demo=1"
PORT = 5281
LIMIT = 1024 * 1024
ASSET = re.compile(r"assets/[A-Za-z0-9_.-]+\.(?:js|css|woff2|svg|png|webp|jpg|ico)")
RESULT = {"preparedMode": True, "controlTower": True, "scenario": "s-0007", "forkUtc": "09:00",
          "policy": "policy-v8", "netFinancialEffect": "+$1,923,487", "heldQueue": True,
          "liquidityFan": True, "audit": True}


def refuse(code, message, recovery):
    raise local.Failure(code, message, recovery)


def url(value):
    try:
        target = urlsplit(value or "")
        port = target.port
    except ValueError:
        port = None
    if (not port or target.hostname != "127.0.0.1"
            or value != f"http://127.0.0.1:{port}{QUERY}" or port < 1024):
        refuse("INVALID_ARGUMENT", "Invalid prepared Revenant URL.", f"Use http://127.0.0.1:<port>{QUERY}.")
    return value


class Entry(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.assets = set()
        self.feed(html.decode("utf-8"))

    def handle_starttag(self, tag, attrs):
        row = dict(attrs)
        value = row.get("src") if tag == "script" else row.get("href") if tag == "link" else None
        if value:
            name = value.removeprefix("./").removeprefix("/")
            if not ASSET.fullmatch(name):
                raise ValueError("Unexpected entry asset")
            self.assets.add(name)


def digest(content):
    return hashlib.sha256(content).hexdigest()


def manifest(root):
    entry = root / "index.html"
    if not root.is_dir() or root.is_symlink() or entry.is_symlink() or not entry.is_file():
        raise ValueError("Missing static entry")
    assets = root / "assets"
    if not assets.is_dir() or assets.is_symlink():
        raise ValueError("Missing static assets")
    values = {}
    prepared = False
    for file in [entry, *sorted(assets.iterdir())]:
        name = file.relative_to(root).as_posix()
        if (name != "index.html" and not ASSET.fullmatch(name)) or file.is_symlink() or not file.is_file():
            raise ValueError("Unexpected static output")
        if not 0 < file.stat().st_size < LIMIT:
            raise ValueError("Unexpected static output size")
        content = file.read_bytes()
        prepared |= file.suffix == ".js" and b"Demo \xc2\xb7 Prepared Scenario" in content
        values[name] = digest(content)
    links = Entry(entry.read_bytes()).assets
    if (not prepared or not links <= values.keys() or not any(x.endswith(".js") for x in links)
            or not any(x.endswith(".css") for x in links) or not any(x.endswith(".woff2") for x in values)):
        raise ValueError("Incomplete prepared bundle")
    return values


def compatible(root):
    try:
        return manifest(root)
    except (ValueError, OSError):
        return None


def source_files(web):
    for path in (Path("package.json"), Path("package-lock.json"), Path("tsconfig.base.json")):
        yield path, (web / path).read_bytes()
    for base in INPUTS:
        for folder, dirs, files in os.walk(web / base):
            dirs[:] = sorted(set(dirs) - {"node_modules", "dist", "dist-demo", ".git"})
            for name in sorted(files):
                if name.startswith(".") or name.endswith(".tsbuildinfo"):
                    continue
                file = Path(folder) / name
                yield file.relative_to(web), file.read_bytes()


def source_identity(web):
    return digest(json.dumps([(str(path), digest(body)) for path, body in source_files(web)]).encode())


def project_build():
    return Path(os.environ.get("MARROW_REVENANT_BUILD", WEB / APP / "dist-demo"))


def dependencies():
    return Path(os.environ.get("MARROW_REVENANT_NODE_MODULES", WEB / "node_modules")).resolve()


def build_available():
    node = local.output(["node", "-p", "process.versions.node"]) or ""
    version = tuple(map(int, node.split("."))) if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", node) else ()
    deps = dependencies()
    if not version or not (version[0] == 24 or version[:2] >= (22, 18) and version[0] == 22):
        return False
    try:
        lock_file = WEB / "package-lock.json"
        if deps != (WEB / "node_modules").resolve() and (deps.parent / "package-lock.json").read_bytes() != lock_file.read_bytes():
            return False
        lock = json.loads(lock_file.read_text())["packages"]
        for name in ("vite", "typescript", "@vitejs/plugin-react", "react", "react-dom"):
            if json.loads((deps / name / "package.json").read_text())["version"] != lock[f"node_modules/{name}"]["version"]:
                return False
    except (OSError, ValueError, KeyError):
        return False
    return True


def build(base, destination):
    if not build_available():
        refuse("MISSING_PREREQUISITE", "A compatible prepared build or installed pinned web dependencies are required.",
               "Provide web/apps/revenant/dist-demo or prepare the existing locked Revenant workspace dependencies on a suitable machine.")
    with tempfile.TemporaryDirectory(prefix="revenant-build-", dir=base) as scratch:
        deps = dependencies()
        app = WEB / APP
        if deps != (WEB / "node_modules").resolve():
            staging = Path(scratch)
            for path, content in source_files(WEB):
                target = staging / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
            modules = staging / "node_modules"
            modules.mkdir()
            for item in deps.iterdir():
                if not item.name.startswith(".") and item.name != "@sands":
                    (modules / item.name).symlink_to(item.resolve(), target_is_directory=item.is_dir())
            (modules / "@sands").mkdir()
            for package in INPUTS[1:]:
                (modules / "@sands" / package.name).symlink_to(staging / package, target_is_directory=True)
            app = staging / APP
            deps = modules
        # Keep Vite's config bundler and cache inside the private source staging tree.
        env = dict(os.environ, PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD="1")
        commands = (
            ["node", str(deps / "typescript/bin/tsc"), "-p", "tsconfig.json", "--noEmit"],
            ["node", str(deps / "vite/bin/vite.js"), "build", "--mode", "revenant-demo",
             "--configLoader", "runner", "--outDir", str(destination)],
        )
        for argv in commands:
            try:
                result = subprocess.run(argv, cwd=app, env=env, capture_output=True, timeout=120)
            except subprocess.TimeoutExpired:
                refuse("PROVISION_FAILED", "The targeted Revenant build timed out.",
                       "Check local assets and dependency availability, then retry preparation.")
            if result.returncode:
                (base / "revenant-build.log").write_bytes(result.stderr[-8192:] + result.stdout[-8192:])
                refuse("PROVISION_FAILED", "The targeted Revenant build failed.",
                       "Check the locked web dependency tree and run the existing build:demo script.")
        manifest(destination)


def prepare(base):
    with local.lifecycle_lock(base, "revenant-build"):
        source = source_identity(WEB)
        existing = project_build()
        assets = compatible(existing)
        if assets and "MARROW_REVENANT_BUILD" in os.environ:
            # An override must prove its source against the candidate before reuse.
            origin = existing.resolve().parents[2]
            try:
                assets = assets if source_identity(origin) == source else None
            except OSError:
                assets = None
        fingerprint = digest(json.dumps(assets, sort_keys=True).encode()) if assets else source
        destination = base / f"revenant-build-{fingerprint}"
        if compatible(destination):
            return {"id": fingerprint, "origin": "cache", "assets": len(manifest(destination))}
        free = shutil.disk_usage(base).free
        required = 16 * 1024**2 if assets else 256 * 1024**2
        if free < required:
            refuse("INSUFFICIENT_STORAGE", f"Revenant preparation needs {required} free bytes.",
                   "Free storage on the private toolkit state filesystem and retry.")
        with tempfile.TemporaryDirectory(prefix="revenant-output-", dir=base) as temp:
            output = Path(temp) / "build"
            if assets:
                output.mkdir()
                for name in assets:
                    target = output / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(existing / name, target)
                if manifest(output) != assets:
                    refuse("STATE_ERROR", "The prepared build changed while copying.", "Retry preparation.")
            else:
                build(base, output)
            if destination.exists():
                refuse("STATE_ERROR", "The private build cache is incomplete.", "Restore the toolkit build directory and retry.")
            output.rename(destination)
        return {"id": fingerprint, "origin": "existing" if assets else "targeted-build", "assets": len(manifest(destination))}


def discovery(base=None):
    cached = bool(base and compatible(base / ("revenant-build-" + source_identity(WEB))))
    owner = local.read_state(owner_file(base)) if base else None
    owned_url = owner["url"] if owner and identified(owner) else None
    return {"application": "revenant", "platform": sys.platform, "architecture": local.platform.machine(),
            "storageFreeBytes": shutil.disk_usage(WEB).free, "preferredPort": PORT,
            "ownedRuntimeUrl": owned_url, "preferredPortAvailable": local.port_available(PORT),
            "preparedBuild": cached or bool(compatible(project_build())), "lockedDependencies": build_available(),
            "dockerRequired": False, "supportedPaths": {"prepared": True, "borrowed": True}}


def owner_file(base):
    return base / "revenant-server.json"


def proof(key, nonce):
    return hmac.new(bytes.fromhex(key), nonce.encode(), hashlib.sha256).hexdigest()


def identified(owner):
    nonce = secrets.token_hex(16)
    code, body = local.read_http(owner["url"], "/.marrow-identity/" + nonce)
    return code == 200 and hmac.compare_digest(body, proof(owner["key"], nonce).encode())


def stopped_file(base, owner):
    return base / ("revenant-stopped-" + owner["instance"])


def stop(base, owner):
    if not owner or (not identified(owner) and not stopped_file(base, owner).is_file()):
        refuse("OWNERSHIP_REFUSED", "The listener has no matching toolkit ownership proof.",
               "Select a positively identified toolkit-owned Revenant runtime.")
    flag = base / ("revenant-stop-" + owner["instance"])
    acknowledgement = stopped_file(base, owner)
    local.write_state(flag, {"schemaVersion": 1, "stop": owner["instance"]})
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        if acknowledgement.is_file():
            owner_file(base).unlink()
            acknowledgement.unlink()
            flag.unlink(missing_ok=True)
            return
        time.sleep(0.1)
    refuse("NOT_READY", "The owned server did not confirm shutdown.", "Retry the owned stop operation.")


def start(base, build_id):
    build_dir = base / ("revenant-build-" + build_id)
    with local.lifecycle_lock(base, "revenant-server"):
        owner = local.read_state(owner_file(base))
        if owner and identified(owner):
            if owner["build"] != build_id:
                refuse("INCOMPATIBLE", "The owned server is serving a different build.",
                       "Stop the owned server, then prepare and launch the current build.")
            return owner
        # Publish a pending identity before spawning. A resumed launch can reuse an
        # interrupted startup after the server has bound and written its ready file.
        if owner and time.time() - owner.get("startedAt", 0) < 10:
            refuse("BUSY", "The prepared server is still starting.", "Retry readiness shortly.")
        preferred = PORT
        owner = {"schemaVersion": 1, "instance": secrets.token_hex(16), "key": secrets.token_hex(32), "build": build_id,
                 "startedAt": time.time(), "url": f"http://127.0.0.1:{preferred}{QUERY}"}
        local.write_state(owner_file(base), owner)
        argv = [sys.executable, "-B", __file__, "_serve", str(base), owner["instance"]]
        kwargs = {"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
        with (base / "revenant-server.log").open("wb") as log:
            child = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=log, stderr=log, **kwargs)
        for _ in range(75):
            if child.poll() is not None:
                break
            current = local.read_state(owner_file(base))
            if current and current["instance"] == owner["instance"] and current.get("pid") and identified(current):
                threading.Thread(target=child.wait, daemon=True).start()
                return current
            time.sleep(0.1)
        refuse("NOT_READY", f"The prepared server could not serve {build_dir.name}.",
               "Check private revenant-server.log and retry readiness.")


def readiness(base, selection, artifact=None, launch=False):
    owned = selection["path"] == "prepared"
    owner = start(base, artifact["id"]) if launch and owned else local.read_state(owner_file(base)) if owned else None
    if owned and (not owner or not artifact or owner["build"] != artifact["id"] or not identified(owner)):
        refuse("NOT_READY", "No matching owned Revenant server is ready.", "Run ready to resume this prepared launch.")
    target = url(owner["url"] if owned else selection["url"])
    expected = manifest(base / ("revenant-build-" + owner["build"])) if owned else None
    code, html = local.read_http(target, QUERY)
    try:
        links = Entry(html).assets
    except (ValueError, UnicodeError):
        links = set()
    if code != 200 or b"<title>Revenant" not in html or not links:
        refuse("INCOMPATIBLE", "The selected endpoint did not serve a prepared static Revenant entry.",
               "Select the toolkit prepared path or an authorized compatible static build.")
    observed = {"index.html": digest(html)}
    for name in sorted(expected.keys() - {"index.html"} if owned else links):
        status, body = local.read_http(target, "/" + name)
        if status != 200 or not body:
            refuse("NOT_READY", "A required Revenant asset failed to load.", "Restore the prepared build and retry.")
        observed[name] = digest(body)
    if owned and (expected != observed or not links <= observed.keys()):
        refuse("INCOMPATIBLE", "The prepared assets do not match the owned build.", "Restore the prepared build and retry.")
    binding = {"application": "revenant", "ownership": "toolkit-owned" if owned else "borrowed", "url": target,
               "configuration": digest(json.dumps(observed, sort_keys=True).encode())}
    if owned:
        binding.update(instance=owner["instance"], pid=owner["pid"])
    return binding, {"readiness": {"frontend": {"http": code, "assets": len(observed) - 1},
                                   "transport": "prepared-static"}}


def serve(base, instance):
    owner = local.read_state(owner_file(base))
    if owner["instance"] != instance:
        return
    root = base / ("revenant-build-" + owner["build"])
    assets = manifest(root)
    root = root.resolve()
    flag = base / ("revenant-stop-" + instance)

    class Handler(http.server.BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(2)
            super().setup()

        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.headers.get("Host") != f"127.0.0.1:{server.server_port}":
                self.send_error(400)
                return
            path = urlsplit(self.path).path
            challenge = re.fullmatch(r"/\.marrow-identity/([a-f0-9]{32})", path)
            content_type = "text/plain"
            if challenge:
                content = proof(owner["key"], challenge[1]).encode()
            else:
                name = "index.html" if path == "/" else path.removeprefix("/")
                file = root / name
                if name not in assets or file.is_symlink() or not file.resolve().is_relative_to(root):
                    self.send_error(404)
                    return
                content = file.read_bytes()
                if digest(content) != assets[name]:
                    self.send_error(503)
                    return
                content_type = {".html": "text/html", ".js": "text/javascript", ".css": "text/css",
                                ".woff2": "font/woff2", ".svg": "image/svg+xml"}.get(file.suffix, http.server.SimpleHTTPRequestHandler.extensions_map.get(file.suffix, "application/octet-stream"))
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "connect-src 'none'; form-action 'none'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(content)

    class Server(http.server.ThreadingHTTPServer):
        daemon_threads = False
        allow_reuse_address = os.name != "nt"
        allow_reuse_port = False

        def server_bind(self):
            if os.name == "nt":
                import socket
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()

    try:
        server = Server(("127.0.0.1", urlsplit(owner["url"]).port), Handler)
    except OSError:
        server = Server(("127.0.0.1", 0), Handler)
    with server:
        server.timeout = 0.25
        owner.update(pid=os.getpid(), url=f"http://127.0.0.1:{server.server_port}{QUERY}")
        local.write_state(owner_file(base), owner)
        while not flag.exists():
            server.handle_request()
    local.write_state(stopped_file(base, owner), {"schemaVersion": 1, "instance": instance})


def main(argv=None):
    import ghostlap_workflow as workflow

    parser = local.Parser()
    parser.add_argument("operation", choices=("status", "stop", "restart"))
    parser.add_argument("--path", choices=("prepared", "borrowed"), required=True)
    parser.add_argument("--url", type=url)
    parser.add_argument("--allow-owned-lifecycle", action="store_true")
    result = workflow.envelope("unknown")
    try:
        args = parser.parse_args(argv)
        result["operation"] = args.operation
        base = workflow.directory()
        if args.path == "borrowed" and args.operation != "status":
            refuse("OWNERSHIP_REFUSED", "Borrowed Revenant runtimes cannot be stopped or restarted.",
                   "Use the original owner to manage that process.")
        if args.operation == "status":
            owner = local.read_state(owner_file(base))
            live, health = readiness(base, {"path": args.path, "url": args.url}, {"id": owner["build"]} if owner else None)
            result["data"] = {"runtime": live, **health}
        else:
            if not args.allow_owned_lifecycle or args.url:
                refuse("AUTHORIZATION_REQUIRED", "Explicit owned lifecycle authorization is required.",
                       "Use --path prepared --allow-owned-lifecycle.")
            with local.lifecycle_lock(base, "revenant-server"):
                owner = local.read_state(owner_file(base))
                stop(base, owner)
            if args.operation == "restart":
                live, health = readiness(base, {"path": "prepared"}, {"id": owner["build"]}, launch=True)
                result["data"] = {"runtime": live, **health}
        result.update(ok=True, code="OK", path=args.path)
    except local.Failure as error:
        result.update(code=error.code, error={"message": str(error)}, recovery=error.recovery)
    except (ValueError, OSError, KeyError, TypeError):
        result.update(error={"message": "Could not read the Revenant runtime state or build."},
                      recovery="Check the selected path, state and build permissions.")
    print(json.dumps(result))
    return 0 if result["ok"] else local.EXIT[result["code"]]


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "_serve":
        serve(Path(sys.argv[2]), sys.argv[3])
    else:
        sys.exit(main())
