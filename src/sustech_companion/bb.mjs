import { pathToFileURL } from "node:url";
import { join } from "node:path";
const root = join(process.env.COMPANION_VENDOR, "dist");
const mod = (rel) => import(pathToFileURL(join(root, rel)).href);
const { CasSession } = await mod("sso/cas.js");
const { casServiceConfig } = await mod("core/auth-check.js");
const { resolveCredentials } = await mod("core/credentials.js");
export const bb = await mod("services/blackboard.js");
export const session = new CasSession(
  await resolveCredentials({
    profile: process.env.SUSTECH_PROFILE?.trim() || "default",
  }),
  casServiceConfig("bb"),
);
export const origin = "https://bb.sustech.edu.cn";
export async function mine(course) {
  if (!/^_\d+_1$/.test(course)) throw Error("course");
  const me = await (
    await session.fetch(origin + "/learn/api/public/v1/users/me")
  ).json();
  if (!me.id) throw Error("no user");
  const resp = await session.fetch(
    origin +
      "/learn/api/public/v1/courses/" +
      course +
      "/gradebook/users/" +
      encodeURIComponent(me.id) +
      "?limit=200",
  );
  if (!resp.ok) throw Error("HTTP " + resp.status);
  const data = await resp.json();
  if (
    data.paging?.nextPage ||
    !data.results.every((r) => r.userId === me.id && r.columnId)
  )
    throw Error("ownership");
  return data.results;
}

const { confirmBlackboardNoAttempts } = await mod(
  "services/blackboard-assignment-form.js",
);
const localised = {
  name: "bb",
  async fetch(input) {
    const u = new URL(input);
    if (u.origin !== origin || u.searchParams.get("mode") !== "view")
      throw Error("read only");
    const r = await session.fetch(input);
    return {
      ok: r.ok,
      url: r.url,
      text: async () =>
        (await r.text()).replace(
          /(<title>\s*)上载作业(?=\s*[:：])/i,
          "$1上传作业",
        ),
    };
  },
};
import { crossCheck } from "./gradecheck.mjs";
export async function diagnose(rows) {
  const pages = new Map();
  const me = await session.fetch(origin + "/learn/api/public/v1/users/me")
    .then(r => r.json()).then(x => x.id).catch(() => null);
  const cache = new Map(),
    results = {};
  for (const { courseId: c, contentId: id, id: key, title } of rows) {
    if (!/^_\d+_1$/.test(c) || !/^\d+$/.test(id) || !key.startsWith(c + ":"))
      continue;
    const col = "_" + key.split(":")[1] + "_1";
    if (!cache.has(c)) cache.set(c, await mine(c).catch(() => null));
    if (!pages.has(c))
      pages.set(c, await crossCheck(u => session.fetch(u), origin, c, me).catch(() => null));
    const grade = pages.get(c)?.(col, title);
    let cell = cache.get(c)?.find((x) => x.columnId === col);
    const out = (results[key] = {
      reason: "unconfirmed",
      gradeView: grade?.gradeView ?? "unavailable",
      receipt: grade?.receipt ?? "unavailable",
      visibility: "unverified",
    });
    try {
      const x = await (
        await session.fetch(
          origin +
            "/learn/api/public/v1/courses/" +
            c +
            "/contents/_" +
            id +
            "_1",
        )
      ).json();
      if (x.contentHandler?.gradeColumnId !== col) continue;
      out.visibility = "visible";
      if (x.contentHandler.id === "resource/x-bb-asmt-test-link")
        out.reason = "test_no_attempt_evidence";
      if (
        !cell &&
        !["submitted_row", "graded_row"].includes(grade?.gradeView) &&
        grade?.receipt !== "title_match" &&
        cache.get(c) &&
        x.contentHandler.id === "resource/x-bb-assignment" &&
        x.contentHandler.groupContent === false &&
        (await confirmBlackboardNoAttempts(localised, {
          courseId: c,
          contentId: id,
        }))
      )
        out.reason = "empty_individual_form";
    } catch (e) {
      if (e.details?.status === 403 && out.visibility !== "visible") {
        out.reason = "content_restricted";
        out.visibility = "restricted";
      }
    }
  }
  return results;
}
