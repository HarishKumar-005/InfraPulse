"""Small, explicit environment for USB harness child processes."""

import os

_BASE = {
    "PATH",
    "SYSTEMROOT",
    "WINDIR",
    "TEMP",
    "TMP",
    "LOCALAPPDATA",
    "PROGRAMFILES",
    "PROGRAMFILES(X86)",
    "USERPROFILE",
    "HOMEDRIVE",
    "HOMEPATH",
    "ANDROID_HOME",
    "ANDROID_SDK_ROOT",
    "JAVA_HOME",
    "GRADLE_USER_HOME",
    "ANDROID_USER_HOME",
    "DOCKER_HOST",
    "DOCKER_CONTEXT",
    "DOCKER_CONFIG",
    "DOCKER_CERT_PATH",
    "DOCKER_TLS_VERIFY",
    "DOCKER_API_VERSION",
    "COMSPEC",
}


def child_env(extra=()):
    """Return inherited tool configuration without application credentials."""
    allowed = {key.casefold() for key in _BASE | set(extra)}
    return {k: v for k, v in os.environ.items() if k.casefold() in allowed}
