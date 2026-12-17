# -*- coding: utf-8 -*-
"""
生成 2026-12-17 矿业资讯速览 index.html（周二）
- 12-14 的「今日新增」滚入「往期内容」（去 NEW 标记、按同类目合并）
- 30 天窗口（ARCHIVE_DAYS=30）回补历史条目
- 换入 12-14/12-15 采集的 18 条（is-new + NEW），更新计数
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

REPORT = '2026-12-17'
GRAB = '2026-12-17'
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
                         r'\g<1>2026年12月17日 星期四', html)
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
    (CAT_ZC, ni('https://news.smm.cn/news/IULJBWQHF57SZNHP5BK3OZG3AWETAZYFDF24MLA',
                '上海有色网', '12-16',
                '津巴布韦锂矿禁令进入倒计时！碳酸锂期货拉涨近6% 能源金属联袂走高',
                '12月16日，受津巴布韦锂精矿出口禁令将于2027年1月1日落地影响，碳酸锂主连盘中一度涨近6%、最高上探89,880元/吨，收涨5.31%报89,220元/吨；电池级碳酸锂现货均价上涨1,600元至88,500元/吨。津巴布韦矿业部长表示，内阁已成立部际委员会核查各矿本地加工进度，现行安排允许2026年12月31日前按配额过渡出口锂精矿，2027年起仅允许出口硫酸锂；2025年中国进口锂辉石中津巴布韦占比约15%。')),

    (CAT_ZC, ni('https://www.mining.com/brazil-weighs-rare-earth-export-curbs-over-trump-tariffs',
                'MINING.COM', '12-16',
                '巴西拟以稀土出口限制反制美国关税',
                '据CNN Brasil报道，巴西卢拉政府正评估对输美稀土及其他关键矿产实施出口许可限制或征税，以回应美国对巴西商品加征的关税；巴西唯一商业化稀土生产商Serra Verde（已由USA Rare Earth收购）被列为潜在对象。美国地质调查局数据显示巴西稀土储量约2,100万吨、居全球第二。巴西2026年9月颁布的关键矿产法允许监管机构审查可能威胁国家经济或地缘安全的国际供应协议。',
                orig_title='Brazil weighs rare earth export curbs over Trump tariffs')),

    # ── 📊 市场与价格 ───────────────────────────────────────────
    (CAT_SC, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=476028',
                '中国有色金属报', '12-14',
                '宏观面利空基本兑现 铜价陷入震荡格局',
                '长安期货分析称，11月铜价快速下行的两大宏观利空——美联储激进加息预期与科技板块调整引发的恐慌性抛售——已基本兑现；美国11月非农就业意外下降、9—10月合计下修7.8万人，美元指数盘中回落，金银铜整体反弹。1—9月全球铜矿产量1,713.3万吨、同比下降0.9%，10月我国铜矿进口216.7万吨、环比下降12.7%；国内现货铜价维持在10万元/吨上方，升水仍处2,000元/吨以上偏高区间，短期铜价或陷入震荡。')),

    (CAT_SC, ni('https://news.smm.cn/news/NGP5AMRPRLG7X24IPP4QCA6MPYBC3THJL3MIXCA',
                '上海有色网', '12-17',
                'WBMS：2026年10月全球精炼铜供应过剩11.18万吨',
                '世界金属统计局（WBMS）12月16日报告显示，2026年10月全球精炼铜产量为234.11万吨、消费量为222.92万吨，供应过剩11.18万吨；1—10月累计产量2,311.95万吨、消费量2,226.16万吨，累计过剩85.79万吨。10月全球铜精矿产量153.07万吨，1—10月累计产量1,517.07万吨。')),

    (CAT_SC, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475971',
                '中国有色金属报', '12-10',
                'LME新规重塑伦铝近端交割逻辑',
                '恒力期货分析称，LME收紧铝市场大额持仓规则、将部分金属品牌注册最低生产期限由12个月缩短至6个月并扩容交割品牌，核心为次日交割借出规则：最低持仓门槛由可用仓单库存的50%降至30%，触发后借出利率为前一日价格的0.5%。新规落地后，LME铝现货升水由400美元/吨上方快速回落至100美元/吨下方；但1—9月全球原铝产量5,465.99万吨、消费量5,461.78万吨，累计过剩4.21万吨，中期供应增量兑现仍将压制铝价。')),

    (CAT_SC, ni('https://www.mining.com/bmo-slashes-2027-gold-copper-forecasts',
                'MINING.COM', '12-16',
                'BMO下调2027年金价、铜价预测',
                'BMO资本市场将2027年金价预测下调23%至3,875美元/盎司，铜价预测下调9%至13,300美元/吨，铝价预测下调15%至2,963美元/吨，并下调98家矿业公司目标价；金价季度均价预计在第四季度前均低于4,000美元/盎司。该行同时将2027年铁矿石预测下调9%至92美元/吨，维持铀价预测，并称在基本金属中仍偏好铜而非铝和镍。',
                orig_title='BMO slashes 2027 gold, copper forecasts')),

    # ── 🏭 行业动态 ─────────────────────────────────────────────
    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=476015',
                '中国有色金属报', '12-14',
                '2026腾冲科学家论坛——锡铟科技创新论坛举行',
                '2026腾冲科学家论坛——锡铟科技创新论坛在云南腾冲举行，主题为“数智锡铟·绿创未来”，聚焦智能矿山、绿色冶金和锡铟新材料在AI算力、电子通信、新型能源等领域的前沿技术。论坛发布10项锡铟矿冶、新材料、智能制造科研成果，覆盖深部找矿、绿色选矿、低品位矿石及尾矿综合利用，并面向全球发布15项科技创新需求；300余名院士专家和企业代表参会。')),

    (CAT_HY, ni('http://static.cninfo.com.cn/finalpage/2026-12-17/1225730233.PDF',
                '巨潮资讯网', '12-17',
                '北方铜业：子公司签署2027—2029年铜精矿采购协议',
                '北方铜业（000737）12月17日公告，公司第十届董事会第十三次会议审议通过，同意全资子公司山西北方铜业有限公司与A公司签署铜精矿采购协议，合同期限为2027年至2029年，采购价格参照国际金属市场价格及铜精矿市场行情按约定定价机制确定。公司称合同有利于稳固原料供给渠道、提升铜精矿供应保障能力；2025年公司与A公司类似交易金额43.34亿元、占年度采购总额17.06%。')),

    # ── 🔍 找矿成果与勘查技术 ───────────────────────────────────
    (CAT_ZK, ni('https://geoglobal.mnr.gov.cn/zx/kcykf/resources_update/202612/t20261216_10398149.htm',
                '全球矿产资源信息系统', '12-16',
                '芬兰MOGB项目金资源量超200万盎司',
                '据Miningnews.net报道，北欧资源公司在芬兰中奥斯特罗博滕金矿带（MOGB）项目资源量超过200万盎司金当量。最近新增资源量来自委斯佩拉矿床，公司在该地区总矿石资源量5,740万吨、金品位1.09克/吨，折合金当量201万盎司，其中金167万盎司、铜7.1万吨、银350万盎司。钻探仍在继续，下一次资源量更新可能在2027年中。')),

    (CAT_ZK, ni('https://www.mining.com/ivanhoe-electric-hits-more-high-grade-copper-gold-silver-at-arizona-project',
                'MINING.COM', '12-17',
                '艾芬豪电气美国亚利桑那Gleeson项目再获高品位铜金银',
                '艾芬豪电气公布美国亚利桑那州Gleeson项目最新钻探结果：在1,247.77米深处见矿61.25米，铜品位0.96%、金0.79克/吨、银20.61克/吨，其中31.17米铜品位1.33%、金0.94克/吨、银29.52克/吨；高品位矿化位于首个发现孔以南400米，显示矿化系统可能进一步延伸。截至12月14日，公司在Gleeson控制19,627英亩矿权，计划2027年继续钻探。',
                orig_title='Ivanhoe Electric hits more high-grade copper-gold-silver at Arizona project')),

    (CAT_ZK, ni('https://news.smm.cn/news/SO6LXTLUCGT4LKEMFMNNHZEE2I7THBLUB6E2BTQ',
                '上海有色网', '12-15',
                '阿根廷阿尔塔铜金矿资源量上升',
                '据BNAmericas报道，加拿大阿尔德巴兰资源公司将阿根廷圣胡安省阿尔塔（Altar）铜金项目探明和推定资源量较2024年上调，铜资源量增长48%、金资源量增长87%，其中拉迪奥斑岩矿新增地下探明和推定矿石资源量2.86亿吨，含铜22.56亿磅、金166万盎司。项目预计初步投资16亿美元，日处理矿石6万吨、年均产铜当量12.14万吨；公司计划2027年申请阿根廷RIGI大型投资激励，2029年开建、2032年投产。')),

    # ── 💰 并购与投资 ───────────────────────────────────────────
    (CAT_MA, ni('https://www.mining.com/first-majestic-to-buy-endeavour-silver-for-2-6-billion',
                'MINING.COM', '12-16',
                'First Majestic拟以26亿美元收购Endeavour Silver',
                '加拿大First Majestic Silver同意以约26亿美元（主要为换股）收购Endeavour Silver，Endeavour股东每股获0.752股First Majestic股票加0.0001加元现金，报价较前一日纽约收盘价溢价32%。交易将把Terronera、Guanaceví等银矿并入，并使公司首次进入秘鲁（Kolpa矿）；合并后预计年产约3,700万盎司银当量，其中白银超2,000万盎司。交易预计2027年第二季度完成。',
                orig_title='First Majestic to buy Endeavour Silver for $2.6 billion')),

    (CAT_MA, ni('https://www.mining.com/sumitomo-backs-appians-400-million-namibia-copper-project',
                'MINING.COM', '12-16',
                '住友入股Appian纳米比亚Omico铜项目',
                '日本住友商事收购Appian Capital Advisory纳米比亚Omico铜项目5%股权，并签署未来共同投资合作框架谅解备忘录。Omico位于温得和克东北约140公里，预计年产铜约3万吨、初始矿山寿命16年，建设成本4亿至5亿美元，目标2至3年内投产；此前研究圈定探明及控制资源量1.23亿吨、铜品位0.51%，世界银行旗下IFC持股约10%。',
                orig_title='Sumitomo backs Appian’s $400 million Namibia copper project')),

    # ── 🌐 国际矿业动态 ─────────────────────────────────────────
    (CAT_GJ, ni('https://www.mining.com/rio-tinto-hindalco-tie-up-for-indian-aluminum-smelter-expansion',
                'MINING.COM', '12-16',
                '力拓与Hindalco拟合资扩建印度Mahan铝冶炼厂',
                '力拓与印度铝业Hindalco签署初步协议，拟成立合资公司扩建后者位于印度中央邦的Mahan铝冶炼厂，新增约37.5万吨/年原铝产能，使总产能由当前37.1万吨/年提升至约74.6万吨。力拓将持少数股权并授权冶炼技术，Hindalco提供现有基础设施和制造经验；协议不具约束力，投资额、股权比例和商业条款尚待确定。',
                orig_title='Rio Tinto, Hindalco tie up for Indian aluminum smelter expansion')),

    (CAT_GJ, ni('https://www.mining.com/us-advances-metals-companys-seabed-mining-bid',
                'MINING.COM', '12-16',
                '美国推进The Metals Company深海采矿申请',
                '美国国家海洋和大气管理局（NOAA）12月14日认证The Metals Company美国子公司提交的深海采矿勘探与商业开采联合申请，涉及克拉里昂-克利珀顿区约6.5万平方公里国际水域富含镍、铜、钴、锰的多金属结核。NOAA仍需完成环境影响评价并决定是否发放许可；公司称已投入超7.5亿美元，估计商业采区含6.19亿吨湿结核。',
                orig_title='US advances Metals Company’s seabed mining bid')),

    # ── 💼 矿权交易 ─────────────────────────────────────────────
    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261215_10394330.htm',
                '矿业权市场', '12-15',
                '新疆若羌县尧南锂铍矿勘查探矿权挂牌出让',
                '自然资源部组织新疆维吾尔自治区自然资源厅挂牌出让新疆若羌县尧南锂铍矿勘查探矿权（公告文号ZRZYBKYQCR〔2026〕025-02号），勘查矿种为锂矿，位于巴州若羌县，面积54.6974平方千米，拟出让年限5年，起始价164.0922万元，出让收益率1.4%；网上报名时间为2026年12月15日至2027年1月26日，挂牌时间为2027年1月27日至2月16日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261215_10394329.htm',
                '矿业权市场', '12-15',
                '新疆和田县大红柳滩北一区锂铍矿勘查探矿权挂牌出让',
                '自然资源部组织新疆维吾尔自治区自然资源厅挂牌出让新疆和田县大红柳滩北一区锂铍矿勘查探矿权（公告文号ZRZYBKYQCR〔2026〕025-10号），勘查矿种为锂矿，位于和田地区和田县，面积4.9654平方千米，拟出让年限5年，起始价29.7924万元，出让收益率1.4%；网上报名时间为2026年12月15日至2027年1月26日，挂牌时间为2027年1月27日至2月16日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261216_10396143.htm',
                '矿业权市场', '12-15',
                '吉林省白山市浑江区库仓沟金及多金属勘查探矿权挂牌出让',
                '吉林省公共资源交易中心受吉林省自然资源厅委托，挂牌出让吉林省白山市浑江区库仓沟金及多金属勘查探矿权（公告文号吉公交矿探挂字〔2026〕30号），勘查矿种为金矿，位于白山市，面积14.9357平方千米，拟出让年限5年，起始价448.071万元，出让收益率2.3%，交易保证金300万元；报名时间为2027年1月28日至2月16日，挂牌时间为2027年1月28日至2月17日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/tkzrgs/202612/t20261216_10396129.htm',
                '矿业权市场', '12-15',
                '陕西省宁强县杜家湾金矿勘探探矿权转让公示',
                '陕西省自然资源厅公示陕西省宁强县杜家湾金矿勘探探矿权转让（公示文号陕自然资转公示〔2026〕3号），转让方为河南省第四地质大队有限公司，受让方为陕西宁强广明矿业有限公司，转让价格338.51万元，转让方式为出售；勘查矿种为金矿，位于汉中市宁强县，面积1.2159平方千米，公示期为2026年12月16日至12月29日。')),

    (CAT_KQ, ni('http://static.cninfo.com.cn/finalpage/2026-12-17/1225729881.PDF',
                '巨潮资讯网', '12-17',
                '国城矿业：子公司取得金平县老虎冲铜矿采矿权证及采矿许可证',
                '国城矿业（000688）12月17日公告，全资子公司金平植云铜业有限公司已取得云南省自然资源厅核发的金平县老虎冲铜矿《不动产权证书（采矿权）》和《采矿许可证》，面积1.0122平方公里，开采矿种为铜矿、地下开采，开采深度300米至80米，权利期限2026年12月14日至2036年12月13日，有效期十年。公司称将增厚铜矿资源储备，有序推进矿山开发建设。')),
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
    ('津巴布韦锂矿', CAT_ZC),
    ('巴西拟以稀土', CAT_ZC),
    ('铜价陷入震荡', CAT_SC),
    ('WBMS', CAT_SC),
    ('LME新规', CAT_SC),
    ('BMO下调', CAT_SC),
    ('腾冲科学家论坛', CAT_HY),
    ('北方铜业', CAT_HY),
    ('MOGB', CAT_ZK),
    ('Gleeson', CAT_ZK),
    ('阿尔塔', CAT_ZK),
    ('First Majestic', CAT_MA),
    ('Sumitomo', CAT_MA),
    ('Rio Tinto', CAT_GJ),
    ('Metals Company', CAT_GJ),
    ('尧南', CAT_KQ),
    ('大红柳滩', CAT_KQ),
    ('库仓沟', CAT_KQ),
    ('杜家湾', CAT_KQ),
    ('国城矿业', CAT_KQ),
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
