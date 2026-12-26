"""Interactive setup and an offline tour. No writes to existing client entries."""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

from . import campus as c
from . import settings as cfg

SERVER = "sustech-companion"


def demo():
    db = c.database(":memory:")
    try:
        task = dict(
            id="demo",
            title="Lab 1",
            course="Demo Fall 2037",
            code="MA101",
            state="not_attempted",
            due="2037-10-15T17:00:00+08:00",
        )
        c.commit(db, {"assignments": ([task], {})})
        c.commit(db, {"assignments": ([dict(task, state="submitted")], {})})
        print(
            c.dump(
                {
                    "synthetic": True,
                    "items": c.tasks(db, "2037-10-01", "2037-11-01", "2037-2038-1"),
                    "changes": c.changes(db, 0, ""),
                }
            )
        )
    finally:
        db.close()


def recommend(code, title, root):
    if not root:
        return code
    tokens = set(re.findall(r"[a-z0-9]+", title.lower()))
    initials = "".join(
        w[0]
        for w in re.findall(r"[A-Za-z]+", title)
        if w.lower() not in {"fall", "spring", "summer", "autumn", "of", "and"}
    ).lower()

    def score(p):
        n = p.name.lower()
        if n == code.lower():
            return 5
        if n == initials and len(n) > 1:
            return 4
        if n in tokens:
            return 3
        if len(n) > 3 and any(t.startswith(n) for t in tokens):
            return 2
        return 0

    folders = [
        (score(p), p.name)
        for p in root.iterdir()
        if p.is_dir()
        and not p.is_symlink()
        and not p.is_junction()
        and re.fullmatch(r"[\w -]+", p.name)
    ]
    scores = sorted(folders, reverse=True)
    return (
        scores[0][1]
        if scores and scores[0][0] and (len(scores) == 1 or scores[0][0] > scores[1][0])
        else code
    )


def discover():
    rows, _ = c.bb("courses")
    term = c.configured_term()
    return {
        x["code"]: x["title"]
        for x in rows
        if re.fullmatch("[A-Z][A-Z0-9_-]{1,39}", x.get("code") or "")
        and c.current_course(x["title"], term)
    }


def quote(value):
    return json.dumps(value, ensure_ascii=False)


def render(courses, root=None, interactive=False):
    parts = []
    if root:
        parts.append("[projects]\nroot = " + quote(str(root)))
    for code, title in courses.items():
        title = " ".join(title.split())
        folder = recommend(code, title, root)
        if interactive:
            if input(f"Include {code} {title}? [Y/n] ").strip().lower() == "n":
                continue
            if root:
                folder = input(f"Folder [{folder}] ").strip() or folder
        style = (
            "network"
            if re.search(r"computer networks?|计算机网络", title, re.I)
            else "generic"
        )
        short = re.split(
            r"\b(?:spring|fall|summer|autumn)\b|[（(]|\s+\d+班", title, flags=re.I
        )[0].strip()
        aliases = list(dict.fromkeys(x for x in (title, short) if len(x) > 2))
        parts.append(
            f"[courses.{code}]\nfolder = {quote(folder)}\naliases = {quote(aliases)}\nstyle = {quote(style)}"
        )
    return "\n\n".join(parts) + "\n"


def save_new(path, content):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with path.open("x", encoding="utf8") as f:
        f.write(content)


def agent(client, folder=None, skill=False):
    exe = Path(sys.executable).parent / (
        "companion.exe" if os.name == "nt" else "companion"
    )
    env = {"COMPANION_HOME": str(cfg.HOME)}
    if os.getenv("SUSTECH_PROFILE"):
        env["SUSTECH_PROFILE"] = os.environ["SUSTECH_PROFILE"]
    server = {"command": str(exe), "args": ["mcp"], "env": env}
    toml = (
        f'[mcp_servers.{SERVER}]\ncommand = {quote(str(exe))}\nargs = ["mcp"]\n[mcp_servers.{SERVER}.env]\n'
        + "".join(f"{k} = {quote(v)}\n" for k, v in env.items())
    )
    if not folder:
        print(
            toml
            if client == "codex"
            else json.dumps({"mcpServers": {SERVER: server}}, indent=2)
        )
        return
    directory = Path(folder).expanduser().resolve()
    path = (
        directory
        / {
            "codex": "config.toml",
            "claude": "claude_desktop_config.json",
            "cursor": "mcp.json",
        }[client]
    )
    if path.is_symlink():
        raise RuntimeError("EXISTS")
    original = path.read_bytes() if path.exists() else None
    text = original.decode("utf-8-sig") if original else ""
    if client == "codex":
        if SERVER in tomllib.loads(text).get("mcp_servers", {}):
            raise RuntimeError("EXISTS")
        merged = text + "\n" + toml
        tomllib.loads(merged)
    else:
        data = json.loads(text or "{}")
        if SERVER in data.setdefault("mcpServers", {}):
            raise RuntimeError("EXISTS")
        data["mcpServers"][SERVER] = server
        merged = json.dumps(data, indent=2, ensure_ascii=False)
    dest = directory / "skills" / SERVER / "SKILL.md"
    if skill:
        if client != "codex" or dest.parent.exists():
            raise RuntimeError("EXISTS")
        body = (cfg.VENDOR.parents[1] / "skills" / SERVER / "SKILL.md").read_text(
            "utf8"
        )
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if original is not None:
        with path.with_name(path.name + ".before-companion.bak").open("xb") as backup:
            backup.write(original)
        with tempfile.TemporaryDirectory(dir=directory) as stage:
            tmp = Path(stage) / path.name
            save_new(tmp, merged)
            if path.read_bytes() != original:
                raise RuntimeError("EXISTS")
            tmp.replace(path)
    else:
        save_new(path, merged)
    if skill:
        save_new(dest, body)
    print("Client entry installed. Restart the client.")


def main(args):
    p = argparse.ArgumentParser(prog="companion setup")
    p.add_argument(
        "--projects",
        type=Path,
        help="Optional root. Only its direct children are considered",
    )
    p.add_argument(
        "--yes",
        action="store_true",
        help="Select matching current-term courses without prompts",
    )
    p.add_argument("--agent", choices=["codex", "cursor", "claude"])
    p.add_argument(
        "--install-dir",
        type=Path,
        help="Explicit client directory. Without this option only print a snippet",
    )
    p.add_argument(
        "--skill",
        action="store_true",
        help="Install Codex Skill together with a new entry",
    )
    a = p.parse_args(args)
    if a.agent:
        return agent(a.agent, a.install_dir, a.skill)
    if a.install_dir or a.skill:
        p.error("select --agent")
    root = a.projects.expanduser().resolve() if a.projects else cfg.BASE
    if not a.yes and not root:
        name = input("Optional project directory (blank disables): ").strip()
        if name:
            root = Path(name).expanduser().resolve()
    if root and not root.is_dir():
        p.error("projects directory not found")
    try:
        c.account()
    except RuntimeError:
        if a.yes or input("Open local CLI login? [y/N] ").lower() != "y":
            raise
        subprocess.run(["node", str(cfg.CLI), "auth", "login"], check=True)
        c.account()
    courses = discover()
    if not courses:
        raise RuntimeError("NO_COURSES")
    addition = render(courses, root, not a.yes)
    old = cfg.CONFIG.read_text("utf-8-sig") if cfg.CONFIG.exists() else ""
    basic = 'term = "auto"\n[mail]\nenabled = false\n'
    simple = not cfg.COURSES and "projects" not in cfg.CFG and "oj" not in cfg.CFG
    path = cfg.CONFIG if simple else cfg.HOME / "courses.suggested.toml"
    content = (old or basic if simple else basic) + "\n" + addition
    cfg.HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cfg.HOME) as stage:
        temp = Path(stage) / "new.toml"
        save_new(temp, content)
        proposed = cfg.read_config(temp)
        if not proposed.get("courses"):
            raise RuntimeError("NO_COURSES")
        if old and simple:
            if cfg.CONFIG.read_text("utf-8-sig") != old:
                raise RuntimeError("EXISTS")
            temp.replace(path)
        else:
            save_new(path, content)
    print("Saved", path.name, "courses", len(proposed["courses"]))
    print(
        "Run companion sync"
        if simple
        else "Review suggestions and merge manually. Existing configuration unchanged."
    )
