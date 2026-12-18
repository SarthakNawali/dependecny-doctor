export function receipt(address: string, cents: number) {
  return { to: address, subject: `Paid $${(cents / 100).toFixed(2)}` };
}
