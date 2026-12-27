"""Focused tests for USB subprocess isolation and cleanup."""

import importlib.util
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from process_env import child_env


def load_services():
    spec = importlib.util.spec_from_file_location("usb_services", HERE / "services.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class EnvironmentTests(unittest.TestCase):
    def test_environment_keeps_tool_config_and_drops_application_secrets(self):
        with patch.dict(
            os.environ,
            {
                "PATH": "sdk-path",
                "JAVA_HOME": "java-home",
                "ANDROID_HOME": "android-home",
                "DOCKER_HOST": "npipe:////./pipe/docker_engine",
                "DATABASE_URL": "secret-db-url",
                "JWT_SECRET_KEY": "secret-jwt",
                "S3_SECRET_ACCESS_KEY": "secret-s3",
                "APP_DB_PASSWORD": "secret-password",
            },
            clear=True,
        ):
            env = child_env()
        self.assertEqual(env["PATH"], "sdk-path")
        self.assertEqual(env["JAVA_HOME"], "java-home")
        self.assertEqual(env["ANDROID_HOME"], "android-home")
        self.assertEqual(env["DOCKER_HOST"], "npipe:////./pipe/docker_engine")
        self.assertFalse(
            {
                "DATABASE_URL",
                "JWT_SECRET_KEY",
                "S3_SECRET_ACCESS_KEY",
                "APP_DB_PASSWORD",
            }
            & env.keys()
        )

    def test_docker_failure_output_is_not_forwarded(self):
        services = load_services()
        result = subprocess.CompletedProcess(
            [], 1, stdout="credential", stderr="credential"
        )
        with (
            patch.object(services.subprocess, "run", return_value=result) as run,
            self.assertRaisesRegex(RuntimeError, "USB container operation failed"),
        ):
            services.docker("ps")
        self.assertNotIn("DATABASE_URL", run.call_args.kwargs["env"])

    def test_cleanup_stops_only_matching_containers_and_reports_failures(self):
        services = load_services()
        calls = []

        def fake_docker(*args, **kwargs):
            calls.append(args)
            if args[0] == "inspect":
                return "session-label" if args[1] == "owned" else "other-label"
            return ""

        messages = []
        with patch.object(services, "docker", side_effect=fake_docker):
            services.stop_containers(
                ["owned", "other"], "session-label", messages.append
            )
        self.assertEqual(calls[-1], ("stop", "-t", "3", "owned"))
        self.assertFalse(messages)

        with patch.object(services, "docker", side_effect=RuntimeError("failed")):
            services.stop_containers(["owned"], "session-label", messages.append)
        self.assertTrue(messages)


if __name__ == "__main__":
    unittest.main()
