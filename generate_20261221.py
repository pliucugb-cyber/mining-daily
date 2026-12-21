# -*- coding: utf-8 -*-
"""
生成 2026-12-21 矿业资讯速览 index.html（周一）
- 12-18 的「今日新增」滚入「往期内容」（去 NEW 标记、按同类目合并）
- 30 天窗口（ARCHIVE_DAYS=30）回补历史条目
- 换入 12-18/12-19 采集并核实的 21 条（is-new + NEW），更新计数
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

REPORT = '2026-12-21'
GRAB = '2026-12-21'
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
                         r'\g<1>2026年12月21日 星期一', html)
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
    (CAT_ZC, ni('https://geoglobal.mnr.gov.cn/zx/kczygl/zcdt/202612/t20261221_10403554.htm',
                '全球矿产资源信息系统', '12-21',
                '巴墨加三国扩大关键矿产合作',
                '据BNAmericas网站报道，巴西、墨西哥和加拿大计划扩大关键矿产合作，G20会议期间三国领导人分别会晤并商议建立多领域合作联盟。巴西政府称，合作将关键矿产列为重点领域之一，内容包括构建互利共赢的供应链、推广负责任采矿、加强环境保护与技术交流；巴西总统卢拉表示，三国部长将制定工作计划，并将于2027年再次会晤。')),

    (CAT_ZC, ni('https://news.smm.cn/news/B2UFB4VVBN35AJOCNFXUYRB42KULEAJ5SWMHTHY',
                '上海有色网', '12-19',
                '加拿大对含俄罗斯钢铝的进口产品加征25%附加税',
                '加拿大财政部12月18日公布，自2026年12月17日起对部分非美国进口产品加征25%附加税，其中包括含有在俄罗斯熔炼并浇铸的钢、或在俄罗斯冶炼并铸造的铝的产品。附加税按钢的初次熔炼和浇铸地或铝的冶炼和铸造地判定，而非最终出口国，第三国加工不能免除；累计完税价格低于5,000加元的进口及来自美国的进口继续豁免。')),

    # ── 📊 市场与价格 ───────────────────────────────────────────
    (CAT_SC, ni('https://geoglobal.mnr.gov.cn/zx/kysc/kcpjg/202612/t20261221_10403557.htm',
                '全球矿产资源信息系统', '12-21',
                '上周五国际矿产品价格多数下跌 LME锌涨1.09%',
                '上周五（18日）国际矿产品价格多数下跌，原油及部分有色金属价格上涨。WTI原油收于81.04美元/桶、涨0.51%，布伦特原油收于88.26美元/桶、涨0.85%；LME铜收于11,974.50美元/吨、跌0.38%，铝收于2,740.5美元/吨、涨0.15%，锌收于3,563.50美元/吨、涨1.09%，锡收于41,375美元/吨、跌0.61%；纽约黄金收于3,654.5美元/盎司、跌1.06%。')),

    (CAT_SC, ni('https://news.smm.cn/news/3ZLYN2W7TOM6Z5LCFWZZMJ54DUORJ7BHA5XUKGA',
                '上海有色网', '12-21',
                '情绪面偏暖 沪锡小幅走高',
                '12月21日沪锡主力合约收报322,180元/吨，较上一交易日上涨1.75%。SMM SHFE市场收盘评论指出，市场情绪面偏暖，沪锡小幅走高；现货端畏高情绪仍在，整体交投相对谨慎。')),

    (CAT_SC, ni('https://news.smm.cn/news/BKECP5V7HJX3XOPVZIXTCNKN2CMNWA5V2H34G2Y',
                '上海有色网', '12-21',
                '沪铜继续企稳 国内社库明显去化',
                'SMM 12月21日SHFE市场收盘评论显示，沪铜继续企稳，国内社会库存明显去化。当日沪铜主力合约收报92,220元/吨，较上一交易日微跌0.73%，国内库存去化对铜价形成支撑。')),

    (CAT_SC, ni('https://www.ccmn.cn/news/ZX003/202612/e8bb56681c03427d82a986c2157d29e4.html',
                '长江有色网', '12-21',
                '长江现货铜价四连涨累计超4,900元 线缆业年末迎高升水大考',
                '12月21日长江现货1#铜均价报97,630元/吨，单日上涨近1,390元，现货升水均价3,120元/吨、单日上调120元。长江铜价自12月16日至21日连涨4个交易日，累计上涨超4,900元，矿端谈判、冶炼减产与跨洋回流交织，铜占成本六至八成的线缆业面临年末高升水考验。')),

    (CAT_SC, ni('https://www.ccmn.cn/news/ZX003/202612/e219f5be00c14cc9a2f1f162ccc12b02.html',
                '长江有色网', '12-21',
                '低库存托底复产潮压顶 铝价站在一万九路口',
                '12月21日长江现货A00铝均价报19,840元/吨、下跌100元，沪铝主力AL2702收于19,025元/吨。现货价格较11月20日的22,340元/吨累计下调2,500元、跌幅约11.2%；低库存与中东复产并存，铝价在19,000元/吨关口博弈近端偏紧能否抵消远端宽松。')),

    # ── 🏭 行业动态 ─────────────────────────────────────────────
    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=476094',
                '中国有色金属报', '12-21',
                '第26次金川科技攻关大会召开 聚焦镍钴高端材料创新',
                '12月19日，由中国有色金属工业协会、金川集团股份有限公司主办的第26次金川科技攻关大会在甘肃兰州召开，主题为“推动科技创新与产业创新深度融合，加速培育新质生产力”。大会聚焦镍钴高端合金、高纯金属及特种功能材料等关键品种，推动产学研协同与关键技术攻关，多名两院院士出席。')),

    (CAT_HY, ni('http://static.cninfo.com.cn/finalpage/2026-12-21/1225736748.PDF',
                '巨潮资讯网', '12-21',
                '铜冠矿建预中标中色卢安夏新矿二期工程 投标报价1.73亿美元',
                '铜冠矿建（920019）12月21日公告，子公司铜冠矿建（赞比亚）有限公司为中色卢安夏新矿项目（二期）井巷建安、地表建安及采矿工程（标段二）第一中标候选人，投标报价17,294.68万美元（约1.73亿美元，不含税、含暂列金），计划工期1,460日历天。该项目尚处中标候选人公示期，最终中标及合同金额存在不确定性。')),

    # ── 🔍 找矿成果与勘查技术 ───────────────────────────────────
    (CAT_ZK, ni('https://geoglobal.mnr.gov.cn/zx/kcykf/ztjz/202612/t20261221_10403555.htm',
                '全球矿产资源信息系统', '12-21',
                '美国博尔德达什铜镍探区取得新发现',
                '塔隆金属公司（Talon Metals）在密歇根州的博尔德达什东探区26BD0051孔在237.4米深处见矿5.83米，镍品位2.74%、铜0.90%，并伴生钴、铂、钯和金。该发现位于伊戈尔矿山西北约13公里，公司称可依托现有采选基础设施推进铜镍项目；另一孔26BD0047在146.7米深处见矿12.3米，镍品位0.78%、铜0.55%。')),

    # ── 🌐 国际矿业动态 ─────────────────────────────────────────
    (CAT_GJ, ni('https://news.smm.cn/news/YD2V2BYGMUVP5Z22GJNC2UA7SQMBKIV2GMSP2IQ',
                '上海有色网', '12-19',
                '智利要求英美资源集团暂停Los Bronces铜矿运营10天',
                '智利环境监管局12月19日宣布，经第二环境法院批准，责令英美资源集团旗下Los Bronces铜矿停产10天，涉及铜矿开采及相关冶金生产活动。该矿因融雪与电力故障多次发生工艺溶液外排，圣地亚哥部分饮用水处理厂预防性暂停取水；若指控成立，公司可能面临最高1,380万美元罚款，检察机关已启动刑事调查。')),

    (CAT_GJ, ni('https://www.mining.com/power-squeeze-threatens-metals-supply-growth-in-2027',
                'MINING.COM', '12-21',
                '电力瓶颈与投资不足或加剧2027年金属供需缺口',
                'Ninepoint Partners与ABB在2027年展望中指出，多年的矿山投资不足叠加电气化带来的电力竞争，可能进一步拉大2027年金属供需缺口。西方矿企面临审批和建设周期长、矿石品位下降等约束，电力获取正成为新增产能选址与投产的关键变量；Ninepoint预计电气化、机器人、能源安全与国防支出将持续支撑金属需求。',
                orig_title='Power squeeze threatens metals supply growth in 2027')),

    # ── 💰 并购与投资 ───────────────────────────────────────────
    (CAT_MA, ni('http://static.cninfo.com.cn/finalpage/2026-12-19/1225733612.PDF',
                '巨潮资讯网', '12-19',
                '中国五矿要约收购华锡有色事项继续推进',
                '华锡有色（600301）12月19日公告，公司12月18日收到中国五矿关于要约收购事项进展情况的函。中国五矿拟以现金或现金与非现金资产组合增资广西关键金属集团取得其51%股权并实施控制，从而间接持有华锡有色权益超过已发行股份的30%，触发全面要约收购；交易尚需股东会审议、经营者集中审查及国资审批，存在不确定性。')),

    # ── 💼 矿权交易 ─────────────────────────────────────────────
    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261219_10401550.htm',
                '矿业权市场', '12-19',
                '安徽铜陵五马山锌铅矿勘查探矿权挂牌出让 面积1.3394平方千米',
                '安徽省自然资源厅以挂牌方式出让安徽省铜陵市五马山锌铅矿勘查探矿权（皖探出公告〔2026〕6号），勘查矿种为锌矿，矿区位于铜陵市义安区钟鸣镇，面积1.3394平方千米。公告发布时间为2026年12月18日，交易平台为安徽合肥公共资源交易中心。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/ckq/202612/t20261219_10401541.htm',
                '矿业权市场', '12-19',
                '湖北大冶风亭矿区陶瓷土矿采矿权第二次网上挂牌出让',
                '大冶市自然资源和规划局委托大冶市公共资源交易中心以网上挂牌方式第二次出让湖北省大冶市风亭矿区陶瓷土矿采矿权（冶矿网挂〔2026〕1号），开采矿种为陶瓷土，矿区位于大冶市灵乡镇，面积0.1092平方千米。公告发布时间为2026年12月18日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/xycrgs/tkq/202612/t20261219_10401565.htm',
                '矿业权市场', '12-19',
                '新疆奇台县苏吉泉鸽子窝金矿空白区勘查探矿权协议出让公示',
                '新疆维吾尔自治区自然资源厅公示新疆奇台县苏吉泉鸽子窝金矿空白区勘查探矿权协议出让（XYCR〔2026〕07号），受让人为奇台县湘玉金矿，勘查矿种为金矿，面积0.0317平方千米。公示期为2026年12月21日至2027年1月4日，出让理由为利用原有生产系统勘查开采周边零星分散资源或夹缝区域。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/ckzrgs/202612/t20261218_10400074.htm',
                '矿业权市场', '12-18',
                '柳河县罗通山采矿权转让公示 面积0.3729平方千米',
                '柳河县自然资源局公示柳河县罗通山矿产资源开发有限公司采矿权转让（柳县自然采转公示〔2026〕4号），受让人为吉林省玖创建筑工程有限公司，开采矿种为火山渣，矿区面积0.3729平方千米，采矿权证号C2205002010127110087786，有效期2018年12月31日至2028年12月31日。')),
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
    ('巴墨加', CAT_ZC),
    ('加拿大对含俄罗斯钢铝', CAT_ZC),
    ('国际矿产品价格', CAT_SC),
    ('沪锡小幅走高', CAT_SC),
    ('沪铜继续企稳', CAT_SC),
    ('铜价四连涨', CAT_SC),
    ('铝价站在一万九', CAT_SC),
    ('金川科技攻关', CAT_HY),
    ('铜冠矿建', CAT_HY),
    ('博尔德达什', CAT_ZK),
    ('Los Bronces', CAT_GJ),
    ('电力瓶颈', CAT_GJ),
    ('华锡有色', CAT_MA),
    ('五马山', CAT_KQ),
    ('风亭矿区', CAT_KQ),
    ('鸽子窝', CAT_KQ),
    ('罗通山', CAT_KQ),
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
