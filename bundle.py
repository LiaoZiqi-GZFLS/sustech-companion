"""Build a deterministic source bundle from committed blobs, never the working tree."""

import hashlib
import io
import subprocess
import sys
import tomllib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def export(root, output, ref="HEAD"):
    parent = git(root, "rev-parse", ref + "^{commit}").decode().strip()
    vendor = root / "vendor/sustech-cli"
    pointer = git(root, "rev-parse", parent + ":vendor/sustech-cli").decode().strip()
    version = tomllib.loads(git(root, "show", parent + ":pyproject.toml").decode())[
        "project"
    ]["version"]
    name = f"sustech-companion-{version}"
    output.mkdir(exist_ok=True, parents=True)
    dest = output / (name + "-complete.zip")
    with ZipFile(dest, "w") as z:

        def add(n, b):
            entry = ZipInfo(name + "/" + n)
            entry.external_attr = 0o100644 << 16
            z.writestr(entry, b, compress_type=ZIP_DEFLATED)

        for repo, sha, prefix in [
            (root, parent, ""),
            (vendor, pointer, "vendor/sustech-cli/"),
        ]:
            with ZipFile(
                io.BytesIO(git(repo, "archive", "--format=zip", sha))
            ) as archive:
                for n in sorted(archive.namelist()):
                    if n.endswith("/") or n.startswith(".git"):
                        continue
                    if prefix and not (
                        n
                        in (
                            "package.json",
                            "package-lock.json",
                            "tsconfig.json",
                            "LICENSE",
                            "NOTICE.md",
                            "README.md",
                        )
                        or (n.startswith("src/") and not n.startswith("src/test/"))
                    ):
                        continue
                    if n.startswith("/") or ".." in Path(n).parts:
                        raise ValueError("Bad path")
                    add(prefix + n, archive.read(n))
        add("BUNDLE.txt", f"Companion {parent}\nsustech-cli {pointer}\n".encode())
    digest = hashlib.sha256(dest.read_bytes()).hexdigest()
    dest.with_suffix(".zip.sha256").write_text(
        f"{digest}  {dest.name}\n", encoding="ascii"
    )
    print(dest.name, digest)


if __name__ == "__main__":
    export(Path(__file__).resolve().parent, Path(sys.argv[1]), *sys.argv[2:])
