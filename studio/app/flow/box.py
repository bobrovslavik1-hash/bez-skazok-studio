"""Коробка для кода процессов: Node рядом со Студией (box.js). Одна на запуск процесса — кончился запуск, кончилась и коробка.

Ключей и адресов базы в её окружении нет: только PATH и часовой пояс. Зависший код узла останавливаем сами (limit секунд).
Node нет в образе — процессы с кодом не пойдут, Студия работает как раньше (node_ok → «нельзя перевести»)."""
import json
import os
import shutil
import subprocess
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
NODE = os.environ.get('FLOW_NODE') or 'node'
HEAP_MB = int(os.environ.get('FLOW_NODE_MB') or 320)
LIMIT_S = 120


class BoxError(Exception):
    """Ошибка кода узла или выражения: message — как у n8n, description — подсказка по-русски, line — строка кода узла."""

    def __init__(self, err: dict):
        super().__init__(str(err.get('message') or 'ошибка кода узла'))
        self.name = str(err.get('name') or 'Error')
        self.description = str(err.get('description') or '')
        self.line = err.get('line')


def node_ok() -> str:
    """Версия Node ('v24.…') или пустая строка, если его нет."""
    exe = shutil.which(NODE)
    if not exe:
        return ''
    try:
        return subprocess.run([exe, '--version'], capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ''


class Box:
    def __init__(self):
        env = {'PATH': os.environ.get('PATH', '/usr/local/bin:/usr/bin:/bin'), 'TZ': 'Europe/Sofia', 'LANG': 'C.UTF-8'}
        self.p = subprocess.Popen([NODE, f'--max-old-space-size={HEAP_MB}', os.path.join(HERE, 'box.js')], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, cwd='/')
        self.lock = threading.Lock()
        self.logs: list = []

    def call(self, op: str, limit: float = LIMIT_S, **kw):
        line = json.dumps(dict(kw, op=op), ensure_ascii=False).encode() + b'\n'
        with self.lock:
            late = threading.Event()

            def stop():
                late.set()
                self.p.kill()
            t = threading.Timer(limit, stop)
            t.daemon = True
            t.start()
            try:
                self.p.stdin.write(line)
                self.p.stdin.flush()
                ans = self.p.stdout.readline()
            except (BrokenPipeError, OSError, ValueError):
                ans = b''
            finally:
                t.cancel()
        if not ans:
            raise BoxError({'message': f'код узла не закончил за {limit:.0f} с' if late.is_set() else 'код узла оборвался (не хватило памяти?)', 'name': 'BoxDied'})
        r = json.loads(ans)
        if r.get('logs'):
            self.logs = (self.logs + r['logs'])[-200:]
        if not r.get('ok'):
            raise BoxError(r.get('error') or {})
        return r.get('r')

    def close(self) -> None:
        try:
            self.p.stdin.close()
        except OSError:
            pass
        try:
            self.p.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait()
        try:
            self.p.stdout.close()
        except OSError:
            pass
