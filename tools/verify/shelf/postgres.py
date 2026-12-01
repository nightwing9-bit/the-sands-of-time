"""Provision or remove only the explicitly authorized disposable Shelf test container."""
import argparse
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
from pathlib import Path

IMAGE = "postgres:18.6-alpine3.24"
LABEL = "org.marrow.verification.owner"
DATA = "/var/lib/postgresql"
ROOT = Path(__file__).resolve().parents[3]


def docker(*args, stdin=None):
    result = subprocess.run(["docker", *args], input=stdin, text=True, capture_output=True, timeout=90)
    if result.returncode:
        raise RuntimeError(f"Docker {args[0]} failed (exit {result.returncode}).")
    return result.stdout.strip()


def local_context():
    if os.environ.get("DOCKER_HOST") or os.environ.get("DOCKER_CONTEXT"):
        raise ValueError("Use the local Docker context without environment overrides.")
    local = docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    if not local.startswith("unix://"):
        raise ValueError("The Docker endpoint must be a local Unix socket.")


def owned(marker):
    local_context()
    name = marker["name"]
    owner = marker["owner"]
    if not re.fullmatch(r"[0-9a-f]{32}", owner) or name != f"marrow-stage10a-{owner[:12]}":
        raise ValueError("Invalid ownership record.")
    identity = docker("inspect", "--format",
                      '{{.Id}} {{index .Config.Labels "org.marrow.verification.owner"}} {{.Image}}', name)
    if identity != f'{marker["container"]} {owner} {marker["image"]}':
        raise ValueError("Container identity or ownership changed.")


def save(path, data):
    with path.open("x") as destination:
        json.dump(data, destination)


def setup(state, port):
    local_context()
    if state.parent.resolve(strict=True) != state.parent or shutil.disk_usage(state.parent).free < 1024 ** 3:
        raise ValueError("Setup requires a canonical path and one GiB of free filesystem headroom.")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", port))

    image = docker("image", "inspect", "--format", "{{.Id}}", IMAGE)
    state.mkdir(mode=0o700)
    owner, admin, password = (secrets.token_hex(16) for _ in range(3))
    name = f"marrow-stage10a-{owner[:12]}"
    marker = {"owner": owner, "name": name, "image": image, "port": port,
              "host": str(ipaddress.ip_address("127.0.0.1")), "database": "marrow_stage10",
              "username": "stage10_runtime", "password": password}
    env = state / "bootstrap.env"
    env.write_text(f"POSTGRES_USER=stage10_migrator\nPOSTGRES_PASSWORD={admin}\n"
                   "POSTGRES_DB=marrow_stage10\n")
    try:
        marker["container"] = docker("run", "--detach", "--pull", "never", "--name", name,
            "--label", f"{LABEL}={owner}", "--network", "bridge",
            "--publish", f"127.0.0.1:{port}:5432", "--env-file", str(env),
            "--tmpfs", f"{DATA}:rw,size=512m", image)
        save(state / "ownership.json", marker)
    finally:
        env.unlink()

    owned(marker)
    mounts = json.loads(docker("inspect", "--format", "{{json .Mounts}}", name))
    tmpfs = json.loads(docker("inspect", "--format", "{{json .HostConfig.Tmpfs}}", name))
    published = json.loads(docker("inspect", "--format", "{{json .HostConfig.PortBindings}}", name))
    if any(m["Type"] != "tmpfs" for m in mounts) or tmpfs != {DATA: "rw,size=512m"} \
            or published != {"5432/tcp": [{"HostIp": "127.0.0.1", "HostPort": str(port)}]}:
        raise ValueError("Container has unexpected mounts or port publishing.")
    migrations = state / "migrations"
    migrations.mkdir()
    timeline = migrations / "marrow_timeline"
    timeline.mkdir()
    shutil.copyfile(ROOT / "scripts/db/migrations/marrow_timeline/0001_timeline_journal.sql",
                    timeline / "0001_timeline_journal.sql")
    docker("cp", str(migrations), f"{name}:/tmp/migrations")
    docker("cp", str(ROOT / "scripts/db/migrate.sh"), f"{name}:/tmp/migrate.sh")
    command = ("IFS= read -r PGPASSWORD; export PGPASSWORD; "
               "export PGHOST=127.0.0.1 PGDATABASE=marrow_stage10 PGUSER=stage10_migrator; "
               "MIGRATIONS_DIR=/tmp/migrations MIGRATE_CONNECT_ATTEMPTS=15 sh /tmp/migrate.sh && "
               "exec psql -Xq -v ON_ERROR_STOP=1")
    output = docker("exec", "-i", name, "sh", "-c", command, stdin=f"""{admin}
CREATE ROLE stage10_runtime LOGIN PASSWORD '{password}' IN ROLE marrow_timeline_runtime;
CREATE SCHEMA stage10_proof;
CREATE TABLE stage10_proof.ownership (marker text primary key);
INSERT INTO stage10_proof.ownership VALUES ('{owner}');
GRANT USAGE ON SCHEMA stage10_proof TO stage10_runtime;
GRANT SELECT ON stage10_proof.ownership TO stage10_runtime;
""")
    (state / "owners").mkdir()
    save(state / "ready.json", marker)
    print(output)
    print(f"Owned container {name} is ready on 127.0.0.1:{port}.")


def remove(state):
    marker = json.loads((state / "ownership.json").read_text())
    owned(marker)
    try:
        print(docker("exec", marker["name"], "du", "-sk", DATA))
    except RuntimeError:
        print("Owned container data footprint unavailable.")
    docker("rm", "--force", marker["container"])
    for name in ("ready.json", "ownership.json"):
        (state / name).unlink(missing_ok=True)
    print("Owned test container removed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("setup", "remove"))
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--port", type=int)
    parser.add_argument("--approved", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    state = args.state.absolute()
    if args.operation == "setup":
        if not args.approved or not args.port or not 1024 <= args.port <= 65535:
            parser.error("setup requires explicit owner approval and a dedicated port")
        setup(state, args.port)
    else:
        remove(state)


if __name__ == "__main__":
    main()
