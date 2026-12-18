export class Order {
  constructor(readonly pricesInCents: readonly number[]) {}

  total() {
    return this.pricesInCents.reduce((sum, price) => sum + price, 0);
  }
}
