import { requireUser } from "./auth";
import { receipt } from "./email";
import { Order } from "./orders";

export function checkout(email: string, prices: number[]) {
  const user = requireUser(email);
  const order = new Order(prices);
  return receipt(user.email, order.total());
}
