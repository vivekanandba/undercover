import { expect, it } from "vitest";
import { label, money } from "./format";

it("formats money in US dollars", () => {
  expect(money(0)).toBe("$0.00");
  expect(money(1250)).toBe("$1,250.00");
  expect(money(61)).toBe("$61.00");
});

it("turns identifiers into labels", () => {
  expect(label("trip_delay")).toBe("Trip delay");
});
