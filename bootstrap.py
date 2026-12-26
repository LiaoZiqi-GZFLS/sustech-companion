"""Install in this checkout only. No login, agent registration or global install."""

import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

root = Path(__file__).resolve().parent
vendor = root / "vendor/sustech-cli"
env = root / ".venv"
bin_dir = env / ("Scripts" if os.name == "nt" else "bin")


def run(*args, cwd=root):
    subprocess.run(args, cwd=cwd, check=True)


if __name__ == "__main__":
    if sys.version_info < (3, 12):
        sys.exit("Python >=3.12 required")
    if (root / ".git").exists():
        if not shutil.which("git"):
            sys.exit("Install Git or use the complete source bundle")
        run(
            "git",
            "submodule",
            "update",
            "--init",
            "--checkout",
            "--",
            "vendor/sustech-cli",
        )
    elif (
        not (vendor / "package-lock.json").is_file()
        or not (root / "BUNDLE.txt").exists()
    ):
        sys.exit(
            "Download the complete release bundle, not the automatic Source code archive."
        )
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm or not shutil.which("node"):
        sys.exit("Install Node 24 and npm")
    version = subprocess.check_output(
        ["node", "-p", "process.versions.node"], text=True
    )
    if tuple(map(int, version.split(".")[:2])) < (20, 18):
        sys.exit("Install Node 24")
    run(npm, "ci", "--no-audit", "--no-fund", cwd=vendor)
    if not (env / "pyvenv.cfg").exists():
        venv.create(env, with_pip=True)
    python = bin_dir / ("python.exe" if os.name == "nt" else "python")
    run(
        python,
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "--no-deps",
        "-e",
        ".",
    )
    run(python, "-m", "sustech_companion.cli", "doctor")
    print("Offline tour:", bin_dir / "companion", "demo")
    print("Configure:", bin_dir / "companion", "setup")
