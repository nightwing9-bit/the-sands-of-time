"""Focused validation; Docker Compose config rendering is the only real Docker command."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import marrow_local as m

SCHEMA = json.loads(Path(__file__).with_name("runtime-manifest.schema.json").read_text())
REVISION = "a" * 40
CONFIG = "b" * 64


def check_shape(value, schema):
    """Check the keywords used by this small schema, without a third-party test dependency."""
    if "$ref" in schema:
        check_shape(value, SCHEMA["$defs"][schema["$ref"].rsplit("/", 1)[1]])
    if "enum" in schema:
        assert value in schema["enum"]
    if "const" in schema:
        assert value == schema["const"]
    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        mapping = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool, "null": type(None)}
        assert type(value) in [mapping[kind] for kind in types]
    if isinstance(value, dict):
        assert set(schema.get("required", [])) <= value.keys()
        for name, item in value.items():
            if name in schema.get("properties", {}):
                check_shape(item, schema["properties"][name])
            elif schema.get("additionalProperties") is False:
                raise AssertionError(f"Unexpected property: {name}")
            elif isinstance(schema.get("additionalProperties"), dict):
                check_shape(item, schema["additionalProperties"])
    if isinstance(value, list) and "items" in schema:
        for item in value:
            check_shape(item, schema["items"])
    if isinstance(value, str):
        if "pattern" in schema:
            assert re.search(schema["pattern"], value)
        assert len(value) >= schema.get("minLength", 0)
        if schema.get("format") == "date-time":
            assert m.datetime.fromisoformat(value).tzinfo
    if type(value) is int:
        assert schema.get("minimum", value) <= value <= schema.get("maximum", value)


def shape(value, *, result=False):
    check_shape(value, SCHEMA["$defs"]["result"] if result else SCHEMA)


class FakeDocker:
    cli = True
    engine = "fixture-engine"
    os = "linux"
    compose_supported = True

    def __init__(self):
        self.calls = []
        self.rows = {}
        self.fail_migrate = True

    def containers(self, project, *, reserved=False):
        return list(self.rows.values())

    def owned_storage(self):
        return []

    def compose_run(self, owner, args, timeout):
        self.calls.append((owner["runtimeId"], tuple(args)))
        if args[0] == "stop":
            for name, row in self.rows.items():
                if name != "migrate":
                    row["state"] = "exited"
        if args[0] != "up":
            return
        names = [value for value in args if value in m.OWNED_SERVICES]
        for name in names:
            self.rows[name] = {"service": name, "project": m.PROJECT, "name": f"/{m.PROJECT}-{name}-1",
                               "id": name + "-fixture", "imageId": name + "-image", "startedAt": m.timestamp(),
                               "state": "exited" if name == "migrate" else "running",
                               "health": None if name == "migrate" else "healthy",
                               "exitCode": int(name == "migrate" and self.fail_migrate),
                               "owner": owner["runtimeId"], "configuration": owner["configuration"]}


class BootstrapTest(unittest.TestCase):
    def failure(self, code, callback, *args, **kwargs):
        with self.assertRaises(m.Failure) as failure:
            callback(*args, **kwargs)
        self.assertEqual(failure.exception.code, code)

    def cli(self, code, *args):
        buffer = StringIO()
        with redirect_stdout(buffer):
            actual = m.main([*args, "--json"])
        result = json.loads(buffer.getvalue())
        shape(result, result=True)
        self.assertEqual(actual, m.EXIT[code])
        self.assertEqual(result["code"], code)
        self.assertFalse(result["ok"])
        return result

    def runtime(self, directory):
        instance = m.Runtime.__new__(m.Runtime)
        instance.args = SimpleNamespace(port=None, path="fresh", operation="launch")
        instance.data = {}
        instance.result = {}
        instance.state = directory
        instance.owner_path = directory / "owned.json"
        instance.state_port = m.PORT
        instance.revision = REVISION
        instance.config = CONFIG
        instance.docker = FakeDocker()
        return instance

    def test_url_and_contract_refusals(self):
        for url in ("https://localhost:5174/", "http://localhost:5174/?test=1", "http://localhost.example:5174/",
                    "http://localhost@127.0.0.1:5174/", "http://localhost:65536/"):
            with self.subTest(url=url):
                self.cli("INVALID_ARGUMENT", "status", "--path", "borrowed", "--url", url)
        with patch.object(m, "json_http", return_value=(200, {"apiContract": "999", "realtimeSchemaVersion": 1})):
            self.failure("INCOMPATIBLE", m.verify_routes, "http://localhost:5174/")
        with patch.object(m, "read_http", return_value=(404, b"")), patch.object(m.socket, "create_connection", side_effect=OSError):
            self.failure("NOT_READY", m.verify_frontend, "http://localhost:5174/")
        self.failure("NOT_READY", m.assert_health, {"api": {"state": "running", "health": "unhealthy"}}, {"api"})

    def test_missing_dependency(self):
        with patch.object(m, "Docker", return_value=SimpleNamespace(cli=False, engine=None, compose_supported=False)):
            result = self.cli("MISSING_PREREQUISITE", "status", "--path", "fresh")
        self.assertIn("Docker CLI", result["missingPrerequisites"])

    def test_borrowed_lifecycle_refuses_before_query_or_mutation(self):
        docker = FakeDocker()
        with patch.object(m, "Docker", return_value=docker), patch.object(m.Runtime, "borrowed_status") as inspect:
            for operation in ("stop", "restart"):
                self.cli("OWNERSHIP_REFUSED", operation, "--path", "borrowed", "--allow-borrow",
                         "--project", "sands-of-time", "--url", "http://localhost:5174/")
            inspect.assert_not_called()
        self.assertEqual(docker.calls, [])

    def test_unrelated_and_unowned_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            instance = self.runtime(Path(tmp))
            instance.args = SimpleNamespace(allow_borrow=True, project="unrelated-project")
            instance.url = "http://localhost:5174/"
            with patch.object(instance.docker, "containers", return_value=[{
                "service": "postgres", "id": "fixture", "imageId": "fixture", "state": "running",
                "health": "healthy", "startedAt": "", "exitCode": 0,
            }]):
                self.failure("OWNERSHIP_REFUSED", instance.borrowed_status)
                self.assertEqual(instance.result["ownership"], "unrelated")
        self.failure("OWNERSHIP_REFUSED", m.check_ownership, None, [], [{"name": m.PROJECT + "_default"}],
                     "fixture-engine", REVISION, CONFIG)

    def test_occupied_port_storage_and_concurrent_lock(self):
        with tempfile.TemporaryDirectory() as tmp, socket.socket() as listener:
            directory = Path(tmp)
            instance = self.runtime(directory)
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
            listener.listen()
            instance.state_port = port
            self.failure("PORT_OCCUPIED", instance.owned_capacity, [])
            with patch.object(m, "port_available", return_value=True), patch.object(m.shutil, "disk_usage", return_value=SimpleNamespace(free=1)):
                self.failure("INSUFFICIENT_STORAGE", instance.owned_capacity, [])
            with m.lifecycle_lock(directory, "owned"):
                with self.assertRaises(m.Failure) as busy, m.lifecycle_lock(directory, "owned"):
                    self.fail("second lock acquisition succeeded")
                self.assertEqual(busy.exception.code, "BUSY")
            with m.lifecycle_lock(directory, "owned"):
                pass

    def test_checkpoint_resume_preserves_credentials_and_skips_completed_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            instance = self.runtime(Path(tmp))
            with patch.object(instance, "assert_clean_build_context"):
                self.failure("PROVISION_FAILED", instance.start_owned, None, [])
                first = m.read_state(instance.owner_path)
                self.assertEqual(first["checkpoint"], "migration")
                self.assertEqual(set(first["secrets"]), set(m.SECRET_KEYS))
                self.assertEqual(len(set(first["secrets"].values())), len(m.SECRET_KEYS))
                self.assertTrue(all(re.fullmatch("[a-f0-9]{64}", value) for value in first["secrets"].values()))
                if os.name != "nt":
                    self.assertEqual(instance.owner_path.stat().st_mode & 0o777, 0o600)
                instance.docker.fail_migrate = False
                resumed, rows = instance.start_owned(first, instance.docker.containers(m.PROJECT))
                self.assertEqual(resumed["checkpoint"], "ready")
                self.assertEqual(resumed["secrets"], first["secrets"])
                self.assertEqual(resumed["runtimeId"], first["runtimeId"])
                first_call_count = len(instance.docker.calls)
                instance.start_owned(resumed, rows)
                repeat = instance.docker.calls[first_call_count:]
                self.assertFalse(any("migrate" in argv or "--build" in argv for _, argv in repeat))
                self.assertEqual({runtime_id for runtime_id, _ in instance.docker.calls}, {first["runtimeId"]})
                instance.persist_manifest(resumed, "ready")
                public = m.read_state(instance.manifest_path())
                shape(public)
                self.assertFalse(any(value in json.dumps(public) for value in first["secrets"].values()))
                old_engine = instance.docker.engine
                instance.docker.engine = "unrelated"
                self.failure("OWNERSHIP_REFUSED", instance.ownership)
                instance.docker.engine = old_engine
                instance.docker.rows["api"]["owner"] = "foreign"
                self.failure("OWNERSHIP_REFUSED", instance.ownership)

    def test_owned_stop_and_restart_keep_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            instance = self.runtime(Path(tmp))
            instance.docker.fail_migrate = False
            instance.args = SimpleNamespace(port=None, path="fresh", operation="stop",
                                            allow_provision=True, allow_test_guest=True, prepare_only=False)
            with patch.object(instance, "assert_clean_build_context"), patch.object(instance, "owned_capacity"), \
                    patch.object(instance, "owned_status"), patch.object(instance, "observe"):
                owner, _ = instance.start_owned(None, [])
                previous = len(instance.docker.calls)
                instance.execute()
                self.assertEqual(instance.result["code"], "STOPPED")
                self.assertEqual(instance.docker.calls[previous:], [(owner["runtimeId"], ("stop", "--timeout", "10"))])
                self.assertEqual(m.read_state(instance.manifest_path())["lifecycleState"], "stopped")
                instance.args.operation = "restart"
                previous = len(instance.docker.calls)
                instance.execute()
                subsequent = instance.docker.calls[previous:]
                self.assertEqual(subsequent[0][1], ("stop", "--timeout", "10"))
                self.assertFalse(any("migrate" in argv or "down" in argv for _, argv in subsequent))
                self.assertEqual(m.read_state(instance.owner_path)["secrets"], owner["secrets"])
                self.assertEqual(m.read_state(instance.owner_path)["checkpoint"], "ready")

    @unittest.skipUnless(shutil.which("docker"), "Docker CLI unavailable")
    def test_compose_render_with_synthetic_values(self):
        fixture = m.new_owner(REVISION, CONFIG, "fixture-engine", 5280)
        fixture["secrets"] = {key: "synthetic" + str(index) * 32 for index, key in enumerate(m.SECRET_KEYS)}
        cli = ["docker", "compose", "--project-directory", str(m.COMPOSE.parent), "-p", m.PROJECT, "-f", str(m.COMPOSE)]
        rendered = subprocess.run(cli + ["config", "--format", "json"], env=m.owner_env(fixture), capture_output=True, text=True, timeout=25)
        self.assertEqual(rendered.returncode, 0, "Compose config could not be rendered")
        model = json.loads(rendered.stdout)
        services = model["services"]
        self.assertEqual(set(services), m.OWNED_SERVICES)
        self.assertEqual(set(model["volumes"]), m.VOLUMES)
        self.assertEqual(set(model["networks"]), {"default"})
        for item in [*services.values(), *model["networks"].values(), *model["volumes"].values()]:
            self.assertEqual(item["labels"][m.OWNER_LABEL], fixture["runtimeId"])
            self.assertEqual(item["labels"][m.CONFIG_LABEL], CONFIG)
        for name, service in services.items():
            if name != "gateway":
                self.assertNotIn("ports", service)
            if "build" in service:
                build = service["build"]
                self.assertTrue((Path(build["context"]) / build["dockerfile"]).is_file())
        self.assertEqual(services["gateway"]["ports"][0]["host_ip"], "127.0.0.1")
        self.assertEqual(services["gateway"]["ports"][0]["published"], "5280")
        self.assertEqual(services["realtime"]["deploy"]["replicas"], 1)
        for host in ("api", "realtime"):
            self.assertEqual(services[host]["depends_on"]["migrate"]["condition"], "service_completed_successfully")
            self.assertEqual(services[host]["environment"]["Identity__AllowedOrigins__0"], "http://localhost:5280")
        self.assertEqual(services["gateway"]["depends_on"]["realtime"]["condition"], "service_healthy")
        self.assertIn(fixture["secrets"]["REALTIME_SOLO_DB_PASSWORD"],
                      services["realtime"]["environment"]["ConnectionStrings__GhostLapSolo"])
        for service in ("migrate", "gateway"):
            for mount in services[service]["volumes"]:
                self.assertTrue(mount["read_only"])
                self.assertTrue(Path(mount["source"]).exists())
        nginx = m.COMPOSE.with_name("nginx.conf").read_text()
        self.assertIn("proxy_set_header Host $http_host;", nginx)
        self.assertIn("proxy_set_header Upgrade $http_upgrade;", nginx)
        self.assertIn("ghostlap|ghostlap-solo", nginx)


if __name__ == "__main__":
    unittest.main()
