# -*- coding: utf-8 -*-
"""
生成 2026-12-11 矿业资讯速览 index.html（周五）
- 12-09 的「今日新增」滚入「往期内容」（去 NEW 标记、按同类目合并）
- 30 天窗口（ARCHIVE_DAYS=30）回补历史条目
- 换入 12-10/12-11 两日采集的 22 条（is-new + NEW），更新计数
- 价格卡：国内 SHFE/上金所/GFEX 与 LME 均为最近已收盘交易日（12-10 收盘；LME 12-11 亚洲盘进行中），全部由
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

REPORT = '2026-12-11'
GRAB = '2026-12-11'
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
                         r'\g<1>2026年12月11日 星期五', html)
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
    (CAT_ZC, ni('https://www.ccmn.cn/news/ZX006/202612/ae50bbd3d9424d9cbb5ae0647e85293d.html',
                '长江有色网', '12-11',
                '加纳拟2030年底禁止原铝土矿、原锰出口，加码本土深加工',
                '加纳公布矿产加工发展规划，计划在2030年底前禁止原铝土矿、原锰矿出口，推动两类矿产在本土深加工以提升资源附加值。该禁令是一项15亿美元产业计划的核心内容，整体周期为2027年至2030年，其中2027年已安排300亿加纳塞地、折合约25.1亿美元资金落地；这套矿产升级方案同时是加纳规模达100亿美元新经济计划的重要支柱。')),

    (CAT_ZC, ni('https://www.mining.com/china-ships-first-gallium-to-us-since-2023',
                'MINING.COM', '12-10',
                '中国批准2023年以来首批对美镓出口',
                '据路透社消息，中国已批准自2023年对镓实施出口管制以来的首批对美出口，数量不足1吨，批准时间约在两国领导人上月深圳会晤前后，被视为双边贸易关系改善的信号。中国2023年宣布对镓、锗实施出口管制，当时被普遍视作围绕技术的贸易博弈举措。',
                orig_title='China ships first gallium to US since 2023')),

    (CAT_ZC, ni('https://www.mnr.gov.cn/dt/ywbb/202612/t20261210_2944570.html',
                '自然资源部', '12-10',
                '全国常态化成矿远景区划年度圈定远景区4234处',
                '2026年度全国常态化成矿远景区划成果交流研讨会透露，全年共圈定非油气矿产成矿远景区4234处、找矿预测区5291处，提出勘查区块建议796处，覆盖47种主要矿种。本轮按「五新」思路展开，优选勘查区块部署27口验证钻孔、累计进尺8571.18米，其中18口见矿（化）体、见矿率69.2%；新深度方面提出江南隆起带金勘查深度突破2000米，长江中下游铜金找矿空间向3000米以深延伸。')),

    # ── 📊 市场与价格 ───────────────────────────────────────────
    (CAT_SC, ni('https://www.ccmn.cn/news/ZX017/202612/0bfcbdd1701b4f6db5102945562df248.html',
                '长江有色网', '12-11',
                '美联储加息25个基点，国际金银价格显著下跌',
                '美联储12月9日一致决定将利率区间上调至4.00%—4.25%，为三个月内第二次加息；2027年底利率预测中值由4.1%升至4.6%，暗示明年或再加息约50个基点。加息落地叠加美元走强，国际金银价格显著下跌，有色金属价格普遍承压。')),

    (CAT_SC, ni('https://www.ccmn.cn/news/ZX018/202612/e0ae851ffaee496eba9dd650a449c0fb.html',
                '长江有色网', '12-11',
                '麦格理：铜价AI溢价消退，明年均价预计12388美元',
                '麦格理集团分析师认为，此前由人工智能热潮推升的铜价溢价已逐步消退，但铜价不会走出单边行情，宽幅波动特征仍将延续。该行对明年国际铜均价的预测为12388美元/吨（按1美元约合7.1元折算，约8.8万元/吨），并认为价格回调阶段或是逢低布局窗口。')),

    (CAT_SC, ni('https://news.smm.cn/news/4E5U6C2W6K4SWSI5JWTHNNDGGMZXNXETDLVKX7Y',
                '上海有色网', '12-11',
                '智利Escondida铜矿10月产量同比下降16.4%',
                '智利铜业委员会（Cochilco）数据显示，全球最大铜矿埃斯孔迪达10月产量同比下降16.4%，至100800吨。同期智利国家铜业公司（Codelco）产量下降5.1%至105300吨，科亚瓦西铜矿产量增长3.4%至36200吨，三大矿山增减互现、整体供给仍偏紧。')),

    (CAT_SC, ni('https://news.smm.cn/news/QZ6UUNVLXXG3VOKYBTZC3FQLNB4HENGRQCSF6AA',
                '上海有色网', '12-11',
                '花旗：铝价6至12个月看至2500美元，维持看跌展望',
                '花旗预计铝价0至3个月为2800美元/吨（约1.99万元/吨）、6至12个月为2500美元/吨（约1.78万元/吨），对中期铝价维持看跌。该行称以印尼为首的供应增长预示2027年市场供需趋于宽松，需求未见持续改善的证据；看跌观点的上行风险来自中东供应中断与能源成本上升。')),

    # ── 🏭 行业动态 ─────────────────────────────────────────────
    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475702',
                '中国有色金属报', '12-01',
                '猫场铝矿成中铝及贵州首家地下全自主开采铝土矿山',
                '中铝股份贵州分公司猫场铝矿自今年6月起推进外委转自采，成为中铝集团及贵州省首家完成转型的地下全自主开采铝土矿山。10月自采矿量由7月的4.34万吨升至7.50万吨、增幅超七成；转型以来月均减少外委费用约260万元，自采吨矿综合成本较外委模式下降约4.7%，全年可增效约1040万元。')),

    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475917',
                '中国有色金属报', '12-09',
                '云铝阳宗海量产17.5毫米大规格合金圆杆，填补国内空白',
                '云铝股份阳宗海铝电分公司为国内头部新能源车企定制17.5毫米大规格合金圆杆，仅用12天完成首批交付，首次以连铸连轧工艺实现该规格规模化量产，填补国内空白。近3年该公司合金杆产量占比提升47个百分点、新增合作客户74家，定制订单响应周期由45天压缩至15天以内。')),

    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475927',
                '中国有色金属报', '12-09',
                '再生铜大会：前三季度我国再生铜产量375万吨',
                '12月2日，2026年中国再生铜产业绿色发展大会在内蒙古赤峰召开。中国有色金属工业协会披露，前三季度我国再生铜产量375万吨、同比增长4.2%，全年产量有望超过510万吨、可替代逾2000万吨铜精矿资源；同期十种有色金属产量6235.2万吨、增长2.5%，规模以上有色企业营业收入85920亿元、利润总额5991.7亿元、增长76.5%。')),

    # ── 🔍 找矿成果与勘查技术 ───────────────────────────────────
    (CAT_ZK, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475851',
                '中国有色金属报', '12-07',
                '哈图金矿年度探矿超额完成3%，坑内钻探逾万米',
                '新疆有色集团西部黄金哈图金矿已完成坑内钻探10765.2米、坑探643米，金金属量完成年度计划的103%。矿山把勘探重心转向深部与边部，以坑内钻探为主攻、坑探沿脉跟进验证，并联合外部地质团队用广域电磁仪开展深部物探；同时建成数字化地质数据库与三维地质模型支撑靶区圈定。')),

    (CAT_ZK, ni('https://geoglobal.mnr.gov.cn/zx/kcykf/ztjz/202612/t20261210_10391324.htm',
                '全球矿产资源信息系统', '12-10',
                '保加利亚切洛佩奇铜金矿发现高品位新矿床',
                'DPM金属公司公布保加利亚切洛佩奇铜金矿资源量更新，新区块250探获推测矿石资源量450万吨，金品位6.6克/吨、银9.94克/吨、铜0.26%，即金94.6万盎司、银142万盎司、铜1.134万吨。区块250发现仅13个月、预计2028年底前不会投产，切洛佩奇项目总投资约1.5亿美元、采用双斜井开发；更新后项目总资源量为金431万盎司、银1658万盎司、铜39.96万吨。')),

    (CAT_ZK, ni('https://www.mining.com/minaurum-nearly-doubles-silver-resource-at-alamos-project-in-mexico',
                'MINING.COM', '12-10',
                'Minaurum墨西哥Alamos项目银资源量近翻倍',
                'Minaurum Silver公布墨西哥索诺拉州Alamos银矿更新资源量：经11个月钻探，银当量资源量增长98%至1.09亿盎司，纯银资源量增长85%至6440万盎司。矿床另含金5.4万盎司、铜9700万磅、铅2.29亿磅、锌4.57亿磅；按150克/吨银当量边界品位，资源品位为银195克/吨、金0.16克/吨、铜0.43%。',
                orig_title='Minaurum nearly doubles silver resource at Alamos project in Mexico')),

    # ── 💼 矿权交易 ─────────────────────────────────────────────
    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261211_10391343.htm',
                '矿业权市场', '12-11',
                '海南岛东部海域锆铪砂矿两宗探矿权挂牌出让',
                '海南省以网上挂牌方式出让海南岛东部海域锆铪砂矿（KQ007、KQ008）探矿权，竞买人须为境内注册登记的独立法人、不接受联合体，并须具备海上勘探开发矿产资源的项目经历或技术能力证明。报名通过海南省自然资源网上交易系统办理，外商投资参与的须符合外商投资准入负面清单要求。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/tkzrgs/202612/t20261211_10391329.htm',
                '矿业权市场', '12-11',
                '新疆富蕴喀拉通克矿区外围铜矿勘探探矿权转让公示',
                '新疆维吾尔自治区自然资源厅受理新疆新鑫矿业有限责任公司提出的富蕴县喀拉通克矿区外围铜矿勘探探矿权转让申请，公示文号为新矿探公字〔2026〕52号。公示依据《矿产资源法实施条例》及矿业权出让交易规则办理，转让事项进入公开公示环节。')),

    # ── 🌐 国际矿业动态 ─────────────────────────────────────────
    (CAT_GJ, ni('https://www.mining.com/deep-sea-minerals-clears-key-us-regulatory-hurdle-for-seabed-exploration',
                'MINING.COM', '12-11',
                '深海矿产公司通过美国深海勘探许可关键监管关',
                'Deep Sea Minerals（CSE: SEAS）宣布，美国国家海洋和大气管理局（NOAA）认定其修订后的勘探许可申请完全符合《深海底硬矿物资源法》的联邦信息要求。这一认定为其争取美国深海勘探许可跨过关键监管门槛，公司称将继续推进相关许可程序。',
                orig_title='Deep Sea Minerals clears key US regulatory hurdle for seabed exploration')),

    (CAT_GJ, ni('https://geoglobal.mnr.gov.cn/zx/kydt/zhyw/202612/t20261210_10391325.htm',
                '全球矿产资源信息系统', '12-10',
                '德企拟首次在乌克兰钻探铀矿',
                '德国哈迪斯资源公司（Hades Resources）与乌克兰国有企业东部矿产采选联合公司签署谅解备忘录，拟合作开发乌克兰铀矿，双方目标明年1月底前确立正式伙伴关系、第二季度签署合同。这将是德国公司首次在乌克兰钻探铀矿，德方称看到西欧降低对俄罗斯进口铀依赖的机会；乌克兰铀储量居欧洲首位，基辅已对4个铀矿中的3个进行招标。')),

    (CAT_GJ, ni('https://geoglobal.mnr.gov.cn/zx/kygs/kygsrtz/202612/t20261210_10391327.htm',
                '全球矿产资源信息系统', '12-10',
                '格陵兰坦布里兹稀土项目中试厂建成',
                '克里蒂卡尔金属公司（Critical Metals）宣布已完成格陵兰南部坦布里兹稀土项目中试厂的建设安装，并全面启用选冶实验室，设施处理能力约每小时500公斤矿石，已开采储备约600吨大样矿石。该项目总稀土氧化物资源量2820万吨、重稀土占比约27%，初步经济评价税后净现值21亿美元、初始投资2.9亿美元；公司计划2027年第一季度启动中试加工并向承购伙伴提交精矿样品。')),

    (CAT_GJ, ni('https://www.mining.com/gold-price-to-stay-rangebound-in-2027-report',
                'MINING.COM', '12-11',
                '世界黄金协会：2027年金价或区间震荡',
                '世界黄金协会（WGC）最新报告认为，2027年金价可能在经济继续恶化情形下反弹10%至20%，也可能在高通胀与强美元环境下再跌10%。2026年金价受强美元、高利率与投资者情绪不确定影响，至11月累计下跌16%，但央行及欧亚需求强劲、黄金ETF流入约400亿美元形成支撑。',
                orig_title='Gold price to stay rangebound in 2027: report')),

    # ── 💰 并购与投资 ───────────────────────────────────────────
    (CAT_MA, ni('https://www.mining.com/solara-scoops-up-us-lithium-assets-on-market-recovery-hopes',
                'MINING.COM', '12-10',
                'Solara全股票收购Moonlit，拿下美国两处锂项目',
                '澳大利亚关键矿产勘探公司Solara Minerals（ASX: SLA）签署具约束力协议，以全股票方式收购Moonlit Resources，意在把握锂价回升机会。交易使其取得科罗拉多州Crystal Mountain与新墨西哥州East Harding两处含锂辉石硬岩锂项目全部权益，公司将发行3000万股普通股及6000万份分四类归属的业绩权利，并拟融资280万美元推进两处项目。',
                orig_title='Solara scoops up US lithium assets on market recovery hopes')),

    (CAT_MA, ni('http://static.cninfo.com.cn/finalpage/2026-12-10/1225715425.PDF',
                '巨潮资讯网', '12-10',
                '红星发展挂牌转让万山鹏程矿业全部股权及债权进展',
                '红星发展公告，公司及所属公司公开挂牌转让所持万山鹏程矿业有限责任公司全部股权及截至评估基准日全部债权的进展。本次挂牌转让为该资产处置事项的阶段性披露，受让方、成交价格及交割安排以公告后续披露为准。')),

    (CAT_MA, ni('http://disc.szse.cn/download/disc/disk03/finalpage/2026-12-11/3853559b-d421-40c8-a975-10a0ab94c8df.PDF',
                '深圳证券交易所', '12-11',
                '电投能源投建铝电解槽数值仿真与智能控制科研项目',
                '电投能源公告，拟投资建设「铝电解槽数值仿真及智能控制耦合技术研究与应用」科研项目。项目聚焦铝电解过程的数值仿真与智能控制耦合技术攻关，属公司电解铝生产环节的技术研发投入。')),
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
    ('加纳', CAT_ZC),
    ('镓', CAT_ZC),
    ('成矿远景区划', CAT_ZC),
    ('美联储', CAT_SC),
    ('麦格理', CAT_SC),
    ('Escondida', CAT_SC),
    ('花旗', CAT_SC),
    ('猫场', CAT_HY),
    ('云铝阳宗海', CAT_HY),
    ('再生铜', CAT_HY),
    ('哈图', CAT_ZK),
    ('切洛佩奇', CAT_ZK),
    ('Alamos', CAT_ZK),
    ('锆铪', CAT_KQ),
    ('喀拉通克', CAT_KQ),
    ('深海矿产', CAT_GJ),
    ('乌克兰铀矿', CAT_GJ),
    ('坦布里兹', CAT_GJ),
    ('黄金协会', CAT_GJ),
    ('Solara', CAT_MA),
    ('红星发展', CAT_MA),
    ('电投能源', CAT_MA),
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
