# -*- coding: utf-8 -*-
"""
生成 2026-12-31 矿业资讯速览 index.html（周四）
- 12-30 的「今日新增」滚入「往期内容」（去 NEW 标记、按同类目合并）
- 30 天窗口（ARCHIVE_DAYS=30）回补历史条目
- 换入 12-30/12-31 采集并核实的 23 条（is-new + NEW），更新计数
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

REPORT = '2026-12-31'
GRAB = '2026-12-31'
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
                         r'\g<1>2026年12月31日 星期四', html)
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
    (CAT_SC, ni('https://news.smm.cn/news/ALIBIEFLMVV7RBU5WYJNIWQESAHVYXWTHDI32GA',
                '上海有色网', '12-31',
                '期铝跌至18个月最低，此前中东最大铝冶炼厂恢复生产【12月30日LME收盘】',
                '12月30日LME三个月期铝收跌1.73%至2,506美元/吨，创2025年6月以来新低；阿联酋环球铝业年产能150万吨的Al Taweelah冶炼厂已提前恢复全面生产。LME三个月期铜涨0.73%至12,005美元/吨，锡跌2.25%至38,524美元/吨。')),

    (CAT_SC, ni('https://www.ccmn.cn/news/ZX003/202612/b3e34630be08495d9cee501e59765c7e.html',
                '长江有色网', '12-31',
                'Codelco减产两成撞上鹰派纪要：铜价这一夜为何没跟美股一起跌',
                '12月31日凌晨美联储12月会议纪要偏鹰、美股三连跌、油价跌逾3%，有色盘面普跌但铜价逆势收红；沪铜主力报91,850元/吨涨0.42%，LME三个月期铜收11,974美元/吨涨99美元，仍止步1.2万美元下方。')),

    (CAT_SC, ni('https://geoglobal.mnr.gov.cn/zx/kysc/kcpjg/202612/t20261230_10416153.htm',
                '全球矿产资源信息系统', '12-30',
                '国际锡价跌破40000美元/吨关口',
                '周二国际矿产品价格多数下跌，LME锡收于38,800美元/吨、跌7.02%；LME铜收11,872.50美元/吨跌1.10%，铝2,550美元/吨跌1.28%，锌3,627.50美元/吨跌0.45%，镍14,625美元/吨跌1.71%。')),

    (CAT_SC, ni('https://news.smm.cn/news/ZCVL32FEVGO7ALNUWBWRFIV7RJRY3ODPURISVUI',
                '上海有色网', '12-31',
                '镁价年末翘尾重返16000 全年微涨1.59% 后市如何演绎？【SMM分析】',
                '12月30日镁锭9990（府谷、神木）均价16,000元/吨，较前一交易日涨0.63%，较2025年末涨1.59%；大厂集中招标叠加镁厂计划减产，12月累计招标量约3500吨，预计元旦前后价格在16,000元/吨附近整理。')),

    (CAT_SC, ni('https://www.mining.com/gold-prices-to-average-4200-in-2027-easing-by-2030-report',
                'MINING.COM', '12-30',
                'BMI预计2027年黄金均价4,200美元/盎司 2030年前逐步回落',
                '惠誉旗下BMI预测2027年黄金均价4,200美元/盎司，较2026年预估均价下降4.5%；预计美联储2027年1月再加息25个基点，若美伊冲突缓解金价可回升至4,500美元/盎司，局势升级则可能回落至3,000-3,500美元/盎司。',
                orig_title='Gold prices to average $4,200 in 2027, ease by 2030: report')),

    # ── 📜 政策与监管 ──────────────────────────────────────
    (CAT_ZC, ni('https://news.smm.cn/news/PY3QDM22DRWENXP355UYCRH7KBHWC3SW4D2ZAPQ',
                '上海有色网', '12-31',
                '【12.31锂电快讯】工信部等开展汽车、动力电池企业账期管理专题督导调研',
                '工信部会同市场监管总局组织专家赴比亚迪、赛力斯、上汽集团、欣旺达、中创新航等企业开展优化账期管理专题督导调研，督促落实《保障中小企业款项支付条例》，下一步将建立监督检查机制常态化推动。')),

    (CAT_ZC, ni('https://geoglobal.mnr.gov.cn/zx/kczygl/kysf/202612/t20261230_10416150.htm',
                '全球矿产资源信息系统', '12-30',
                '印尼拟对部分矿企征收一项新税费',
                '印度尼西亚财政部发布法令，拟对部分矿企按政府认定总收益（含已缴各项税费、权利金及当年净利润）的60%扣除已缴税款和权利金后征收额外税费；法令即刻生效，具体适用矿企名单由财政部首次确定，印尼为全球最大动力煤、镍和锡出口国。')),

    # ── 🌐 国际矿业动态 ──────────────────────────────────────
    (CAT_GJ, ni('https://geoglobal.mnr.gov.cn/zx/kydt/zhyw/202612/t20261231_10417492.htm',
                '全球矿产资源信息系统', '12-31',
                '古巴局势牵动国际镍钴市场',
                '据Mining.com报道，美国战机袭击古巴首都哈瓦那军事设施后，古巴镍钴供应受关注；USGS数据显示古巴为世界第五大产钴国，2024年出口锌矿石及精矿1.073亿美元，谢里特在莫阿合资企业2025年产镍25,240吨、钴2,728吨。')),

    (CAT_GJ, ni('https://www.mining.com/rare-earth-critical-minerals-most-popular-stories-2026',
                'MINING.COM', '12-30',
                '2026年稀土与关键矿产盘点：美国批准160项矿产交易 总额近400亿美元',
                'MINING.COM盘点2026年稀土与关键矿产热点：美国全年批准160项矿产交易、总额近400亿美元；中国6月对MP Materials和USA Rare Earth实施出口管制；七国集团设定2030年单一国家稀土进口占比不超过60%的目标。',
                orig_title='From dusty lists to $40 billion in deals: Most popular rare earth and critical minerals stories of 2026')),

    (CAT_GJ, ni('https://www.mining.com/op-ed-reko-diq-exposes-the-limits-of-mineral-wealth',
                'MINING.COM', '12-31',
                '评论：Reko Diq项目凸显矿产财富的局限',
                '巴里克矿业巴基斯坦Reko Diq铜金项目12月5日遇袭致8人死亡后暂停运营，12月18日发出不可抗力通知；项目原计划年产铜约24万吨、金29.7万盎司，一期资本开支预估56亿-60亿美元面临上调，原定2028年底投产目标可能推迟。',
                orig_title='Op-Ed: Reko Diq exposes the limits of mineral wealth')),

    # ── 🔍 找矿成果与勘查技术 ──────────────────────────────────────
    (CAT_ZK, ni('https://www.mining.com/fennell-group-eyes-69-million-for-nunavut-gold-hunt',
                'MINING.COM', '12-30',
                'Fennell团队拟筹资6,900万美元重启努纳武特Cullaton Lake金矿勘探',
                'Reunion Gold创始人David Fennell计划通过反向收购Avidian Gold组建Cold Gold Resources，并配套募集6,500万-1亿加元（约4,530万-6,970万美元），重启闲置约40年的Cullaton Lake金矿勘探；项目历史产金约13.2万盎司，计划2027年春季起开展钻探。',
                orig_title='Fennell group eyes $69 million for Nunavut gold hunt')),

    # ── 💰 并购与投资 ──────────────────────────────────────
    (CAT_MA, ni('http://static.cninfo.com.cn/finalpage/2026-12-31/1225760991.PDF',
                '巨潮资讯网', '12-31',
                '海南矿业终止收购丰瑞氟业69.90%股权 原交易作价13.43亿元',
                '海南矿业公告，因交易未获上交所重组委审核通过，决定终止以发行股份及支付现金方式收购洛阳丰瑞氟业69.90%股权并募集配套资金事项，原交易作价134,269万元；公司承诺自公告披露起1个月内不再筹划重大资产重组。')),

    # ── 🏭 行业动态 ──────────────────────────────────────
    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=476266',
                '中国有色金属报', '12-30',
                '2026年度中国矿业大事盘点',
                '中国矿业联合会从国际合作、找矿突破、矿业政策、绿色矿业、科技创新、投资并购六方面盘点2026年中国矿业大事，包括中非矿业合作四点主张、天津《矿业绿色发展天津宣言》以及新一轮找矿突破战略行动年度进展。')),

    (CAT_HY, ni('https://geoglobal.mnr.gov.cn/zx/kcykf/kfjs/202612/t20261230_10416152.htm',
                '全球矿产资源信息系统', '12-30',
                '乌兹别克斯坦穆龙套金矿建设新炼厂',
                '乌兹别克斯坦纳沃伊矿业公司启动穆龙套金矿新加工厂建设，预计投资7.3亿美元，一期年处理低品位矿石2000万吨、2030年前提升至3000万吨/年；该投资为约30亿美元扩建计划的一部分，目标2030年年产黄金超400万盎司。')),

    # ── 💼 矿权交易 ──────────────────────────────────────
    (CAT_KQ, ni('http://static.cninfo.com.cn/finalpage/2026-12-31/1225760907.PDF',
                '巨潮资讯网', '12-31',
                '大中矿业：全资子公司取得加达锂矿采矿权证及采矿许可证',
                '大中矿业全资子公司大中新能源取得自然资源部核发的四川阿坝马尔康加达锂矿《不动产权证书（采矿权）》及《采矿许可证》，面积2.2817平方公里，开采规模260万吨/年（约合5万吨碳酸锂），有效期至2047年12月8日；已备案矿石量7,695.90万吨、折碳酸锂当量253.10万吨。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261231_10416184.htm',
                '矿业权市场', '12-31',
                '四川省马尔康市瓦萨金矿勘查探矿权挂牌出让公告',
                '四川省自然资源厅委托挂牌出让马尔康市瓦萨金矿勘查探矿权，面积37.0871平方千米，勘查程度为草根阶段，起始价149万元，出让收益率2.3%，挂牌时间2027年3月4日至18日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261231_10416181.htm',
                '矿业权市场', '12-31',
                '四川省甘洛县特尔莫铅锌矿勘查探矿权挂牌出让公告',
                '四川省自然资源厅挂牌出让甘洛县特尔莫铅锌矿勘查探矿权，面积23.1759平方千米，勘查程度为完成普查，起始价279万元，出让收益率2.3%，挂牌时间2027年3月4日至18日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261231_10416182.htm',
                '矿业权市场', '12-31',
                '四川省马尔康市牙尔珠金矿勘查探矿权挂牌出让公告',
                '四川省自然资源厅挂牌出让马尔康市牙尔珠金矿勘查探矿权，面积49.6577平方千米，勘查程度为草根阶段，起始价199万元，出让收益率2.3%，挂牌时间2027年3月4日至18日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261231_10416183.htm',
                '矿业权市场', '12-31',
                '四川省色达县石龙扎俄金矿勘查探矿权挂牌出让公告',
                '四川省自然资源厅挂牌出让色达县石龙扎俄金矿勘查探矿权，面积16.2633平方千米，勘查程度为完成普查，起始价131万元，出让收益率2.3%，挂牌时间2027年3月4日至18日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/jggs/ckjjgs/202612/t20261231_10416194.htm',
                '矿业权市场', '12-31',
                '大连市普兰店区双塔二矿采矿权挂牌出让成交结果公示',
                '大连市自然资源局公示普兰店区双塔二矿采矿权挂牌出让成交结果，大连鑫峰泰石材以40,571.77万元竞得，起始价40,371.77万元；矿区面积0.5639平方千米，饰面用花岗岩估算资源量4,096.19万立方米，出让年限16年。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/xycrgs/ckq/202612/t20261231_10416189.htm',
                '矿业权市场', '12-31',
                '关于山东黄金西和矿业有限公司大桥金矿上部采矿权协议出让有关信息公示的公告',
                '甘肃省自然资源厅公示，拟以协议方式向山东黄金西和矿业有限公司出让大桥金矿上部采矿权，开采矿种为金矿，开采规模100万吨/年，矿区面积1.30平方千米，开采标高1630米至1003米，公示期至2027年1月14日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/xycrgs/ckq/202612/t20261231_10416188.htm',
                '矿业权市场', '12-31',
                '关于甘肃厚德矿业有限责任公司肃南县吊达坂铅锌矿上部、深部采矿权协议出让有关信息公示的公告',
                '甘肃省自然资源厅公示，拟向甘肃厚德矿业有限责任公司协议出让肃南县吊达坂铅锌矿上部、深部采矿权，开采矿种为铅矿、锌矿，开采规模10万吨/年，面积0.925平方千米，开采标高4085米至3350米，公示期至2027年1月14日。')),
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
    ('期铝跌至18个月', CAT_SC),
    ('Codelco', CAT_SC),
    ('国际锡价', CAT_SC),
    ('镁价年末翘尾', CAT_SC),
    ('BMI预计2027', CAT_SC),
    ('账期管理', CAT_ZC),
    ('印尼拟对部分矿企', CAT_ZC),
    ('古巴局势', CAT_GJ),
    ('稀土与关键矿产', CAT_GJ),
    ('Reko Diq', CAT_GJ),
    ('Cullaton', CAT_ZK),
    ('海南矿业', CAT_MA),
    ('中国矿业大事盘点', CAT_HY),
    ('穆龙套', CAT_HY),
    ('加达锂矿', CAT_KQ),
    ('瓦萨', CAT_KQ),
    ('特尔莫', CAT_KQ),
    ('牙尔珠', CAT_KQ),
    ('石龙扎俄', CAT_KQ),
    ('双塔二矿', CAT_KQ),
    ('大桥金矿', CAT_KQ),
    ('吊达坂', CAT_KQ),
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
