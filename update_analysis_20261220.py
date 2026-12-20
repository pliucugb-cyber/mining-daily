# -*- coding: utf-8 -*-
"""
更新四个分析文件：morning_report.json / sentiment.json / signals.json / alerts.json
数据源：mining_news.json + price_history_detail.json + lme_data.json
报告日期 2026-12-20（周日；国内 SHFE/上金所/GFEX 与 LME 均按 12-18 收盘口径）
morning_report 固定五节：行情 / 政策与产业 / 勘查与技术 / 并购与投资 / 矿权市场
"""
import json, datetime, collections, re
import update_analysis_common as ua
from update_analysis_common import (text, score_item, label, trend, fmt_bullet,
    is_low_value_notice, recent_items, to_items, digest_summary,
    POS, NEG, COMM, THEMES, LOW_VALUE_NOTICE, ROUTINE_NOTICE, BRIEF_MAX,
    DOM, LME_MAP, NOTE, SEC_NAMES)

REPORT = '2026-12-20'
ASOF = '12-18'
NOW = datetime.datetime.now().astimezone(datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec='seconds')

news = json.load(open('mining_news.json', encoding='utf-8'))['news']
ph = json.load(open('price_history_detail.json', encoding='utf-8'))['series']
lme = json.load(open('lme_data.json', encoding='utf-8'))['metals']
ua.bind(news, ph)


# ---------- 1. sentiment.json ----------
by_comm = {}
theme_counter = collections.Counter()
theme_score = collections.defaultdict(list)
samples = []

for n in news:
    t = text(n)
    sc = score_item(n)
    hit_c = [c for c, kws in COMM.items() if any(k in t for k in kws)]
    hit_t = [th for th, kws in THEMES.items() if any(k in t for k in kws)]
    for c in hit_c:
        by_comm.setdefault(c, []).append(sc)
    for th in hit_t:
        theme_counter[th] += 1
        theme_score[th].append(sc)
    if n.get('is_new'):
        samples.append({'t': n['title'], 's': n['source'], 'd': n.get('orig_date_full', ''),
                        'score': sc, 'commodities': hit_c[:4], 'themes': hit_t[:4]})


by_commodity = {}
for c, arr in by_comm.items():
    sc = int(round(sum(arr) / len(arr)))
    by_commodity[c] = {'score': sc, 'count': len(arr), 'label': label(sc)}
by_commodity = dict(sorted(by_commodity.items(), key=lambda kv: -kv[1]['score']))

themes = [{'theme': th, 'count': theme_counter[th],
           'score': int(round(sum(v) / len(v)))}
          for th, v in sorted(theme_score.items(), key=lambda kv: -len(kv[1]))]

all_scores = [score_item(n) for n in news]
market_index = int(round(sum(all_scores) / len(all_scores)))

sentiment = {
    'date': REPORT,
    'total': len(news),
    'market_index': market_index,
    'market_label': label(market_index),
    'by_commodity': by_commodity,
    'themes': themes,
    'samples': sorted(samples, key=lambda x: -x['score']),
    'source': 'keyword-rule（基于 index.html 收录 %d 条）' % len(news),
}
json.dump(sentiment, open('sentiment.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

# ---------- 2. signals.json ----------
metals = []
for key, sym, name in LME_MAP:
    t3, t3p = trend(key)
    if t3 is None:
        continue
    p = ph[key]['points']
    ma5 = round(sum(x[1] for x in p[-5:]) / 5, 2) if len(p) >= 5 else None
    ma10 = round(sum(x[1] for x in p[-10:]) / 10, 2) if len(p) >= 10 else None
    sig = '偏强' if t3 > 0.5 else ('偏弱' if t3 < -0.5 else '中性')
    d = t3 - (t3p or 0)
    delta = '（较前一日 %+.2f%%，%s）' % (d, '加速' if d > 0 else '放缓')
    metals.append({'symbol': sym, 'name': name, 'signal': sig,
                   'position': '3日趋势：%+.2f%%%s' % (t3, delta),
                   'ma5': ma5, 'ma10': ma10, 'ma20': None,
                   'note': NOTE[sig] + ('，MA5=%.1f' % ma5 if ma5 else '')})

hist_days = len(ph['lcpt']['points'])
signals = {
    'date': REPORT,
    'has_history': True,
    'history_days': hist_days,
    'metals': metals,
    'summary': 'LME 六基本金属 3 日趋势：' + '、'.join(
        '%s %s' % (m['name'], m['position'].split('（')[0].replace('3日趋势：', '')) for m in metals
    ) + '；样本 %d 个交易日，MA20 待继续积累。' % hist_days,
}
json.dump(signals, open('signals.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

# ---------- 3. alerts.json ----------
alerts = []
for key, name, mkt in DOM:
    p = ph[key]['points']
    last, prev = p[-1], p[-2]
    pct = (last[1] - prev[1]) / prev[1] * 100
    if abs(pct) >= 5:
        sev = 'high'
    elif abs(pct) >= 3:
        sev = 'medium'
    else:
        continue
    alerts.append({
        'commodity': name, 'market': mkt, 'move': '%+.2f%%' % pct,
        'severity': sev,
        'detail': '%s（%s）最新收报 %s，单日 %+.2f%%（数据日期 %s）。'
                  % (name, mkt, format(last[1], ',.2f'), pct, last[0]),
        'type': 'price',
    })
# LME 异动以 lme_data.json（fetch_lme.py 当日收盘）为准，不用价格历史里的滞后序列
for m in lme:
    if m['price'] is None or m.get('chg_pct') is None:
        continue
    pct = m['chg_pct']
    if abs(pct) >= 5:
        sev = 'high'
    elif abs(pct) >= 3:
        sev = 'medium'
    else:
        continue
    alerts.append({
        'commodity': m['zh'].replace('LME ', ''), 'market': 'LME 03', 'move': '%+.2f%%' % pct,
        'severity': sev,
        'detail': '%s（LME 03）最新收报 %s 美元/吨，单日 %+.2f%%（数据日期 %s）。'
                  % (m['zh'], format(m['price'], ',.2f'), pct, ASOF),
        'type': 'price',
    })
alerts.sort(key=lambda a: abs(float(a['move'].rstrip('%'))), reverse=True)

if alerts:
    summary = '今日异动 %d 项：' % len(alerts) + '；'.join(
        '%s %s（%s）' % (a['commodity'], a['move'], a['market']) for a in alerts) + '。'
else:
    summary = '15 个品种单日涨跌幅均未超过 3%，无显著异动。'
max_sev = 'high' if any(a['severity'] == 'high' for a in alerts) else (
    'medium' if any(a['severity'] == 'medium' for a in alerts) else 'none')

alerts_obj = {
    'date': REPORT, 'has_history': True, 'history_days': hist_days,
    'alerts': alerts, 'summary': summary, 'max_severity': max_sev,
}
json.dump(alerts_obj, open('alerts.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

# ---------- 4. morning_report.json ----------
new_items = [n for n in news if n.get('is_new')]
headlines = [{'d': n.get('orig_date_full', ''), 't': n['title'], 's': n['source']} for n in new_items]
top_news = [{'d': n.get('orig_date_full', ''), 't': n['title'], 's': n['source'], 'u': n['url']}
            for n in new_items[:5]]


# —— 行情：只保留领涨/领跌要点 + 一句点评（完整报价由价格卡承担，不重复枚举）——
_rows = []
for key, name, unit, nd in [('cum', '沪铜', '元/吨', 0), ('alm', '沪铝', '元/吨', 0),
                            ('pbm', '沪铅', '元/吨', 0), ('znm', '沪锌', '元/吨', 0),
                            ('snm', '沪锡', '元/吨', 0), ('nim', '沪镍', '元/吨', 0),
                            ('au9999', '上海金', '元/克', 2), ('agtd', '白银', '元/千克', 0),
                            ('lcm', '碳酸锂', '元/吨', 0)]:
    p = ph[key]['points']
    pct = (p[-1][1] - p[-2][1]) / p[-2][1] * 100
    _rows.append((name, p[-1][1], pct, unit, nd, '国内'))
for m in lme:
    if m['price'] is None:
        continue
    _rows.append((m['zh'], m['price'], m['chg_pct'], '美元/吨', 2, 'LME'))
_rows.sort(key=lambda x: -x[2])
_up = _rows[0]
_down = _rows[-1]
quote_lines = [
    '- 领涨：%s %s%s（%+.2f%%）；领跌：%s %s%s（%+.2f%%）。' % (
        _up[0], format(_up[1], ',.%df' % _up[4]), _up[3], _up[2],
        _down[0], format(_down[1], ',.%df' % _down[4]), _down[3], _down[2]),
]
_dom_pairs = [(r[0], r[2]) for r in _rows if r[5] == '国内']
_lme_pairs = [(r[0], r[2]) for r in _rows if r[5] == 'LME']
_dom_fmt = '、'.join('%s %+.2f%%' % (n, v) for n, v in sorted(_dom_pairs, key=lambda x: -x[1]))
_lme_fmt = '、'.join('%s %+.2f%%' % (n, v) for n, v in sorted(_lme_pairs, key=lambda x: -x[1]))
# —— 行情：只保留领涨/领跌要点 + 一句点评 ——
_price_comment = ('- 国内 %s 收盘：%s。'
                  'LME 六金属 %s 收盘（末点与价格卡同源）：%s。'
                  % (ph['cum']['points'][-1][0], _dom_fmt, ASOF, _lme_fmt))

# 「政策与产业」= 政策与监管 + 行业动态 两源（2026-09-12 修正）：
_policy_items = recent_items('政策与监管', drop_notice=True) + recent_items('行业动态', drop_notice=True)

# 矿权市场（数据层 rights，单独从月度库读取，不进 index.html 正文）
rights = []
for _mf in ('data/news_2026-12.json', 'data/news_2026-11.json', 'data/news_2026-10.json'):
    try:
        _rl = json.load(open(_mf, encoding='utf-8'))['news']
    except Exception:
        continue
    rights += [n for n in _rl if n.get('category') == '矿权交易']
rights.sort(key=lambda x: x.get('orig_date_full', ''), reverse=True)
rk_new = [r for r in rights if r.get('first_seen', '') == REPORT]
rights_highlights = '；'.join(
    '%s（%s）' % (r['title'].split('探矿权')[0].split('采矿权')[0][:18], r.get('orig_date', ''))
    for r in (rk_new or rights)[:4]) or '无'
_RK_WIN = [r for r in rights if (r.get('orig_date_full') or '') >= '2026-11-18']
# 前端口径：矿权卡片只渲染「矿业权市场」官方公告（app.js getRightsData），海外矿权新闻不进卡片
_RK_CARDS = [r for r in _RK_WIN if r.get('source') == '矿业权市场' or 'ky.mnr.gov.cn' in (r.get('url') or '')]
rights_text = ('矿权交易专区近 14 日窗口累计 %d 宗（挂牌/协议/转让/结果）；' % len(_RK_WIN) +
               ('今日新增 %d 宗：%s。' % (len(rk_new), rights_highlights) if rk_new
                else '今日无新增合规矿权公告，最新一批：%s。' % rights_highlights))


# 矿权市场简报句（≤80 字，避免超长）
rights_brief = ('近 14 日矿权公告累计 %d 宗、%s；最新为%s（%s）。' % (
    len(_RK_WIN), ('今日新增 %d 宗' % len(rk_new)) if rk_new else '今日无新增',
    (rights[0]['title'].split('探矿权')[0].split('采矿权')[0][:20] if rights else '无'),
    (rights[0].get('orig_date', '') if rights else '')))

# ---------- 简报精炼 ----------
# —— 行情两行：按当日现算，控制 ≤BRIEF_MAX 字 ——
_defs = sorted(_dom_pairs, key=lambda x: -x[1])
_ldefs = sorted(_lme_pairs, key=lambda x: -x[1])


def _fmt_pair(pairs, top=True):
    picks = pairs[:2] if top else pairs[-2:]
    if not top:
        picks = list(reversed(pairs[-2:]))
    return '、'.join('%s %+.2f%%' % (nm, v) for nm, v in picks)


_dom_date = ph['cum']['points'][-1][0]


def _lead_words(pairs):
    """全跌时说「跌幅最小/最大」、全涨时说「领涨/涨幅最小」，否则「领涨/领跌」。"""
    if not pairs:
        return '领涨', '领跌'
    if pairs[0][1] <= 0:
        return '跌幅最小', '跌幅最大'
    if pairs[-1][1] >= 0:
        return '领涨', '涨幅最小'
    return '领涨', '领跌'


_w_up, _w_dn = _lead_words(_defs)
_lw_up, _lw_dn = _lead_words(_ldefs)


def _dn_frag(pairs):
    """跌方片段：若倒数第二为正、倒数第一为负，只取真正的下跌项，避免「涨幅」被说成「领跌」。"""
    if len(pairs) >= 2 and pairs[-1][1] < 0 <= pairs[-2][1]:
        return '、'.join('%s %+.2f%%' % (nm, v) for nm, v in pairs[-1:])
    return _fmt_pair(pairs, False)


def _up_frag(pairs):
    """涨方片段：若第二名已转负，只取真正的上涨项，避免出现「-0.06% 领涨」。"""
    if len(pairs) >= 2 and pairs[1][1] <= 0 < pairs[0][1]:
        return '、'.join('%s %+.2f%%' % (nm, v) for nm, v in pairs[:1])
    return _fmt_pair(pairs, True)


_UF_UP = _up_frag(_defs)
_LU_UP = _up_frag(_ldefs)
_w_dn = '领跌' if _defs[-1][1] < 0 else '涨幅最小'
_lw_dn = '领跌' if _ldefs[-1][1] < 0 else '涨幅最小'
_DF_DN = _dn_frag(_defs)
_LD_DN = _dn_frag(_ldefs)
_t1 = '国内 %s 收盘：%s %s，%s %s。' % (_dom_date, _UF_UP, _w_up,
                                       _DF_DN, _w_dn)
if len(_t1) > BRIEF_MAX:
    _t1 = '国内 %s 收盘：%s %s，%s %s。' % (
        _dom_date,
        '、'.join('%s %+.2f%%' % (nm, v) for nm, v in _defs[:1]), _w_up,
        '、'.join('%s %+.2f%%' % (nm, v) for nm, v in _defs[-1:]), _w_dn)
_t2 = 'LME 六金属 %s 收盘：%s %s，%s %s。' % (ASOF, _LU_UP, _lw_up,
                                             _LD_DN, _lw_dn)
if len(_t2) > BRIEF_MAX:
    _t2 = 'LME 六金属 %s 收盘：%s %s，%s %s。' % (
        ASOF,
        '、'.join('%s %+.2f%%' % (nm, v) for nm, v in _ldefs[:1]), _lw_up,
        '、'.join('%s %+.2f%%' % (nm, v) for nm, v in _ldefs[-1:]), _lw_dn)

BRIEF_DIGEST = [
    {'cat': '行情', 'k': '', 't': _t1},
    {'cat': '行情', 'k': '', 't': _t2},
    {'cat': '行情', 'k': '碳酸锂期货单周',
     't': '碳酸锂期货单周涨12.52%并录得8连涨，现货周涨7.3%，期现站稳9万元/吨，国内周产量降3.8%、库存降2.4%。'},
    {'cat': '行情', 'k': 'ILZSG',
     't': 'ILZSG：前10个月全球精炼铅过剩4.2万吨、锌过剩8.3万吨，铅锌消费同比分别降0.2%、0.3%。'},
    {'cat': '政策与产业', 'k': '哥伦比亚',
     't': '哥伦比亚战略矿产清单由17种扩至28种，将锂、铜、稀土、铀等纳入；8—10月月均获批矿权增66%。'},
    {'cat': '政策与产业', 'k': '阿尔伯塔',
     't': '加拿大阿尔伯塔省拟对卤水锂新项目给予两年权利金免缴期，随后按1%、5%优惠税率过渡，拟2027年1月生效。'},
    {'cat': '政策与产业', 'k': '欧洲铝业协会',
     't': '欧洲铝业协会要求LME评估少数交易商是否推高铝现货升水，上月升水一度超400美元/吨，创1988年来新高。'},
    {'cat': '政策与产业', 'k': '山达克',
     't': '五矿巴基斯坦山达克铜矿光伏项目并网，年均发电约1600万千瓦时，年节约重油3520吨、减碳约1.2万吨。'},
    {'cat': '政策与产业', 'k': '中国铜业13座',
     't': '中国铜业13座在产矿山全部建成绿色矿山，其中国家级8座、省级5座，选矿废水回用率达100%。'},
    {'cat': '勘查与技术', 'k': 'I-80',
     't': 'I-80 Gold内华达Cove金矿可研初始资本开支增至3.91亿美元，金价3000美元/盎司下税后NPV仅6,100万美元。'},
    {'cat': '并购与投资', 'k': 'Wheaton',
     't': 'Wheaton拟以7,210万加元投资Gold X2的Moss金矿并取得1.25%权利金，未来或转为不低于5亿美元的贵金属流。'},
    {'cat': '并购与投资', 'k': '北方稀土',
     't': '北方稀土拟合计出资3.33亿元整合奉兴新材料与金蒙汇磁，分别持股67%和51%，均纳入合并报表。'},
    {'cat': '矿权市场', 'k': '三五八',
     't': '黑龙江黑河三五八金矿探矿权出让：黑龙江中金黄金以1509.2万元竞得，面积5.8089平方千米，起始价35万元。'},
    {'cat': '矿权市场', 'k': '小新屯',
     't': '黑龙江黑河小新屯金矿探矿权以210万元成交，竞得人黑龙江诚辉矿业，面积3.0769平方千米，起始价19万元。'},
    {'cat': '矿权市场', 'k': '锦河南部',
     't': '黑龙江黑河锦河南部金矿探矿权以91万元成交，竞得人湖南腾禧矿业，面积4.4372平方千米，起始价14万元。'},
    {'cat': '矿权市场', 'k': '元宝矿业',
     't': '辽宁西丰元宝矿业珍珠岩采矿权协议出让公示，生产规模由2万吨/年提至20万吨/年，资源量258.25万吨。'},
    {'cat': '矿权市场', 'k': '武平紫金',
     't': '福建武平紫金矿业龙江亭铜多金属矿夹缝区域采矿权协议出让公示，面积0.028平方千米，开采规模60万吨/年。'},
]


# —— 三项硬校验：超长 / 越界分节 / 混入例行条目，任一命中即拒绝生成（fail loud）——
for _d in BRIEF_DIGEST:
    if _d['cat'] not in SEC_NAMES:
        raise RuntimeError('BRIEF_DIGEST 分节名不在五节内：%s' % _d['cat'])
    if len(_d['t']) > BRIEF_MAX:
        raise RuntimeError('BRIEF_DIGEST 条目超 %d 字（实 %d 字）：%s'
                           % (BRIEF_MAX, len(_d['t']), _d['t']))
    for _w in ROUTINE_NOTICE:
        if _w in _d['t']:
            raise RuntimeError('BRIEF_DIGEST 混入例行条目（命中「%s」）：%s' % (_w, _d['t']))

# —— 关键词 → url / 来源 ——
for _d in BRIEF_DIGEST:
    _d['u'], _d['s'] = '', ''
    if _d['k']:
        for _n in new_items:
            if _d['k'] in (_n.get('title') or ''):
                _d['u'] = _n.get('url', '')
                _d['s'] = (_n.get('source') or '').strip()
                break

# —— 兜底源 ——
SEC_FALLBACK = {
    '政策与产业': _policy_items,
    '勘查与技术': recent_items('找矿成果与勘查技术'),
    '并购与投资': recent_items('并购与投资'),
}

brief_sections = []
for _name in SEC_NAMES:
    _items = [{'t': d['t'], 'u': d['u'], 's': d['s']}
              for d in BRIEF_DIGEST if d['cat'] == _name]
    if not _items and _name in SEC_FALLBACK:
        _items = [{'t': digest_summary(x.get('summary') or x.get('title') or ''),
                   'u': x.get('url', ''), 's': (x.get('source') or '').strip()}
                  for x in SEC_FALLBACK[_name][:3]]
        _items = [i for i in _items if i['t']]
    if not _items and _name == '行情':
        _items = [{'t': quote_lines[0][2:], 'u': '', 's': ''}]
    if not _items and _name == '矿权市场':
        _items = [{'t': rights_brief, 'u': '', 's': ''}]
    if _items:
        brief_sections.append({'name': _name, 'count': len(_items), 'items': _items})

report = '\n\n'.join(
    '**%s：**\n%s' % (s['name'], '\n'.join(
        '- %s%s' % (it['t'], ('（%s）' % it['s']) if it['s'] else '') for it in s['items']))
    for s in brief_sections) + '\n'

highlights = [{'cat': s['name'], 't': s['items'][0]['t'], 'u': s['items'][0]['u']}
              for s in brief_sections][:5]

_cat = collections.Counter(n.get('category', '') for n in new_items)

morning = {
    'date': REPORT,
    'report': report,
    'highlights': highlights,
    'brief_sections': brief_sections,
    'stats': {
        'new_count': len(new_items),
        'total': len(news),
        'by_category': dict(_cat),
    },
    'sections': {
        'sentiment': sentiment,
        'signals': signals,
        'anomalies': alerts_obj,
        'headlines': headlines,
    },
    'top_news': top_news,
    'source': 'llm',
    'updated': NOW,
}
json.dump(morning, open('morning_report.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

print('sentiment: index=%d(%s) commodities=%d themes=%d samples=%d' %
      (market_index, sentiment['market_label'], len(by_commodity), len(themes), len(samples)))
print('signals  : %d metals, hist=%d days' % (len(metals), hist_days))
print('alerts   : %d, max_severity=%s' % (len(alerts), max_sev))
for a in alerts:
    print('   -', a['commodity'], a['move'], a['market'])
print('morning  : headlines=%d top_news=%d new_count=%d by_category=%s' %
      (len(headlines), len(top_news), len(new_items), dict(_cat)))
print('--- brief sections ---')
for s in brief_sections:
    print('  [%s] %d 条，最长 %d 字' % (s['name'], s['count'], max(len(i['t']) for i in s['items'])))
print('total digest chars:', sum(len(i['t']) for s in brief_sections for i in s['items']))
print('--- report preview ---')
print(report[:1200])
print('_price_comment:', _price_comment)
