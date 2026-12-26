"""Semester-scoped evidence for local work, OJ receipts, Blackboard and mail."""

import argparse
import email.policy
import getpass
import hashlib
import imaplib
import json
import re
import ssl
from datetime import datetime
from email.parser import BytesHeaderParser
from email.utils import parsedate_to_datetime
from pathlib import Path

from . import campus as c
from . import tracking
from .privacy import scrub
from .settings import BASE, MAIL, OJ, require_mail, window
from .settings import COURSES as SETTINGS

TERM = c.configured_term()
START, END = window(TERM)
COURSES = {code: opts.get("folder", code) for code, opts in SETTINGS.items()}
ALIASES = {code: opts.get("aliases", []) for code, opts in SETTINGS.items()}
YEAR = int(TERM[:4]) + (TERM[-1] != "1")
SEASON = {"1": "fall", "2": "spring", "3": "summer"}[TERM[-1]]
PATTERNS = {
    "project": r"project|项目",
    "lab": r"lab|practice|实验",
    "assignment": r"assignment|hw|作业",
}


def task(code, text):
    title = text.lower().replace("poject ", "project ")
    rule = SETTINGS.get(code, {}).get("style", "generic")
    if rule == "network":
        pair = re.search(r"lab\s*assignment\s*(\d+)", title)
        if pair:
            return "labassignment" + pair[1]
        if re.search(r"project|项目", title) and not re.search(
            r"(project|项目)\s*\d", title
        ):
            return "project1"
    if "research report" in title:
        return "report1"
    for label, expr in PATTERNS.items():
        m = re.search(
            r"(?<![a-z])(?:"
            + expr
            + r")\s*[-_#]?\s*(\d{1,2}(?:\s*&\s*\d{1,2})?)(?!\d)",
            title,
        )
        if m:
            if rule == "network" and label == "assignment":
                label = "hw"
            return label + re.sub(r"\s", "", m[1])
    if re.search("presentation|slides", title) and (
        rule == "presentation"
        or re.search("paper presentation|slides|slide submission|ppt|汇报", title)
    ):
        return "presentation"
    return None


def match_reason(code, subject):
    pattern = re.sub(r"(?<=[A-Z])(?=\d)", "[ -]?", re.escape(code))
    if re.search(r"(?<![a-z0-9])" + pattern + r"(?![a-z0-9])", subject, re.I):
        return "code"
    for alias in ALIASES.get(code, []):
        if alias.casefold() not in subject.casefold():
            continue
        if re.search(
            re.escape(alias)
            + r"\s*(?:[:：】\]]|fall|autumn|spring|summer|[0-9]+班|课程|作业|考试|实验|项目|汇报|[（(]|assignment|lab|project|exam)",
            subject,
            re.I,
        ):
            return "course_context"
    return "weak_alias"


def course(subject):
    found = []
    for code in COURSES:
        pattern = re.escape(code)
        pattern = re.sub(r"(?<=[A-Z])(?=\d)", "[ -]?", pattern)
        if re.search(
            r"(?<![a-z0-9])" + pattern + r"(?![a-z0-9])", subject, re.I
        ) or any(
            alias.casefold() in subject.casefold() for alias in ALIASES.get(code, [])
        ):
            found.append(code)
    return found[0] if len(found) == 1 else None


def stamp(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def safe(p):
    return (
        BASE is not None
        and p.is_relative_to(BASE)
        and p.resolve().is_relative_to(BASE.resolve())
        and not p.is_symlink()
        and not p.is_junction()
    )


def local(only="", task_id=""):
    result = {}
    if not BASE:
        return result
    for code, folder in COURSES.items():
        if only and code != only:
            continue
        root = BASE / folder
        if not root.is_dir() or not safe(root):
            continue
        for p in root.iterdir():
            key = p.name.lower().removeprefix(folder.lower() + "_")
            if task_id and key != task_id:
                continue
            if not re.fullmatch(
                r"(?:labassignment|lab|project|assignment|report|hw)\d+(?:&\d+)?|presentation",
                key,
            ):
                continue
            if not safe(p) or not p.is_dir():
                continue
            folders = [p] + [
                p / x
                for x in ("submission", "report", "output", "final-version")
                if (p / x).is_dir() and safe(p / x)
            ]
            files = [
                f
                for d in folders
                for f in d.iterdir()
                if f.suffix.lower()
                in (".zip", ".ipynb", ".pptx", ".pdf", ".java", ".py", ".md")
                and f.is_file()
                and safe(f)
            ]
            artifacts = sorted(
                [
                    f
                    for f in files
                    if f.suffix.lower() in (".zip", ".pptx", ".ipynb")
                    and not re.search("starter|template|backup", f.name, re.IGNORECASE)
                ],
                key=lambda f: f.stat().st_mtime,
                reverse=True,
            )
            result[code, key] = {
                "path": str(p.relative_to(BASE)),
                "files": len(files),
                "candidateCount": len(artifacts),
                "candidates": [
                    re.sub(
                        r"\d{8,}(?:_[\u4e00-\u9fff]{2,4})?",
                        "[id]",
                        str(f.relative_to(p)),
                    )
                    for f in artifacts[:3]
                ],
            }
    return result


def hydro(text, sid, code):
    prefix = f"/d/{code.lower()}_{YEAR}{SEASON}/record/"
    records = {}
    for row in re.findall(r"<tr\b.*?</tr>", text, re.DOTALL | re.IGNORECASE):
        rid = re.search(re.escape(prefix) + r"([a-f0-9]{24})", row)
        title = c.plain(row)
        status = re.search(
            r"(\d+)\s+(Accepted|Compile Error|Wrong Answer|Time Limit Exceeded|Runtime Error|Memory Limit Exceeded|System Error|Partial Score)\s+P(\d+)\b",
            title,
        )
        when = re.search(r"[0-9]{4}-\d{1,2}-\d{1,2} \d{1,2}:\d\d:\d\d", title)
        if not (
            rid and status and when and re.search(r"\b" + re.escape(sid) + r"\b", title)
        ):
            continue
        if (
            not START
            <= datetime.strptime(when[0], "%Y-%m-%d %H:%M:%S").date().isoformat()
            < END
        ):
            continue
        records[rid[1]] = {
            "task": "project" + status[3],
            "status": status[2],
            "score": int(status[1]),
            "time": datetime.strptime(when[0], "%Y-%m-%d %H:%M:%S").isoformat(),
            "url": "https://oj.sqlab.fun" + prefix + rid[1],
        }
    return sorted(records.values(), key=lambda r: r["time"], reverse=True)


def compile_oj(sid, code):
    root = BASE / COURSES[code]
    opts = SETTINGS.get(code, {})
    file = root / opts.get("records", "OJ-test/records.html")
    if not safe(file) or not file.is_file():
        return {}
    rows = hydro(file.read_text(encoding="utf8", errors="replace"), sid, code)
    prefix = f"/d/{code.lower()}_{YEAR}{SEASON}/record/"
    details = {}
    for path in file.parent.glob("*record*.html"):
        if not safe(path):
            continue
        page = path.read_text(encoding="utf8", errors="replace")
        text = c.plain(re.sub(r"<(script|style).*?</\1>", "", page, flags=re.DOTALL))
        rid = re.search(r'rel="canonical" href="/record/([a-f0-9]{24})"', page)
        match = re.search(r"Submit By " + re.escape(sid) + r" Problem P(\d+)\b", text)
        stamp_match = re.search(
            r"Submit At (\d{4}-\d{1,2}-\d{1,2} \d{1,2}:\d\d:\d\d)", text
        )
        if not (
            rid
            and match
            and stamp_match
            and "QUOTA_REJECTED" in text
            and "No compiler executed" in text
        ):
            continue
        at = datetime.strptime(stamp_match[1], "%Y-%m-%d %H:%M:%S").isoformat()
        if not START <= at[:10] < END:
            continue
        url = "https://oj.sqlab.fun" + prefix + rid[1]
        details[url] = {
            "task": "project" + match[1],
            "status": "QUOTA_REJECTED",
            "compilerExecuted": False,
            "time": at,
            "url": url,
        }
    rows = sorted(
        [r for r in rows if r["url"] not in details] + list(details.values()),
        key=lambda r: r["time"],
        reverse=True,
    )
    out = {}
    for r in rows:
        v = out.setdefault(
            (code, r["task"]),
            {
                "source": "Hydro saved HTML",
                "latestObserved": r,
                "records": 0,
            },
        )
        v["records"] += 1
        if r["status"] == "Accepted":
            v.setdefault("accepted", r)
    for (_, task_name), entry in out.items():
        path = root / task_name / "submission.zip"
        archive = root / task_name / opts.get("archive", "accepted.zip")
        if opts.get("archive_note"):
            note = root / task_name / opts["archive_note"]
            if not (
                safe(note)
                and note.is_file()
                and entry.get("accepted", {}).get("url", "<unknown>")
                in note.read_text("utf8")
            ):
                continue
        if entry.get("accepted") and all(
            safe(x) and x.is_file() for x in [path, archive]
        ):
            entry["defaultEqualsArchive"] = stamp(path) == stamp(archive)
    return out


def network_oj(code):
    root = BASE / COURSES[code] / "project1"
    receipt = root / SETTINGS.get(code, {}).get("receipts", "tests/results")
    if not safe(receipt) or not receipt.is_dir():
        return {}
    records = []
    for f in receipt.glob("oj-submission-*.json"):
        if not safe(f):
            continue
        obj = json.loads(f.read_bytes())
        if obj.get("purpose") != "assessment" or not obj.get("jobs"):
            continue
        j = max(obj["jobs"], key=lambda x: x["attempt_no"])
        r = j.get("result") or {}
        if r.get("schema") != "cs305-student-project-summary-v1":
            continue
        records.append(
            {
                "id": obj["id"],
                "sha256": obj["sha256"],
                "time": obj["created_at"],
                "status": r.get("status")
                if j["status"] == "COMPLETED"
                else "unverified",
                "complete": r.get("assessment_complete"),
            }
        )
    if not records:
        return {}
    records = [r for r in records if START <= r["time"][:10] < END]
    if not records:
        return {}
    latest = max(records, key=lambda x: x["time"])
    path = root / "submission.zip"
    return {
        (code, "project1"): {
            "source": "Network saved receipt",
            "records": len(records),
            "latestObserved": latest,
            "defaultEqualsReceipt": stamp(path) == latest["sha256"]
            if path.is_file() and safe(path)
            else None,
        }
    }


def header(raw):
    msg = BytesHeaderParser(policy=email.policy.default).parsebytes(raw)
    title = " ".join(str(msg.get("subject", "")).split())[:1024]
    code = course(title)
    if not code:
        return None
    try:
        day = (
            parsedate_to_datetime(str(msg["Date"])).astimezone(c.TZ).date().isoformat()
        )
    except (ValueError, TypeError, OverflowError):
        return None
    if not START <= day < END:
        return None
    return {
        "id": c.digest(str(msg.get("Message-ID") or [title[:250], day])),
        "code": code,
        "title": title,
        "matchReason": match_reason(code, title),
        "date": day,
        "task": task(code, title),
        "reviewDate": bool(
            re.search(
                "延期|改期|提前|延迟|extend|postpone|reschedul", title, re.IGNORECASE
            )
        ),
    }


def imap_day(value):
    t = datetime.fromisoformat(value)
    return (
        f"{t.day:02}-"
        + "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[t.month - 1]
        + f"-{t.year}"
    )


def imap_headers(address):
    if not re.fullmatch(
        r"[\w.+-]+@(?:mail\.)?sustech\.edu\.cn", address, re.IGNORECASE
    ):
        raise ValueError("School address required")
    with imaplib.IMAP4_SSL(
        "imap.exmail.qq.com", 993, ssl_context=ssl.create_default_context(), timeout=20
    ) as mail:
        mail.login(address, getpass.getpass("School mail app password (hidden): "))
        if mail.select("INBOX", readonly=True)[0] != "OK":
            raise RuntimeError("INBOX")
        ok, nums = mail.uid(
            "search", None, "SINCE " + imap_day(START) + " BEFORE " + imap_day(END)
        )
        if ok != "OK":
            raise RuntimeError("SEARCH")
        ids = nums[0].split()
        for i in range(0, len(ids), 50):
            ok, rows = mail.uid(
                "fetch",
                b",".join(ids[i : i + 50]),
                "(BODY.PEEK[HEADER.FIELDS (DATE SUBJECT MESSAGE-ID)])",
            )
            if ok != "OK":
                raise RuntimeError("FETCH")
            for x in rows:
                if isinstance(x, tuple):
                    yield x[1]


def connect():
    who = c.account()
    db = c.database(c.ROOT / (who + "-" + TERM + ".sqlite"))
    db.executescript("""
    CREATE TABLE IF NOT EXISTS mail5(id TEXT PRIMARY KEY,payload TEXT);
    CREATE TABLE IF NOT EXISTS state5(k TEXT PRIMARY KEY,payload TEXT);
    CREATE TABLE IF NOT EXISTS history5(seq INTEGER PRIMARY KEY,stamp TEXT,k TEXT,fields TEXT);
    CREATE TABLE IF NOT EXISTS source5(k TEXT PRIMARY KEY,stamp TEXT,mode TEXT);
    """)
    return db


def import_visible(db, rows):
    """Import only date and subject pairs seen in the school inbox."""
    from email.message import EmailMessage
    from email.utils import format_datetime

    def headers():
        for row in rows:
            stamp = datetime.fromisoformat(row["date"]).date()
            msg = EmailMessage()
            msg["Date"] = format_datetime(
                datetime(stamp.year, stamp.month, stamp.day, 12, tzinfo=c.TZ)
            )
            msg["Subject"] = row["subject"]
            yield msg.as_bytes()

    return import_headers(db, headers(), "webmail_sample")


def import_headers(db, headers, mode):
    seen = matched = created = 0
    with db:
        for raw in headers:
            seen += 1
            item = header(raw)
            if item and item.get("matchReason") != "weak_alias":
                matched += 1
                prev = db.execute(
                    "SELECT payload FROM mail5 WHERE id=?", (item["id"],)
                ).fetchone()
                if (
                    prev
                    and len(json.loads(prev[0])["title"]) == 250
                    and item["title"].startswith(json.loads(prev[0])["title"])
                    and len(item["title"]) > 250
                ):
                    db.execute(
                        "UPDATE mail5 SET payload=? WHERE id=?",
                        (c.dump(item), item["id"]),
                    )
                created += db.execute(
                    "INSERT OR IGNORE INTO mail5 VALUES(?,?)",
                    (item["id"], c.dump(item)),
                ).rowcount
        db.execute("INSERT OR REPLACE INTO source5 VALUES('mail',?,?)", (c.now(), mode))
    return {"headers": seen, "matched": matched, "added": created}


def check_deadline(mail, bb):
    if len(bb) != 1 or not bb[0].get("due"):
        return
    title = mail["title"]
    hit = re.search(
        r"deadline.{0,60}?([A-Za-z]+) (\d{1,2}) at (\d{1,2}:\d\d) (AM|PM)\b",
        title,
        re.IGNORECASE,
    )
    if not hit:
        return
    try:
        due = datetime.fromisoformat(bb[0]["due"]).astimezone(c.TZ)
        dt = datetime.strptime(
            f"{due.year} {' '.join(hit.groups())}", "%Y %B %d %I:%M %p"
        ).replace(tzinfo=c.TZ)
    except ValueError:
        return
    if abs((dt - due).days) > 30:
        return
    mail["deadlineHint"] = dt.isoformat()
    mail["deadlineConflict"] = dt != due
    if dt != due:
        mail["reviewDate"] = True


def join_data(db, projects, oj):
    rows = {}

    def ensure(code, key):
        idx = code + "/" + key
        return rows.setdefault(
            idx,
            {
                "key": idx,
                "code": code,
                "task": key,
                "local": None,
                "bb": [],
                "announcements": [],
                "mail": [],
                "oj": None,
            },
        )

    for (code, key), data in projects.items():
        ensure(code, key)["local"] = data
    for (code, key), data in oj.items():
        ensure(code, key)["oj"] = data
    for r in c.get(db, "assignments"):
        code = r["code"]
        if code not in COURSES or not c.current_course(r["course"], TERM):
            continue
        due = r.get("due")
        key = task(code, r["title"])
        conflict = due and not START <= due[:10] < END
        if conflict or not key:
            key = "review-" + r["id"]
        entry = c.pick(
            r, "title", "due", "state", "evidence", "lastSubmission", "id", "url"
        )
        if conflict:
            entry["review"] = "out_of_term"
        if "donot submit" in r["title"].lower():
            entry["review"] = "not_submission_target"
        ensure(code, key)["bb"].append(entry)
    for r in c.get(db, "announcements"):
        code = r["code"]
        if code not in COURSES or not START <= r["published"][:10] < END:
            continue
        key = task(code, r["title"]) or "course"
        ensure(code, key)["announcements"].append(
            c.pick(r, "title", "published", "url")
        )
    for (payload,) in (
        db.execute("SELECT payload FROM mail5 ORDER BY id") if MAIL else []
    ):
        m = json.loads(payload)
        if m["code"] not in COURSES:
            continue
        m["matchReason"] = match_reason(m["code"], m["title"])
        m["task"] = (
            None if m["matchReason"] == "weak_alias" else task(m["code"], m["title"])
        )
        row = ensure(m["code"], m["task"] or "course")
        title = m["title"]
        prefix, sep, tail = title.partition(":")
        subject = tail.strip() if sep and course(prefix) == m["code"] else title
        m["bbAnnouncementMatches"] = [
            a["title"]
            for a in row["announcements"]
            if a["title"].strip() == subject.strip()
            or (len(a["title"]) > 32 and subject.startswith(a["title"].strip()))
        ]
        check_deadline(m, row["bb"])
        row["mail"].append(m)
    for row in rows.values():
        flags = []
        if any(m.get("matchReason") == "weak_alias" for m in row["mail"]):
            flags.append("weak_alias_review")
        if row["local"] and not row["bb"] and not row["oj"]:
            flags.append("local_only_no_submission_evidence")
        if row["bb"] and not row["local"]:
            flags.append("no_local_match")
        if any(
            x.get("review") or x["state"] not in ("submitted", "completed")
            for x in row["bb"]
        ):
            flags.append("review_bb")
        if any(x["reviewDate"] for x in row["mail"]):
            flags.append("review_mail_date")
        if row["oj"] and (
            row["oj"].get("defaultEqualsArchive") is False
            or row["oj"].get("defaultEqualsReceipt") is False
        ):
            flags.append("different_local_package")
        if len(row["bb"]) > 1:
            flags.append("multiple_bb_records")
        row["flags"] = flags
    return rows


def linked(opts):
    db = connect()
    try:
        if not c.coverage(db).get("assignments"):
            raise RuntimeError("SYNC_BB_FIRST")
        course_filter = (opts.get("course") or "").upper()
        task_filter = (opts.get("task") or "").lower()

        def scope(key):
            code, _, task_id = key.partition("/")
            return (
                code in COURSES
                and (not course_filter or code == course_filter)
                and (not task_filter or task_filter == task_id)
            )

        if opts.get("offset", 0) < 0:
            raise ValueError("offset")
        changed = []
        errors = []
        if opts.get("refresh") and OJ:
            sid = ""
            if any(
                a == "hydro" and (not course_filter or k == course_filter)
                for k, a in OJ.items()
            ):
                sid = c.cli("bb", "user")["userName"]
                if not re.fullmatch(r"\d{6,12}", sid):
                    raise RuntimeError("UNKNOWN_OWNER")
            for code, adapter in OJ.items():
                if course_filter and code != course_filter:
                    continue
                try:
                    data = (
                        compile_oj(sid, code)
                        if adapter == "hydro"
                        else network_oj(code)
                    )
                except (OSError, KeyError, ValueError, TypeError):
                    data = None
                if not data:
                    errors.append(code)
                    continue
                with db:
                    db.execute(
                        "INSERT OR REPLACE INTO source5 VALUES(?,?,?)",
                        (code, c.now(), c.dump(list(data.values()))),
                    )
        evidence = {}
        sources = {}
        for k, t, v in db.execute("SELECT * FROM source5"):
            if k != "mail" and course_filter and k != course_filter:
                continue
            if (k == "mail" and not MAIL) or (k != "mail" and k not in OJ):
                continue
            sources[k] = {"checked": t, "mode": v if k == "mail" else "saved_receipts"}
            if k != "mail":
                for entry in json.loads(v):
                    evidence[k, entry["latestObserved"].get("task", "project1")] = entry
        try:
            projects = local(course_filter, task_filter)
        except OSError:
            projects = {}
            errors.append("local")
        rows = {
            key: r for key, r in join_data(db, projects, evidence).items() if scope(key)
        }
        meta = c.coverage(db)

        def available(key, field):
            code = key.partition("/")[0]
            if field == "local":
                return (
                    BASE is not None
                    and "local" not in errors
                    and safe(BASE / COURSES[code])
                    and (BASE / COURSES[code]).is_dir()
                )
            if field == "oj":
                return code in OJ and code not in errors
            if field == "mail":
                return MAIL
            return (
                meta.get("assignments" if field == "bb" else field, {}).get("status")
                == "ok"
            )

        if opts.get("refresh"):
            changed = tracking.record(db, rows, scope, available)
        from .review import assessment, ignored

        details = {
            x["id"]: x for x in assessment(c.get(db, "assignments"), TERM, ignored(db))
        }
        for row in rows.values():
            for entry in row["bb"]:
                entry.update(
                    c.pick(
                        details.get(entry["id"], {}),
                        "attention",
                        "visibility",
                        "validity",
                        "reviewReasons",
                        "dismissed",
                    )
                )
            if row["bb"] and all(
                x.get("attention") in ("archive", "dismissed", "done")
                for x in row["bb"]
            ):
                row["flags"] = [f for f in row["flags"] if f != "review_bb"]
        items = [
            r
            for _, r in sorted(rows.items())
            if not opts.get("reviewOnly") or r["flags"]
        ]
        offset = opts.get("offset", 0)
        if offset < 0:
            raise ValueError("offset")
        limit = len(items) if opts.get("all") else offset + 60
        result = {
            "term": TERM,
            "warnings": []
            if COURSES
            else ["No course mappings. Configure [courses.CODE] in config.toml."],
            "sources": sources,
            "bb": c.pick(
                c.coverage(db)["assignments"], "last_read", "status", "unknown"
            ),
            "mailStatus": "headers_only" if "mail" in sources else "not_connected",
            "refreshFailed": errors,
            "ojMode": "saved_receipts_only",
            "projectCount": sum(bool(r["local"]) for r in items),
            "linkedBB": sum(bool(r["local"] and r["bb"]) for r in items),
            "changes": changed,
            "history": tracking.history(db, scope),
            "total": len(items),
            "items": items[offset:limit],
        }
        if limit < len(items):
            result["nextOffset"] = limit
        return result if opts.get("details") else scrub(result)
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--all", action="store_true")
    parser.add_argument(
        "--details",
        action="store_true",
        help="Private terminal only: include original titles and file names",
    )
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--course")
    parser.add_argument("--task")
    parser.add_argument("--eml", nargs="+", type=Path)
    parser.add_argument("--imap")
    parser.add_argument("--visible", type=Path)
    args = parser.parse_args()
    if args.eml or args.imap or args.visible:
        require_mail()
        if not COURSES:
            raise RuntimeError("NO_COURSES")
        db = connect()
        if args.visible:
            print(
                import_visible(
                    db, json.loads(args.visible.read_text(encoding="utf-8-sig"))
                )
            )
        elif args.imap:
            print(import_headers(db, imap_headers(args.imap), "imap"))
        else:

            def read_headers(paths):
                for p in paths:
                    if p.suffix.lower() != ".eml":
                        raise ValueError("EML only")
                    with p.open("rb") as f:
                        yield f.read(65536).split(b"\r\n\r\n", 1)[0]

            print(import_headers(db, read_headers(args.eml), "eml"))
        db.close()
    else:
        print(c.dump(linked(vars(args))))
