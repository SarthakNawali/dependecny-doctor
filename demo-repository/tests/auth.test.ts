import { expect, test } from "bun:test";
import { requireUser } from "../src/auth";

test("normalizes the email address", () => {
  expect(requireUser(" A@EXAMPLE.COM ").email).toBe("a@example.com");
});

test("rejects a missing address", () => {
  expect(() => requireUser("")).toThrow("Email required");
});
