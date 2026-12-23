# Tài khoản (phần 3) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Màn Tài khoản mới: tổng tài sản ở tiêu đề, thước khoảng cách cho mã đang giữ, bảng 8 cột, và chế độ giả định giá không thể nhầm với số thật.

**Architecture:** Máy chủ chỉ thêm một tổng. `ui/src/accountModel.ts` gồm các hàm thuần đổi số thành tiêu đề, hàng số, thứ tự và vị trí trên thước; component chỉ vẽ. `useAccount` giữ số thật và số giả định riêng nhau, đọc lại mỗi khi `useOverview` nhận số mới.

**Tech Stack:** Python 3 + FastAPI, React 19, TypeScript 7, Vitest 5, CSS thuần. Không thêm thư viện.

**Spec:** `docs/superpowers/specs/2026-12-23-ui-redesign-3-account-design.md`. Mẫu bố cục: `docs/design/prototype-source.html` dòng 293–312, CSS 160–185.

## Global Constraints

- Không commit. Mỗi task kết thúc bằng chạy test.
- Không gọi CDN, không có nút Mua, Bán, đặt lệnh. Màn chỉ đọc: không ghi file, không gọi TCBS.
- Nhãn tiếng Việt đúng từng chữ trong spec và kế hoạch này. Tên trong code, docstring, comment bằng tiếng Anh.
- API chỉ thêm trường. Không đổi công thức lãi/lỗ, `scan.stop_of`, nguồn số.
- Không bao giờ hiện số giả định mà thiếu băng báo.
- Nhãn ngày chỉ lấy từ `dayLabel`. Không ghi ngày kiểu ISO trên màn.
- Dùng lại biến màu, lớp CSS và hàm trong `format.ts`. Màu luôn kèm chữ hoặc dấu.
- Test, tài liệu, ảnh dùng số giả trong `fixtures.ts` (`held`), không dùng số tài khoản thật.
- Không đụng `tradingagents/llm_clients/`. Không chạy `tradingagents executions --capture`. Không ghi vào `~/.tradingagents`.
- Kiểm tra: `.venv/bin/python -m pytest -q`; `uvx ruff check tradingagents cli tests`; trong `ui/`: `npx vitest run`, `npm run build`.

## Review Focus

1. **Giá mới tới giữa lúc kéo thanh trượt:** câu trả lời cũ không đè câu mới; thanh trượt không nhảy. (Task 3)
2. **Mã bị bán hết trong lúc đang giả định riêng mã đó:** mức riêng của mã ấy bị bỏ, không gửi mã lạ. (Task 3)
3. **Thiếu giá vốn:** lãi/lỗ của mã hiện "—", tổng ghi "chưa gồm", tiêu đề vẫn là tổng tài sản vì tổng đó đúng. (Task 1)
4. **Cắt lỗ hoặc giá vốn cách giá quá xa:** đứng ở mép kèm mũi tên, nhãn không tràn ra ngoài ở 360px. (Task 2)
5. **Máy chủ cũ chưa có `at_stop` tổng:** dòng tổng cắt lỗ được ẩn, không hiện `NaN`. (Task 2)

## Các file

| File | Vai trò |
|---|---|
| `tradingagents/ui/pnl.py` | Tổng `at_stop` |
| `ui/src/accountModel.ts` (mới) | Hàm thuần của màn Tài khoản |
| `ui/src/PriceScale.tsx` (mới) | Thước của một mã |
| `ui/src/Distances.tsx` (mới) | Mục "Khoảng cách tới các mức giá" |
| `ui/src/useAccount.ts` (mới) | Đọc số thật và số giả định |
| `ui/src/Account.tsx` | Viết lại: ghép các phần, băng báo, thanh trượt, bảng |
| `ui/src/today.ts`, `api.ts`, `fixtures.ts`, `styles.css` | Kiểu của `dayLabel`, trường mới, số giả, kiểu dáng |

---

### Task 1: Tổng ở mức cắt lỗ và các hàm thuần

**Files:**
- Modify: `tradingagents/ui/pnl.py` (`table`), `ui/src/api.ts` (`Account`), `ui/src/today.ts` (`dayLabel`), `ui/src/fixtures.ts`
- Create: `ui/src/accountModel.ts`
- Test: `tests/test_ui_pnl.py`, `ui/src/accountModel.test.ts`, `ui/src/today.test.ts`

**Interfaces — Produces:**

```ts
// api.ts: Account thêm at_stop?: number | null
// today.ts: dayLabel(o: Pick<Overview, "day" | "account">): string   (thân hàm giữ nguyên)
// accountModel.ts
export type Moves = { all: number; own: Record<string, number> };
export type SortKey = "stop" | "zone" | "weight";
export type Figure = { name: string; value: string; note: string; tone: string };
export function moveQuery(m: Moves): string;                       // luôn có all=, own thành pct.<MÃ>=
export function moveOf(m: Moves, symbol: string): number;          // own trước, rồi all
export function uniform(m: Moves): boolean;                        // không mã nào có mức riêng khác all
export function unpriced(a: Account): AccountRow[];                // price == null
export function stopGap(r: AccountRow): number | null;             // (price - stop) / price
export function zoneGap(r: AccountRow): number | null;             // max(0, (price - cận trên vùng) / price)
export function sortRows(rows: AccountRow[], key: SortKey): AccountRow[];  // không sửa mảng gốc
export function accountTitle(a: Account, day: string, plan: Overview["plan"]): { title: string; sub: string };
export function assumedTitle(a: Account, m: Moves): { title: string; sub: string };
export function figures(a: Account, day: string): Figure[];
export function assumedFigures(real: Account, assumed: Account): Figure[];
export function scaleX(v: number, price: number): { x: number; off: "" | "‹" | "›" };
```

- [ ] **Step 1: Fixture.** Thêm `held: Account` vào `fixtures.ts` (`source: "live"`, `as_of: "2026-11-06T13:14:00+07:00"`, `ref_as_of: "2026-11-05"`, phí 0,15, thuế 0,1, `complete: true`, `book_error: ""`). Tổng: capital 312465000, stocks 216065000, cash 96400000, unrealized 4115000, day 265000, if_sold 3574838, at_stop −13230000. Các dòng (shares, cost, price, ref, stop):
  HPG 2000, 26400, 27650, 27250, 24800 · FPT 500, 118500, 112300, 113400, 108000 · TCB 1500, 33200, 35450, 35100, 31500, zone [34200, 35000] · MWG 400, 78900, 84200, 84200, 75500 · VCB 300, 61800, 59200, 60900, 58900. Các trường còn lại tính từ những số này bằng một hàm nhỏ trong fixture.

- [ ] **Step 2: Test Python hỏng** trong `test_ui_pnl.py`, dùng `Holding` với đúng số ở Step 1:
  - `test_the_loss_if_every_listing_closes_at_its_stop`: `table(...)["at_stop"] == -13_230_000`; bỏ stop của HPG thì `-10_030_000`; không mã nào có stop thì `None`.
  - `test_a_what_if_leaves_the_loss_at_the_stops`: `whatif(..., all_pct=-5)["at_stop"] == -13_230_000` và `["unrealized"] == approx(-6_688_250)`.

- [ ] **Step 3: Test TS hỏng** trong `accountModel.test.ts` (ngày xem `2026-11-06`, kế hoạch 65%/80%):

| Trường hợp | `title` | `sub` |
|---|---|---|
| `held` | Tổng tài sản 312.465.000, hôm nay +265.000 | Cổ phiếu chiếm 69,1% vốn. Kế hoạch lúc này 65%, tối đa 80%. |
| `source: "close"`, as_of 2026-11-05, ref 2026-11-04 | Tổng tài sản 312.465.000, phiên 05/11 +265.000 | Số của 05/11. Cổ phiếu chiếm 69,1% vốn. Kế hoạch … |
| như trên, ref 2026-11-03 | Tổng tài sản 312.465.000, từ 03/11 tới 05/11 +265.000 | như trên |
| `day: null` | Tổng tài sản 312.465.000 | như dòng đầu |
| kế hoạch null | như dòng đầu | Cổ phiếu chiếm 69,1% vốn. |
| cash và capital null | Cổ phiếu 216.065.000, chưa đọc được tiền mặt | Chưa tính được tổng tài sản và tỷ trọng. |
| FPT không giá | Thiếu giá FPT, tổng chưa đầy đủ | Các tổng bên dưới chưa gồm 500 cp FPT. |
| FPT, VCB không giá | Thiếu giá FPT, VCB, tổng chưa đầy đủ | Các tổng bên dưới chưa gồm 500 cp FPT, 300 cp VCB. |
| rows rỗng | Tổng tài sản 96.400.000, chưa giữ mã nào | (rỗng) |
| source null | Chưa có số tài khoản | Đăng nhập TCBS để đọc. |

  Thứ tự ưu tiên khi trùng: source null, rows rỗng, thiếu giá, thiếu tiền mặt, còn lại. Quá 3 mã thiếu giá thì tiêu đề dùng "và N mã khác" như màn Hôm nay (hàm ở `today.ts:75`, xuất ra để dùng chung).

  Giả định (số của `assumed`: giá × 0,95):
  - all −5: "Nếu cả danh mục giảm 5%: lỗ chưa chốt 6.688.250"; dòng phụ "2 mã xuống dưới mức cắt lỗ: FPT, VCB." (các mã có `price < stop`, theo thứ tự của `rows`); không có mã nào thì "Không mã nào xuống dưới mức cắt lỗ."
  - all +2,5: "Nếu cả danh mục tăng 2,5%: lãi chưa chốt …"; all 0 và không có mức riêng: "Kéo để giả định giá"; có mức riêng: "Theo giá giả định: lãi chưa chốt …".

  Còn lại:
  - `moveQuery({all: -5, own: {HPG: 0}}) === "all=-5&pct.HPG=0"`; `moveQuery({all: 0, own: {}}) === "all=0"`.
  - `sortRows`: "stop" cho VCB, FPT, HPG, MWG, TCB; "weight" cho FPT, HPG, TCB, MWG, VCB; "zone" cho TCB đứng đầu. Mã thiếu số liệu đứng cuối, bằng nhau thì theo mã.
  - `figures(held, day)`: tên theo thứ tự Hôm nay, Lãi/lỗ chưa chốt, Nếu bán hết, Tổng tài sản, Cổ phiếu, Tiền mặt; giá trị +265.000, +4.115.000, +3.574.838, 312.465.000, 216.065.000, 96.400.000; ghi chú của "Lãi/lỗ chưa chốt" là "+1,94%", "Nếu bán hết" là "đã trừ phí và thuế", cổ phiếu "69,1% vốn", tiền mặt "30,9% vốn". Tên ô đầu là `dayLabel`.
  - Thiếu giá FPT: năm ô đầu có "chưa gồm FPT"; tiền mặt không có, và không ghi % vốn ở đâu cả. Thiếu giá vốn FPT: chỉ "Lãi/lỗ chưa chốt" và "Nếu bán hết" có "chưa gồm FPT", tiêu đề như bình thường.
  - `assumedFigures`: Tổng tài sản (ghi chú "thật 312.465.000"), Thay đổi (−10.803.250, "so với số thật"), Lãi/lỗ chưa chốt, Nếu bán hết, Cổ phiếu (đều "thật …"), Tiền mặt ("không đổi"). Không có ô kết quả ngày.
  - `scaleX(price, price).x` ≈ 54,17; −13% là 0; +11% là 100; ngoài thì x ở 0 hoặc 100 và `off` là "‹" hoặc "›".

- [ ] **Step 4:** Chạy `pytest -q tests/test_ui_pnl.py` và `npx vitest run src/accountModel.test.ts`. Expected: FAIL.
- [ ] **Step 5:** Viết `at_stop` và `accountModel.ts`. `table["at_stop"]` là tổng các dòng khác None, None nếu không có dòng nào.
- [ ] **Step 6:** Chạy lại hai lệnh trên cùng `src/today.test.ts`. Expected: PASS.

### Task 2: Thước và mục khoảng cách

**Files:**
- Create: `ui/src/PriceScale.tsx`, `ui/src/Distances.tsx`
- Modify: `ui/src/styles.css`
- Test: `ui/src/Distances.test.tsx`

**Interfaces:**
- Consumes: `scaleX`, `sortRows`, `stopGap`, `SortKey` (Task 1).
- Produces: `PriceScale({ row, assumed }: { row: AccountRow; assumed?: number | null })`; `Distances({ real, assumed }: { real: Account; assumed: Account | null })`. `row` luôn là số thật.

- [ ] **Step 1: Test hỏng:**
  - `a row`: mã là liên kết `#/chart/VCB`; "300 cp"; giá 59.200 và −2,79%; "0,5%" ở Cách cắt lỗ; −780.000 và −4,21%; −870.000.
  - `the scale's name`: "Giá 35.450, cắt lỗ 31.500, vùng mua 34.200–35.000, giá vốn 33.200, tham chiếu 35.100"; có giả định thì thêm ", giả định 33.678".
  - `levels off the scale`: stop bằng 50% giá đứng ở mép trái kèm "‹".
  - `at or under the stop`: giá 58.000, stop 58.900 ghi "Dưới 1,6%", hàng có lớp `alerted`; giá bằng stop ghi "Đúng mức cắt lỗ" và cũng có lớp đó.
  - `no stop`: "Chưa có mức cắt lỗ", vẫn vẽ thước với các mức còn lại. `no price`: "Không có giá", không có `role="img"`.
  - `sorting`: ba nút "Gần cắt lỗ trước", "Gần vùng mua trước", "Tỷ trọng lớn trước" với `aria-pressed`; mặc định nút đầu; bấm thì thứ tự hàng đổi.
  - `the total`: "Nếu mọi mã đóng cửa ở mức cắt lỗ: −13.230.000, chưa trừ phí và thuế."; HPG thiếu stop: thêm "(4/5 mã; HPG chưa có mức cắt lỗ)"; thiếu giá vốn thì "HPG chưa có giá vốn"; `at_stop` vắng mặt thì không có dòng này.
  - `assumed`: Giá, Cách cắt lỗ, Lãi/lỗ theo giả định; dưới giá ghi "thật 59.200"; cột "Nếu đóng cửa ở cắt lỗ" không đổi; chấm giá thật vẫn ở 54,17%; thứ tự hàng theo số thật để hàng không nhảy khi kéo.
- [ ] **Step 2:** `npx vitest run src/Distances.test.tsx`. Expected: FAIL.
- [ ] **Step 3:** Viết hai component và CSS (tiền tố `.scale-`, `.distances`). Hàng tiêu đề có vạch −10%, −5%, "Giá thật", +5%, +10%; chú thích: Dưới cắt lỗ, Vùng mua, Giá vốn, Từ tham chiếu tới giá, và Giá giả định khi đang giả định. Dưới 760px, thước xuống dòng riêng và "Cách cắt lỗ:", "Nếu đóng cửa ở cắt lỗ:" được ghi trong hàng.
- [ ] **Step 4:** Chạy lại. Expected: PASS.

### Task 3: Đọc số, giả định và ghép màn

**Files:**
- Create: `ui/src/useAccount.ts`
- Modify: `ui/src/Account.tsx` (viết lại), `ui/src/styles.css`
- Test: `ui/src/Account.test.tsx` (viết lại), `ui/src/App.test.tsx` nếu nhãn đổi

**Interfaces:**
- Consumes: mọi hàm của Task 1, `Distances` (Task 2), `useOverview`.
- Produces: `useAccount(pushed: unknown): { real: Account | null; assumed: Account | null; moves: Moves | null; error: string | null; move(m: Moves): void; stop(): void; reload(): void }`.

**Quy tắc của `useAccount`:**
- Đọc `/api/account` lúc mở và mỗi khi `pushed` (dữ liệu overview) đổi. Bỏ hẹn giờ 2 phút.
- `moves` khác null thì đọc song song `/api/account` và `/api/account/whatif?<moveQuery>`, đặt cả hai cùng lúc. Kéo thanh chờ 200 ms rồi mới đọc.
- Chỉ câu trả lời mới nhất được dùng. Lỗi thì giữ `real`, `assumed`, `moves` như cũ và đặt `error`: "Không đọc được tài khoản: …" hoặc "Không tính được giả định: …".
- Mã không còn trong `real.rows` bị bỏ khỏi `moves.own`. Có mã mất giá thì giả định kết thúc, `error` là "Đã về số thật: thiếu giá FPT."
- `stop()` xóa giả định ngay, không chờ mạng.

- [ ] **Step 1: Test hỏng:**
  - `the real screen`: tiêu đề cấp 1 đúng Task 1, sáu ô số, hai mục "Khoảng cách tới các mức giá" và "Chi tiết từng mã đang giữ", không có thanh trượt.
  - `the detail table`: 8 cột Mã, Số lượng, Giá vốn, Giá, Hôm nay, Lãi/lỗ, Giá trị, Tỷ trọng (cột 5 theo `dayLabel`); "bán được 2.000, đang về 0"; "tham chiếu 27.250"; dòng tổng "5 mã", +265.000, +4.115.000, 216.065.000, 69,1%. Thiếu giá FPT: mọi tỷ trọng "—", dòng tổng "4/5 mã".
  - `the same day label as Today`: cùng một overview và account, nhãn ở hai màn bằng nhau.
  - `a failed book`: `book_error` thì số vẫn còn, có dòng "Không đọc được tài khoản (…)" và liên kết `#/control?section=login`. `source: null` cũng có liên kết này.
  - `starting`: bấm "Giả định giá" hiện băng "Đang giả định giá. Các số bên dưới không phải số thật.", nút "Về số thật" nhận focus, 1 + 5 thanh trượt −10..10 bước 0,5; tiêu đề "Kéo để giả định giá". Băng báo hiện ngay, trước khi có trả lời.
  - `moving all`: kéo −5 gọi `all=-5`; tiêu đề đổi; kết quả ngày trong bảng là "—"; cột giá là "Giá giả định" kèm "thật …". Kéo HPG về 0 gọi `all=-5&pct.HPG=0` và thanh chung ghi "khác nhau"; kéo thanh chung lần nữa xóa mức riêng. "Về 0%" đưa mọi thanh về 0 và vẫn giữ băng báo.
  - `back to real`: "Về số thật" bỏ băng báo, số thật hiện ngay, focus về nút "Giả định giá"; trả lời giả định tới muộn không hiện.
  - `a failed what-if`: băng báo và số giả định cũ còn nguyên, có thêm dòng lỗi.
  - `new figures while assuming`: overview mới làm cả hai địa chỉ được đọc lại, thanh trượt giữ nguyên; mã đã bán hết biến khỏi `own`; mã mất giá kết thúc giả định.
  - `a missing price`: nút "Giả định giá" bị khóa, cạnh nút ghi "Thiếu giá FPT nên chưa giả định được."
  - `not loaded`: "Đang tải…"; lỗi lần đầu có nút "Thử lại".
- [ ] **Step 2:** `npx vitest run src/Account.test.tsx`. Expected: FAIL.
- [ ] **Step 3:** Viết `useAccount` và `Account.tsx`. Dòng phiên và giờ giá dùng `StatusLine` như màn Hôm nay. Băng báo dính ở đầu màn khi cuộn. Dưới 760px bảng thành danh sách bằng CSS, giữ vai trò bảng cho trình đọc màn hình. Dưới bảng: "Bán được là phần đã về tài khoản. Lãi/lỗ chưa trừ lãi vay margin; giá vốn là số TCBS báo. Mã đã bán hết trong ngày không có trong bảng."
- [ ] **Step 4:** Xóa CSS cũ chỉ màn này dùng. Chạy `npx vitest run` và `npm run build`. Expected: PASS, không cảnh báo TypeScript.

### Task 4: Hướng dẫn và chạy thật

**Files:**
- Modify: `HUONG_DAN.md` (3m), `docs/superpowers/HANDOFF.md`, `docs/codegraph/*` (sinh lại)

- [ ] **Step 1:** `HUONG_DAN.md`: thêm mục "Màn Tài khoản" (tiêu đề, thước, bảng, giả định giá, vì sao có lúc giá ở đây cũ hơn màn Hôm nay); bỏ đoạn "Tài khoản - giả định giá" cũ.
- [ ] **Step 2:** `HANDOFF.md`: phần 3 xong, phần 4 kế tiếp. Ghi việc để lại: màn Hôm nay vẫn hiện tỷ trọng tính trên tổng chưa đủ khi thiếu giá một mã.
- [ ] **Step 3:** `.venv/bin/python scripts/codegraph.py`, rồi pytest, ruff, vitest, build toàn bộ. Ghi số thật.
- [ ] **Step 4: Chạy thật, chỉ đọc.** Máy chủ thử trên bản sao nhật ký trong scratchpad, `TRADINGAGENTS_RESULTS_DIR` riêng, cổng 8711. Bằng Chrome xem `#/account` ở 1440, 1024, 390, 360px, sáng và tối: trong phiên, sau phiên, số phiên cũ, thiếu giá, thiếu cắt lỗ, đang giả định −5%. Không tràn ngang, không lỗi console. So nhãn ngày với `#/`.
- [ ] **Step 5:** Mã băm nhật ký, xếp hạng và tài khoản giả lập thật trước và sau không đổi do máy chủ thử. Tắt đúng máy chủ đã mở. Báo rõ phần chưa kiểm tra được.
