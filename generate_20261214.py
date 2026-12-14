# -*- coding: utf-8 -*-
"""
生成 2026-12-14 矿业资讯速览 index.html（周一）
- 12-11 的「今日新增」滚入「往期内容」（去 NEW 标记、按同类目合并）
- 30 天窗口（ARCHIVE_DAYS=30）回补历史条目
- 换入 12-12/12-14 采集的 16 条（is-new + NEW），更新计数
- 价格卡：国内 SHFE/上金所/GFEX 与 LME 均为最近已收盘交易日（12-11 收盘；LME 12-14 亚洲盘进行中），全部由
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

REPORT = '2026-12-14'
GRAB = '2026-12-14'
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
                         r'\g<1>2026年12月14日 星期一', html)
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
    (CAT_ZC, ni('https://news.smm.cn/news/RFIF3E3XYBBDXSI23FKXLXJ2NHY4IPMMGCG27BY',
                '上海有色网', '12-11',
                '广期所设定多晶硅PS2712、碳酸锂LC2712合约交易限额',
                '广期所12月10日公告，多晶硅期货PS2712合约交易手续费为成交金额的万分之一、日内平今仓为万分之二点五，每次最小开仓5手，非期货公司会员或客户单日开仓量不得超过600手。碳酸锂期货LC2712合约手续费与日内平今仓均为万分之零点八，每次最小开仓2手，单日开仓量上限800手；套期保值与做市交易不受上述限额限制。')),

    # ── 📊 市场与价格 ───────────────────────────────────────────
    (CAT_SC, ni('https://news.smm.cn/news/B2VQ5UIDNAIJ6C7HOW37LJ456Y3I5V4DX3BW6EQ',
                '上海有色网', '12-14',
                '沪铝期货创2021年10月以来最大单周跌幅',
                '12月11日沪铝主力合约收跌2.9%至每吨19225元，全周累计下挫8.3%，创2021年10月以来最大单周跌幅。交易员押注中东产能恢复叠加印尼新增供应将令全球市场明年转为过剩，上海铝锭现货升水与近月合约价差本周双双大幅回落；花旗预计伦铝六至十二个月内跌至每吨2500美元，但同时提示可交割金属有限、库存集中使近月价差风险仍高。')),

    (CAT_SC, ni('https://news.smm.cn/news/NIGSDKE6RXNEAA4WSEGNYOTA7RHP6RYK7M4XGVQ',
                '上海有色网', '12-14',
                '沪铜周度库存增加33.52%至4万吨上方',
                '上海期货交易所数据显示，12月11日当周沪铜库存增加33.52%至40,060吨，为逾一个月新高，但整体库存水平仍处相对低位，对铜价构成支撑；国际铜库存持稳于9,751吨。同期LME铜库存为332,850吨、位于逾五个月高位，纽铜库存830,222短吨，全球铜库存延续内紧外松格局。')),

    # ── 🏭 行业动态 ─────────────────────────────────────────────
    (CAT_HY, ni('http://static.cninfo.com.cn/finalpage/2026-12-12/1225721418.PDF',
                '巨潮资讯网', '12-12',
                '格林美印尼镍资源项目预防性检修，预计影响约七成产量',
                '格林美公告，公司联合产业伙伴在印尼建成15万金吨/年镍钴中间品（MHP）产能，其中控股产能9万金吨镍/年。项目所在中苏拉威西省莫罗瓦利县雨季为11月至次年4月、强降雨高峰在12月至次年2月，公司决定自2026年12月15日起对永久性渣库及配套生产系统开展全面检修维护，并阶段性调减生产负荷，预计影响约70%的产量，以保障2027年产能安全释放。')),

    (CAT_HY, ni('https://www.ccmn.cn/news/ZX018/202612/bacb9a8ee21d4906a2ac4587aeb4fb52.html',
                '长江有色网', '12-14',
                '11月电池新能源新增投资887亿元，资金转向场景与链条',
                '据电池网不完全统计，11月新官宣或签约电池新能源项目38个，其中31个披露金额，合计887.05亿元，单项均值28.61亿元，落点覆盖国内十余省份并含个别海外合作。金额仍处高位，但资金投向已由电芯产能扩张转向应用场景与产业链配套。')),

    # ── 💰 并购与投资 ───────────────────────────────────────────
    (CAT_MA, ni('https://news.smm.cn/news/T4ULXPBKEIH6HGFHXNM4H2JN2MF74HUSXD4NIXY',
                '上海有色网', '12-14',
                '白银有色拟建20万吨/年智能化铜电解项目',
                '白银有色12月11日董事会审议通过建设铜业公司20万吨/年智能化铜电解项目的提案，固定资产及铺底流动资金等投资费用控制在76,749.64万元以内，项目建成投产后公司铜产能规模将达60万吨。会议同时通过下属全资子公司甘肃铜城工程建设有限公司出资4000万元设立矿山工程全资子公司的提案。')),

    (CAT_MA, ni('http://static.cninfo.com.cn/finalpage/2026-12-12/1225722125.PDF',
                '巨潮资讯网', '12-12',
                '天齐锂业子公司拟6000万元入股天奇金泰阁',
                '天齐锂业全资子公司天齐锂业香港拟与江西天奇金泰阁钴业、其控股股东及天奇股份实际控制人签署增资协议与股东协议，以6000万元自有资金认购天奇金泰阁555.56万元新增注册资本，对应本轮增资后3.70%的股权。本次交易不构成关联交易，亦不构成重大资产重组，无需提交董事会、股东会审议。')),

    (CAT_MA, ni('http://static.cninfo.com.cn/finalpage/2026-12-12/1225720412.PDF',
                '巨潮资讯网', '12-12',
                '章源钨业拟5.13亿元改扩建淘锡坑钨矿',
                '章源钨业公告，淘锡坑钨矿与东峰探矿权整合已于2026年10月22日取得自然资源部核发的采矿权不动产权证书及采矿许可证，采矿证面积16.4898平方公里、有效期至2034年3月10日。公司拟投资建设淘锡坑钨矿改扩建工程项目，新增投资51,329.78万元；划定矿区范围内钨（WO3）金属保有资源量3.30万吨、锡金属保有资源量0.12万吨。')),

    (CAT_MA, ni('http://static.cninfo.com.cn/finalpage/2026-12-12/1225722232.PDF',
                '巨潮资讯网', '12-12',
                '安泰科技子公司投建IGCT用钼制品精加工产线',
                '安泰科技12月11日董事会审议通过控股子公司安泰天龙IGCT用钼制品精加工产线建设项目可研报告，项目总投资4880.4万元，其中建设投资4165.8万元、铺底流动资金714.6万元。项目在天津宝坻生产基地购置年产40万件精加工钼制品生产线设备并实施洁净间及水电气改造，建设周期12个月，预计短期内不会对公司财务状况和经营成果构成重大影响。')),

    # ── 💼 矿权交易 ─────────────────────────────────────────────
    (CAT_KQ, ni('http://static.cninfo.com.cn/finalpage/2026-12-12/1225720018.PDF',
                '巨潮资讯网', '12-12',
                '盛达资源子公司完成矿业权整合并取得新采矿许可证',
                '盛达资源全资子公司内蒙古光大矿业完成克什克腾旗大地矿区银铅锌矿采矿权与深部探矿权的整合工作，收到赤峰市自然资源局核发的不动产权证书（采矿权）与采矿许可证。整合后矿区面积2.0033平方公里，开采标高1495米至775米，开采主矿种为铅矿，共伴生锌矿、银矿，权利期限至2034年9月24日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261212_10392737.htm',
                '矿业权市场', '12-12',
                '新疆柯坪县6个钾盐勘查探矿权挂牌出让',
                '自然资源部组织新疆维吾尔自治区自然资源厅实施2026年新疆柯坪县盖孜力克一区钾盐勘查等6个探矿权挂牌出让（公告文号ZRZYBKYQCR〔2026〕024-5号）。以玉尔其启浪一区为例，勘查矿种为钾盐，面积32.0783平方公里，位于塔里木盆地西北缘、柯坪县东北方向直线约44公里，勘查工作程度为草根，拟出让年限5年，起始价161万元，起始出让收益率2.8%，不接受联合体竞买。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/jggs/jjgs/202612/t20261212_10392721.htm',
                '矿业权市场', '12-12',
                '阿鲁科尔沁旗周家营子铜矿探矿权成交，龙钰矿业竞得',
                '内蒙古自治区阿鲁科尔沁旗周家营子铜矿勘查探矿权于2026年11月24日至12月8日以网上挂牌方式出让，12月8日在自治区公共资源交易平台资源要素交易系统成交，竞得人为阿鲁科尔沁旗龙钰矿业有限公司。该探矿权勘查矿种为铜矿，面积28.0611平方公里，成交结果公示文号为赤自然资示字〔2026〕7号。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/jggs/jjgs/202612/t20261212_10392709.htm',
                '矿业权市场', '12-12',
                '江西修水黄坳金矿探矿权成交，国铄矿业竞得',
                '江西省自然资源厅委托江西省公共资源交易集团实施的修水县黄坳金矿勘查探矿权挂牌出让于2026年12月10日成交，竞得人为江西国铄矿业有限公司，勘查矿种为金矿，面积0.77平方公里，成交结果公示文号为赣探矿交易公示〔2026〕42号。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/xycrgs/ckq/202612/t20261212_10392756.htm',
                '矿业权市场', '12-12',
                '西丰元宝矿业采矿权协议出让，生产规模提至20万吨/年',
                '铁岭市自然资源局公示西丰县元宝矿业有限责任公司采矿权以协议方式出让，矿区范围面积由0.0112平方公里扩至0.1197平方公里，开采标高由314.1米至269.4米调整为336米至178.4米，生产规模由每年2万吨提高至每年20万吨。扩界后总资源量258.25万吨、设计利用资源量238.57万吨，按20万吨/年规模服务年限约11年11个月。')),

    # ── 🌐 国际矿业动态 ─────────────────────────────────────────
    (CAT_GJ, ni('https://www.mining.com/almonty-kicks-off-expansion-to-nearly-double-sangdong-tungsten-mine-capacity',
                'MINING.COM', '12-11',
                'Almonty启动韩国Sangdong钨矿二期扩建',
                'Almonty Industries（纳斯达克：ALM）已启动韩国江原道Sangdong钨矿二期扩建的基础设施施工，先行扩建井下供电网络以支撑更高出矿效率，同时一期继续商业化爬产。二期拟将年矿石处理能力由一期设计约64万吨提升至120万吨，关键设备（含新磨机）已于9月下单，目标2027年完成，全部在原审批范围内。该矿今年3月复产，此前停产逾30年。',
                orig_title='Almonty kicks off expansion to nearly double Sangdong tungsten mine capacity')),

    (CAT_GJ, ni('https://www.mining.com/glencore-sells-new-caledonia-nickel-stake-for-just-1',
                'MINING.COM', '12-11',
                '嘉能可以1美元出售新喀里多尼亚镍业股权',
                '嘉能可（LON: GLEN）将其持有的新喀里多尼亚镍生产商Koniambo Nickel SAS（KNS）49%股权以象征性1美元售予当地伙伴SMSP，并注销160亿美元债务，为该停产资产重启铺路。协议下嘉能可将提供复产资金并放弃KNS产出的独家销售权；KNS于2024年嘉能可撤资后停产，SMSP计划先恢复采矿，再引入新伙伴重启冶炼厂。',
                orig_title='Glencore sells New Caledonia nickel stake for just $1')),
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
    ('广期所', CAT_ZC),
    ('沪铝', CAT_SC),
    ('沪铜', CAT_SC),
    ('格林美', CAT_HY),
    ('887亿', CAT_HY),
    ('白银有色', CAT_MA),
    ('天齐锂业', CAT_MA),
    ('章源钨业', CAT_MA),
    ('安泰科技', CAT_MA),
    ('盛达资源', CAT_KQ),
    ('柯坪', CAT_KQ),
    ('周家营子', CAT_KQ),
    ('黄坳', CAT_KQ),
    ('西丰', CAT_KQ),
    ('Almonty', CAT_GJ),
    ('嘉能可', CAT_GJ),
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
