import assert from 'node:assert/strict';
import { test } from 'node:test';
import { ObjectId } from 'mongodb';
import { withDb } from '../testing/db.ts';
import { getAccount } from './accounts.ts';

test('getAccount returns the account, null when there is none', async () => {
  await withDb(async (db) => {
    const id = new ObjectId();
    await db.collection('accounts').insertOne({
      _id: id, name: 'Acme', plan: 'pro', billingEmail: 'billing@example.test', createdAt: new Date('2026-01-01'),
    });

    assert.equal((await getAccount(db, id))?.name, 'Acme');
    assert.equal(await getAccount(db, new ObjectId()), null);
  });
});
