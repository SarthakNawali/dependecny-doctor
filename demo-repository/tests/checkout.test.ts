import { expect, test } from "bun:test";
import { checkout } from "../src/checkout";
import { dashboard } from "../src/dashboard";
import { Order } from "../src/orders";

test("addresses the receipt to the customer", () => {
  expect(checkout("A@example.com", [100, 25])).toEqual({
    to: "a@example.com",
    subject: "Paid $1.25",
  });
});

test("summarizes an order for the dashboard", () => {
  expect(dashboard("A@example.com", new Order([150]))).toEqual({
    customer: "a",
    balance: 150,
  });
});
