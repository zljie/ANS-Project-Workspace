'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const draft = require('./flow');

test('preserve link and labels', () => {
  const nodes = ['登记', '复核'];
  const saved = draft(nodes);
  nodes[0] = '修改';
  assert.deepEqual(JSON.parse(JSON.stringify(saved)), {version:1, nodes:['登记','复核'], link:[0,1]});
});
test('reject blank canvas', () => assert.throws(() => draft([]), TypeError));
test('reject markup in labels', () => assert.throws(() => draft(['<b>', '复核']), TypeError));
