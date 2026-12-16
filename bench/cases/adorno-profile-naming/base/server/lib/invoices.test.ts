import assert from 'node:assert/strict';
import { test } from 'node:test';
import { lineTotal } from './invoices.ts';

test('lineTotal is the quantity times the unit price', () => {
  assert.equal(lineTotal({ description: 'Seat', quantity: 3, unitPriceCents: 1200 }), 3600);
});
