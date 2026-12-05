# -*- coding: utf-8 -*-
"""
生成 2026-12-05 矿业资讯速览 index.html（周六）
- 12-04 的「今日新增」滚入「往期内容」（去 NEW 标记、按同类目合并）
- 30 天窗口（ARCHIVE_DAYS=30）回补历史条目
- 换入 12-04/12-05 采集的 22 条（is-new + NEW），更新计数
- 价格卡：国内 SHFE/上金所/GFEX 与 LME 均为最近已收盘交易日（12-04），全部由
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

REPORT = '2026-12-05'
GRAB = '2026-12-05'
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
                         r'\g<1>2026年12月05日 星期六', html)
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
    (CAT_SC, ni('https://news.smm.cn/news/BMU5W2HFRICDHNC237YUBBHIE6O3TYDOLPIL5NQ',
                '上海有色网', '12-04',
                '花旗下调3个月金价目标至3,700美元/盎司',
                '花旗在《2027 年大宗商品市场展望》中将 0—3 个月金价目标由 4,500 美元下调至 3,700 美元/盎司，6—12 个月由 5,000 下调至 4,200 美元；对铜短期持中性看法、2027 年看至约 13,000 美元/吨，铝 6—12 个月目标约 2,500 美元/吨。')),

    (CAT_SC, ni('https://news.metal.com/newscontent/B5I2FVAIT35OB6FQIBPZPVDLBLRP6YGRT2VEHDA-cochilco-sees-chile-copper-output-up-30-in-2027-after-84-fall',
                'SMM 国际站', '12-04',
                'Cochilco：智利铜产量今年降8.4%，2027年仅回升3.0%',
                '智利铜业委员会（Cochilco）预计该国 2027 年铜矿产量仅回升 3.0% 至 508 万吨，今年则下降 8.4%，减产主要来自三座矿山。SMM 进口铜精矿 TC 指数 12 月 4 日为 -199.72 美元/吨，去年同期为 -42.86 美元/吨。',
                orig_title="Cochilco sees Chile copper output up 3.0% in 2027 after 8.4% fall")),

    (CAT_SC, ni('https://news.smm.cn/news/34VL76RTKAK7LU7WOLBV3VEV5BGBB2AL7NOZFLQ',
                '上海有色网', '12-05',
                '美国11月非农爆冷，金银连涨两周、沪锡周涨3.05%',
                'SMM 12 月 5 日隔夜行情：内盘基本金属普涨，沪铜涨 1.17%、沪锡涨 0.77% 且周线涨 3.05%；LME 铜跌 0.31%、锡跌 2.17%，周线仍分别涨 1.1%、2.48%。COMEX 黄金涨 1.3% 至 3,820.1 美元/盎司、连涨两周，白银周涨 6.4%。')),

    # ── 📜 政策与监管 ───────────────────────────────────────────
    (CAT_ZC, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475796',
                '中国有色金属报', '12-04',
                '有色协会支持商务部就欧盟CBAM扩围公开征求意见',
                '中国有色金属工业协会 12 月 1 日发布声明，坚决支持商务部就欧盟碳边境调节机制（CBAM）及其扩大适用范围提案对中国贸易的影响公开征求意见。CBAM 已于 2026 年 1 月生效，覆盖铝、水泥、化肥、氢、钢铁等产品，并已提出扩围提案。')),

    # ── 🔍 找矿成果与勘查技术 ───────────────────────────────────
    (CAT_ZK, ni('https://www.cgs.gov.cn/ywdt/dwdt/202612/t20261204_873903.html',
                '中国地质调查局', '12-04',
                '牡丹江中心在黑龙江集贤新发现多条工业矿体',
                '中国地质调查局牡丹江中心「黑龙江集贤地区战略性矿产找矿靶区优选与评价」项目野外工作收官。三年累计圈定金、铜、铅锌等数十处化探综合异常，新发现铅锌银、石墨、钨、铁等多条工业矿体，并提交一批优质找矿靶区与重点区块。')),

    (CAT_ZK, ni('https://www.cgs.gov.cn/ywdt/dwdt/202612/t20261204_873898.html',
                '中国地质调查局', '12-04',
                '武汉地调中心建立方解石铀—铅激光微区定年方法',
                '武汉地质调查中心依托激光剥蚀系统与多接收电感耦合等离子体质谱仪联用装置，建立方解石铀—铅激光微区定年方法，攻克信号弱、精度低、普通铅含量高等难点，可为成矿流体演化、断裂活动时序提供原位年代学手段。')),

    (CAT_ZK, ni('https://geoglobal.mnr.gov.cn/zx/kygs/kygsyj/202612/t20261204_10385061.htm',
                '全球矿产资源信息系统', '12-04',
                'ABx确认迪普里兹矿床富集重稀土',
                'ABx 集团称澳大利亚塔斯马尼亚州迪普里兹矿床镝铽平均品位 0.0048%，高于资源量 0.0036% 的水平。矿床矿石资源量 8,900 万吨、全稀土氧化物品位 0.0844%，镝铽占比 5.9%、钇占 27%，170 个钻孔中首批 31 个见矿。')),

    # ── 🏭 行业动态 ─────────────────────────────────────────────
    (CAT_HY, ni('https://news.smm.cn/news/5E7B3IPIHBZXQL5API6M4G73W237KO6I5PWKUXA',
                '上海有色网', '12-04',
                '铜陵有色推动米拉多铜矿二期采矿合同签署',
                '铜陵有色 12 月 3 日在投资者互动平台表示，控股子公司中铁建铜冠与米拉多铜矿经营主体正与厄瓜多尔主管部门沟通，推动二期工程《采矿合同》签署落地。二期工程 2025 年 5 月基本建成并完成试车，原计划 2026 年初投产，因合同未签而延期。')),

    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475810',
                '中国有色金属报', '12-04',
                '云锡锡业分公司入选国家卓越级智能工厂',
                '工信部公布 2026 年度卓越级智能工厂名单，云锡锡业分公司入选。其全员劳动生产率达国内平均水平 3.9 倍，综合能耗累计下降 24.4%，锡锭浇铸实现无人化，全厂锡金属回收率提升至 98%，关键工序数控化率 97%。')),

    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475795',
                '中国有色金属报', '12-04',
                '甘肃铜铅锌创新联合体扩容至26家，尾矿年多回收锌2,300吨',
                '由白银有色牵头的甘肃省铜铅锌资源高值高效利用创新联合体 11 月 30 日在兰州召开理事会，新增 7 家单位、成员扩至 26 家。其自主研发 D23 选矿药剂并配套建成尾矿回收示范工程，每年多回收锌金属 2,300 吨以上，高品质锌锭纯度超 99.997%。')),

    # ── 🌐 国际矿业动态 ─────────────────────────────────────────
    (CAT_GJ, ni('https://www.mining.com/worlds-biggest-mining-companies-lose-617-billion-in-three-months-as-copper-joins-the-rout',
                'MINING.COM', '12-04',
                '全球50大矿企三个月市值蒸发6,170亿美元',
                'MINING.COM TOP 50 显示，50 家最大矿企 11 月末合计市值 1.91 万亿美元，11 月单月缩水 1,270 亿美元（-6.2%）、连续三个月下跌，较 8 月末减少 6,170 亿美元。铜 11 月跌 15.6% 至 5.46 美元/磅，基金八周内削减铜期货头寸 97 亿美元。',
                orig_title="World’s biggest mining companies lose $617 billion in three months as copper joins the rout")),

    (CAT_GJ, ni('https://www.mining.com/militants-attack-barrick-minings-reko-diq-project-in-pakistan',
                'MINING.COM', '12-04',
                '武装分子袭击巴里克巴基斯坦Reko Diq项目',
                '巴里克矿业称其位于巴基斯坦俾路支省的 Reko Diq 铜金项目 12 月 4 日遭武装分子袭击。俾路支省首席部长称数人被劫持、含外国公民，安全部队正开展解救行动。该项目巴里克持股 50%，公司此前已因安全形势放缓开发并将审查延至 2027 年中。',
                orig_title='Militants attack Barrick Mining’s Reko Diq project in Pakistan')),

    (CAT_GJ, ni('https://www.mining.com/critical-metals-completes-pilot-plant-build-at-tanbreez-rare-earth-project-in-greenland',
                'MINING.COM', '12-04',
                'Critical Metals格陵兰Tanbreez中试厂建成投运',
                'Critical Metals（纳斯达克：CRML）宣布格陵兰南部 Tanbreez 稀土项目中试厂建设安装完成、冶金实验室投运，已堆存约 600 吨大样，目标 2027 年一季度产出预生产精矿。该矿全稀土氧化物资源量 2,820 万吨、重稀土占比约 27%。',
                orig_title='Critical Metals completes pilot plant build at Tanbreez rare earth project in Greenland')),

    (CAT_GJ, ni('https://www.mining.com/namibia-court-clears-hurdle-to-elizabeth-bay-mine-restart',
                'MINING.COM', '12-04',
                '纳米比亚法院放行Elizabeth Bay钻石矿复产',
                '荷兰私募 Kenzoll Capital 取得纳米比亚高等法院命令，在复产准备期间保护 Elizabeth Bay 钻石矿的矿权与资产，禁止股东 MSF Commercials Investments 未经同意出售股权或矿权。该矿由 Sperrgebiet Diamond Mining 持有。',
                orig_title='Namibia court clears hurdle to Elizabeth Bay mine restart')),

    # ── 💰 并购与投资 ───────────────────────────────────────────
    (CAT_MA, ni('http://static.cninfo.com.cn/finalpage/2026-12-05/1225710003.PDF',
                '巨潮资讯网', '12-05',
                '淮北矿业8.58亿元收购两公司股权并投建达拉布特一号井',
                '淮北矿业拟以现金 76,028.82 万元收购控股股东旗下兵能煤业 51% 股权、9,804.17 万元收购天滦投资 49% 股权，合计 8.58 亿元；收购后以兵能煤业为实施主体投建达拉布特一号井项目，预计总投资 117.70 亿元，其中探矿权价款 34.90 亿元。')),

    (CAT_MA, ni('http://static.cninfo.com.cn/finalpage/2026-12-05/1225710291.PDF',
                '巨潮资讯网', '12-05',
                '中铝国际1元剥离三家亏损项目公司股权',
                '中铝国际及全资子公司六冶拟以 1 元对价，将所持云南宁永、临云、临双三家高速公路项目公司各 15% 股权及运营期资金缺口筹集义务转让给中铝资产，同步解除约 84.41 亿元银行贷款担保，约 26 亿元资金缺口义务转由中铝资产承担。')),

    (CAT_MA, ni('https://news.metal.com/newscontent/3DU2DT5KDCGSFT6PRNIYK6NMR256QO3TZV4BA5Y-thor-approves-douta-development-and-pays-us56-million-epc-advance-in-senegal',
                'SMM 国际站', '12-04',
                'Thor批准塞内加尔Douta金矿开发，向北方工业付5,600万美元',
                'Thor Explorations 12 月 1 日签署 Douta 采矿协议并批准最终投资决定，与北方工业签署 2.23 亿美元 EPC 合同、已付 5,600 万美元预付款，磨机已订购。项目资本开支由 2.53 亿美元升至 3.00 亿美元，首批金目标 2028 年三季度。',
                orig_title='Thor approves Douta development and pays US$56 million EPC advance in Senegal')),

    (CAT_MA, ni('https://www.mining.com/kavango-expands-zimbabwe-gold-portfolio-with-nara-deal',
                'MINING.COM', '12-04',
                'Kavango完成津巴布韦Nara金矿收购',
                'Kavango Resources（伦交所：KAV）完成 Nara 金矿项目收购并成为唯一股东，项目含 45 个金矿权、面积约 415 公顷，两座历史金矿累计产金 91,000 盎司、平均品位 9.76 克/吨。Purebond 已承诺认购等值 500 万美元股份，用于收购与项目开发。',
                orig_title='Kavango expands Zimbabwe gold portfolio with Nara deal')),

    # ── 💼 矿权交易 ─────────────────────────────────────────────
    (CAT_KQ, ni('http://static.cninfo.com.cn/finalpage/2026-12-05/1225709055.PDF',
                '巨潮资讯网', '12-05',
                '山东黄金3,356万元竞得乳山宋家庄外围金矿探矿权',
                '全资子公司山东金洲矿业 12 月 4 日以 3,356 万元竞得山东省乳山市宋家庄外围金矿普查探矿权，区块面积 10.92 平方千米、勘查程度为普查，与在产宋家庄矿区南、东、北三面无缝衔接，首次出让期 5 年。成交公示完成前结果仍存不确定性。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261205_10385082.htm',
                '矿业权市场', '12-04',
                '江西德兴东风金矿13.99平方千米探矿权挂牌出让',
                '江西省自然资源厅以网上挂牌方式出让德兴市东风金矿勘查探矿权（赣自然资网交矿〔2026〕49 号），勘查矿种为金矿，区块面积 13.99 平方千米，位于上饶市德兴市。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/jggs/jjgs/202612/t20261205_10385067.htm',
                '矿业权市场', '12-04',
                '江西铜鼓水口铜多金属探矿权7,743万元成交',
                '铜鼓县兴丰矿业有限公司以 7,743.39 万元竞得江西省铜鼓县水口铜多金属勘查探矿权，区块面积 5.57 平方千米、勘查程度为草根阶段，起始价 18.39 万元、出让收益率 1.2%，出让年限 5 年，成交时间 12 月 3 日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/jggs/jjgs/202612/t20261205_10385066.htm',
                '矿业权市场', '12-04',
                '江西赣县麒鹿山铜多金属探矿权5,218万元成交',
                '江西省金畲矿业贸易有限公司以 5,218.5 万元竞得赣州市赣县区麒鹿山铜多金属矿勘查探矿权，区块面积 4.09 平方千米、勘查程度为草根阶段，起始价 13.5 万元、出让收益率 1.2%，出让年限 5 年。')),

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
    ('花旗', CAT_SC),
    ('Cochilco', CAT_SC),
    ('非农', CAT_SC),
    ('CBAM', CAT_ZC),
    ('集贤', CAT_ZK),
    ('方解石', CAT_ZK),
    ('迪普里兹', CAT_ZK),
    ('米拉多', CAT_HY),
    ('锡业分公司', CAT_HY),
    ('甘肃铜铅锌', CAT_HY),
    ('50大矿企', CAT_GJ),
    ('Reko Diq', CAT_GJ),
    ('Tanbreez', CAT_GJ),
    ('Elizabeth Bay', CAT_GJ),
    ('淮北矿业', CAT_MA),
    ('中铝国际', CAT_MA),
    ('Douta', CAT_MA),
    ('Kavango', CAT_MA),
    ('宋家庄', CAT_KQ),
    ('东风金矿', CAT_KQ),
    ('水口铜多金属', CAT_KQ),
    ('麒鹿山', CAT_KQ),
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
