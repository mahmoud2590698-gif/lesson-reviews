"use strict";
const {cases} = require("./cases.json");
function observe(v,c) {
  if (c.kind === "equals") return v[c.field] === c.expected;
  if (c.kind === "has") return typeof v[c.field] === "string" && v[c.field].includes(c.expected);
  if (c.kind === "boundary") return !/^\p{M}/u.test(v.boundarySample?.after ?? v.after);
  if (c.kind === "anchor") return Boolean(v.anchor && v.matchedBody.includes(v.anchor));
  throw Error("Unknown check: "+c.kind);
}
const deps = c => c.kind === "boundary" ? [c.field ?? "after"] : c.kind === "anchor" ? ["anchor","matchedBody"] : [c.field];
function run(cases) {
  return cases.map(c => {
    const [field,value] = c.mutation;
    if (!(field in c.start) || JSON.stringify(c.start[field]) === JSON.stringify(value)) throw Error("invalid mutation");
    const newer = {...c.start,[field]:value};
    const relevant = c.checks.filter(x=>deps(x).includes(field));
    const truth = c.checks.filter(x=>observe(c.start,x)!==observe(newer,x)).map(x=>x.id);
    const work = relevant.filter(x=>observe(c.start,x)!==observe(newer,x)).map(x=>x.id);
    if (JSON.stringify(truth)!==JSON.stringify(c.expected)||JSON.stringify(work)!==JSON.stringify(c.expected)) throw Error("failed "+c.id);
    return {id:c.id, changed:work.map(id=>{const x=c.checks.find(y=>y.id===id);return {id,from:observe(c.start,x),to:observe(newer,x)};}),checked:relevant.map(x=>x.id),unchanged:c.checks.filter(x=>!work.includes(x.id)).map(x=>x.id),all:c.checks.length};
  });
}
const rows = run(cases);
console.log(JSON.stringify(rows, null, 2));
