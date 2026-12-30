# -*- coding: utf-8 -*-
"""
生成 2026-12-30 矿业资讯速览 index.html（周三）
- 12-28 的「今日新增」滚入「往期内容」（去 NEW 标记、按同类目合并）
- 30 天窗口（ARCHIVE_DAYS=30）回补历史条目
- 换入 12-29/12-30 采集并核实的 19 条（is-new + NEW），更新计数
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

REPORT = '2026-12-30'
GRAB = '2026-12-30'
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
                         r'\g<1>2026年12月30日 星期三', html)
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
    # ── 📊 市场与价格 ──────────────────────────────────────
    (CAT_SC, ni('https://news.smm.cn/news/SHELBK2MY5AO6NYTEMLIO2OPPE3W6UB73JAS4FY',
                '上海有色网', '12-29',
                '金属多飘绿 伦沪锡重挫 多晶硅、伦铝、沪铜跌幅居前 铂钯纽银齐升【SMM日评】',
                '12月29日日间收盘内盘基本金属普跌，沪锡跌5.4%领跌、沪铜跌1.67%、沪铝跌1.6%，沪镍涨0.3%；外盘伦锡跌5.68%、伦铝跌2.82%；COMEX黄金涨0.71%、白银涨1.84%，铂主连涨2.45%。')),

    (CAT_SC, ni('https://news.smm.cn/news/CZKPK463SONZO3HSSSGHG7GOIPSKMZKYPZRY44Y',
                '上海有色网', '12-30',
                '沪铜库存下降五成',
                '上期所数据显示，12月25日当周沪铜库存减少50.66%至19,493吨，降至逾十七年新低；国际铜库存减少1131吨至3971吨，LME铜库存350,750吨，纽铜库存805,059短吨。')),

    (CAT_SC, ni('https://www.ccmn.cn/news/ZX018/202612/6faef97547984a1383190299cb864d61.html',
                '长江有色网', '12-29',
                '铜精矿 TC 持续回升！假期扰动带来边际修复，矿端紧平衡格局不变',
                '近期铜精矿加工费TC/RC延续自11月中旬以来回升走势，上周再度上行，但现货报价分化明显，负值加工费现状尚未根本改善，全球铜矿供应偏紧仍是核心矛盾。')),

    # ── 📜 政策与监管 ──────────────────────────────────────
    (CAT_ZC, ni('https://news.smm.cn/news/PIUAOB7LEAD2DLUSENTKHIQTVU6SEYIHS7AV2JI',
                '上海有色网', '12-30',
                'SMM解读2027年关税调整方案：哪些金属将受影响？【SMM专题】',
                '国务院关税税则委员会发布《2027年关税调整方案》，自2027年1月1日起实施，对936项商品实施低于最惠国税率的进口暂定税率，降低天青石、含铌铁合金等矿产资源品进口关税；SMM梳理显示铅锌铬主要商品关税与2026年一致。')),

    # ── 🌐 国际矿业动态 ──────────────────────────────────────
    (CAT_GJ, ni('https://news.smm.cn/news/2HVUHNUAYZEX3GXLHR2WAIFG3OCNBEN2UGHPGBA',
                '上海有色网', '12-30',
                '智利责令英美资源集团清理已停产的Los Bronces矿区泄漏残留物',
                '智利环境监管机构12月28日发布决议，责令英美资源清除Los Bronces铜矿残留受污染溶液并封堵设施，重申停产至1月15日；自11月25日以来已记录至少17起向圣弗朗西斯科河的泄漏事件，最大规模泄漏发生在12月19日。')),

    (CAT_GJ, ni('https://geoglobal.mnr.gov.cn/zx/kczygl/zcdt/202612/t20261229_10415122.htm',
                '全球矿产资源信息系统', '12-29',
                '日本投资23亿美元开采富稀土深海泥',
                '日本计划未来5年投资3700亿日元（23亿美元）开发南鸟岛附近富稀土深海泥，目标2031年实现商业化生产；内阁12月25日批准205.2亿日元用于研发与中试，2027财年将用“地球”号深海钻井船测试沉积物回收与海上排水。')),

    (CAT_GJ, ni('https://geoglobal.mnr.gov.cn/zx/kydt/zhyw/202612/t20261229_10415121.htm',
                '全球矿产资源信息系统', '12-29',
                '普华永道：日本矿产供应链脆弱',
                '普华永道对2100家企业的调查显示，日本在稀土、铜等关键矿产供应链中断问题上更脆弱，日企偏重采购成本而供应多元化落后；约70%-90%海外企业预计未来5年稀土价格上涨，日美德约40%-80%企业稀土储备不足三个月。')),

    (CAT_GJ, ni('https://www.mining.com/peru-smelter-pollution-plaintiffs-secure-150-million-payout-after-two-decade-legal-battle',
                'MINING.COM', '12-29',
                '秘鲁拉奥罗亚冶炼厂污染案原告获1.5亿美元和解金',
                '美国密苏里东区联邦法院批准向秘鲁拉奥罗亚冶炼厂污染案1387名原告分配1.5亿美元和解金；该案源于近二十年的法律诉讼，和解于2026年达成，被告包括Doe Run及其母公司Renco集团和所有者Ira Rennert。',
                orig_title='Peru smelter pollution plaintiffs secure $150 million payout after two-decade legal battle')),

    # ── 🔍 找矿成果与勘查技术 ──────────────────────────────────────
    (CAT_ZK, ni('https://geoglobal.mnr.gov.cn/zx/kcykf/resources_update/202612/t20261229_10415123.htm',
                '全球矿产资源信息系统', '12-29',
                '阿根廷迪亚布利洛斯金矿潜力扩大',
                '亚布拉银资源公司（AbraSilver）初步经济评估显示，阿根廷萨尔塔省迪亚布利洛斯金矿3.84亿美元堆浸扩产可将年均银当量产量提高约44%、全周期新增约50万盎司金当量；项目探明和推定资源量2.32亿吨、银品位33克/吨、金0.34克/吨。')),

    # ── 💰 并购与投资 ──────────────────────────────────────
    (CAT_MA, ni('https://news.smm.cn/news/MSGT722G35WSAWEQY3IBYLVTDBOAUNZK3NTK2RY',
                '上海有色网', '12-29',
                '贵研铂业：拟1.49亿元转让贵研黄金100%股权 增强资源循环利用板块整体竞争力',
                '贵研铂业12月28日晚公告，拟将持有的贵研黄金100%股权以非公开协议方式转让给贵研资源，交易价格约14,901.92万元；转让完成后贵研黄金将成为公司全资孙公司。')),

    (CAT_MA, ni('http://static.cninfo.com.cn/finalpage/2026-12-30/1225755484.PDF',
                '巨潮资讯网', '12-30',
                '国城矿业：拟公开摘牌收购国城锂业25%股权',
                '国城矿业公告称，拟以公开摘牌方式收购控股子公司四川国城锂业25%股权，转让底价27,020.68万元，董事会授权管理层以不超过30,000万元完成交易；交易完成后国城锂业将成为全资子公司。')),

    (CAT_MA, ni('https://static.cninfo.com.cn/finalpage/2026-12-30/1225755784.PDF',
                '巨潮资讯网', '12-30',
                '力勤资源：拟收购境外公司股权并签署《协议备忘录》',
                '力勤资源公告称，公司拟收购境外公司股权并已签署《协议备忘录》，交易标的、对价及后续安排以公告原文为准。')),

    (CAT_MA, ni('https://www.mining.com/eagles-slide-nearly-wipes-out-noble-plains-premium',
                'MINING.COM', '12-29',
                '鹰核能拟约420万美元换股收购Noble Plains铀业',
                'Eagle Nuclear Energy与Noble Plains Uranium签署最终协议，以约420万美元（600万加元）换股收购后者；因Eagle股价周一跌22%至2.775美元，报价每股价值较10月宣布时下降47%，仅较Noble Plains 10月29日收盘价高2.2%。',
                orig_title='Eagle’s slide nearly wipes out Noble Plains premium')),

    # ── 🏭 行业动态 ──────────────────────────────────────
    (CAT_HY, ni('https://news.smm.cn/news/LUMGPUBPKYPHMTZHXOWUNT244E4KNP2RVCGDQYI',
                '上海有色网', '12-29',
                '继亿纬锂能之后 天赐材料再度斩获电解液大单！公司坦言不会对单一客户形成重大依赖',
                '天赐材料公告，子公司天赐（广州）供应链与宁德时代签订采购合作协议，2027年至2029年宁德时代预计采购电解液225万吨，并额外采购六氟磷酸锂；此前公司已与亿纬锂能签订45万吨电解液长期供货协议。')),

    (CAT_HY, ni('http://static.cninfo.com.cn/finalpage/2026-12-29/1225748999.PDF',
                '巨潮资讯网', '12-29',
                '金徽股份：拟5.5亿元投建郭家沟铅锌矿100万吨/年选矿工程',
                '金徽股份公告，拟投资约5.5亿元建设郭家沟铅锌矿100万吨/年选矿工程，项目建设周期15个月；建成后预计新增100万吨/年铅锌矿石处理能力，为后续产能释放提供选矿配套。')),

    # ── 💼 矿权交易 ──────────────────────────────────────
    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261230_10415164.htm',
                '矿业权市场', '12-30',
                '河北省卢龙县银洞峪金多金属矿勘查探矿权拍卖出让公告',
                '秦皇岛市自然资源和规划局以拍卖方式公开出让卢龙县银洞峪金多金属矿勘查探矿权，勘查矿种为金矿，面积1.2400平方千米，勘查程度为普查，起始价7.44万元，出让收益率2.3%，拍卖时间2027年2月17日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261230_10415162.htm',
                '矿业权市场', '12-30',
                '新疆阿克陶县塔西克一带金矿勘查探矿权挂牌出让公告',
                '新疆维吾尔自治区自然资源厅挂牌出让阿克陶县塔西克一带金矿勘查探矿权，面积38.8444平方千米，勘查程度为草根，起始价77.6888万元，出让收益率2.3%，挂牌时间2027年2月19日至3月5日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261230_10415161.htm',
                '矿业权市场', '12-30',
                '新疆若羌县阿依铜矿1区勘查探矿权挂牌出让公告',
                '新疆维吾尔自治区自然资源厅挂牌出让若羌县阿依铜矿1区勘查探矿权，勘查矿种为铜矿，面积15.5907平方千米，勘查程度为草根，起始价31.1814万元，出让收益率1.2%，挂牌时间2027年2月19日至3月5日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/jggs/jjgs/202612/t20261230_10415128.htm',
                '矿业权市场', '12-30',
                '广东省自然资源厅新丰县上磜金多金属矿普查探矿权挂牌出让公示',
                '广东省新丰县上磜金多金属矿普查探矿权出让结果公示，珠海市鑫展瑞恒科技有限公司以100万元竞得，面积23.73平方千米，勘查矿种为金矿，起始价72万元，公示期至2027年1月12日。')),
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
    ('金属多飘绿', CAT_SC),
    ('沪铜库存', CAT_SC),
    ('铜精矿', CAT_SC),
    ('关税调整方案', CAT_ZC),
    ('智利责令', CAT_GJ),
    ('日本投资23亿美元', CAT_GJ),
    ('普华永道', CAT_GJ),
    ('秘鲁拉奥罗亚', CAT_GJ),
    ('迪亚布利洛斯', CAT_ZK),
    ('贵研铂业', CAT_MA),
    ('国城矿业', CAT_MA),
    ('力勤资源', CAT_MA),
    ('Noble Plains', CAT_MA),
    ('天赐材料', CAT_HY),
    ('金徽股份', CAT_HY),
    ('银洞峪', CAT_KQ),
    ('塔西克', CAT_KQ),
    ('阿依铜矿', CAT_KQ),
    ('上磜', CAT_KQ),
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
