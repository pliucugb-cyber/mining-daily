# -*- coding: utf-8 -*-
"""
生成 2026-12-18 矿业资讯速览 index.html（周五）
- 12-17 的「今日新增」滚入「往期内容」（去 NEW 标记、按同类目合并）
- 30 天窗口（ARCHIVE_DAYS=30）回补历史条目
- 换入 12-16/12-17/12-18 采集并核实的 25 条（is-new + NEW），更新计数
- 价格卡：国内 SHFE/上金所/GFEX 与 LME 均由
  price_history_detail.json / lme_data.json 现算（零手抄）
- 矿权条目：今日新增公告走 #rightsCards 既有窗口，不进主列表
- 保留：会展 IIFE / 搜索 / CSV / PDF / 防横跳 / 内联自愈引信 / 价格三视图
- 境外条目保留英文原题（data-orig-title + 摘要末尾「原题：…」）
"""

import re, datetime, json, glob, os
import sys
from source_whitelist import is_allowed
from generate_common import (
    ni, card, _replace_block, split_items, item_url, strip_new, _esc, render_cat_groups,
    UP, DOWN, FLAT, TAG_TODAY, TAG_ARCH, TAG_RIGHTS,
    CAT_KQ, CAT_ZK, CAT_HY, CAT_GJ, CAT_MA, CAT_ZC, CAT_SC, MA_REQUIRE, window,
    THEME_BUCKET, LEGACY_BUCKET, bucket,
    item_after_cutoff as _item_after_cutoff,
    _lib_item as _lib_item_raw,
    _reclassify_ma as _reclassify_ma_raw,
    dedup_same_event, item_title, same_event,
    unit_class, UNIT_SHFE_GROUP, UNIT_LME_GROUP,
)
from functools import partial


SITE_NAME = '矿业资讯速览'   # 站点名（浏览器标签页标题）——约定见 REFERENCE.md §39
SRC = 'index.html'
with open(SRC, encoding='utf-8') as f:
    html = f.read()
_ORIG_SIZE = len(html)

REPORT = '2026-12-18'
GRAB = '2026-12-18'
ARCHIVE_DAYS = 30
REPORT_DT, CUTOFF_DT = window(REPORT, ARCHIVE_DAYS)
item_after_cutoff = partial(_item_after_cutoff, report_dt=REPORT_DT, cutoff_dt=CUTOFF_DT)
DATA_ASOF = '09-09'   # 电解钴：SMM 无连续日K，保留最近一次人工值

# ============ 1. 标题 / 日期 / build-version ============
html, _n_title = re.subn(r'<title>[^<]*</title>',
                         '<title>%s · %s</title>' % (SITE_NAME, REPORT), html, count=1)
assert _n_title == 1, 'title 替换次数异常: %d' % _n_title
assert '<title>%s · %s</title>' % (SITE_NAME, REPORT) in html, '站点标题格式不符'

html, _n_badge = re.subn(r'(<span class="date-badge"[^>]*>)2026年12月\d{2}日 星期.',
                         r'\g<1>2026年12月18日 星期五', html)
assert _n_badge == 1, 'date-badge 替换次数异常: %d' % _n_badge
now = datetime.datetime.now().strftime('%H:%M')
html = re.sub(r'今日新增（2026-\d{2}-\d{2} 抓取）', '今日新增（%s 抓取）' % GRAB, html)
html = re.sub(r'id="priceStripNote"[^>]*>2026-\d{2}-\d{2} 更新',
              'id="priceStripNote">%s 更新' % REPORT, html)
html = re.sub(r'name="build-version" content="\d{8}-\d{4}"',
              'name="build-version" content="%s-%s"' % (REPORT.replace('-', ''), now.replace(':', '')), html)

# ============ 2. 价格卡刷新（全部现算，禁止手抄） ============
_ph = json.load(open('price_history_detail.json', encoding='utf-8'))['series']

SHFE_DEFS = [
    ('cum', '沪铜', 'SHFE', '元/吨', 0),
    ('alm', '沪铝', 'SHFE', '元/吨', 0),
    ('pbm', '沪铅', 'SHFE', '元/吨', 0),
    ('znm', '沪锌', 'SHFE', '元/吨', 0),
    ('snm', '沪锡', 'SHFE', '元/吨', 0),
    ('nim', '沪镍', 'SHFE', '元/吨', 0),
    ('au9999', '上海金', 'Au99.99', '元/克', 2),
    ('agtd', '白银', 'Ag(T+D)', '元/千克', 0),
    ('lcm', '碳酸锂', '主力连续', '元/吨', 0),
]
shfe_cards = []
for slug, name, tag, unit, nd in SHFE_DEFS:
    pts = _ph[slug]['points']
    prev, cur = pts[-2][1], pts[-1][1]
    chg = cur - prev
    pct = chg / prev * 100.0 if prev else 0.0
    val = format(cur, ',.%df' % nd)
    arrow = UP if chg >= 0 else DOWN
    sign = '+' if chg >= 0 else ''
    chgtxt = '%s %s%s (%s%.2f%%)' % (arrow, sign, format(chg, ',.%df' % nd), sign, pct)
    shfe_cards.append(card(slug, name, tag, val, unit, chgtxt, 'up' if chg >= 0 else 'down',
                           group_unit=UNIT_SHFE_GROUP))
shfe_html = ''.join(shfe_cards)
# 电解钴：无当日源，保留上日 SMM 值并标注
shfe_html += ('<div class="price-card "><div class="pc-name">电解钴 <span class="pc-tag">SMM %s</span></div>'
              '<div class="pc-value">304,940</div><div class="%s">元/吨</div>'
              '<div class="pc-chg">上日 304,940（SMM 未更新）</div></div>'
              % (DATA_ASOF, unit_class('元/吨', UNIT_SHFE_GROUP)))

_lme = json.load(open('lme_data.json', encoding='utf-8'))['metals']
_lme_map = {m['slug']: m for m in _lme}
LME_DEFS = [
    ('lcpt', 'LME 铜'), ('lalt', 'LME 铝'), ('lznt', 'LME 锌'),
    ('lldt', 'LME 铅'), ('lnkt', 'LME 镍'), ('ltnt', 'LME 锡'),
]
lme_list = []
for slug, name in LME_DEFS:
    m = _lme_map[slug]
    if m['price'] is None:
        lme_list.append((slug, name, 'LME', '--', '美元/吨', '暂无数据', 'flat'))
        continue
    arrow = UP if m['chg'] >= 0 else DOWN
    val = format(m['price'], ',.2f')
    sign = '+' if m['chg'] >= 0 else ''
    chg = '%s %s (%s%.2f%%)' % (arrow, sign + format(m['chg'], ',.2f'), sign, m['chg_pct'])
    lme_list.append((slug, name, 'LME', val, '美元/吨', chg, 'up' if m['chg'] >= 0 else 'down'))
lme_html = ''.join(card(*c, group_unit=UNIT_LME_GROUP) for c in lme_list)

html = _replace_block(html, '<div class="price-cards" id="priceCardsShfe">', shfe_html)
html = _replace_block(html, '<div class="price-cards price-cards-lme" id="priceCardsLme">', lme_html)

# ============ 3. 解析今日/往期两个区 ============
i_t = html.find(TAG_TODAY)
i_a = html.find(TAG_ARCH)
i_r = html.find(TAG_RIGHTS)
assert 0 <= i_t < i_a < i_r, 'markers not found'

m_today = html.find('<!-- ==================== 今日新增')
assert m_today != -1, '今日新增 marker missing'

today_raw = html[i_t:i_a]
arch_raw = html[i_a:i_r]

today_items = split_items(today_raw)
arch_items = split_items(arch_raw)

prev_today = [(cat, strip_new(it)) for cat, it in today_items if '<div class="news-item' in it and cat != CAT_KQ]
arch_keep = [(cat, strip_new(it)) for cat, it in arch_items
             if '<div class="news-item' in it and cat != CAT_KQ and item_after_cutoff(it)]

# ── URL → (内容类, 地域) 索引：让存量条目也能按新分类体系重新分桶 ──
_url_theme = {}
for _fn in sorted(glob.glob('data/news_????-??.json')):
    try:
        _lib = json.load(open(_fn, encoding='utf-8'))['news']
    except Exception:
        continue
    for _e in _lib:
        _u = _e.get('url', '')
        if _u and _e.get('region'):
            _url_theme[_u] = (_e.get('category', ''), _e.get('region', ''))


def _reclassify_by_url(cat, it):
    """用月库里的 LLM 分类结果覆盖旧桶名。查不到则原样返回。"""
    th_rg = _url_theme.get(item_url(it))
    return bucket(th_rg[0], th_rg[1]) if th_rg else cat


merge_seq = []
seen_url = set()
for cat, it in prev_today + arch_keep:
    url = item_url(it)
    if url in seen_url:
        continue
    seen_url.add(url)
    merge_seq.append((_reclassify_by_url(cat, it), it))

# 2026-10-29 一次性清理：chinania.org.cn 源已禁用且死链已从月库/前端库清除，
# 但现有 index.html 往期区仍残留其卡片（arch_keep 继承自旧 html），
# 此处统一剔除，确保重生成的 index.html 不再渲染该死链。
merge_seq = [(c, it) for c, it in merge_seq if 'chinania.org.cn' not in it]

merge_seq = dedup_same_event(merge_seq)

# ============ 3.5 从累计库回补 30 天窗口 ============
CAT_MAP = dict(LEGACY_BUCKET)
CAT_MAP.update(THEME_BUCKET)
LIB_SKIP = {'矿权交易', '并购与投资'}
_lib_item = partial(_lib_item_raw, cat_map=CAT_MAP)

_lib_pool = []
for _fn in sorted(glob.glob('data/news_????-??.json')):
    try:
        _lib = json.load(open(_fn, encoding='utf-8'))['news']
    except Exception:
        continue
    for _e in _lib:
        if _e.get('category') in LIB_SKIP:
            continue
        _odf = _e.get('orig_date_full', '') or ''
        if _odf < CUTOFF_DT.isoformat():
            continue
        _url = _e.get('url', '')
        if not _url or _url in seen_url:
            continue
        _it = _lib_item(_e)
        if not _it:
            continue
        _lib_pool.append((_odf, _url, _it))
_lib_pool.sort(key=lambda t: t[0], reverse=True)
for _odf, _url, _it in _lib_pool:
    seen_url.add(_url)
    merge_seq.append(_it)
print('library backfill added:', len(_lib_pool))

new_items = [
    # ── 📜 政策与监管 ───────────────────────────────────────────
    (CAT_ZC, ni('https://news.smm.cn/news/OWAF3OHZZUVM6XHLTGPCHYRIAPCHDEYEGZ57R6Y',
                '上海有色网', '12-18',
                '印度尼西亚以《关键矿产目录》强化资源掌控',
                '印尼能源与矿产资源部2026年11月签署新版部长令，以第434.K/MB.01/MEM.B/2026号部长令替代已到期的2023年第296号部长令，将关键矿产目录由47项调整为42项；铪、汞、钯、钌、钍不再列入，镍、铜、锂、钴、石墨、锡、铝土矿和不含钪的稀土继续在列。目录将成为矿权审批、延续、勘查承诺、权利金、国内市场义务及冶炼残渣监管的统一依据，伴生或低品位资源今后或被单独计价、监管和课税。')),

    (CAT_ZC, ni('https://news.smm.cn/news/S4CDNRFSWEAAN4RJULFOWYSTVTZLE7Y546U372A',
                '上海有色网', '12-18',
                '美国对进口电池及储能系统启动232调查 或进一步加征关税',
                '美国商务部依据《1962年贸易扩展法》第232条对进口电池、高性能储能系统及相关零部件启动国家安全调查，范围覆盖正极材料、负极材料、电解液、电芯，以及逆变器、电容器、电池管理系统等；BIS于12月11日发布公开征求意见通知。调查将评估进口来源集中度、外国补贴及国家支持的过剩产能等，结果可能为加征关税或实施进口配额提供依据，但目前尚未宣布新关税措施。')),

    (CAT_ZC, ni('https://news.smm.cn/news/QIC2TO3QAYU7URZESJ27GVH2NQAI4BTVFJE5RYI',
                '上海有色网', '12-17',
                '泰国批准对部分废金属征收50%出口关税',
                '泰国海关厅12月17日表示，泰国内阁已批准对铁、钢、铜、铝废料征收50%的出口关税，旨在保障国内工业原材料供应、减少废料出口并支持本土制造商；新关税自正式公告之日起生效、为期一年，不锈钢废料和其他类型的金属废料不在征收范围内。')),

    # ── 📊 市场与价格 ───────────────────────────────────────────
    (CAT_SC, ni('https://news.smm.cn/news/2GGYD2ILX3BSONLYY6JWDCEP7LYHJPMDR2STCQA',
                '上海有色网', '12-18',
                '花旗：预计2027年铜价将攀升至每吨13,000美元',
                '花旗12月17日表示，基准情景下0—3个月铜价目标为12,000美元/吨，6—12个月为13,000美元/吨，2027年牛市和熊市情景分别为15,500美元/吨和11,000美元/吨；12月17日LME三个月期铜上涨286美元（2.46%）至11,924美元/吨。该行认为2027/2028年全球铜市大致平衡，电气化仍是长期需求驱动，但AI相关增长将在2027年放缓。')),

    (CAT_SC, ni('https://news.smm.cn/news/7T5DYQSHJUV55XMCMOWB2CRFVF6BGSDEIFVM2XY',
                '上海有色网', '12-17',
                '国家统计局：11月精炼铜产量121.90万吨 同比减少1.9%',
                '国家统计局12月17日数据显示，中国11月精炼铜（电解铜）产量为121.90万吨，同比减少1.9%；1—11月累计产量1,370.70万吨，同比增加2.50%。同期11月氧化铝产量844.90万吨、同比增加5.60%，铅产量65.00万吨、同比减少7.80%，锌产量63.20万吨、同比减少3.10%，铝材产量587.80万吨、同比减少0.40%。')),

    (CAT_SC, ni('https://www.mining.com/copper-price-surges-back-above-12000-as-short-sellers-retreat',
                'MINING.COM', '12-18',
                '铜价重返12,000美元上方 空头回补推动单日大涨',
                '受科技股反弹、美元走软及空头回补推动，12月17日纽约Comex 3月期铜盘中一度涨3.8%至5.492美元/磅（约12,108美元/吨），午后报5.482美元/磅、较前一日结算价涨3.6%；LME三个月期铜涨3.2%至12,010美元/吨，创11月27日以来最大单日涨幅。自由港麦克莫兰与南方铜业领涨矿业股，ING称反弹主要由空头回补驱动。',
                orig_title='Copper price surges back above $12,000 as short sellers retreat')),

    (CAT_SC, ni('https://news.smm.cn/news/FPK33K7SAZIV7WYGVZ6AY33RHXYLGSEBESSZ7OI',
                '上海有色网', '12-17',
                '钼精矿年内涨逾44% 钼铁钢招密集落地',
                'SMM数据显示，12月16日45%品位钼精矿均价报5,415元/吨度，较2025年末的3,745元/吨度上涨44.59%；60%钼铁均价342,500元/60基吨，年内涨幅37.83%，当日钢厂集中开标区间33.8万—34万元/吨。供应端国内钼精矿全年产量同比下降5.6%，SMM测算全球下降4.6%，海外智利、秘鲁矿山扰动及进口窗口未开令原料偏紧。')),

    (CAT_SC, ni('https://news.smm.cn/news/D6RVUUKSJ4S66ZSGXUFJOUYJZBG7TZGSMKW7G4Y',
                '上海有色网', '12-17',
                '铜价一度跌至一年低点 Comex铜库存回落至82.3万吨',
                '华尔街见闻称，LME铜价12月15日一度跌至每吨11,490.50美元，创2025年12月12日以来新低，较9月历史高点14,875美元下跌逾22%；Comex铜库存从约45万吨升至峰值83.7万吨后回落至82.3万吨。高盛数据显示，铜期货一年期看跌/看涨偏斜度升至19个月高位，管理基金净多头寸大幅收缩，若美国最终未实施关税，囤积美国的铜可能回流全球市场。')),

    # ── 🏭 行业动态 ─────────────────────────────────────────────
    (CAT_HY, ni('http://static.cninfo.com.cn/finalpage/2026-12-18/1225732150.PDF',
                '巨潮资讯网', '12-18',
                '盛屯矿业披露自有及参股矿山资源量与最新进展',
                '盛屯矿业（600711）12月18日公告披露主要自有及参股矿山资源量、储量、品位与进展：Kalongwe铜钴矿资源量718万吨，含铜16.11万吨、钴2.29万吨；兴安埃玛铅锌矿资源量631.93万吨，含铅13.93万吨、锌37.17万吨；保山恒源鑫茂李家寨铅锌矿资源量1,169.6万吨，含铅31.2058万吨、锌33.9321万吨；贵州华金丫他金矿资源量364.39万吨、金品位3.36克/吨，正与丁马沟矿段及夹缝区整合。')),

    (CAT_HY, ni('http://static.cninfo.com.cn/finalpage/2026-12-16/1225727004.PDF',
                '巨潮资讯网', '12-16',
                '湖南白银：年度计划检修 12月13日起停产至2027年1月20日',
                '湖南白银（002716）公告，为确保生产设备高效、安全运行，公司计划对铅冶炼系统及配套环保、安全装置进行全面检修及必要升级改造，停产检修时间为2026年12月13日至2027年1月20日，具体以实际复产时间为准；本次属年度计划检修，不会对公司本年度生产经营产生影响。')),

    # ── 🔍 找矿成果与勘查技术 ───────────────────────────────────
    (CAT_ZK, ni('https://geoglobal.mnr.gov.cn/zx/kcykf/resources_update/202612/t20261217_10400071.htm',
                '全球矿产资源信息系统', '12-17',
                '澳大利亚孪山金矿资源量大幅增长',
                '据Miningnews.net报道，GBM资源公司在澳大利亚昆士兰德拉蒙德盆地项目的金资源量上升18%至220万盎司；其中孪山项目金资源量120万盎司、金品位1.05克/吨（上升20%），露天采坑探明和推定资源量翻倍至115万盎司。新增20万盎司中17.6万盎司来自报告标准变化（下调边界品位、提高金价假设），2.2万盎司来自新钻探与地质模型；公司计划2027年中完成预可研、2028年中取得环境许可，项目有望年产金10万盎司。')),

    (CAT_ZK, ni('https://geoglobal.mnr.gov.cn/zx/kygs/kygsyj/202612/t20261217_10400072.htm',
                '全球矿产资源信息系统', '12-17',
                '因代沃在布基纳法索金资源量增长',
                '据Mining.com报道，因代沃矿业在布基纳法索的洪德（Houndé）金矿探明和推定资源量由2025年底的264万盎司增至396万盎司，平均品位升至1.85克/吨；文达鲁深部矿床首个推定资源量970万吨、金品位4.25克/吨，含金130万盎司。4.8万多米钻探显示矿体沿走向长750米、平均厚度20米、局部达70米；发现成本14美元/盎司，公司计划2027年一季度公布初步储量估算和预可研。')),

    (CAT_ZK, ni('https://www.mining.com/mining-americas-boosts-gold-rock-resource-17-2',
                'MINING.COM', '12-18',
                'Mining Americas内华达Gold Rock项目金资源量上调17%',
                'Mining Americas（TSX: MAI）将内华达州Gold Rock露天矿指示资源量上调17%，最新估算为2,990万吨、金品位0.49克/吨，含金47万盎司；这是该矿床自2021年以来首次更新资源量，主要因金价上涨下调边界品位。项目位于在产Pan金矿东南约12公里，公司目标2027年下半年投产。',
                orig_title='Mining Americas boosts Gold Rock resource 17%')),

    # ── 🌐 国际矿业动态 ─────────────────────────────────────────
    (CAT_GJ, ni('https://geoglobal.mnr.gov.cn/zx/kydt/zhyw/202612/t20261217_10400069.htm',
                '全球矿产资源信息系统', '12-17',
                '马拉维寄希望于稀土出口换取外汇',
                '据矿业周刊援引路透社报道，澳大利亚林甸资源公司位于马拉维的坎甘昆德（Kangankunde）稀土矿12月7日产出首批独居石精矿，该矿距布兰太尔以北90公里；一期设计年产独居石精矿2万吨，正在建设的二期完工后年产能力将达12万吨。马拉维矿业部长表示希望借关键矿产出口获取外汇，该国三分之二出口收入依赖烟草。')),

    (CAT_GJ, ni('https://geoglobal.mnr.gov.cn/zx/kczygl/zcdt/202612/t20261217_10400070.htm',
                '全球矿产资源信息系统', '12-17',
                '卢旺达矿业委员会负责人遭欧盟制裁',
                '据矿业周刊援引彭博社报道，欧盟12月11日宣布对卢旺达矿业、石油和天然气委员会（MPGB）负责人艾丽丝·乌瓦赛实施制裁，理由是她负责监控卢旺达采矿业和矿产追溯，欧盟指卢旺达利用刚果（金）冲突地区矿产资源；卢旺达与武装组织否认相关指控。欧盟去年已制裁一家卢旺达精炼厂，美国今年也对该厂采取了一系列限制措施。')),

    (CAT_GJ, ni('https://www.mining.com/ivanhoe-shares-rebound-with-copper-price-despite-congo-order-to-scrap-kamoa-kakula-tender',
                'MINING.COM', '12-18',
                '刚果（金）要求取消Kamoa-Kakula露天采矿招标 Ivanhoe股价反弹',
                '据路透社见到的一封12月16日信函，刚果（金）分包监管机构ARSP指出部分投标人利用前台公司规避刚果（金）控股与管理规则，要求Kamoa Copper取消Kamoa-Kakula铜矿露天采矿合同招标并暂停授标，但允许其重新合规招标。Ivanhoe Mines多伦多午盘涨4.3%至6.38加元，市值约91亿加元；Comex 3月期铜涨3.6%至5.48美元/磅。',
                orig_title='Ivanhoe shares rebound with copper price despite Congo order to scrap Kamoa-Kakula tender')),

    (CAT_GJ, ni('https://www.mining.com/codelco-rules-out-closing-chuquicamata-copper-complex',
                'MINING.COM', '12-17',
                'Codelco排除关闭Chuquicamata铜矿综合体的可能',
                '智利国家铜业公司Codelco表示不会关闭Chuquicamata铜矿，正研究49 North与49 East两个扩帮延深方案，选矿厂供矿可能延续至2038年；地下矿目前日均出矿7万吨，仅为原定2026年14万吨目标的一半，2026年矿山计划显示露天开采将于2029年上半年结束。2026年前三季度Chuquicamata铜产量148,600吨，同比下降12.4%。',
                orig_title='Codelco rules out closing Chuquicamata copper complex')),

    (CAT_GJ, ni('https://www.mining.com/utah-backs-great-salt-lake-lithium-project-that-could-double-us-output',
                'MINING.COM', '12-18',
                '犹他州支持大盐湖直接提锂项目 有望使美国锂产量翻倍',
                '犹他州林业、火灾与州属土地管理局与Lilac Solutions子公司Waterleaf Resources签署该州首个采用非蒸发直接提锂（DLE）技术的锂生产权利金协议，支持大盐湖Project Elk项目开发。项目第一阶段计划2028年产5,000吨电池级碳酸锂，二期扩至2万吨/年，可支撑约30吉瓦时电池制造；Lilac曾获美国能源部1亿美元资助，公司称项目有望使美国当前锂产量翻倍。',
                orig_title='Utah backs Great Salt Lake lithium project that could double US output')),

    # ── 💰 并购与投资 ───────────────────────────────────────────
    (CAT_MA, ni('http://static.cninfo.com.cn/finalpage/2026-12-18/1225731761.PDF',
                '巨潮资讯网', '12-18',
                '金岭矿业：拟18,470.41万元协议转让金钢矿业100%股权',
                '金岭矿业（000655）12月18日公告，公司12月17日与新疆中新建能源矿业集团签署协议，拟以18,470.41万元协议转让所持塔什库尔干县金钢矿业有限责任公司100%股权，评估报告已完成国资核准程序。交易已经公司第十届董事会第二十八次会议（临时）审议通过，不构成关联交易及重大资产重组，尚需提交股东会审议并取得双方国资主管部门批准。')),

    (CAT_MA, ni('https://www.mining.com/arca-lands-84-million-carbon-removal-deal-to-turn-quebec-mine-waste-into-climate-solution',
                'MINING.COM', '12-18',
                'Arca获8,400万美元碳去除协议 将魁北克矿山废料变为碳汇',
                '加拿大碳去除技术公司Arca Climate Technologies与Frontier联盟买家签署价值8,400万美元的碳去除承购协议，将在魁北克Thetford Mines前Bell矿建设名为Project AMI的商业工厂，通过加速矿山废料自然矿化每年去除约2.4万吨二氧化碳。Stripe、Shopify、H&amp;M集团、麦肯锡、Workday和Anthropic等承诺2031—2039年购买170,771吨碳去除量，谷歌提供前期资金。',
                orig_title='Arca lands $84 million carbon removal deal to turn Quebec mine waste into climate solution')),

    # ── 💼 矿权交易 ─────────────────────────────────────────────
    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261217_10398187.htm',
                '矿业权市场', '12-16',
                '吉林省临江市砂金沟铜及多金属矿勘查探矿权挂牌出让',
                '吉林省公共资源交易中心受吉林省自然资源厅委托，挂牌出让吉林省临江市砂金沟铜及多金属矿勘查探矿权（公告文号吉公交矿探挂字〔2026〕33号），勘查矿种为铜矿，面积20.7491平方千米，拟出让年限5年，起始价311.0万元，起始出让收益率1.2%，交易保证金300万元；挂牌时间为2027年1月29日至2月19日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261217_10398190.htm',
                '矿业权市场', '12-16',
                '吉林省和龙市土山子西山金及多金属矿勘查探矿权挂牌出让',
                '吉林省公共资源交易中心受吉林省自然资源厅委托，挂牌出让吉林省和龙市土山子西山金及多金属矿勘查探矿权（公告文号吉公交矿探挂字〔2026〕36号），勘查矿种为金矿，面积1.8684平方千米，拟出让年限5年，起始价93.0万元，起始出让收益率2.3%，交易保证金300万元；挂牌时间为2027年1月29日至2月22日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/jggs/jjgs/202612/t20261217_10398162.htm',
                '矿业权市场', '12-16',
                '黑龙江省黑河市陡沟子北山金矿勘查探矿权出让结果公示',
                '黑龙江省自然资源厅公示黑河市陡沟子北山金矿勘查探矿权出让结果（黑自然交示字〔2026〕042号），竞得人为黑龙江中金黄金矿业有限公司，成交时间2026年12月7日，成交价418.0万元；该探矿权勘查矿种为金矿，面积20.4684平方千米，勘查工作程度为普查，拟出让年限5年，起始价123.0万元，出让收益率2.3%，公示期2026年12月16日至12月29日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/jggs/jjgs/202612/t20261217_10398165.htm',
                '矿业权市场', '12-16',
                '江西省赣州市南康区天子地铌钽矿勘查探矿权出让成交结果公示',
                '江西省自然资源厅公示赣州市南康区天子地铌钽矿勘查探矿权出让成交结果（赣探矿交易公示〔2026〕44号），竞得人为江西雨晨矿业管理有限公司，成交时间2026年12月15日，成交价5.88万元；该探矿权勘查矿种为铌钽矿，面积1.7800平方千米，勘查工作程度为草根阶段，拟出让年限5年，起始价5.88万元，出让收益率1.4%，公示期2026年12月16日至12月30日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261217_10398192.htm',
                '矿业权市场', '12-16',
                '福建省武平县何屋矿区铜多金属矿探矿权公开拍卖出让',
                '武平县自然资源局受福建省自然资源厅委托，以拍卖方式公开出让福建省武平县何屋矿区铜多金属矿探矿权（公告文号武自然告字〔2026〕20号），勘查矿种为铜矿，位于龙岩市武平县武东镇、中堡镇，面积4.4493平方千米，勘查工作程度为普查，拟出让年限5年，起始价26.6958万元，起始出让收益率1.2%，竞买保证金50万元；拍卖时间为2027年1月31日。')),
]

# ============ 并购关键词重归类 ============

CAT_MA2 = CAT_MA
_reclassify_ma = partial(_reclassify_ma_raw, cat_ma=CAT_MA2, ma_require=MA_REQUIRE)

unique_new = []
new_seen_url = set()
for cat, it in new_items:
    url = item_url(it)
    if url in new_seen_url:
        continue
    new_seen_url.add(url)
    unique_new.append((_reclassify_ma(_reclassify_by_url(cat, it), it), it))
new_items = unique_new

# —— 分桶 PIN（按内容口径：勘查成果属 🔍、政策属 📜、企业事故/产能属 🏭，勿被 _reclassify_ma 依「投资」二字拉到 💰）——
_PIN_CAT = [
    ('印度尼西亚', CAT_ZC),
    ('232调查', CAT_ZC),
    ('泰国批准', CAT_ZC),
    ('花旗', CAT_SC),
    ('国家统计局', CAT_SC),
    ('Copper price surges', CAT_SC),
    ('钼精矿', CAT_SC),
    ('铜价一度跌至一年低点', CAT_SC),
    ('盛屯矿业', CAT_HY),
    ('湖南白银', CAT_HY),
    ('孪山金矿', CAT_ZK),
    ('因代沃', CAT_ZK),
    ('Gold Rock', CAT_ZK),
    ('马拉维', CAT_GJ),
    ('卢旺达', CAT_GJ),
    ('Kamoa-Kakula', CAT_GJ),
    ('Chuquicamata', CAT_GJ),
    ('Great Salt Lake', CAT_GJ),
    ('金岭矿业', CAT_MA),
    ('Arca', CAT_MA),
    ('砂金沟', CAT_KQ),
    ('土山子西山', CAT_KQ),
    ('陡沟子北山', CAT_KQ),
    ('天子地铌钽', CAT_KQ),
    ('何屋矿区', CAT_KQ),
]


def _pin_cat(title, cat):
    for _kw, _c in _PIN_CAT:
        if _kw in (title or ''):
            return _c
    return cat


new_items = [(_pin_cat(item_title(_it), _c), _it) for _c, _it in new_items]

merge_seq = [x for x in merge_seq if item_url(x[1]) not in new_seen_url]
merge_seq = dedup_same_event(merge_seq)

# ============ 3.6 数字落地校验（复用 verify_numbers） ============
# 2026-10-25 A03：严格模式下校验失败/校验器故障必须非零退出、不写正式产物
# （旧实现吞异常后继续 → strict 守门形同虚设）。分类见 generate_site.py 同段注释。
_STRICT_NUM = os.environ.get('VERIFY_NUMBERS_STRICT') == '1'
try:
    from verify_numbers import verify_new_items
    _num_issues = verify_new_items(new_items, REPORT, strict=_STRICT_NUM)
    if _num_issues:
        print('[num-warn] 共 %d 条摘要存在数字未在源文找到，请人工核对' % len(_num_issues))
except AssertionError as _e:
    if _STRICT_NUM:
        print('[verify_numbers] 严格模式：数字落地校验未通过，终止生成（不写 index.html）：%s' % _e)
        sys.exit(1)
    print('[num-warn] %s' % _e)
except Exception as _e:
    if _STRICT_NUM:
        print('[verify_numbers] 严格模式：数字校验器故障，终止生成（不写 index.html）：%s' % _e)
        sys.exit(1)
    print('[verify_numbers] 警告：数字校验未执行（工具故障）：%s' % _e)
_new_titles = [item_title(it) for _c, it in new_items]
if _new_titles:
    merge_seq = [x for x in merge_seq
                 if not any(same_event(item_title(x[1]), _t) for _t in _new_titles)]
for _i in range(len(new_items)):
    for _j in range(_i + 1, len(new_items)):
        if same_event(item_title(new_items[_i][1]), item_title(new_items[_j][1])):
            print('[warn] 今日新增内部疑似同事件重复: %s <-> %s'
                  % (item_title(new_items[_i][1])[:40], item_title(new_items[_j][1])[:40]))

arch_groups = render_cat_groups(merge_seq, mark_new=False)
today_groups = render_cat_groups(new_items, mark_new=True)

# ============ 5. 拼装新区 ============
n_today = len(new_items)
arch_n = len(merge_seq)
all_n = n_today + arch_n

new_today_block = ('<!-- ==================== 今日新增（%s 抓取） ==================== -->\n' % GRAB +
                   '<div class="section" id="todaySection">\n'
                   '<div class="section-title today"><span class="icon">🔥</span> 今日新增（%s 抓取）<span class="news-count" id="todayCount">%d条</span></div>\n'
                   % (GRAB, n_today) + ''.join(today_groups) + '</div>\n')

new_arch_block = ('<!-- ==================== 往期内容 ==================== -->\n'
                  '<div class="section" id="archiveSection">\n'
                  '<div class="section-title"><span class="icon">📰</span> 往期内容（滚动保留最近30天）'
                  '<span class="news-count" id="archiveCount">%d条</span></div>\n'
                  '<div class="fold-toggle" id="foldToggle" style="display:none" onclick="toggleOldFold()">▸ 展开更早内容</div>\n'
                  % arch_n + ''.join(arch_groups) + '</div>\n')

html = html[:m_today] + new_today_block + new_arch_block + html[i_r:]
html = html.replace('<!-- ==================== 今日新增 ==================== -->', '', 1)

# ============ 6. 更新计数与 AI 提示 ============
html = re.sub(r'id="tocAllCount"[^>]*>\d+<', 'id="tocAllCount">%d<' % all_n, html)
html = re.sub(r'id="tocTodayCount"[^>]*>\d+<', 'id="tocTodayCount">%d<' % n_today, html)
html = re.sub(r'id="tocArchiveCount"[^>]*>\d+<', 'id="tocArchiveCount">%d<' % arch_n, html)
html = re.sub(r'今日 \d+ 条新闻的智能解读', '今日 %d 条新闻的智能解读' % n_today, html)

# ============ 7. div 收支自检 ============
_body = re.sub(r'(?is)<(script|style)[^>]*>.*?</\1>', '', html)
_open = len(re.findall(r'<div\b', _body))
_close = len(re.findall(r'</div>', _body))
assert _open == _close, 'div 收支不平衡: open=%d close=%d' % (_open, _close)

_buf = html.encode('utf-8')
assert len(_buf) > _ORIG_SIZE * 0.9, 'refuse to write suspiciously small index.html: %d bytes (orig %d)' % (len(_buf), _ORIG_SIZE)
with open(SRC + '.tmp', 'w', encoding='utf-8') as f:
    f.write(html)
os.replace(SRC + '.tmp', SRC)

print('OK index.html -> today=%d archive=%d all=%d size=%d div=%d/%d'
      % (n_today, arch_n, all_n, len(html), _open, _close))
