# -*- coding: utf-8 -*-
"""
生成 2026-12-23 矿业资讯速览 index.html（周三）
- 12-22 的「今日新增」滚入「往期内容」（去 NEW 标记、按同类目合并）
- 30 天窗口（ARCHIVE_DAYS=30）回补历史条目
- 换入 12-22/12-23 采集并核实的 22 条（is-new + NEW），更新计数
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

REPORT = '2026-12-23'
GRAB = '2026-12-23'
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
                         r'\g<1>2026年12月23日 星期三', html)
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
    (CAT_ZC, ni('https://news.smm.cn/news/RJX4R3J2AZSFGJEWR6JNZ3WLOPZO7AUEPAP6ZXQ',
                '上海有色网', '12-22',
                '巴墨加三国扩大关键矿产合作',
                '据BNAmericas网站报道，巴西、墨西哥和加拿大在G20会议期间商定扩大关键矿产合作，计划共建安全、可持续、多元化的区域关键矿产价值链，并推动负责任采矿、环境可持续性与技术合作。三国部长将制定工作计划，并于2027年再次会晤。')),

    (CAT_ZC, ni('https://news.smm.cn/news/B2UFB4VVBN35AJOCNFXUYRB42KULEAJ5SWMHTHY',
                '上海有色网', '12-21',
                '加拿大对含俄罗斯钢铝的进口产品加征25%附加税',
                '加拿大财政部公布，自2026年12月17日起对部分非美国进口产品加征25%附加税，涵盖含在俄罗斯熔炼并浇铸的钢、或在俄罗斯冶炼并铸造的铝的产品。判定基于钢的初次熔炼浇铸地或铝的冶炼铸造地而非最终出口国，经第三国加工不能豁免，钢板、铝挤压材等被列入范围。')),

    (CAT_ZC, ni('https://news.smm.cn/news/FZVE7QBL2UO6XEVKEUQRTVARRBLCRUGEIVJYGDQ',
                '上海有色网', '12-18',
                '欧盟与印度正式签署自贸协定 汽车关税双向下调',
                '欧盟与印度12月16日在布鲁塞尔正式签署自由贸易协定。印度将欧盟燃油车及非插电式混合动力车整车关税从最高110%分阶段降至10%，并设年度优惠配额；欧盟将印度燃油车及非插电式混合动力车配额内关税从8%降至零，纯电动及插电式混合动力车型另设单独配额。')),

    # ── 📊 市场与价格 ───────────────────────────────────────────
    (CAT_SC, ni('https://news.smm.cn/news/4RGLFFZXUQSFJACEPOGQIERWI7EUJV3OEX6XP5A',
                '上海有色网', '12-23',
                '期铜回落至12000美元下方，美国芯片限制措施重燃AI热潮担忧【LME收盘】',
                '12月22日伦敦金属交易所三个月期铜下跌59美元（-0.49%），收报每吨11,943.0美元；美国国会审议通过含AI芯片出口限制的《2026年出口管制现代化法案》，重燃市场对AI热潮的担忧。LME三个月期锌是唯一上涨的基本金属，铝、铅、镍、锡均下跌。')),

    (CAT_SC, ni('https://news.smm.cn/news/TAVPOFXKNGPKBCX63BAMNT7JQVMDQGANTGAXPIA',
                '上海有色网', '12-21',
                '海关总署：中国11月氧化铝出口量同比上升76.67%',
                '海关总署数据显示，中国2026年11月氧化铝出口量为296,748.43吨，环比上升20.77%、同比上升76.67%，其中向俄罗斯出口176,800.79吨。11月氧化铝进口量229,273.68吨，环比上升67.49%、同比下降1.34%。')),

    (CAT_SC, ni('https://news.smm.cn/news/5I6YX3VE7KU5LASACVTBF35UBRE2EPNUTOVT2WY',
                '上海有色网', '12-21',
                '海关总署：中国11月原铝进口量同比上升29.87%',
                '海关总署数据显示，中国2026年11月原铝进口量为189,944.64吨，环比上升4.71%、同比上升29.87%，其中自俄罗斯进口170,023.30吨、同比上升66.78%。11月原铝出口量31,632.66吨，环比上升0.41%、同比下降40.47%。')),

    (CAT_SC, ni('https://news.smm.cn/news/JGOEV7Y6UMDWDFNWZSFSYOK3DKMYI7VHAPJ644I',
                '上海有色网', '12-21',
                '2026年10月几内亚铝土矿出口量为13,853,998.7吨',
                '几内亚统计局数据显示，2026年10月几内亚出口铝土矿13,853,998.7吨、氧化铝32,241吨；2026年9月出口铝土矿19,588,970.7吨、氧化铝30,291吨。')),

    (CAT_SC, ni('https://www.ccmn.cn/news/ZX003/202612/56218e99cba94f169cb5c8ee27364d4c.html',
                '长江有色网', '12-23',
                '【黄金】加息预期重燃三连跌 晚间PCE引爆年末多空决战',
                '12月23日长江有色市场速评指出，美国芯片管制法案落地触发中欧联合反制，中东地缘推升布伦特原油单日上涨3.6%，美联储加息预期重燃，黄金三连跌并击穿三周支撑位。贵金属与工业金属集体承压回调，大宗商品走势明显分化，年末进入多空决战窗口。')),

    # ── 🏭 行业动态 ─────────────────────────────────────────────
    (CAT_HY, ni('https://news.smm.cn/news/MCSD7XBUNQQIRAK4R2VLFAHZDEBYLVT6ND4HAYA',
                '上海有色网', '12-23',
                '磷酸铁锂满产满销！天原股份1万吨钠电正极项目落地四川宜宾',
                '天原股份12月21日公告，全资子公司宜宾天原锂电新材拟与宜宾沿江建设投资集团共同设立合资公司，注册资本1亿元、天原锂电持股80%。合资公司将在宜宾市三江新区投资建设年产1万吨钠电正极材料项目，计划总投资1.34亿元，建设期约12个月。')),

    (CAT_HY, ni('https://news.smm.cn/news/LIHGLADUTQCPWRO76MUXNXY2S4F6UKIPIYIMKCQ',
                '上海有色网', '12-18',
                '亿纬锂能向千航锂电供1GWh电芯 工程机械成了磷酸铁锂的新出口',
                '亿纬锂能与安徽千航新能源科技签署战略合作协议，围绕工业工程与商用车领域开展1GWh动力电芯合作：亿纬锂能供应大容量磷酸铁锂电芯并承担规模化生产交付，千航锂电负责终端渠道与PACK系统集成，产品覆盖电动叉车、高空作业车、微挖及装载机等工程机械。')),

    # ── 🔍 找矿成果与勘查技术 ───────────────────────────────────
    (CAT_ZK, ni('https://news.smm.cn/news/OPXJNWHMZPLZJIPSFRCOFC5FMIUA4I7CROPGKLY',
                '上海有色网', '12-18',
                'Talon金属公司在Boulderdash发现第二个镍铜矿化体',
                'Talon Metals在其位于美国密歇根州上半岛的Boulderdash镍铜勘探区发现第二个矿化通道，Boulderdash East的26BD0051号钻孔自237.4米深处截获5.83米、镍品位2.74%、铜品位0.90%的矿化，并伴生钴、铂、钯和金。该发现位于在产的Eagle矿西北约13公里处，可依托现有采矿和加工基础设施推进。')),

    (CAT_ZK, ni('https://www.mining.com/abrasilver-study-boosts-diablillos-production-potential',
                'MINING.COM', '12-22',
                '阿布拉银矿PEA：Diablillos堆浸扩建可提升白银当量产量44%',
                'AbraSilver Resource发布阿根廷Diablillos银金项目初步经济评估，拟投资3.84亿美元建设堆浸扩建工程，将年均白银当量产量提升约44%，并在矿山全生命周期新增约50万盎司黄金当量。扩建资金预计全部由经营现金流覆盖，初始建设投资7.22亿美元不变；按5%折现率，项目税后净现值增加约1.1亿美元（约4%）。',
                orig_title='AbraSilver study boosts Diablillos production potential')),

    (CAT_ZK, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475851',
                '中国有色金属报', '12-07',
                '超额完成3%，哈图金矿地质探矿工作取得新突破',
                '新疆有色集团西部黄金哈图金矿今年已指导完成坑内钻探10,765.2米、坑探643米，金金属量完成年度计划的103%，超额完成年度探矿任务。矿区建立数字化地质数据库与三维地质模型，并将勘探重心转向主矿体深部与边部，以坑内钻探为主攻方向，联合外部团队运用广域电磁仪开展深部物探。')),

    # ── 🌐 国际矿业动态 ─────────────────────────────────────────
    (CAT_GJ, ni('https://www.mining.com/lloyds-metals-signs-term-sheet-to-revive-panguna-copper-gold-mine',
                'MINING.COM', '12-22',
                '印度Lloyds签署条款书 拟重启巴布亚新几内亚Panguna铜金矿',
                '印度Lloyds Metals and Energy子公司Lloyds Panguna Metals与布干维尔政府签署条款书，成为Panguna铜金矿重启项目的开发合作伙伴，有权在预计超过25年的项目全生命周期内开发、运营并销售产品。前运营商估算该矿指示及推断资源含铜530万吨、金1,930万盎司；正式协议预计2027年完成。',
                orig_title='Lloyds Metals signs term sheet to revive Panguna copper-gold mine')),

    (CAT_GJ, ni('https://geoglobal.mnr.gov.cn/zx/kygs/kygsyj/202612/t20261222_10405603.htm',
                '全球矿产资源信息系统', '12-22',
                '英美集团一铜矿被智利勒令停产10天',
                '智利环境监管机构（SMA）已下令英美资源集团暂停洛斯布朗西斯（Los Bronces）铜矿生产10天，此前认定该矿排放污染了圣弗朗西斯克河。SMA还提出三项环境指控，若成立英美资源面临最高1380万美元罚款、矿山关闭或环境许可吊销；2025年该矿生产铜16.46万吨。')),

    (CAT_GJ, ni('https://www.mining.com/congo-clears-eight-miners-to-resume-copper-shipments',
                'MINING.COM', '12-22',
                '刚果（金）放行8家矿企恢复铜出口',
                '刚果（金）海卡坦加海关称，在因燃料使用问题暂停45家企业铜出口后，已放行至少8家矿企恢复出口；12月17日通知称7家公司已说明石油产品使用情况，包括紫金矿业、中国有色矿业、浙江华友钴业旗下单位，凯鹏矿业也已通知物流商可恢复出口。嘉能可、洛阳钼业旗下CMOC、艾芬豪及紫金旗下卡莫阿-卡库拉不在暂停令范围内，但全国钴出口禁令仍在实施。',
                orig_title='Congo clears eight miners to resume copper shipments')),

    # ── 💰 并购与投资 ───────────────────────────────────────────
    (CAT_MA, ni('https://www.mining.com/rio-tinto-doubles-mcewen-copper-stake-in-228-million-deal',
                'MINING.COM', '12-22',
                '力拓2.28亿美元增持McEwen Copper至35.4%',
                '力拓以每股38美元收购McEwen Copper 600万股（占总股本18.2%），交易总额2.28亿美元，持股比例升至35.4%，对这家阿根廷Los Azules铜矿开发商估值约12.5亿美元，较2024年10月融资溢价27%。Stellantis出售全部持股并退出，Los Azules 2025年可行性研究估算初期投资31.7亿美元，投产后21年均产阴极铜14.82万吨。',
                orig_title='Rio Tinto doubles McEwen Copper stake in $228 million deal')),

    (CAT_MA, ni('http://static.cninfo.com.cn/finalpage/2026-12-23/1225738148.PDF',
                '巨潮资讯网', '12-23',
                '有研新材：转让有研稀土45%股份及有研国晶辉51%股权交割完成',
                '有研新材（600206）12月23日公告，公司以非公开协议方式将持有的有研稀土45%股份及有研国晶辉51%股权转让给控股股东中国有研科技集团的交割已完成，两家公司不再纳入公司合并报表范围。公司就有研稀土过渡期损益补偿17,960,422.96元，并收到有研国晶辉过渡期收益8,206,878.88元。')),

    # ── 💼 矿权交易 ─────────────────────────────────────────────
    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/ckq/202612/t20261223_10405618.htm',
                '矿业权市场', '12-22',
                '怀集县采矿权网上挂牌出让公告',
                '怀集县自然资源局以网上挂牌方式出让广东省怀集县桥头镇京金矿区砖瓦用砂岩矿采矿权（肇公易怀矿告字〔2026〕1号），矿区面积0.1155平方千米，开采标高+230米至+110米。评审备案资源量（控制+推断）159.84万立方米，其中控制资源量115.48万立方米、推断资源量44.36万立方米。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/tkzrgs/202612/t20261223_10405609.htm',
                '矿业权市场', '12-22',
                '内蒙古自治区额济纳旗红红柳镍金多金属矿详查探矿权转让公示',
                '阿拉善盟自然资源局公示内蒙古安泰采矿有限责任公司将内蒙古自治区额济纳旗红红柳镍金多金属矿详查探矿权转让给内蒙古奕皓矿业有限公司（内自然资探转示〔2026〕041号），勘查矿种为镍矿，面积16.7241平方千米，勘查许可证有效期至2030年12月9日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/ckzrgs/202612/t20261223_10405608.htm',
                '矿业权市场', '12-22',
                '武川县奎素金矿区Ⅰ号脉采矿权转让公示',
                '呼和浩特市自然资源局公示武川县中后河岩金矿业有限公司将武川县奎素金矿区Ⅰ号脉采矿权转让给武川县星豪矿业有限公司（内自然资采转示〔2026〕028号），开采矿种为金矿，矿区面积0.48平方千米，采矿许可证有效期2024年6月28日至2027年6月27日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/xycrgs/tkq/202612/t20261223_10405632.htm',
                '矿业权市场', '12-22',
                '福建浦城羊角尾萤石矿采矿权周边探矿权协议出让公示',
                '福建省自然资源厅公示拟以协议方式向福能三爱富（浦城）矿业开发有限公司出让浦城县羊角尾萤石矿采矿权周边探矿权（闽自然资矿协〔2026〕6号），勘查矿种为萤石（普通），位于浦城县临江镇，面积0.4253平方千米。')),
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
    ('加拿大对含俄罗斯', CAT_ZC),
    ('欧盟与印度', CAT_ZC),
    ('期铜回落', CAT_SC),
    ('海关总署', CAT_SC),
    ('几内亚铝土矿', CAT_SC),
    ('加息预期重燃', CAT_SC),
    ('天原股份', CAT_HY),
    ('亿纬锂能', CAT_HY),
    ('Talon', CAT_ZK),
    ('阿布拉银矿', CAT_ZK),
    ('哈图金矿', CAT_ZK),
    ('Lloyds', CAT_GJ),
    ('英美集团', CAT_GJ),
    ('刚果（金）', CAT_GJ),
    ('力拓', CAT_MA),
    ('有研新材', CAT_MA),
    ('怀集县', CAT_KQ),
    ('红红柳', CAT_KQ),
    ('武川县奎素', CAT_KQ),
    ('羊角尾', CAT_KQ),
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
