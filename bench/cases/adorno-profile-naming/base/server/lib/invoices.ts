export interface InvoiceLine {
  description: string;
  quantity: number;
  unitPriceCents: number;
}

export function lineTotal(line: InvoiceLine): number {
  return line.quantity * line.unitPriceCents;
}
