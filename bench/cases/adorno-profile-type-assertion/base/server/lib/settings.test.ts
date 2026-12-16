import assert from 'node:assert/strict';
import { test } from 'node:test';
import { validateSettings } from './settings.ts';

test('validateSettings accepts a patch of known settings', () => {
  assert.deepEqual(validateSettings({ theme: 'dark', pageSize: 100 }), []);
});

test('validateSettings names each wrong value and each unknown key', () => {
  assert.deepEqual(validateSettings({ theme: 'blue', pageSize: 0, colour: 'red' }), [
    'theme must be light or dark',
    'pageSize must be a whole number from 1 to 200',
    'unknown setting: colour',
  ]);
  assert.deepEqual(validateSettings(null), ['the body must be an object']);
});
