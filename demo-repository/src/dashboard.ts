import { profile } from "./profile";
import { Order } from "./orders";

export function dashboard(email: string, order: Order) {
  return { customer: profile(email).name, balance: order.total() };
}
