def lum(h):
    v = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    v = [c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in v]
    return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]


def r(a, b):
    x, y = sorted((lum(a), lum(b)), reverse=True)
    return round((x + .05) / (y + .05), 2)


INK = {
    'dark': dict(text='#e9ebed', text2='#b4bbc2', muted='#9da6af', up='#4cc38a', down='#ff7587', warn='#ff9f47', accent='#8fb3ff'),
    'light': dict(text='#15181b', text2='#465058', muted='#566069', up='#0b7547', down='#c01f3d', warn='#a34700', accent='#2354c4'),
}
PAPER = {
    'dark': dict(accentbg='#2a3a5c', new1='#4a3820', new2='#453218', new3='#4b3414', upbg='#1f5c40', downbg='#7d2a3b', bg='#15181b', panel='#1c2024', warnbg='#33271b'),
    'light': dict(accentbg='#d3dffb', new1='#ffdcb5', new2='#ffe0ba', new3='#ffdfb0', upbg='#a9e3c4', downbg='#ffb9c5', bg='#f5f6f7', panel='#ffffff', warnbg='#ffecd8'),
}
for t in INK:
    for p, h in PAPER[t].items():
        print(t, p, {k: r(v, h) for k, v in INK[t].items()})
    print({(a, b): r(PAPER[t][a], PAPER[t][b]) for a in ('upbg', 'downbg') for b in ('panel', 'warnbg', 'new1', 'accentbg')})
