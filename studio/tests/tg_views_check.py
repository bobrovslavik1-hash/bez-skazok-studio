# Проверка разбора просмотров Telegram (studio/app/stats.py: _tg_parse, _tg_num) на образце разметки t.me/s/канал:
#   python3 studio/tests/tg_views_check.py
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from app import stats

PAGE = '''
<div class="tgme_widget_message_wrap js-widget_message_wrap"><div class="tgme_widget_message text_not_supported_wrap js-widget_message" data-post="bezskazokFM/41" data-view="x">
<div class="tgme_widget_message_footer compact js-message_footer"><div class="tgme_widget_message_info short js-message_info">
<span class="tgme_widget_message_views">987</span><span class="copyonly"> views</span></div></div></div></div>
<div class="tgme_widget_message_wrap js-widget_message_wrap"><div class="tgme_widget_message js-widget_message" data-post="bezskazokFM/42" data-view="y">
<span class="tgme_widget_message_views">1.2K</span></div></div>
<div class="tgme_widget_message_wrap"><div class="tgme_widget_message" data-post="otherchan/43"><span class="tgme_widget_message_views">5K</span></div></div>
<div class="tgme_widget_message_wrap"><div class="tgme_widget_message" data-post="bezskazokFM/44"><span class="tgme_widget_message_views">3,4M</span></div></div>
<div class="tgme_widget_message_wrap"><div class="tgme_widget_message" data-post="bezskazokFM/45"><div>без счётчика</div></div></div>
'''
got = stats._tg_parse(PAGE, 'BezSkazokFM')
want = {'41': 987, '42': 1200, '44': 3400000}
print(got)
assert got == want, (got, want)
assert stats._tg_num('12') == 12 and stats._tg_num('') is None and stats._tg_num('10.5k') == 10500
assert stats.TG_POST.match('https://t.me/bezskazokFM/42') and not stats.TG_POST.match('https://t.me/c/123456/42')
d = stats._dests({'meta': {'tg_post': {'message_id': 42, 'url': 'https://t.me/bezskazokFM/42'},
                           'tg_shorts': {'short_1': {'message_id': 44}, 'short_2': {'message_id': 45}}}})
assert d['telegram']['shorts'] == ['44', '45'], d
print('ОК')
