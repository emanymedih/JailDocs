"""Launch the local stage 1 API and built UI on loopback."""

import os
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
env = {**os.environ, "PYTHONPATH": str(root / "backend")}
raise SystemExit(
    subprocess.call(
        [sys.executable, "-m", "uvicorn", "app.api:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=root,
        env=env,
    )
)
