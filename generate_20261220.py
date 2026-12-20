# -*- coding: utf-8 -*-
"""
生成 2026-12-20 矿业资讯速览 index.html（周日）
- 12-18 的「今日新增」滚入「往期内容」（去 NEW 标记、按同类目合并）
- 30 天窗口（ARCHIVE_DAYS=30）回补历史条目
- 换入 12-18/12-19 采集并核实的 21 条（is-new + NEW），更新计数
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

REPORT = '2026-12-20'
GRAB = '2026-12-20'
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
                         r'\g<1>2026年12月20日 星期日', html)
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
    (CAT_ZC, ni('https://news.smm.cn/news/SLRMW5RRLOIKKO44GOXXMCDDZR7KO5MKBMMCXUY',
                '上海有色网', '12-18',
                '哥伦比亚扩大战略矿产清单至28种',
                '哥伦比亚国家矿业局（ANM）12月7日通过新版战略矿产清单，由17种增至28种，将铀、钛、锂、铜、铝土矿、锌、镍、稀土、金、银、铂族金属及铁矿石、磷、钾等纳入重点范围。ANM称8月至10月共授予37个矿权及9项特殊勘探合同，月均获批矿权数量由7.4项增至12.3项；2026年已授出14个区块，总面积超20,800公顷。')),

    (CAT_ZC, ni('https://www.mining.com/alberta-proposes-two-year-lithium-royalty-holiday',
                'MINING.COM', '12-19',
                '加拿大阿尔伯塔省拟推两年锂权利金假期',
                '加拿大阿尔伯塔省提议对从地下卤水提取锂等矿产的新项目给予两年权利金免缴期，随后5年按总收入1%的优惠税率计征，之后3年按5%，再适用9%全额税率；政策拟于2027年1月1日生效。省政府称该安排低于萨斯喀彻温省3%的卤水锂权利金率，旨在吸引E3锂业Clearwater等项目建设。',
                orig_title='Alberta proposes two-year lithium royalty holiday')),

    (CAT_ZC, ni('https://news.smm.cn/news/FCEQQHRG4OYTWVR6QS76DPOI5DYFNN23NNPJIRY',
                '上海有色网', '12-18',
                '欧洲铝业协会要求LME评估铝现货升水是否由少数交易商主导',
                '欧洲铝业协会12月17日致函伦敦金属交易所（LME）首席执行官Matt Chamberlain，要求LME紧急评估少数交易商是否掌控大量可交割货源、放大铝现货升水并推高欧洲企业套保成本。上月LME现货铝较三个月期铝升水一度突破400美元/吨，创1988年以来新高；协会要求评估已出台措施成效并增设市场风控机制，LME称仍在持续监控市场。')),

    # ── 📊 市场与价格 ───────────────────────────────────────────
    (CAT_SC, ni('https://news.smm.cn/news/54Q4CC3BTNSEZZGQUHYLVOFSW37VDX7VGUYI6JI',
                '上海有色网', '12-18',
                '碳酸锂期货单周飙升逾12% 期现价格站稳9万元关口',
                '截至12月18日收盘，碳酸锂期货录得8连涨，周度涨幅达12.52%，现货价格周涨7.3%，期现报价同步站稳9万元/吨关口。SMM数据显示，本周国内碳酸锂产量环比下降3.8%，总库存环比下降2.4%，去化幅度扩大；津巴布韦锂精矿出口禁令定于2027年1月1日生效，推升供应收紧预期，短期关注9.5万元/吨压力位。')),

    (CAT_SC, ni('https://news.smm.cn/news/RS2UVN34IKYQCE3HKEGLLU4UTYVGVBILVTNQUIQ',
                '上海有色网', '12-18',
                '本周电解钴现货报价“V”型反弹 均价报32.35万元/吨',
                'SMM数据显示，12月18日电解钴现货报价回升至31.7万—33万元/吨，均价32.35万元/吨，较12月11日下跌1.97%；本周前三个交易日连跌、后两个交易日反弹，盘中最低触及28.65万元/吨。硫酸钴现货均价升至7.35万元/吨，较12月11日上涨3.61%；SMM认为上下游价格博弈延续，下游采购能否跟上反弹是突破震荡格局的关键。')),

    (CAT_SC, ni('https://news.smm.cn/news/K5OBDZGZCV5JH3YK4XPRCML7SFHOBSNMXWPTH3Y',
                '上海有色网', '12-19',
                '12月18日LME期铜收低0.35% 伦铝现货升水仍达214美元',
                '12月18日LME三个月期铜下跌41.50美元或0.35%，收报11,956.50美元/吨，周线涨0.31%；期铝上涨24美元或0.89%至2,730.50美元/吨，现货铝较三个月期铝升水仍达214美元/吨。期锌涨1.35%至3,555.50美元/吨，周涨2.27%；期锡跌1.72%至41,012美元/吨，期镍跌0.31%至15,011美元/吨，期铅跌0.13%至1,870美元/吨。')),

    (CAT_SC, ni('https://news.smm.cn/news/SEQ637QOLG3ZEAAG7RTZVU73LEWHHAYHZF6DUPY',
                '上海有色网', '12-18',
                'ILZSG：前10个月全球精炼铅供应过剩4.2万吨 锌过剩8.3万吨',
                '国际铅锌研究小组（ILZSG）12月17日报告显示，2026年1—10月全球精炼铅供应过剩4.2万吨，精炼锌供应过剩8.3万吨。精炼铅消费同比微降0.2%，产量增0.6%，矿山铅产量降4.5%；精炼锌消费同比降0.3%，产量降0.1%，矿山锌产量降4.5%，主要受秘鲁、瑞典减产影响。')),

    # ── 🏭 行业动态 ─────────────────────────────────────────────
    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=476087',
                '中国有色金属报', '12-18',
                '五矿山达克铜矿光伏项目并网 年均发电约1600万千瓦时',
                '五矿中亚南亚山达克铜矿光伏项目12月12日完成并网调试，在巴基斯坦俾路支省形成光伏、储能、重油机组协同的“光储柴”综合能源微网。项目投用后年均发电量约1600万千瓦时，年节约重油约3520吨、减少二氧化碳排放约1.2万吨；目前二期27兆瓦峰值光伏项目论证工作正推进。')),

    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=476088',
                '中国有色金属报', '12-18',
                '中国铜业13座在产矿山全部建成绿色矿山',
                '随着2026年羊拉铜矿、洞中拉铅锌矿通过省级绿色矿山建设评估验收并公示，中国铜业所属境内在产13座矿山全部建成绿色矿山，其中国家级8座、省级5座，国家级占比62%。公司通过废水处理工艺实现选矿废水回用率100%，会泽矿业、彝良驰宏尾矿利用率达到100%，并攻克高硫铁高铅锌矿低碱无钙浮选等工艺。')),

    # ── 🌐 国际矿业动态 ─────────────────────────────────────────
    (CAT_GJ, ni('https://www.mining.com/paramount-wins-oregon-gold-permits-in-state-first',
                'MINING.COM', '12-19',
                'Paramount内华达Grassy Mountain金矿获俄勒冈州最终许可',
                'Paramount Gold Nevada（NYSE-A: PZG）的Grassy Mountain地下金银矿获得俄勒冈州最终许可，成为该州35年来首个通过化学提金许可程序的矿山，项目位于Malheur县，估算投资1.9亿美元。公司仍需落实至少2,210万美元复垦及事故财务担保并完成融资；消息公布后股价周五早盘涨17.3%至0.893美元，公司9月底现金为830万美元。',
                orig_title='Paramount wins Oregon gold permits in state first')),

    (CAT_GJ, ni('https://news.smm.cn/news/V4I5YL5GU2V3WFFASSONCGMWB7AO4TGXVWSF6IQ',
                '上海有色网', '12-19',
                '英美资源：创纪录降雪给智利Los Bronces铜矿带来运营挑战',
                '英美资源集团12月18日表示，创纪录降雪给旗下智利Los Bronces铜矿带来具有挑战性的运营条件；尽管水位升高，该矿仍继续正常运营，公司将评估水位上升对铜产量和成本的影响。')),

    (CAT_GJ, ni('https://news.smm.cn/news/3WDGXN7MXT53JLFEMG3RUSPDHEY6ZT3VLUZQ6WQ',
                '上海有色网', '12-19',
                '秘鲁10月铜产量同比减少8.5% 前10月累计降0.9%',
                '秘鲁能源与矿业部数据显示，秘鲁10月铜产量为227,240吨，同比减少8.5%；1—10月累计铜产量2,276,763吨，同比减少0.9%。10月锡产量2,749吨、铅产量24,397吨、锌产量100,401吨。')),

    (CAT_GJ, ni('https://news.smm.cn/news/KKNTZLHVEUOJLUAENUDFET6KT22OHVERT3D74OQ',
                '上海有色网', '12-19',
                '美国接收首单经洛比托走廊直航发运的安哥拉散装铜',
                '美国国际开发金融公司（DFC）12月17日声明，首单经美国支持的洛比托运输走廊、从安哥拉直航发运的阴极铜散装货物已于12月9日抵达美国新奥尔良港，该批货物包含12,000吨铜，大部分预计供应美国制造商。DFC一年前提供5.53亿美元贷款，用于修复安哥拉洛比托港及连接刚果（金）边境、全长1,300公里的铁路。')),

    # ── 🔍 找矿成果与勘查技术 ───────────────────────────────────
    (CAT_ZK, ni('https://www.mining.com/i-80-golds-cove-capital-cost-more-than-doubles',
                'MINING.COM', '12-19',
                'I-80 Gold内华达Cove金矿可研资本开支增至3.91亿美元',
                'I-80 Gold（TSX: IAU）发布内华达州Cove地下金矿可行性研究，初始资本开支由2025年初步经济评估的约1.75亿美元增至3.91亿美元，其中近一半用于水管理。按金价3,000美元/盎司、5%折现率测算，项目税后净现值6,100万美元、税后内部收益率7.6%；金价4,500美元/盎司时净现值升至6.24亿美元、IRR约24%。',
                orig_title='I-80 Gold’s Cove capital cost more than doubles')),

    # ── 💰 并购与投资 ───────────────────────────────────────────
    (CAT_MA, ni('https://www.mining.com/wheatons-gold-x2-deal-opens-door-to-500-million-stream',
                'MINING.COM', '12-19',
                'Wheaton拟以7,210万加元入股Gold X2的Moss金矿 获1.25%权利金',
                'Wheaton Precious Metals（TSX/NYSE: WPM）同意向Gold X2 Mining（TSXV: AUXX）安大略省Moss金矿投资7,210万加元（约5,000万美元），取得黄金产量1.25%的净冶炼收益权利金，交易预计2027年1月完成。若双方在商业化规模加工前达成不低于5亿美元的贵金属流协议，Gold X2可回购该权利金；Moss项目位于雷湾以西110公里，研究估算初始资本开支20亿加元。',
                orig_title='Wheaton’s Gold X2 deal opens door to $500 million stream')),

    (CAT_MA, ni('http://static.cninfo.com.cn/finalpage/2026-12-19/1225734138.PDF',
                '巨潮资讯网', '12-19',
                '北方稀土拟合计出资3.33亿元整合奉兴新材料与金蒙汇磁',
                '北方稀土（600111）12月18日董事会通过两项整合议案：拟以自有资金1.3023亿元对江西奉兴新材料增资扩股，持股67%；拟以2,236.61万元收购孙喜平所持包头金蒙汇磁10.2755%股权并增资1.80903亿元，合计2.032691亿元，持股51%。两标的均纳入合并报表，交易尚需内蒙古自治区国资委审批。奉兴新材料年产5,000吨P507和2,000吨P204萃取剂，金蒙汇磁主营高性能钕铁硼及稀土金属。')),

    # ── 💼 矿权交易 ─────────────────────────────────────────────
    (CAT_KQ, ni('https://ky.mnr.gov.cn/jggs/jjgs/202612/t20261217_10398160.htm',
                '矿业权市场', '12-16',
                '黑龙江省黑河市三五八金矿勘查探矿权出让 成交价1509.2万元',
                '黑龙江省自然资源厅公示黑河市三五八金矿勘查探矿权出让结果（黑自然交示字〔2026〕038号），竞得人为黑龙江中金黄金矿业有限公司，成交价1509.2万元，成交时间2026年12月7日。该探矿权勘查矿种为金矿，面积5.8089平方千米，勘查工作程度为普查，拟出让年限5年，起始价35.0万元，出让收益率2.3%，公示期2026年12月16日至12月29日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/jggs/jjgs/202612/t20261217_10398163.htm',
                '矿业权市场', '12-16',
                '黑龙江省黑河市小新屯金矿勘查探矿权出让 成交价210万元',
                '黑龙江省自然资源厅公示黑河市小新屯金矿勘查探矿权出让结果（黑自然交示字〔2026〕040号），竞得人为黑龙江诚辉矿业有限公司，成交价210.0万元，成交时间2026年12月7日。该探矿权勘查矿种为金矿，面积3.0769平方千米，勘查工作程度为普查，拟出让年限5年，起始价19.0万元，出让收益率2.3%，公示期2026年12月16日至12月29日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/jggs/jjgs/202612/t20261217_10398164.htm',
                '矿业权市场', '12-16',
                '黑龙江省黑河市锦河南部金矿勘查探矿权出让 成交价91万元',
                '黑龙江省自然资源厅公示黑河市锦河南部金矿勘查探矿权出让结果（黑自然交示字〔2026〕041号），竞得人为湖南腾禧矿业有限公司，成交价91.0万元，成交时间2026年12月7日。该探矿权勘查矿种为金矿，面积4.4372平方千米，勘查工作程度为草根，拟出让年限5年，起始价14.0万元，出让收益率2.3%，公示期2026年12月16日至12月29日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/xycrgs/ckq/202612/t20261218_10400102.htm',
                '矿业权市场', '12-17',
                '辽宁西丰县元宝矿业珍珠岩采矿权协议出让公示 资源量258.25万吨',
                '铁岭市自然资源局公示西丰县元宝矿业有限责任公司采矿权协议出让（铁自然资矿〔2026〕4号），矿山位于西丰县更刻镇，开采矿种为珍珠岩，矿区面积由0.0112平方千米扩至0.1197平方千米，开采标高调整为336米至178.4米，生产规模由2万吨/年提高至20万吨/年。扩界后总资源量258.25万吨，设计利用资源量238.57万吨，按20万吨/年服务年限约11年11个月，公示期2026年12月17日至12月30日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/xycrgs/ckq/202612/t20261218_10400103.htm',
                '矿业权市场', '12-17',
                '武平紫金矿业龙江亭铜多金属矿夹缝区域采矿权协议出让公示',
                '福建省自然资源厅公示武平紫金矿业有限公司龙江亭铜多金属矿（夹缝区域A区及320回风井B区）采矿权协议出让（闽自然资矿协〔2026〕4号），开采矿种为铜矿、金矿、银矿，开采规模60万吨/年，矿区面积0.028平方千米，开采标高325米至-150米。出让范围属已设采矿权深部、上部、周边或同一主体相邻矿业权间夹缝区域，公示期2026年12月17日至12月30日。')),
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
    ('哥伦比亚', CAT_ZC),
    ('阿尔伯塔', CAT_ZC),
    ('欧洲铝业协会', CAT_ZC),
    ('碳酸锂期货单周', CAT_SC),
    ('电解钴', CAT_SC),
    ('期铜收低', CAT_SC),
    ('ILZSG', CAT_SC),
    ('山达克', CAT_HY),
    ('中国铜业13座', CAT_HY),
    ('Paramount', CAT_GJ),
    ('Los Bronces', CAT_GJ),
    ('秘鲁10月铜产量', CAT_GJ),
    ('洛比托走廊', CAT_GJ),
    ('I-80', CAT_ZK),
    ('Wheaton', CAT_MA),
    ('北方稀土', CAT_MA),
    ('三五八', CAT_KQ),
    ('小新屯', CAT_KQ),
    ('锦河南部', CAT_KQ),
    ('元宝矿业', CAT_KQ),
    ('武平紫金', CAT_KQ),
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
