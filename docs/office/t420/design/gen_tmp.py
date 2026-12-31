import re
from pathlib import Path

S = Path('ui/src/styles.css').read_text()


def block(a, b):
    i = S.index(a)
    return S[i:S.index(b, i)]


base = block(':root {', '/* Theme:')
tokens = block('[data-theme="dark"] {', ':root:not([data-theme])')
today = block('/* "Hôm nay": the work on the left', '.after { margin-top')
cont = block('@container (max-width: 720px)', '@media (max-width: 760px)').replace(
    '  .after-cols { grid-template-columns: minmax(0, 1fr); }\n', '')
CAP = 312465000
L = {'action': 'Hành động', 'watch': 'Theo dõi'}


def n(v):
    return f"{v:,.0f}".replace(',', '.')


def mark(v):
    return '+' if v > 0 else '−' if v < 0 else ''


def sg(v):
    return mark(v) + n(abs(v))


def pc(v, d=2):
    return mark(v) + f"{abs(v) * 100:.{d}f}%".replace('.', ',')


def tn(v):
    return 'up' if v > 0 else 'down'


def ruler(p, stop, cost, zone):
    def x(v):
        return min(100, max(0, ((v - stop) / stop * 100 + 1.5) / 14.5 * 100))
    o = f'<span class="ruler-under" style="width:{x(stop):.1f}%"></span><span class="ruler-axis"></span>'
    lab = f'Giá {n(p)}, cắt lỗ {n(stop)}'
    if zone:
        a, b = x(zone[0]), x(zone[1])
        lab += f', vùng mua {n(zone[0])}–{n(zone[1])}'
        o += (f'<span class="ruler-zone" style="left:{a:.1f}%;width:{b - a:.1f}%"></span>'
              f'<span class="ruler-zone-text" style="--mid:{min(80, max(36, (a + b) / 2)):.1f}%;--clear:0px">{n(zone[0])}–{n(zone[1])}</span>')
    if cost:
        lab += f', giá vốn {n(cost)}'
        r = (cost - stop) / stop
        if r > .13:
            o += '<span class="ruler-cost off right" style="left:100%">›</span>'
        elif r < -.015:
            o += '<span class="ruler-cost off left" style="left:0">‹</span>'
        else:
            o += f'<span class="ruler-cost" style="left:{x(cost):.1f}%"></span>'
    o += (f'<span class="ruler-stop" style="left:{x(stop):.1f}%"></span><span class="ruler-stop-text">{n(stop)}</span>'
          f'<span class="ruler-price" style="left:{x(p):.1f}%"></span>')
    return f'<div class="ruler" role="img" aria-label="{lab}">{o}</div>'


def chip(lv, at=''):
    return f'<span class="today-level {lv}">{L[lv]}{" " + at if at else ""}</span>'


def row(s, p, ref, stop, why, sh=0, cost=None, lv=None, at='', zone=None):
    d = p / ref - 1
    held = f'{n(sh)} cp · {pc(sh * p / CAP, 1)[1:]}' if sh else 'Chưa nắm giữ'
    if sh:
        day, un = (p - ref) * sh, (p - cost) * sh
        cells = (tn(day), sg(day), tn(un), sg(un), tn(un), pc(p / cost - 1))
    else:
        cells = ('flat', '—') * 3
    top = f'<div>{chip(lv, at)}</div>' if lv else ''
    return f'''<li class="today-row{' alerted' if lv else ''}">
<div><div><a class="code" href="#">{s}</a> {n(p)}</div><div class="muted">{held}</div></div>
<div class="row-why">{top}<p>{why}</p></div>
{ruler(p, stop, cost, zone)}
<div class="row-day"><div class="{tn(d)}">{pc(d)}</div><div class="small {cells[0]}">{cells[1]}</div></div>
<div class="row-result"><div class="{cells[2]}">{cells[3]}</div><div class="small {cells[4]}">{cells[5]}</div></div>
</li>
'''


SELL = 'Bên bán đang áp đảo trong 30 phút qua.'
DRY = 'Bên mua đang cạn khi giá gần sàn.'
NEAR = f'Cách mức cắt lỗ 300 đồng (0,5%). Nếu đóng cửa ở mức đó, lỗ 1.200.000. {SELL}'
MWG = row('MWG', 79500, 84200, 78000, f'Biến động −5,6% trong ngày. Cần tìm nguyên nhân. {DRY} {SELL} Cách mức cắt lỗ 1.500 đồng (1,9%).', 400, 78900, 'action', '13:38')
HPG = row('HPG', 27450, 27900, 26900, f'{SELL} Cách mức cắt lỗ 550 đồng (2,0%).', 2000, 26400, 'watch', '13:42')
VCB = row('VCB', 59200, 60900, 58900, NEAR, 300, 62900, 'watch', '13:46')
SSI = row('SSI', 30250, 32000, 28500, f'{DRY} Chờ đợt 2: VNINDEX đóng cửa từ 1.760 trở lên.', lv='watch', at='13:20', zone=(30000, 31000))
FPT = row('FPT', 112300, 113400, 104000, 'Cách mức cắt lỗ 8.300 đồng (7,4%).', 500, 118500)
ACB = row('ACB', 24100, 24200, 23500, 'Cách mức cắt lỗ 600 đồng (2,5%).', 1000, 23000)


def group(title, note, rows, btn=False):
    b = '<button type="button" class="btn" aria-expanded="true">Thu gọn</button>' if btn else ''
    return (f'<section class="today-group"><div class="group-head"><div><h2>{title}</h2><span class="muted">{note}</span>{b}</div>'
            f'<span class="muted row-day">Hôm nay</span><span class="muted row-result">Lãi/lỗ</span></div><ul>{"".join(rows)}</ul></section>')


def said(pct, bn, price, stop):
    return f'bán chủ động chiếm {pct}% trong 30 phút giao dịch gần nhất (khớp {bn} tỷ đồng); giá {price}, mức cắt lỗ {stop}.'


def dry(shares, pct, bn, price, floor):
    return f'ba giá mua tốt nhất còn {shares} cổ phiếu, bằng {pct}% ba giá bán tốt nhất ({bn} tỷ đồng); giá {price}, giá sàn {floor}.'


A = [
    ('13:46', 'watch', 'VCB', 'giá 59,200 sát mức cắt lỗ 58,900.'),
    ('13:42', 'watch', 'HPG', said('68.5', '21.3', '27,500', '26,900')),
    ('13:40', 'watch', 'VCB', said('71.2', '8.4', '59,900', '58,900')),
    ('13:38', 'watch', 'MWG', dry('12,300', '8.9', '11.0', '79,500', '78,400')),
    ('13:38', 'action', 'MWG', 'biến động mạnh -5.6% trong ngày, cần tìm nguyên nhân.'),
    ('13:36', 'watch', 'MWG', said('66.0', '14.7', '80,000', '78,000')),
    ('13:20', 'watch', 'SSI', dry('21,500', '10.0', '6.5', '30,250', '29,800')),
    ('10:52', 'watch', 'ACB', said('65.4', '5.2', '24,050', '23,500') + ' · đã qua'),
    ('10:12', 'watch', 'FPT', 'khối ngoại bán ròng 42.5 tỷ đồng từ đầu phiên, bằng 18.3% khối lượng khớp.'),
]
MISS = 'Thiếu số liệu: chưa xét được lực bán 30 phút qua của ACB.'
BOTH = ('Thiếu số liệu: chưa xét được lực bán 30 phút qua của ACB, HPG, VCB và 2 mã khác; '
        'chưa xét được bên mua gần sàn của SSI.')


def alerts(items, is_open=False, miss=MISS):
    o = '<section class="today-alerts" aria-label="Cảnh báo">'
    if items:
        name = 'Ẩn cảnh báo' if is_open else f'Xem {len(items)} cảnh báo hôm nay'
        o += f'<button type="button" class="btn" aria-expanded="{str(is_open).lower()}">{name}</button>'
    else:
        o += '<p class="muted">Chưa có cảnh báo hôm nay.</p>'
    if miss:
        o += f'<p class="muted">{miss}</p>'
    if is_open:
        act = sum(i[1] == 'action' for i in items)
        names = [f'Tất cả ({len(items)})', f'Hành động ({act})', f'Theo dõi ({len(items) - act})', 'Thông tin (0)']
        o += '<div class="buttons" role="group" aria-label="Lọc cảnh báo">' + ''.join(
            f'<button type="button" class="btn" aria-pressed="{str(k == 0).lower()}">{t}</button>' for k, t in enumerate(names)) + '</div><ul>'
        o += ''.join(f'<li><span>{t}</span><span>{chip(lv)}</span><span><a href="#">{s}</a> {m}</span></li>\n' for t, lv, s, m in items) + '</ul>'
    return o + '</section>'


def screen(title, items, groups, is_open=False):
    return f'<div class="today"><div class="today-main"><h1>{title}</h1>{alerts(items, is_open)}{"".join(groups)}</div></div>'


def frame(theme, cls, body):
    return f'<div class="frame {cls}" data-theme="{theme}">{body}</div>'


def fig(title, note, body):
    return f'<section class="case"><h2 class="case-h">{title}</h2><p class="case-p">{note}</p>{body}</section>\n'


def side(*parts):
    return f'<div class="side">{"".join(parts)}</div>'


def urgent(*rows):
    return group('Cần xem bây giờ', 'Xếp theo mức cảnh báo, rồi theo tỷ trọng', rows)


def chart(theme):
    return frame(theme, 'mid', f'''<div class="today"><div><div class="detail-price"><h1>VCB</h1><span class="figure">59.200</span>
<span class="down">−1.700 (−2,79%)</span><span class="muted">giá đang khớp</span><span class="muted">300 cp đang giữ</span></div>
<div class="why">{chip('watch', '13:46')}<p>{NEAR}</p></div>
<h2 class="gap">Cảnh báo hôm nay</h2><ul><li>{chip('watch', '13:46')} {A[0][3]}</li><li>{chip('watch', '13:40')} {A[2][3]}</li></ul></div></div>''')


def small(items, miss):
    return frame('light', 'mid', f'<div class="today"><div>{alerts(items, False, miss)}</div></div>')


T4 = 'Cần xem 4 mã: MWG biến động mạnh, HPG bị bán mạnh gần cắt lỗ, VCB gần cắt lỗ và 1 mã khác'
T2 = 'Cần xem 2 mã: HPG bị bán mạnh gần cắt lỗ, SSI bên mua cạn gần sàn'
hold = group('Chỉ giữ', 'Không có việc theo kế hoạch', [FPT, ACB], True)
full = [urgent(MWG, HPG, VCB, SSI), hold]
term = f'''<pre class="term">  <span class="y">theo dõi</span> <b>MỚI</b> VCB: {A[2][3]}
  <span class="y">theo dõi</span> <b>MỚI</b> SSI: {A[6][3]}
  <span class="d">{MISS}</span></pre>'''
report = '''<div class="report"><h3>Dòng tiền</h3><p>Nguồn: <code>collect</code> 29 mã, websocket 2 mã. Có số liệu cho 31/33 mã.</p><ul>
<li><b>Mua chủ động ròng</b>: TCB +84.2 tỷ (mua 61%); FPT +37.5 tỷ (mua 57%); MBB +12.9 tỷ (mua 54%)</li>
<li><b>Bán chủ động ròng</b>: MWG -96.4 tỷ (mua 34%); HPG -58.1 tỷ (mua 41%); VCB -22.6 tỷ (mua 43%)</li>
<li><b>Khối ngoại mua ròng</b>: TCB +31.8 tỷ; ACB +9.4 tỷ; GAS +4.0 tỷ</li>
<li><b>Khối ngoại bán ròng</b>: FPT -142.5 tỷ; HPG -61.3 tỷ; SSI -18.7 tỷ</li></ul></div>
<p class="case-p">Khi không có nguồn nào:</p><div class="report"><h3>Dòng tiền</h3><p>Không có số liệu dòng tiền của ngày 2026-11-06. Chạy <code>tradingagents collect</code> để có.</p></div>
<p class="case-p">Khi chạy trước 15:00:</p><div class="report"><h3>Dòng tiền</h3><p>Phiên chưa đóng cửa nên chưa có số liệu dòng tiền cả ngày.</p></div>'''
OWN = '''
/* The mockup's own frame, not part of the product */
body { margin: 0; padding: 24px 16px 48px; background: var(--panel-2); color: var(--text); }
.page-h { margin: 0 0 4px; font-size: var(--fs-5); }
.case { margin-top: 32px; }
.case-h { margin: 0; font-size: var(--fs-4); }
.case-p { margin: 4px 0 12px; max-width: 78ch; font-size: var(--fs-3); }
.frame { padding: 22px 16px; background: var(--bg); color: var(--text); border: 1px solid var(--line-strong); }
.desk { max-width: 1040px; }
.mid { flex: 1 1 380px; max-width: 620px; }
.phone { width: 360px; max-width: 100%; }
.phone .today h1 { font-size: 25px; }
.phone .today .btn { min-height: 44px; }
.side { display: flex; flex-wrap: wrap; align-items: flex-start; gap: 20px; }
.side > * { min-width: 0; }
.today h2.gap { margin-top: 24px; }
.term { max-width: 1040px; margin: 0; padding: 16px; background: #15181b; color: #e9ebed; font-size: 13px; white-space: pre-wrap; overflow-wrap: anywhere; }
.term .y { color: #e8d05a; } .term .d { color: #9da6af; }
.report { max-width: 760px; margin-bottom: 16px; padding: 12px 20px; background: var(--panel); font-size: var(--fs-3); line-height: 1.5; }
.report h3 { margin: 0 0 4px; } .report p { margin: 4px 0; } .report ul { margin: 4px 0; padding-left: 20px; }
'''
html = f'''<!doctype html>
<html lang="vi" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>t420: dòng tiền trên màn Hôm nay (mockup)</title>
<style>
/* Copied from ui/src/styles.css */
{base}{tokens}* {{ box-sizing: border-box; }}
.muted {{ color: var(--muted); font-size: 12px; }}
.up {{ color: var(--up); }} .down {{ color: var(--down); }} .flat {{ color: var(--muted); }}
{today}{cont}.detail-price {{ display: flex; flex-wrap: wrap; align-items: baseline; gap: var(--sp-1) var(--sp-4); }}
{OWN}</style>
</head>
<body>
<h1 class="page-h">t420: dòng tiền trên màn Hôm nay</h1>
<p class="case-p">Số liệu minh họa. Cột tài khoản bên phải và thanh điều hướng không đổi nên không vẽ lại.</p>
{fig('1. Trong phiên, danh sách cảnh báo đang đóng', 'MWG: biến động mạnh đứng đầu, thêm hai câu dòng tiền. HPG: chỉ có lực bán. VCB: gần cắt lỗ đứng đầu, thêm câu lực bán. SSI: mã chờ đợt, bên mua cạn. FPT bị khối ngoại bán ròng lớn nhưng vẫn ở nhóm thường. Dòng thiếu số liệu nằm dưới nút.', frame('light', 'desk', screen(T4, A, full)))}
{fig('2. Danh sách mở, giao diện tối', 'Con số đầy đủ nằm ở đây. Cả ba loại mới đều thuộc bộ lọc Theo dõi.', frame('dark', 'desk', screen(T4, A, full, True)))}
{fig('3. Điện thoại 360 px', 'Khung sáng: hai mã chỉ có cảnh báo dòng tiền. Khung tối: hàng dài nhất và danh sách mở.', side(frame('light', 'phone', screen(T2, [A[1], A[6], A[8]], [urgent(HPG, SSI), hold])), frame('dark', 'phone', screen(T4, A, [urgent(MWG, HPG, VCB, SSI)], True))))}
{fig('4. Màn biểu đồ của một mã', 'Cùng câu và nhãn như trên hàng; danh sách bên cạnh có con số.', side(chart('light'), chart('dark')))}
{fig('5. Dòng thiếu số liệu', 'Lần lượt: thiếu cả hai loại; chưa có cảnh báo nhưng thiếu số liệu; không thiếu gì.', side(small(A, BOTH), small([], 'Thiếu số liệu: chưa xét được bên mua gần sàn của SSI.'), small(A, '')))}
{fig('6. Terminal', 'Telegram dùng cùng câu chữ, không có màu.', term)}
{fig('7. Mục Dòng tiền trong bản tin tối', 'Mục thứ hai của phần I. Phiên hôm nay.', report)}
</body>
</html>
'''
Path('docs/office/t420/design/mockup.html').write_text(html)


def lum(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in c]
    return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]


for a, b in (('#566069', '#f5f6f7'), ('#9da6af', '#15181b')):
    x, y = sorted((lum(a), lum(b)))
    print('contrast', round((y + .05) / (x + .05), 2))
print(len(html), re.findall(r'(?:src|href)="(?!#")[^"]*"|url\(|@import|https?:', html), html.count('<section'), html.count('</section>'))
