import { describe, it, expect } from "vitest";
import { fmtMoney, fmtValue } from "../lib/format";
import { tr } from "../lib/i18n";

describe("formatting", () => {
  it("formats money with grouping", () => {
    expect(fmtMoney(12000000, "en")).toBe("12,000,000");
  });
  it("handles null", () => {
    expect(fmtValue(null, "money", "en")).toBe("-");
  });
  it("formats percent", () => {
    expect(fmtValue(32.456, "pct", "en")).toBe("32.5%");
  });
  it("translates known keys", () => {
    expect(tr("dashboard", "ar")).toContain("لوحة");
    expect(tr("dashboard", "en")).toBe("Dashboard");
  });
});

describe("phase 2 navigation labels", () => {
  it("has Arabic and English labels for every Phase 2 nav entry", () => {
    for (const k of ["enterprise", "modeling", "security", "group", "assumptions", "sessions", "approvals", "backup", "mfa"]) {
      expect(tr(k, "ar")).not.toBe(k);
      expect(tr(k, "en")).not.toBe(k);
      expect(tr(k, "ar")).toMatch(/[؀-ۿ]/);
    }
  });
});
