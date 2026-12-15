"""Keep installed hooks independent of the lifetime of npm's cache."""

import os
import shutil
import sys
import tempfile
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PACKAGE / "src"))

from agent_guard import __version__
from agent_guard.cli import main
from agent_guard.paths import state_home

EDITABLE = ("config.yaml", "global", "rules", "skills")


def materialize(target, populate):
    """Publish a complete directory once, even if two agents start together."""
    if target.is_dir():
        return
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        staged = Path(tmp) / "stage"
        staged.mkdir()
        populate(staged)
        try:
            staged.rename(target)
        except OSError:
            if not target.is_dir():
                raise


def copy_policy(staged):
    for name in EDITABLE:
        source = PACKAGE / name
        if source.is_dir():
            shutil.copytree(source, staged / name)
        else:
            shutil.copyfile(source, staged / name)


def copy_runtime(staged):
    for name in ("src", "adapters", "templates", "git-hooks"):
        shutil.copytree(PACKAGE / name, staged / name)
    for name in EDITABLE:
        (staged / name).symlink_to(Path("..") / "policy" / name)


def run():
    args = sys.argv[1:]
    home = (state_home() / "npm").resolve()
    release = home / __version__
    # Read-only use (including the install preview) works directly from the tarball.
    # Editable files live outside node_modules and survive cache cleanup and upgrades.
    write = (args and args[0] in {"install", "dashboard", "skills", "propose", "approve", "reject", "review"}
             and "--dry-run" not in args and "--help" not in args and "-h" not in args)
    if not os.environ.get("AGENT_GUARD_REPO") and (write or (home / "policy").is_dir()):
        home.mkdir(mode=0o700, exist_ok=True, parents=True)
        materialize(home / "policy", copy_policy)
        materialize(release, copy_runtime)
        os.environ["AGENT_GUARD_REPO"] = str(release)
    return main(args)


if __name__ == "__main__":
    raise SystemExit(run())
