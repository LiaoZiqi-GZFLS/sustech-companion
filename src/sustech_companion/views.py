"""Typed local views. Only the interactive CLI can request file writes."""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from . import campus as c

HERE = Path(__file__).resolve().parent


def checked(service):
    who = c.account()
    if not c.cli("auth", "check", "--service", service).get("authenticated"):
        raise RuntimeError("LOGIN_REQUIRED")
    return who


def degree():
    who = checked("tis")

    def report(name):
        r = subprocess.run(
            ["node", str(c.CLI), "tis", "degree", name, "--json"],
            capture_output=True,
            check=False,
            timeout=150,
        )
        j = json.loads(r.stdout)
        if (
            r.returncode
            or not j.get("ok")
            or j["command"] != "tis degree " + name
            or j["schemaVersion"] != "1"
        ):
            raise RuntimeError(j.get("error", {}).get("code", "DEGREE_FAILED"))
        return j["data"]

    progress = report("progress")
    m = report("missing")
    if c.account() != who or progress["context"] != m["context"]:
        raise RuntimeError("PLAN_CHANGED")
    summary = c.pick(
        progress["summary"], "requiredCredits", "completedCredits", "remainingCredits"
    )
    required = summary.get("requiredCredits")
    earned = summary.get("completedCredits")
    if not required or earned is None:
        raise RuntimeError("CREDIT_TOTAL_UNAVAILABLE")
    warnings = m["warnings"].copy()
    if summary != c.pick(m["officialSummary"], *summary) or summary.get(
        "remainingCredits"
    ) != max(0, required - earned):
        warnings.append({"code": "SUMMARY_MISMATCH"})
    return {
        **c.pick(
            m,
            "reportedAt",
            "advisory",
            "enrolledSemester",
            "sourceStatuses",
            "counts",
            "manualReview",
            "definiteMissingRequiredCourses",
            "inProgressRequiredCourses",
            "choiceGaps",
        ),
        "summary": summary,
        "percent": round(100 * earned / required, 2),
        "warnings": warnings,
        "categories": progress["creditCategories"],
        "moduleGaps": progress["moduleGaps"],
        "cohort": progress["context"]["cohort"],
        "plan": "https://tao.sustech.edu.cn/xueshengfuwu/pyfa/",
        "note": "按 TIS 毕业要求总览，分类可能重叠，不能相加。未核实适用培养方案和替代课程，不能直接判定毕业资格。",
    }


def materials(course, folder, mode):
    who = checked("bb")
    matches = [
        r
        for r in c.cli("bb", "courses")["courses"]
        if course in (r["id"], r["courseCode"])
    ]
    if len(matches) != 1:
        raise RuntimeError("USE_UNIQUE_COURSE_ID")
    cid = matches[0]["id"]
    if not re.fullmatch(r"_\d+_1", cid) or not re.fullmatch(r"all|\d+", folder):
        raise RuntimeError("INVALID_ID")
    root = c.ROOT / who / "materials" / cid
    if mode == "folders":
        d = c.cli("bb", "tree", cid)
        return {
            "partial": d["partial"] or d["truncated"],
            "failures": len(d["failures"]),
            "folders": [
                c.pick(x, "contentId", "path")
                for x in d["entries"]
                if x["kind"] == "folder"
            ],
        }
    if mode not in ("list", "sync", "verify"):
        raise ValueError("MODE")
    proc = subprocess.run(
        ["node", str(HERE / "materials.mjs"), cid, folder, str(root), mode],
        capture_output=True,
        timeout=1200,
        check=False,
    )
    if proc.returncode:
        raise RuntimeError("MATERIALS_FAILED")
    result = json.loads(proc.stdout)
    if mode != "list":
        result["destination"] = str(root)
    return result


def query(action, v):
    from .privacy import scrub

    return scrub(_query(action, v))


def _query(action, v):
    if action == "links":
        from . import links

        return links.linked(v)
    if action == "degree":
        return degree()
    if action == "materials":
        return materials(v["course"], v.get("folder", "all"), "list")
    if action not in (
        "brief",
        "tasks",
        "updates",
        "changes",
        "courses",
        "status",
        "sync",
        "exams",
    ):
        raise RuntimeError("INVALID_QUERY")
    cmd = [sys.executable, "-B", "-m", "sustech_companion.campus", action, "--json"]
    for key in (
        "date",
        "days",
        "course",
        "after",
        "only",
        "category",
        "state",
        "attention",
    ):
        if key in v:
            cmd.append("--" + key + "=" + str(v[key]))
    if v.get("history"):
        cmd.append("--history")
    if v.get("allTerms"):
        cmd.append("--all-terms")
    proc = subprocess.run(cmd, capture_output=True, check=False, timeout=540)
    if proc.returncode:
        raise RuntimeError(
            "CREDENTIALS_REQUIRED"
            if b"CREDENTIALS_REQUIRED" in proc.stderr
            else "CAMPUS_QUERY_FAILED"
        )
    d = json.loads(proc.stdout)
    if v.get("course"):
        for meta in d.get("coverage", {}).values():
            meta.pop("failed", None)
        d["items"] = [
            r
            for r in d["items"]
            if v["course"].casefold()
            in (r.get("code", "").casefold(), r.get("course", "").casefold())
        ]
    if v.get("reviewOnly"):
        d["items"] = [x for x in d["items"] if x.get("needsReview")]
    for r in d["items"]:
        if "room" in r:
            r["room"] = re.split(r"座位号", r["room"])[0].strip()
    if action == "tasks":
        d["dated_tasks"] = sum(bool(x.get("due")) for x in d["items"])
        d["undated_tasks"] = len(d["items"]) - d["dated_tasks"]
    d["total"] = len(d["items"])
    offset = v.get("offset", 0)
    d["items"] = d["items"][offset : offset + 60]
    if offset + len(d["items"]) < d["total"]:
        d["nextOffset"] = offset + len(d["items"])
    return d


def main():
    sys.stdout.reconfigure(encoding="utf8")
    if sys.argv[1:] == ["--rpc"]:
        obj = json.loads(sys.stdin.buffer.read())
        print(c.dump(query(obj["action"], obj["args"])))
        return
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["degree", "materials"])
    parser.add_argument("--course")
    parser.add_argument("--folder", default="all")
    parser.add_argument(
        "--mode", choices=["folders", "list", "sync", "verify"], default="folders"
    )
    v = parser.parse_args()
    if v.action == "materials" and not v.course:
        parser.error("--course required")
    print(
        json.dumps(
            degree() if v.action == "degree" else materials(v.course, v.folder, v.mode),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        sys.exit(str(exc))
