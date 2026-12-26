"""Keep only field fingerprints in the association baseline."""

import json

from . import campus as c

FIELDS = ("bb", "oj", "mail", "local", "announcements")


def signature(row):
    return {name: c.digest(row[name]) for name in FIELDS if row.get(name)}


def record(db, rows, scope, available):
    changes = []
    with db:
        db.execute("BEGIN IMMEDIATE")
        prior = dict(db.execute("SELECT k,payload FROM state5"))
        for key in sorted(set(prior) | set(rows)):
            if not scope(key):
                continue
            row = rows.get(key)
            old = json.loads(prior.get(key, "{}"))
            was = old.get("fingerprints", signature(old))
            current = signature(row or {})
            uncertain = [f for f in was if f not in current and not available(key, f)]
            if uncertain:
                if row is not None:
                    row["flags"].append("source_unavailable")
                changes.append({"key": key, "fields": uncertain, "kind": "unverified"})
                continue
            if row is None:
                if old.get("missing"):
                    continue
                kind = "missing_review"
            elif old.get("missing"):
                kind = "returned"
            else:
                kind = "updated" if old else "added"
            fields = [f for f in FIELDS if was.get(f) != current.get(f)]
            if prior and (fields or kind == "returned"):
                event = {"key": key, "fields": fields, "kind": kind}
                changes.append(event)
                db.execute(
                    "INSERT INTO history5(stamp,k,fields) VALUES(?,?,?)",
                    (c.now(), key, c.dump(event)),
                )
            db.execute(
                "INSERT OR REPLACE INTO state5 VALUES(?,?)",
                (
                    key,
                    c.dump(
                        {
                            "missing": row is None,
                            "fingerprints": was if row is None else current,
                        }
                    ),
                ),
            )
    return changes


def history(db, scope):
    out = []
    for n, ts, k, f in db.execute("SELECT * FROM history5 ORDER BY seq DESC"):
        if scope(k):
            event = json.loads(f)
            if isinstance(event, list):
                event = {"fields": event, "kind": "updated"}
            out.append(dict(event, seq=n, time=ts, key=k))
            if len(out) == 10:
                break
    return out
