/** The words of the reports screens, and a report's markdown as safe HTML with its table of contents. */
import { Marked, type Tokens } from "marked";
import type { Report, ReportFile } from "./api";
import { fold } from "./format";
import { rankingHref } from "./resultsModel";
import { AGENT_NAMES } from "./runModel";
import { ROOMS } from "./statusText";

export const FILTERS = [
  ["all", "Tất cả"], ["morning", "Báo cáo sáng"], ["evening", "Báo cáo chiều"], ["research", "Phân tích mã"], ["ranking", "Xếp hạng"],
] as const;

/** "2026-12-21" as "21/12/2026". */
const dmy = (day: string) => day.split("-").reverse().join("/");
export const dayOf = (r: Report) => dmy(r.date);

export function reportTitle(r: Report): string {
  if (r.type === "morning") return `Báo cáo sáng ${dayOf(r).slice(0, 5)}`;
  if (r.type === "evening") return `Báo cáo chiều ${dayOf(r).slice(0, 5)}`;
  if (r.type === "ranking") return `Xếp hạng ${r.basket ?? ""}`;
  return `Phân tích ${(r.ticker ?? r.name).replace(/\.VN$/, "")}`;
}

/** Every word of the query is in the title, the code or the date, whatever the case and the accents. */
export function matches(r: Report, query: string): boolean {
  const text = fold([reportTitle(r), r.ticker, dayOf(r), r.date].join(" "));
  return fold(query.trim()).split(/\s+/).every((word) => text.includes(word));
}

/** Names the reports write as headings: ranking files and sections, then an analysis's sections and agents. */
const HEADINGS = new Map([
  ["Market Strategist", "Quan điểm thị trường"], ["CIO", "Quyết định của CIO"], ["Growth Advocate", "Phe tăng trưởng"],
  ["Value Advocate", "Phe giá trị"], ["Portfolio Critic", "Phản biện danh mục"], ["Cut-line Judge", "Phán quyết vùng cắt"],
  ["All listings", "Tất cả các mã"], ["Macro Analyst", "Vĩ mô"], ["Sector Analyst", "Ngành"], ["Numbers by sector", "Số liệu theo ngành"],
  ["Chief Investment Officer Decision", "Quyết định"], ["Ranking Committee", "Hội đồng xếp hạng"], ["Listing Cards", "Thẻ từng mã"],
  ["Deep Research", "Phân tích sâu"], ["Market Context", "Bối cảnh thị trường"],
  ...["Analyst Team Reports", "Research Team Decision", "Trading Team Plan", "Risk Management Team Decision", "Portfolio Manager Decision"]
    .map((name, i): [string, string] => [name, ROOMS[i][0]]),
  ...Object.entries({
    "Market Analyst": "market", "Sentiment Analyst": "sentiment", "News Analyst": "news", "Fundamentals Analyst": "fundamentals",
    "Bull Researcher": "bull", "Bear Researcher": "bear", "Research Manager": "manager", Trader: "trader",
    "Aggressive Analyst": "aggressive", "Conservative Analyst": "conservative", "Neutral Analyst": "neutral", "Portfolio Manager": "portfolio",
  }).map(([name, id]): [string, string] => [name, AGENT_NAMES[id]]),
]);

/** "Summary" is only a file's name: as a heading it is a model's own word for something else. */
export const fileTitle = (title: string) => (title === "Summary" ? "Tất cả các mã" : HEADINGS.get(title) ?? title);

/** Where a report was opened from: the list and its filter, or a ranking on the results screen. */
export type Origin = { filter?: string; from?: "results"; ranking?: string };

export function originOf(params: URLSearchParams): Origin {
  const filter = FILTERS.find(([id]) => id === params.get("filter"))?.[0] ?? "all";
  return params.get("from") === "results" ? { filter, from: "results", ranking: params.get("ranking") ?? "" } : { filter };
}

export const backTo = ({ filter, from, ranking }: Origin) => (from
  ? { href: rankingHref(ranking || null), label: "Kết quả" } : { href: address({ filter }), label: "Danh sách báo cáo" });

export function address({ filter, report, file, from, ranking }: Origin & { report?: string; file?: string }): string {
  const params = Object.entries({ filter: filter === "all" ? "" : filter, report, file, from, ranking })
    .flatMap(([key, value]) => (value ? [`${key}=${encodeURIComponent(value)}`] : []));
  return ["#/reports", params.join("&")].filter(Boolean).join("?");
}

/** The path of the report's file a relative link means, written from the report's root or from the file ``from``;
 *  as written while ``files`` is not known. */
export function linkedFile(href: string, files: ReportFile[] | null, from = ""): string | undefined {
  if (!files) return href.replace(/^(\.\/)+/, "");
  const at = (path: string, base = "") => new URL(path, `http://report/${base}`).pathname;
  return ["", from].map((base) => files.find((f) => at(`/${f.path}`) === at(href, base))).find(Boolean)?.path;
}

/** Entities already written stay entities. */
const escapeHtml = (text: string) => text.replace(/&(?!(?:#\d+|#x[\da-f]+|\w+);)/gi, "&amp;")
  .replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");

function plain(html: string): string {
  const box = document.createElement("template");   // inert: nothing in it loads or runs
  box.innerHTML = html;
  return box.content.textContent!.trim();
}

const ROMAN = /^((?:<[^>]+>)*)[IVXL]+\.\s+/;
const NUMBER = /^[+−-]?\d[\d.,]*(\/\d+)?\s?(%|đ|x|bp|tỷ|triệu|VND)?$/i;
const NO_VALUE = /^[—–-]?$/;
const LONG = 40;   // characters from which a cell wraps instead of widening the table
// no ":" or "&": a scheme can also be spelled with an entity
const REPORT_FILE = /^[^\s:&?#\\/][^:&?#\\\x00-\x1f]*\.md$/i;

type Entry = { id: string; text: string; level: 1 | 2 };
const headings = new WeakMap<Tokens.Heading, { html: string; tag: number; id?: string }>();

const md = new Marked({
  renderer: {
    // report text comes from models and the press: none of its HTML may reach the page
    html: ({ raw, block }: Tokens.HTML | Tokens.Tag) => (block ? `<p>${escapeHtml(raw)}</p>` : escapeHtml(raw)),
    // marked passes the text after a tag such as <kbd> through unescaped
    text(token) {
      return "tokens" in token && token.tokens ? this.parser.parseInline(token.tokens) : escapeHtml(token.text);
    },
    image: ({ text }) => escapeHtml(text),
    link({ href, tokens }) {
      const words = this.parser.parseInline(tokens);
      if (/^https?:\/\//i.test(href)) return `<a href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer">${words}</a>`;
      return href.startsWith("#") || REPORT_FILE.test(href) ? `<a href="${escapeHtml(href)}">${words}</a>` : words;
    },
    heading(token) {
      const { html, tag, id } = headings.get(token) ?? { html: this.parser.parseInline(token.tokens), tag: Math.max(4, token.depth) };
      return `<h${tag}${id ? ` id="${id}" tabindex="-1"` : ""}>${html}</h${tag}>\n`;
    },
    table({ header, rows, align }) {
      const read = (cells: Tokens.TableCell[]) => cells.map((c) => {
        const html = this.parser.parseInline(c.tokens);
        return { html, text: plain(html) };
      });
      const body = rows.map(read);
      const right = header.map((_, c) => {
        const values = body.map((row) => row[c].text).filter((t) => !NO_VALUE.test(t));
        return align[c] === "right" || (values.length > 0 && values.every((t) => NUMBER.test(t)));
      });
      const row = (cells: { html: string; text: string }[], tag: string) => `<tr>${cells.map(({ html, text }, c) => {
        const tone = tag === "th" ? "" : /^\+\d/.test(text) ? "up" : /^[−-]\d/.test(text) ? "down" : "";
        const names = [right[c] && "r", tone, text.length > LONG && "long"].filter(Boolean).join(" ");
        return `<${tag === "th" ? 'th scope="col"' : "td"}${names && ` class="${names}"`}>${html}</${tag}>`;
      }).join("")}</tr>`;
      return `<div class="cuon" tabindex="0" role="region" aria-label="Bảng, cuộn ngang được"><table><thead>${row(read(header), "th")}</thead>`
        + `<tbody>${body.map((cells) => row(cells, "td")).join("")}</tbody></table></div>`;
    },
  },
});

type Options = { date?: string; linkTo?: (href: string) => string | undefined };
type Page = { html: string; toc: Entry[] };

/** ``date`` is the day in the report's name; ``linkTo`` gives the address of a file of the report, undefined for a dead link. */
export function render(markdown: string, options: Options = {}): Page {
  try {
    return build(markdown, options);
  } catch {   // marked recurses once per level of nesting: show the source instead
    const source = markdown.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    return { html: `<pre>${source}</pre>`, toc: [] };
  }
}

function build(markdown: string, { date, linkTo }: Options): Page {
  const tokens = md.lexer(markdown);
  const first = tokens.findIndex((t) => t.type !== "space");
  const title = tokens[first];
  if (title?.type === "heading" && title.depth === 1) {
    // the screen's own title and date stand in for the program's
    const next = tokens.findIndex((t, i) => i > first && t.type !== "space");
    const list = tokens[next];
    if (list?.type === "list") {
      list.items = (list as Tokens.List).items.filter((item) => {
        const analysed = /^Analysis date: (.*)/.exec(item.text)?.[1];
        // an older day asked for, or a run past midnight: the reader must see it
        if (analysed && analysed !== date) {
          const text = `Ngày phân tích: ${dmy(analysed)}`;
          item.tokens = [{ type: "text", raw: text, text }];
          return true;
        }
        return !analysed && !item.text.startsWith("Generated:");
      });
      if (!list.items.length) tokens.splice(next, 1);
    }
    tokens.splice(first, 1);
  }

  if (linkTo) md.walkTokens(tokens, (t) => { if (t.type === "link" && REPORT_FILE.test(t.href)) t.href = linkTo(t.href) ?? ""; });

  const heads = tokens.filter((t): t is Tokens.Heading => t.type === "heading").map((token) => {
    const written = md.Parser.parseInline(token.tokens, md.defaults);
    const known = HEADINGS.get(plain(written.replace(ROMAN, "$1")));
    const html = known ?? written.replace(ROMAN, "$1");
    return { token, html, text: plain(html), numbered: token.depth === 2 && ROMAN.test(written) };
  }).filter((h) => h.text);
  const numbered = heads.some((h) => h.numbered);
  const depths = heads.some((h) => h.token.depth === 2) ? [2, 3] : [...new Set(heads.map((h) => h.token.depth))].sort().slice(0, 2);

  const toc: Entry[] = [];
  heads.forEach(({ token, html, text, numbered: own }, i) => {
    const place = numbered && token.depth === 2 && !own ? -1 : depths.indexOf(token.depth);
    if (place < 0) {
      // a model's own heading inside a program's section stands below that section's headings
      headings.set(token, { html, tag: Math.max(numbered ? 4 : 2, token.depth) });
      return;
    }
    const id = `muc-${i}`;
    headings.set(token, { html, tag: place + 2, id });
    toc.push({ id, text, level: place === 0 ? 1 : 2 });
  });
  return { html: md.parser(tokens), toc };
}
