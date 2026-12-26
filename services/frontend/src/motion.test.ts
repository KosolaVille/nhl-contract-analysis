import { describe, expect, it } from "vitest";
import { dotMoves, rowMoves } from "./motion";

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

describe("dotMoves", () => {
  const at = (o: Record<string, [number, number]>) => new Map(Object.entries(o).map(([id, [x, y]]) => [id, { x, y }]));

  it("gives the way from the old place to the new one", () => {
    const { moved, added } = dotMoves(at({ a: [10, 50], b: [20, 20] }), at({ a: [10, 30], b: [20, 20.4] }));
    expect([...moved]).toEqual([["a", { x: 0, y: 20 }]]);
    expect(added.size).toBe(0);
  });

  it("marks a contract that was not in the last view as new", () => {
    expect([...dotMoves(at({ a: [1, 1] }), at({ a: [1, 1], c: [5, 5] })).added]).toEqual(["c"]);
  });

  it("does nothing on the first draw", () => {
    const { moved, added } = dotMoves(new Map(), at({ a: [1, 1] }));
    expect(moved.size + added.size).toBe(0);
  });
});
