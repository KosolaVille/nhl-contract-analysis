import { describe, expect, it } from "vitest";
import { rowMoves } from "./motion";

const at = (...ids: string[]) => new Map(ids.map((id, i) => [id, i * 40]));

describe("rowMoves", () => {
  it("gives each row that changed place its distance, old minus new", () => {
    const { moved, added } = rowMoves(at("a", "b", "c"), at("b", "a", "c"), () => 80);
    expect([...moved]).toEqual([["b", 40], ["a", -40]]);
    expect(added).toEqual([]);
  });
  it("names the rows that were not on the old list", () => {
    const { moved, added } = rowMoves(at("a", "b"), at("x", "a"), () => 40);
    expect([...moved]).toEqual([["a", -40]]);
    expect(added).toEqual(["x"]);
  });
  it("starts a row from the table's edge when the new list is shorter", () => {
    const { moved } = rowMoves(at("a", "b", "c", "d", "e"), at("a", "e"), () => 40);
    expect([...moved]).toEqual([]); // e was at 160, the new table ends at 40, where e now is
    expect(rowMoves(at("a", "b", "c", "d", "e"), at("e", "a"), () => 40).moved.get("e")).toBe(40);
  });
  it("starts a tall row higher, so it does not hang below the table", () => {
    const lowest = (id: string) => (id === "tall" ? 60 : 80);
    expect(rowMoves(at("a", "b", "tall"), at("tall", "a", "b"), lowest).moved.get("tall")).toBe(60);
  });
  it("does nothing on the first load or when the lists share no row", () => {
    expect(rowMoves(new Map(), at("a", "b"), () => 40)).toEqual({ moved: new Map(), added: [] });
    expect(rowMoves(at("a"), at("x", "y"), () => 40)).toEqual({ moved: new Map(), added: [] });
  });
});
