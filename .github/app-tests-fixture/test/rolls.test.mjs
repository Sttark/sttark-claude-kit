import { test } from 'node:test';
import assert from 'node:assert/strict';
import { labelCount } from '../src/labels.mjs';

test('a press job of 0 rolls makes 0 labels', () => {
  assert.equal(labelCount(0, 500), 0);
});
