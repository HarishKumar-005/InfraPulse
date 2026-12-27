"""Short-lived, loopback-only infrastructure for the USB harness."""

import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from urllib.parse import quote

from bundle import ROOT
from process_env import child_env

DB = "infrapulse_usb_test"


def stop_containers(containers, label, status):
    """Stop only containers bearing this session's verified label."""
    for cid in reversed(containers):
        try:
            if (
                docker("inspect", cid, "--format", "{{.Config.Labels.purpose}}")
                == label
            ):
                docker("stop", "-t", "3", cid)
        except (RuntimeError, OSError, subprocess.TimeoutExpired):
            status("Check USB container cleanup for " + label)


def docker(*args, data=None):
    result = subprocess.run(
        ["docker", *args],
        input=data,
        text=True,
        capture_output=True,
        timeout=75,
        check=False,
        env=child_env(),
    )
    if result.returncode:
        raise RuntimeError("USB container operation failed")
    return result.stdout.strip()


def wait_for(fn):
    import psycopg
    from botocore.exceptions import BotoCoreError, ClientError

    for _ in range(70):
        try:
            return fn()
        except (psycopg.OperationalError, BotoCoreError, ClientError, ConnectionError):
            time.sleep(1)
    raise RuntimeError("USB service unavailable")


@contextmanager
def infrastructure(work, status):
    import boto3
    import psycopg
    from botocore.config import Config
    from psycopg import sql

    os.chdir(work)
    if (work / ".env").exists():
        raise RuntimeError("USB directory is not isolated")
    target = work / "backend"
    target.mkdir()
    for folder in ("app", "migrations"):
        shutil.copytree(
            ROOT / "backend" / folder,
            target / folder,
            ignore=shutil.ignore_patterns("__pycache__", ".env*", "*.pyc", "*.pem"),
        )
    shutil.copyfile(ROOT / "backend/alembic.ini", target / "alembic.ini")
    sys.path.insert(0, str(target))
    label = "usb-field-" + secrets.token_hex(6)
    containers = []
    original_env = os.environ.copy()

    def create(name, port, *args):
        cid = docker(
            "run",
            "-d",
            "--rm",
            "--label",
            "purpose=" + label,
            "--name",
            label + "-" + name,
            "-p",
            f"127.0.0.1::{port}",
            *args,
        )
        containers.append(cid)
        binding = docker("port", cid, f"{port}/tcp")
        if (
            not binding.startswith("127.0.0.1:")
            or docker("inspect", cid, "--format", "{{.Config.Labels.purpose}}") != label
        ):
            raise RuntimeError("Unexpected container identity or binding")
        return cid, int(binding.split(":")[1])

    try:
        status("Preparing isolated database")
        admin = secrets.token_hex(32)
        runtime = secrets.token_hex(32)
        db_env = work / "postgres.env"
        db_env.write_text(
            f"POSTGRES_PASSWORD={admin}\nPOSTGRES_DB={DB}\n", encoding="utf-8"
        )
        cid, port = create(
            "db",
            5432,
            "--tmpfs",
            "/var/lib/postgresql/data",
            "--env-file",
            str(db_env),
            "postgis/postgis:17-3.7",
        )
        db_env.unlink(missing_ok=True)

        def connect():
            return psycopg.connect(
                host="127.0.0.1",
                port=port,
                user="postgres",
                password=admin,
                dbname=DB,
                connect_timeout=3,
            )

        with wait_for(connect) as conn:
            db, version = conn.execute(
                "select current_database(), postgis_lib_version()"
            ).fetchone()
            if (
                db != DB
                or not version.startswith("3.7.")
                or docker("port", cid, "5432/tcp") != f"127.0.0.1:{port}"
            ):
                raise RuntimeError("USB target mismatch")
            conn.execute(
                sql.SQL("create role infrapulse_runtime login password {}").format(
                    sql.Literal(runtime)
                )
            )
            conn.execute("grant usage on schema public to infrapulse_runtime")
            conn.execute(
                "alter default privileges in schema public grant select,insert,update,delete on tables to infrapulse_runtime"
            )
            conn.execute(
                "alter default privileges in schema public grant usage,select on sequences to infrapulse_runtime"
            )
        address = f"127.0.0.1:{port}/{DB}"
        os.environ.update(
            APP_ENV="test",
            APP_LOG_LEVEL="ERROR",
            APP_DB_HOST="127.0.0.1",
            APP_DB_PORT=str(port),
            APP_DB_USER="infrapulse_runtime",
            APP_DB_NAME=DB,
            APP_DB_PASSWORD=runtime,
            PYTHONPATH=str(target),
            DATABASE_URL=f"postgresql+psycopg://infrapulse_runtime:{quote(runtime)}@{address}",
            JWT_SECRET_KEY=secrets.token_hex(48),
            CORS_ORIGINS="https://localhost",
            FRONTEND_BASE_URL="https://localhost",
            AUTH_REFRESH_COOKIE_SECURE="true",
            AUTH_REFRESH_COOKIE_SAMESITE="lax",
            AI_INSPECTION_ENABLED="false",
            VISION_ENABLED="false",
            FIELD_CAPTURE=json.dumps(
                {
                    "enabled": True,
                    "google": False,
                    "version": "usb-only",
                    "timeout_ms": 60000,
                }
            ),
        )
        status("Applying migration to verified USB database")
        migration = subprocess.run(
            [
                sys.executable,
                "-m",
                "alembic",
                "-c",
                "backend/alembic.ini",
                "upgrade",
                "head",
            ],
            env={
                **child_env(),
                "APP_ENV": "test",
                "PYTHONPATH": str(target),
                "ALEMBIC_DATABASE_URL": f"postgresql+psycopg://postgres:{admin}@{address}",
            },
            capture_output=True,
            timeout=180,
            check=False,
        )
        if migration.returncode:
            raise RuntimeError("Isolated migration failed")
        with connect() as conn:
            if conn.execute("select version_num from alembic_version").fetchall() != [
                ("b6fc47a92061",)
            ]:
                raise RuntimeError("Unexpected migration")
        status("Starting private temporary object storage")
        store, storage_port = create(
            "storage",
            8333,
            "--tmpfs",
            "/tmp",
            "--tmpfs",
            "/data",
            "--entrypoint",
            "sh",
            "chrislusf/seaweedfs:4.56",
            "-c",
            "until [ -f /tmp/ready ]; do sleep 1; done; exec weed server -s3 -dir=/data -s3.config=/tmp/s3.json",
        )
        access = secrets.token_hex(14)
        secret = secrets.token_hex(32)
        config = {
            "identities": [
                {
                    "name": "usb",
                    "credentials": [{"accessKey": access, "secretKey": secret}],
                    "actions": ["Admin", "Read", "Write", "List", "Tagging"],
                }
            ]
        }
        docker(
            "exec",
            "-i",
            store,
            "sh",
            "-c",
            "cat > /tmp/s3.json && touch /tmp/ready",
            data=json.dumps(config),
        )
        endpoint = f"http://127.0.0.1:{storage_port}"
        bucket = "infrapulse-evidence"
        os.environ.update(
            S3_ENDPOINT_URL=endpoint,
            S3_ACCESS_KEY_ID=access,
            S3_SECRET_ACCESS_KEY=secret,
            S3_BUCKET=bucket,
        )
        client = boto3.client(
            "s3",
            endpoint_url=endpoint,
            aws_access_key_id=access,
            aws_secret_access_key=secret,
            region_name="us-east-1",
            config=Config(
                retries={"max_attempts": 0}, connect_timeout=2, read_timeout=3
            ),
        )
        wait_for(lambda: client.list_buckets())
        client.create_bucket(Bucket=bucket)
        client.head_bucket(Bucket=bucket)
        yield
    finally:
        os.environ.clear()
        os.environ.update(original_env)
        (work / "postgres.env").unlink(missing_ok=True)
        stop_containers(containers, label, status)
