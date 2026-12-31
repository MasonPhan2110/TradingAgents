import { describe, expect, test } from "vitest";
import type { Alert, Overview, Tile, WaitingFor } from "./api";
import { overview, tile } from "./fixtures";
import { actionVi, dayLabel, groups, headline, isEmpty, keepOrder, reason, rowAlert } from "./today";

const alert = (kind: string, level: Alert["level"] = "watch", symbol = "TCB", more: Partial<Alert> = {}): Alert =>
  ({ at: "10:00", level, symbol, kind, message: "cũ", active: true, ...more });
const at = (o: Partial<Overview>): Overview => ({ ...overview, alerts: [], ...o });
const held = (more: Partial<Tile> = {}) => tile({ symbol: "TCB", held: true, price: 60000, ref: 60000, stop: 59700, ...more });

test("action words", () => {
  expect(actionVi).toEqual({ buy: "mua", add: "mua thêm", hold: "giữ", trim: "giảm bớt", sell: "bán" });
});

test("keepOrder preserves rows within their group while allowing new rows", () => {
  const previous = groups(at({ tiles: [tile({ symbol: "A", weight: 0.1 }), tile({ symbol: "B", weight: 0.2 })] }));
  const next = groups(at({ tiles: [tile({ symbol: "B", weight: 0.9 }), tile({ symbol: "A", weight: 0.8 }), tile({ symbol: "C", weight: 0.7 })] }));
  previous[0].tiles = [previous[0].tiles[1], previous[0].tiles[0]];
  expect(keepOrder(previous, next)[0].tiles.map((t) => t.symbol)).toEqual(["A", "B", "C"]);
});

describe("rowAlert", () => {
  const t = held({ todo: "buy" });
  test("the worst level wins, the latest among equals", () => {
    const list = [alert("near_stop"), alert("move", "action", "TCB", { at: "09:30" }),
      alert("floor", "action", "TCB", { at: "11:00" }), alert("stop", "action", "VCB", { at: "12:00" })];
    expect(rowAlert(t, list)?.kind).toBe("floor");
  });
  test("to_sell and passed alerts are not price alerts", () => {
    expect(rowAlert(t, [alert("to_sell"), alert("stop", "watch", "TCB", { active: false })])).toBeNull();
  });
  test("an alert without the active mark counts", () => {
    expect(rowAlert(t, [alert("stop", "watch", "TCB", { active: undefined })])?.kind).toBe("stop");
  });
  test.each(["in_zone", "buy_under_stop"])("%s is dropped unless the listing is to buy", (kind) => {
    expect(rowAlert(t, [alert(kind)])?.kind).toBe(kind);
    expect(rowAlert(held({ todo: "wait" }), [alert(kind)])).toBeNull();
    expect(rowAlert(held({ todo: null }), [alert(kind)])).toBeNull();
  });
});

describe("groups", () => {
  const tiles = [
    tile({ symbol: "BUY", todo: "buy", weight: 0.01 }),
    tile({ symbol: "SEL", held: true, todo: "sell", weight: 0.5 }),
    tile({ symbol: "WAI", todo: "wait" }),
    tile({ symbol: "HLD", held: true, todo: null, weight: 0.1 }),
    tile({ symbol: "SEE", todo: null }),
    tile({ symbol: "LOW", held: true, todo: "trim", weight: 0.02 }),
    tile({ symbol: "TOP", held: true, todo: null, weight: 0.03 }),
    tile({ symbol: "BIG", held: true, todo: null, weight: 0.3 }),
  ];
  const alerts = [alert("near_stop", "watch", "LOW"), alert("near_stop", "watch", "BIG"), alert("stop", "action", "TOP")];
  const shape = (o: Overview) => groups(o).map((g) => [g.title, g.note, g.tiles.map((t) => t.symbol).join(" ")]);

  test("in the session: urgent by level then weight, then the rest", () => {
    expect(shape(at({ phase: "open", tiles, alerts }))).toEqual([
      ["Cần xem bây giờ", "Xếp theo mức cảnh báo, rồi theo tỷ trọng", "TOP BIG LOW"],
      ["Kế hoạch còn mở", "Có việc cần làm theo kế hoạch", "SEL BUY"],
      ["Chờ điều kiện", "Mua khi đủ điều kiện hoặc đủ tiền", "WAI"],
      ["Chỉ giữ", "Không có việc theo kế hoạch", "HLD"],
      ["Theo dõi", "Có trong kế hoạch, chưa nắm giữ", "SEE"],
    ]);
  });
  test.each(["before", "none"] as const)("%s: no urgent group, the plan's work of the day", (phase) => {
    expect(shape(at({ phase, tiles, alerts }))[0]).toEqual(["Việc theo kế hoạch", "Có việc cần làm theo kế hoạch", "SEL LOW BUY"]);
  });
  test("after the session the open work keeps its name", () => {
    expect(shape(at({ phase: "after", tiles, alerts }))[0][0]).toBe("Kế hoạch còn mở");
  });
  test("without a plan the holdings are only held", () => {
    const got = shape(at({ plan: null, tiles: [tile({ symbol: "HLD", held: true, todo: null })] }));
    expect(got).toEqual([["Đang giữ", "Chưa có việc vì chưa có kế hoạch", "HLD"]]);
  });
  test("every listing is in exactly one group", () => {
    for (const phase of ["none", "before", "open", "after"] as const) {
      const ids = groups({ ...overview, phase }).flatMap((g) => g.tiles.map((t) => t.symbol));
      expect([...ids].sort()).toEqual(overview.tiles.map((t) => t.symbol).sort());
    }
  });
  test("a server without todo gives one plain group", () => {
    const { todo: _t, ...old } = tile({ symbol: "TCB" });
    expect(groups({ ...overview, tiles: [old as Tile] }).map((g) => [g.id, g.title, g.note]))
      .toEqual([["all", "Danh mục và kế hoạch", ""]]);
  });
});

describe("held alert wording", () => {
  test("take profit says the current distance after the condition is over", () => {
    expect(reason(held({ price: 59000, take_profit: 60000 }), alert("take_profit", "watch", "TCB", { holds: false }), false))
      .toContain("Cách mức chốt lời");
  });

  test.each(["floor", "ceiling"] as const)("%s says the price left the zone", (kind) => {
    expect(reason(held(), alert(kind, "watch", "TCB", { holds: false }), false))
      .toContain(kind === "floor" ? "Giá vừa rời vùng sát sàn." : "Giá vừa rời vùng sát trần.");
  });

  test("a buy waiting on its stop says it must stay calm for two minutes after recovery", () => {
    expect(reason(held({ todo: "wait", waiting_for: { kind: "stop" }, plan_stop: 55000, price: 56000 }), null, false))
      .toContain("chờ đủ 2 phút");
  });
});

describe("headline", () => {
  const work = [tile({ symbol: "ACB", todo: "buy", weight: 0.2 }), tile({ symbol: "MWG", held: true, todo: "trim", weight: 0.1 })];
  const acct = (more: Partial<Overview["account"]>): Overview["account"] =>
    ({ ...overview.account, source: "close", as_of: "2026-11-06", ref_as_of: "2026-11-05", day: 265000, ...more });
  const closePrice = { kind: "close" as const, at: "2026-11-06" };
  const under = (symbol: string, price = 59700) => held({ symbol, price, kind: "close", stop: 55000, session_stop: 59700 });
  const stops = (...symbols: string[]) => ({
    tiles: symbols.map((s) => held({ symbol: s, todo: null })),
    alerts: symbols.map((s) => alert("stop", "action", s)),
  });
  const five = ["A", "B", "C", "D", "E"].map((s) => tile({ symbol: s, todo: "buy" }));
  const none = { source: null, as_of: null };

  test.each<[string, Partial<Overview>, string]>([
    ["nothing at all", { account: none, plan: null, indices: {}, price: null, scan: { running: false }, tiles: [] }, "Chưa có dữ liệu"],
    ["a stop from 14:15", stops("MSN"), "MSN dưới cắt lỗ: quyết định trước phiên ATC"],
    ["two stops", stops("MSN", "VCB"), "MSN, VCB dưới cắt lỗ: quyết định trước phiên ATC"],
    ["seven stops", stops("A", "B", "C", "D", "E", "F", "G"), "A, B, C và 4 mã khác dưới cắt lỗ: quyết định trước phiên ATC"],
    ["the index past the cut", { alerts: [alert("cross_cut", "action", "VNINDEX")] },
      "VNINDEX đang vượt ngưỡng giảm tỷ trọng, chỉ tính khi đóng cửa"],
    ["the index falling", {
      alerts: [alert("fall", "action", "VNINDEX")],
      indices: { VNINDEX: { ...overview.indices.VNINDEX, change: -0.032 } },
    }, "VNINDEX giảm 3,2% trong ngày"],
    ["price alerts", {
      tiles: [held({ symbol: "VCB", todo: null }), tile({ symbol: "ACB", todo: "buy" })],
      alerts: [alert("in_zone", "info", "ACB"), alert("near_stop", "watch", "VCB")],
    }, "Cần xem 2 mã: VCB gần cắt lỗ, ACB trong vùng mua"],
    ["nothing urgent", { tiles: work, alerts: [alert("stop", "action", "MWG", { active: false })] }, "Chưa có gì cần xem ngay"],
    ["before, with work", { phase: "before", tiles: work }, "Kế hoạch hôm nay có 2 việc: ACB mua, MWG giảm bớt"],
    ["before, much work", { phase: "before", tiles: five }, "Kế hoạch hôm nay có 5 việc: A mua, B mua, C mua và 2 mã khác"],
    ["before, no work", { phase: "before", tiles: [] }, "Kế hoạch hôm nay không có việc mới"],
    ["no session", { phase: "none" }, "Hôm nay không có phiên"],
    ["no price of today", { phase: "after", price: { kind: "close", at: "2026-11-05" } }, "Chưa có số của hôm nay"],
    ["close without account", { phase: "after", price: closePrice, account: acct({ as_of: "2026-11-05" }) },
      "Đã có giá đóng cửa, chưa đọc được tài khoản"],
    ["close, account never read", { phase: "after", price: closePrice, account: none },
      "Đã có giá đóng cửa, chưa đọc được tài khoản"],
    ["no close yet", { phase: "after", price: { kind: "last", at: "14:45" }, account: acct({ source: "last", as_of: "2026-11-06T14:45" }) },
      "Hôm nay lãi 265.000, chưa có kết luận theo giá đóng cửa"],
    ["no close, no account", { phase: "after", price: { kind: "last", at: "14:45" }, account: none },
      "Chưa có kết luận theo giá đóng cửa"],
    ["no close, older account", { phase: "after", price: { kind: "last", at: "14:45" }, account: acct({ as_of: "2026-11-05", ref_as_of: "2026-11-04" }) },
      "Phiên 05/11 lãi 265.000, chưa có kết luận theo giá đóng cửa"],
    ["closed, the account is today's book", { phase: "after", price: closePrice, account: acct({ source: "last", as_of: "2026-11-06T14:45" }) },
      "Hôm nay lãi 265.000, chưa có kết luận theo giá đóng cửa"],
    ["closed, all above the stop", { phase: "after", price: closePrice, account: acct({}), tiles: [under("VCB", 59800)] },
      "Hôm nay lãi 265.000, không mã nào đóng cửa dưới cắt lỗ"],
    ["closed on the stop", { phase: "after", price: closePrice, account: acct({ day: -265000 }), tiles: [under("VCB")] },
      "Hôm nay lỗ 265.000, 1 mã đóng cửa dưới cắt lỗ: VCB"],
    ["closed, flat", { phase: "after", price: closePrice, account: acct({ day: 0 }), tiles: [] },
      "Hôm nay không đổi, không mã nào đóng cửa dưới cắt lỗ"],
    ["closed, over two sessions", { phase: "after", price: closePrice, account: acct({ ref_as_of: "2026-11-04" }), tiles: [] },
      "Từ 04/11 tới 06/11 lãi 265.000, không mã nào đóng cửa dưới cắt lỗ"],
    ["closed, no day result", { phase: "after", price: closePrice, account: acct({ day: null }), tiles: [under("VCB")] },
      "1 mã đóng cửa dưới cắt lỗ: VCB"],
  ])("%s", (_name, o, title) => {
    expect(headline(at(o)).title).toBe(title);
  });

  test("a later action alert does not hide the stop to decide on", () => {
    const o = stops("MSN");
    const got = headline(at({ ...o, alerts: [...o.alerts, alert("floor", "action", "MSN", { at: "14:20" })] }));
    expect(got.title).toBe("MSN dưới cắt lỗ: quyết định trước phiên ATC");
    expect(got.sub).toContain("Phiên ATC bắt đầu lúc 14:30.");
  });

  test.each<[string, Partial<Overview>, string]>([
    ["work and fills", { tiles: work, fills_today: 2 }, "Kế hoạch còn 2 việc. Hôm nay khớp 2 lần."],
    ["zero parts are left out", { tiles: [], fills_today: 0 }, ""],
    ["ATC first", { ...stops("MSN"), fills_today: 1 }, "Phiên ATC bắt đầu lúc 14:30. Hôm nay khớp 1 lần."],
    ["before", { phase: "before" }, "Phiên mở lúc 9:00."],
    ["no session", { phase: "none" }, "Số dưới đây là của phiên gần nhất."],
    ["after, no close", { phase: "after", price: { kind: "last", at: "14:45" } }, "Chạy báo cáo chiều để có giá đóng cửa."],
    ["after, no account", { phase: "after", price: closePrice, account: none }, "Báo cáo chiều chạy không có tài khoản TCBS."],
    ["after, today's book only", { phase: "after", price: closePrice, account: acct({ source: "last", as_of: "2026-11-06T14:45" }) },
      "Báo cáo chiều chạy không có tài khoản TCBS."],
    ["after, done", { phase: "after", price: closePrice, account: acct({}) }, ""],
  ])("sub: %s", (_name, o, sub) => {
    expect(headline(at(o)).sub).toBe(sub);
  });

  describe("with KILL on", () => {
    const five2 = [...five.slice(0, 4), tile({ symbol: "MWG", held: true, todo: "trim", weight: 0.1 }),
      held({ symbol: "VCB", todo: "sell", weight: 0.2 })];
    test("before: buys are neither named nor counted, sells stay", () => {
      expect(headline(at({ phase: "before", tiles: five2 }), true).title).toBe("Kế hoạch hôm nay có 2 việc: VCB bán, MWG giảm bớt");
      expect(headline(at({ phase: "before", tiles: five }), true).title).toBe("Kế hoạch hôm nay không có việc mới");
    });
    test("in the session: no buy in the count, nor for its zone in the names", () => {
      const o = at({ fills_today: 0, tiles: five2, alerts: [alert("in_zone", "info", "A"), alert("near_stop", "watch", "VCB")] });
      expect(headline(o, true)).toEqual({ title: "Cần xem 1 mã: VCB gần cắt lỗ", sub: "Kế hoạch còn 2 việc." });
      expect(headline({ ...o, tiles: five, alerts: [alert("in_zone", "info", "A")] }, true)).toEqual({ title: "Chưa có gì cần xem ngay", sub: "" });
    });
    test.each(["before", "open", "after"] as const)("%s: the groups hold the work that is counted", (phase) => {
      const got = groups(at({ phase, tiles: five2, alerts: [alert("in_zone", "info", "A")] }), true);
      expect(got.map((g) => [g.id, g.tiles.map((t) => t.symbol).join(" ")])).toEqual([["open", "VCB MWG"], ["wait", "A B C D"]]);
    });
  });

  test("isEmpty", () => {
    expect(isEmpty(overview)).toBe(false);
    expect(isEmpty(at({ account: none, plan: null, indices: {}, price: null, scan: { running: false } }))).toBe(true);
  });
});

describe("reason", () => {
  const tranche = (price: unknown, breadth: unknown[] = [], n = 2, text = "") =>
    ({ kind: "tranche", tranche: n, price, breadth, text }) as WaitingFor;
  const rule = { index: "VNINDEX", direction: "above", level: 1745, sessions: 2 };
  const b = (measure: string, level: number, sessions = 3, direction = "above") => ({ measure, level, sessions, direction });
  const buy = { todo: "buy" as const, price: 30000, stop: 27000, zone: [29000, 29800] as [number, number], target: 0.063, weight: 0.01 };

  test.each<[string, Partial<Tile>, Alert | null, string]>([
    ["stop, watch", { price: 59400 }, alert("stop"),
      "Đang dưới mức cắt lỗ 300 đồng (0,5%). Chưa phải tín hiệu bán, vì cắt lỗ tính theo giá đóng cửa. Xem lại từ 14:15."],
    ["stop, action", { price: 59400 }, alert("stop", "action"),
      "Đang dưới mức cắt lỗ 300 đồng (0,5%). Quyết định trước phiên ATC 14:30."],
    ["near stop", { at_stop: -870000 }, alert("near_stop"),
      "Cách mức cắt lỗ 300 đồng (0,5%). Nếu đóng cửa ở mức đó, lỗ 870.000."],
    ["near a stop above cost", { at_stop: 870000 }, alert("near_stop"),
      "Cách mức cắt lỗ 300 đồng (0,5%). Nếu đóng cửa ở mức đó, lãi 870.000."],
    ["near stop, no figure", {}, alert("near_stop"), "Cách mức cắt lỗ 300 đồng (0,5%)."],
    ["back above after a stop alert", {}, alert("stop"), "Cách mức cắt lỗ 300 đồng (0,5%)."],
    ["take profit", { take_profit: 70000, stop: null }, alert("take_profit", "action"), "Đã tới mức chốt lời 70.000. Chưa có mức cắt lỗ."],
    ["floor", { stop: null }, alert("floor", "action"), "Giá sát sàn, có thể không bán được. Chưa có mức cắt lỗ."],
    ["ceiling", { held: false }, alert("ceiling", "action"), "Giá sát trần. Trong kế hoạch, chưa có việc."],
    ["move", { price: 63120, held: false }, alert("move"), "Biến động +5,2% trong ngày. Trong kế hoạch, chưa có việc."],
    ["strong move", { price: 63120, held: false }, alert("move", "action"),
      "Biến động +5,2% trong ngày. Cần tìm nguyên nhân. Trong kế hoạch, chưa có việc."],
    ["no quote", { price: null }, alert("no_quote"), "Không đọc được giá."],
    ["in zone", { ...buy, price: 29500, held: false, target: 0.046 }, alert("in_zone", "info"),
      "Trong vùng mua 29.000–29.800. Mục tiêu 4,6%: cần mua."],
    ["under the plan's stop, alerted", { ...buy, price: 26000 }, alert("buy_under_stop"),
      "Giá đang dưới mức cắt lỗ của kế hoạch, đừng mua theo."],
    ["sell, off the plan", { todo: "sell", action: null, target: 0, review: { action: "hold", day: "2026-12-02" } }, null,
      "Không có trong kế hoạch, cần bán. Lần xem lại 02/12 ghi giữ."],
    ["sell, off the plan, review agrees", { todo: "sell", action: null, target: 0, review: { action: "sell", day: "2026-12-02" } }, null,
      "Không có trong kế hoạch, cần bán."],
    ["sell without a ranking", { todo: "sell", action: null, target: null, review: { action: "sell", day: "2026-12-02" } }, null,
      "Lần xem lại 02/12 ghi bán."],
    ["sell, in the plan", { todo: "sell", action: "hold", review: { action: "sell", day: "2026-12-02" } }, null,
      "Lần xem lại 02/12 ghi bán. Kế hoạch ghi giữ."],
    ["trim", { todo: "trim", weight: 0.12, target: 0.09 }, null, "Tỷ trọng 12,0%, mục tiêu 9,0%: cần bán bớt."],
    ["buy more, above the zone", buy, null, "Tỷ trọng 1,0%, mục tiêu 6,3%: cần mua thêm. Giá trên vùng mua 29.000–29.800."],
    ["buy, below the zone", { ...buy, price: 28000, held: false, target: 0.046 }, null,
      "Mục tiêu 4,6%: cần mua. Giá dưới vùng mua 29.000–29.800."],
    ["buy, in the zone", { ...buy, price: 29500, held: false, target: 0.046 }, null,
      "Mục tiêu 4,6%: cần mua. Trong vùng mua 29.000–29.800."],
    ["buy at the stop", { ...buy, price: 27000 }, null, "Giá đang dưới mức cắt lỗ của kế hoạch, đừng mua theo."],
    ["wait under the stop", { todo: "wait", price: 26000, stop: 27000, waiting_for: tranche(rule) }, null,
      "Chờ đợt 2: VNINDEX đóng cửa từ 1.745 trở lên, 2 phiên liên tiếp. Giá đang dưới mức cắt lỗ của kế hoạch, đừng mua theo."],
    ["wait for cash under the stop", { todo: "wait", price: 26000, stop: 27000, waiting_for: { kind: "cash" } }, null,
      "Chưa đủ tiền mặt để mua. Giá đang dưới mức cắt lỗ của kế hoạch, đừng mua theo."],
    ["buy_under_stop, the review's stop below the plan's", { ...buy, price: 28000, stop: 25000, order: { side: "buy", shares: 100 } },
      alert("buy_under_stop"), "Giá đang dưới mức cắt lỗ của kế hoạch, đừng mua theo."],
    ["the zone is the server's two levels", { ...buy, price: 65000, stop: 60000, held: false, target: 0.046,
      zone: [64400, 66000], entry_zone: [64400, 66000, 64366] as unknown as [number, number] }, null,
      "Mục tiêu 4,6%: cần mua. Trong vùng mua 64.400–66.000."],
    ["in_zone, price now above", { ...buy, held: false, target: 0.046 }, alert("in_zone", "info"),
      "Giá trên vùng mua 29.000–29.800. Mục tiêu 4,6%: cần mua."],
    ["in_zone, price now below", { ...buy, price: 28000, held: false, target: 0.046 }, alert("in_zone", "info"),
      "Giá dưới vùng mua 29.000–29.800. Mục tiêu 4,6%: cần mua."],
    ["price on the stop, watch", { price: 59700 }, alert("stop"),
      "Đang ở đúng mức cắt lỗ. Chưa phải tín hiệu bán, vì cắt lỗ tính theo giá đóng cửa. Xem lại từ 14:15."],
    ["price on the stop, action", { price: 59700 }, alert("stop", "action"),
      "Đang ở đúng mức cắt lỗ. Quyết định trước phiên ATC 14:30."],
    ["held on the stop", { price: 59700 }, null, "Đang ở đúng mức cắt lỗ."],
    ["morning order", { todo: "sell", action: null, target: 0, order: { side: "sell", shares: 300 } }, null,
      "Không có trong kế hoạch, cần bán. Theo báo cáo sáng: bán 300 cổ phiếu."],
    ["wait for cash", { todo: "wait", waiting_for: { kind: "cash" } }, null, "Chưa đủ tiền mặt để mua."],
    ["wait for the index", { todo: "wait", waiting_for: tranche(rule, [], 3) }, null,
      "Chờ đợt 3: VNINDEX đóng cửa từ 1.745 trở lên, 2 phiên liên tiếp."],
    ["index below", { todo: "wait", waiting_for: tranche({ ...rule, direction: "below", sessions: 1 }) }, null,
      "Chờ đợt 2: VNINDEX đóng cửa từ 1.745 trở xuống."],
    ["wait for breadth", { todo: "wait", waiting_for: tranche(null, [b("above_ma50", 40), b("foreign_net", 0)]) }, null,
      "Chờ đợt 2: từ 40% số mã trên MA50 và khối ngoại mua ròng, 3 phiên liên tiếp."],
    ["different sessions", { todo: "wait", waiting_for: tranche(rule, [b("above_ma200", 40), b("foreign_net", 0, 1, "below")]) }, null,
      "Chờ đợt 2: VNINDEX đóng cửa từ 1.745 trở lên, 2 phiên liên tiếp và từ 40% số mã trên MA200, 3 phiên liên tiếp và khối ngoại bán ròng."],
    ["other levels", { todo: "wait", waiting_for: tranche(null, [b("up_20d", 30, 1, "below"), b("foreign_net", 2, 1)]) }, null,
      "Chờ đợt 2: từ 30% số mã tăng trong 20 phiên trở xuống và khối ngoại từ 2% khối lượng."],
    ["no rule", { todo: "wait", waiting_for: tranche(null, [], 2, "sau mùa báo cáo quý.") }, null, "Chờ đợt 2: sau mùa báo cáo quý."],
    ["held, nothing due", { price: 66000, stop: 64000, todo: null }, null, "Cách mức cắt lỗ 2.000 đồng (3,0%)."],
    ["held under the stop", { price: 59400 }, null, "Đang dưới mức cắt lỗ 300 đồng (0,5%)."],
    ["held, no stop", { stop: null }, null, "Chưa có mức cắt lỗ."],
    ["not held, nothing due", { held: false }, null, "Trong kế hoạch, chưa có việc."],
    ["neither held nor in the plan", { held: false, action: null, stop: null }, null, "Không có trong kế hoạch và chưa nắm giữ."],
  ])("%s", (_name, more, a, text) => {
    expect(reason(held({ todo: null, ...more }), a, false)).toBe(text);
  });

  test("KILL replaces a buy's plan sentence only", () => {
    expect(reason(held(buy), null, true)).toBe("KILL đang bật, không mua mới.");
    expect(reason(held({ todo: "trim", weight: 0.12, target: 0.09 }), null, true)).toBe("Tỷ trọng 12,0%, mục tiêu 9,0%: cần bán bớt.");
  });

  test("a server without todo gives no sentence", () => {
    const { todo: _t, ...old } = held();
    expect(reason(old as Tile, alert("stop"), false)).toBe("");
  });

  test("missing numbers never reach the text", () => {
    const gone = { price: null, ref: null, stop: null, weight: null, target: null };
    for (const todo of ["sell", "trim", "buy", "wait", null] as const) {
      expect(reason(tile({ todo, ...gone }), null, false)).not.toMatch(/NaN|null|undefined/);
      for (const kind of ["stop", "near_stop", "take_profit", "move", "in_zone"])
        expect(reason(tile({ todo, ...gone }), alert(kind), false)).not.toMatch(/NaN|null|undefined|—/);
    }
  });
});

describe("dayLabel", () => {
  const label = (day: string, source: "live" | "last" | "close", as_of: string, ref_as_of: string | null) =>
    dayLabel({ ...overview, day, account: { ...overview.account, source, as_of, ref_as_of } });
  test.each([
    ["live", "2026-11-06", "live" as const, "2026-11-06T13:14", "2026-11-05", "Hôm nay"],
    ["last", "2026-11-06", "last" as const, "2026-11-06T14:45", null, "Hôm nay"],
    ["today's close over a weekend", "2026-11-30", "close" as const, "2026-11-30", "2026-11-27", "Hôm nay"],
    ["an older close", "2026-12-02", "close" as const, "2026-12-01", "2026-11-30", "Phiên 01/12"],
    ["an older day's last scan is not today's", "2026-12-02", "last" as const, "2026-12-01T14:40", "2026-11-30", "Phiên 01/12"],
    ["nor is one over two sessions", "2026-12-02", "last" as const, "2026-12-01T14:40", "2026-11-27", "Từ 27/11 tới 01/12"],
    ["a result over two sessions is not called today's", "2026-11-30", "close" as const, "2026-11-30", "2026-11-26", "Từ 26/11 tới 30/11"],
  ])("%s", (_name, day, source, asOf, ref, want) => {
    expect(label(day, source, asOf, ref)).toBe(want);
  });
});

describe("real days", () => {
  const atc = (now: string) => at({ fills_today: 0, now: `2026-11-06T${now}:00+07:00`, tiles: [held({ symbol: "MSN", price: 59400, todo: null })],
    alerts: [alert("stop", "action", "MSN")] });
  const msn = held({ symbol: "MSN", price: 59400, todo: null });

  test.each([["14:33", "14:33"], ["14:33", "14:40"]])("the stop is said over a move of the same level (%s, %s)", (stopAt, moveAt) => {
    const list = [alert("stop", "action", "TCB", { at: stopAt }), alert("move", "action", "TCB", { at: moveAt })];
    expect(rowAlert(held(), list)?.kind).toBe("stop");
    expect(rowAlert(held(), [...list].reverse())?.kind).toBe("stop");
  });
  test.each([["stop", "take_profit"], ["floor", "near_stop"], ["ceiling", "near_stop"], ["take_profit", "near_stop"],
    ["near_stop", "buy_under_stop"], ["buy_under_stop", "move"], ["move", "in_zone"]])("%s before %s", (first, second) => {
    const t = held({ todo: "buy" });
    const list = [alert(second, "watch", "TCB", { at: "11:00" }), alert(first, "watch", "TCB", { at: "10:00" })];
    expect(rowAlert(t, list)?.kind).toBe(first);
  });
  test("the level still comes first, and the time within a kind", () => {
    expect(rowAlert(held(), [alert("stop"), alert("move", "action")])?.kind).toBe("move");
    expect(rowAlert(held(), [alert("stop", "watch", "TCB", { at: "09:00" }), alert("stop", "watch", "TCB", { at: "11:00" })])?.at)
      .toBe("11:00");
  });

  test.each([
    ["14:29", "MSN dưới cắt lỗ: quyết định trước phiên ATC", "Phiên ATC bắt đầu lúc 14:30.", "Quyết định trước phiên ATC 14:30."],
    ["14:30", "MSN dưới cắt lỗ: đang là phiên ATC", "Phiên ATC tới 14:45.", "Đang là phiên ATC, tới 14:45."],
    ["14:45", "MSN dưới cắt lỗ: chờ giá đóng cửa", "", "Chờ giá đóng cửa."],
  ])("the ATC words at %s", (now, title, sub, row) => {
    const got = headline(atc(now));
    expect([got.title, got.sub]).toEqual([title, sub]);
    expect(reason(msn, alert("stop", "action", "MSN"), false, now)).toBe(`Đang dưới mức cắt lỗ 300 đồng (0,5%). ${row}`);
  });

  const buy = (more: Partial<Tile> = {}) => tile({ symbol: "TCB", todo: "buy", price: 28000, stop: 25000, plan_stop: 29000,
    target: 0.05, order: { side: "buy", shares: 100 }, ...more });
  const UNDER = "Giá đang dưới mức cắt lỗ của kế hoạch, đừng mua theo.";
  test("a buy under the plan's stop never says to buy, though the stop in force is lower", () => {
    expect(reason(buy(), null, false)).toBe(UNDER);
    expect(reason(buy({ price: 29000 }), alert("ceiling", "action"), false)).toBe(`Giá sát trần. ${UNDER}`);
  });
  test("a pick the server holds back for the stop says it once, with or without the old alert", () => {
    const t = buy({ todo: "wait", waiting_for: { kind: "stop" } });
    expect(reason(t, null, false)).toBe(UNDER);
    expect(reason(t, alert("buy_under_stop"), false)).toBe(UNDER);
    expect(reason(t, null, true)).toBe(UNDER);
    expect(rowAlert(t, [alert("buy_under_stop", "watch", t.symbol)])).toBeNull();
    const o = at({ phase: "open", tiles: [{ ...t, points: [] } as Tile], alerts: [alert("buy_under_stop", "watch", t.symbol)] });
    expect(headline(o).title).toBe("Chưa có gì cần xem ngay");
  });
  test("a waiting pick under it says so too", () => {
    expect(reason(buy({ todo: "wait", waiting_for: { kind: "cash" } }), null, false)).toBe(`Chưa đủ tiền mặt để mua. ${UNDER}`);
  });
  test("over it the buy is said; without a level of the plan's there is nothing to be under", () => {
    expect(reason(buy({ price: 30000 }), null, false)).toContain("cần mua");
    expect(reason(buy({ plan_stop: null, stop: 30000 }), null, false)).toContain("cần mua");
  });
  test("an older server's buy is judged by the stop in force", () => {
    const { plan_stop: _p, ...old } = buy({ stop: 29000 });
    expect(reason(old as Tile, null, false)).toBe(UNDER);
  });
});
