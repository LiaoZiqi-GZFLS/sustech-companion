"""Offline by default. --live uses only a user's isolated local database and login."""

import json
import os
import subprocess
import sys
import tempfile


def verify(env, live):
    commands = [
        (
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "smoke", "version": "1"},
            },
        ),
        ("notifications/initialized", {}),
        ("tools/list", {}),
    ]
    names = (
        [
            "status",
            "brief",
            "tasks",
            "exams",
            "courses",
            "updates",
            "changes",
            "links",
            "degree",
        ]
        if live
        else []
    )
    commands.extend(
        ("tools/call", {"name": "campus_" + name, "arguments": {}}) for name in names
    )
    with subprocess.Popen(
        [sys.executable, "-m", "sustech_companion.cli", "mcp"],
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as proc:
        try:
            for idx, (method, params) in enumerate(commands):
                data = {"jsonrpc": "2.0", "method": method, "params": params}
                if idx != 1:
                    data["id"] = idx
                proc.stdin.write((json.dumps(data) + "\n").encode())
                proc.stdin.flush()
                if idx == 1:
                    continue
                result = json.loads(proc.stdout.readline())["result"]
                if idx == 2:
                    tools = {t["name"] for t in result["tools"]}
                    assert len(tools) == 11 and "campus_links" in tools
                    print("stdio: 11 tools")
                if idx > 2:
                    assert not result.get("isError"), names[idx - 3]
                    x = result["structuredContent"]
                    print(names[idx - 3], x.get("total", "OK"))
        finally:
            proc.stdin.close()
            proc.wait(timeout=15)


if __name__ == "__main__":
    if sys.argv[1:] == ["--live"]:
        verify(os.environ, True)
    else:
        with tempfile.TemporaryDirectory() as home:
            verify(dict(os.environ, COMPANION_HOME=home), False)
