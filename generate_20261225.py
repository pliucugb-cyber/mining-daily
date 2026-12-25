# -*- coding: utf-8 -*-
"""
生成 2026-12-25 矿业资讯速览 index.html（周五）
- 12-24 的「今日新增」滚入「往期内容」（去 NEW 标记、按同类目合并）
- 30 天窗口（ARCHIVE_DAYS=30）回补历史条目
- 换入 12-24/12-25 采集并核实的 24 条（is-new + NEW），更新计数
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

REPORT = '2026-12-25'
GRAB = '2026-12-25'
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
                         r'\g<1>2026年12月25日 星期五', html)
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
    # ── 📜 政策与监管 ──────────────────────────────────────
    (CAT_ZC, ni('https://www.cgs.gov.cn/ywdt/ddyw/202612/t20261224_875016.html',
                '中国地质调查局', '12-24',
                '《中国地质调查局地质调查成果转化管理规定》印发',
                '中国地质调查局印发《地质调查成果转化管理规定》，首次系统规范地质调查成果转化范围、路径与监管，明确找矿靶区、勘查区块、技术方法、数据产品等可依法依规转化，并划清与公益性服务的边界。')),

    (CAT_ZC, ni('https://www.mnr.gov.cn/dt/ywbb/202612/t20261224_2947785.html',
                '自然资源部', '12-24',
                '中国地质科学院建院七十周年座谈会提出建设世界一流地质科技创新高地',
                '中国地质科学院在京召开建院七十周年暨世界一流科研院所建设座谈会，提出聚力深地重大专项、加力推进新一轮找矿突破战略行动，并拓展地热、碳封存、地下水治理等新兴领域。')),

    # ── 📊 市场与价格 ──────────────────────────────────────
    (CAT_SC, ni('https://news.smm.cn/news/VRKF2FQB4EQILDP4FZX7WPOLBXNV2DRNHFSI4CA',
                '上海有色网', '12-25',
                '美元下跌 金属普涨 伦锡纽沪银领涨 伦锌沪锡紧随其后 黑色系弱势运行【隔夜行情】',
                '隔夜内盘基本金属普涨，伦锡、伦锌领涨，沪锡跟涨，仅伦铝、沪铝、沪镍下跌；贵金属走强，COMEX金银收涨；黑色系集体下跌，焦煤、焦炭跌幅居前。')),

    (CAT_SC, ni('https://news.smm.cn/news/WFB5ZXCG4KQO6JKSIDZXN6W22XIROW5SQ7SDELI',
                '上海有色网', '12-24',
                '金属涨跌互现 铂钯跳涨 伦铜锡、金银涨幅居前 碳酸锂氢氧化锂受挫【SMM日评】',
                '截至日间收盘，国内基本金属涨跌互现，沪铝跌2.68%领跌、沪铜涨0.97%、沪锡涨0.94%；碳酸锂跌4.52%、氢氧化锂跌4.46%；氧化铝、铸造铝分别跌1.17%、2.88%。')),

    (CAT_SC, ni('https://www.ccmn.cn/news/ZX003/202612/704eae8937dc424183c36a28a568d8f9.html',
                '长江有色网', '12-25',
                'LME金属期货多数上涨 伦铝疲软收逾16个月新低',
                '伦铝表现疲弱再跌2.05%，创下逾16个月新低；伦锌三连升，收于五周高位；LME金属期货多数上涨。')),

    (CAT_SC, ni('https://www.ccmn.cn/news/ZX003/202612/a2a5852ae9cd4401af9ab2020c934ac5.html',
                '长江有色网', '12-24',
                '沪铜冲9.2万未站稳：买的是交割货，不是需求',
                '沪铜主力2702合约收于91870元/吨、涨0.97%，盘中最高92110元/吨未能站稳9.2万元；近月合约溢价走高，资金交易以交割货源为主，并非终端需求驱动。')),

    (CAT_SC, ni('https://www.ccmn.cn/news/ZX003/202612/dfead91038be4c84a9d594740fe2eccc.html',
                '长江有色网', '12-24',
                '铂金飙5.49%！贵金属全线反攻，核心PCE三年新高为何压不住金价？',
                '贵金属全线反攻，铂金飙涨5.49%，核心PCE创三年新高仍未能压制金价，金银铂钯齐升，沪银主连涨2.87%、铂主连涨5.49%。')),

    # ── 🏭 行业动态 ──────────────────────────────────────
    (CAT_HY, ni('https://news.smm.cn/news/J3YUAVIJBLHR6JLIS4DVVFE4JTONOD57WMLLXBY',
                '上海有色网', '12-25',
                '【突发】重污染天气干扰内蒙古及宁夏硅锰企业开工 实际对供应影响有多大？',
                '多地发布重污染天气预警，内蒙古、宁夏硅锰企业开工受不同程度影响：内蒙古开工率稳定维持65%以上，宁夏开工率降至约三成，部分企业已停一台矿热炉，日产量受影响约2100吨。')),

    (CAT_HY, ni('http://static.cninfo.com.cn/finalpage/2026-12-25/1225743003.PDF',
                '巨潮资讯网', '12-25',
                '梅雁吉祥：全资子公司嵩溪锑银矿开采方案通过专家组审查',
                '梅雁吉祥公告，全资子公司梅州市梅雁矿业有限公司《嵩溪锑银矿开采方案》通过专家组审查，披露锑银矿开采方案审查进展。')),

    (CAT_HY, ni('http://static.cninfo.com.cn/finalpage/2026-12-25/1225742637.PDF',
                '巨潮资讯网', '12-25',
                '驰宏锌锗：全资子公司及相关当事人收到撤销行政处罚决定书',
                '驰宏锌锗公告，全资子公司及相关当事人收到撤销行政处罚决定书，前期行政处罚事项被依法撤销。')),

    (CAT_HY, ni('http://static.cninfo.com.cn/finalpage/2026-12-24/1225741211.PDF',
                '巨潮资讯网', '12-24',
                '中钨高新：控股股东拟变更 所持股份无偿划转',
                '中钨高新披露提示性公告，控股股东拟发生变更，涉及所持公司股份的无偿划转，具体受让方及划转比例待后续公告披露。')),

    (CAT_HY, ni('http://static.cninfo.com.cn/finalpage/2026-12-25/1225742243.PDF',
                '巨潮资讯网', '12-25',
                '江钨装备：控股股东股权结构变更完成',
                '江钨装备公告，公司控股股东股权结构变更已完成，相关变更手续已办理完毕。')),

    (CAT_HY, ni('https://geoglobal.mnr.gov.cn/zx/kydt/hyyxdt/202612/t20261224_10408863.htm',
                '全球矿产资源信息系统', '12-24',
                '11月份世界粗钢产量同比下降2.4%',
                '11月份世界粗钢产量同比下降2.4%，行业运行数据显示全球粗钢产量延续下滑态势。')),

    # ── 🔍 找矿成果与勘查技术 ───────────────────────────────────
    (CAT_ZK, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=476136',
                '中国有色金属报', '12-24',
                '西北有色地矿集团举办2026年院士专家基层行暨找矿勘查培训会',
                '西北有色地矿集团举办2026年院士专家基层行暨找矿勘查培训会，围绕勘查区“三位一体”找矿预测理论体系、物化探遥感多源地学信息综合研判及异常查证开展专题授课。')),

    (CAT_ZK, ni('https://news.smm.cn/news/M6DRVYYG5EL4VOBMBW4MS4QZHL4R24IJKXOR56Y',
                '上海有色网', '12-23',
                '澳大利亚北领地首山钨矿钻探见富矿',
                '斯特拉金属公司在澳大利亚北领地首山钨矿项目钻探见厚富钨矿，其中特富矿段钨品位达12.3%；公司称尚不能确定矿化边界，计划明年圈定首个资源量。')),

    # ── 🌐 国际矿业动态 ──────────────────────────────────────
    (CAT_GJ, ni('https://www.mining.com/chile-orders-open-ended-halt-of-anglos-los-bronces-mine',
                'MINING.COM', '12-24',
                '智利下令英美资源Los Bronces铜矿无限期停产',
                '智利矿业监管机构Sernageomin下令英美资源集团旗下Los Bronces铜矿继续停产，直至落实酸性废水排入马波乔河后的安全整改要求，命令未设复产日期；此前已实施10天停产。',
                orig_title="Chile orders open-ended halt of Anglo's Los Bronces mine")),

    # ── 💰 并购与投资 ──────────────────────────────────────
    (CAT_MA, ni('http://static.cninfo.com.cn/finalpage/2026-12-25/1225743860.PDF',
                '巨潮资讯网', '12-25',
                '华友钴业：子公司拟收购境外公司',
                '华友钴业公告，公司子公司拟收购境外公司，本次交易尚处提示性公告阶段，具体标的、交易对价及股权比例待后续披露。')),

    # ── 💼 矿权交易 ──────────────────────────────────────
    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/ckq/202612/t20261225_10410466.htm',
                '矿业权市场', '12-25',
                '山西省蒲县、尧都区豹子沟-东泰鑫源-金辛达煤矿间夹缝区块煤炭采矿权挂牌出让公告',
                '山西省自然资源厅挂牌出让临汾市蒲县、尧都区豹子沟-东泰鑫源-金辛达煤矿间夹缝区块煤炭采矿权，面积0.8481平方千米，资源量630万吨，拟出让年限20年，起始价28万元，出让收益率2.4%，公示期2026年12月25日至2027年1月8日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/xycrgs/tkq/202612/t20261225_10410492.htm',
                '矿业权市场', '12-25',
                '关于协议出让东乌珠穆沁旗巴彦都兰铜矿垂直投影范围深部、上部探矿权的公示',
                '锡林郭勒盟自然资源局协议出让东乌珠穆沁旗巴彦都兰铜矿垂直投影范围深部、上部探矿权，受让人为锡林郭勒盟同仁矿业有限责任公司，勘查矿种铜矿，面积0.6719平方千米，公示期2026年12月25日至2027年1月8日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/xycrgs/tkq/202612/t20261225_10410491.htm',
                '矿业权市场', '12-25',
                '关于协议出让东乌珠穆沁旗小坝梁矿业有限公司采矿权垂直投影范围深部、上部探矿权的公示',
                '锡林郭勒盟自然资源局协议出让东乌珠穆沁旗小坝梁矿业有限公司采矿权垂直投影范围深部、上部探矿权，受让人为东乌珠穆沁旗小坝梁矿业有限公司，勘查矿种铜矿，面积1.4395平方千米，公示期2026年12月25日至2027年1月8日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/tkzrgs/202612/t20261225_10410446.htm',
                '矿业权市场', '12-25',
                '内蒙古自治区巴林左旗大西沟叶腊石矿普查探矿权转让公示',
                '赤峰市自然资源局公示巴林左旗大西沟叶腊石矿普查探矿权转让：转让人浙江优舜矿业有限公司，受让人嘉石矿业（赤峰巴林左旗）有限公司，勘查矿种叶腊石，面积0.1892平方千米，转让价格0万元，公示期2026年12月25日至2027年1月12日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/tkzrgs/202612/t20261225_10410447.htm',
                '矿业权市场', '12-25',
                '内蒙古自治区卓资县梨花镇韭菜沟村石门沟岩金矿勘探转让公示',
                '乌兰察布市自然资源局公示卓资县梨花镇韭菜沟村石门沟岩金矿勘探探矿权转让：转让人乌兰察布市兴隆矿业有限公司，受让人内蒙古中烨资源有限公司，勘查矿种金矿，面积1.9251平方千米，转让价格100万元，公示期2026年12月25日至2027年1月11日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/ckzrgs/202612/t20261225_10410444.htm',
                '矿业权市场', '12-25',
                '浙江优舜矿业有限公司巴林左旗大西沟矿区叶腊石矿采矿权转让公示',
                '赤峰市自然资源局公示巴林左旗大西沟矿区叶腊石矿采矿权转让：转让人浙江优舜矿业有限公司，受让人嘉石矿业（赤峰巴林左旗）有限公司，面积0.2267平方千米，资源储量99万吨，转让价格1254.15万元，公示期2026年12月25日至2027年1月12日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/jggs/jjgs/202612/t20261224_10407361.htm',
                '矿业权市场', '12-24',
                '内蒙古多伦县滦源镇三道沟村地热资源勘查探矿权挂牌出让结果公告',
                '锡林郭勒盟公共资源交易中心公告，内蒙古多伦县滦源镇三道沟村地热资源勘查探矿权挂牌出让由内蒙古三优农牧业科技发展有限公司竞得，成交价10万元，勘查矿种地热，面积2平方千米，出让年限5年，公示期2026年12月24日至2027年1月8日。')),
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
    ('地质调查成果转化', CAT_ZC),
    ('科学院建院', CAT_ZC),
    ('隔夜行情', CAT_SC),
    ('SMM日评', CAT_SC),
    ('LME金属期货', CAT_SC),
    ('沪铜冲9.2万', CAT_SC),
    ('铂金飙5.49', CAT_SC),
    ('硅锰企业开工', CAT_HY),
    ('梅雁吉祥', CAT_HY),
    ('驰宏锌锗', CAT_HY),
    ('中钨高新', CAT_HY),
    ('江钨装备', CAT_HY),
    ('世界粗钢产量', CAT_HY),
    ('找矿勘查培训会', CAT_ZK),
    ('首山钨矿', CAT_ZK),
    ('Los Bronces', CAT_GJ),
    ('华友钴业', CAT_MA),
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
