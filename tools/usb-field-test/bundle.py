"""Build a separate USB-only debug package without changing the normal app."""

import datetime as dt
import json
import os
import shutil
import subprocess
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from process_env import child_env

SOURCE = Path(__file__).resolve().parent
ROOT = SOURCE.parents[1]
PACKAGE = "com.infrapulse.field.usb"
PORT = 38443
ORIGIN = "https://localhost"


def certificates(work):
    """An ephemeral CA trusted only by this USB APK. The private CA key never leaves memory."""
    now = dt.datetime.now(dt.UTC)
    ca = ec.generate_private_key(ec.SECP256R1())
    server = ec.generate_private_key(ec.SECP256R1())
    issuer = x509.Name(
        [x509.NameAttribute(NameOID.COMMON_NAME, "InfraPulse temporary USB")]
    )
    builder = (
        x509.CertificateBuilder()
        .issuer_name(issuer)
        .not_valid_before(now - dt.timedelta(hours=1))
        .not_valid_after(now + dt.timedelta(hours=12))
    )
    root = (
        builder.subject_name(issuer)
        .public_key(ca.public_key())
        .serial_number(x509.random_serial_number())
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            True,
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(ca.public_key()), False
        )
        .sign(ca, hashes.SHA256())
    )
    leaf = (
        builder.subject_name(
            x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
        )
        .public_key(server.public_key())
        .serial_number(x509.random_serial_number())
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca.public_key()), False
        )
        .sign(ca, hashes.SHA256())
    )
    for path, cert in (("ca.pem", root), ("server.pem", leaf)):
        (work / path).write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return server


def step(cmd, cwd, env, log):
    with log.open("ab") as stream:
        result = subprocess.run(
            cmd,
            cwd=cwd,
            env=env,
            stdout=stream,
            stderr=subprocess.STDOUT,
            check=False,
            timeout=1200,
        )
    if result.returncode:
        raise RuntimeError("USB build failed. Check the isolated build log.")


def build(work):
    front = work / "frontend"
    original = ROOT / "frontend"
    front.mkdir()
    for name in ("src", "public", "android"):
        shutil.copytree(
            original / name,
            front / name,
            ignore=shutil.ignore_patterns(
                "build",
                ".gradle",
                ".kotlin",
                ".idea",
                ".env*",
                "local.properties",
                "google-services.json",
                "*.jks",
                "*.keystore",
                "*.p12",
                "*.pem",
                "node_modules",
            ),
        )
    for name in (
        "index.html",
        "package.json",
        "vite.config.ts",
        "tsconfig.json",
        "tsconfig.app.json",
        "tsconfig.node.json",
    ):
        shutil.copyfile(original / name, front / name)
    link = front / "node_modules"
    subprocess.run(
        [
            "cmd.exe",
            "/d",
            "/c",
            "mklink",
            "/J",
            str(link),
            str(original / "node_modules"),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=child_env(),
    )
    try:
        shutil.copyfile(
            SOURCE / "UsbLogin.tsx", front / "src/features/auth/LoginPage.tsx"
        )
        android = front / "android"
        main = android / "app/src/main"
        raw = main / "res/raw"
        raw.mkdir(exist_ok=True)
        shutil.copyfile(work / "ca.pem", raw / "usb_ca.pem")
        (main / "res/xml/usb_security.xml").write_text(
            '<network-security-config><domain-config cleartextTrafficPermitted="false">'
            '<domain includeSubdomains="false">localhost</domain>'
            '<trust-anchors><certificates src="@raw/usb_ca"/></trust-anchors>'
            "</domain-config></network-security-config>",
            encoding="utf-8",
        )

        def patch(path, old, new):
            source = path.read_text(encoding="utf-8")
            if old not in source:
                raise RuntimeError("USB template no longer matches the project")
            path.write_text(source.replace(old, new), encoding="utf-8")

        patch(
            main / "AndroidManifest.xml",
            "<application",
            '<application android:networkSecurityConfig="@xml/usb_security"',
        )
        patch(main / "res/values/strings.xml", ">InfraPulse<", ">InfraPulse USB Test<")
        patch(main / "res/values/strings.xml", "com.infrapulse.field", PACKAGE)
        gradle = android / "app/build.gradle"
        patch(
            gradle, 'applicationId "com.infrapulse.field"', f'applicationId "{PACKAGE}"'
        )
        patch(
            gradle,
            'providers.gradleProperty("INTEGRITY_PROJECT_NUMBER").orElse("0").get()',
            '"0"',
        )
        patch(
            gradle,
            'providers.gradleProperty("FIELD_VERSION_CODE").orElse("1").get()',
            '"1"',
        )
        assets = main / "assets"
        assets.mkdir(exist_ok=True)
        (assets / "capacitor.config.json").write_text(
            json.dumps(
                {
                    "appId": PACKAGE,
                    "appName": "InfraPulse USB Test",
                    "loggingBehavior": "none",
                    "webDir": "dist-android",
                    "server": {
                        "hostname": "localhost",
                        "androidScheme": "https",
                        "cleartext": False,
                    },
                    "android": {
                        "allowMixedContent": False,
                        "webContentsDebuggingEnabled": False,
                    },
                }
            ),
            encoding="utf-8",
        )
        entry = (original / "scripts/android-build.mjs").read_text(encoding="utf-8")
        entry = entry[: entry.index("import config from")] + (
            f"const endpoint = new URL('https://localhost:{PORT}/api/v1')\n"
            + entry[entry.index("await build(") :]
        )
        (front / "usb-build.mjs").write_text(entry, encoding="utf-8")
        env = child_env()
        env["JAVA_HOME"] = str(
            Path(os.environ["ProgramFiles"]) / "Android/Android Studio/jbr"
        )
        env["ANDROID_HOME"] = str(Path(os.environ["LOCALAPPDATA"]) / "Android/Sdk")
        env["ANDROID_SDK_ROOT"] = env["ANDROID_HOME"]
        step(["node", "usb-build.mjs"], front, env, work / "build.log")
        shutil.copytree(front / "dist-android", assets / "public", dirs_exist_ok=True)
        step(
            [
                "cmd.exe",
                "/d",
                "/c",
                "gradlew.bat",
                ":app:assembleDebug",
                "--max-workers",
                "2",
                "--console=plain",
            ],
            android,
            env,
            work / "build.log",
        )
        apk = android / "app/build/outputs/apk/debug/app-debug.apk"
        shutil.copyfile(apk, work / "InfraPulse-USB.apk")
    finally:
        if (
            link.is_junction()
            and link.resolve() == (original / "node_modules").resolve()
        ):
            link.rmdir()
        # Keep the generated Gradle project openable after the temporary junction
        # is removed. Android Studio resolves this local Capacitor module on sync.
        capacitor = link / "@capacitor" / "android"
        capacitor.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(original / "node_modules/@capacitor/android", capacitor)
