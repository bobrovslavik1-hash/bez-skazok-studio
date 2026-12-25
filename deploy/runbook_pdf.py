"""RUNBOOK.md → docs/Восстановление_студии.pdf (25.12, задача 85).

Инструкция нужна, когда GitHub и Студия недоступны, поэтому PDF лежит в каждой копии кода и по субботам приходит в чат Марио вместе с кодом.
Поправил RUNBOOK.md — пересобери: pip install markdown-it-py playwright && python3 deploy/runbook_pdf.py   (CHROME=/usr/bin/google-chrome, если браузер свой).
Устаревший PDF не пройдёт тест: отпечаток RUNBOOK.md записан в последней строке файла docs/Восстановление_студии.sha (ci/runbook_pdf_check.py)."""
import hashlib
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
SRC, PDF, SHA = (os.path.join(ROOT, *p) for p in (('RUNBOOK.md',), ('docs', 'Восстановление_студии.pdf'), ('docs', 'Восстановление_студии.sha')))
CSS = """
@page { size: 148mm 210mm; margin: 12mm 12mm 13mm }
* { box-sizing: border-box }
body { font: 400 10.6pt/1.46 Onest, 'Noto Sans', sans-serif; color: #17191d; margin: 0; -webkit-print-color-adjust: exact }
h1 { font-size: 20pt; line-height: 1.15; margin: 0 0 2.4mm; letter-spacing: -.01em }
.sub { color: #5b616b; margin: 0 0 5mm }
h2 { font-size: 15pt; line-height: 1.2; margin: 0 0 3mm; padding-top: 1mm; break-after: avoid; letter-spacing: -.005em }
h2.new { break-before: page }
h3 { font-size: 12pt; margin: 5mm 0 1.5mm; break-after: avoid }
p { margin: 0 0 2.6mm; orphans: 3; widows: 3 } ul, ol { margin: 0 0 3mm; padding-left: 5.5mm } li { margin: 0 0 1.5mm } li p { margin: 0 0 1.2mm }
a { color: #0b57d0; text-decoration: none; overflow-wrap: anywhere }
code { font: 500 9.2pt/1.4 Mono, 'DejaVu Sans Mono', monospace; background: #eef0f3; border-radius: 1mm; padding: .2mm 1mm; overflow-wrap: anywhere; font-variant-ligatures: none; font-feature-settings: 'liga' 0, 'calt' 0 }
pre { background: #17191d; color: #f4f5f7; border-radius: 2mm; padding: 3mm 3.4mm; margin: 1.5mm 0 3mm; white-space: pre-wrap; overflow-wrap: anywhere; break-inside: avoid }
pre code { background: none; color: inherit; padding: 0; font-size: 7.5pt }
table { border-collapse: collapse; width: 100%; margin: 0 0 4mm; font-size: 9.6pt } th { text-align: left; color: #5b616b; font-weight: 600 }
th, td { border-bottom: .25mm solid #d9dde3; padding: 1.25mm 2mm 1.25mm 0; vertical-align: top } tr { break-inside: avoid }
table.find td:last-child, table.find th:last-child { text-align: right; padding-right: 0; font-weight: 700; white-space: nowrap }
hr { display: none }
"""


def html(md: str) -> str:
    from markdown_it import MarkdownIt      # разбирает так же, как GitHub
    out = MarkdownIt('commonmark').enable('table').render(re.sub(r'^# .*\n', '', md, count=1))
    slug = lambda t: re.sub(r'[^\w-]', '', re.sub(r'<[^>]+>', '', t).lower().replace(' ', '-'))      # noqa: E731
    n = {'i': 0}

    def h2(m):
        n['i'] += 1
        return f'<h2 id="{slug(m.group(1))}"{" class=new" if n["i"] == 2 else ""}>{m.group(1)}</h2>'
    out = re.sub(r'<h2>(.*?)</h2>', h2, out).replace('<table>', '<table class="find">', 1)
    fonts = os.path.abspath(os.path.join(ROOT, 'studio', 'web', 'fonts'))
    face = ''.join("@font-face { font-family: %s; src: url('file://%s/%s'); font-weight: 100 900; unicode-range: %s }" % (fam, fonts, f, rng) for fam, f, rng in (
        ('Onest', 'onest-cyrillic-wght-normal.woff2', 'U+0301, U+0400-045F, U+0490-0491, U+04B0-04B1, U+2116'), ('Onest', 'onest-latin-wght-normal.woff2', 'U+0000-00FF, U+2000-206F, U+20AC, U+2190-2193, U+2212'),
        ('Mono', 'jetbrains-mono-cyrillic-wght-normal.woff2', 'U+0301, U+0400-045F, U+0490-0491, U+2116'), ('Mono', 'jetbrains-mono-latin-wght-normal.woff2', 'U+0000-00FF, U+2000-206F')))
    return f'<!doctype html><meta charset="utf-8"><title>Студия: что делать при аварии</title><style>{face}{CSS}</style><h1>Студия: что делать при аварии</h1>{out}'


def fingerprint() -> str:
    return hashlib.sha256(open(SRC, 'rb').read()).hexdigest()


def main():
    from playwright.sync_api import sync_playwright
    page_html = html(open(SRC, encoding='utf-8').read())
    tmp = PDF + '.html'
    open(tmp, 'w', encoding='utf-8').write(page_html)
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch()
            pg = b.new_page()
            pg.goto('file://' + os.path.abspath(tmp))
            pg.evaluate('() => document.fonts.ready')
            pg.pdf(path=PDF, prefer_css_page_size=True, print_background=True, display_header_footer=True, header_template='<span></span>',
                   footer_template='<div style="font:8px sans-serif;color:#5b616b;width:100%;padding:0 12mm;display:flex;justify-content:space-between"><span>Студия «Без сказок» · восстановление</span><span class="pageNumber"></span></div>')
            b.close()
    finally:
        os.remove(tmp)
    open(SHA, 'w', encoding='utf-8').write(fingerprint() + '\n')
    print('готово:', os.path.relpath(PDF, ROOT), os.path.getsize(PDF) // 1024, 'КБ')


if __name__ == '__main__':
    sys.exit(main())
