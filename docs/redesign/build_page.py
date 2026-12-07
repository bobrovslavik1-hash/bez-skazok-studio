import re, pathlib
A = pathlib.Path('deps/node_modules/@phosphor-icons/core/assets')
def icon(m):
    w, n = m.group(1), m.group(2)
    f = A / w / (f'{n}.svg' if w == 'regular' else f'{n}-{w}.svg')
    svg = f.read_text().strip()
    return svg.replace('<svg ', '<svg class="ic" aria-hidden="true" ', 1)
html = re.sub(r'\{\{i:([a-z]+):([a-z0-9-]+)\}\}', icon, pathlib.Path('template.html').read_text())
pathlib.Path('site/index.html').write_text(html)
print('ok', len(html))
