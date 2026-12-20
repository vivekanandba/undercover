import { expect, it } from "vitest";

const sources = import.meta.glob<string>(
  ["./**/*.{ts,tsx}", "!./**/*.test.*"],
  {
    query: "?raw",
    import: "default",
    eager: true,
  },
);

it("calls the backend only from api.ts", () => {
  for (const [path, source] of Object.entries(sources)) {
    if (path === "./api.ts" || path === "./testing.ts") continue;
    expect(source, path).not.toMatch(/fetch\(|["'`]\/api/);
  }
});

it("writes the claim page's path only in routes.ts", () => {
  for (const [path, source] of Object.entries(sources)) {
    if (path === "./routes.ts") continue;
    expect(source, path).not.toMatch(/["'`]\/claims/);
  }
});
