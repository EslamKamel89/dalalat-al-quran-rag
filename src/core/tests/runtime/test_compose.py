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
