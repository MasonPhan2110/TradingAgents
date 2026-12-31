import re
from html.parser import HTMLParser
from pathlib import Path

text = Path('docs/office/t420/design/mockup.html').read_text()
stack, bad = [], []


class P(HTMLParser):
    def handle_starttag(self, tag, attrs):
        if tag not in ('meta', 'br'):
            stack.append(tag)

    def handle_endtag(self, tag):
        if not stack or stack.pop() != tag:
            bad.append((tag, self.getpos()))


P().feed(text)
css = text[text.index('<style>') + 7:text.index('</style>')]
print('open', stack, 'bad', bad[:3], 'braces', css.count('{'), css.count('}'))
used = {c for m in re.findall(r'class="([^"]*)"', text) for c in m.split()}
print('classes without a rule', sorted(c for c in used if not re.search(r'\.' + re.escape(c) + r'\b', css)))
print('vars undefined', sorted(set(re.findall(r'var\((--[\w-]+)', css)) - set(re.findall(r'(--[\w-]+):', text))))
print('leftover', re.findall(r'\{[a-z_]+\(|None|undefined', text)[:5])
body = re.sub(r'<[^>]+>', ' ', text[text.index('<body>'):])
print(re.sub(r'\s+', ' ', body)[:2600])
