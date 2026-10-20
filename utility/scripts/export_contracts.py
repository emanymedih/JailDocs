"""Generate reviewable contract artifacts, or fail if checked-in copies drift."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.api import app  # noqa: E402
from app.mcp_server import tool_definitions  # noqa: E402

outputs = {
    "openapi.json": app.openapi(),
    "mcp-tools.json": {
        "tools": [t.model_dump(mode="json", exclude_none=True) for t in tool_definitions()]
    },
}
check = "--check" in sys.argv
for name, payload in outputs.items():
    path = ROOT / "contracts" / name
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if check:
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            raise SystemExit(f"Contract drift: {path.name}; run scripts/export_contracts.py")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
print("Contract snapshots match" if check else "Contract snapshots exported")
