"""Build the public npm tarball in a clean staging directory. Requires PyYAML 6.0.3."""

import argparse
import importlib.metadata
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
# Narrow inputs keep local settings, proposed rules, unrelated skills and tests out of npm.
INCLUDE = (
    "config.yaml", "adapters/*.yaml", "git-hooks/dispatcher", "templates/opencode-plugin.js",
    "global/AGENTS.md", "rules/active/*.yaml", "skills/agent-guard/SKILL.md",
    "src/agent_guard/**/*.py", "src/agent_guard/dashboard/static/*",
)


def stage(dest: Path):
    npm = ROOT / "npm"
    manifest = json.loads((npm / "manifest.json").read_text())
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    engine = (ROOT / "src/agent_guard/__init__.py").read_text()
    if f'__version__ = "{version}"' not in engine or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Python and npm versions must agree")
    manifest["version"] = version
    (dest / "package.json").write_text(json.dumps(manifest, indent=2) + "\n")
    shutil.copyfile(npm / "README.md", dest / "README.md")
    (dest / "bin").mkdir()
    for name in ("agent-guard.cjs", "launch.py"):
        shutil.copyfile(npm / name, dest / "bin" / name)
    (dest / "bin/agent-guard.cjs").chmod(0o755)
    for pattern in INCLUDE:
        files = [p for p in ROOT.glob(pattern) if p.is_file()]
        if not files:
            raise ValueError(f"missing package inputs for {pattern}")
        for path in files:
            if path.is_symlink() or not path.resolve().is_relative_to(ROOT):
                raise ValueError(f"unexpected symlink: {path.name}")
            target = dest / path.relative_to(ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    # Only the portable Python implementation. Never include a host-specific native extension.
    dist = importlib.metadata.distribution("PyYAML")
    if dist.version != "6.0.3":
        raise ValueError("Build with PyYAML 6.0.3")
    for f in dist.files or []:
        if str(f).startswith("yaml/") and f.suffix == ".py":
            target = dest / "src" / str(f)
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(f.locate(), target)
        if str(f).endswith(".dist-info/licenses/LICENSE"):
            shutil.copyfile(f.locate(), dest / "PyYAML-LICENSE.txt")
    for name in ("src/yaml/__init__.py", "PyYAML-LICENSE.txt"):
        if not (dest / name).is_file():
            raise ValueError(f"missing {name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("dist"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        package = Path(tmp)
        stage(package)
        subprocess.run(["npm", "pack", "--ignore-scripts", "--pack-destination", str(args.out.resolve())],
                       cwd=package, check=True)
