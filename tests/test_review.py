import os
import subprocess
import unittest
from pathlib import Path

from sustech_companion import campus as c
from sustech_companion import review

TERM = "2037-2038-1"


def row(**kw):
    return dict(
        dict(
            id="a",
            courseId="x",
            course="Fall 2037",
            title="Lab",
            code="X",
            due=None,
            state="unknown",
        ),
        **kw,
    )


def assess(*rows):
    return list(review.assessment(rows, TERM, set()))[-1]


class Triage(unittest.TestCase):
    def test_history(self):
        self.assertEqual(assess(row(due="2036-04-02"))["attention"], "archive")
        self.assertEqual(assess(row(course="Spring 2037"))["attention"], "archive")
        self.assertEqual(
            assess(row(course="Spring 2037", due="2037-11-01"))["attention"], "review"
        )
        self.assertEqual(
            assess(row(course="Math"))["reviewReasons"], ["term_unverified"]
        )

    def test_restricted(self):
        for receipt in ("no_match_on_page", "unavailable", "title_match"):
            x = assess(row(verification=dict(receipt=receipt, visibility="restricted")))
            self.assertEqual(x["state"], "unknown")
            self.assertEqual(x["attention"], "review")
            self.assertEqual(
                "check_submission" in x["reviewReasons"], receipt == "title_match"
            )
        self.assertEqual(assess(row(state="not_attempted"))["attention"], "action")
        self.assertEqual(assess(row(state="submitted"))["attention"], "done")

    def test_copy(self):
        for title in ("Lab (1)", "Lab_2"):
            peer = row(id="b", state="completed")
            self.assertEqual(
                assess(peer, row(title=title))["validity"], "possible_duplicate"
            )
            self.assertEqual(
                assess(peer, row(title=title, courseId="y"))["validity"], "review"
            )

    def test_preference(self):
        db = c.database(":memory:")
        self.addCleanup(db.close)
        c.commit(db, {"assignments": ([row()], {})})
        with self.assertRaises(ValueError):
            review.decide(db, "missing", "dismiss")
        review.decide(db, "a", "dismiss")
        self.assertFalse(c.tasks(db, "", "", TERM))
        self.assertTrue(
            c.tasks(db, "", "", TERM, history=True, include_dismissed=True)[0][
                "dismissed"
            ]
        )
        c.commit(db, {"assignments": ([row(verification={"gradeView": "listed"})], {})})
        self.assertFalse(c.changes(db, 0, ""))
        self.assertEqual(review.ignored(db), {"a"})
        review.decide(db, "a", "restore")
        self.assertEqual(c.tasks(db, "", "", TERM)[0]["state"], "unknown")

    @unittest.skipUnless(
        (c.VENDOR / "node_modules/cheerio").is_dir(), "Requires vendor modules"
    )
    def test_student_pages(self):
        script = r"""
import assert from "node:assert/strict";
import { crossCheck } from "./src/sustech_companion/gradecheck.mjs";
const origin="https://example.invalid";
const link="/webapps/gradebook/do/instructor/viewAttemptReceipts?course_id=_1_1&user_id=_2_1&is_stream=true";
const page='<div class="gradeTableNew"><div class="sortable_item_row upcoming_item_row"><div class="gradable"><span id="_3_1">Lab</span></div><span class="grade">-</span><span class="lastActivityDate"></span></div></div>';
const receipts='<table id="listContainer_datatable"><thead><tr><th></th><th></th><th>Coursework</th></tr></thead><tbody><tr><th>private</th><td></td><td><span class="table-data-cell-value">Lab</span></td></tr></tbody></table>';
for(const href of [link,link.replace("_2_1","_4_1"),"https://other.invalid"+link,link+"&user_id=_4_1"]){
 let calls=0;
 const lookup=await crossCheck(async url=>{
   calls++;
   return {url,ok:true,text:async()=>calls===1?page+'<a href="'+href+'">receipts</a>':receipts};
 },origin,"_1_1","_2_1");
 assert.equal(calls,href===link?2:1);
 assert.deepEqual(lookup("_3_1","Lab"),{gradeView:"upcoming_blank",receipt:href===link?"title_match":"unavailable"});
 assert.equal(lookup("_3_1","Other").gradeView,"unavailable");
 assert.equal(lookup("_5_1","Lab").gradeView,"not_listed");
}
"""
        subprocess.run(
            ["node", "--input-type=module"],
            input=script,
            text=True,
            check=True,
            cwd=Path(__file__).resolve().parents[1],
            env=dict(os.environ, COMPANION_VENDOR=str(c.VENDOR)),
        )
