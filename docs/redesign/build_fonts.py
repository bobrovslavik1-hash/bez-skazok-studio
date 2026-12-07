import shutil, pathlib
NM = pathlib.Path('deps/node_modules'); OUT = pathlib.Path('site/fonts')
CYR = "U+0301,U+0400-045F,U+0490-0491,U+04B0-04B1,U+2116"
LAT = "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD"
css = []
def face(family, pkg, stem, axis, style='normal', weight='100 900'):
    for sub, rng in (('cyrillic', CYR), ('latin', LAT)):
        f = NM / pkg / 'files' / f'{stem}-{sub}-{axis}-{style}.woff2'
        shutil.copy(f, OUT / f.name)
        css.append(f"@font-face{{font-family:'{family}';font-style:{style};font-weight:{weight};font-display:block;src:url(fonts/{f.name}) format('woff2');unicode-range:{rng}}}")
face('Onest', '@fontsource-variable/onest', 'onest', 'wght')
face('Literata', '@fontsource-variable/literata', 'literata', 'wght')
face('Literata', '@fontsource-variable/literata', 'literata', 'wght', 'italic')
face('JetBrains Mono', '@fontsource-variable/jetbrains-mono', 'jetbrains-mono', 'wght')
face('Inter', '@fontsource-variable/inter', 'inter', 'wght')
face('Source Serif 4', '@fontsource-variable/source-serif-4', 'source-serif-4', 'wght')
face('Source Serif 4', '@fontsource-variable/source-serif-4', 'source-serif-4', 'wght', 'italic')
face('Martian Mono', '@fontsource-variable/martian-mono', 'martian-mono', 'wght')
face('Golos Text', '@fontsource-variable/golos-text', 'golos-text', 'wght')
face('Unbounded', '@fontsource-variable/unbounded', 'unbounded', 'wght')
for w in ('400', '700'):
    for st in ('normal', 'italic'):
        face('PT Serif', '@fontsource/pt-serif', 'pt-serif', w, st, w)
for w in ('400', '500'):
    face('IBM Plex Mono', '@fontsource/ibm-plex-mono', 'ibm-plex-mono', w, 'normal', w)
shutil.copy('/home/claude/bez-skazok-studio/studio/web/fonts/dseg7-classic-bold.woff2', OUT / 'dseg7-classic-bold.woff2')
css.append("@font-face{font-family:'DSEG7';font-weight:700;font-display:block;src:url(fonts/dseg7-classic-bold.woff2) format('woff2')}")
pathlib.Path('site/fonts.css').write_text('\n'.join(css))
print(len(css), 'faces')
