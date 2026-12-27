// Observe built-in assertions associated with each Node test in an independent replay.
// Node 22's Test resource is version-sensitive. No observable invocation means no credit.
'use strict';
const assert = require('node:assert');
const strict = require('node:assert/strict');
const {createHook, executionAsyncId} = require('node:async_hooks');
const {syncBuiltinESMExports} = require('node:module');
const {writeFileSync} = require('node:fs');
const {join} = require('node:path');
const active = new Map();
const counts = new Map();
createHook({
  init(id,type,parent,res) {
    if(type === 'Test') active.set(id,res);
    else if(active.has(parent)) active.set(id,active.get(parent));
  },
  destroy(id) { active.delete(id); }
}).enable();
for (const library of [assert,strict]) {
  for (const name of ['ok','equal','notEqual','deepEqual','notDeepEqual','strictEqual','notStrictEqual',
                       'deepStrictEqual','notDeepStrictEqual','match','doesNotMatch','throws',
                       'doesNotThrow','rejects','doesNotReject','ifError','partialDeepStrictEqual']) {
    const method = library[name];
    if (typeof method !== 'function') continue;
    library[name] = function(...args) {
      const value = Reflect.apply(method,this,args);
      const test = active.get(executionAsyncId())?.name;
      if (test) counts.set(test,(counts.get(test) || 0)+1);
      return value;
    };
  }
}
syncBuiltinESMExports();
process.on('exit',()=>{
  if(counts.size) writeFileSync(join(__dirname,'counts-'+process.pid+'.json'),
    JSON.stringify(Object.fromEntries(counts)),{flag:'wx',mode:0o600});
});
