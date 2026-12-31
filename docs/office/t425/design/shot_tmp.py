from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).parent
with sync_playwright() as p:
    try:
        b = p.chromium.launch()
    except Exception as e:
        print('bundled failed', str(e)[:200])
        b = p.chromium.launch(channel='chrome')
    page = b.new_page(viewport={'width': 1320, 'height': 900})
    page.goto((HERE / 'mockup.html').as_uri())
    print(page.evaluate("""() => [...document.querySelectorAll('.frame')].map((f, i) => [i, f.scrollWidth - f.clientWidth])
      .filter((x) => x[1] > 0)"""), page.evaluate('document.documentElement.scrollWidth'))
    h = page.evaluate('document.documentElement.scrollHeight')
    page.add_style_tag(content='.bar{position:static!important}')
    page.screenshot(path=str(HERE / 'full_tmp.png'), full_page=True)
    for i in range(0, h, 1500):
        page.screenshot(path=str(HERE / f'part{i // 1500}_tmp.png'), full_page=True,
                        clip={'x': 0, 'y': i, 'width': 1320, 'height': min(1500, h - i)})
    print(h)
    b.close()
