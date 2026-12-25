import { describe, expect, it } from "vitest";
import { payVerdict } from "./payVerdict";

describe("payVerdict", () => {
  it("says which way the gap goes", () => {
    expect(payVerdict("Bargain", 9_250_000)).toBe("Paid $9.3M less than he is worth");
    expect(payVerdict("Overpay", -5_936_000)).toBe("Paid $5.9M more than he is worth");
    expect(payVerdict("Good value", 640_000)).toBe("Paid $640K less than he is worth");
  });

  it("calls a fair contract fair", () => {
    expect(payVerdict("Fair", -550_000)).toBe("Paid about what he is worth");
  });
});
