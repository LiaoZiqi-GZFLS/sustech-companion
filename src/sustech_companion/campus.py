"""Local read-only SUSTech companion. All timestamps use China Standard Time."""

import argparse
import hashlib
import html
import json
import os
import re
import sqlite3
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import getproxies, urlopen

from .settings import CFG, CLI, ROOT, VENDOR

TZ = timezone(timedelta(hours=8))
DAY = timedelta(days=1)
TAO = "https://tao.sustech.edu.cn/tongzhigonggao/"
BB = "https://bb.sustech.edu.cn/"
TIS = "https://tis.sustech.edu.cn/"
CAL = "https://raw.githubusercontent.com/dumixthestpd/sustech-calendar/main/"
os.environ["COMPANION_VENDOR"] = str(VENDOR)


def configured_term():
    term = CFG.get("term", "auto")
    return default_term(datetime.now(TZ).date()) if term == "auto" else term


def now():
    return datetime.now(TZ).isoformat(timespec="milliseconds")


def dump(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(x):
    return hashlib.sha256(dump(x).encode()).hexdigest()


def pick(x, *keys):
    return {k: x[k] for k in keys if k in x}


def cli(*args):
    env = os.environ.copy()
    if args[0] == "calendar" and getproxies().get("https"):
        env.update(HTTPS_PROXY=getproxies()["https"], NODE_USE_ENV_PROXY="1")
    r = subprocess.run(
        ["node", str(CLI), *args, "--json"],
        check=False,
        shell=False,
        capture_output=True,
        timeout=240,
        env=env,
    )
    j = json.loads(r.stdout)
    if r.returncode or not j.get("ok"):
        raise RuntimeError(j.get("error", {}).get("code", "CLI_FAILURE"))
    if j["schemaVersion"] != "1" or j["command"] != " ".join(args[:2]):
        raise ValueError("CLI_SCHEMA")
    return j["data"]


def account():
    s = cli("auth", "status")
    if not s.get("credentialAvailable") or not s.get("storedAt"):
        raise RuntimeError("CREDENTIALS_REQUIRED")
    return digest(pick(s, "profile", "maskedSid", "storedAt"))[:24]


def fetch(url):
    with urlopen(url, timeout=14) as r:
        if "cas.sustech.edu.cn" in r.url:
            raise PermissionError("LOGIN")
        data = r.read(5_000_001)
        if len(data) > 5_000_000:
            raise ValueError("OVERSIZE")
        return data.decode("utf-8-sig")


def plain(s):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", s or "")).split())


def notice(url):
    page = fetch(url)
    m = re.search(
        r'<h5[^>]*>(.*?)</h5>.*?class="data"[^>]*>(.*?)</div>.*?class="text[^"]*"[^>]*>(.*?)(?:<!--上一篇|class="defaPrevNextpage")',
        page,
        re.DOTALL,
    )
    if not m:
        raise ValueError("TAO_FORMAT")
    title, stamp, body = m.groups()
    published = date.fromisoformat(plain(stamp).replace(".", "-")).isoformat()
    links = sorted(
        {
            urljoin(url, html.unescape(v))
            for v in re.findall(r'(?:href|src)=["\x27]([^"\x27]+)', body)
            if urljoin(url, v).startswith("https://tao.sustech.edu.cn/uploads/")
        }
    )
    return {
        "id": url,
        "url": url,
        "title": plain(title),
        "published": published,
        "summary": plain(body)[:160],
        "attachments": links,
        "revision": digest(plain(body)),
    }


def tao():
    page = fetch(TAO)
    links = list(
        dict.fromkeys(
            urljoin(TAO, x)
            for x in re.findall(
                r'href=["\x27]((?:https://tao.sustech.edu.cn)?/tongzhigonggao/\d+)/?["\x27]',
                page,
            )
        )
    )
    if not links:
        raise ValueError("TAO_LIST")
    items = []
    failed = []
    with ThreadPoolExecutor(2) as pool:
        jobs = {url: pool.submit(notice, url) for url in links}
        for url, job in jobs.items():
            try:
                items.append(job.result())
            except PermissionError:
                block = page.split("/tongzhigonggao/" + url.split("/")[-1] + '"', 1)[
                    1
                ].split("</a>", 1)[0]
                dd, ym, _title = plain("<a " + block).split(" ", 2)
                stamp = date.fromisoformat(ym.replace(".", "-") + "-" + dd).isoformat()
                items.append(
                    {
                        "id": url,
                        "url": url,
                        "published": stamp,
                        "title": plain(
                            re.search("<h5>(.*?)</h5>", block, re.DOTALL)[1]
                        ),
                        "detail": "login_required",
                    }
                )
            except Exception:  # noqa: BLE001 - isolate malformed notices
                failed.append(url)
    return items, {
        "expected": len(links),
        "failed": failed,
        "scope": "homepage",
        "restricted": sum("detail" in x for x in items),
    }


def calendar(term):
    year = int(term[:4]) + (term[-1] != "1")
    data = cli("calendar", "terms", "--year", str(year))
    t = next(t for t in data["terms"] if t["semester"]["value"] == term)
    holidays = json.loads(fetch(f"{CAL}{year}/general.json"))["holidays"]
    return [
        dict(
            id=term,
            title=t["humanName"],
            url=CAL,
            holidays=holidays,
            **pick(
                t,
                "teachingStart",
                "teachingEnd",
                "start",
                "end",
                "extraBreaks",
                "compensatories",
            ),
        )
    ], {}


def tis(kind, term):
    args = ["--semester", term, "--all"] if kind == "schedule" else []
    d = cli("tis", kind, *args)
    records = d["entries" if args else "exams"]
    if len(records) != d["total"]:
        raise ValueError("TIS_COUNT")
    rows = []
    for x in records:
        if args:
            key = [x["rwh"] or x["courseName"], x["key"]]
            row = dict(
                title=x["courseName"],
                **pick(
                    x, "day", "weeks", "room", "periodStart", "periodEnd", "teacher"
                ),
            )
        else:
            key = [x["code"] or x["name"], x["type"]]
            row = dict(
                title=x["name"],
                **pick(
                    x, "date", "time", "room", "building", "code", "type", "semester"
                ),
            )
        rows.append(dict(id=digest(key)[:24], url=TIS, **row))
    groups = {}
    for row in rows:
        groups.setdefault(row["id"], []).append(row)
    for matches in groups.values():
        for index, row in enumerate(
            sorted(matches, key=lambda x: (x.get("weeks", []), dump(x)))
        ):
            if index:
                row["id"] += ":" + str(index)
    return rows, {}


def bb(kind):
    args = {
        "courses": [],
        "announcements": ["--days", "30"],
        "assignments": ["--with-attempts"],
    }[kind]
    d = cli("bb", kind, *args)
    if kind == "courses":
        return [
            {
                "id": x["id"],
                "title": x["name"],
                "code": x["courseCode"],
                "availability": x["availability"],
                "url": BB,
            }
            for x in d["courses"]
        ], {"expected": d["total"]}
    meta = {
        "expected": d["coursesMatched"],
        "scanned": d["coursesScanned"],
        "partial": d["partial"],
        "failed": [
            pick(f, "stage", "courseId", "courseCode", "columnId", "code", "status")
            for f in d["failures"]
        ],
    }
    rows = []
    for x in d[kind]:
        course = x.get("courseId") or "system"
        base = {
            "course": x.get("courseName", ""),
            "code": x.get("courseCode", ""),
            "courseId": course,
            "url": BB + "ultra/courses/" + course + "/outline"
            if course != "system"
            else BB,
        }
        if kind == "assignments":
            a = x["assignment"]
            attempts = x.get("attemptSummary") or {}
            due = a["grading"].get("due")
            if due:
                due = datetime.fromisoformat(due).astimezone(TZ).isoformat()
            row = {
                "id": course + ":" + a["id"],
                "title": a["title"],
                "due": due,
                "state": attempts.get("state", "unknown"),
                "attempts": attempts.get("totalAttempts"),
                "lastSubmission": attempts.get("latestSubmissionDate"),
                "availability": a.get("availability"),
                "contentId": a.get("contentId"),
            }
        else:
            body = plain(x.get("body"))
            row = {
                "id": course + ":" + x["id"],
                "title": x["title"],
                "summary": body[:160],
                "revision": digest(body),
                "published": x["created"],
                "modified": x.get("modified"),
            }
        rows.append({**base, **row})
    if kind == "assignments":
        pending = [
            pick(r, "courseId", "contentId", "id", "title")
            for r in rows
            if r["state"] == "unknown"
            and any(
                f.get("stage") == "attempts"
                and f.get("status") == 404
                and f.get("courseId") == r["courseId"]
                and str(f.get("columnId")) == r["id"].split(":")[-1]
                for f in meta["failed"]
            )
        ]
        if pending:
            try:
                proc = subprocess.run(
                    ["node", str(Path(__file__).with_name("resolve.mjs"))],
                    input=dump(pending).encode(),
                    capture_output=True,
                    timeout=120,
                    check=False,
                )
                resolved = json.loads(proc.stdout) if not proc.returncode else {}
            except (subprocess.TimeoutExpired, OSError, ValueError):
                resolved = {}
            if not resolved:
                meta["verificationFailed"] = True
            for r in rows:
                if r["state"] != "unknown":
                    continue
                reason = resolved.get(r["id"], {}).get("reason", "unconfirmed")
                r["evidence"] = reason
                r["verification"] = pick(
                    resolved.get(r["id"], {}), "visibility", "gradeView", "receipt"
                )
                if reason == "empty_individual_form":
                    r.update(state="not_attempted", attempts=0)
            meta["crossCheck"] = {
                field: dict(
                    Counter(
                        r.get("verification", {}).get(field, "unavailable")
                        for r in rows
                        if r["state"] == "unknown"
                    )
                )
                for field in ("visibility", "gradeView", "receipt")
            }
            meta["diagnostics"] = {
                k: sum(x.get("evidence") == k for x in rows)
                for k in sorted({x["evidence"] for x in rows if "evidence" in x})
            }
        meta.update(
            unknown=sum(r["state"] == "unknown" for r in rows),
            affectedCourses=len({f.get("courseId") for f in meta["failed"]}),
            undated=sum(not r["due"] for r in rows),
        )
    return rows, meta


def database(path):
    if isinstance(path, Path):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if isinstance(path, Path) and CFG.get("encrypted"):
        from .storage import encrypted

        if path.exists():
            raise RuntimeError("EXISTING_PLAINTEXT")
        db = encrypted(path.with_suffix(".cipher"))
    else:
        if isinstance(path, Path) and path.with_suffix(".cipher").exists():
            raise RuntimeError("CIPHER_REQUIRED")
        db = sqlite3.connect(path, timeout=8)
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version not in (0, 1):
        db.close()
        raise RuntimeError("SCHEMA")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS item(src TEXT,k TEXT,payload TEXT,missing INTEGER,PRIMARY KEY(src,k));
    CREATE TABLE IF NOT EXISTS status(src TEXT PRIMARY KEY,meta TEXT);
    CREATE TABLE IF NOT EXISTS change(seq INTEGER PRIMARY KEY,stamp TEXT,src TEXT,kind TEXT,payload TEXT);
    """)
    if version == 0:
        db.execute("PRAGMA user_version=1")
    return db


def classify(before, after):
    if after.get("cancelled") is True:
        return "cancelled"
    if any(
        before.get(k) != after.get(k)
        for k in ("due", "date", "time", "weeks", "periodStart", "periodEnd")
    ):
        return "rescheduled" if after.get("due", True) else "review"
    if before.get("state") != after.get("state"):
        return (
            "review"
            if after.get("state") in ("mixed", "other", "unknown")
            else "submission_changed"
        )
    return "updated"


def apply(db, src, result, stamp):
    prior = db.execute("SELECT meta FROM status WHERE src=?", (src,)).fetchone()
    prev = json.loads(prior[0]) if prior else {}
    if isinstance(result, str):
        return dict(prev, status="failed", error=result, checked=stamp, written=0)
    rows, info = result
    records = {r["id"]: r for r in rows}
    if len(records) != len(rows):
        raise ValueError("DUPLICATE_ID")
    old = {
        k: (json.loads(p), m)
        for k, p, m in db.execute(
            "SELECT k,payload,missing FROM item WHERE src=?", (src,)
        )
    }
    partial = bool(
        info.get("partial")
        or info.get("failed")
        or info.get("expected") != info.get("scanned", len(rows))
        and "expected" in info
    )

    def event(kind, row, was=None):
        payload = pick(
            row, "title", "id", "url", "code", "course", "published", "due", "state"
        )
        if was:
            payload["diff"] = {
                k: [was.get(k), row.get(k)]
                for k in sorted(set(row) | set(was))
                if was.get(k) != row.get(k) and k not in ("summary", "attachments")
            }
        db.execute(
            "INSERT INTO change(stamp,src,kind,payload) VALUES(?,?,?,?)",
            (stamp, src, kind, dump(payload)),
        )

    count = 0
    for k, row in records.items():
        before, missing = old.get(k, (None, 0))
        if (
            row.get("state") == "unknown"
            and before
            and (before.get("state") != "unknown" or "lastKnownState" in before)
        ):
            row["lastKnownState"] = before.get("lastKnownState", before["state"])
        if before == row and not missing:
            continue
        if prev.get("last_read"):
            if not before:
                event("added", row)
            elif missing and src not in ("tao", "announcements"):
                event("returned", row, before)
            elif src == "assignments" and all(
                before.get(k) == row.get(k)
                for k in (set(row) | set(before)) - {"verification"}
            ):
                pass
            elif before != row and not (
                row.get("evidence")
                and before.get("state") == "unknown"
                and "evidence" not in before
                and all(
                    before.get(k) == row.get(k)
                    for k in (set(row) | set(before))
                    - {
                        "state",
                        "attempts",
                        "evidence",
                        "lastKnownState",
                        "verification",
                    }
                )
            ):
                event(classify(before, row), row, before)
        db.execute("INSERT OR REPLACE INTO item VALUES(?,?,?,0)", (src, k, dump(row)))
        count += 1
    # On a partial read, only retire rows from fully enumerated course buckets.
    blocked = {
        f.get("courseId")
        for f in info.get("failed", [])
        if isinstance(f, dict) and f.get("stage") == "assignments"
    }
    can_compare = (
        src == "assignments"
        and info.get("scanned") == info.get("expected")
        and bool(info.get("failed"))
        and all(
            f.get("stage") in ("attempts", "assignments") and f.get("courseId")
            for f in info["failed"]
        )
    )
    if not partial or can_compare:
        for k in old.keys() - records.keys():
            if partial and old[k][0].get("courseId") in blocked:
                continue
            row, missing = old[k]
            if missing:
                continue
            # A rolling list ageing out is not evidence of cancellation.
            if src not in ("tao", "announcements"):
                event("missing_review", row)
            db.execute("UPDATE item SET missing=1 WHERE src=? AND k=?", (src, k))
            count += 1
    return dict(
        info,
        status="partial" if partial else "ok",
        checked=stamp,
        last_read=stamp,
        last_complete=prev.get("last_complete") if partial else stamp,
        total=len(rows),
        retained=len(
            [
                k
                for k in old.keys() - records.keys()
                if not old[k][1]
                and (not can_compare or old[k][0].get("courseId") in blocked)
            ]
        )
        if partial
        else 0,
        written=count,
    )


def commit(db, batch):
    stamp = now()
    with db:
        start = db.execute("SELECT coalesce(max(seq),0) FROM change").fetchone()[0]
        for src, result in batch.items():
            meta = apply(db, src, result, stamp)
            db.execute("INSERT OR REPLACE INTO status VALUES(?,?)", (src, dump(meta)))
    return start


def capture(fn, *args):
    try:
        return fn(*args)
    except RuntimeError as e:
        return str(e) if re.fullmatch("[A-Z_0-9]+", str(e)) else "CLI_ERROR"
    except Exception as e:  # noqa: BLE001 - isolate upstream failures
        return type(e).__name__


def service(system, term):
    names = (
        ["schedule", "exams"]
        if system == "tis"
        else ["courses", "announcements", "assignments"]
    )
    auth = capture(cli, "auth", "check", "--service", system)
    if isinstance(auth, str) or not auth.get("authenticated"):
        return dict.fromkeys(names, auth if isinstance(auth, str) else "LOGIN_REQUIRED")
    data = {}
    for name in names:
        data[name] = capture(tis, name, term) if system == "tis" else capture(bb, name)
        if isinstance(data[name], str) and "CHALLENGE" in data[name]:
            for other in names:
                data.setdefault(other, "LOGIN_REQUIRED")
            break
    if system == "bb" and not isinstance(data["courses"], str):
        for name in names[1:]:
            if not isinstance(data[name], str) and data[name][1]["expected"] != len(
                data["courses"][0]
            ):
                data[name][1]["partial"] = True
    return data


def sync(db, term, who, only="all"):
    with db:
        db.execute("BEGIN IMMEDIATE")
        batch = {}
        with ThreadPoolExecutor(3) as pool:
            a = pool.submit(capture, tao) if only in ("all", "tao") else None
            b = pool.submit(capture, calendar, term) if only in ("all", "tis") else None
            if only in ("all", "tis"):
                batch = service("tis", term)
            if only == "all" and any(
                isinstance(x, str) and "CHALLENGE" in x for x in batch.values()
            ):
                batch.update(
                    dict.fromkeys(
                        ["courses", "announcements", "assignments"], "LOGIN_REQUIRED"
                    )
                )
            elif only in ("all", "bb"):
                batch.update(service("bb", term))
            if a:
                batch["tao"] = a.result()
            if b:
                batch["calendar"] = b.result()
        if account() != who:
            raise RuntimeError("ACCOUNT_CHANGED")
        return commit(db, batch)


def coverage(db):
    return {s: json.loads(m) for s, m in db.execute("SELECT src,meta FROM status")}


def get(db, src):
    return [
        json.loads(p)
        for (p,) in db.execute(
            "SELECT payload FROM item WHERE src=? AND missing=0", (src,)
        )
    ]


def default_term(day):
    year = day.year if day.month >= 9 else day.year - 1
    season = 1 if day.month >= 9 or day.month == 1 else (3 if day.month >= 7 else 2)
    return f"{year}-{year + 1}-{season}"


def current_course(course, term):
    y = int(term[:4]) + (term[-1] != "1")
    season = {"1": "fall|autumn|秋", "2": "spring|春", "3": "summer|夏"}[term[-1]]
    return bool(
        re.search(
            str(y) + r".{0,12}(?:" + season + r")|(?:" + season + r").{0,12}" + str(y),
            course,
            re.IGNORECASE,
        )
    )


def tasks(
    db,
    start,
    end,
    term,
    course="",
    all_terms=False,
    history=False,
    include_dismissed=False,
):
    items = []
    from .review import assessment, ignored

    for x in assessment(get(db, "assignments"), term, ignored(db)):
        if x["dismissed"] and not include_dismissed:
            continue
        if not (history or all_terms or course) and x["validity"] == "historical":
            continue
        if course and course.casefold() not in (
            x["code"].casefold(),
            x["course"].casefold(),
        ):
            continue
        due = x["due"]
        if due and not history and not start <= due[:10] < end:
            continue
        if not due and not (all_terms or course or current_course(x["course"], term)):
            continue
        x["kind"] = "assignment"
        x["termHint"] = (
            "matches_title" if current_course(x["course"], term) else "unverified"
        )
        x["needsReview"] = not x["dismissed"] and x["state"] in (
            "other",
            "unknown",
            "mixed",
            "not_attempted",
            "in_progress",
        )
        x["category"] = (
            "submitted"
            if x["state"] in ("submitted", "completed")
            else ("overdue" if due and due < now() else "pending")
            if x["state"] == "not_attempted"
            else "unknown"
        )
        items.append(x)
    return sorted(items, key=lambda x: (x["due"] or "z", x["course"], x["title"]))


def classes(day, cal, rows):
    stamp = str(day)
    if not cal["teachingStart"] <= stamp <= cal["teachingEnd"]:
        return []
    shift = next((x for x in cal.get("compensatories", []) if x["date"] == stamp), None)
    if not shift and (
        stamp in cal.get("extraBreaks", [])
        or any(h["start"] <= stamp <= h["end"] for h in cal["holidays"])
    ):
        return []
    first = date.fromisoformat(cal["teachingStart"])
    week = (day - first).days + first.weekday()
    week = week // 7 + 1
    weekday = day.isoweekday()
    if shift:
        weekday = [
            "Monday",
            "Tuesday",
            "Wednesday",
            "Thursday",
            "Friday",
            "Saturday",
            "Sunday",
        ].index(shift["workday"]) + 1
        if shift.get("weekType") in ("odd", "even") and week % 2 != int(
            shift["weekType"] == "odd"
        ):
            week += 1
    return [
        dict(x, kind="class", date=stamp, week=week, makeup=bool(shift))
        for x in rows
        if x.get("day") == weekday and week in x["weeks"]
    ]


def brief(db, start, days, term, warnings):
    end = start + days * DAY
    items = [
        dict(x, kind="exam")
        for x in get(db, "exams")
        if str(start) <= x["date"] < str(end)
    ]
    calendar_rows = get(db, "calendar")
    if calendar_rows:
        cal = calendar_rows[0]
        if str(start) < cal["start"] or str(end - DAY) > cal["end"]:
            warnings.append("部分日期超出当前学期，课表只覆盖所选学期。")
        rows = get(db, "schedule")
        for i in range(days):
            items += classes(start + i * DAY, cal, rows)
    else:
        warnings.append("缺少校历，暂不展开课表。")
    items.extend(x for x in tasks(db, str(start), str(end), term) if x["due"])
    return sorted(
        items, key=lambda x: (x.get("date") or x["due"][:10], x.get("periodStart", 99))
    )


def changes(db, seq, since):
    return [
        dict(json.loads(data), seq=n, stamp=t, source=s, kind=k)
        for n, t, s, k, data in db.execute(
            "SELECT * FROM change WHERE seq>? AND stamp>=? ORDER BY seq", (seq, since)
        )
    ]


def main():
    p = argparse.ArgumentParser(description="南科大教学助手 | 只读查询、本机同步")
    p.add_argument(
        "action",
        choices=[
            "sync",
            "brief",
            "tasks",
            "updates",
            "changes",
            "status",
            "courses",
            "schedule",
            "exams",
        ],
    )
    p.add_argument("--date", type=date.fromisoformat, default=datetime.now(TZ).date())
    p.add_argument("--term", default=configured_term())
    p.add_argument("--days", type=int, default=14)
    p.add_argument("--course", default="")
    p.add_argument("--all-terms", action="store_true")
    p.add_argument("--category", choices=["submitted", "pending", "overdue", "unknown"])
    p.add_argument(
        "--attention", choices=["action", "done", "archive", "dismissed", "review"]
    )
    p.add_argument(
        "--state",
        choices=[
            "unknown",
            "other",
            "in_progress",
            "mixed",
            "submitted",
            "completed",
            "not_attempted",
        ],
    )
    p.add_argument("--history", action="store_true")
    p.add_argument("--since", type=date.fromisoformat)
    p.add_argument("--after", type=int, default=0)
    p.add_argument("--only", choices=["all", "bb", "tis", "tao"], default="all")
    p.add_argument("--refresh", action="store_true")
    p.add_argument("--json", action="store_true")
    args = p.parse_args()
    if not re.fullmatch(r"\d{4}-\d{4}-[123]", args.term) or not 1 <= args.days <= 366:
        p.error("term/days")
    who = account()
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = database(ROOT / (who + "-" + args.term + ".sqlite"))
    action = args.action
    cursor = args.after
    if action == "sync" or args.refresh or not coverage(db):
        n = sync(db, args.term, who, args.only)
        if action == "sync":
            cursor = n
    db.execute("BEGIN")
    meta = coverage(db)
    warnings = ["邮件与离线 OJ 回执请查 links。BB 查询覆盖所有可见学期。"]
    required = {
        "exams": ["exams"],
        "schedule": ["schedule"],
        "brief": ["calendar", "schedule", "exams", "assignments"],
        "updates": ["tao", "announcements"],
        "tasks": ["assignments"],
        "courses": ["courses"],
    }.get(action, [])
    missing = [src for src in required if src not in meta]
    for source in missing:
        service_name = (
            "tis"
            if source in ("calendar", "exams", "schedule")
            else "tao"
            if source == "tao"
            else "bb"
        )
        warnings.append(
            f"{source} 未同步，空结果不代表没有记录。请运行 companion sync --only {service_name}"
        )
    for src, m in meta.items():
        if m["status"] != "ok":
            warnings.append(
                f"{src} {m['status']} · {m.get('error') or str(len(m.get('failed', []))) + ' 项失败'}，缺失或缓存数据需复核。"
            )
        if m.get("restricted"):
            warnings.append(
                f"教学部有 {m['restricted']} 条详情需登录，仅收录公开信息。"
            )
        if datetime.now(TZ) - datetime.fromisoformat(m["checked"]) > timedelta(hours=6):
            warnings.append(f"{src} 快照已超过 6 小时，可使用 --refresh 更新。")
        if m.get("retained"):
            warnings.append(f"{src} 保留了 {m['retained']} 条本轮未核实的记录。")
    if meta.get("assignments", {}).get("diagnostics"):
        from .review import assessment, ignored

        counts = Counter(
            x["attention"]
            for x in assessment(get(db, "assignments"), args.term, ignored(db))
            if x["state"] == "unknown"
        )
        meta["assignments"]["unknownAttention"] = dict(counts)
        if meta["assignments"].get("verificationFailed"):
            warnings.append("BB 辅助核验失败，不能据此判断是否已交。")
        warnings.append(
            f"BB 复核后仍有 {meta['assignments']['unknown']} 条状态未知。缓存中历史 {counts['archive']}，待复核 {counts['review']}，已忽略 {counts['dismissed']}。"
        )
    start = args.date
    since = str(args.since or start - (args.days - 1) * DAY)
    if args.only != "all" and action != "sync" and not args.refresh:
        p.error("--only requires sync or --refresh")
    if args.term != default_term(datetime.now(TZ).date()):
        warnings.append("TIS 考试只返回当前发布数据，历史学期不可据此推断。")
    if action == "tasks":
        if args.attention in {"archive", "dismissed"}:
            args.history = args.all_terms = True
        items = tasks(
            db,
            str(start),
            str(start + args.days * DAY),
            args.term,
            args.course,
            args.all_terms,
            args.history or args.category == "overdue",
            args.history,
        )
        if args.category == "overdue" and not args.history:
            items = [x for x in items if x["validity"] != "historical"]
        if args.attention:
            items = [x for x in items if x["attention"] == args.attention]
        if args.state:
            items = [x for x in items if x["state"] == args.state]
        if args.category:
            items = [x for x in items if x["category"] == args.category]
        if not (args.course or args.all_terms):
            warnings.append(
                "无期限作业按标题匹配本学期，--all-terms 可显示所有学期的无期限项。"
            )
    elif action == "brief":
        items = brief(db, start, args.days, args.term, warnings)
        warnings.append("简报按自然日含当天已结束事项，无截止时间的项目另见 tasks。")
    elif action == "updates":
        items = []
        for src in ("tao", "announcements"):
            for row in get(db, src):
                t = row.get("modified") or row["published"]
                if "T" in t:
                    t = datetime.fromisoformat(t).astimezone(TZ).isoformat()
                if since <= t[:10] <= str(start):
                    items.append(dict(row, source=src, sortDate=t))
        items.sort(key=lambda x: x["sortDate"], reverse=True)
        warnings.append(
            "BB 公告覆盖最近 30 天，教学部覆盖通知首页。公告内容不自动改写作业截止时间。"
        )
    elif action in ("sync", "changes"):
        items = changes(db, cursor, str(args.since or ""))
    elif action == "status":
        items = []
    else:
        items = sorted(get(db, action), key=lambda x: x.get("date", x["title"]))
    result = {
        "action": action,
        "term": args.term,
        "as_of": max(m["checked"] for m in meta.values()),
        "cursor": db.execute("SELECT coalesce(max(seq),0) FROM change").fetchone()[0],
        "coverage": meta,
        "missingSources": missing,
        "complete": all(
            meta.get(s, {}).get("status") == "ok" for s in (required or meta)
        ),
        "warnings": warnings,
        "items": items,
        "sources": {"tis": TIS, "bb": BB, "tao": TAO, "calendar": CAL},
    }
    db.close()
    if action in ("brief", "tasks"):
        result["dated_tasks"] = sum(bool(x.get("due")) for x in items)
        result["undated_tasks"] = sum(
            x.get("kind") == "assignment" and not x.get("due") for x in items
        )
    if args.json:
        print(dump(result))
        return
    print(args.term, result["as_of"], action, len(items), "cursor", result["cursor"])
    if action in ("sync", "status"):
        for src, v in meta.items():
            print(
                src,
                v["status"],
                "记录",
                v.get("total", "?"),
                "写入",
                v["written"],
                "读取于",
                v.get("last_read", "-"),
            )
    for r in items:
        if r.get("kind") == "class" or action == "schedule":
            print(
                f"周{r.get('day')} 第{r.get('periodStart')}-{r.get('periodEnd')}节",
                end=" ",
            )
        print(
            " · ".join(
                str(r[k])
                for k in (
                    "seq",
                    "kind",
                    "date",
                    "time",
                    "published",
                    "code",
                    "title",
                    "room",
                    "state",
                    "attention",
                    "validity",
                    "visibility",
                    "due",
                    "detail",
                )
                if r.get(k)
            ),
            "无期限" if r.get("kind") == "assignment" and not r["due"] else "",
        )
        if r.get("diff"):
            print(" ", dump(r["diff"]))
        if action == "updates":
            print(" ", r["url"])
    for w in warnings:
        print("!", w)


if __name__ == "__main__":
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except (RuntimeError, sqlite3.Error, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__)
