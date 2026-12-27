# -*- coding: utf-8 -*-
"""
生成 2026-12-27 矿业资讯速览 index.html（周日）
- 12-26 的「今日新增」滚入「往期内容」（去 NEW 标记、按同类目合并）
- 30 天窗口（ARCHIVE_DAYS=30）回补历史条目
- 换入 12-23/12-26 采集并核实的 12 条（is-new + NEW），更新计数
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

REPORT = '2026-12-27'
GRAB = '2026-12-27'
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
                         r'\g<1>2026年12月27日 星期日', html)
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
    (CAT_SC, ni('https://news.smm.cn/news/EPBJ6BPL6QSLHE2QBFISR6Z2O66P2WMQZV5NDJQ',
                '上海有色网', '12-26',
                '美元周线下跌终结8连涨 内盘金属普跌 沪铜领涨 金银周线三连跌【隔夜行情】',
                '隔夜内盘基本金属普跌，仅沪铜涨1.68%领涨，沪锡跌1.03%、沪镍跌0.96%、沪铝跌0.55%；受圣诞假期影响LME休市。沪金涨0.45%、沪银涨1.42%，周线分别跌1.98%、3.05%；调查显示分析师预计2027年末金价中值4500美元/盎司。')),

    (CAT_SC, ni('https://news.smm.cn/news/HOUR56SHI53YCRMYWXA3MVS7RYFY3BOCTEYVW7Y',
                '上海有色网', '12-26',
                '11月电池材料进出口数据出炉 碳酸锂进口量同比续增 其他环节如何？【SMM专题】',
                '海关数据显示，11月我国锂辉石进口104.75万吨、折约8.04万吨LCE，环比增0.29%；碳酸锂进口26981吨，环比减13%、同比增22%，其中自智利进口16582吨占61%；1-11月累计进口碳酸锂32.3万吨，同比增48%。')),

    (CAT_SC, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=476169',
                '中国有色金属报', '12-25',
                '光伏去银化持续 白银定价逻辑切换',
                '世界白银协会数据显示，2025年全球工业用银需求20447吨、同比降3%，占白银总需求35166吨的58.2%；光伏用银在2024年达6143吨峰值后，2025年降6%、2026年预计再降19%，工业用银预计降至19894吨。')),

    (CAT_SC, ni('https://news.smm.cn/news/H5CT27P5PRFD37VX5LYCFMTEHWDGWGYNBGE7HII',
                '上海有色网', '12-26',
                '临近年底钴市场成交进入“真空期” 报价重心小幅下移 市场静候元旦【周度观察】',
                '截至12月25日，电解钴现货均价报31.9万元/吨，较12月18日跌1.39%；硫酸钴均价7.15万元/吨、跌2.72%；钴中间品（CIF中国）均价19.9美元/磅，下游可接受价下移至18-18.5美元/磅，年末成交清淡。')),

    # ── 🌐 国际矿业动态 ──────────────────────────────────────
    (CAT_GJ, ni('https://news.smm.cn/news/WF2OVTET57U2QEN7EVBWDJQVT52HSMTO7K4E37A',
                '上海有色网', '12-24',
                '气候风险或令智利铜矿项目价值缩水',
                'GEM Mining Consulting研究显示，气候变化及减排政策或令智利安托法加斯塔一处22亿美元露天铜矿项目净现值下降24%-58%；基准价值10.3亿美元，2050年净零排放情景下仅4.32亿美元，扩建海水淡化可增1.01亿至1.22亿美元。')),

    # ── 🏭 行业动态 ──────────────────────────────────────
    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=476162',
                '中国有色金属报', '12-25',
                '实干破题 逆势突围——易门铜业年铜产量突破15万吨创历史新高',
                '易门铜业2026年阳极铜产量突破15万吨，圆满完成年度产量任务；15万吨阳极精炼节能减排项目自2025年4月12日投产以来实现次年达产，助推企业产值突破160亿元。')),

    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=476157',
                '中国有色金属报', '12-25',
                '江铜：日产13万吨如何稳而有进',
                '江铜德兴铜矿站稳日产13万吨稳产高地；今年将铜边界品位由0.15%下调至0.12%，近两年低品位矿石利用量超3000万吨；全国首套粗颗粒沸腾浮选柱投产后选铜综合回收率提升2个百分点以上，每年新增铜金属近百吨。')),

    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=476156',
                '中国有色金属报', '12-25',
                '铜陵有色冬瓜山铜矿：一块屏管全矿',
                '铜陵有色冬瓜山铜矿生产运营管控中心建成投用，以“一张网、一块屏、一平台”架构将采矿、选矿、压风等系统运行数据集中上屏；-800米中段无人矿卡铲运协同驾驶舱投用后，可在管控中心地表远程操控井下铲运作业。')),

    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=476171',
                '中国有色金属报', '12-25',
                '永盛泰钛业25MN锻造压机热试成功',
                '宝鸡永盛泰钛业4000吨宇航级钛合金锻造数字化生产线核心装备25MN（2500吨）锻造压机首次热负荷试车一次成功，进入试生产阶段；该压机与63MN压机形成“大吨位+高精度”双机协同格局。')),

    (CAT_HY, ni('https://news.smm.cn/news/NMC5JWH4TE2HNUDCHQR6KD67GNIJEA7DBP5PF3A',
                '上海有色网', '12-24',
                '与比亚迪等客户达成采购意向 这一锂电池负极材料项目冲刺投产',
                '青岛莱西芯源锂电池负极材料项目总投资10.8亿元，计划年底投产；已与比亚迪、宁德时代等头部企业达成采购意向，达产后产能将由2万吨提升至10万吨。')),

    # ── 💼 矿权交易 ──────────────────────────────────────
    (CAT_KQ, ni('https://ky.mnr.gov.cn/jggs/jjgs/202612/t20261226_10411771.htm',
                '矿业权市场', '12-26',
                '四川省广元市朝天区云雾山金矿勘查探矿权挂牌出让结果公示',
                '四川省公共资源交易服务中心公示，广元市朝天区大道农业资源开发投资集团有限公司竞得朝天区云雾山金矿勘查探矿权，面积21.8427平方千米，勘查矿种金矿，完成普查，起始价175万元，成交价1215万元，出让收益率2.3%。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261224_10407384.htm',
                '矿业权市场', '12-23',
                '内蒙古自治区乌拉特中旗罕乌拉地区金矿勘查探矿权挂牌出让公告',
                '巴彦淖尔市自然资源局公开挂牌出让乌拉特中旗罕乌拉地区金矿勘查探矿权，面积12.5569平方千米，勘查工作程度为草根阶段，起始价75.3414万元，出让收益率2.3%，挂牌时间为2027年2月18日至3月8日。')),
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
    ('隔夜行情', CAT_SC),
    ('电池材料进出口', CAT_SC),
    ('光伏去银化', CAT_SC),
    ('钴市场成交', CAT_SC),
    ('气候风险', CAT_GJ),
    ('易门铜业', CAT_HY),
    ('江铜', CAT_HY),
    ('冬瓜山铜矿', CAT_HY),
    ('永盛泰钛业', CAT_HY),
    ('负极材料项目', CAT_HY),
    ('云雾山金矿', CAT_KQ),
    ('乌拉特中旗', CAT_KQ),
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
