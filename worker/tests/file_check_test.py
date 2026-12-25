# Проверка «проверки файла» (worker/app.py: file_check) на искусственных роликах, без сервера:
#   python3 worker/tests/file_check_test.py
# Берёт из app.py только нужные функции (сам сервер монтажа не запускается), собирает 4 ролика FFmpeg и сверяет вывод.
import ast, json, os, re, subprocess, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, '..', 'app.py'), encoding='utf-8').read()
tree = ast.parse(src)
want = {'sh', '_sh', 'probe', '_mmss', '_spans', 'file_check', 'shorts_check', 'oom_kills', 'mem_info', '_cg'}
code = '\n\n'.join(ast.get_source_segment(src, n) for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in want)
ns = {'re': re, 'json': json, 'os': os, 'subprocess': subprocess, 'time': time}
exec(code, ns)
fc = ns['file_check']
tmp = tempfile.mkdtemp()


def make(name, v, a, t=40):
    p = os.path.join(tmp, name + '.mp4')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', v, '-f', 'lavfi', '-i', a, '-t', str(t), '-shortest',
                    '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', p], check=True)
    return p


moving = 'testsrc2=size=640x360:rate=30'
voice = "sine=f=220:sample_rate=48000,volume=2.5"   # громкость около −14 LUFS
ok = make('ok', moving, voice)
black = make('black', moving + ",drawbox=c=black:t=fill:enable='between(t,10,22)'", voice)
silent = make('silent', moving, "sine=f=220:sample_rate=48000,volume=2.5,volume=enable='between(t,5,11)':volume=0")
mute = make('mute', moving, 'anullsrc=r=48000:cl=mono')
frozen = make('frozen', moving + ",trim=end_frame=1,loop=loop=-1:size=1,setpts=N/30/TB", voice)
res = {}
for n, p in [('ok', ok), ('black', black), ('silent', silent), ('mute', mute), ('frozen', frozen)]:
    t0 = time.time()
    res[n] = r = fc(p, 40.0)
    print(n, '%.1f с' % (time.time() - t0), json.dumps(r, ensure_ascii=False))
r = fc(ok, 60.0)
print('длина', json.dumps(r['stop'], ensure_ascii=False))
fails = []
if res['ok']['stop'] or res['ok']['warn']: fails.append('чистый ролик получил замечания')
if not (res['frozen']['stop'] or res['frozen']['warn']): fails.append('стоп-кадр 39 с — нет замечаний')
if not any('чёрный' in x for x in res['black']['stop']): fails.append('12 с черноты — нет стопа')
if not any('тишина' in x for x in res['silent']['warn']): fails.append('6 с тишины — нет «проверь»')
if not any('звука почти нет' in x for x in res['mute']['stop']): fails.append('ролик без звука — нет стопа')
if not any('длина' in x for x in r['stop']): fails.append('другая длина — нет стопа')
print('ОК' if not fails else 'ОШИБКИ: ' + '; '.join(fails))
sys.exit(1 if fails else 0)
