import { session, bb, origin } from "./bb.mjs";
import { createHash, randomUUID } from "node:crypto";
import { createReadStream } from "node:fs";
import {
  mkdir,
  readFile,
  rename,
  lstat,
  writeFile,
  unlink,
  link,
} from "node:fs/promises";
import { join, basename, extname, resolve } from "node:path";
const hash = (s) => createHash("sha256").update(s).digest("hex");
async function checksum(path) {
  const h = createHash("sha256");
  for await (const chunk of createReadStream(path)) h.update(chunk);
  return h.digest("hex");
}
async function stat(p) {
  try {
    return await lstat(p);
  } catch (e) {
    if (e.code !== "ENOENT") throw e;
  }
}
const clean = (s) =>
  s
    .replace(/[^\p{L}\p{N}_ .()-]/gu, "_")
    .slice(0, 75)
    .trim()
    .replace(/[. ]+$/, "");
async function main() {
  const [cid, folder, dir, mode] = process.argv.slice(2);
  if (
    !/^_\d+_1$/.test(cid) ||
    !/^(\d+|all)$/.test(folder) ||
    !["list", "sync", "verify"].includes(mode)
  )
    throw Error("invalid");
  const folderId = folder === "all" ? undefined : folder;
  const tree = await bb.listBlackboardContentTree(session, {
    courseId: cid,
    rootContentId: folderId,
  });
  const root = resolve(dir);
  const result = {
    course: tree.courseCode,
    partial: tree.partial || tree.truncated,
    treeFailures: tree.failures.length,
    downloaded: 0,
    skipped: 0,
    files: [],
    errors: [],
    folders: tree.entries
      .filter((x) => x.kind === "folder")
      .map((x) => [x.contentId, x.title]),
  };
  if (mode !== "list") await mkdir(root, { recursive: true });
  const idx = join(root, "manifest.json");
  if (
    (await stat(root))?.isSymbolicLink() ||
    (await stat(idx))?.isSymbolicLink()
  )
    throw Error("unsafe_path");
  const records = (await stat(idx))
    ? JSON.parse(await readFile(idx, "utf8"))
    : {};
  for (const x of tree.entries) {
    if (!["file", "document"].includes(x.kind) || !/^\d+$/.test(x.contentId))
      continue;
    try {
      const attachments = await bb.listBlackboardContentAttachments(
        session,
        cid,
        x.contentId,
      );
      if (!attachments.length) continue;
      const meta = await (
        await session.fetch(
          origin +
            "/learn/api/public/v1/courses/" +
            cid +
            "/contents/_" +
            x.contentId +
            "_1",
        )
      ).json();
      for (const f of attachments) {
        const key = hash(JSON.stringify([cid, x.contentId, f.id]));
        const version = hash(
          JSON.stringify([f, meta.modified, meta.contentHandler, x.title]),
        );
        const item = {
          id: x.contentId,
          name: f.fileName,
          folder: x.pathTitles.slice(0, -1),
          modified: meta.modified,
        };
        result.files.push(item);
        if (mode === "list") continue;
        const prev = records[key];
        if (
          prev &&
          basename(prev.file) === prev.file &&
          prev.version === version &&
          meta.modified &&
          mode !== "verify"
        ) {
          const path = join(root, prev.file);
          if (
            (await stat(path))?.isFile() &&
            (await checksum(path)) === prev.sha256
          ) {
            Object.assign(item, prev, { action: "skipped" });
            result.skipped++;
            continue;
          }
        }
        const tmp = join(root, randomUUID() + ".part");
        try {
          const dl = await bb.downloadBlackboardContentAttachment(
            session,
            cid,
            x.contentId,
            f.id,
            tmp,
          );
          const sha = await checksum(tmp);
          if (
            !dl.size ||
            sha !== dl.sha256 ||
            (await stat(tmp)).size !== dl.size
          )
            throw Error("integrity");
          const ext = extname(f.fileName)
            .slice(0, 12)
            .replace(/[^\w.]/g, "");
          let file =
            x.contentId +
            "-" +
            clean(basename(f.fileName, ext)) +
            "-" +
            sha.slice(0, 10) +
            ext;
          const existing = await stat(join(root, file));
          if (
            existing &&
            (!existing.isFile() || (await checksum(join(root, file))) !== sha)
          )
            file = randomUUID() + "-" + file;
          if (!(await stat(join(root, file))))
            await link(tmp, join(root, file));
          records[key] = { file, version, sha256: sha, size: dl.size };
          Object.assign(item, records[key], { action: "downloaded" });
          result.downloaded++;
          const temp = idx + "." + randomUUID();
          await writeFile(temp, JSON.stringify(records), { flag: "wx" });
          await rename(temp, idx);
        } finally {
          await unlink(tmp).catch(() => {});
        }
      }
    } catch (e) {
      result.partial = true;
      result.errors.push({
        id: x.contentId,
        code: e.code || "FILE_FAILED",
        http: e.details?.status,
      });
    }
  }
  console.log(JSON.stringify(result));
}
main().catch((e) => {
  console.error(e.code || "MATERIALS_FAILED");
  process.exitCode = 1;
});
