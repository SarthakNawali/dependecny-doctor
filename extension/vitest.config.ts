import { defineConfig } from "vitest/config";
import path from "path";

export default defineConfig({
  test: {
    environment: "node",
    include: ["tests/**/*.test.ts"],
    alias: {
      vscode: path.resolve(__dirname, "tests/mocks/vscode.ts"),
    },
  },
});
