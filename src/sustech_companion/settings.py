"""Local opt-in settings. Never discover configuration from the working directory."""

import os
import re
import tomllib
from datetime import date
from pathlib import Path

HOME = (
    Path(os.getenv("COMPANION_HOME", Path.home() / ".sustech-companion"))
    .expanduser()
    .resolve()
)
ROOT = HOME / "data"
CONFIG = HOME / "config.toml"
VENDOR = Path(
    os.getenv(
        "COMPANION_VENDOR",
        Path(__file__).resolve().parents[2] / "vendor" / "sustech-cli",
    )
).resolve()
CLI = VENDOR / "dist" / "cli.js"


def read_config(path):
    cfg = tomllib.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
    if set(cfg) - {"term", "courses", "projects", "mail", "oj"}:
        raise ValueError("Unsupported config option")
    term = cfg.get("term", "auto")
    if term != "auto" and (
        not re.fullmatch(r"\d{4}-\d{4}-[123]", term)
        or int(term[5:9]) != int(term[:4]) + 1
    ):
        raise ValueError("Invalid term")
    for code, data in cfg.get("courses", {}).items():
        if not re.fullmatch("[A-Z][A-Z0-9_-]{1,39}", code):
            raise ValueError("Invalid course code")
        if not isinstance(data.get("aliases", []), list) or not all(
            isinstance(a, str) and a.strip() for a in data.get("aliases", [])
        ):
            raise ValueError("Invalid aliases")
        if not re.fullmatch(r"[\w -]+", data.get("folder", code)):
            raise ValueError("Invalid course directory")
    base = cfg.get("projects", {}).get("root")
    if base is not None and not Path(base).expanduser().is_absolute():
        raise ValueError("Use an absolute projects.root")
    if not isinstance(cfg.get("mail", {}).get("enabled", False), bool):
        raise ValueError("Invalid mail setting")
    for code, adapter in cfg.get("oj", {}).items():
        if (
            not base
            or code not in cfg.get("courses", {})
            or adapter not in ("hydro", "network")
        ):
            raise ValueError("Invalid OJ mapping")
    return cfg


def window(term):
    y = int(term[:4])
    points = [date(y, 9, 1), date(y + 1, 2, 1), date(y + 1, 7, 1), date(y + 1, 9, 1)]
    n = int(term[-1])
    return points[n - 1].isoformat(), points[n].isoformat()


CFG = read_config(CONFIG)
MAIL = CFG.get("mail", {}).get("enabled", False)
OJ = CFG.get("oj", {})
COURSES = CFG.get("courses", {})
BASE = (
    Path(CFG["projects"]["root"]).expanduser().resolve()
    if CFG.get("projects", {}).get("root")
    else None
)


def require_mail():
    if not MAIL:
        raise RuntimeError("Enable mail in your private config first")
