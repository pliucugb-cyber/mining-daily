# -*- coding: utf-8 -*-
"""
生成 2026-12-28 矿业资讯速览 index.html（周一）
- 12-26 的「今日新增」滚入「往期内容」（去 NEW 标记、按同类目合并）
- 30 天窗口（ARCHIVE_DAYS=30）回补历史条目
- 换入 12-28 采集并核实的 15 条（is-new + NEW），更新计数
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

REPORT = '2026-12-28'
GRAB = '2026-12-28'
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
                         r'\g<1>2026年12月28日 星期一', html)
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
    (CAT_SC, ni('https://news.smm.cn/news/H327ZANTW5RA6MM4DLUWP7XKWOK5QTYA27LLJVI',
                '上海有色网', '12-28',
                '内盘金属普跌 多晶硅跳涨 沪锡、碳酸锂氢氧化锂领跌 沪铝沪银跟跌【SMM日评】',
                '12月28日日间盘沪铜涨1.13%、沪镍涨0.12%，沪锡跌3.17%领跌、沪铝跌1.39%；碳酸锂主连跌2.32%、氢氧化锂跌2.37%，多晶硅主连涨5.04%；LME 25日、28日休市。')),

    (CAT_SC, ni('https://news.smm.cn/news/DJ2JCQVXT2VM5YI2D3QE5DQXCBJXTHDBFGFQRCI',
                '上海有色网', '12-28',
                '机构供需预期升温叠加政策、增持等 稀土永磁概念上涨 华宏科技两连板【SMM快讯】',
                '12月28日稀土永磁概念涨0.34%，华宏科技两连板，西磁科技、盛和资源、大地熊等涨幅居前；工信部印发稀土行政处罚裁量权基准表，北方稀土控股股东拟增持6亿至12亿元。')),

    (CAT_SC, ni('https://geoglobal.mnr.gov.cn/zx/kysc/gxxs/202612/t20261228_10413425.htm',
                '全球矿产资源信息系统', '12-28',
                '澳大利亚下调2027年锂辉石价格预期',
                '澳大利亚工业、科学和资源部预测2027年锂辉石均价1588美元/吨，较9月预测的2336美元下调近三分之一；预计当年全球矿山锂供应增10%至214万吨LCE，需求增20%至236万吨。')),

    (CAT_SC, ni('https://www.ccmn.cn/news/ZX003/202612/c3643e670e3c446d84e86745ef2483f2.html',
                '长江有色网', '12-28',
                '十万关口上的铜：是仓库里真的没货，还是消息先把价抬了起来？',
                '12月28日长江现货1#铜报101500元/吨、单日上调2180元，升水扩至4600元；沪铜主力午盘收92820元/吨、涨0.85%，LME因圣诞假期休市。')),

    # ── 📜 政策与监管 ──────────────────────────────────────
    (CAT_ZC, ni('https://news.smm.cn/news/AYL4MBLTW2QSB7SZXM3C5LZBOC3GRAOHGANZR3A',
                '上海有色网', '12-28',
                '工信部：综合整治无序非理性竞争 做好光伏、锂电池等的产能调控',
                '12月25日至26日全国工业和信息化工作会议在京召开，总结2026年、部署2027年任务；会议强调加强和改进行业治理，综合整治无序非理性竞争，做好光伏、锂电池等产能调控，完善标准体系。')),

    # ── 🌐 国际矿业动态 ──────────────────────────────────────
    (CAT_GJ, ni('https://geoglobal.mnr.gov.cn/zx/kczygl/flfg/202612/t20261228_10413423.htm',
                '全球矿产资源信息系统', '12-28',
                '津巴布韦考虑多手段管控锂精矿出口',
                '津巴布韦矿业商会称，可能推迟原定1月1日实施的锂精矿出口禁令，并向建设加工厂的生产商发放出口配额；自2027年1月起锂精矿出口将按潜在硫酸锂价值而非售价征税。')),

    (CAT_GJ, ni('https://geoglobal.mnr.gov.cn/zx/kygs/kygsrtz/202612/t20261228_10413427.htm',
                '全球矿产资源信息系统', '12-28',
                '火籽金属公司获美国防部更多资助',
                '火籽金属公司（Fireweed Metals）获美国国防部1370万美元资助，推进育空Mactung钨矿地下水监测、岩土勘察与设计，总资助升至2950万美元；该矿WO3资源量30.16万吨。')),

    (CAT_GJ, ni('https://geoglobal.mnr.gov.cn/zx/kydt/hyyxdt/202612/t20261228_10413424.htm',
                '全球矿产资源信息系统', '12-28',
                '墨西哥矿产品出口持续增长',
                '墨西哥央行数据显示，11月矿产品出口同比增10.2%、连续第12个月增长，出口额14.3亿美元；1-11月矿产品及金属出口增33.9%至201.3亿美元，10月进口增29.8%。')),

    (CAT_GJ, ni('https://news.smm.cn/news/OACL56CZCICVM5CXO7BAS5JE2YBUJD2YEMK2JTI',
                '上海有色网', '12-28',
                '流星资源公司稀土项目暂停令被解除',
                '巴西法院暂时解除流星资源公司（Meteoric Resources）卡尔德拉稀土项目许可审查暂停令，预计2027年上半年取得安装许可证；莱纳斯稀土公司9.68亿澳元收购时间表不变。')),

    # ── 🔍 找矿成果与勘查技术 ──────────────────────────────────────
    (CAT_ZK, ni('https://geoglobal.mnr.gov.cn/zx/kcykf/ztjz/202612/t20261228_10413426.htm',
                '全球矿产资源信息系统', '12-28',
                '马拉维通杜卢稀土矿钻探见富矿',
                '金王公司（AuKing）马拉维通杜卢稀土矿首个金刚钻孔终孔510米处见矿144米、TREO品位2.02%；214米处见矿296.62米、TREO 1.54%，末10米TREO品位3.95%。')),

    (CAT_ZK, ni('https://news.smm.cn/news/NB6CSMOZSKMCKENLESNBDUWTOZUDS3DGM6MNXVY',
                '上海有色网', '12-28',
                '美国内华达州亚特兰大金矿规模扩大',
                '内华达金业公司（Nevada King Gold）在亚特兰大项目Splay矿段钻探，6.1米深处见矿10.7米，金品位2.15克/吨、银24.27克/吨；另一孔见矿19.5米、金1.28克/吨。')),

    (CAT_ZK, ni('https://news.smm.cn/news/IDNUN5J4J3NNELORRMS45PQ5LFOJ53GRUKWTNTY',
                '上海有色网', '12-28',
                '澳大利亚弗雷斯塔尼亚公布金资源量',
                '麦德林公司（Medallion）公布弗雷斯塔尼亚项目初步资源量：露天矿187万吨、金品位1.5克/吨（9.2万盎司），地下矿66万吨、金品位3.4克/吨（7.2万盎司）。')),

    # ── 💰 并购与投资 ──────────────────────────────────────
    (CAT_MA, ni('https://news.smm.cn/news/HCTZAG5LTWWUUOZE7UPOQXFYL5BXRU2FNBZBWEA',
                '上海有色网', '12-28',
                '克里蒂卡尔公司并购乌克兰钛矿企业',
                '稀土矿商克里蒂卡尔金属公司（Critical Metals）将以800万股公司股票收购乌克兰钛生产商维尔塔控股全部股份，另提供1300万美元贷款；出售所得拟用于坦布里兹稀土矿开发。')),

    # ── 🏭 行业动态 ──────────────────────────────────────
    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=476194',
                '中国有色金属报', '12-28',
                '我国首个汽车用铝数字化选材平台在京发布',
                '中铝材料院发布中铝汽车选材数字化平台，涵盖中铝集团30种汽车用铝合金材料、10个应用场景，已上传1000余项材料数据、100余项仿真材料卡片，支持在线注册与牌号检索。')),

    (CAT_KQ, ni('https://news.smm.cn/news/VKN3BRTZ5JBKPO5YDCQ36SHIDWQVO6IO2SLXZOA',
                '上海有色网', '12-28',
                '宏达股份：多龙铜矿采矿权获取无明显卡点 锌冶炼复产及磷化工盈利带动成功扭亏',
                '宏达股份回应称多龙铜矿采矿权获取无法定障碍和明显卡点，正推进环评、选矿试验等前期工作；2026年三季度营收11.11亿元、同比增9.94%，净利润约3896万元、增37.69%。')),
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
    ('内盘金属普跌', CAT_SC),
    ('稀土永磁', CAT_SC),
    ('锂辉石价格', CAT_SC),
    ('十万关口', CAT_SC),
    ('工信部', CAT_ZC),
    ('津巴布韦', CAT_GJ),
    ('火籽金属', CAT_GJ),
    ('墨西哥矿产品', CAT_GJ),
    ('流星资源', CAT_GJ),
    ('通杜卢', CAT_ZK),
    ('亚特兰大金矿', CAT_ZK),
    ('弗雷斯塔尼亚', CAT_ZK),
    ('克里蒂卡尔', CAT_MA),
    ('汽车用铝', CAT_HY),
    ('宏达股份', CAT_KQ),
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
