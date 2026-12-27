"""Request graceful shutdown of the current USB test only."""

import os
import re
from pathlib import Path

home = Path(os.environ["LOCALAPPDATA"]) / "InfraPulseUSB"
current = home / "current.txt"
if current.is_file():
    name = current.read_text(encoding="utf-8").strip()
    session = (home / name).resolve()
    if (
        re.fullmatch(r"session-[a-zA-Z0-9_-]+", name)
        and session.parent == home.resolve()
        and session.is_dir()
    ):
        (session / "STOP").touch()
        print(
            "USB shutdown requested. Allow any active setup step to finish. No development data is affected."
        )
else:
    print("No USB session found.")
