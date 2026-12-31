import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from uuid import uuid4

from argon2 import PasswordHasher


class ComposeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.assertIsNotNone(shutil.which("docker"), "Docker with Compose is required")
        self.root = Path(__file__).resolve().parents[4]
        self.env = {
            **os.environ,
            "APP_PR_DEBUG": "false",
            "APP_SHOW_OPENAPI": "true",
            "APP_REDIS_CONNECT_TIMEOUT_SECONDS": "3",
            "APP_REDIS_SOCKET_TIMEOUT_SECONDS": "5",
            "POSTGRES_DB": "runtime_test",
            "POSTGRES_USER": "runtime_test",
            "POSTGRES_PASSWORD": "disposable-runtime-test",
        }
        self.base = [
            "docker",
            "compose",
            "--env-file",
            os.devnull,
            "-p",
            f"dalalat-test-{uuid4().hex}",
            "-f",
            "compose.yaml",
        ]

    def run_docker(self, *command: str, timeout: int = 90) -> str:
        result = subprocess.run(
            command,
            cwd=self.root,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_configuration_resolves_in_both_environments(self) -> None:
        retrieval = {
            "APP_RETRIEVAL_TOP_N_CHUNKS": "4",
            "APP_RETRIEVAL_PER_ARTICLE": "1",
            "APP_RETRIEVAL_TOKEN_BUDGET": "2000",
            "APP_RETRIEVAL_MIN_SIMILARITY": "0.42",
            "APP_RETRIEVAL_CANDIDATE_LIMIT": "12",
        }
        self.env.update(retrieval)
        self.env["DEV_TUNNEL_TOKEN"] = "dev-tunnel-fixture"
        for environment, override in (
            ("production", []),
            ("development", ["-f", "compose.dev.yaml"]),
        ):
            with self.subTest(environment=environment):
                config = json.loads(
                    self.run_docker(*self.base, *override, "config", "--format", "json")
                )
                expected = {"api", "worker", "postgres", "redis"}
                if environment == "development":
                    expected.add("cloudflared")
                    tunnel = config["services"]["cloudflared"]
                    # The connector reaches api:8000 only once the API is healthy.
                    self.assertEqual(
                        tunnel["depends_on"]["api"]["condition"], "service_healthy"
                    )
                    self.assertFalse(tunnel.get("ports"))
                    self.assertFalse(tunnel.get("profiles"))
                    self.assertEqual(tunnel["restart"], "unless-stopped")
                    self.assertEqual(
                        tunnel["environment"], {"TUNNEL_TOKEN": "dev-tunnel-fixture"}
                    )
                self.assertEqual(set(config["services"]), expected)
                api = config["services"]["api"]
                self.assertEqual(api["environment"]["APP_ENVIRONMENT"], environment)
                for key, value in retrieval.items():
                    self.assertEqual(api["environment"][key], value, key)
                self.assertEqual(
                    {
                        name: dependency["condition"]
                        for name, dependency in api["depends_on"].items()
                    },
                    {"postgres": "service_healthy", "redis": "service_healthy"},
                )
                self.assertFalse(api.get("ports"))
                if environment == "development":
                    self.assertIn("--reload", api["command"])
                else:
                    self.assertFalse(api.get("volumes"))

                worker = config["services"]["worker"]
                self.assertFalse(worker.get("profiles"))
                self.assertEqual(
                    worker["command"],
                    [
                        "dramatiq",
                        "src.ingestion.workers.worker:broker",
                        "--processes",
                        "1",
                        "--threads",
                        "1",
                        "--queues",
                        "ingestion",
                    ],
                )
                self.assertEqual(worker["stop_grace_period"], "11m0s")
                self.assertEqual(worker["depends_on"], api["depends_on"])
                self.assertEqual(worker["environment"]["APP_ENVIRONMENT"], environment)
                self.assertFalse(worker.get("ports"))
                if environment == "development":
                    (mount,) = worker["volumes"]
                    self.assertEqual(mount["target"], "/app/src")
                    self.assertTrue(mount["read_only"])
                else:
                    self.assertFalse(worker.get("volumes"))

    def test_production_override(self) -> None:
        # The SSH session supplies the permanent origin for passage citations.
        required = {
            "APP_PUBLIC_ORIGIN": "https://dalalat.rag-ai.org",
            "POSTGRES_PASSWORD": "fixture",
            "ADMIN_EMAIL": "operator@example.com",
            "ADMIN_PASSWORD_HASH": PasswordHasher(memory_cost=1024).hash("fixture"),
            "APP_AUTHORIZATION_SECRET": "management-fixture",
            "APP_OPENAI_API_KEY": "embedding-fixture",
            "TUNNEL_TOKEN": "tunnel-fixture",
        }
        self.env.update(required)
        self.env.pop("APP_PR_DEBUG", None)
        self.env.pop("APP_PR_BIDI", None)
        stack = [*self.base, "-f", "compose.prod.yaml"]
        private = self.run_docker(*stack, "config", "--services").splitlines()
        self.assertEqual(set(private), {"api", "worker", "postgres", "redis"})
        command = [*stack, "--profile", "tunnel", "config"]
        services = json.loads(self.run_docker(*command, "--format", "json"))["services"]
        self.assertEqual(set(services), {*private, "cloudflared"})
        for name, service in services.items():
            self.assertFalse(service.get("ports"), name)
            self.assertEqual(service["restart"], "unless-stopped")
        for name in ("postgres", "redis"):
            self.assertEqual(services[name]["volumes"][0]["source"], f"{name}_data")
        for name in ("api", "worker"):
            self.assertEqual(services[name]["platform"], "linux/amd64")
            self.assertEqual(
                services[name]["environment"]["APP_OPENAI_API_KEY"],
                required["APP_OPENAI_API_KEY"],
            )
        api = services["api"]["environment"]
        self.assertEqual(api["APP_PUBLIC_ORIGIN"], "https://dalalat.rag-ai.org")
        # Compose config may escape $argon2id as $$argon2id for reuse in YAML.
        self.assertEqual(
            api["ADMIN_PASSWORD_HASH"].replace("$$", "$"),
            required["ADMIN_PASSWORD_HASH"],
        )
        self.assertEqual(
            services["cloudflared"]["environment"],
            {"TUNNEL_TOKEN": required["TUNNEL_TOKEN"]},
        )
        # An operator can enable pr() for both processes without exposing IOQS bodies.
        self.env.update(
            APP_PR_DEBUG="true", APP_PR_BIDI="false", APP_IOQS_LOG_PAYLOAD="true"
        )
        debug = json.loads(self.run_docker(*command, "--format", "json"))["services"]
        for name in ("api", "worker"):
            for config, enabled, bidi in (
                (services, "false", "true"),
                (debug, "true", "false"),
            ):
                env = config[name]["environment"]
                self.assertEqual(env["APP_PR_DEBUG"], enabled)
                self.assertEqual(env["APP_PR_BIDI"], bidi)
                self.assertEqual(env["APP_IOQS_LOG_PAYLOAD"], "false")

        # An empty SSH export must fail before Compose creates any containers.
        for key in required:
            with self.subTest(key=key):
                result = subprocess.run(
                    [*command, "--quiet"],
                    cwd=self.root,
                    env={**self.env, key: ""},
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(key, result.stderr)

    def test_disposable_stack_starts(self) -> None:
        self.env.update(
            ADMIN_EMAIL="operator@example.com",
            ADMIN_PASSWORD_HASH=PasswordHasher(memory_cost=1024).hash("fixture"),
            APP_PUBLIC_ORIGIN="https://example.com",
            APP_INGESTION_DASHBOARD_POLL_SECONDS="7",
            APP_OPENAI_API_KEY="",
        )
        stack = [*self.base, "-f", "compose.test.yaml"]
        config = json.loads(self.run_docker(*stack, "config", "--format", "json"))
        for service in ("api", "worker", "postgres", "redis"):
            self.assertFalse(config["services"][service].get("ports"))

        self.run_docker("docker", "info", "--format", "{{.ServerVersion}}")
        self.addCleanup(
            self.run_docker,
            *stack,
            "down",
            "--volumes",
            "--remove-orphans",
            "--rmi",
            "local",
        )
        self.run_docker(
            *stack,
            "up",
            "--build",
            "--wait",
            "--wait-timeout",
            "120",
            timeout=480,
        )
        running = self.run_docker(*stack, "ps", "--status", "running", "--services")
        self.assertIn("worker", running.splitlines())
        response = self.run_docker(
            *stack,
            "exec",
            "-T",
            "api",
            "python",
            "-c",
            "from urllib.request import urlopen; "
            "print(urlopen('http://127.0.0.1:8000/health', timeout=5).read().decode())",
        )
        self.assertEqual(json.loads(response), {"status": "ok"})
        extension = self.run_docker(
            *stack,
            "exec",
            "-T",
            "postgres",
            "psql",
            "-U",
            self.env["POSTGRES_USER"],
            "-d",
            self.env["POSTGRES_DB"],
            "-Atc",
            "SELECT name FROM pg_available_extensions WHERE name = 'vector'",
        )
        self.assertEqual(extension.strip(), "vector")
        self.assertEqual(
            self.run_docker(*stack, "exec", "-T", "redis", "redis-cli", "ping").strip(),
            "PONG",
        )

        # The API container uses Compose DNS. Verify a cached pool and round-trip
        # a synthetic job ID on a queue separate from the running ingestion worker.
        self.run_docker(
            *stack,
            "exec",
            "-T",
            "api",
            "python",
            "-c",
            """
from dramatiq import Message
from src.ingestion.services.dispatch import get_ingestion_broker

broker = get_ingestion_broker()
assert broker is get_ingestion_broker()
pool = broker.client.connection_pool
assert pool is get_ingestion_broker().client.connection_pool
options = pool.connection_kwargs
assert (options["host"], options["port"]) == ("redis", 6379)
assert options["socket_connect_timeout"] == 3
assert options["socket_timeout"] == 5
assert broker.namespace == "dalalat" and broker.client.ping()

# Job 42 crosses the broker boundary with only its identifier.
message = Message(queue_name="test_admission", actor_name="test_article",
                  args=(42,), kwargs={}, options={})
broker.enqueue(message)
consumer = broker.consume(message.queue_name, timeout=1000)
try:
    received = next(consumer)
    assert received.message_id == message.message_id
    assert received.args == (42,) and received.kwargs == {}
    consumer.ack(received)
finally:
    consumer.close()
    broker.client.close()
""",
        )

        # Pause the disposable worker so the dashboard can observe QUEUED before pickup.
        api = [*stack, "exec", "-T", "api", "python"]
        self.run_docker(*api, "-m", "alembic", "upgrade", "head")
        self.run_docker(*api, "-m", "src.core.seeders.system")
        self.run_docker(*stack, "stop", "worker")
        self.assertEqual(
            self.run_docker(
                *stack,
                "ps",
                "-a",
                "--format",
                "{{.ExitCode}}",
                "worker",
            ).strip(),
            "0",
        )

        # Production sets Secure cookies. Forward them explicitly over container loopback.
        login = """
import httpx
client = httpx.Client(base_url="http://127.0.0.1:8000")
# The release image serves the public previews and their local assets before sign-in.
for path in ("/", "/search", "/preview/article", "/static/css/app.css", "/static/js/public.js",
             "/static/images/valley.png", "/static/images/logo.png", "/static/images/lattice.svg",
             "/static/fonts/amiri-arabic-700-normal.woff2"):
    assert client.get(path).raise_for_status().content
assert client.get("/diagnostics/retrieval/history").status_code == 303
client.get("/login").raise_for_status()
token = client.cookies["login_csrf"]
response = client.post("/login", data={
    "email": "operator@example.com", "password": "fixture", "csrf_token": token,
}, headers={"Cookie": "login_csrf=" + token, "Origin": "https://example.com"})
assert response.status_code == 303
client.headers["Cookie"] = "admin_session=" + client.cookies["admin_session"]
client.headers["X-CSRF-Token"] = client.cookies["admin_csrf"]
assert "No saved requests" in client.get("/diagnostics/retrieval/history").raise_for_status().text
jobs = "/diagnostics/ingestion/jobs"
"""
        # An empty local embed_only job needs neither IOQS nor an embedding request.
        job_id = int(
            self.run_docker(
                *api,
                "-c",
                login
                + """
response = client.post("/ingestion/articles", json={"mode": "embed_only"})
assert response.status_code == 202, response.status_code
job_id = response.json()["job_id"]
assert "every 7s" in client.get(f"{jobs}/{job_id}/progress").raise_for_status().text
print(job_id)
""",
            )
        )
        self.run_docker(*stack, "start", "worker")
        self.run_docker(
            *api,
            "-c",
            login
            + f"""
import time
for _ in range(80):
    fragment = client.get(jobs + "/{job_id}/progress").raise_for_status().text
    if "every 7s" not in fragment:
        assert "completed" in fragment.lower()
        break
    time.sleep(0.25)
else:
    raise AssertionError("worker did not finish the queued job")
""",
        )
        saved = self.run_docker(
            *stack,
            "exec",
            "-T",
            "postgres",
            "psql",
            "-U",
            self.env["POSTGRES_USER"],
            "-d",
            self.env["POSTGRES_DB"],
            "-Atc",
            f"SELECT status, attempts, finished_at >= started_at FROM ingestion_jobs WHERE id={job_id}",
        )
        self.assertEqual(saved.strip(), "completed|1|t")
