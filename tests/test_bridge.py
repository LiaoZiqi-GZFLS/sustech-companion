import subprocess
import unittest
from pathlib import Path


class Connector(unittest.TestCase):
    def test_headers_only_and_guards(self):
        js = Path(__file__).parents[1] / "src/sustech_companion/outlook_bridge.js"
        subprocess.run(
            [
                "node",
                "-e",
                """
const collect=require(process.argv[1]), assert=require('node:assert/strict');
(async()=>{
let count=0;
const host={profile:async()=>"a@outlook.com",plan:async()=>({}),list:async({skip})=>({has_more:skip===0,next_from_index:1,value:[{body:'private',subject:'test',from_recipient:{emailAddress:{address:'a@sustech.edu.cn'}}}]}),apply:async b=>{assert.equal(b.rows.length,2);assert.ok(!JSON.stringify(b).includes("private"));count++;return {}}};
await collect(host);
await assert.rejects(collect({...host,list:async()=>({value:[],has_more:true})}));
let n=0;await assert.rejects(collect({...host,profile:async()=>String(n++)}));
assert.equal(count,1);
})().catch(e=>{console.error(e);process.exitCode=1})
""",
                str(js),
            ],
            check=True,
        )
