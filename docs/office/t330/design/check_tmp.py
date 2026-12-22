import re
from html.parser import HTMLParser
from pathlib import Path

s = (Path(__file__).parent / "mockup.html").read_text()
VOID = {"meta", "input"}


class P(HTMLParser):
    stack, bad = [], []

    def handle_starttag(self, t, a):
        if t not in VOID and t != "!doctype":
            self.stack.append(t)

    def handle_endtag(self, t):
        if not self.stack or self.stack.pop() != t:
            self.bad.append((t, self.getpos()))


p = P()
p.feed(s)
print("unbalanced", p.bad, p.stack)
print("external", re.findall(r"https?://|src=|<link|@import|url\(", s))
used = {c for m in re.findall(r'class="([^"]+)"', s) for c in m.split()}
style = s.split("<style>")[1].split("</style>")[0]
print("no rule", {c for c in used if "." + c not in style})
print("vars", set(re.findall(r"var\((--[\w-]+)\)", style)) - set(re.findall(r"(--[\w-]+):", style)))
print("braces", style.count("{"), style.count("}"), "rows", s.count('class="settings-row"'))


def lum(h):
    v = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    v = [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in v]
    return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]


for name in ("dark", "light"):
    t = dict(re.findall(r"(--[\w-]+): (#\w{6})", style.split(f'[data-theme="{name}"]')[1].split("}")[0]))
    for f, b in (("--up", "--panel"), ("--warn", "--warn-bg"), ("--muted", "--panel"), ("--muted", "--bg"),
                 ("--text", "--bad-bg"), ("--down", "--bad-bg"), ("--down", "--panel"), ("--text", "--warn-bg")):
        x, y = sorted((lum(t[f]), lum(t[b])), reverse=True)
        print(name, f, b, round((x + .05) / (y + .05), 2))
