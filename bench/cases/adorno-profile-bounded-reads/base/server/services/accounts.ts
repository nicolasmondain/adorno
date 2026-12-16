import type { Db, ObjectId } from 'mongodb';

export interface Account {
  _id: ObjectId;
  name: string;
  plan: 'free' | 'pro';
  billingEmail: string;
  createdAt: Date;
}

export async function getAccount(db: Db, id: ObjectId): Promise<Account | null> {
  return db.collection<Account>('accounts').findOne({ _id: id });
}
