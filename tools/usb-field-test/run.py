"""Windows launcher for a single temporary Android USB field exercise."""

import datetime
import logging
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

from bundle import PACKAGE, PORT, build, certificates
from process_env import child_env
from services import infrastructure

HOME = Path(os.environ["LOCALAPPDATA"]) / "InfraPulseUSB"
ADB = Path(os.environ["LOCALAPPDATA"]) / "Android/Sdk/platform-tools/adb.exe"


def report(work, message):
    if sys.stdout is not None:
        print(message, flush=True)
    with (work / "status.txt").open("a", encoding="utf-8") as out:
        out.write(datetime.datetime.now().strftime("%H:%M:%S ") + message + "\n")


def adb(target, *args, timeout=15):
    result = subprocess.run(
        [str(ADB), *target, *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
        env=child_env(),
    )
    return result.stdout.strip() if not result.returncode else ""


def wait_phone(work, emulator, deadline):
    target = ["-s", "emulator-5578"] if emulator else ["-d"]
    if emulator and not adb(target, "emu", "avd", "name").startswith("ip_usb_trial"):
        raise RuntimeError("Unexpected emulator")
    report(
        work,
        "Ready. Waiting for one authorized USB phone."
        if not emulator
        else "Checking emulator",
    )
    while time.monotonic() < deadline and not (work / "STOP").exists():
        try:
            if (
                adb(target, "get-state") == "device"
                and adb(target, "shell", "getprop", "sys.boot_completed") == "1"
            ):
                if (
                    not emulator
                    and adb(target, "shell", "getprop", "ro.kernel.qemu") == "1"
                ):
                    raise RuntimeError("Use physical USB")
                if int(adb(target, "shell", "getprop", "ro.build.version.sdk")) < 26:
                    raise RuntimeError("Android 8 or later required")
                return target
        except (ValueError, subprocess.TimeoutExpired):
            pass
        time.sleep(3)
    return None


def serve(work, key):
    import uvicorn
    from cryptography.hazmat.primitives import serialization
    from fixture import test_app

    app = test_app()
    logging.disable(logging.CRITICAL)
    password = secrets.token_urlsafe(32)
    keyfile = work / "temporary-encrypted-key.pem"
    try:
        keyfile.write_bytes(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.BestAvailableEncryption(password.encode()),
            )
        )
        config = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=PORT,
            access_log=False,
            log_config=None,
            ssl_keyfile=str(keyfile),
            ssl_keyfile_password=password,
            ssl_certfile=str(work / "server.pem"),
        )
        config.load()
    finally:
        keyfile.unlink(missing_ok=True)
    server = uvicorn.Server(config)
    worker = threading.Thread(target=server.run, daemon=True)
    worker.start()
    for _ in range(100):
        if server.started:
            return server, worker
        time.sleep(0.2)
    raise RuntimeError("USB HTTPS service failed to start")


def start(work, key, emulator=False):
    status = lambda message: report(work, message)
    deadline = time.monotonic() + (3600 if emulator else 10800)
    target = wait_phone(work, emulator, deadline)
    if not target:
        status("USB window ended")
        return
    # Limit the installer to the single physical transport the user has just authorized.
    if not emulator:
        line = next(
            (
                l
                for l in adb(target, "devices", "-l").splitlines()
                if len(l.split()) > 2
                and l.split()[1] == "device"
                and "transport_id:" in l
                and not l.startswith("emulator-")
                and ":" not in l.split()[0]
                and not l.split()[0].endswith("._adb-tls-connect._tcp")
            ),
            None,
        )
        if not line:
            raise RuntimeError("Authorize a single USB connection")
        transport = line.split("transport_id:")[-1].strip()
        if not transport.isdigit() or adb(["-t", transport], "get-devpath") != adb(
            target, "get-devpath"
        ):
            raise RuntimeError("USB transport mismatch")
        target = ["-t", transport]
    status(
        "Installing InfraPulse USB Test. Confirm installation on the phone if prompted."
    )
    if "Success" not in adb(
        target, "install", "-r", str(work / "InfraPulse-USB.apk"), timeout=180
    ):
        raise RuntimeError("Installation did not complete")
    with infrastructure(work, status):
        status("Starting HTTPS")
        server, worker = serve(work, key)
        mapping = f"tcp:{PORT}"
        bound = False
        try:
            if any(
                mapping in l.split()
                for l in adb(target, "reverse", "--list").splitlines()
            ):
                raise RuntimeError("USB port occupied")
            adb(target, "reverse", "--no-rebind", mapping, mapping)
            bound = any(
                l.split()[-2:] == [mapping, mapping]
                for l in adb(target, "reverse", "--list").splitlines()
            )
            if not bound:
                raise RuntimeError("USB tunnel unavailable")
            adb(
                target,
                "shell",
                "am",
                "start",
                "-n",
                PACKAGE + "/com.infrapulse.field.MainActivity",
            )
            status(
                "Ready on phone. USB session active for up to two hours. Keep cable connected."
            )
            until = time.monotonic() + (3600 if emulator else 7200)
            while (
                worker.is_alive()
                and time.monotonic() < until
                and not (work / "STOP").exists()
            ):
                time.sleep(2)
        finally:
            server.should_exit = True
            worker.join(10)
            if bound:
                adb(target, "reverse", "--remove", mapping)
    status("Session ended. Disposable backend removed.")


def main():
    HOME.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(dir=HOME, prefix="session-"))
    try:
        with socket.socket() as lock:
            lock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            lock.bind(("127.0.0.1", 38444))
            (HOME / "current.txt").write_text(work.name, encoding="utf-8")
            report(work, "Building isolated USB debug app")
            key = certificates(work)
            build(work)
            start(work, key)
    except KeyboardInterrupt:
        (work / "STOP").touch()
        report(work, "Stopped by user")
        raise SystemExit(130) from None
    except Exception as err:  # noqa: BLE001 - sanitize all failures at the launcher boundary
        (work / "STOP").touch()
        try:
            frames = traceback.extract_tb(err.__traceback__)
            report(
                work,
                "Stopped: "
                + type(err).__name__
                + " at "
                + " > ".join(
                    Path(f.filename).name + "#" + str(f.lineno) for f in frames[-6:]
                ),
            )
        except OSError:
            pass
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
