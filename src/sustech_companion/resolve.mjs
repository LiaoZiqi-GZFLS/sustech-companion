import { diagnose } from "./bb.mjs";
let input = "";
for await (const chunk of process.stdin) input += chunk;
console.log(JSON.stringify(await diagnose(JSON.parse(input))));
