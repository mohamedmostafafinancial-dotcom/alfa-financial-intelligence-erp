import { describe, expect, it } from "vitest";
import { buildPayload, flatten, keyLabel, rowsToCsv, validateAll, validateField, FieldSpec } from "../lib/p4";

const f = (o: Partial<FieldSpec>): FieldSpec => ({ name: "x", type: "text", en: "X", ar: "س", required: true, ...o });

describe("validateField", () => {
  it("requires required fields in both languages", () => {
    expect(validateField(f({}), "", "en")).toBe("This field is required");
    expect(validateField(f({}), " ", "ar")).toBe("هذا الحقل مطلوب");
  });
  it("accepts an empty optional field or one with a default", () => {
    expect(validateField(f({ required: false }), "", "en")).toBe("");
    expect(validateField(f({ default: 5 }), "", "en")).toBe("");
  });
  it("checks numbers and minimums", () => {
    expect(validateField(f({ type: "number" }), "abc", "en")).toMatch(/valid number/);
    expect(validateField(f({ type: "number", min: 1 }), "0", "en")).toBe("Minimum is 1");
    expect(validateField(f({ type: "number", min: 1 }), "2.5", "en")).toBe("");
  });
  it("checks dates and select options", () => {
    expect(validateField(f({ type: "date" }), "31/12/2025", "en")).toMatch(/YYYY-MM-DD/);
    expect(validateField(f({ type: "date" }), "2025-12-31", "en")).toBe("");
    expect(validateField(f({ type: "select", options: ["A", "B"] }), "C", "en")).toMatch(/listed/);
  });
});

describe("payload and results", () => {
  const fields = [f({ name: "a", type: "number" }), f({ name: "b", required: false }), f({ name: "c", type: "bool", required: false })];
  it("builds a typed payload and drops blanks", () => {
    expect(buildPayload(fields, { a: "12.5", b: "", c: true })).toEqual({ a: 12.5, c: true });
  });
  it("reports every invalid field", () => {
    expect(Object.keys(validateAll(fields, { a: "x" }, "en"))).toEqual(["a"]);
  });
  it("flattens nested results", () => {
    expect(flatten({ a: 1, b: { c: "x", d: [2, 3] } })).toEqual([["a", "1"], ["b.c", "x"], ["b.d[1]", "2"], ["b.d[2]", "3"]]);
  });
  it("escapes csv quotes", () => {
    expect(rowsToCsv([{ n: 'a "q"', v: 1 }])).toBe('"n","v"\n"a ""q""","1"');
  });
});

describe("keyLabel", () => {
  it("uses the Arabic dictionary and falls back to readable English", () => {
    expect(keyLabel("unresolved_findings", "ar")).toBe("ملاحظات مفتوحة");
    expect(keyLabel("some_new_key", "ar")).toBe("Some new key");
    expect(keyLabel("net_profit", "en")).toBe("Net profit");
  });
});
