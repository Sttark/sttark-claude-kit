import { test } from 'node:test';
import assert from 'node:assert/strict';
import { labelCount } from '../src/labels.mjs';

test('a press job of 4 rolls of 500 labels makes 2000 labels', () => {
  assert.equal(labelCount(4, 500), 2000);
});
