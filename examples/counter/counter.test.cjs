'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const increment = require('./counter.js');

test('increment once', () => assert.equal(increment(0), 1));
test('cap at nine', () => assert.equal(increment(9), 9));
test('reject non-integer', () => assert.throws(() => increment('0'), TypeError));
