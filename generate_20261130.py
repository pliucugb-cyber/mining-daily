# -*- coding: utf-8 -*-
"""
生成 2026-11-30 矿业资讯速览 index.html（周一）
- 11-29 的「今日新增」滚入「往期内容」（去 NEW 标记、按同类目合并）
- 30 天窗口（ARCHIVE_DAYS=30）回补历史条目
- 换入 11-29/11-30 采集的条目（is-new + NEW），更新计数
- 价格卡：国内 SHFE/上金所/GFEX 与 LME 均为最近已收盘交易日，全部由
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

REPORT = '2026-11-30'
GRAB = '2026-11-30'
ARCHIVE_DAYS = 30
REPORT_DT, CUTOFF_DT = window(REPORT, ARCHIVE_DAYS)
item_after_cutoff = partial(_item_after_cutoff, report_dt=REPORT_DT, cutoff_dt=CUTOFF_DT)
DATA_ASOF = '09-09'   # 电解钴：SMM 无连续日K，保留最近一次人工值

# ============ 1. 标题 / 日期 / build-version ============
html, _n_title = re.subn(r'<title>[^<]*</title>',
                         '<title>%s · %s</title>' % (SITE_NAME, REPORT), html, count=1)
assert _n_title == 1, 'title 替换次数异常: %d' % _n_title
assert '<title>%s · %s</title>' % (SITE_NAME, REPORT) in html, '站点标题格式不符'

html, _n_badge = re.subn(r'(<span class="date-badge"[^>]*>)2026年11月\d{2}日 星期.',
                         r'\g<1>2026年11月30日 星期一', html)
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
    # ── 📊 市场与价格 ───────────────────────────────────────────
    (CAT_SC, ni('https://news.smm.cn/news/7ZZWVZV2FPN3VKJGE65JGZLXUSAKNI7KFO2IUYY',
                '上海有色网', '11-26',
                '瑞银：白银供需或近平衡，未来12个月反弹潜力较大',
                '上海有色网 11 月 26 日报道，四季度以来白银期货非商业净多头仓位折合减少约 3600 万盎司、同期白银 ETF 净流入近 1400 万盎司；美国 10 月 PCE 同比上涨 3.8%、核心 PCE 上涨 3.3%，市场已计入 12 月加息 25 个基点。世界白银协会估算 2026 年全球白银需求降 5% 至 10.81 亿盎司、供应降 3% 至 10.45 亿盎司，缺口约 3500 万盎司；瑞银认为实际接近平衡、略偏过剩，但未来 12 个月反弹潜力较大。')),

    (CAT_SC, ni('https://www.ccmn.cn/news/ZX003/202611/d75823c7137441f59ae09bbeae2333f1.html',
                '长江有色网', '11-30',
                '大摩将黄金列为2027年首选大宗商品，目标5250美元/盎司',
                '长江有色金属网 11 月 30 日报道，黄金短期价格走势仍存不确定性，但拉长周期看华尔街头部投行对 2027 年黄金行情偏乐观：摩根士丹利将黄金列为 2027 年最看好的大宗商品，看涨目标 5250 美元/盎司，在主流机构中处于高位。')),

    (CAT_SC, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475575',
                '中国有色金属报', '11-25',
                '铜市“近强远弱”走到极值，沪铜现货库存仅6.13万吨',
                '中国有色金属报 11 月 25 日刊文分析铜市期现背离：11 月中旬沪铜主力自 11 万元/吨上方回落至 10.3 万元/吨附近，11 月 23 日沪铜 2701 合约最低至 90320 元/吨，而跨期月差反而显著扩大。截至 11 月 13 日当周，国内电解铜社会库存（不含保税区）约 6.13 万吨，处近 1 年分位数 1.9%；进口铜精矿现货 TC 盘中一度逼近 -250 美元/干吨，冶炼端被动减产。')),

    # ── 📜 政策与监管 ───────────────────────────────────────────
    (CAT_ZC, ni('https://news.smm.cn/news/EO2PH5ND36FSQTOWBLPCL4O4OQDI547TYJPP5SY',
                '上海有色网', '11-27',
                '国常会：优化中央汇金类“平准基金”功能，加力“国家队”稳市',
                '据新华社，国务院总理李强 11 月 27 日主持召开国务院常务会议，研究持续深化资本市场投融资综合改革，审议通过《生产安全事故隐患排查治理条例（草案）》。会议提出持续完善资本市场稳市机制，推动上市公司加大分红回购力度，加力发挥“国家队”稳市作用、进一步优化中央汇金公司的类“平准基金”功能并提供充足流动性保障；同时要求依法强化全链条监管，坚决查处财务造假、违规减持等行为。')),

    # ── 🏭 行业动态 ─────────────────────────────────────────────
    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475393',
                '中国有色金属报', '11-17',
                '镁合金半固态大型尾门内板试制成功，较钢制件减重近50%',
                '中国有色金属报 11 月 17 日报道，海天智胜金属联合赛力斯集团、宝武镁业等，在 HMG7000U 镁合金双注射成型机上成功下线镁合金半固态大型汽车尾门内板，为业内首款采用双注射成型技术的大型结构件。该部件平均壁厚 2mm、重量仅 7.2kg，较传统钢制尾门内板减重近 50%，标志镁合金一体化大型车身结构件量产攻关取得关键技术突破。')),

    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475435',
                '中国有色金属报', '11-19',
                '溧阳瑞达轧制出2.3米超宽幅纯钛卷，受托加工全年产值近百亿',
                '中国有色金属报 11 月 19 日报道，溧阳瑞达新材料集团轧制的首卷 2.3 米超宽幅纯钛卷顺利下线，为该品类规模化生产奠定基础。该公司受托加工业务 2024 年启动，从小批量试样起步、历经一年工艺打磨，产品已覆盖不锈钢、钛板、复合板、镍基合金等；2026 年受托加工业务增幅超 50%，该项业务预计全年产值近百亿元。')),

    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475632',
                '中国有色金属报', '11-26',
                '侯马北铜年度大修进行中，冲刺全年20万吨阴极铜目标',
                '中国有色金属报 11 月 26 日报道，北方铜业全资子公司侯马北铜 10 月 25 日启动为期 40 余天的年度大修，覆盖卸料备料、火法冶炼、湿法电解等六大系统，重点更换冶金炉耐火材料并改造炉体冷却水与余热锅炉系统。本次停炉排空周期较去年缩短 87.5%，全程未出现炉况异常；大修后该公司将冲刺全年 20 万吨阴极铜产量目标。')),

    # ── 🌐 国际矿业动态 ─────────────────────────────────────────
    (CAT_GJ, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475421',
                '中国有色金属报', '11-19',
                '中矿资源与赞比亚深化卡通巴铜矿合作，已吸纳4000名本地员工',
                '中国有色金属报 11 月 19 日报道，中矿资源副总裁王治伟在卢萨卡拜会赞比亚工业、电力、矿业与出口贸易四位部长，围绕卡通巴铜矿建设进展、电力保障、产业配套与税收政策务实会谈。该项目已吸纳约 4000 名本地员工，已与 5 家上下游制造企业签署合作意向；项目建成 50 兆瓦光伏并接入国家电网，330/33 千伏变电站计划 2026 年底投运。赞方支持项目经济特区申报，服务其年产 300 万吨铜目标。')),

    # ── 💼 矿权交易（仅入月库 → 前端 #rightsCards，不进主列表）─────────
    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202611/t20261127_10375576.htm',
                '矿业权市场', '11-27',
                '吉林敦化腰甸子北山金及多金属矿勘查探矿权挂牌出让',
                '吉林省公共资源交易中心受省自然资源厅委托，以挂牌方式出让吉林省敦化市腰甸子北山金及多金属矿勘查探矿权（吉公交矿探挂字〔2026〕25号）。竞买保证金 300 万元，不接受联合体竞买，报名与保证金交纳时间为 2027 年 1 月 12 日 9:00 至 1 月 25 日，通过吉林省公共资源交易一体化平台线上交易，按价高者得、不低于底价原则确定竞得人。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/tkzrgs/202611/t20261130_10378401.htm',
                '矿业权市场', '11-30',
                '安徽铜陵南洪团山铜多金属矿勘探探矿权转让公示',
                '安徽省自然资源厅公示“安徽省铜陵县南洪团山铜多金属矿勘探”探矿权转让信息（皖自然资公告〔2026〕213号）。探矿权位于铜陵市义安区天门镇南洪村团山组，勘查许可证号 DT3400002026073000000027；公示期内如有异议，以书面材料送至该厅矿业权管理处。')),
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
    ('瑞银', CAT_SC),
    ('大摩', CAT_SC),
    ('近强远弱', CAT_SC),
    ('国常会', CAT_ZC),
    ('镁合金', CAT_HY),
    ('溧阳瑞达', CAT_HY),
    ('侯马北铜', CAT_HY),
    ('中矿资源', CAT_GJ),
    ('腰甸子', CAT_KQ),
    ('南洪团山', CAT_KQ),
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
