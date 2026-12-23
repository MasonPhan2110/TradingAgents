import { useEffect, useState, type ReactNode } from "react";
import { getReports, type Lot, type MeasuredGroup, type PicksFigures, type PicksRow, type Report, type Results } from "./api";
import { share, stamp } from "./format";
import { address } from "./reportsModel";
import { ADVICE, percent, points, reportOf, size, unmeasurable, waiting } from "./resultsModel";
import { Cell, Change, colour, Cross, Go, Head, Level, NEVER, REPORT, RowLink, SymbolLink, Table, Waiting } from "./ResultsParts";
import StateIcon from "./StateIcon";

const Back = () => <a className="btn back" href="#/results"><span aria-hidden="true">‹</span> Kết quả</a>;

const against = (f: PicksFigures) => `${percent(f.picks)}, ${colour(f.diff) === "flat" ? "ngang ETF VN30"
  : `${f.diff! > 0 ? "hơn" : "kém"} ETF VN30 ${size(f.diff)} điểm %`}.`;

function outcome({ rows, h5, h20 }: PicksRow, missing: string[]): string {
  if (h20.diff != null) return `Sau 20 phiên: ${against(h20)}`;
  const never = unmeasurable(rows, h20.done, 20, missing);
  if (h5.diff != null) return `Sau 5 phiên: ${against(h5)} Kết quả 20 phiên ${never ? NEVER : `đang ${waiting(h20.done, 20)}`}.`;
  if (!never && unmeasurable(rows, h5.done, 5, missing))
    return `Chưa có kết quả. Kết quả 5 phiên ${NEVER}. Kết quả 20 phiên đang ${waiting(h20.done, 20)}.`;
  if (!never) return `Chưa có kết quả. Đang ${waiting(h5.done, 5)} và ${waiting(h20.done, 20)}.`;
  const gone = rows.map((r) => r.symbol).filter((s) => missing.includes(s));
  return gone.length ? `Không đo được vì thiếu giá của ${gone.join(", ")}.`
    : rows.length ? "Không đo được." : "Không đo được vì bản này không chọn mã nào.";
}

function Figure({ name, x, children }: { name: string; x: number | null; children?: ReactNode }) {
  return (
    <div>
      <div className="second">{name}</div>
      <div className={`figure ${x == null ? "faint" : colour(x)}`}>{percent(x)}</div>
      <div className="small faint">{children}</div>
    </div>
  );
}

/** One ranking: how it did, and each listing it picked. */
export function RankingDetail({ row, result }: { row: PicksRow; result: Results }) {
  const { id, rows, h20, start, lesson } = row;
  const plan = result.tranches.rows.find((r) => r.id === id);
  const [reports, setReports] = useState<Report[]>([]);
  useEffect(() => {
    let open = true;
    getReports().then((list) => { if (open) setReports(list); }, () => {});     // without the list there is only no button
    return () => { open = false; };
  }, []);
  const report = reportOf(id, reports);
  return (
    <>
      <Back />
      <div className="account-head">
        <div>
          <h1 tabIndex={-1}>Bản xếp hạng {stamp(row.as_of)}</h1>
          <p className="outcome">{outcome(row, result.missing)}</p>
          <p className="second">
            Đo từ giá đóng cửa {start && `${stamp(start)}, `}phiên đầu tiên sau ngày xếp hạng. Chưa trừ phí và thuế.
          </p>
        </div>
        {report && (
          <RowLink id={REPORT} className="btn" href={address({ report: report.name, from: "results", ranking: id })}>Mở báo cáo gốc</RowLink>
        )}
      </div>
      <div className="account-figures">
        <Figure name="Mã được chọn" x={h20.picks}>theo tỷ trọng</Figure>
        <Figure name="Trung bình rổ" x={h20.basket}>{result.missing.length ? "các mã VN30 có giá" : "các mã VN30"}</Figure>
        <Figure name="ETF VN30" x={h20.etf} />
        <Figure name="Theo kế hoạch" x={plan?.plan ?? null}>
          {plan?.reason ? "không có kế hoạch theo đợt"
            : plan?.plan != null && plan.exposure != null ? `lúc đầu ${share(plan.exposure / 100, 0)} cổ phiếu`
            : "giữ tiền mặt, mua theo đợt"}
        </Figure>
      </div>
      {!!plan?.unchecked.length && (
        <p className="faint">
          <span className="unchecked"><StateIcon state="error" /></span>{" "}
          {plan.unchecked.map((label) => (label === "cut" ? "Điều kiện giảm tỷ trọng" : `Đợt ${label}`)).join(", ")}: chưa
          kiểm tra được đầy đủ trên bản ghi, nên có thể đã đạt sớm hơn, hoặc đã đạt mà không thấy.
        </p>
      )}
      {lesson && <section><h2>Bài học, do AI viết</h2><p className="lesson">{lesson}</p></section>}
      {rows.length > 0 && (
        <section>
          <h2 id="results-listings" tabIndex={-1}>Từng mã trong bản này</h2>
          <Table id="listings" label="Từng mã trong bản xếp hạng" unit="mã" layout="listings-table" rows={rows}
            head={<>
              <Head><span className="rank-name">Hạng</span></Head>
              <Head>Mã</Head>
              <Head className="r">Tỷ trọng</Head>
              <Head className="r">Sau 5 phiên</Head>
              <Head className="r">Sau 20 phiên</Head>
              <Head className="verdict-cell">So với trung bình rổ{h20.basket != null && ` (${percent(h20.basket)})`}</Head>
            </>}
            row={(r) => {
              const over = r.r20 == null || h20.basket == null ? null : r.r20 - h20.basket;
              return (
                <div role="row" className="result-row" key={r.symbol}>
                  <Cell className="second">{r.rank}</Cell>
                  <Cell><SymbolLink id={r.symbol} symbol={r.symbol} /></Cell>
                  <Cell className="r">{share(r.weight / 100, Number.isInteger(r.weight) ? 0 : 1)}</Cell>
                  <Cell className="r"><Change x={r.r5} /></Cell>
                  <Cell className="r"><Change x={r.r20} /></Cell>
                  <Cell className="verdict-cell">{over == null ? "—" : colour(over) === "flat" ? "ngang" : over > 0 ? "hơn" : "kém"}</Cell>
                  <Go />
                </div>
              );
            }} />
          {h20.diff != null && (
            <p className="faint">Một bản riêng lẻ chưa nói lên AI đúng hay sai. Xem trung bình của mọi bản ở màn Kết quả.</p>
          )}
        </section>
      )}
    </>
  );
}

const LOTS = 12;

/** One advice or rating: every time it was given, the waiting ones first. */
export function GroupDetail({ group, of, result }: { group: MeasuredGroup; of: "advice" | "ratings"; result: Results }) {
  const { key, side, count, lots } = group;
  const name = of === "advice" ? ADVICE[key] ?? key : key;
  const never = (l: Lot) => l.diff == null && (l.done >= 5 || result.missing.includes(l.symbol));
  const waits = lots.filter((l) => l.diff == null && !never(l));
  const gone = lots.filter(never).length;
  const rule = !side ? `${name} không chấm đúng hay sai.`
    : `${of === "advice" ? "Lời khuyên" : "Kết luận"} ${side > 0 ? "mua là đúng khi mã hơn" : "bán là đúng khi mã kém"} VN30.`;
  return (
    <>
      <Back />
      <h1 id="results-lots" tabIndex={-1}>{name}: {count} lượt đã đo</h1>
      <p className="outcome">
        {rule}{" "}
        {!count ? "Chưa có lượt nào tới hạn."
          : `${side ? `Đúng ${group.right}/${count} lượt` : `${group.beat}/${count} lượt hơn VN30`}, chênh trung bình ${points(group.mean)} điểm %.`}
      </p>
      {!!side && <Level level={result.questions.find((q) => q.id === of)!.level} />}
      <section>
        <Table id="lots" label="Các lượt đã gộp" unit="lượt" layout={side ? "lots-table" : "lots-table plain"} first={waits.length + LOTS}
          rows={[...waits, ...lots.filter((l) => !waits.includes(l))]}
          head={<>
            <Head>Ngày</Head>
            <Head>Mã</Head>
            <Head className="r">Lợi nhuận</Head>
            <Head className="r">ETF VN30</Head>
            <Head className="r">Chênh, điểm %</Head>
            {side !== 0 && <Head className="verdict-cell"><span className="wide">AI đúng hay sai</span><span className="narrow">AI</span></Head>}
          </>}
          row={(l) => (
            <div role="row" className="result-row" key={`${l.day} ${l.symbol}`}>
              <Cell>{stamp(l.day)}</Cell>
              <Cell><SymbolLink id={`${l.day} ${l.symbol}`} symbol={l.symbol} /></Cell>
              <Cell className="r"><Change x={l.ret} /></Cell>
              <Cell className="r"><Change x={l.etf} /></Cell>
              <Cell className="r">
                {l.diff != null ? <Change x={l.diff} text={points} /> : never(l) ? <span className="faint">{NEVER}</span> : <Waiting done={l.done} of={5} />}
              </Cell>
              {side !== 0 && (
                <Cell className="verdict-cell">
                  {l.diff == null ? <span className="faint">{never(l) ? "—" : "chờ"}</span>
                    : <span className="verdict">{l.diff * side > 0 ? <><StateIcon state="done" />đúng</> : <><Cross />sai</>}</span>}
                </Cell>
              )}
              <Go />
            </div>
          )} />
        <p className="faint">
          Đo sau 5 phiên. Chưa trừ phí và thuế.
          {waits.length > 0 && ` ${waits.length} lượt đang chờ, chưa tính vào trung bình.`}
          {gone > 0 && ` ${gone} lượt không đo được vì thiếu giá.`}
        </p>
      </section>
    </>
  );
}
