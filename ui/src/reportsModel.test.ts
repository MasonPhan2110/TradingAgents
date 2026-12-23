import { describe, expect, test } from "vitest";
import type { Report } from "./api";
import { address, fileTitle, linkedFile, matches, render, reportTitle } from "./reportsModel";

const report = (over: Partial<Report> = {}): Report => ({
  name: "HPG.VN_2026-12-21_14-05-00.md", type: "research", date: "2026-12-21", time: "14:05", ticker: "HPG.VN", basket: null,
  is_dir: false, ...over,
});
const doc = (markdown: string, options?: Parameters<typeof render>[1]) => {
  const div = document.createElement("div");
  div.innerHTML = render(markdown, options).html;
  return div;
};
const toc = (markdown: string) => render(markdown).toc.map((t) => [t.level, t.text]);

test("titles", () => {
  expect(reportTitle(report({ type: "morning", basket: "VN30", ticker: null }))).toBe("Báo cáo sáng 21/12");
  expect(reportTitle(report({ type: "evening", basket: "VN30", ticker: null }))).toBe("Báo cáo chiều 21/12");
  expect(reportTitle(report())).toBe("Phân tích HPG");
  expect(reportTitle(report({ ticker: "BTC-USD" }))).toBe("Phân tích BTC-USD");
  expect(reportTitle(report({ type: "ranking", basket: "VN30", ticker: null }))).toBe("Xếp hạng VN30");
});

test.each(["", "  ", "hpg", "HPG.VN", "phan tich", "PHÂN TÍCH", "21/12", "21/12/2026", "2026-12-21", "hpg 21/12"])("%j finds the report", (q) => {
  expect(matches(report(), q)).toBe(true);
});
test.each(["fpt", "22/12", "hpg 22/12", "xep hang", "14-05"])("%j does not", (q) => {
  expect(matches(report(), q)).toBe(false);
});

test("file, group, section and agent names in Vietnamese; unknown ones as they are", () => {
  expect(["Market Strategist", "CIO", "Cut-line Judge", "Summary", "Numbers by sector", "Ranking Committee", "Market Context"].map(fileTitle))
    .toEqual(["Quan điểm thị trường", "Quyết định của CIO", "Phán quyết vùng cắt", "Tất cả các mã", "Số liệu theo ngành",
      "Hội đồng xếp hạng", "Bối cảnh thị trường"]);
  expect(["Analyst Team Reports", "Market Analyst", "Bull Researcher"].map(fileTitle)).toEqual(["Phân tích", "Thị trường", "Phe mua"]);
  expect(["HPG", "constructor", "VIC (Overweight)"].map(fileTitle)).toEqual(["HPG", "constructor", "VIC (Overweight)"]);
});

test("addresses", () => {
  expect(address({})).toBe("#/reports");
  expect(address({ filter: "all" })).toBe("#/reports");
  expect(address({ filter: "ranking", report: "a b.md", file: "1/c.md" })).toBe("#/reports?filter=ranking&report=a%20b.md&file=1%2Fc.md");
  expect(address({ filter: "all", report: "a.md", from: "results", ranking: "R 1" })).toBe("#/reports?report=a.md&from=results&ranking=R%201");
});

test("a link is a file of the same report, from its root or from the file being read", () => {
  const files = ["1_decision/cio.md", "1_decision/stance.md", "3_cards/HPG.md"].map((path) => ({ path, title: path, group: "" }));
  const to = (href: string) => linkedFile(href, files, "1_decision/cio.md");
  expect(to("3_cards/HPG.md")).toBe("3_cards/HPG.md");
  expect(to("stance.md")).toBe("1_decision/stance.md");
  expect(to("../3_cards/HPG.md")).toBe("3_cards/HPG.md");
  expect(to("gone.md")).toBeUndefined();
  expect(linkedFile("./1/a.md", null)).toBe("1/a.md");
});

describe("render", () => {
  test("the program's title and its date bullets are dropped, the rest of the header stays", () => {
    const body = doc("# Basket Ranking Report: VN30\n\n- Analysis date: 2026-12-21\n- Generated: 2026-12-21 20:00:00\n- Shortlist: AAA, BBB\n\n## I. Market Context\n\ntext", { date: "2026-12-21" });
    expect(body.querySelector("h1")).toBeNull();
    expect(body.textContent).not.toMatch(/Basket Ranking|Analysis date|Generated/);
    expect([...body.querySelectorAll("li")].map((li) => li.textContent)).toEqual(["Shortlist: AAA, BBB"]);
    expect(doc("# Daily\n\n- Analysis date: x\n- Generated: y\n\ntext", { date: "x" }).querySelector("ul")).toBeNull();
    expect(doc("- Generated: y").textContent).toContain("Generated: y");
    expect(doc("text\n\n# A title").textContent).toContain("A title");
  });

  test("an analysis date that is not the day in the report's name stays, in Vietnamese", () => {
    const items = (date?: string) => [...doc("# T\n\n- Analysis date: 2026-12-20\n- Generated: 2026-12-21 00:10:00\n- Rating: Hold\n\ntext", { date })
      .querySelectorAll("li")].map((li) => li.textContent);
    expect(items("2026-12-21")).toEqual(["Ngày phân tích: 20/12/2026", "Rating: Hold"]);
    expect(items("2026-12-20")).toEqual(["Rating: Hold"]);
  });

  test("numbered sections: only they and ### make the contents, a model's own headings stay in the text", () => {
    const text = "# T\n\n## I. Analyst Team Reports\n\n### Market Analyst\n\n# Báo cáo\n\n## 1. Xu hướng\n\n## IV. Kế hoạch\n\n### Lệnh";
    expect(toc(text)).toEqual([[1, "Phân tích"], [2, "Thị trường"], [1, "Kế hoạch"], [2, "Lệnh"]]);
    const body = doc(text);
    expect([...body.querySelectorAll("h2")].map((h) => h.textContent)).toEqual(["Phân tích", "Kế hoạch"]);
    expect([...body.querySelectorAll("h4")].map((h) => h.textContent)).toEqual(["Báo cáo", "1. Xu hướng"]);
  });

  test("unnumbered sections, and texts without ##", () => {
    expect(toc("## A\n\n### B\n\n#### C")).toEqual([[1, "A"], [2, "B"]]);
    expect(toc("### A\n\n##### B\n\n###### C\n\n### D")).toEqual([[1, "A"], [2, "B"], [1, "D"]]);
    expect(toc("only text")).toEqual([]);
    expect(toc("##\n\n## A")).toEqual([[1, "A"]]);
  });

  test("equal headings have their own ids, and each entry's id is its heading's", () => {
    const text = "## Kết luận\n\na\n\n## Kết luận\n\nb";
    const { toc } = render(text);
    expect(new Set(toc.map((t) => t.id)).size).toBe(2);
    expect(toc[0].id).toMatch(/^muc-\d+$/);
    expect(doc(text).querySelector(`#${toc[1].id}`)!.nextElementSibling!.textContent).toBe("b");
  });

  test("marks, # and HTML in a heading: clean words in the contents", () => {
    expect(toc("## **I. Rủi ro** & `C#` <b>x</b>")).toEqual([[1, "Rủi ro & C# <b>x</b>"]]);
    expect(doc("## **I. Rủi ro**").querySelector("h2")!.innerHTML).toBe("<strong>Rủi ro</strong>");
  });

  test("a model's Summary is not the ranking's table of listings", () => {
    expect(toc("## Summary")).toEqual([[1, "Summary"]]);
  });

  test.each([
    "<script>alert(1)</script>", "a <img src=x onerror=alert(1)> b", "a <kbd><svg/onload=alert(1)> b", "<div onclick=alert(1)>x</div>",
    "## <img src=x onerror=alert(1)>", "| a |\n|---|\n| <kbd><svg/onload=alert(1)> |", "- <pre><iframe/src=x>",
  ])("HTML is shown as text: %s", (text) => {
    const body = doc(text);
    expect(body.querySelector("script, img, svg, kbd, iframe, pre, [onclick], [onerror], [onload]")).toBeNull();
    expect(body.textContent).toContain(text.match(/<.*>/)![0]);
  });

  test("links: http and https open a new tab, # and relative .md stay, anything else is only its words", () => {
    const link = (href: string) => doc(`[chữ](${href})`).querySelector("a");
    for (const href of ["https://example.com/a?x=1&amp;y=2", "http://example.com"]) {
      expect(link(href)).toHaveAttribute("target", "_blank");
      expect(link(href)).toHaveAttribute("rel", "noopener noreferrer");
    }
    expect(link("https://example.com/a?x=1&amp;y=2")).toHaveAttribute("href", "https://example.com/a?x=1&y=2");
    expect(link("1_decision/cio.md")).toHaveAttribute("href", "1_decision/cio.md");
    expect(link("1_decision/cio.md")).not.toHaveAttribute("target");
    expect(link("#x")).toHaveAttribute("href", "#x");
    for (const href of ["javascript:alert(1)", "JaVaScRiPt:alert(1)//.md", "javascript&colon;alert(1).md", "data:text/html,x", "//example.com/a.md",
      "/etc/a.md", "\\\\example.com/a.md", "file.txt", "mailto:a@example.com"]) {
      expect(link(href), href).toBeNull();
      expect(doc(`[chữ](${href})`).textContent).toContain("chữ");
    }
    expect(doc('[x](https://example.com/"onclick="alert(1))').querySelector("[onclick]")).toBeNull();
  });

  test("a link to a file of the report gets its address, everywhere in the text; one without an address is only its words", () => {
    const body = doc("[a](1/a.md)\n\n| x |\n|---|\n| [a](1/a.md) |\n\n[b](gone.md) [c](https://example.com/c.md)",
      { linkTo: (href) => (href === "1/a.md" ? "#/reports?report=r&file=1%2Fa.md" : undefined) });
    expect([...body.querySelectorAll("a")].map((a) => a.getAttribute("href")))
      .toEqual(["#/reports?report=r&file=1%2Fa.md", "#/reports?report=r&file=1%2Fa.md", "https://example.com/c.md"]);
    expect(body.textContent).toContain("b");
  });

  test("a picture is only its words", () => {
    const body = doc("![Biểu đồ <b>](https://example.com/a.png)");
    expect(body.querySelector("img")).toBeNull();
    expect(body.textContent!.trim()).toBe("Biểu đồ <b>");
  });

  test("a table: scrolls by itself, numbers right, gains and losses coloured", () => {
    const body = doc(`| Mã | Giá | Lãi/lỗ | Ghi chú |\n|---|---|---|---|\n| AAA | 24,500 | +1.5% | 5 phiên |\n| BBB | **1.200** | −2,0% | ${"dài ".repeat(20)} |\n| CCC | - | -3% | |`);
    const wrap = body.querySelector(".cuon")!;
    expect(wrap).toHaveAttribute("tabindex", "0");
    expect(wrap).toHaveAttribute("aria-label", "Bảng, cuộn ngang được");
    const classes = [...wrap.querySelectorAll("tr")].map((tr) => [...tr.children].map((c) => c.className));
    expect(classes).toEqual([["", "r", "r", ""], ["", "r", "r up", ""], ["", "r", "r down", "long"], ["", "r", "r down", ""]]);
    expect(wrap.querySelector("th")).toHaveAttribute("scope", "col");
  });
});

test("text nested too deep for the parser is shown as written", () => {
  const source = ">".repeat(5000) + " <img>";
  const out = render(source);
  expect(out.toc).toEqual([]);
  const div = doc(source);
  expect(div.querySelector("pre")!.textContent).toBe(source);
  expect(div.querySelector("img")).toBeNull();
});
