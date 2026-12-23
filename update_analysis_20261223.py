# -*- coding: utf-8 -*-
"""
更新四个分析文件：morning_report.json / sentiment.json / signals.json / alerts.json
数据源：mining_news.json + price_history_detail.json + lme_data.json
报告日期 2026-12-23（周三；国内 SHFE/上金所/GFEX 与 LME 均按 12-22 收盘口径）
morning_report 固定五节：行情 / 政策与产业 / 勘查与技术 / 并购与投资 / 矿权市场
"""
import json, datetime, collections, re
import update_analysis_common as ua
from update_analysis_common import (text, score_item, label, trend, fmt_bullet,
    is_low_value_notice, recent_items, to_items, digest_summary,
    POS, NEG, COMM, THEMES, LOW_VALUE_NOTICE, ROUTINE_NOTICE, BRIEF_MAX,
    DOM, LME_MAP, NOTE, SEC_NAMES)

REPORT = '2026-12-23'
ASOF = '12-22'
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
    {'cat': '行情', 'k': '期铜回落',
     't': 'LME三个月期铜跌59美元（-0.49%）收报11,943美元/吨；美国会推进含AI芯片出口限制法案，锌是唯一上涨品种。'},
    {'cat': '行情', 'k': '氧化铝出口量',
     't': '海关：11月氧化铝出口29.67万吨，同比增76.67%、环比增20.77%；进口22.93万吨，同比下降1.34%。'},
    {'cat': '行情', 'k': '原铝进口量',
     't': '海关：11月原铝进口18.99万吨，同比增29.87%，自俄罗斯进口17.00万吨；出口3.16万吨，同比降40.47%。'},
    {'cat': '行情', 'k': '几内亚铝土矿',
     't': '几内亚统计局：10月铝土矿出口1,385.4万吨，氧化铝出口3.22万吨；9月分别为1,958.9万吨和3.03万吨。'},
    {'cat': '行情', 'k': '加息预期重燃',
     't': '长江有色：美联储加息预期重燃，黄金三连跌击穿三周支撑；布伦特原油单日涨3.6%，贵金属与工业金属承压。'},
    {'cat': '政策与产业', 'k': '巴墨加',
     't': '巴西、墨西哥、加拿大商定扩大关键矿产合作，共建区域价值链，部长将制定工作计划并于2027年再会晤。'},
    {'cat': '政策与产业', 'k': '加拿大对含俄罗斯',
     't': '加拿大自12月17日起对含俄罗斯钢铝的部分非美进口产品加征25%附加税，按初次熔炼/冶炼地判定。'},
    {'cat': '政策与产业', 'k': '欧盟与印度',
     't': '欧盟与印度签署自贸协定，印度将欧盟汽车关税从最高110%降至10%，欧盟对印度汽车配额内关税降至零。'},
    {'cat': '政策与产业', 'k': '天原股份',
     't': '天原股份拟在宜宾设合资公司，投1.34亿元建年产1万吨钠电正极材料项目，建设期约12个月。'},
    {'cat': '政策与产业', 'k': '亿纬锂能',
     't': '亿纬锂能与千航锂电合作1GWh磷酸铁锂动力电芯，覆盖电动叉车、高空作业车等工程机械场景。'},
    {'cat': '政策与产业', 'k': 'Lloyds',
     't': '印度Lloyds与布干维尔政府签条款书，成为Panguna铜金矿开发伙伴；该矿资源含铜530万吨、金1930万盎司。'},
    {'cat': '政策与产业', 'k': '英美集团',
     't': '智利SMA勒令英美资源Los Bronces铜矿停产10天，指其排放污染河流；指控若成立最高罚1380万美元。'},
    {'cat': '政策与产业', 'k': '刚果（金）',
     't': '刚果（金）放行至少8家矿企恢复铜出口，此前45家因燃料问题被暂停；全国钴出口禁令仍在实施。'},
    {'cat': '勘查与技术', 'k': 'Talon',
     't': 'Talon在密歇根Boulderdash发现第二个镍铜矿化体：钻孔见5.83米、镍2.74%、铜0.90%，伴生钴铂钯金。'},
    {'cat': '勘查与技术', 'k': '阿布拉银矿',
     't': 'AbraSilver拟投3.84亿美元扩建Diablillos堆浸，年产白银当量增约44%，全周期增50万盎司黄金当量。'},
    {'cat': '勘查与技术', 'k': '哈图金矿',
     't': '哈图金矿今年完成坑内钻探10,765.2米、坑探643米，金金属量达年度计划103%，并建三维地质模型。'},
    {'cat': '并购与投资', 'k': '力拓',
     't': '力拓以2.28亿美元买下McEwen Copper 18.2%股份，持股升至35.4%，估值约12.5亿美元。'},
    {'cat': '并购与投资', 'k': '有研新材',
     't': '有研新材转让有研稀土45%股份及有研国晶辉51%股权交割完成，二者不再纳入合并报表。'},
    {'cat': '矿权市场', 'k': '怀集县',
     't': '怀集县挂牌出让桥头镇京金矿区砖瓦用砂岩矿采矿权，面积0.1155平方千米，备案资源量159.84万立方米。'},
    {'cat': '矿权市场', 'k': '红红柳',
     't': '额济纳旗红红柳镍金多金属矿详查探矿权拟转让，勘查矿种镍矿，面积16.7241平方千米。'},
    {'cat': '矿权市场', 'k': '武川县奎素',
     't': '武川县奎素金矿区Ⅰ号脉采矿权拟转让，开采矿种金矿，面积0.48平方千米。'},
    {'cat': '矿权市场', 'k': '羊角尾',
     't': '福建拟协议出让浦城羊角尾萤石矿采矿权周边探矿权，勘查矿种萤石，面积0.4253平方千米。'},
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
