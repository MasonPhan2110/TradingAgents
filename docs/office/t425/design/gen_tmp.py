from pathlib import Path

HERE = Path(__file__).parent
LINES = (HERE.parents[3] / 'ui/src/styles.css').read_text().splitlines()


def cut(*ranges):
    return '\n'.join('\n'.join(LINES[a - 1:b]) for a, b in ranges)


CSS = cut((9, 26), (46, 46), (68, 70), (73, 77), (133, 135), (150, 150), (210, 280), (298, 310), (318, 322), (340, 348), (700, 755))
CSS += '''
/* new in t425 */
[data-theme="dark"] { --up-bg: #1f5c40; --down-bg: #7d2a3b; --new-bg: #453218; }
[data-theme="light"] { --up-bg: #a9e3c4; --down-bg: #ffb9c5; --new-bg: #ffe0ba; }
.live { padding: 0 3px; border-radius: var(--r-1); } .num .live { margin-right: -3px; }
.live.up, .live.down { color: inherit; }
.live.held.up { background: var(--up-bg); box-shadow: inset 0 2px var(--up); }
.live.held.down { background: var(--down-bg); box-shadow: inset 0 -2px var(--down); }
@media (prefers-reduced-motion: no-preference) {
  .live.play.up { animation: live-up 1s linear; }
  .live.play.down { animation: live-down 1s linear; }
}
@keyframes live-up { 0%, 60% { background: var(--up-bg); box-shadow: inset 0 2px var(--up); } 100% { background: transparent; box-shadow: inset 0 2px transparent; } }
@keyframes live-down { 0%, 60% { background: var(--down-bg); box-shadow: inset 0 -2px var(--down); } 100% { background: transparent; box-shadow: inset 0 -2px transparent; } }
.today-row.alerted.new { background: var(--new-bg); box-shadow: inset 4px 0 var(--warn); }
.today-new { display: inline-block; margin-left: 6px; padding: 0 7px; border: 1px solid var(--text); border-radius: var(--r-1);
  background: var(--text); color: var(--bg); font-size: var(--fs-2); font-weight: 600; white-space: nowrap; }
.nowrap { white-space: nowrap; }

/* the sheet around the frames; not part of the product */
:root { font-family: "Source Sans 3", "Segoe UI", system-ui, sans-serif; font-size: 14px;
  --fs-1: 12px; --fs-2: 13px; --fs-3: 15px; --fs-4: 17px; --fs-5: 22px; --fs-6: 28px; --fs-7: 32px;
  --sp-1: 4px; --sp-2: 8px; --sp-3: 12px; --sp-4: 16px; --sp-5: 24px; --sp-6: 32px; --r-1: 2px; --r-2: 4px; }
body { margin: 0; padding: 24px; background: #c9ced3; color: #15181b; }
.sheet > h1 { margin: 0 0 4px; font-size: 24px; }
.sheet > h2 { margin: 36px 0 4px; font-size: 19px; }
.note { max-width: 78ch; margin: 0 0 12px; font-size: 15px; line-height: 1.45; }
.bar { position: sticky; top: 0; z-index: 5; display: flex; flex-wrap: wrap; gap: 8px; margin: 12px 0; padding: 8px 0; background: #c9ced3; }
.bar button { min-height: 36px; padding: 0 14px; border: 1px solid #465058; border-radius: 4px; background: #fff; color: #15181b; font: inherit; font-size: 15px; cursor: pointer; }
.bar button:focus-visible { outline: 2px solid #2354c4; outline-offset: 2px; }
.pair { display: flex; flex-wrap: wrap; align-items: flex-start; gap: 20px; }
.frame { background: var(--bg); color: var(--text); padding: 22px 16px; overflow: hidden; }
.wide { max-width: 1240px; }
.half { flex: 1 1 520px; min-width: 0; }
.phone { width: 360px; padding: 12px 10px; }
.today.cols { grid-template-columns: minmax(0, 1fr) 304px; }
.today.cols .today-side { display: flex; flex-direction: column; padding: 0 0 0 var(--sp-5); border-top: 0; border-left: 1px solid var(--line); }
.today.cols .today-side section + section { padding-top: var(--sp-4); border-top: 1px solid var(--line); }
.phone .today h1 { font-size: 25px; }
.phone .status-line { gap: 0 14px; margin-bottom: 10px; font-size: var(--fs-2); }
.phone .today .btn { min-height: 44px; }
.phone .banner-bar > span { flex: 1 1 200px; }
.phone .banner-bar a { display: inline-flex; align-items: center; min-height: 44px; margin-left: 0; }
.states { width: 100%; border-collapse: collapse; background: var(--bg); color: var(--text); font-size: 15px; }
.states :is(th, td) { padding: 8px 10px; border-bottom: 1px solid var(--line); text-align: left; vertical-align: top; }
.states th { width: 230px; color: var(--muted); font-size: 13px; font-weight: 400; }
.states .banner-bar { border: 1px solid var(--warn); }
.states .warn { color: var(--warn); }
.chart-stub { height: 90px; margin: 8px 0; border: 1px solid var(--line); color: var(--muted); display: grid; place-items: center; font-size: 13px; }
@media (max-width: 1000px) { .today.cols { grid-template-columns: minmax(0, 1fr); } .today.cols .today-side { padding: 0; border-left: 0; } }
'''


def live(text, way=''):
    return f'<span class="live {way} held" data-way="{way}">{text}</span>' if way else f'<span class="live">{text}</span>'


def chip(level, at, new=False):
    name = {'watch': 'Theo dõi', 'action': 'Hành động', 'info': 'Thông tin'}[level]
    return f'<div><span class="today-level {level}">{name} {at}</span>' + ('<span class="today-new">Mới</span>' if new else '') + '</div>'


def ruler(price, stop, zone=None, cost=None):
    x = lambda v: max(0, min(100, ((v - stop) / stop * 100 + 1.5) / 14.5 * 100))
    f = lambda v: f'{v:,.0f}'.replace(',', '.')
    o = f'<div class="ruler" role="img" aria-label="Giá {f(price)}, cắt lỗ {f(stop)}"><span class="ruler-under" style="width:{x(stop):.1f}%"></span><span class="ruler-axis"></span>'
    if zone:
        a, b = map(x, zone)
        o += f'<span class="ruler-zone" style="left:{a:.1f}%;width:{b - a:.1f}%"></span><span class="ruler-zone-text" style="--mid:{max(40, (a + b) / 2):.1f}%;--clear:100px">{f(zone[0])}–{f(zone[1])}</span>'
    if cost:
        c = x(cost)
        o += '<span class="ruler-cost off right" style="left:100%">›</span>' if c >= 100 else f'<span class="ruler-cost" style="left:{c:.1f}%"></span>'
    under = ' under' if price <= stop else ''
    return o + f'<span class="ruler-stop" style="left:{x(stop):.1f}%"></span><span class="ruler-stop-text">{f(stop)}</span><span class="ruler-price{under}" style="left:{x(price):.1f}%"></span></div>'


def row(code, price, held, why, rule, pct, day, res, rpct, *, way='', at='', alert='', new=False):
    t = lambda s: 'down' if s.startswith('−') else 'up' if s.startswith('+') else 'flat'
    cls = 'today-row' + (' alerted' if alert else '') + (' new' if new else '')
    old = f' <span class="muted nowrap">giá lúc {at}</span>' if at else ''
    return (f'<li class="{cls}"{" data-new" if new else ""}><div><div><a class="code" href="#">{code}</a> {live(price, way)}{old}</div><div class="muted">{held}</div></div>'
            f'<div class="row-why">{alert}<p>{why}</p></div>{rule}'
            f'<div class="row-day"><div class="{t(pct)}">{pct}</div><div class="small {t(day)}">{day}</div></div>'
            f'<div class="row-result"><div class="{t(res)}">{res}</div><div class="small {t(rpct)}">{rpct}</div></div></li>')


def group(title, note, rows):
    return (f'<section class="today-group"><div class="group-head"><div><h2>{title}</h2><span class="muted">{note}</span></div>'
            f'<span class="muted row-day">Hôm nay</span><span class="muted row-result">Lãi/lỗ</span></div><ul>{"".join(rows)}</ul></section>')


HPG = row('HPG', '27.350', '5.200 cp · 14,2%', 'Đang dưới mức cắt lỗ 150 đồng (0,5%). Chưa phải tín hiệu bán, vì cắt lỗ tính theo giá đóng cửa. Xem lại từ 14:15.',
          ruler(27350, 27500, cost=28600), '−1,97%', '−2.860.000', '−6.500.000', '−4,37%', way='down', alert=chip('watch', '10:42', True), new=True)
VCB = row('VCB', '61.200', '1.500 cp · 9,2%', 'Cách mức cắt lỗ 600 đồng (1,0%). Nếu đóng cửa ở mức đó, lỗ 2.100.000.',
          ruler(61200, 60600, cost=62000), '−0,49%', '−450.000', '−1.200.000', '−1,29%', alert=chip('watch', '09:58'))
SSI = row('SSI', '31.250', '1.200 cp · 3,8%', 'Cách mức cắt lỗ 50 đồng (0,2%).',
          ruler(31250, 31200, cost=32000), '−1,73%', '−660.000', '−900.000', '−2,34%', way='up', alert=chip('watch', '10:36'))
ACB = row('ACB', '24.050', 'Chưa nắm giữ', 'Giá vừa lên lại trên mức cắt lỗ của kế hoạch, chờ đủ 2 phút mới tính là cần mua.',
          ruler(24050, 24000, zone=(24200, 24800)), '−1,03%', '—', '—', '—', way='up')
FPT = row('FPT', '104.500', '1.000 cp · 10,5%', 'Cách mức cắt lỗ 6.500 đồng (6,2%).', ruler(104500, 98000, cost=99000), '+1,26%', '+1.300.000', '+5.500.000', '+5,56%', way='down')
MWG = row('MWG', '78.400', '800 cp · 6,3%', 'Cách mức cắt lỗ 6.400 đồng (8,2%).', ruler(78400, 72000, cost=74500), '+0,64%', '+400.000', '+3.120.000', '+5,23%', at='10:41')

STATUS = '''<div class="status-line"><span>Thứ Sáu 06/11/2026, trong phiên</span><span>{0}</span><span>TCBS còn 6 giờ 20 phút</span></div>'''
PART = 'Giá đang khớp, cập nhật lúc 10:42, 1 mã cập nhật mỗi 2 phút'
H1 = '<h1>Cần xem 3 mã: HPG dưới cắt lỗ, VCB gần cắt lỗ, SSI dưới cắt lỗ</h1><p class="today-sub">Hôm nay khớp 2 lần.</p>'
ALERTS = '<section class="today-alerts" aria-label="Cảnh báo"><button type="button" class="btn" aria-expanded="false">Xem 3 cảnh báo hôm nay</button></section>'
GROUPS = (group('Cần xem bây giờ', 'Xếp theo mức cảnh báo, rồi theo tỷ trọng', [HPG, VCB, SSI]) + group('Chờ điều kiện', 'Mua khi đủ điều kiện hoặc đủ tiền', [ACB])
          + group('Chỉ giữ', 'Không có việc theo kế hoạch', [FPT, MWG]))


def kv(name, value, cls=''):
    return f'<div class="kv"><span>{name}</span><span class="{cls}">{value}</span></div>'


SIDE = ('<aside class="today-side"><section><h2>Tài khoản</h2><div class="side-day"><div>Hôm nay</div><div class="figure down">−2.270.000</div></div>'
        + kv('Tổng tài sản', '1.000.000.000') + kv('Cổ phiếu', '438.740.000') + kv('Tiền mặt', '561.260.000') + kv('Lãi/lỗ chưa chốt', '+20.000 (+0,00%)', 'up')
        + '<p class="muted">Đơn vị VND.</p></section><section><h2>Thị trường</h2>'
        + kv('VNINDEX', live('1.742,18', 'down') + ' <span class="up">+0,21%</span>') + kv('VN30', live('1.986,40', 'up') + ' <span class="up">+0,35%</span>')
        + kv('Số mã tăng / giảm', '17 / 11') + '</section></aside>')


def today(theme, phone=False):
    if phone:
        inner = f'<div class="today"><div class="today-main">{H1}{ALERTS}{group("Cần xem bây giờ", "Xếp theo mức cảnh báo, rồi theo tỷ trọng", [HPG, VCB])}{group("Chỉ giữ", "Không có việc theo kế hoạch", [FPT, MWG])}</div></div>'
        return f'<div class="frame phone" data-theme="{theme}">{STATUS.format(PART)}{inner}</div>'
    return f'<div class="frame wide" data-theme="{theme}">{STATUS.format(PART)}<div class="today cols"><div class="today-main">{H1}{ALERTS}{GROUPS}</div>{SIDE}</div></div>'


def close(theme):
    rows = [row('HPG', '27.350', 'vừa xuống', 'Dòng mới có cảnh báo, trong phút đầu', '<p class="ruler-none"></p>', '−1,97%', '−2.860.000', '', '', way='down', alert=chip('watch', '10:42', True), new=True),
            row('HPG', '27.400', 'vừa lên', 'Cùng dòng, sau một phút', '<p class="ruler-none"></p>', '−1,79%', '−2.600.000', '', '', way='up', alert=chip('watch', '10:42')),
            row('FPT', '104.500', 'vừa xuống', 'Đang tăng trong ngày, vừa tụt một bước giá', '<p class="ruler-none"></p>', '+1,26%', '+1.300.000', '', '', way='down'),
            row('MWG', '78.400', 'không đổi', 'Không nháy', '<p class="ruler-none"></p>', '+0,64%', '+400.000', '', '', at='10:41')]
    return f'<div class="frame half" data-theme="{theme}"><div class="today"><div class="today-main"><ul>{"".join(rows)}</ul></div></div></div>'


def states(theme, rows):
    return f'<div class="frame wide" data-theme="{theme}"><table class="states">' + ''.join(f'<tr><th scope="row">{a}</th><td>{b}</td></tr>' for a, b in rows) + '</table></div>'


def banner(text):
    return f'<div class="banner-bar"><span>{text}</span><a href="#">Xem tác vụ</a></div>'


LINE = [('Đủ mọi mã và chỉ số', 'Giá đang khớp, cập nhật lúc 10:42'),
        ('Hai mã dùng dự phòng', 'Giá đang khớp, cập nhật lúc 10:42, 2 mã cập nhật mỗi 2 phút'),
        ('Một chỉ số dùng dự phòng', 'Giá đang khớp, cập nhật lúc 10:42, 1 chỉ số cập nhật mỗi 2 phút'),
        ('Cả hai loại', 'Giá đang khớp, cập nhật lúc 10:42, 2 mã và 1 chỉ số cập nhật mỗi 2 phút'),
        ('Không có websocket, hoặc nghỉ trưa', 'Giá đang khớp, quét lúc 10:41'),
        ('Cả hai nhịp đều cũ', '<span class="warn">Số cũ, quét lúc 10:31</span>')]
BANNERS = [('Quét chậm lỗi, giá vẫn mới', banner('Tài khoản và lệnh khớp là số lúc 10:31, giá vẫn cập nhật. Quét lỗi 4 lần liên tiếp, lần cuối lúc 10:41: Read timed out')),
           ('Quét chậm quá 5 phút, giá vẫn mới', banner('Tài khoản và lệnh khớp là số lúc 10:31, giá vẫn cập nhật. Bình thường đọc mỗi 2 phút.')),
           ('Như trên, hai mã dùng dự phòng', banner('Tài khoản và lệnh khớp là số lúc 10:31, giá vẫn cập nhật, trừ 2 mã. Bình thường đọc mỗi 2 phút.')),
           ('Cả hai nhịp đều cũ', banner('Số liệu đã cũ. Lần quét gần nhất lúc 10:31, bình thường giá cập nhật mỗi 5 giây, tài khoản mỗi 2 phút.')),
           ('Tác vụ, dòng Quét giá', 'Đang chạy. Giá mỗi 5 giây, tài khoản mỗi 2 phút, gần nhất 10:42'),
           ('Tác vụ, không có websocket', 'Đang chạy. Mỗi 2 phút, gần nhất 10:42')]


def head(code, price, way, change, tone, label, held, why, foot):
    return (f'<div class="today detail"><div class="today-main"><div class="detail-price"><h1>{code}</h1><span class="figure">{live(price, way)}</span>'
            f'<span class="{tone}">{change}</span><span class="muted">{label}</span><span class="muted">{held}</span></div><div class="why">{why}</div>'
            f'<div class="chart-stub">Biểu đồ nến như hiện nay, chỉ nến hôm nay đổi</div><p class="muted">{foot}</p></div></div>')


def dist(code, shares, price, way, pct, tone, cut_, res, rpct, at_stop, stop, now, alerted=False, at='', assumed=''):
    x = lambda v: max(0, min(100, ((v - now) / now * 100 + 13) / 24 * 100))
    under = f'<div class="small muted">thật {assumed}</div>' if assumed else f'<div class="small {tone}">{pct}</div>'
    scale = (f'<div class="scale" role="img" aria-label="Giá {price}"><span class="scale-real" style="left:{x(now):.1f}%"></span><span class="scale-under" style="width:{x(stop):.1f}%"></span>'
             f'<span class="scale-stop" style="left:{x(stop):.1f}%"></span><span class="scale-price" style="left:{x(now):.1f}%"></span></div>')
    old = f'<div class="small muted nowrap">lúc {at}</div>' if at else ''
    t = 'down' if res.startswith('−') else 'up'
    return (f'<li class="distances-row{" alerted" if alerted else ""}"><div><a class="code" href="#">{code}</a><div class="small muted">{shares} cp</div></div>'
            f'<div class="num"><div>{live(price, way)}</div>{under}{old}</div>{scale}<div class="num distances-cut"><span class="distances-name">Cách cắt lỗ: </span>{cut_}</div>'
            f'<div class="num"><div class="{t}">{res}</div><div class="small {t}">{rpct}</div></div><div class="num distances-at-stop {"down" if at_stop.startswith("−") else "up"}"><span class="distances-name">Nếu đóng cửa ở cắt lỗ: </span>{at_stop}</div></li>')


DIST = ''.join([
    dist('SSI', '1.200', '31.250', 'up', '−1,73%', 'down', '0,2%', '−900.000', '−2,34%', '−960.000', 31200, 31250, alerted=True),
    dist('VCB', '1.500', '61.200', '', '−0,49%', 'down', '1,0%', '−1.200.000', '−1,29%', '−2.100.000', 60600, 61200),
    dist('MWG', '800', '78.400', '', '+0,64%', 'up', '8,2%', '+3.120.000', '+5,23%', '−2.000.000', 72000, 78400, at='10:41')])

HTML = f'''<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>t425: giá và cảnh báo mỗi 5 giây</title>
<style>
{CSS}
</style>
</head>
<body>
<div class="sheet">
<h1>Giá và cảnh báo mỗi 5 giây</h1>
<p class="note">Các ô giá đang được giữ sáng để nhìn rõ. Trong sản phẩm mỗi ô chỉ sáng khoảng một giây rồi tắt: bấm "Nhịp kế tiếp" để xem đúng thời gian. Máy bật chế độ giảm chuyển động thì không nháy.</p>
<div class="bar">
<button type="button" id="beat">Nhịp kế tiếp (nháy thật)</button>
<button type="button" id="hold">Giữ sáng để xem</button>
<button type="button" id="minute" aria-pressed="false">Sau một phút: bỏ dấu "Mới"</button>
</div>

<h2>Hôm nay, trong phiên</h2>
<p class="note">HPG vừa xuống dưới cắt lỗ. SSI đã hồi lên trên mức nhưng còn ở nhóm đầu tối đa 2 phút, câu của nó nói đúng khoảng cách lúc này. FPT đang tăng trong ngày nhưng vừa tụt một bước giá nên nháy đỏ. MWG dùng giá dự phòng nên ghi giờ.</p>
{today('dark')}
<br>
{today('light')}

<h2>Dấu hiệu nhìn gần</h2>
<p class="note">Vạch ở mép trên là vừa lên, ở mép dưới là vừa xuống, để không phải phân biệt chỉ bằng xanh và đỏ.</p>
<div class="pair">{close('dark')}{close('light')}</div>

<h2>Điện thoại, 360px</h2>
<div class="pair">{today('dark', True)}{today('light', True)}
<div class="frame phone" data-theme="dark">{BANNERS[2][1]}<br>{STATUS.format(LINE[3][1])}</div></div>

<h2>Biểu đồ của một mã</h2>
<div class="pair">
<div class="frame half" data-theme="dark">{head('HPG', '27.350', 'down', '−550 (−1,97%)', 'down', 'giá đang khớp', '5.200 cp đang giữ', chip('watch', '10:42', True) + '<p>Đang dưới mức cắt lỗ 150 đồng (0,5%). Chưa phải tín hiệu bán, vì cắt lỗ tính theo giá đóng cửa. Xem lại từ 14:15.</p>', 'giá cập nhật mỗi 5 giây')}</div>
<div class="frame half" data-theme="light">{head('MWG', '78.400', '', '+500 (+0,64%)', 'up', 'giá lúc 10:41', '800 cp đang giữ', '<p>Cách mức cắt lỗ 6.400 đồng (8,2%).</p>', 'giá quét mỗi 2 phút')}</div>
</div>

<h2>Tài khoản, khoảng cách tới các mức giá</h2>
<p class="note">Nền của SSI theo cảnh báo đang giữ, nên không chớp khi giá qua lại quanh mức cắt lỗ. Thứ tự dòng chỉ đổi khi có quét 2 phút. Khi đang giả định giá thì không ô nào nháy.</p>
<div class="pair"><div class="frame half" data-theme="dark"><section class="distances"><ul>{DIST}</ul></section></div>
<div class="frame phone" data-theme="light"><section class="distances"><ul>{DIST}</ul></section></div></div>

<h2>Dòng trạng thái</h2>
{states('dark', LINE)}
<h2>Băng báo và màn Tác vụ</h2>
{states('dark', BANNERS)}
<br>
{states('light', BANNERS[:4])}
</div>
<script>
const lives = [...document.querySelectorAll('.live[data-way]')], fresh = [...document.querySelectorAll('[data-new]')];
const chips = [...document.querySelectorAll('.today-new')], minute = document.getElementById('minute');
document.getElementById('beat').onclick = () => lives.forEach((e) => {{ e.classList.remove('held', 'play'); void e.offsetWidth; e.classList.add('play'); }});
document.getElementById('hold').onclick = () => lives.forEach((e) => {{ e.classList.remove('play'); e.classList.add('held'); }});
minute.onclick = () => {{
  const on = minute.getAttribute('aria-pressed') !== 'true';
  minute.setAttribute('aria-pressed', on);
  fresh.forEach((e) => e.classList.toggle('new', !on));
  chips.forEach((e) => {{ e.hidden = on; e.style.display = on ? 'none' : ''; }});
}};
document.querySelectorAll('a').forEach((a) => a.addEventListener('click', (e) => e.preventDefault()));
</script>
</body>
</html>
'''
(HERE / 'mockup.html').write_text(HTML)
print(len(HTML), HTML.count('http'), CSS.count('{') - CSS.count('}'))
