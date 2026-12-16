import assert from 'node:assert/strict';
import { test } from 'node:test';
import { isEnabled, parseFlags } from './flags.ts';

test('parseFlags keeps the boolean values', () => {
  assert.deepEqual(parseFlags('{"newCheckout": true, "beta": false, "note": "x"}'), { newCheckout: true, beta: false });
});

test('parseFlags throws on text that is not a JSON object', () => {
  assert.throws(() => parseFlags('[]'), /expected a JSON object/);
  assert.throws(() => parseFlags('{oops'), SyntaxError);
});

test('isEnabled is true for a flag set to true only', () => {
  assert.equal(isEnabled({ newCheckout: true }, 'newCheckout'), true);
  assert.equal(isEnabled({ newCheckout: true }, 'beta'), false);
});
