"""One cross-platform command for all checks applicable to stage 1."""

import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
commands = [
    [sys.executable, "-m", "ruff", "check", "backend", "scripts"],
    [sys.executable, "-m", "mypy", "backend/app"],
    [sys.executable, "scripts/export_contracts.py", "--check"],
    [sys.executable, "-m", "pytest", "-q"],
]
for command in commands:
    print("Running:", " ".join(command[1:]), flush=True)
    result = subprocess.run(command, cwd=root, check=False)
    if result.returncode:
        raise SystemExit(result.returncode)
frontend = root / "frontend"
if (frontend / "node_modules" / ".bin" / "tsc").exists():
    for command in (["npm", "run", "typecheck"], ["npm", "run", "build"]):
        print("Running:", " ".join(command), flush=True)
        result = subprocess.run(command, cwd=frontend, check=False)
        if result.returncode:
            raise SystemExit(result.returncode)
else:
    print("Frontend checks skipped: run npm ci in frontend to enable them.")
print(
    "Stage 1 checks passed. Semantic extraction, Windows smoke, and later domain "
    "stages remain pending."
)
