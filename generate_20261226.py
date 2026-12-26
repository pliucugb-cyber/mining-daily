# -*- coding: utf-8 -*-
"""
生成 2026-12-26 矿业资讯速览 index.html（周六）
- 12-25 的「今日新增」滚入「往期内容」（去 NEW 标记、按同类目合并）
- 30 天窗口（ARCHIVE_DAYS=30）回补历史条目
- 换入 12-25/12-26 采集并核实的 21 条（is-new + NEW），更新计数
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

REPORT = '2026-12-26'
GRAB = '2026-12-26'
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
                         r'\g<1>2026年12月26日 星期六', html)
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
    (CAT_ZC, ni('https://news.smm.cn/news/6JNXISH2QBS54N4B42VQ7PKELN56HZ7RYGMIZGA',
                '上海有色网', '12-25',
                '津巴布韦或将推迟锂精矿出口禁令 并向生产商发放出口配额',
                '据路透社报道，津巴布韦可能推迟原定2027年1月1日实施的锂精矿出口禁令，继续向在建本地加工设施的生产商发放出口配额；矿企申请推迟9个月，政府将按项目进展评估延长。目前仅华友钴业硫酸锂工厂投产，中矿资源、雅化预计2027年7月前建成。')),

    (CAT_ZC, ni('https://news.smm.cn/news/G56KTSIJWRMOWMRWE5D5SKKXO22SWX57BAMYZMA',
                '上海有色网', '12-24',
                '欧盟对华硅锰钢丝作出反倾销终裁',
                '欧盟委员会对原产于中国的硅锰钢丝作出反倾销肯定性终裁，常州运河焊材适用75.2%税率，巨力集团102.4%，其他合作企业93.1%，中国其他企业102.4%。')),

    # ── 📊 市场与价格 ──────────────────────────────────────
    (CAT_SC, ni('https://news.smm.cn/news/IYINZ6MTNJHUY2XTNXOIQQNOJ4MCHEBZLDCHEZY',
                '上海有色网', '12-25',
                '内盘金属涨跌互现 沪铜领涨 碳酸锂氢氧化锂重挫 沪铝镍铸造铝跟跌【SMM日评】',
                '截至12月25日日间收盘，内盘基本金属普跌：沪铝跌2.52%、沪镍跌2.78%，沪铜涨1.63%领涨，沪锌涨0.48%，沪铅收平；碳酸锂主连跌5.07%、氢氧化锂跌5.86%；海外圣诞假期LME与COMEX休市。')),

    (CAT_SC, ni('https://news.smm.cn/news/IZIBTHEUPNWMBLJUZTLOVK3AVQOUL2YQRLV5PKQ',
                '上海有色网', '12-26',
                '黄金高点回撤34%、创十三年最惨！但华尔街依然看好：2027年或重返5000美元',
                '金价较1月历史高点回落逾34%、年内跌15%，势创2013年以来最差年度表现；英国《金融时报》调查显示分析师对2027年底金价预测中值约4500美元/盎司，高盛看4650美元、2028年底5600美元，美银、德银、瑞银看5000美元。')),

    (CAT_SC, ni('https://geoglobal.mnr.gov.cn/zx/kysc/kcpjg/202612/t20261225_10411764.htm',
                '全球矿产资源信息系统', '12-25',
                '周四国际金属价格多数上涨',
                '周四国际金属价格多数上涨，LME铜收于12000.81美元/吨涨0.32%，锌3646.16美元/吨涨1.30%，锡41932.60美元/吨涨1.74%，铝2582.46美元/吨跌1.92%；纽约金收3638.46美元/盎司涨0.39%，铂涨2.61%。')),

    # ── 🌐 国际矿业动态 ──────────────────────────────────────
    (CAT_GJ, ni('https://geoglobal.mnr.gov.cn/zx/kczygl/zcdt/202612/t20261225_10411761.htm',
                '全球矿产资源信息系统', '12-25',
                '阿根廷铜产业发展的机遇与挑战',
                '阿根廷矿业部长称今年前10个月矿产品出口额74亿美元、同比增52.5%，全年有望接近100亿美元；目前年产铜仅约480吨，伦丁矿业与必和必拓已批准87亿美元的维库尼亚项目一期，目标下个十年中期年产铜120-160万吨。')),

    (CAT_GJ, ni('https://news.smm.cn/news/2UBR67UIKA322CVK2UM37R5MQVWCDGZNE55I33Q',
                '上海有色网', '12-25',
                '欧洲铝市场在2027年第一季度仍将低迷',
                '欧洲再生铝生产商与贸易商预计2027年一季度市场仍将低迷，需求疲软、能源成本高企及废铝供应不确定持续拖累；当前价格底线约2500欧元/吨，欧洲铝需求较五年前低约20%，压铸厂延长假期停产或进一步削弱需求。')),

    (CAT_GJ, ni('https://news.smm.cn/news/VVQUBQQOOJMPQP3S3R72UM6TPGWS2RWNJZRB6VA',
                '上海有色网', '12-25',
                '部分日本铝买家同意2027年一季度支付125美元/吨的铝升水',
                '四名业内人士称，部分日本铝买家已同意2027年1-3月船货向一家国际生产商支付125美元/吨的铝升水，较当前季度255美元/吨下降51%，为连续第二个季度下降；生产商最初报价195-220美元/吨，其他谈判仍在推进。')),

    # ── 🏭 行业动态 ──────────────────────────────────────
    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=476168',
                '中国有色金属报', '12-25',
                '1—11月份有色金属工业生产总体平稳',
                '中国有色金属工业协会统计，11月规模以上有色金属工业增加值同比实际下降3.7%，十种有色金属产量681.3万吨、同比降2.9%，其中原铝378.7万吨降0.6%；1-11月十种有色金属产量7580.1万吨、同比增长1.5%。')),

    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=476166',
                '中国有色金属报', '12-25',
                '长沙有色院突破铜镍钴复杂物料利用技术',
                '长沙有色冶金设计研究院研发的铜镍钴复杂物料综合利用技术突破多项核心技术，提升铜镍钴低碳清洁冶炼水平与资源利用效率，经中国有色金属工业协会认定整体达到国际领先水平。')),

    # ── 🔍 找矿成果与勘查技术 ───────────────────────────────────
    (CAT_ZK, ni('https://geoglobal.mnr.gov.cn/zx/kcykf/ztjz/202612/t20261225_10411762.htm',
                '全球矿产资源信息系统', '12-25',
                '美国内华达州亚特兰大金矿规模扩大',
                '内华达金业公司在亚特兰大项目斯普雷矿段钻探于6.1米深处见矿10.7米，金品位2.15克/吨、银24.27克/吨，另见矿19.5米、金品位1.28克/吨；项目探明和推定资源量2770万吨、金品位1.14克/吨，含金102万盎司。')),

    # ── 💰 并购与投资 ──────────────────────────────────────
    (CAT_MA, ni('http://static.cninfo.com.cn/finalpage/2026-12-26/1225746853.PDF',
                '巨潮资讯网', '12-26',
                '金岭矿业：转让金钢矿业100%股权获山东省国资委批复',
                '金岭矿业公告，山东省国资委批复同意公司以18,470.41万元协议转让所持塔什库尔干县金钢矿业100%股权，受让方为新疆中新建能源矿业集团；交易尚需公司股东会审议及受让方国资主管部门批准。')),

    (CAT_MA, ni('http://static.cninfo.com.cn/finalpage/2026-12-26/1225745092.PDF',
                '巨潮资讯网', '12-26',
                '红星发展：万山鹏程矿业全部股权及债权第四次挂牌 底价1.005亿元',
                '红星发展公告，公司及所属公司拟以100,546,138.65元为底价在青岛产权交易所第四次公开挂牌转让万山鹏程矿业全部股权及债权，其中股权挂牌价降至16,136,198.88元，债权价格不变。')),

    # ── 💼 矿权交易 ──────────────────────────────────────
    (CAT_KQ, ni('https://ky.mnr.gov.cn/jggs/jjgs/202612/t20261226_10411769.htm',
                '矿业权市场', '12-26',
                '四川省会理市武家沟铜矿勘查探矿权挂牌出让结果公示',
                '四川省公共资源交易服务中心公示，会理市武家沟铜矿勘查探矿权由钢城集团凉山瑞海实业有限公司竞得，面积19.6242平方千米，勘查矿种铜矿，起始价79万元，成交价21079万元，出让收益率1.2%，成交时间2026年12月18日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/jggs/jjgs/202612/t20261226_10411768.htm',
                '矿业权市场', '12-26',
                '四川省甘洛县跑马铝矿勘查探矿权挂牌出让结果公示',
                '四川省公共资源交易服务中心公示，甘洛县跑马铝矿勘查探矿权由甘洛县锦盛酒店有限责任公司竞得，面积14.1997平方千米，勘查矿种铝土矿，起始价57万元，成交价3397万元，出让收益率1.2%。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/jggs/jjgs/202612/t20261226_10411775.htm',
                '矿业权市场', '12-26',
                '四川省峨边县木家锌矿勘查探矿权挂牌出让结果公示',
                '四川省公共资源交易服务中心公示，峨边县木家锌矿勘查探矿权由四川大渡河投资开发集团有限公司竞得，面积33.1565平方千米，勘查矿种锌矿，完成普查，起始价266万元，成交价426万元，出让收益率2.3%。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/jggs/jjgs/202612/t20261226_10411770.htm',
                '矿业权市场', '12-26',
                '四川省盐源县李家沟铜矿勘查探矿权挂牌出让结果公示',
                '四川省公共资源交易服务中心公示，盐源县李家沟铜矿勘查探矿权由四川泰好矿业有限公司竞得，面积13.8641平方千米，勘查矿种铜矿，起始价56万元，成交价126万元，出让收益率1.2%。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/jggs/ckjjgs/202612/t20261226_10411778.htm',
                '矿业权市场', '12-26',
                '清水河县采矿权挂牌出让结果公示',
                '清水河县自然资源局公示，清水河县松树墕矿区建筑用白云岩矿采矿权由内蒙古首屹矿业有限公司竞得，面积1.3213平方千米，查明资源量15131.9万立方米、规模为大型，起始价22627.66万元，成交价23027.66万元。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/ckzrgs/202612/t20261226_10411781.htm',
                '矿业权市场', '12-26',
                '吉安市森源实业发展有限公司高安市桥岭铝土矿协议转让公示',
                '江西省自然资源厅公示，吉安市森源实业发展有限公司将高安市桥岭铝土矿采矿权协议转让给高安市吉源新材料科技发展有限责任公司，面积0.9267平方千米，矿种铝土矿，转让价格200万元，公示期至2027年1月7日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/tkzrgs/202612/t20261226_10411782.htm',
                '矿业权市场', '12-26',
                '江西省上犹县高岽背铜多金属矿详查探矿权转让公示',
                '江西省自然资源厅公示，江西华威矿业有限公司将上犹县高岽背铜多金属矿详查探矿权以80.44万元转让给赣州市海鑫矿业有限公司，勘查矿种铜矿，面积1.344平方千米，转让方式为出售。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/ckzrgs/202612/t20261226_10411779.htm',
                '矿业权市场', '12-26',
                '楚雄州自然资源和规划局关于云南冶金新立钛业有限公司武定高钛渣厂麻栗棵钛矿采矿权转让公示',
                '楚雄州自然资源和规划局公示，云南冶金新立钛业有限公司将武定高钛渣厂麻栗棵钛矿采矿权转让给武定耀诚工贸有限公司，矿种钛矿，面积1.4991平方千米，转让价格610.8万元，公示期至2027年1月11日。')),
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
    ('津巴布韦', CAT_ZC),
    ('硅锰钢丝', CAT_ZC),
    ('SMM日评', CAT_SC),
    ('黄金高点回撤', CAT_SC),
    ('周四国际金属', CAT_SC),
    ('阿根廷铜', CAT_GJ),
    ('欧洲铝市场', CAT_GJ),
    ('日本铝买家', CAT_GJ),
    ('有色金属工业生产', CAT_HY),
    ('长沙有色院', CAT_HY),
    ('亚特兰大金矿', CAT_ZK),
    ('金岭矿业', CAT_MA),
    ('红星发展', CAT_MA),
    ('武家沟', CAT_KQ),
    ('跑马铝矿', CAT_KQ),
    ('木家锌矿', CAT_KQ),
    ('李家沟', CAT_KQ),
    ('清水河县采矿权', CAT_KQ),
    ('桥岭铝土矿', CAT_KQ),
    ('高岽背', CAT_KQ),
    ('麻栗棵', CAT_KQ),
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
