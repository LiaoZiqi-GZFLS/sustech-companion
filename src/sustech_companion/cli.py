"""One entry point for interactive commands and the private MCP."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def main():
    if len(sys.argv) == 1 or sys.argv[1] in {"-h", "--help"}:
        print(
            "companion review | setup | demo | init | migrate | backup | restore | upgrade | clear | doctor [--full] | mcp | degree | materials | links | outlook | sync | brief | tasks | updates | changes | courses | status | schedule | exams\nUse companion links --help or companion sync --help for options."
        )
        return
    if os.name == "posix":
        os.umask(0o077)
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        from . import settings as cfg

        cmd = sys.argv[1]
        os.environ.update(
            COMPANION_VENDOR=str(cfg.VENDOR),
            CAMPUS_PYTHON=sys.executable,
            PYTHONUTF8="1",
            PYTHONDONTWRITEBYTECODE="1",
        )
        if cmd in ("demo", "setup"):
            from . import onboard

            return onboard.demo() if cmd == "demo" else onboard.main(sys.argv[2:])
        if cmd in ("migrate", "backup", "restore", "upgrade"):
            from . import maintenance

            return maintenance.main(cmd, sys.argv[2:])
        if cmd == "doctor":
            version = (
                subprocess.check_output(
                    ["node", "-p", "process.versions.node"], text=True
                ).strip()
                if shutil.which("node")
                else "0.0.0"
            )
            checks = {
                "python": sys.version_info >= (3, 12),
                "node": tuple(map(int, version.split(".")[:2])) >= (20, 18),
                "cli": cfg.CLI.is_file(),
                "modules": (
                    cfg.VENDOR
                    / "node_modules/@modelcontextprotocol/server/package.json"
                ).is_file(),
            }
            if "--full" in sys.argv[2:]:
                from .maintenance import doctor

                report = doctor()
                print(json.dumps(dict(dependencies=checks, **report)))
                return int(not all(checks.values()) or not report["ready"])
            print(json.dumps(checks))
            return int(not all(checks.values()))
        if cmd == "init":
            cfg.HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
            if cfg.CONFIG.exists():
                print("Existing config preserved")
            else:
                with cfg.CONFIG.open("x", encoding="utf8") as f:
                    f.write('term = "auto"\n[mail]\nenabled = false\n')
            return
        if cmd == "review":
            from . import review

            return review.main(sys.argv[2:])
        if cmd == "clear":
            import argparse

            from .privacy import purge

            p = argparse.ArgumentParser(prog="companion clear")
            p.add_argument("scope", choices=["mail", "oj", "links", "all"])
            p.add_argument("--confirm", action="store_true")
            args = p.parse_args(sys.argv[2:])
            return purge(args.scope, args.confirm)
        if cmd == "mcp":
            return subprocess.call(
                ["node", str(Path(__file__).with_name("private.mjs"))]
            )
        if cmd == "links":
            from . import links

            del sys.argv[1]
            links.main()
        elif cmd == "outlook":
            from . import outlook_sync

            del sys.argv[1]
            outlook_sync.main()
        elif cmd in {"degree", "materials"}:
            from . import views

            views.main()
        else:
            from . import campus

            campus.main()
    except Exception as exc:
        hints = {
            "UNSAFE_HOME": "Use a private absolute COMPANION_HOME outside this checkout.",
            "SCHEMA": "Unknown database version. Use a compatible release.",
            "INVALID_SNAPSHOT": "Invalid or modified backup. Check the manifest and original home.",
            "NOT_EMPTY": "Migration requires an empty data directory. Set a new COMPANION_HOME.",
            "BUSY": "Close other clients and retry after the database journal closes.",
            "BASELINE": "Association baseline changed or a configured source could not be read.",
            "PROFILE_MISMATCH": "Check the active login profile, term and legacy path.",
            "MATERIAL_CHANGED": "Check the local materials manifest before retrying.",
            "ENCRYPTED_MIGRATION": "Legacy import requires a new plaintext home. No encryption downgrade.",
            "REINSTALL": "Dependency or installer change. Install the new release separately.",
            "NOT_FORWARD": "Not a fast-forward from this installation to a release on origin/main.",
            "NO_RELEASE": "Choose a published stable version tag.",
            "DIRTY": "Use a clean main checkout.",
            "GIT_ONLY": "Source bundles must be upgraded with a new bundle.",
            "EXISTS": "Existing registration, backup or Skill preserved. Check the target directory.",
            "CREDENTIALS_REQUIRED": "Sign in locally: node vendor/sustech-cli/dist/cli.js auth login",
            "LOGIN_REQUIRED": "Check local login: node vendor/sustech-cli/dist/cli.js auth status",
            "SYNC_BB_FIRST": "Run companion sync --only bb first",
            "CONFIRM": "This clears the current account/term cache. Repeat with --confirm.",
            "MAIL_DISABLED": "Set [mail] enabled = true in your private config.toml",
            "HOME_ABSOLUTE": "Use an absolute path for COMPANION_HOME",
            "NO_COURSES": "Configure at least one [courses.CODE] before importing mail",
            "WRONG_MAILBOX": "Verify outlook.com address. Use outlook bind - before first import.",
            "EXISTING_PLAINTEXT": "Existing cache preserved. Use a new absolute COMPANION_HOME for encrypted storage.",
            "CIPHER_REQUIRED": "Install the encrypted extra and configure an OS keyring. Never use a plaintext fallback.",
            "BAD_CONFIG": "Check your private config.toml against the example.",
            "USE_UNIQUE_COURSE_ID": "Run companion courses and use the exact course ID",
        }
        key = str(exc)
        print(
            key + ": " + hints[key]
            if key in hints
            else "Companion: "
            + type(exc).__name__
            + ". Check companion doctor, config.toml and the requested source.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
