import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  getResults, postResults, type Evidence, type MeasuredGroup, type PicksRow, type QuestionId, type Results,
  type ResultsView, type StopRow, type TrancheRow,
} from "./api";
import { share, stamp, vnd } from "./format";
import { hashParams } from "./hashParams";
import { GroupDetail, RankingDetail } from "./ResultsDetail";
import { ADVICE, percent, points, position, scale, size, rankingHref, unmeasurable, waiting } from "./resultsModel";
import {
  Cell, Change, colour, Cross, focusOn, Go, Head, Level, Lined, NEVER, Place, REPORT, RowLink, SymbolLink, Table, useKept, Waiting, type Memory,
} from "./ResultsParts";
import StateIcon from "./StateIcon";
import { useStatus } from "./status";
import { when } from "./tasksModel";

const POLL_MS = 2000;
const ANSWER_MS = 10_000;        // a request that hangs must count as a failure
const QUESTIONS: Record<QuestionId, string> = {
  picks: "Mã được chọn có hơn VN30 không?",
  tranches: "Giữ tiền mặt và mua theo đợt có ích không?",
  stops: "Cắt lỗ có đúng không?",
  advice: "Lời khuyên cho mã đang giữ có đúng không?",
  ratings: "Kết luận phân tích từng mã có đúng không?",
};
const IDS = Object.keys(QUESTIONS) as QuestionId[];
const RULES = { "1": "Đúng khi mã hơn VN30", "0": "Không chấm đúng, sai", "-1": "Đúng khi mã kém VN30" };

const sure = (level: Evidence) => (level === "useful" || level === "useless" ? " sure" : "");

/** One question's part of the screen; `value` is left out while nothing is measured. */
function Section({ id, level, value, note, count, side, children }: {
  id: QuestionId; level: Evidence; value: string; note: string; count: string; side?: ReactNode; children?: ReactNode;
}) {
  return (
    <section>
      <div className="result-head">
        <h2 id={`results-${id}`} tabIndex={-1}>{IDS.indexOf(id) + 1}. {QUESTIONS[id]}</h2>
        {side}
      </div>
      <div className="result-sum">
        <p>
          {level !== "none" && <><span className={"result-figure" + sure(level)}>{value}</span>{" "}</>}
          <span className="second">{note}</span>
        </p>{" "}
        <p className="small second">{count}</p>
        <Level level={level} />
      </div>
      {children}
    </section>
  );
}

const DateHead = () => <Head><span className="wide">Ngày xếp hạng</span><span className="narrow">Ngày</span></Head>;
const Ranked = ({ table, id, as_of }: { table: QuestionId; id: string; as_of: string }) => (
  <RowLink id={`${table} ${id}`} href={rankingHref(id)} aria-label={`Bản xếp hạng ${stamp(as_of)}, xem từng mã`}>{stamp(as_of)}</RowLink>
);
const Axis = ({ left, right }: { left: string; right: string }) =>
  <Head className="dots-head"><span className="dots-axis"><span>{left}</span><span>0</span><span>{right}</span></span></Head>;

function Picks({ picks, missing }: { picks: Results["picks"]; missing: string[] }) {
  const [sessions, setSessions] = useKept<5 | 20>("sessions", 20);
  const key = `h${sessions}` as const;
  const basket = sessions === 20;       // the basket's columns are there for 20 sessions only
  const s = picks[key];
  const measured = s.level !== "none";
  return (
    <Section id="picks" level={s.level} value={`${points(s.mean)} điểm %`}
      note={measured ? `so với ETF VN30, ${s.good}/${s.measured} bản hơn` : `Chưa bản nào đủ ${sessions} phiên.`}
      count={measured ? `${s.measured} bản, ${s.windows} đợt tách biệt` : "0 bản đã đo"}
      side={
        <div role="group" aria-label="Đo sau bao nhiêu phiên">
          {([5, 20] as const).map((n) => (
            <button key={n} type="button" className="btn" aria-pressed={sessions === n} onClick={() => setSessions(n)}>{n} phiên sau</button>
          ))}
        </div>
      }>
      {picks.rows.length > 0 && (
        <Table<PicksRow> id="picks" label="Từng bản xếp hạng so với VN30" unit="bản" layout={basket ? "picks-table" : "picks-table five"}
          rows={picks.rows}
          head={<>
            <DateHead />
            <Head className="r">Mã được chọn</Head>
            {basket && <Head className="r under">Trung bình rổ</Head>}
            <Head className="r">ETF VN30</Head>
            <Head className="r">Chênh với ETF, điểm %</Head>
            {basket && <Head className="r under">Số mã hơn trung bình rổ</Head>}
          </>}
          row={(r) => {
            const f = r[key];
            return (
              <div role="row" className={"result-row" + (f.picks == null ? " waits" : "")} key={r.id}>
                <Cell><Ranked table="picks" {...r} /></Cell>
                <Cell className="r"><Change x={f.picks} /></Cell>
                {basket && <Cell className="r under" name="Trung bình rổ"><Change x={f.basket} /></Cell>}
                <Cell className="r"><Change x={f.etf} /></Cell>
                <Cell className="r">
                  {f.diff != null ? <Change x={f.diff} text={points} />
                    : <span className="faint waiting">{unmeasurable(r.rows, f.done, sessions, missing) ? NEVER : waiting(f.done, sessions)}</span>}
                </Cell>
                {basket && <Cell className="r under last" name="Số mã hơn rổ">{f.beat == null ? "—" : `${f.beat}/${f.of}`}</Cell>}
                <Go />
              </div>
            );
          }} />
      )}
      <p className="faint">Đo từ giá đóng cửa phiên đầu tiên sau ngày xếp hạng, chưa trừ phí và thuế.</p>
    </Section>
  );
}

/** What the plan did to a loss or a gain; `mean` is the plan's return less that of buying all at once. */
function Effect({ mean, count, more, less, when: market }: {
  mean: number | null; count: number; more: string; less: string; when: string;
}) {
  return (
    <div>
      <div><b>{mean == null ? "—" : colour(mean) === "flat" ? "Không khác" : `${mean > 0 ? more : less} ${size(mean)} điểm %`}</b></div>
      <div className="small second">{count} bản, khi các mã {market} giá</div>
    </div>
  );
}

type Question = Results["questions"][number];

function Tranches({ q, tranches, picks, missing }: { q: Question; tranches: Results["tranches"]; picks: PicksRow[]; missing: string[] }) {
  const never = (r: TrancheRow) => unmeasurable(picks.find((p) => p.id === r.id)?.rows ?? [], r.done, 20, missing);
  const waits = (r: TrancheRow) => r.diff == null && !r.reason && !never(r);
  const rows = tranches.rows.filter((r) => !waits(r));
  const later = tranches.rows.filter(waits);
  const max = scale(rows.flatMap((r) => [r.plan, r.all_in]));
  const measured = q.level !== "none";
  return (
    <Section id="tranches" level={q.level} value={q.value}
      note={measured ? `so với mua hết ngay từ đầu, ${tranches.good}/${tranches.measured} bản hơn` : q.answer}
      count={measured ? q.count : "0 bản đã đo"}>
      {measured && <>
        <div className="effects">
          <Effect {...tranches.saved} more="Đỡ lỗ" less="Lỗ thêm" when="giảm" />
          <Effect {...tranches.given_up} more="Lãi thêm" less="Bớt lãi" when="tăng" />
        </div>
        <div className="legend">
          <span><i className="dot full" />Theo kế hoạch</span>
          <span><i className="dot" />Mua hết ngay từ đầu</span>
          <span className="faint">Lợi nhuận trên toàn bộ vốn, sau 20 phiên</span>
        </div>
      </>}
      {rows.length > 0 && <>
        <Table id="tranches" label="Theo kế hoạch so với mua hết ngay" unit="bản" layout="tranches-table" rows={rows}
          head={<>
            <DateHead />
            <Head className="r under">Cổ phiếu lúc đầu</Head>
            <Head className="r">Theo kế hoạch</Head>
            <Head className="r">Mua hết ngay</Head>
            <Axis left="lỗ" right="lãi" />
            <Head className="r">Chênh, điểm %</Head>
          </>}
          row={(r) => (
            <div role="row" className="result-row" key={r.id}>
              <Cell>
                <Ranked table="tranches" {...r} />
                {r.unchecked.length > 0 && (
                  <span className="unchecked"><StateIcon state="error" /><span className="sr-only">có điều kiện chưa kiểm tra được</span></span>
                )}
              </Cell>
              <Cell className="r under" name="Cổ phiếu lúc đầu">{share(r.exposure == null ? null : r.exposure / 100, 0)}</Cell>
              <Cell className="r"><Change x={r.plan} /></Cell>
              <Cell className="r"><Change x={r.all_in} /></Cell>
              {r.plan != null && r.all_in != null ? (
                <div role="cell" className="dots" aria-label={`Theo kế hoạch ${percent(r.plan)}, mua hết ngay ${percent(r.all_in)}`}>
                  <Line from={r.plan} to={r.all_in} max={max} />
                  <span className="dot" style={{ left: `${position(r.all_in, max)}%` }} />
                  <span className="dot full" style={{ left: `${position(r.plan, max)}%` }} />
                </div>
              ) : <Cell className="dots-none faint">{r.reason ? "không có kế hoạch theo đợt" : NEVER}</Cell>}
              <Cell className="r"><Change x={r.diff} text={points} /></Cell>
              <Go />
            </div>
          )} />
        <p className="faint">
          Đo từ giá đóng cửa phiên đầu tiên sau ngày xếp hạng, chưa trừ phí và thuế.
          {later.length > 0 && ` Đang chờ: ${later.map((r) => `bản ${stamp(r.as_of)} (${r.done}/20 phiên)`).join(", ")}.`}
        </p>
        {rows.some((r) => r.unchecked.length > 0) && (
          <p className="faint"><span className="unchecked"><StateIcon state="error" /></span> Bản có điều kiện chưa kiểm tra được đầy đủ trên bản ghi, nên có thể đã đạt sớm hơn, hoặc đã đạt mà không thấy.</p>
        )}
      </>}
    </Section>
  );
}

/** The zero line and the stroke between two figures. */
function Line({ from, to, max }: { from: number; to: number; max: number }) {
  const [a, b] = [position(from, max), position(to, max)];
  return <><span className="dots-zero" /><span className="dots-line" style={{ left: `${Math.min(a, b)}%`, width: `${Math.abs(a - b)}%` }} /></>;
}

function Verdict({ r20 }: { r20: number | null }) {
  if (r20 == null) return <span className="faint">chờ</span>;
  if (r20 === 0) return <span className="faint">không đổi</span>;
  return <span className="verdict">{r20 < 0 ? <><StateIcon state="done" />cắt đúng</> : <><Cross />bán hụt</>}</span>;
}

function Stops({ q, stops }: { q: Question; stops: Results["stops"] }) {
  const measured = q.level !== "none";
  const after = (r: StopRow, n: 5 | 20) => {
    const x = n === 5 ? r.r5 : r.r20;
    return x == null ? <Waiting done={r.done} of={n} /> : <Change x={x} />;
  };
  return (
    <Section id="stops" level={q.level} value={q.value}
      note={measured ? `sau 20 phiên, giá trung bình ${percent(stops.mean)}` : q.answer}
      count={`${stops.rows.filter((r) => r.r20 != null).length} lần đã đo`}>
      {stops.rows.length > 0 && <>
        <p className="second">
          {stops.measured5 > 0 && `Sau 5 phiên: ${stops.lower5}/${stops.measured5} lần giá thấp hơn lúc thủng, trung bình ${percent(stops.mean5)}. `}
          Giá thấp hơn lúc thủng là cắt đúng, cao hơn là bán hụt.
        </p>
        <Table id="stops" label="Từng lần thủng mức cắt lỗ" unit="lần" layout="stops-table" rows={stops.rows}
          head={<>
            <Head className="under">Ngày thủng</Head>
            <Head>Mã</Head>
            <Head className="r under">Mức cắt lỗ</Head>
            <Head className="r under">Đóng cửa</Head>
            <Head className="r">Sau 5 phiên</Head>
            <Head className="r">Sau 20 phiên</Head>
            <Head className="verdict-cell">Kết quả</Head>
          </>}
          row={(r) => (
            <div role="row" className="result-row" key={r.day + r.symbol}>
              <Cell className="under day-cell">{stamp(r.day)}</Cell>
              <Cell><SymbolLink id={`stops ${r.day} ${r.symbol}`} symbol={r.symbol} /></Cell>
              <Cell className="r under stop-cell" name="Mức cắt lỗ">{vnd(r.stop)}</Cell>
              <Cell className="r under close-cell last" name="Đóng cửa">{vnd(r.close)}</Cell>
              <Cell className="r">{after(r, 5)}</Cell>
              <Cell className="r">{after(r, 20)}</Cell>
              <Cell className="verdict-cell"><Verdict r20={r.r20} /></Cell>
              <Go />
            </div>
          )} />
      </>}
    </Section>
  );
}

function Order({ text }: { text: string }) {
  const inverted = text.startsWith("Ngược");
  if (!inverted && text !== "Đúng thứ tự") return <span className="faint">{text}</span>;
  return (
    <span className={"verdict" + (inverted ? " inverted" : " second")}>
      <Lined d={inverted ? "M6 10V2M2.5 5.5 6 2l3.5 3.5" : "M6 2v8M2.5 6.5 6 10l3.5-3.5"} />{text}
    </span>
  );
}

/** Questions 4 and 5: one row for each advice or rating. */
function Graded({ q, data, names, words }: {
  q: Question; data: Results["advice"]; names?: Record<string, string>;
  words: { param: string; note: string; label: string; first: string; hint?: string };
}) {
  const { groups } = data;
  const ordered = groups.some((g) => g.order != null);
  const name = (g: MeasuredGroup) => names?.[g.key] ?? g.key;
  const total = groups.reduce((n, g) => n + g.count, 0);
  const plain = groups.find((g) => g.side === 0);
  const max = scale(groups.map((g) => g.mean));
  return (
    <Section id={q.id} level={q.level} value={q.value}
      note={q.level !== "none" ? words.note : total ? q.answer : "Chưa lượt nào đủ 5 phiên."}
      count={`${total} lượt` + (total && plain ? `, trong đó ${plain.count} lượt ${name(plain)} không chấm` : "")}>
      {total > 0 && <>
        {words.hint && <p className="second">{words.hint}</p>}
        <Table id={q.id} label={words.label} layout={ordered ? "groups-table ordered" : "groups-table"} rows={groups}
          head={<>
            <Head>{words.first}</Head>
            <Head className="r">Số lượt</Head>
            <Head className="r"><span className="wide">Hơn ETF VN30</span><span className="narrow">Hơn VN30</span></Head>
            <Head className="r">AI đúng</Head>
            <Head className="r"><span className="wide">Chênh trung bình, điểm %</span><span className="narrow">Chênh, điểm %</span></Head>
            <Axis left="kém VN30" right="hơn VN30" />
            {ordered && <Head className="verdict-cell">Thứ tự</Head>}
          </>}
          row={(g) => (
            <div role="row" className="result-row" key={g.key}>
              <Cell>
                {g.count || g.lots.length
                  ? <RowLink id={g.key} href={`#/results?${words.param}=${g.key}`} aria-label={`${name(g)}, ${g.count} lượt, xem từng lượt`}>{name(g)}</RowLink>
                  : <b>{name(g)}</b>}
                <div className="small second">{RULES[g.side]}</div>
              </Cell>
              <Cell className="r">{g.count}</Cell>
              <Cell className="r">{g.count ? `${g.beat}/${g.count}` : "—"}</Cell>
              <Cell className="r">{g.right == null ? "—" : `${g.right}/${g.count}`}</Cell>
              <Cell className="r"><Change x={g.mean} text={points} /></Cell>
              <div role="cell" className="dots" aria-label={g.mean == null ? "Chưa có lượt" : `Chênh trung bình ${points(g.mean)} điểm %`}>
                {g.mean == null ? <span className="dots-zero" /> : <>
                  <Line from={0} to={g.mean} max={max} />
                  <span className={"dot" + (sure(q.level) && " full")} style={{ left: `${position(g.mean, max)}%` }} />
                </>}
              </div>
              {ordered && <Cell className="verdict-cell"><Order text={g.order ?? ""} /></Cell>}
              {g.count > 0 && <Go />}
            </div>
          )} />
      </>}
    </Section>
  );
}

function Side({ upcoming }: { upcoming: Results["upcoming"] }) {
  const levels: [Evidence, string][] = [
    ["none", "Chưa lượt nào tới hạn."],
    ["few", "Đã có số, nhưng còn ít lượt hoặc chưa rõ, nên có thể đảo ngược."],
    ["useful", "Đủ lượt để tin điều này giúp ích."],
    ["useless", "Đủ lượt để tin điều này không giúp ích."],
  ];
  return (
    <aside className="results-side">
      <section>
        <h2>Mức bằng chứng</h2>
        <ul className="evidence-list">{levels.map(([level, text]) => <li key={level}><Level level={level} /><p className="small second">{text}</p></li>)}</ul>
      </section>
      <section>
        <h2>Cách đo</h2>
        <ul className="method second">
          <li>Bản xếp hạng đo từ giá đóng cửa phiên đầu tiên sau ngày xếp hạng. Cắt lỗ đo từ giá đóng cửa ngày thủng.</li>
          <li>Lợi nhuận chưa trừ phí và thuế.</li>
          <li>Lời khuyên giống nhau cho một mã trong nhiều ngày liền tính là một lượt.</li>
          <li>Lượt đang chờ không tính vào trung bình.</li>
        </ul>
      </section>
      {upcoming.length > 0 && (
        <section>
          <h2>Kết quả sắp có</h2>
          {upcoming.map((u) => <div className="kv" key={u.label}><span className="second">{u.label}</span><span>{stamp(u.date)}</span></div>)}
          <p className="small faint">Ngày dự kiến, sau khi có giá đóng cửa.</p>
        </section>
      )}
    </aside>
  );
}

function Measured({ result }: { result: Results }) {
  const q = Object.fromEntries(result.questions.map((x) => [x.id, x])) as Record<QuestionId, Question>;
  const jump = (id: QuestionId) => {
    const heading = focusOn(id);
    heading?.scrollIntoView({ block: "start" });
    heading?.focus({ preventScroll: true });
  };
  return (
    <>
      <section>
        <ul className="questions" aria-label="Tóm tắt năm câu">
          {result.questions.map((x) => (
            <li key={x.id}>
              <div>
                <button type="button" aria-label={`${QUESTIONS[x.id]} Xem chi tiết`} onClick={() => jump(x.id)}>{QUESTIONS[x.id]}</button>
                <p className={"answer" + sure(x.level)}>{x.answer}</p>
              </div>
              <div>
                <div className={"result-figure" + sure(x.level)}>{x.value}</div>
                <div className="small second">{x.count}</div>
              </div>
              <Level level={x.level} />
              <span className="go" aria-hidden="true"><Lined d="m2 2.5 5 5 5-5" width={14} height={10} /></span>
            </li>
          ))}
        </ul>
        {result.questions.some((x) => x.level !== "none") && (
          <p className="second windows-note">
            Hai bản xếp hạng gần ngày nhau đo cùng một đoạn thị trường, nên gộp thành một đợt. Số đợt tách biệt mới cho biết đã đo được bao nhiêu lần độc lập.
          </p>
        )}
      </section>
      <Picks picks={result.picks} missing={result.missing} />
      <Tranches q={q.tranches} tranches={result.tranches} picks={result.picks.rows} missing={result.missing} />
      <Stops q={q.stops} stops={result.stops} />
      <Graded q={q.advice} data={result.advice} names={ADVICE}
        words={{ param: "advice", note: "lời khuyên mua và bán, sau 5 phiên", label: "Bốn lời khuyên", first: "Lời khuyên" }} />
      <Graded q={q.ratings} data={result.ratings}
        words={{ param: "rating", note: "kết luận mua và bán, sau 5 phiên", label: "Năm mức kết luận", first: "Kết luận",
          hint: "Nếu AI đánh giá đúng, chênh lệch phải giảm dần từ Buy xuống Sell, tức là các chấm lùi dần sang trái." }} />
    </>
  );
}

function Gaps({ missing, skipped }: { missing: string[]; skipped: string[] }) {
  return (
    <div className="result-note" role="status">
      {missing.length > 0 && <>
        <span className="warn-text"><StateIcon state="error" /><b>Thiếu giá của {missing.length} mã: {missing.join(", ")}</b></span>
        <span className="second">Bản có chọn mã này không đo được. Trung bình rổ tính trên các mã còn lại.</span>
      </>}
      {skipped.length > 0 && (
        <span className="warn-text"><StateIcon state="error" /><b>Bỏ qua {skipped.length} bản ghi không đọc được: {skipped.join(", ")}</b></span>
      )}
    </div>
  );
}

const same = (a: Results, b: Results) => JSON.stringify({ ...a, computed_at: "" }) === JSON.stringify({ ...b, computed_at: "" });

type Read = {
  view: ResultsView | null;
  lost: boolean;                              // the last question got no answer
  base: Results | null;                       // the result before the run now computing, or the last one read
  done: "same" | "new" | "stopped" | null;    // how the run seen on this screen ended
};

/** What an answer changes; `asked`: it answers a press, so a run is expected. */
function follow({ view: old, base, done }: Read, next: ResultsView, asked: boolean): Read {
  if (next.running) return { view: next, lost: false, base: old ? base : next.result, done: null };
  const came = next.result && next.result.computed_at !== base?.computed_at;
  return {
    view: next, lost: false, base: next.result,
    done: !old || next.error ? null
      : came ? (base && same(base, next.result!) ? "same" : "new")
      : asked || old.running ? "stopped" : done,        // the server was restarted midway
  };
}

function inTime<T>(answer: Promise<T>): Promise<T> {
  let timeout = 0;
  const late = new Promise<never>((_, reject) => {
    timeout = window.setTimeout(() => reject(new Error("Máy chủ không trả lời.")), ANSWER_MS);
  });
  return Promise.race([answer, late]).finally(() => clearTimeout(timeout));
}

/** The detail the address names; null for the main screen, and for one that is not there any more. */
function detailOf(params: URLSearchParams, result: Results): { place: string; view: ReactNode } | null {
  const ranking = result.picks.rows.find((r) => r.id === params.get("ranking"));
  if (ranking) return { place: `ranking ${ranking.id}`, view: <RankingDetail row={ranking} result={result} /> };
  for (const [param, id] of [["advice", "advice"], ["rating", "ratings"]] as const) {
    const group = result[id].groups.find((g) => g.key === params.get(param) && (g.count || g.lots.length));
    if (group) return { place: `${id} ${group.key}`, view: <GroupDetail group={group} of={id} result={result} /> };
  }
  return null;
}

/** `hash` comes from the router: an own listener would show the main screen for a moment on the way to a chart. */
export default function ResultsScreen({ hash, memory }: { hash: string; memory: Memory }) {
  const { status } = useStatus();
  const [read, setRead] = useState<Read>({ view: null, lost: false, base: null, done: null });
  const [sending, setSending] = useState(false);
  const [refused, setRefused] = useState<string | null>(null);
  const { view, lost, done } = read;
  const result = view?.result ?? null;
  const detail = result && detailOf(hashParams(hash), result);
  const place = detail?.place ?? "";
  const running = sending || !!view?.running;

  // only the answer to the newest question counts, and none after the screen is left
  const sent = useRef(0);
  const open = useRef(true);
  useEffect(() => {
    open.current = true;
    return () => { open.current = false; sent.current++; };
  }, []);
  const accept = (next: ResultsView, asked = false) => setRead((r) => follow(r, next, asked));
  const load = () => {
    const mine = ++sent.current;
    return inTime(getResults()).then(
      (next) => { if (mine === sent.current) accept(next); },
      () => { if (mine === sent.current) setRead((r) => ({ ...r, lost: true })); },
    );
  };
  // another command starting or ending locks or frees the button
  useEffect(() => { load(); }, [status?.run?.id, status?.run?.status]);
  // a new `read` after every answer, a failed one too, sets the next question
  useEffect(() => {
    if (!read.view?.running) return;
    const timer = setTimeout(load, POLL_MS);
    return () => clearTimeout(timer);
  }, [read]);

  // a refusal stands until the reason is gone: the run it speaks of is on the screen, or the other command ended
  const isRunning = !!view?.running, isBlocked = !!view?.blocked;
  const button = useRef<HTMLButtonElement>(null);
  const note = useRef<HTMLDivElement>(null);
  const reason = useRef<HTMLParagraphElement>(null);
  const screen = useRef<HTMLDivElement>(null);
  const heading = () => screen.current?.querySelector("h1");
  // a detail has no button to compute: its title stands in
  const toNote = () => (reason.current ?? note.current ?? button.current ?? heading())?.focus({ preventScroll: true });
  const reasonHeld = useRef(false);
  const withdraw = () => {
    reasonHeld.current = !!reason.current && document.activeElement === reason.current;
    setRefused(null);
  };
  useEffect(() => { if (isRunning) withdraw(); }, [isRunning, refused]);
  useEffect(() => (isBlocked ? withdraw : undefined), [isBlocked]);
  useEffect(() => {
    if (refused || !reasonHeld.current) return;
    reasonHeld.current = false;
    if (document.activeElement === document.body) toNote();
  }, [refused]);

  const pressed = useRef(false);
  const compute = () => {
    sent.current++;
    pressed.current = true;
    setSending(true);
    setRefused(null);
    setRead((r) => ({ ...r, done: null }));
    inTime(postResults()).then(
      // counts even when a read was sent after the press: that read may have been answered before it
      (next) => { if (open.current) { sent.current++; setSending(false); accept(next, true); } },
      // the state is read before the reason is shown, so that both change at once
      (e: Error) => { if (open.current) load().then(() => { if (open.current) { setSending(false); setRefused(e.message); } }); },
    );
  };
  // the pressed button locks: the focus follows the note, and comes back when there is none
  useEffect(() => {
    if (!pressed.current) return;
    const at = document.activeElement;
    if (at === document.body || at === button.current) toNote();
    if (!running) pressed.current = false;
  }, [running, read]);
  // "Thử lại" leaves with the message it stands in
  const retrying = useRef(false);
  const retry = <button type="button" className="btn" onFocus={() => { retrying.current = true; }}
    onClick={() => { retrying.current = true; load(); }}>Thử lại</button>;
  useEffect(() => {
    if (!retrying.current || !view || lost) return;
    retrying.current = false;
    if (document.activeElement === document.body) heading()?.focus({ preventScroll: true });
  }, [read]);

  // from one place to another: the title takes the focus, unless the row pressed before has it
  const visited = useRef<string | null>(null);
  useEffect(() => {
    if (!view) return;
    if (visited.current === place) return;
    const moved = visited.current !== null;
    visited.current = place;
    // the rows on the screen have looked for theirs: one that is gone is not waited for, a report's button is
    if (memory.get(`${place}/pressed`) !== REPORT) memory.delete(`${place}/pressed`);
    if (!moved || document.activeElement !== document.body) return;
    heading()?.scrollIntoView?.({ block: "center" });       // "center" also brings back what stands above the title
    heading()?.focus({ preventScroll: true });
  }, [view, place]);

  if (!view) {
    return (
      <div className="account results" ref={screen}>
        <h1>Kết quả</h1>
        {lost ? <p role="alert">Không đọc được kết quả. {retry}</p> : <p>Đang tải…</p>}
      </div>
    );
  }
  const at = (time: string) => when(time, status?.day);
  const kept = result && at(result.computed_at);
  const error = running ? null : view.error;
  const blocked = running ? null : view.blocked;
  const ended = running ? "running" : done === "stopped" ? "stopped" : "done";
  const times = result && (
    <div className="status-line">
      <span>Kết quả tính tới <b>giá đóng cửa {stamp(result.closes_to)}</b></span>
      <span>Tính lúc <b>{kept}</b></span>
    </div>
  );
  const bars = (
    <>
      {lost && (
        <div className="banner-bar" role="alert">
          <span>Không đọc được kết quả từ máy chủ. Đang giữ số đã đọc.</span>
          {retry}
        </div>
      )}
      {error && (
        <div className="banner-bar" role="alert">
          <StateIcon state="error" />
          <span>
            Không tính được lúc {at(error.at)}. {error.message}{kept && ` Đang giữ kết quả lúc ${kept}.`}
            {detail && blocked && ` ${blocked}`}
          </span>
          <button type="button" disabled={!!blocked} onClick={compute}>Thử lại</button>
        </div>
      )}
      {refused && <p className="banner" role="alert" tabIndex={-1} ref={reason}>{refused}</p>}
    </>
  );
  const progress = (running || done) && (
    <div className="result-note" role="status" tabIndex={-1} ref={note}>
      <span className={`tt-p ${ended}`}>
        <StateIcon state={ended} />
        {running ? (result ? "Đang tải giá và tính lại" : "Đang tải giá và tính")
          : done === "stopped" ? "Lần tính trước bị dừng giữa chừng." : `Tính xong lúc ${kept}`}
      </span>{" "}
      <span className="second">
        {!running && done === "stopped" ? `Bấm ${detail ? "Tính lại ở màn Kết quả" : result ? "Tính lại" : "Tính"}.`
          : !running ? (done === "same" ? "Chưa có lượt nào mới tới hạn, kết quả không đổi." : "Các số bên dưới là kết quả mới.")
          : result ? `Có thể mất vài chục giây. Các số bên dưới là kết quả lúc ${kept}.` : "Có thể mất khoảng một phút."}
      </span>
    </div>
  );
  if (detail) {
    return (
      <Place value={{ memory, place }}>
        <div className="account results" ref={screen}>
          <div className="results-main results-detail" key={place}>{bars}{times}{progress}{detail.view}</div>
        </div>
      </Place>
    );
  }
  return (
    <Place value={{ memory, place }}>
      <div className="account results" ref={screen}>
        <div className="results-main">
          {bars}
          {times}
          <div className="account-head">
            <div>
              <h1 tabIndex={-1}>{result ? result.title : "Chưa tính lần nào"}</h1>
              <p className="second">
                {result ? result.sub : "Tính từ các bản ghi đã lưu và giá tải về, mất khoảng một phút. Miễn phí, không gọi AI."}
              </p>
            </div>
            <div className="compute">
              <button type="button" className="btn" ref={button} disabled={running || !!blocked} aria-describedby="results-compute" onClick={compute}>
                {running ? "Đang tính" : result ? "Tính lại" : "Tính"}
              </button>
              <span id="results-compute" className="small faint">{blocked ?? "Miễn phí, không gọi AI"}</span>
            </div>
          </div>
          {progress}
          {result && (result.missing.length > 0 || result.skipped.length > 0) && <Gaps {...result} />}
          {result && <Measured result={result} />}
        </div>
        {result && <Side upcoming={result.upcoming} />}
      </div>
    </Place>
  );
}
