// Host adapter. Callbacks must be trusted, local and read-only on the mailbox.
// Do not log batches or pass message data as shell source.
async function collectOutlook({ profile, list, plan, apply }) {
  const account = (await profile()).toLowerCase();
  const window = await plan(account);
  if (window.finished) return { finished: true };
  const filter =
    "receivedDateTime ge " +
    window.after +
    " and receivedDateTime lt " +
    window.before;
  const rows = [];
  let skip = 0,
    pages = 0;
  while (true) {
    const page = await list({
      filter,
      order_by: "receivedDateTime desc",
      top: 100,
      skip,
    });
    pages++;
    for (const m of page.value) {
      const domain = m.from_recipient?.emailAddress?.address
        ?.split("@")
        .pop()
        ?.toLowerCase();
      if (m.isDraft || !/(^|\.)sustech\.edu\.cn$/.test(domain) || !m.subject)
        continue;
      if (
        window.courseNames &&
        !window.courseNames.some((x) =>
          m.subject
            .toLowerCase()
            .replace(/[ -]/g, "")
            .includes(x.toLowerCase().replace(/[ -]/g, "")),
        )
      )
        continue;
      rows.push({
        domain,
        subject: m.subject,
        date: m.receivedDateTime,
        mid: m.internetMessageId || m.id,
      });
    }
    if (page.has_more === false) break;
    if (
      !Number.isSafeInteger(page.next_from_index) ||
      page.next_from_index <= skip
    )
      throw Error("Missing page");
    skip = page.next_from_index;
  }
  if ((await profile()).toLowerCase() !== account)
    throw Error("Mailbox changed");
  return {
    pages,
    ...(await apply({ ...window, account, complete: true, rows })),
  };
}
if (typeof module !== "undefined") module.exports = collectOutlook;

// Codex desktop on Windows with the Outlook Email connector and PowerShell.
collectOutlook.codex = async function (tools, exe, home = null) {
  const quote = (x) => "'" + x.replaceAll("'", "''") + "'";
  if (!/^[a-z]:[\\/]/i.test(exe))
    throw Error("Provide an absolute companion.exe path");
  const shell = async (args) => {
    const r = await tools.exec_command({
      cmd:
        (home ? "$env:COMPANION_HOME=" + quote(home) + ";" : "") +
        " & " +
        quote(exe) +
        " outlook " +
        args,
      yield_time_ms: 30000,
    });
    if (r.exit_code !== 0)
      throw Error(
        "Local mailbox sync failed. Check binding, course rules and login.",
      );
    return r.output.trim() ? JSON.parse(r.output) : null;
  };
  const transfer = async (action, value) => {
    const { folder, path } = await shell("stage");
    if (!/^bridge-[a-z0-9_]{8}$/.test(folder) || /[\r\n]/.test(path))
      throw Error("Invalid local stage");
    try {
      const body = JSON.stringify({ action, value })
        .replaceAll(String.fromCharCode(8232), "\\u2028")
        .replaceAll(String.fromCharCode(8233), "\\u2029");
      await tools.apply_patch(
        "*** Begin Patch\n*** Add File: " +
          path +
          "\n+" +
          body +
          "\n*** End Patch",
      );
      return await shell("consume " + folder);
    } finally {
      await shell("discard " + folder);
    }
  };
  return collectOutlook({
    profile: async () =>
      (await tools.mcp__codex_apps__microsoft_outlook_email_get_profile({}))
        .structuredContent.email,
    list: async (args) =>
      (await tools.mcp__codex_apps__microsoft_outlook_email_list_messages(args))
        .structuredContent,
    plan: (value) => transfer("plan", value),
    apply: (value) => transfer("apply", value),
  });
};
collectOutlook;
