# -*- coding: utf-8 -*-
"""
生成 2026-12-07 矿业资讯速览 index.html（周一）
- 12-06 的「今日新增」滚入「往期内容」（去 NEW 标记、按同类目合并）
- 30 天窗口（ARCHIVE_DAYS=30）回补历史条目
- 换入 12-07 采集的 19 条（is-new + NEW），更新计数
- 价格卡：国内 SHFE/上金所/GFEX 与 LME 均为最近已收盘交易日（12-04 收盘；LME 12-07 亚洲盘进行中），全部由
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

REPORT = '2026-12-07'
GRAB = '2026-12-07'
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
                         r'\g<1>2026年12月07日 星期一', html)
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
    (CAT_SC, ni('https://news.smm.cn/news/H6XNR5U42Y6VO67TVZF2GPGJLXEP5ARDTA4266I',
                '上海有色网', '12-07',
                '纽铜库存再刷历史新高，LME 铜库存逾七成集中美国',
                '12月4日当周上期所铜库存 30,003 吨（周减 15.43%）、国际铜库存增 300 吨至 9,751 吨；LME 铜库存 343,825 吨，逾七成集中在美国；COMEX 铜库存 820,997 短吨刷新历史新高。关税预期退潮后 COMEX 溢价消退，洋山铜溢价高企推动货源回流中国。')),

    # ── 🔍 找矿成果与勘查技术 ───────────────────────────────────
    (CAT_ZK, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475851',
                '中国有色金属报', '12-07',
                '哈图金矿探矿超额完成3%，坑内钻探10765.2米',
                '新疆有色集团西部黄金哈图金矿完成坑内钻探 10,765.2 米、坑探 643 米，金金属量完成年度计划 103%，超额完成年度探矿任务；技术团队同步梳理历史资料、建立数字化地质数据库并构建三维地质模型，支撑成矿预测与井下动态修正。')),

    (CAT_ZK, ni('https://news.metal.com/newscontent/2NXGRUVSDU7OKM2EEQ7PME4CJN23KCC4STI5IAQ-canadas-kraken-copper-nickel-cobalt-project-extends-mineralization-23-km-south-and-begins-metallurgical-testing',
                'SMM 国际站', '12-07',
                '加拿大Kraken铜镍钴矿化南延2.3公里，启动选冶试验',
                'Viridian Metals 12月4日公布加拿大拉布拉多 Kraken 铜镍钴项目新钻探成果，近地表矿化向南延伸 2.3 公里；三个钻孔见矿段均超 30 米、平均 39 米，VKS26-064 见 30.8 米、含钴 0.03%、镍 0.13%、铜 0.09%（折铜当量 0.37%）。已委托嘉能可 XPS 做矿物学分析与浮选试验，首批结果预计 2027 年一季度出炉，2027 年 1 月更新勘探目标。',
                orig_title='Canada’s Kraken Copper-Nickel-Cobalt Project Extends Mineralization 2.3 Km South and Begins Metallurgical Testing')),

    # ── 🌐 国际矿业动态 ─────────────────────────────────────────
    (CAT_GJ, ni('https://news.smm.cn/news/5QPRUSW2L362LFMYKWQMJLP2IHW3I4EGC37BVGA',
                '上海有色网', '12-07',
                '必和必拓与伦丁87亿美元开发阿根廷Vicuña铜金矿一期',
                '必和必拓与伦丁矿业分别公布阿根廷圣胡安省 Vicuña 铜金矿一期最终投资决定，投资总额 87 亿美元，双方各持 50%；一期先开发 Josemaria 矿床，计划 2030 年下半年投产，投产后前五年年均产铜 20 万吨、黄金 35 万盎司、白银 170 万盎司。德意志银行指出，恶劣天气、运营受阻与品位下降已使全球铜矿供应连续第二年几乎零增长。')),

    (CAT_GJ, ni('https://geoglobal.mnr.gov.cn/zx/kydt/hyyxdt/202612/t20261207_10386636.htm',
                '全球矿产资源信息系统', '12-07',
                '马里第三季度黄金产量33.8吨，同比增长12%',
                '马里矿业部数据显示，第三季度黄金产量由去年同期的 30.1 吨增至 33.8 吨，同比增长 12%，略高于政府预测的 33.3 吨；巴里克产量回升至 11.2 吨，B2Gold 以 12.1 吨居首；该国全年产量目标 43.2 吨。')),

    (CAT_GJ, ni('https://news.metal.com/newscontent/5JHXSIHQJH6KEZILGPTG3Q2MMNY2PIW75MLTGQA-korea-zincs-onsan-smelter-produced-610000-t-zinc-last-year-new-germanium-plant-to-add-1000-t-zinc-a-year-from-2028',
                'SMM 国际站', '12-07',
                '韩国锌业温山冶炼厂去年产锌61万吨，2028年新建锗厂',
                '韩国锌业 12月7日披露，蔚山温山冶炼厂去年产精锌 61 万吨、精铅 41.4 万吨，另有铜 3.3 万吨及约 20 种战略金属，约九成产品出口；公司正建年产约 14 吨高纯锗的专厂，2028 年上半年投产，回收系统每年可增锌 1,000 吨、铟 10 吨、铜 150 吨。美国田纳西 Crucible 冶炼厂设计处理 110 万吨原料、回收 12 种金属，2027 年开工、2029 年起分批投产。',
                orig_title='Korea Zinc’s Onsan smelter produced 610,000 t zinc last year; new germanium plant to add 1,000 t zinc a year from 2028')),

    (CAT_GJ, ni('https://geoglobal.mnr.gov.cn/zx/kygs/kygsrtz/202612/t20261207_10386639.htm',
                '全球矿产资源信息系统', '12-07',
                '埃克里普斯与优利时签署格陵兰稀土项目备忘录',
                '初级勘探公司埃克里普斯金属（Eclipse Metals）与商品贸易商优利时（Traxys）签署非约束性谅解备忘录，探讨格陵兰格伦讷代尔（Gronnedal）稀土项目的战略投资、项目融资、产品营销与承购安排。该矿床矿石资源量 2.08 亿吨、全稀土氧化物品位 0.7239%，其中镨钕氧化物 45.6 万吨。')),

    (CAT_GJ, ni('https://news.metal.com/newscontent/KBDUEVS3A7PC4O6IAJQGJ7NQBOVU4WPCIIOHW4I-drcs-buenassa-seeks-guarantee-for-60-million-credit-line-for-copper-cobalt-refinery',
                'SMM 国际站', '12-07',
                '刚果（金）Buenassa寻求6000万美元授信建铜钴精炼厂',
                '刚果（金）矿产品加工商 Buenassa 正寻求该国主权矿业基金 FOMIN 全额担保，以从本地银行 Rawbank 获得约 6,000 万美元授信，用于铜钴精炼厂前期工程与研究；一期位于卢阿拉巴省，投资约 7 亿美元，设计年产铜 3 万吨、钴 5,000 吨，投产时间已由 2027 年推迟至 2031 年，且尚未落实矿石供应。',
                orig_title='DRC’s Buenassa Seeks Guarantee for $60 Million Credit Line for Copper-Cobalt Refinery')),

    # ── 📜 政策与监管 ───────────────────────────────────────────
    (CAT_ZC, ni('https://geoglobal.mnr.gov.cn/zx/kczygl/zcdt/202612/t20261207_10386637.htm',
                '全球矿产资源信息系统', '12-07',
                '厄瓜多尔与美国签署关键矿产备忘录，拟吸引30亿美元投资',
                '12月3日，厄瓜多尔外长库瑞、美国内政部长伯古姆与厄国家矿业公司 Enami 共同签署谅解备忘录，拟为该国吸引约 30 亿美元矿业开发投资，并包含打击非法采矿合作；协议未明确具体项目，也未作出即期投资承诺。')),

    # ── 💰 并购与投资 ───────────────────────────────────────────
    (CAT_MA, ni('https://news.smm.cn/news/4IWGBOZBIR6B7TL266QEZKO2CG4GZHGEO7CLTNY',
                '上海有色网', '12-07',
                '南非金田提高对Northern Star报价，新增现金对价36亿澳元',
                '南非金田将收购 Northern Star 的每股现金对价上调 2.50 澳元至 9.75 澳元，换股比例维持每股换 0.3125 股，新增现金对价约 36 亿澳元，折算每股 26.83 澳元；金田初步估算合并可带来 40 亿至 50 亿美元协同价值，Northern Star 董事会称仍在评估。')),

    (CAT_MA, ni('https://news.metal.com/newscontent/FYKF4BH7LLQFQUVPTRP2DJMQQ53N33XPJHBG2LI-lindian-resources-secures-a70m-for-kazakhstan-rare-earth-plant-and-accelerates-feasibility-study',
                'SMM 国际站', '12-07',
                'Lindian配售募资7000万澳元，加速哈萨克斯坦稀土厂建设',
                '澳大利亚关键矿产公司 Lindian Resources 完成 7,000 万澳元单批配售，认购方为一家全球矿业基金与一家欧洲资源专项基金；资金用于哈萨克斯坦 SARECO 混合稀土碳酸盐厂试剂采购、许可与运营准备，该厂本月提前投产，同时加速溶剂萃取可行性研究。公司称将形成 Kangankunde 与 SARECO 两个独立现金创造单元。',
                orig_title='Lindian Resources Secures A$70M for Kazakhstan Rare Earth Plant and Accelerates Feasibility Study')),

    # ── 🏭 行业动态 ─────────────────────────────────────────────
    (CAT_HY, ni('https://news.smm.cn/news/LPOE5Q5RZHVFYYJSOMGIUSV2NPHAKFSLRPBWSFY',
                '上海有色网', '12-07',
                '有研粉材：新型散热铜粉已稳定用于华为昇腾910B芯片',
                '有研粉材 12月1日在投资者互动平台表示，公司与华为围绕新型散热铜粉合作研发两年，产品由公司独家供应、经下游客户最终供给华为，目前已稳定应用于昇腾 910B 芯片，其余型号仍在送样验证中。')),

    (CAT_HY, ni('https://news.smm.cn/news/QTL3YH4HJLS5B56HNFCFNQP2PBWPOOIN7Q7MKKY',
                '上海有色网', '12-07',
                '圣泉集团35亿元先进材料项目一期投产，含硅碳负极',
                '圣泉集团位于济南章丘刁镇的先进材料创新智造项目一期投产，含先进材料研发中心、千吨级树脂线、年产 2,000 吨低介电材料与 2,000 吨硅碳负极四个项目；项目总投资 35 亿元、占地 545 亩，规划形成年产 3 万吨芯片封装及 AI 服务器用电子材料、1.2 万吨硅碳负极能力。')),

    (CAT_HY, ni('https://www.ccmn.cn/news/ZX018/202612/a3f9bfb31636406785acfed6966da840.html',
                '长江有色网', '12-07',
                '铜精矿加工费归零，必和必拓逆势扩建41亿美元铜冶炼',
                '铜价高位运行而铜精矿现货加工费跌至零附近，2027 年长单谈判出现冶炼厂倒贴拿矿的讨论；必和必拓反手推进奥林匹克坝一期冶炼扩建，投入 32 亿至 41 亿美元，押注铜利润向资源端与一体化冶炼环节转移。')),

    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475852',
                '中国有色金属报', '12-07',
                '广期所锂电供需格局与期货实务交流会在成都召开',
                '氢氧化锂期货与期权正式挂牌上市后，广州期货交易所在成都举办锂电供需格局与期货实务交流会，由有色技经院主办、国泰君安期货协办，110 余名产业链代表参会，围绕锂供需、期货规则与套保实务交流研讨。')),

    # ── 💼 矿权交易 ─────────────────────────────────────────────
    (CAT_KQ, ni('https://ky.mnr.gov.cn/xycrgs/tkq/202612/t20261202_10379983.htm',
                '矿业权市场', '12-01',
                '翁牛特旗解放营子东沟金矿采矿权上部和深部普查探矿权协议出让',
                '赤峰市自然资源局公示，赤峰天峰矿业有限公司翁牛特旗解放营子东沟金矿采矿权垂直投影范围上部和深部普查探矿权以协议方式出让，矿种为金，面积 4.767000 平方千米，公示文号赤自然资矿公示〔2026〕055 号。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/xycrgs/tkq/202612/t20261202_10379982.htm',
                '矿业权市场', '12-01',
                '敖汉旗黄金梁矿区金矿采矿权深部详查探矿权协议出让',
                '赤峰市自然资源局公示，敖汉旗鑫浩矿业有限公司黄金梁矿区金矿采矿权垂直投影范围深部详查探矿权以协议方式出让，矿种为金，面积 2.236900 平方千米，公示文号赤自然资矿公示〔2026〕056 号。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/xycrgs/ckq/202612/t20261204_10383766.htm',
                '矿业权市场', '12-03',
                '枣庄中联水泥虎头山矿区水泥用灰岩矿周边资源采矿权协议出让',
                '枣庄市自然资源和规划局公示，枣庄中联水泥有限公司虎头山矿区水泥用灰岩矿周边资源采矿权以协议方式出让，面积 0.323000 平方千米，公示文号枣自资规采协〔2026〕2 号。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/ckzrgs/202612/t20261205_10385064.htm',
                '矿业权市场', '12-04',
                '突泉县黑顶山采石场采矿权转让公示，受让方为卓盛矿业',
                '突泉县自然资源局公示，突泉县九龙乡黑顶山采石有限公司将黑顶山采石场采矿权转让给内蒙古卓盛矿业有限责任公司，矿种为建筑用砂岩，面积 0.022400 平方千米，采矿权证号 C1522002019047250147860，公示文号县自然资采转示〔2026〕001 号。')),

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
    ('纽铜', CAT_SC),
    ('哈图', CAT_ZK),
    ('Kraken', CAT_ZK),
    ('Vicuña', CAT_GJ),
    ('马里', CAT_GJ),
    ('韩国锌业', CAT_GJ),
    ('格陵兰', CAT_GJ),
    ('Buenassa', CAT_GJ),
    ('厄瓜多尔', CAT_ZC),
    ('金田', CAT_MA),
    ('Lindian', CAT_MA),
    ('有研粉材', CAT_HY),
    ('圣泉', CAT_HY),
    ('必和必拓', CAT_HY),
    ('广期所', CAT_HY),
    ('解放营子', CAT_KQ),
    ('黄金梁', CAT_KQ),
    ('虎头山', CAT_KQ),
    ('黑顶山', CAT_KQ),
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
