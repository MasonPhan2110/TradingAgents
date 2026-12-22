import re
from pathlib import Path

here = Path(__file__).parent
css = (here / "../../../../ui/src/styles.css").resolve().read_text()


def theme(n):
    return re.search(r'\[data-theme="' + n + r'"\] \{(.*?)\n\}', css, re.S).group(1)


B = {"store": "Đã lưu mã hóa", "env": "Biến môi trường", "dotenv": ".env", "none": "Chưa đặt"}
UI = "<code>tradingagents ui</code>"
HINT = {
    "dotenv": f"Chỉ đọc. Muốn sửa ở đây, hãy xóa dòng của cài đặt này khỏi file .env rồi khởi động lại {UI}.",
    "env": f"Chỉ đọc. Muốn sửa ở đây, hãy xóa biến môi trường này rồi khởi động lại {UI}.",
}
RESTART = f'<div class="banner">Khởi động lại {UI} để thay đổi có hiệu lực.</div>'


def ok(t):
    return f'<div class="settings-ok">{t}</div>'


def row(name, desc, src, value="", secret=True, typed=None, status="", error="", busy=False, focus=False):
    prefix = "Giá trị (đã che):" if secret else "Giá trị:"
    v = "" if src == "none" else (f'<div><span class="muted">{prefix}</span> '
                                  f'<span class="settings-value">{value}</span></div>')
    if src in HINT:
        side = v + f'<div class="muted">{HINT[src]}</div>'
    else:
        cur = "" if secret else value
        t = cur if typed is None else typed
        ph = "Nhập giá trị mới để thay" if secret and src == "store" else "Nhập giá trị"
        dis = " disabled" if busy else ""
        sd = " disabled" if busy or not t.strip() or (not secret and t == cur) else ""
        label = ("Giá trị mới cho " if secret else "Giá trị của ") + name
        x = (f'<button type="button" class="settings-delete" aria-label="Xóa {name}"{dis}>Xóa</button>'
             if src == "store" else "")
        cls = ' class="focus"' if focus else ""
        kind = "password" if secret else "text"
        side = v + (f'<div class="settings-form"><input{cls} type="{kind}" autocomplete="off" aria-label="{label}" '
                    f'placeholder="{ph}" value="{t}"{dis}>'
                    f'<button type="button" aria-label="Lưu {name}"{sd}>Lưu</button>{x}</div>')
    err = f'<div class="banner bad" role="alert">{error}</div>' if error else ""
    return (f'<li class="settings-row"><div><div>{desc}</div><div class="settings-id"><code>{name}</code>'
            f'<span class="source-badge {src}">{B[src]}</span></div></div><div class="settings-side">{side}</div>'
            f'<div class="settings-msg"><div role="status">{status}</div>{err}</div></li>\n')


def group(t, *rows):
    return f'<section class="panel settings-group"><h2>{t}</h2><ul class="settings-list">\n{"".join(rows)}</ul></section>\n'


HEAD = ('<h1 class="office-title">Cài đặt</h1><div class="banner">Giá trị lưu ở đây được mã hóa trên máy này. '
        'Khóa bí mật không bao giờ được gửi đầy đủ về trình duyệt, chỉ hiện dạng che.</div>\n')


def screen(b):
    return f'<div class="settings-screen">{HEAD}{b}</div>'


OPENAI = ("OPENAI_API_KEY", "Khóa API OpenAI.")
R = ("TRADINGAGENTS_MAX_DEBATE_ROUNDS", "Số vòng tranh luận tối đa.")
H = ("TRADINGAGENTS_UI_ALLOWED_HOSTS", "Các tên miền được phép vào giao diện web, cách nhau bằng dấu phẩy.")
main = screen(
    group("Nhà cung cấp LLM",
          row(*OPENAI, "store", "••••f3Qa"),
          row("ANTHROPIC_API_KEY", "Khóa API Anthropic (Claude).", "dotenv", "••••9kLm"),
          row("GOOGLE_API_KEY", "Khóa API Google (Gemini).", "env", "••••x7Tz"),
          row("DEEPSEEK_API_KEY", "Khóa API DeepSeek.", "none"),
          row("AWS_DEFAULT_REGION", "Vùng AWS cho Bedrock, ví dụ us-west-2.", "none", secret=False))
    + group("Mô hình",
            row("TRADINGAGENTS_OUTPUT_LANGUAGE", "Ngôn ngữ của báo cáo.", "store", "Vietnamese", secret=False),
            row(*R, "dotenv", "2", secret=False)))
NAV = [("TỔNG QUAN", ["Văn phòng AI", "Dashboard"]), ("GIAO DỊCH", ["Điều khiển", "Backtest", "Tài khoản"]),
       ("HỆ THỐNG", ["Cài đặt"])]
side = "".join(
    f'<div class="nav-group label">{g}</div>'
    + "".join(f'<div class="nav-item{" on" if i == "Cài đặt" else ""}">{i}</div>' for i in items)
    for g, items in NAV)
desk = (f'<div class="shell"><div class="sidebar"><div class="brand">TradingAgents</div>{side}</div>'
        f'<div class="content">{main}</div></div>')


def card(t, b):
    return f'<div class="card"><h3>{t}</h3>{b}</div>\n'


def one(r):
    return f'<div class="panel"><ul class="settings-list">{r}</ul></div>'


BUSY = '<div class="muted">%s</div>'
SAVED = ok("Đã lưu giá trị mới.")
long = "llm." + "may-chu-noi-bo-rat-dai." * 6 + "example.com/v1"
states = [
    ("Đang gõ khóa mới (ô đang có tiêu điểm)", row(*OPENAI, "store", "••••f3Qa", typed="x" * 16, focus=True)),
    ("Đang lưu: ô đã trống ngay khi gửi", row(*OPENAI, "store", "••••f3Qa", busy=True, status=BUSY % "Đang lưu…")),
    ("Đã lưu", row(*OPENAI, "store", "••••Zp81", status=SAVED)),
    ("Đang xóa", row(*OPENAI, "store", "••••f3Qa", busy=True, status=BUSY % "Đang xóa…")),
    ("Đã xóa", row(*OPENAI, "none", status=ok("Đã xóa giá trị đã lưu."))),
    ("Đã lưu, cần khởi động lại", row(*H, "store", "trade.example.com", secret=False, status=SAVED + RESTART)),
    ("400: giá trị không bí mật giữ chữ đã gõ", row(*R, "store", "2", secret=False, typed="hai",
        error="TRADINGAGENTS_MAX_DEBATE_ROUNDS: giá trị không hợp lệ, cần một số nguyên.")),
    ("403: mở qua tên miền công khai", row(*OPENAI, "store", "••••f3Qa",
        error="Chỉ có thể thay đổi cài đặt từ chính máy chạy dịch vụ (127.0.0.1 / localhost).")),
    ("409: vừa được đặt trong .env", row(*OPENAI, "none",
        error="OPENAI_API_KEY đang được đặt trong .env hoặc biến môi trường; hãy xóa nó khỏi .env "
              "(hoặc môi trường) trước rồi mới đổi ở đây.")),
    ("Mất kết nối", row(*OPENAI, "store", "••••f3Qa",
        error="Không gửi được yêu cầu. Kiểm tra tradingagents ui còn chạy không.")),
    ("Giá trị rất dài", row("TRADINGAGENTS_LLM_BACKEND_URL", "Địa chỉ API của nhà cung cấp LLM.", "store", long,
        secret=False)),
]
pages = (
    card("Đang tải", screen('<p class="muted">Đang tải…</p>'))
    + card("Không tải được", screen('<div class="banner bad">Không đọc được cài đặt: /api/settings: 500</div>'
                                    '<div><button type="button">Thử lại</button></div>'))
    + card("Không có cài đặt", screen('<p class="muted">Không có cài đặt nào.</p>')))
narrow = screen(group(
    "Truy cập web",
    row(*H, "store", "trade.example.com", secret=False, status=SAVED + RESTART),
    row("TRADINGAGENTS_CF_ACCESS_AUD", "Mã AUD của ứng dụng Cloudflare Access.", "none"),
    row("TRADINGAGENTS_CF_ACCESS_TEAM", "Tên team Cloudflare Zero Trust.", "dotenv", "my-team", secret=False)))

STYLE = """
:root { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; font-size: 14px; }
[data-theme="dark"] {@DARK@
}
[data-theme="light"] {@LIGHT@
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text); }
/* existing product rules */
.shell { display: grid; grid-template-columns: 220px minmax(0, 1fr); border: 1px solid var(--line); }
.sidebar { padding-bottom: 16px; background: var(--panel); border-right: 1px solid var(--line); }
.brand { padding: 14px 16px; font-size: 16px; font-weight: 700; }
.label { font-size: 11px; text-transform: uppercase; letter-spacing: .04em; color: var(--muted); }
.nav-group { padding: 14px 16px 4px; }
.nav-item { display: flex; align-items: center; height: 36px; margin: 0 8px; padding: 0 16px 0 13px; border-left: 3px solid transparent; border-radius: 6px; }
.nav-item.on { background: var(--accent-bg); color: var(--accent); font-weight: 600; border-left-color: var(--accent); }
.content { min-width: 0; padding: 16px; }
.panel { background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 10px 12px; }
.muted { color: var(--muted); font-size: 12px; }
.banner { padding: 8px 12px; border-radius: 6px; margin-bottom: 8px; background: var(--warn-bg); overflow-wrap: anywhere; }
.banner.bad { background: var(--bad-bg); }
.office-title { margin: 0; font-size: 18px; font-weight: 600; }
/* new: Settings (t330) */
.settings-screen { display: flex; flex-direction: column; gap: 12px; max-width: 900px; }
.settings-screen > .banner { margin-bottom: 0; }
.settings-screen > p { margin: 0; }
.settings-group h2 { margin: 0 0 4px; font-size: 15px; font-weight: 600; }
.settings-list { list-style: none; margin: 0; padding: 0; }
.settings-row { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); column-gap: 16px; padding: 10px 0;
  border-bottom: 1px solid var(--line); overflow-wrap: anywhere; }
.settings-row:last-child { border-bottom: 0; }
.settings-id { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; margin-top: 4px; }
.settings-id code { min-width: 0; color: var(--muted); font-size: 12px; }
.source-badge { padding: 1px 6px; border: 1px solid; border-radius: 8px; font-size: 11px; white-space: nowrap; color: var(--muted); }
.source-badge.store { color: var(--up); }
.source-badge.env, .source-badge.dotenv { color: var(--warn); background: var(--warn-bg); }
.settings-side { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
.settings-value { font-family: ui-monospace, monospace; font-size: 13px; }
.settings-form { display: flex; gap: 8px; }
.settings-form input { flex: 1; min-width: 0; padding: 6px 10px; border: 1px solid var(--line); border-radius: 6px;
  background: var(--bg); color: var(--text); font-size: 13px; }
.settings-form input::placeholder { color: var(--muted); opacity: 1; }
.settings-screen button, .settings-form button, .bar button { padding: 6px 14px; border: 1px solid var(--line); border-radius: 6px;
  background: var(--panel); color: var(--text); font-size: 13px; cursor: pointer; }
.settings-form .settings-delete { color: var(--down); }
.settings-form :disabled { opacity: .5; cursor: not-allowed; }
.settings-form :focus-visible, .settings-screen button:focus-visible, .settings-form .focus { outline: 2px solid var(--accent); outline-offset: 2px; }
.settings-msg { grid-column: 1 / -1; font-size: 13px; }
.settings-msg [role="status"] > *, .settings-msg .banner { margin: 8px 0 0; }
.settings-ok { color: var(--up); }
/* the product does this below 600px */
.narrow .settings-row { grid-template-columns: minmax(0, 1fr); row-gap: 8px; }
.narrow .settings-msg { margin-top: -8px; }
.narrow .settings-form { flex-wrap: wrap; }
.narrow .settings-form input { flex: 1 0 100%; }
/* mock-up frame only */
.sheet { padding: 24px; max-width: 1240px; margin: 0 auto; }
.sheet > h2 { margin: 32px 0 12px; font-size: 16px; }
.cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 540px), 1fr)); gap: 16px; }
.card { min-width: 0; }
.card h3 { margin: 0 0 6px; font-size: 12px; font-weight: 600; color: var(--muted); }
.pages .card > div { border: 1px solid var(--line); border-radius: 8px; padding: 12px; }
.phone { width: 360px; max-width: 100%; border: 1px solid var(--line); border-radius: 8px; padding: 12px 10px; }
.bar { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
@media (max-width: 760px) { .shell { grid-template-columns: minmax(0, 1fr); } .sidebar { display: none; } }
""".replace("@DARK@", theme("dark")).replace("@LIGHT@", theme("light"))

html = f"""<!doctype html>
<html lang="vi" data-theme="dark">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>t330: Cài đặt</title>
<style>{STYLE}</style></head>
<body><div class="sheet">
<div class="bar"><strong>t330 · Cài đặt (#/settings) · bản thiết kế, giá trị minh họa</strong>
<button type="button" onclick="const r=document.documentElement;r.dataset.theme=r.dataset.theme==='dark'?'light':'dark'">Đổi sáng / tối</button></div>
<h2>1. Trang chính</h2>{desk}
<h2>2. Trạng thái của một dòng</h2><div class="cards">{"".join(card(t, one(r)) for t, r in states)}</div>
<h2>3. Trạng thái của cả trang</h2><div class="cards pages">{pages}</div>
<h2>4. Cửa sổ hẹp (dưới 600px)</h2><div class="phone narrow">{narrow}</div>
</div></body></html>
"""
(here / "mockup.html").write_text(html)
(here / "light_tmp.html").write_text(html.replace('data-theme="dark">', 'data-theme="light">', 1))
