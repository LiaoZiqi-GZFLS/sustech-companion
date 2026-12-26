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
