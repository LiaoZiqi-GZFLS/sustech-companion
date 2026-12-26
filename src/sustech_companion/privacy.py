"""Minimize data on the boundary between a local query and the client."""

import re


def scrub(data, context=""):
    if isinstance(data, list):
        return [scrub(v, context) for v in data]
    if isinstance(data, dict):
        return {
            k: scrub(v, k if k in ("mail", "local", "oj", "room") else context)
            for k, v in data.items()
            if k not in ("seat", "seatNumber", "seatNo", "candidates")
            and not (context == "local" and k == "path")
            and not (
                context == "mail"
                and k in ("title", "subject", "id", "bbAnnouncementMatches")
            )
            and not (
                context == "oj"
                and k
                in (
                    "url",
                    "sha256",
                    "sourcePath",
                    "id",
                    "source",
                    "snapshot",
                    "matchedArchive",
                    "archiveSha256",
                )
            )
        }
    if isinstance(data, str):
        if context == "room":
            data = re.split(
                r"座位(?:号)?|seat\s*(?:number|no\.?|#)?", data, flags=re.I
            )[0].strip()
        data = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[email]", data)
        return (
            re.sub(r"(?<![A-Za-z0-9])\d{8,12}(?![A-Za-z0-9])", "[id]", data)
            if not re.match(r"^https?://", data)
            else data
        )
    return data


def purge(scope, confirmed=False):
    from . import links

    if not confirmed:
        raise RuntimeError("CONFIRM")
    db = links.connect()
    try:
        db.execute("PRAGMA secure_delete=ON")
        with db:
            db.execute("BEGIN IMMEDIATE")
            if scope in ("mail", "all", "unbind"):
                for t in ("outlook5", "outlook_ids", "mail_rules"):
                    db.execute("DROP TABLE IF EXISTS " + t)
                db.execute("DELETE FROM mail5")
                db.execute("DELETE FROM source5 WHERE k='mail'")
            if scope == "all":
                db.execute("DROP TABLE IF EXISTS dismissed")
                for t in ("item", "change", "status", "source5"):
                    db.execute("DELETE FROM " + t)
            if scope == "oj":
                db.execute("DELETE FROM source5 WHERE k!='mail'")
            for t in ("state5", "history5"):
                db.execute("DELETE FROM " + t)
        db.execute("VACUUM")
    finally:
        db.close()
    print(
        "Local cache selection cleared. Downloaded files and upstream login unchanged."
    )
