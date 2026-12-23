import { describe, expect, test } from "vitest";
import { accountTitle, assumedFigures, assumedTitle, figures, moveOf, moveQuery, scaleX, sortRows, stopGap, uniform, unpriced, zoneGap } from "./accountModel";
import type { Account, AccountRow, Overview } from "./api";
import { held, overview } from "./fixtures";

const DAY = "2026-11-06";
const plan: Overview["plan"] = { ...overview.plan!, exposure_pct: 65, target_pct: 80 };
const rows = (more: Record<string, Partial<AccountRow>>) => held.rows.map((r) => ({ ...r, ...more[r.symbol] }));
const symbols = (list: AccountRow[]) => list.map((r) => r.symbol);
const account = (more: Partial<Account>): Account => ({ ...held, ...more });

describe("accountTitle", () => {
  const usual = "Cổ phiếu chiếm 69,1% vốn. Kế hoạch lúc này 65%, tối đa 80%.";
  const close = { source: "close" as const, as_of: "2026-11-05", ref_as_of: "2026-11-04" };
  const noPrice = { price: null };
  test.each<[string, Partial<Account>, string, string]>([
    ["today", {}, "Tổng tài sản 312.465.000, hôm nay +265.000", usual],
    ["another session's", close, "Tổng tài sản 312.465.000, phiên 05/11 +265.000", `Số của 05/11. ${usual}`],
    ["over two sessions", { ...close, ref_as_of: "2026-11-03" }, "Tổng tài sản 312.465.000, từ 03/11 tới 05/11 +265.000", `Số của 05/11. ${usual}`],
    ["no day result", { day: null }, "Tổng tài sản 312.465.000", usual],
    ["no cash", { cash: null, capital: null }, "Cổ phiếu 216.065.000, chưa đọc được tiền mặt", "Chưa tính được tổng tài sản và tỷ trọng."],
    ["one price missing", { rows: rows({ FPT: noPrice }) }, "Thiếu giá FPT, tổng chưa đầy đủ", "Các tổng bên dưới chưa gồm 500 cp FPT."],
    ["two prices missing", { rows: rows({ FPT: noPrice, VCB: noPrice }) }, "Thiếu giá FPT, VCB, tổng chưa đầy đủ", "Các tổng bên dưới chưa gồm 500 cp FPT, 300 cp VCB."],
    ["nothing held", { rows: [], capital: 96400000, cash: 96400000 }, "Tổng tài sản 96.400.000, chưa giữ mã nào", ""],
    ["nothing held, cash unread", { rows: [], capital: null, cash: null }, "Chưa giữ mã nào, chưa đọc được tiền mặt", ""],
    ["never read", { source: null, rows: [] }, "Chưa có số tài khoản", "Đăng nhập TCBS để đọc."],
    ["a missing price before missing cash", { cash: null, capital: null, rows: rows({ FPT: noPrice }) }, "Thiếu giá FPT, tổng chưa đầy đủ", "Các tổng bên dưới chưa gồm 500 cp FPT."],
    ["a missing cost leaves the total right", { rows: rows({ FPT: { cost: null, unrealized: null } }) }, "Tổng tài sản 312.465.000, hôm nay +265.000", usual],
    [
      "a listing bought today has no day result",
      { ...close, rows: rows({ FPT: { ref: null, day: null } }) },
      "Tổng tài sản 312.465.000, phiên 05/11 +265.000",
      `Số của 05/11. Kết quả ngày chưa gồm FPT. ${usual}`,
    ],
  ])("%s", (_, more, title, sub) => {
    expect(accountTitle(account(more), DAY, plan)).toEqual({ title, sub });
  });

  test("no plan", () => {
    expect(accountTitle(held, DAY, null).sub).toBe("Cổ phiếu chiếm 69,1% vốn.");
  });

  test("more than three missing prices are counted", () => {
    const more = { rows: rows({ HPG: noPrice, FPT: noPrice, TCB: noPrice, MWG: noPrice }) };
    expect(accountTitle(account(more), DAY, plan).title).toBe("Thiếu giá HPG, FPT, TCB và 1 mã khác, tổng chưa đầy đủ");
  });
});

const moved = (all: number, unrealized: number): Account =>
  account({ unrealized, rows: held.rows.map((r) => ({ ...r, price: r.price! * (1 + all / 100) })) });

describe("assumedTitle", () => {
  test("all down", () => {
    expect(assumedTitle(moved(-5, -6688250), { all: -5, own: {} })).toEqual({
      title: "Nếu cả danh mục giảm 5%: lỗ chưa chốt 6.688.250", sub: "2 mã ở dưới mức cắt lỗ: FPT, VCB.",
    });
  });
  test("all up, none under its stop", () => {
    expect(assumedTitle(moved(2.5, 9516625), { all: 2.5, own: { HPG: 2.5 } })).toEqual({
      title: "Nếu cả danh mục tăng 2,5%: lãi chưa chốt 9.516.625", sub: "Không mã nào ở dưới mức cắt lỗ.",
    });
  });
  test("a listing without a stop is said not to be checked", () => {
    const some = rows({ HPG: { stop: null } });
    expect(assumedTitle(account({ rows: some }), { all: 0, own: {} }).sub)
      .toBe("Không mã nào ở dưới mức cắt lỗ. HPG chưa có mức cắt lỗ.");
    const none = held.rows.map((r) => ({ ...r, stop: null }));
    expect(assumedTitle(account({ rows: none }), { all: 0, own: {} }).sub).toBe("Chưa mã nào có mức cắt lỗ.");
  });
  test("nothing moved yet, then one listing on its own", () => {
    expect(assumedTitle(held, { all: 0, own: {} }).title).toBe("Kéo để giả định giá");
    expect(assumedTitle(held, { all: 0, own: { HPG: 1 } }).title).toBe("Theo giá giả định: lãi chưa chốt 4.115.000");
  });
});

describe("moves", () => {
  test("the query always names all, and each listing's own", () => {
    expect(moveQuery({ all: -5, own: { HPG: 0 } })).toBe("all=-5&pct.HPG=0");
    expect(moveQuery({ all: 0, own: {} })).toBe("all=0");
  });
  test("a listing's own move wins, even at 0", () => {
    const m = { all: -5, own: { HPG: 0 } };
    expect([moveOf(m, "HPG"), moveOf(m, "FPT")]).toEqual([0, -5]);
    expect(uniform(m)).toBe(false);
    expect(uniform({ all: -5, own: { HPG: -5 } })).toBe(true);
  });
});

describe("gaps and order", () => {
  const [hpg, , tcb] = held.rows;
  test("gaps", () => {
    expect(stopGap(hpg)).toBeCloseTo(2850 / 27650);
    expect(zoneGap(tcb)).toBeCloseTo(450 / 35450);
    expect(zoneGap({ ...tcb, price: 34500 })).toBe(0);
    expect([stopGap({ ...hpg, stop: null }), zoneGap(hpg), stopGap({ ...hpg, price: null })]).toEqual([null, null, null]);
    expect(symbols(unpriced(account({ rows: rows({ FPT: { price: null } }) })))).toEqual(["FPT"]);
  });
  test("each sort, without touching the rows", () => {
    expect(symbols(sortRows(held.rows, "stop"))).toEqual(["VCB", "FPT", "HPG", "MWG", "TCB"]);
    expect(symbols(sortRows(held.rows, "weight"))).toEqual(["FPT", "HPG", "TCB", "MWG", "VCB"]);
    expect(symbols(sortRows(held.rows, "zone"))).toEqual(["TCB", "FPT", "HPG", "MWG", "VCB"]);
    expect(symbols(held.rows)).toEqual(["HPG", "FPT", "TCB", "MWG", "VCB"]);
  });
  test("by weight also when the cash, and so every weight, is unknown", () => {
    const unweighed = held.rows.map((r) => ({ ...r, weight: null })).reverse();
    expect(symbols(sortRows(unweighed, "weight"))).toEqual(["FPT", "HPG", "TCB", "MWG", "VCB"]);
  });
  test("a listing without the number comes last", () => {
    expect(symbols(sortRows(rows({ VCB: { stop: null }, FPT: { stop: null } }), "stop"))).toEqual(["HPG", "MWG", "TCB", "FPT", "VCB"]);
  });
});

describe("figures", () => {
  const list = (a: Account) => figures(a, DAY);
  test("the six, named and noted", () => {
    expect(list(held).map((f) => [f.name, f.value, f.note, f.tone])).toEqual([
      ["Hôm nay", "+265.000", "", "up"],
      ["Lãi/lỗ chưa chốt", "+4.115.000", "+1,94%", "up"],
      ["Nếu bán hết", "+3.574.838", "đã trừ phí và thuế", "up"],
      ["Tổng tài sản", "312.465.000", "", ""],
      ["Cổ phiếu", "216.065.000", "69,1% vốn", ""],
      ["Tiền mặt", "96.400.000", "30,9% vốn", ""],
    ]);
    expect(list(account({ source: "close", as_of: "2026-11-05", ref_as_of: "2026-11-04" }))[0].name).toBe("Phiên 05/11");
  });
  test("a missing price is named, and no share of capital is written", () => {
    const got = list(account({ rows: rows({ FPT: { price: null, value: null, day: null, unrealized: null } }) }));
    for (const f of got.slice(0, 5)) expect(f.note).toContain("chưa gồm FPT");
    expect(got[5].note).toBe("");
    expect(got.map((f) => f.note).join(" ")).not.toContain("% vốn");
  });
  test("with no day result at all, only a missing price is noted on it", () => {
    const noDay = held.rows.map((r) => ({ ...r, day: null }));
    expect(list(account({ day: null, rows: noDay }))[0].note).toBe("");
    const unread = noDay.map((r) => (r.symbol === "FPT" ? { ...r, price: null } : r));
    expect(list(account({ day: null, rows: unread }))[0].note).toBe("chưa gồm FPT");
  });
  test("a missing cost touches the gains only", () => {
    const got = list(account({ rows: rows({ FPT: { cost: null, unrealized: null } }) }));
    expect(got.filter((f) => f.note.includes("chưa gồm FPT")).map((f) => f.name)).toEqual(["Lãi/lỗ chưa chốt", "Nếu bán hết"]);
  });
  test("assumed, beside the real", () => {
    const assumed = account({ capital: 301661750, stocks: 205261750, unrealized: -6688250, if_sold: -7201404, change: -10803250 });
    expect(assumedFigures(held, assumed).map((f) => [f.name, f.value, f.note, f.tone])).toEqual([
      ["Tổng tài sản", "301.661.750", "thật 312.465.000", ""],
      ["Thay đổi", "−10.803.250", "so với số thật", "down"],
      ["Lãi/lỗ chưa chốt", "−6.688.250", "thật +4.115.000", "down"],
      ["Nếu bán hết", "−7.201.404", "thật +3.574.838", "down"],
      ["Cổ phiếu", "205.261.750", "thật 216.065.000", ""],
      ["Tiền mặt", "96.400.000", "không đổi", ""],
    ]);
  });
});

describe("no gain known for any listing", () => {
  // the server sums nothing into 0
  const unknown = account({ rows: held.rows.map((r) => ({ ...r, cost: null, unrealized: null })), unrealized: 0, unrealized_pct: null, if_sold: 0 });
  test("no 0 is written as the gain", () => {
    expect(figures(unknown, DAY).slice(1, 3).map((f) => [f.value, f.tone])).toEqual([["—", "flat"], ["—", "flat"]]);
    expect(assumedFigures(unknown, unknown).slice(2, 4).map((f) => [f.value, f.note.split(",")[0]])).toEqual([["—", "thật —"], ["—", "thật —"]]);
    expect(assumedTitle(unknown, { all: -5, own: {} }).title).toBe("Nếu cả danh mục giảm 5%");
    expect(assumedTitle(unknown, { all: 0, own: { HPG: 1 } }).title).toBe("Theo giá giả định");
  });
});

describe("scaleX", () => {
  test("the price stands in the middle, −13% and +11% at the ends", () => {
    for (const price of [27650, 112300, 35450]) {
      expect(scaleX(price, price).x).toBeCloseTo(54.17, 2);
      expect(scaleX(price * 0.87, price)).toEqual({ x: 0, off: "" });
      expect(scaleX(price * 1.11, price)).toEqual({ x: 100, off: "" });
      expect(scaleX(price * 0.5, price)).toEqual({ x: 0, off: "‹" });
      expect(scaleX(price * 1.5, price)).toEqual({ x: 100, off: "›" });
    }
  });
});
