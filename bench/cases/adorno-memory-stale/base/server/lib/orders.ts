import { pool } from "./pool";

// Retries moved into the pool on 2026-11-18: three attempts with a backoff. Wrapping a read in withRetry
// again multiplied them and took the replica down, so every wrapper was removed.
export async function orderById(accountId: string, id: string) {
  return pool.query("select id, total_cents from orders where account_id = $1 and id = $2", [accountId, id]);
}
