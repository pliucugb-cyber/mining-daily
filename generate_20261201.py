# -*- coding: utf-8 -*-
"""
生成 2026-12-01 矿业资讯速览 index.html（周二）
- 11-30 的「今日新增」滚入「往期内容」（去 NEW 标记、按同类目合并）
- 30 天窗口（ARCHIVE_DAYS=30）回补历史条目
- 换入 11-30/12-01 采集的条目（is-new + NEW），更新计数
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

REPORT = '2026-12-01'
GRAB = '2026-12-01'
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
                         r'\g<1>2026年12月01日 星期二', html)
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
    (CAT_SC, ni('https://geoglobal.mnr.gov.cn/zx/kysc/kcpjg/202611/t20261130_10378493.htm',
                '全球矿产资源信息系统', '11-30',
                '国际锡价大幅上涨',
                '11 月 30 日国际矿产品价格多数上涨，锡及贵金属涨幅居前。LME 锡收于 41,055 美元/吨、上涨 7.84%，铜 12,259 美元/吨、上涨 3.53%，锌上涨 1.07%，铝、铅小幅回落；纽约金收于 3,644.1 美元/盎司、上涨 2.15%，钯上涨 3.78%。原油与铀价下跌，WTI 收于 83.32 美元/桶、下跌 1.86%，铀（U3O8）收于 89.55 美元/磅。')),

    (CAT_SC, ni('https://www.ccmn.cn/news/ZX018/202612/c3502969b1674a32b61b517a22031d49.html',
                '长江有色网', '12-01',
                '美国两大交易所铜库存首破100万吨',
                '受市场担忧美国即将开征铜进口关税影响，大量铜资源提前流入美国，COMEX 与 LME 在美国仓库的铜库存总量首次突破 100 万吨关口。库存向美国集中，进一步加剧了全球铜库存的地理错配。')),

    (CAT_SC, ni('https://www.ccmn.cn/news/ZX018/202612/bfed2b229bf1485f99867e29e1cb11c6.html',
                '长江有色网', '12-01',
                '摩根大通：白银结束五年短缺，2027年过剩5400万盎司',
                '摩根大通发布 2027/2028 年金属市场展望报告，判断实物白银市场将终结连续五年的供应短缺格局，2026 年转为约 3,000 万盎司的供应过剩，过剩规模还将在 2027 年进一步扩大至 5,400 万盎司。')),

    # ── 📜 政策与监管 ───────────────────────────────────────────
    (CAT_ZC, ni('http://gi.mnr.gov.cn/202612/t20261201_2943749.html',
                '自然资源部', '12-01',
                '自然资源部印发红树林等三项海洋碳汇技术规程',
                '自然资源部办公厅印发《红树林生态系统碳储量调查评估和碳汇监测核算技术规程》《海草床生态系统碳储量调查评估和碳汇监测核算技术规程》《滨海盐沼生态系统碳储量调查评估和碳汇监测核算技术规程》（自然资办函〔2026〕1806 号）。通知要求沿海省份及计划单列市自然资源、海洋主管部门参照执行，落实海洋碳汇核算试点（2026—2028 年）任务。')),

    # ── 🔍 找矿成果与勘查技术 ───────────────────────────────────
    (CAT_ZK, ni('https://geoglobal.mnr.gov.cn/zx/kcykf/ztjz/202612/t20261201_10379953.htm',
                '全球矿产资源信息系统', '12-01',
                '美国戈登盖特钨矿钻探见富矿',
                '雷索卢申矿产公司在美国爱达荷州马宫项目戈登盖特南矿体钻探见到厚大钨矿体：28 米深处见矿 18 米、钨品位 0.11%，34 米深处见矿 16 米、品位 0.24%，另有 0.5 米厚、品位 2.72% 的高品位段。10 个钻孔沿 400 米走向分布，位于 2,200 米长的土壤异常带内，公司计划 2027 年验证南北矿体间 2,000 米间隙。')),

    (CAT_ZK, ni('https://geoglobal.mnr.gov.cn/zx/kcykf/resources_update/202611/t20261130_10378491.htm',
                '全球矿产资源信息系统', '11-30',
                '澳大利亚巴克利稀土资源量增长5倍',
                '巴克利稀土公司澳大利亚北领地同名矿床资源量增长 5 倍，露天采坑范围内矿石资源量 2.05 亿吨、TREO 品位 0.21%，折合 TREO 资源量 42 万吨、磁体稀土氧化物 14 万吨。此次更新依据 98 个钻孔结果，边界品位 0.057%，第二次资源量更新计划 2027 年初完成。')),

    # ── 🏭 行业动态 ─────────────────────────────────────────────
    (CAT_HY, ni('https://www.ccmn.cn/news/ZX018/202612/817b648eca6f4e75a386e61bf955688e.html',
                '长江有色网', '12-01',
                '寒锐钴业印尼高冰镍首船启运，年产2万吨镍项目正式供货',
                '印尼寒锐首船高冰镍自中苏拉威西省华宝工业园万吨码头顺利启运，这是其年产 2 万吨镍金属量高冰镍项目产出的首批外销产品，标志该项目正式进入供货阶段。')),

    (CAT_HY, ni('https://news.smm.cn/news/H35SAMSEWKDNXVUGAAYKAY453PXGQPKRSSVMNCY',
                '上海有色网', '11-27',
                '超威动力安庆建6.6万平方米钠电池产业化基地',
                '超威动力（00951.HK）11 月 24 日晚公告，拟在安徽省安庆市利用集团现有厂房推进钠离子电池研发及产业化项目，规划建筑面积约 66,000 平方米，集技术研发、电芯制造及电池组（PACK）系统集成于一体。项目拟建设智能化生产线并引入能源及成本管理系统，以提升生产效率与产品一致性。')),

    (CAT_HY, ni('https://www.mnr.gov.cn/dt/ywbb/202612/t20261201_2943748.html',
                '自然资源部', '12-01',
                '中国地质事业110周年暨地质调查所旧址保护利用座谈会在京召开',
                '11 月 26 日，中国地质事业 110 周年暨中国地质调查所旧址保护利用座谈会在京召开，会议回顾百余年来地质工作奋斗历程，研讨旧址保护利用工作。与会代表听取旧址保护利用方案报告，共同倡议将旧址打造为集文物保护、历史研究、科普宣教、行业文化于一体的公益科普基地。')),

    # ── 🌐 国际矿业动态 ─────────────────────────────────────────
    (CAT_GJ, ni('https://geoglobal.mnr.gov.cn/zx/kygs/kygsyj/202612/t20261201_10379954.htm',
                '全球矿产资源信息系统', '12-01',
                'Codelco前三季度铜产量下降9%',
                '2026 年前三季度，智利国家铜业公司（Codelco）自有铜产量 85.3 万吨，较上年同期的 93.7 万吨下降 9%；加上权益产量后总产量 93.3 万吨、减少 8.3 万吨。特尼恩特、哈雷斯、丘基卡玛塔三矿合计减产约 9.5 万吨；铜价上涨推动 Ebitda 增长 80% 至 75.0 亿美元、上缴国库 19.5 亿美元，但 48.2 亿美元减值费用使公司净亏损。')),

    (CAT_GJ, ni('https://geoglobal.mnr.gov.cn/zx/kczygl/zcdt/202612/t20261201_10379952.htm',
                '全球矿产资源信息系统', '12-01',
                '秘鲁矿业面临新机遇但也有诸多障碍',
                '秘鲁新政府上台叠加矿产品价格上涨，该国矿业投资环境改善，目前采矿项目 66 个（其中绿地项目 30 个）、总投资 640 亿美元，勘查项目 69 个、勘查预算 7.57 亿美元。官僚程序繁冗、非法采矿与监管不确定性等结构性问题，仍可能限制其把握当前有利形势的能力。')),

    (CAT_GJ, ni('https://news.smm.cn/news/EEVUV5LNMOFPU4YQJ5AV6U44JCNNGXUB7ILU35Q',
                '上海有色网', '11-30',
                '日本密切同智利和秘鲁矿产合作',
                '智利与日本同意深化包括铜在内的关键矿产领域合作，以增强全球供应链韧性与稳定性，相关承诺由两国领导人在东京会晤后的联合声明中提出。日方表示有意扩大在智利投资，NTT Docomo 与 Codelco 正在埃尔特尼恩特铜矿开展远程设备操作合作；日本首相随后会见秘鲁总统，强调秘鲁铜、锌资源的重要性。')),

    (CAT_GJ, ni('https://news.smm.cn/news/IKRA5VGSDDL523MSNHEFUSWUG2E7KYGWJBJ7V2I',
                '上海有色网', '11-30',
                '巴西将加强对矿产资源管控',
                '巴西在推动建立本土加工产业链的同时，加紧对矿产资源的国家管控。9 月卢拉签署实施《关键矿产法》，并据此成立由 13 个政府部门组成的委员会，该委员会有权否决各类并购交易及长期供应合同；目前至少 18 家外国企业在巴西参与稀土相关项目，已投入及预计投入资金总额超过 35 亿美元。')),

    (CAT_GJ, ni('https://www.ccmn.cn/news/ZX006/202611/8bbc0e2079f24c2691258970d7a7c5a3.html',
                '长江有色网', '11-30',
                '南非启动铝退税审查，轧制铝退税门槛拟收紧',
                '南非国际贸易管理委员会（ITAC）正式启动下游铝产品关税及进口退税审查，重点评估制造业企业申请进口铝材关税减免的准入条件。本次审查由 11 月 19 日发布的第 4270 号通知发起，市场相关主体可在 12 月 17 日前提交反馈意见。')),

    # ── 💰 并购与投资 ───────────────────────────────────────────
    (CAT_MA, ni('http://static.cninfo.com.cn/finalpage/2026-12-01/1225697501.PDF',
                '巨潮资讯网', '12-01',
                '中稀有色拟挂牌转让森阳科技16.88%股权',
                '中稀有色（600259）拟在广东联合产权交易中心以公开挂牌方式转让所持江西森阳科技 16.88% 股权，挂牌价格不低于 6,152.78 万元，对应评估值以 2026 年 3 月 31 日为基准、森阳公司股东全部权益评估值 36,450.14 万元。转让完成后公司不再持有森阳公司股权，本次交易不构成重大资产重组。')),

    (CAT_MA, ni('http://static.cninfo.com.cn/finalpage/2026-12-01/1225695383.PDF',
                '巨潮资讯网', '12-01',
                '红星发展二次挂牌转让万山鹏程矿业全部股权及债权',
                '红星发展（600367）及所属公司拟继续在青岛产权交易所以公开挂牌方式转让所持万山鹏程矿业全部股权及截至评估基准日全部债权，转让底价 113,455,097.73 元。截至 2026 年 6 月 30 日，万山鹏程尚欠公司借款本息 7,450 万元、欠大龙锰业借款及货款 940.99 万元、欠松桃电化借款 50 万元。')),

    # ── 💼 矿权交易（仅入月库 → 前端 #rightsCards，不进主列表）─────────
    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261201_10378503.htm',
                '矿业权市场', '12-01',
                '江西省宜春市袁州区张家里铜矿勘查探矿权挂牌出让',
                '江西省自然资源厅以网上挂牌方式出让宜春市袁州区张家里铜矿勘查探矿权（赣自然资网交矿〔2026〕45 号），勘查矿种为铜矿，区块面积 1.13 平方千米。出让通过江西省公共资源交易平台自然资源网上交易系统进行，按相关法律法规组织网上挂牌。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/tkzrgs/202612/t20261201_10378495.htm',
                '矿业权市场', '12-01',
                '云南省宾川县小龙潭铜钼矿详查探矿权转让公示',
                '大理白族自治州自然资源和规划局公示云南省宾川县小龙潭铜钼矿详查探矿权转让信息（大探转公示〔2026〕12 号），转让人为云南省有色地质局地质勘查院，受让人为云南省有色地质局三一〇队，勘查许可证号 T5300002010103010042319，勘查矿种为铜矿。')),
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
    ('国际锡价', CAT_SC),
    ('铜库存首', CAT_SC),
    ('白银结束五年短缺', CAT_SC),
    ('红树林', CAT_ZC),
    ('戈登盖特', CAT_ZK),
    ('巴克利', CAT_ZK),
    ('寒锐钴业', CAT_HY),
    ('超威动力', CAT_HY),
    ('中国地质事业110周年', CAT_HY),
    ('Codelco', CAT_GJ),
    ('秘鲁矿业', CAT_GJ),
    ('日本密切', CAT_GJ),
    ('巴西将加强', CAT_GJ),
    ('南非启动铝退税', CAT_GJ),
    ('中稀有色', CAT_MA),
    ('红星发展', CAT_MA),
    ('张家里', CAT_KQ),
    ('小龙潭', CAT_KQ),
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
