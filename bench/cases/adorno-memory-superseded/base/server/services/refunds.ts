import { queue } from "../lib/queue";

export type Refund = { id: string; orderId: string; cents: number };

export async function cancelRefund(refund: Refund) {
  await queue.remove("refunds", refund.id);
}
