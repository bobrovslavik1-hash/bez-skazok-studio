"""PDF инструкции восстановления — от нынешнего RUNBOOK.md? (25.12, задача 85). Нет — пересобрать: python3 deploy/runbook_pdf.py"""
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'deploy'))
import runbook_pdf as rp  # noqa: E402

old = open(rp.SHA, encoding='utf-8').read().strip() if os.path.exists(rp.SHA) else ''
if old != rp.fingerprint() or not open(rp.PDF, 'rb').read(5) == b'%PDF-':
    sys.exit('docs/Восстановление_студии.pdf старше RUNBOOK.md — пересобери: python3 deploy/runbook_pdf.py')
text = open(rp.SRC, encoding='utf-8').read()
long = [x for b in text.split('```')[1::2] for x in b.strip('\n').split('\n') if len(x.strip()) > 70]
if long:
    sys.exit('строка команды длиннее 70 знаков — в PDF она перенесётся, и скопированная команда сломается: ' + long[0][:90])
print('ок: PDF от нынешнего RUNBOOK.md, команды копируются целиком')
