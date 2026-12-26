import { ledger } from "../lib/ledger";
import { provider } from "../lib/provider";

export type Payout = { id: string; accountId: string; cents: number };

export async function payoutStatus(payout: Payout) {
  return provider.status(payout.accountId, payout.id);
}
