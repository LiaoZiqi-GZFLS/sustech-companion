// Read only the student's My Grades page and its own linked receipt list.
// No scores, confirmation codes, submitter names or HTML leave this process.
import { createRequire } from "node:module";
import { join } from "node:path";
const { load } = createRequire(join(process.env.COMPANION_VENDOR, "package.json"))("cheerio");
const path = "/webapps/gradebook/do/instructor/viewAttemptReceipts";
const norm = s => s.normalize("NFKC").toLowerCase().replace(/\s+/gu, "");
const unknown = () => ({ gradeView: "unavailable", receipt: "unavailable" });

export async function crossCheck(fetch, origin, course, me) {
  if (!/^_\d+_1$/.test(course) || !/^_\d+_1$/.test(me)) return unknown;
  async function page(url) {
    const r = await fetch(url.href);
    if (!r.ok || new URL(r.url).href !== url.href) throw Error("unexpected page");
    return load(await r.text());
  }
  const url = new URL("/webapps/bb-mygrades-BBLEARN/myGrades", origin);
  url.search = new URLSearchParams({ course_id: course, stream_name: "mygrades" });
  const $ = await page(url);
  if ($(".gradeTableNew").length !== 1 || !$(".sortable_item_row").length) return unknown;
  let titles = null;
  try {
    const a = $('a[href*="viewAttemptReceipts"]');
    if (a.length !== 1) throw Error();
    const u = new URL(a.attr("href"), origin);
    const q = u.searchParams;
    if (u.origin !== origin || u.pathname !== path || u.username || u.password ||
        q.get("course_id") !== course || q.get("user_id") !== me ||
        q.get("is_stream") !== "true" || [...q].length !== 3) throw Error();
    const h = await page(u);
    const table = h("#listContainer_datatable");
    const header = table.find("thead th").eq(2).text().trim();
    const rows = table.find("tbody tr").toArray();
    if (/^(Coursework|课程作业)$/i.test(header) && rows.length) {
      const values = rows.map(row => norm(h(row).children().eq(2).find(".table-data-cell-value").text()));
      if (values.every(Boolean)) titles = new Set(values);
    }
  } catch { /* An unavailable receipt list must never imply an empty history. */ }
  return (col, title) => {
    const result = unknown();
    if (!/^_\d+_1$/.test(col) || !title) return result;
    if (titles) result.receipt = titles.has(norm(title)) ? "title_match" : "no_match_on_page";
    const matches = $('.sortable_item_row .gradable [id="' + col + '"]');
    if (!matches.length) result.gradeView = "not_listed";
    else if (matches.length === 1 && norm(matches.text()) === norm(title)) {
      const row = matches.closest(".sortable_item_row");
      result.gradeView = "listed";
      if (row.hasClass("upcoming_item_row") && row.find("span.grade").text().trim() === "-" &&
          row.find(".lastActivityDate").length && !row.find(".lastActivityDate").text().trim() &&
          !row.find(".gradeStatus img, .grade img").length)
        result.gradeView = "upcoming_blank";
      else if (row.hasClass("submitted_item_row")) result.gradeView = "submitted_row";
      else if (row.hasClass("graded_item_row")) result.gradeView = "graded_row";
    }
    return result;
  };
}
