# -*- coding: utf-8 -*-
"""
生成 2026-12-22 矿业资讯速览 index.html（周二）
- 12-21 的「今日新增」滚入「往期内容」（去 NEW 标记、按同类目合并）
- 30 天窗口（ARCHIVE_DAYS=30）回补历史条目
- 换入 12-21/12-22 采集并核实的 33 条（is-new + NEW；12-22 晚间增补 13 条），更新计数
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

REPORT = '2026-12-22'
GRAB = '2026-12-22'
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
                         r'\g<1>2026年12月22日 星期二', html)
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
    (CAT_ZC, ni('https://news.smm.cn/news/TEUIH3AWQ7EYGBH6CRWSIFC7I3KMNDOZGKPFBYY',
                '上海有色网', '12-18',
                '印度继续对涉华铝箔征收反倾销税',
                '2026年12月11日，印度财政部税收局发布第34/2026-Customs(ADD)号通报，接受商工部对原产于或进口自中国、印度尼西亚、马来西亚和泰国厚度不超过80微米铝箔作出的第一次反倾销日落复审肯定性终裁建议，决定继续征收为期5年的反倾销税。中国生产商/出口商江苏中基为506.81美元/吨，上海神火铝箔为398.45美元/吨，江苏丰源铝业为510.24美元/吨，其他中国生产商/出口商为976.99美元/吨。')),

    # ── 📊 市场与价格 ───────────────────────────────────────────
    (CAT_SC, ni('https://www.ccmn.cn/news/ZX003/202612/8ace005bb29446b1aecf8969fdef3b9b.html',
                '长江有色网', '12-22',
                '铜价冲上9.2万后突然“不动了”：智利连环停产，为何只换来夜盘0.4%？',
                '12月21日上期所夜盘21:00开盘至22日01:00收盘，铜价先冲高后回落，夜盘收平约9.18万元/吨，减仓约1400手；日盘沪铜主力借矿端消息涨1.16%、站上9.2万元。伦敦夜盘伦铜电3收约1.20万美元/吨、涨0.35%，盘中最高触及12180美元/吨；长江有色认为这仍是消息驱动的修复，而非趋势反转。')),

    (CAT_SC, ni('https://www.ccmn.cn/news/ZX003/202612/6b378b868b1f4e1eb89543a0e6b43687.html',
                '长江有色网', '12-22',
                'LME金属期货涨跌不一 伦锡三连升报逾半个月高位',
                '12月22日，LME金属期货收盘涨跌不一。伦铝自一周高位回落、收跌1.13%，伦锡则连续第三个交易日上涨，收报逾半个月高位。')),

    (CAT_SC, ni('https://news.smm.cn/news/SMG3FKCMP6Q2BEWUCYA3PSW3BLB2L3ACC5LUXSQ',
                '上海有色网', '12-21',
                '海关总署：中国11月铜矿砂及其精矿进口量同比下降11.09%',
                '海关统计数据在线查询平台显示，中国2026年11月铜矿砂及其精矿进口量为2,245,998.65吨，环比上升3.64%，同比下降11.09%。其中自智利进口591,426.68吨，环比下降11.88%、同比下降16.10%；自秘鲁进口482,849.31吨，环比下降20.30%、同比下降43.35%。11月出口量仅1.30吨，同比下降97.53%。')),

    (CAT_SC, ni('https://news.smm.cn/news/NZJR3ZI7QVSGUF2GZ2TBT3FDLOFGJA2SSAROLWI',
                '上海有色网', '12-21',
                '道富发布2027年黄金展望：基准情景4750美元 牛市情景5500美元',
                '道富投资管理公司发布《2027年黄金展望》，认为尽管货币政策环境趋紧，支撑黄金长期上涨的结构性基础依然稳固。基准情景（概率65%）预计2027年底金价回升至每盎司4000至4750美元，偏空情景（25%概率）为3250至4000美元，乐观情景（10%概率）下若美联储恢复降息，金价有望升至4750至5500美元。')),

    (CAT_SC, ni('https://www.ccmn.cn/news/ZX003/202612/adbc233f6db94f669944783fcdc65ec9.html',
                '长江有色网', '12-21',
                '锂价冲高回落 津巴布韦“禁矿”预期退潮 现货升水扩至1450元',
                '12月21日长江有色网报道，锂价冲高回落，津巴布韦“禁矿”预期退潮，现货升水扩大至1450元。短期锂价或转入宽幅震荡，需关注9万元关口争夺、津巴布韦政策落地节奏及现货成交能否放量；若利好兑现而需求仍未跟进，需警惕进一步回吐风险。')),

    (CAT_SC, ni('https://news.smm.cn/news/VGNCVVNM3CVSRD3DVUKSCM3X4MGBFWVC7YCTXZI',
                '上海有色网', '12-21',
                '章源钨业12月下半月长单报价与上半月持平',
                '崇义章源钨业12月21日公布12月下半月长单采购报价：55%黑钨精矿40.5万元/标吨、55%白钨精矿40.4万元/标吨、仲钨酸铵（国标零级）59万元/吨，均与上半月报价持平。')),

    # ── 🏭 行业动态 ─────────────────────────────────────────────
    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=476008',
                '中国有色金属报', '12-14',
                '中州铝业完成10万吨碳排放配额交易',
                '中铝中州铝业有限公司近日完成10万吨碳排放配额交易，实现收入950万元（含税）。公司通过常态化能耗排查、设备节能优化和生产工艺精细化管控积累富余碳配额，截至目前碳排放同比减少45%，将碳资产作为降本增效和盘活存量资产的重要抓手。')),

    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=476006',
                '中国有色金属报', '12-14',
                '新疆有色昆仑蓝钻远程集控系统完成联调测试',
                '新疆昆仑蓝钻矿业以“揭榜挂帅”模式牵头攻坚的高海拔超长链路远程集控系统完成9天不间断联调测试，实现乌鲁木齐远控中心对2000公里外、海拔4600米的大红柳滩矿区破碎机等设备远程启动。测试期间通讯延迟保持在0.3秒以内，728台（套）设备控制指令执行正常，1572个现场数据点读取准确无误。')),

    # ── 🔍 找矿成果与勘查技术 ───────────────────────────────────
    (CAT_ZK, ni('https://www.mining.com/barricks-fourmile-needs-drilling-to-unlock-4-2-billion-value',
                'MINING.COM', '12-21',
                '巴里克Fourmile金矿需钻探升级资源量 潜在价值42亿美元',
                '巴里克矿业（Barrick Mining）位于美国内华达州的Fourmile金矿项目，若通过钻探将推断资源量升级为控制资源量，净现值可达42亿美元（约合60亿加元）。该拟建地下矿山位于埃尔科（Elko）西南100公里，18年可产金1140万盎司；若仅开采控制资源量，4年产量为190万盎司，推断资源量占扩大矿山计划的83%。',
                orig_title='Barrick’s Fourmile needs drilling to unlock $4.2 billion value')),

    # ── 🌐 国际矿业动态 ─────────────────────────────────────────
    (CAT_GJ, ni('https://www.mining.com/ero-copper-faces-extended-brazil-mine-shutdown',
                'MINING.COM', '12-21',
                'Ero Copper巴西Tucumã铜矿面临延长停产',
                'Ero Copper位于巴西北部帕拉州的Tucumã铜矿因环境问题已停产近四周，威胁其关键资产产量增长与盈利。上周环境检查人员在矿区北侧溪流检测到异常低的pH值，主管部门要求公司在五天内提供补充信息和预防措施，但未处以罚款；公司已启动未披露细节的降本措施，停产或将延续至新一年。',
                orig_title='Ero Copper faces extended Brazil mine shutdown')),

    (CAT_GJ, ni('https://www.mining.com/pentagon-lifts-yukon-tungsten-backing-to-29-5-million',
                'MINING.COM', '12-21',
                '美国国防部将育空Mactung钨项目支持提高至2950万美元',
                'Fireweed Metals从美国政府获得最高1370万美元资金，用于推进其位于加拿大育空的Mactung钨矿项目，使华盛顿对该项目的支持总额接近翻倍至2950万美元。新资金依据《国防生产法》第三章拨付，将支持地下水监测、岩土工程勘察和工程设计等工作。',
                orig_title='Pentagon lifts Yukon tungsten backing to $29.5 million')),

    (CAT_GJ, ni('https://www.mining.com/brazil-court-rulings-divide-rare-earth-developers',
                'MINING.COM', '12-21',
                '巴西法院对稀土项目裁决不一 两家澳企命运分化',
                '巴西米纳斯吉拉斯州法院不同法官就稀土项目许可评估暂停令的诉讼作出相反裁决：Meteoric Resources获准恢复其Caldeira稀土项目的环境许可程序，而竞争对手Viridis Mining and Minerals正准备提起上诉。两家澳大利亚稀土开发商在巴西的审批前景因此出现分化。',
                orig_title='Brazil court rulings divide rare earth developers')),

    # ── 💰 并购与投资 ───────────────────────────────────────────
    (CAT_MA, ni('http://static.cninfo.com.cn/finalpage/2026-12-22/1225735725.PDF',
                '巨潮资讯网', '12-22',
                '中国稀土：拟发行股份购买中稀（凉山）稀土51%股权 进展公告',
                '中国稀土（000831）12月22日公告，公司拟以发行股份方式购买中国稀土集团持有的中稀（凉山）稀土有限公司51%股权并募集配套资金，预计构成重大资产重组和关联交易。截至公告日，本次交易涉及的尽职调查、审计、评估等工作尚未完成，后续尚需董事会及股东会审议、国资监管机构批复、深交所审核和证监会注册。')),

    # ── 💼 矿权交易 ─────────────────────────────────────────────
    (CAT_KQ, ni('https://ky.mnr.gov.cn/xycrgs/tkq/202612/t20261222_10403588.htm',
                '矿业权市场', '12-22',
                '赤峰海瀚矿业炭窑沟银铅锌矿上部及深部勘查探矿权协议出让公示',
                '赤峰市自然资源局公示赤峰市海瀚矿业有限责任公司巴林左旗乃林坝矿区炭窑沟银铅锌矿采矿权垂直投影范围上部及深部勘查探矿权协议出让（赤自然资矿公示〔2026〕57号），勘查矿种为锌矿，面积1.8317平方千米，公示期为2026年12月21日至2027年1月5日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/tkzrgs/202612/t20261222_10403564.htm',
                '矿业权市场', '12-22',
                '青海省兴海县很琼沟脑铁铜矿详查探矿权转移申请公示',
                '青海省自然资源厅公示兴海县紫盈矿业有限责任公司将青海省兴海县很琼沟脑铁铜矿详查探矿权转移给青海省国有资产投资管理有限公司（青探转移公示〔2026〕04号），勘查矿种为铁矿，面积3.52平方千米。本次转让价格0万元、方式为出售，公示期为2026年12月21日至2027年1月4日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/tkzrgs/202612/t20261222_10403563.htm',
                '矿业权市场', '12-22',
                '新疆哈密市黄山南一区铜镍多金属矿勘探探矿权转让公示',
                '新疆维吾尔自治区自然资源厅公示哈密市宝恒源矿业有限公司将新疆哈密市黄山南一区铜镍多金属矿勘探探矿权转让给哈密市鑫恒源矿业有限公司（新矿探公字〔2026〕59号），勘查矿种为铜矿，面积35.36平方千米。转让价格0万元、方式为出售，公示期为2026年12月21日至2027年1月4日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/tkzrgs/202612/t20261222_10403562.htm',
                '矿业权市场', '12-22',
                '新疆和静县红柳沟金矿勘探探矿权转让公示',
                '新疆维吾尔自治区自然资源厅公示中国冶金地质总局青海地质勘查院将新疆和静县红柳沟金矿勘探探矿权转让给巴州和静县鑫地矿产资源开发有限公司（新矿探公字〔2026〕56号），勘查矿种为金矿，面积1.23平方千米。转让价格0万元、方式为出售，公示期为2026年12月21日至2027年1月4日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/tkzrgs/202612/t20261222_10403561.htm',
                '矿业权市场', '12-22',
                '新疆巴里坤哈萨克自治县鸣杨金矿普查探矿权转让公示',
                '新疆维吾尔自治区自然资源厅公示陕西泓森矿业有限公司将新疆巴里坤哈萨克自治县鸣杨金矿普查探矿权转让给新疆泓森鸣杨矿业有限公司（新矿探公字〔2026〕55号），勘查矿种为金矿，面积60.40平方千米。转让价格0万元、方式为出售，公示期为2026年12月21日至2027年1月4日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/tkzrgs/202612/t20261222_10403560.htm',
                '矿业权市场', '12-22',
                '新疆阿图什霍什布拉克西铅锌矿普查探矿权转让公示',
                '新疆维吾尔自治区自然资源厅公示哈密市顺和矿业有限责任公司将新疆阿图什喀达塔木一带霍什布拉克西铅锌矿普查探矿权转让给克州鑫诚矿业有限责任公司（新矿探公字〔2026〕57号），勘查矿种为铅矿，面积33.57平方千米。本次转让价格1500万元、方式为出售，公示期为2026年12月21日至2027年1月4日。')),

    # ── 12-22 晚间增补（13 条）────────────────────────────────────
    (CAT_ZC, ni('https://www.ccmn.cn/news/ZX006/202612/ed455645ed454d5486578be67918a67d.html',
                '长江有色网', '12-22',
                '美国黑粉管制扩至整只退役锂电池，稀土出口管制1月10日扩围预期升温',
                '美国BIS黑粉出口限制规则更正件拟于12月22日刊登，将“黑粉”定义由破碎锂电池废料扩展至整只退役锂离子电池（电池包、模组、电芯）及加工废料，新增15个出口编码并修订DPAS许可申请信息。')),

    (CAT_ZC, ni('https://geoglobal.mnr.gov.cn/zx/kczygl/jgbg/202612/t20261222_10405601.htm',
                '全球矿产资源信息系统', '12-22',
                '丹尼尔·马斯全权负责智利矿业部',
                '智利总统卡斯特进行任职9个月来第四次内阁改组，任命丹尼尔·马斯全权负责矿业部。卡斯特警告今年智利铜产量或降至二十年来最低；Cochilco预测2026年产量490万吨、同比降8.4%，2027年回升3%至508.4万吨。')),

    (CAT_SC, ni('https://www.ccmn.cn/news/ZX003/202612/cf1bc68c1c244528b4bf14df938fe074.html',
                '长江有色网', '12-22',
                '升水3300元，沪期铜为何午后翻绿',
                '12月22日长江市场1#电解铜现货均价97,590元/吨、微跌40元，现货升水再涨180元至3,300元/吨；沪铜2702合约收91,150元/吨、跌610元（-0.66%），伦铜三个月报11,928.5美元/吨、跌0.77%，现货强而期货弱凸显年末分歧。')),

    (CAT_SC, ni('https://www.ccmn.cn/news/ZX003/202612/5031f7ada8a64e649f91d256e4455eb8.html',
                '长江有色网', '12-22',
                '碳酸锂现货反弹1250元，期货冲高回落9万关口拉锯，期现背离待收敛',
                '碳酸锂现货报价反弹1,250元/吨，期货冲高回落、围绕9万元/吨关口拉锯。长江有色指出本轮反弹是“政策预期与低库存”对“弱需求”的定价修正，并非趋势反转，短期关注津巴布韦政策落地及下游点价节奏。')),

    (CAT_SC, ni('https://www.ccmn.cn/news/ZX003/202612/aee62f0f770b45859e29b4aaad1a6890.html',
                '长江有色网', '12-22',
                '10年期美债站上5%，贵金属全线飘绿，沪金跌破780元，PCE前谁在主导定价？',
                '12月22日10年期美债收益率站上5%，贵金属全线走弱，沪金跌破780元/克。机构判断在加息路径未松动前金价大概率延续偏弱震荡，参考运行区间沪金770—825元/克、沪银9300—11200元/千克。')),

    (CAT_SC, ni('https://news.smm.cn/news/VVU7IKGAWJWY26MZNYULQCG6Q52LYWZEV5HHCZY',
                '上海有色网', '12-22',
                '全球11月原铝产量同比下降0.2% 至609.2万吨',
                '国际铝业协会（IAI）数据显示，11月全球原铝产量同比下降0.2%至609.2万吨，日均产量20.31万吨；除中国和未报告地区外产量210.9万吨，日均7.03万吨。')),

    (CAT_SC, ni('https://news.smm.cn/news/FCZ3KQYI3EZMTF4SXVNNNQL34HK5GOGVH7WX5LY',
                '上海有色网', '12-21',
                '海关总署：中国11月铝矿砂及其精矿进口量同比上升13.70%',
                '海关总署数据显示，中国11月铝矿砂及其精矿进口量1,710.01万吨，环比下降13.20%、同比上升13.70%；其中自几内亚进口1,227.39万吨，环比降19.45%、同比升15.32%，自澳大利亚进口424.29万吨，环比升8.48%、同比升24.42%。')),

    (CAT_SC, ni('https://geoglobal.mnr.gov.cn/zx/kydt/hyyxdt/202612/t20261222_10405600.htm',
                '全球矿产资源信息系统', '12-22',
                'INSG：2026年世界镍过剩10.9万吨',
                '国际镍研究小组（INSG）初步数据显示，2026年前10个月世界原生镍市场过剩10.9万吨；受印度尼西亚产量下降影响，世界矿山镍产量同比下降2.3%，原镍产量同比下降0.2%，消费量增长4.0%。')),

    (CAT_HY, ni('https://news.smm.cn/news/SKTX6BI4TWI2SLDQIVKRN7DK6OC3ASD24FMXT6Q',
                '上海有色网', '12-22',
                '2026年再生铝合金价格大幅震荡 明年仍将面临多重不确定性',
                '受供应扰动与地缘冲突影响，2026年欧洲再生铝合金价格大幅震荡。市场参与者预计2027年一季度改善空间有限，需求疲软与产能调整仍将压制价格，当前价格底部约2,500欧元/吨，多数生产商1月订单已售罄。')),

    (CAT_ZK, ni('https://geoglobal.mnr.gov.cn/zx/kcykf/ztjz/202612/t20261222_10405602.htm',
                '全球矿产资源信息系统', '12-22',
                '澳大利亚北领地首山钨矿钻探见富矿',
                '斯特拉金属公司在北领地首山钨矿项目钻探见厚富矿：多里亚探区18米深处见矿36米、钨品位0.44%，含1米厚、品位12.3%的特富矿；麦金森探区42米深处见矿35米、品位0.28%。公司计划明年圈定首个资源量。')),

    (CAT_MA, ni('https://news.smm.cn/news/FIJMJVN5T7ETKA327QXNQE4OSQGT6WTJMHR3OZA',
                '上海有色网', '12-22',
                '日本住友金属矿山将全资控股菲律宾镍业子公司',
                '住友金属矿山12月22日表示，将收购菲律宾镍业子公司Taganito HPAL Nickel Corp剩余25%股份，交易金额未披露，从而使其成为全资子公司；其中分别从三井物产子公司和Nickel Asia收购15%和10%股份，交易预计2027年1月底前完成。')),

    (CAT_GJ, ni('https://www.mining.com/gem-diamonds-renews-letseng-mine-lease-through-2036',
                'MINING.COM', '12-21',
                'Gem Diamonds续签莱特森钻石矿租约至2036年 并再融资5,460万美元',
                '非洲钻石矿商Gem Diamonds将其位于莱索托的Letšeng钻石矿采矿租约续签至2036年12月，并与南非Nedbank、标准银行达成约5,460万美元循环信贷再融资，其中Gem Diamonds获2,250万美元、Letšeng Diamonds获3,210万美元，期限12个月并可申请延长两次。',
                orig_title='Gem Diamonds renews Letšeng mine lease through 2036')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/ckzrgs/202612/t20261222_10403558.htm',
                '矿业权市场', '12-22',
                '鸡西市城海水泥有限责任公司双阳矿山采矿权转让公示',
                '鸡西市自然资源和规划局公示鸡西市城海水泥有限责任公司双阳矿山采矿权转让（鸡自然资采转字〔2026〕2号），受让人为鸡西市恒辉建材销售有限公司，开采矿种为水泥用大理石，面积0.2055平方千米，转让价格1580.2万元、方式为出售，公示期至2027年1月4日。')),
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
    ('印度继续对涉华铝箔', CAT_ZC),
    ('铜价冲上9.2万', CAT_SC),
    ('LME金属期货涨跌不一', CAT_SC),
    ('海关总署', CAT_SC),
    ('道富发布2027年黄金展望', CAT_SC),
    ('锂价冲高回落', CAT_SC),
    ('章源钨业', CAT_SC),
    ('中州铝业', CAT_HY),
    ('昆仑蓝钻', CAT_HY),
    ('Fourmile', CAT_ZK),
    ('Ero Copper', CAT_GJ),
    ('Mactung', CAT_GJ),
    ('巴西法院', CAT_GJ),
    ('中国稀土', CAT_MA),
    ('炭窑沟', CAT_KQ),
    ('很琼沟脑', CAT_KQ),
    ('黄山南一区', CAT_KQ),
    ('红柳沟', CAT_KQ),
    ('鸣杨金矿', CAT_KQ),
    ('霍什布拉克西', CAT_KQ),
    ('黑粉管制', CAT_ZC),
    ('丹尼尔·马斯', CAT_ZC),
    ('升水3300元', CAT_SC),
    ('碳酸锂现货反弹', CAT_SC),
    ('10年期美债', CAT_SC),
    ('全球11月原铝产量', CAT_SC),
    ('铝矿砂', CAT_SC),
    ('INSG', CAT_SC),
    ('再生铝合金', CAT_HY),
    ('首山钨矿', CAT_ZK),
    ('住友金属矿山', CAT_MA),
    ('Gem Diamonds', CAT_GJ),
    ('双阳矿山', CAT_KQ),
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
