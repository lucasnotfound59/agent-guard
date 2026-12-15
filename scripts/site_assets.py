"""Give the static site's scripts, styles and rule data a new URL whenever their contents change."""

import hashlib
import re
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parents[1] / "site"
ASSET = re.compile(r"""(['"])((?:\./)?[\w-]+\.(?:css|js|mjs|json))(?:\?v=[\w-]+)?\1""")


def versioned(match):
    quote, name = match.groups()
    stamp = hashlib.sha256((SITE / name).read_bytes()).hexdigest()[:12]
    return f"{quote}{name}?v={stamp}{quote}"


if __name__ == "__main__":
    # Update dependencies first so the HTML also changes when the worker or its data changes.
    for name in ("checker.mjs", "playground.js", "index.html"):
        path = SITE / name
        original = path.read_text(encoding="utf-8")
        updated = ASSET.sub(versioned, original)
        if updated != original:
            if "--check" in sys.argv:
                raise SystemExit(f"Stale asset URL in {name}. Run python3 scripts/site_assets.py")
            path.write_text(updated, encoding="utf-8")
