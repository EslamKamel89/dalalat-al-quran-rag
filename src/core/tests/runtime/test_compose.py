import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from uuid import uuid4


class ComposeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.assertIsNotNone(shutil.which("docker"), "Docker with Compose is required")
        self.root = Path(__file__).resolve().parents[4]
        self.env = {
            **os.environ,
            "API_PORT": "0",
            "APP_PR_DEBUG": "false",
            "APP_SHOW_OPENAPI": "true",
            "APP_REDIS_CONNECT_TIMEOUT_SECONDS": "3",
            "APP_REDIS_SOCKET_TIMEOUT_SECONDS": "5",
            "POSTGRES_DB": "runtime_test",
            "POSTGRES_USER": "runtime_test",
            "POSTGRES_PASSWORD": "disposable-runtime-test",
        }
        self.base = [
            "docker", "compose", "--env-file", os.devnull,
            "-p", f"dalalat-test-{uuid4().hex}", "-f", "compose.yaml",
        ]

    def run_docker(self, *command: str, timeout: int = 90) -> str:
        result = subprocess.run(
            command, cwd=self.root, env=self.env, capture_output=True,
            text=True, timeout=timeout,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_configuration_resolves_in_both_environments(self) -> None:
        for environment, override in (
            ("production", []),
            ("development", ["-f", "compose.dev.yaml"]),
        ):
            with self.subTest(environment=environment):
                config = json.loads(
                    self.run_docker(*self.base, *override, "config", "--format", "json")
                )
                self.assertEqual(set(config["services"]), {"api", "postgres", "redis"})
                api = config["services"]["api"]
                self.assertEqual(api["environment"]["APP_ENVIRONMENT"], environment)
                self.assertEqual(
                    {name: dependency["condition"] for name, dependency in api["depends_on"].items()},
                    {"postgres": "service_healthy", "redis": "service_healthy"},
                )
                self.assertEqual(api["ports"][0]["published"], "0")
                if environment == "development":
                    self.assertIn("--reload", api["command"])
                else:
                    self.assertFalse(api.get("volumes"))

    def test_worker_profile(self) -> None:
        for environment, override in (
            ("production", []),
            ("development", ["-f", "compose.dev.yaml"]),
        ):
            with self.subTest(environment=environment):
                config = json.loads(self.run_docker(
                    *self.base, *override, "--profile", "worker", "config", "--format", "json"
                ))
                services = config["services"]
                worker = services["worker"]
                self.assertEqual(worker["profiles"], ["worker"])
                self.assertEqual(worker["command"], [
                    "dramatiq", "src.ingestion.workers.worker:broker",
                    "--processes", "1", "--threads", "1", "--queues", "ingestion",
                ])
                self.assertEqual(worker["stop_grace_period"], "11m0s")
                self.assertEqual(worker["depends_on"], services["api"]["depends_on"])
                self.assertEqual(worker["environment"]["APP_ENVIRONMENT"], environment)
                self.assertFalse(worker.get("ports"))
                if environment == "development":
                    mount, = worker["volumes"]
                    self.assertEqual(mount["target"], "/app/src")
                    self.assertTrue(mount["read_only"])
                else:
                    self.assertFalse(worker.get("volumes"))

    def test_disposable_stack_starts(self) -> None:
        stack = [*self.base, "-f", "compose.test.yaml"]
        config = json.loads(self.run_docker(*stack, "config", "--format", "json"))
        for service in ("api", "postgres", "redis"):
            self.assertFalse(config["services"][service].get("ports"))

        self.run_docker("docker", "info", "--format", "{{.ServerVersion}}")
        self.addCleanup(
            self.run_docker, *stack, "down", "--volumes", "--remove-orphans",
            "--rmi", "local",
        )
        self.run_docker(
            *stack, "up", "--build", "--wait", "--wait-timeout", "120",
            timeout=480,
        )
        response = self.run_docker(
            *stack, "exec", "-T", "api", "python", "-c",
            "from urllib.request import urlopen; "
            "print(urlopen('http://127.0.0.1:8000/health', timeout=5).read().decode())",
        )
        self.assertEqual(json.loads(response), {"status": "ok"})
        extension = self.run_docker(
            *stack, "exec", "-T", "postgres", "psql",
            "-U", self.env["POSTGRES_USER"], "-d", self.env["POSTGRES_DB"], "-Atc",
            "SELECT name FROM pg_available_extensions WHERE name = 'vector'",
        )
        self.assertEqual(extension.strip(), "vector")
        self.assertEqual(
            self.run_docker(*stack, "exec", "-T", "redis", "redis-cli", "ping").strip(),
            "PONG",
        )

        # The API container uses Compose DNS. Verify a cached pool and round-trip
        # a synthetic job ID on an isolated queue without starting a worker.
        self.run_docker(
            *stack, "exec", "-T", "api", "python", "-c",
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
