# -*- coding: utf-8 -*-
"""
生成 2026-12-24 矿业资讯速览 index.html（周四）
- 12-23 的「今日新增」滚入「往期内容」（去 NEW 标记、按同类目合并）
- 30 天窗口（ARCHIVE_DAYS=30）回补历史条目
- 换入 12-23/12-24 采集并核实的 23 条（is-new + NEW），更新计数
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

REPORT = '2026-12-24'
GRAB = '2026-12-24'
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
                         r'\g<1>2026年12月24日 星期四', html)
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
    # ── 📜 政策与监管 ──────────────────────────────────────
    (CAT_ZC, ni('https://news.smm.cn/news/LCMDKCKC2BCUZMA63FTCYKVFY32SSGXZWNY7C2Q',
                '上海有色网', '12-23',
                '工信部印发《〈稀土管理条例〉设定的相关行政处罚事项裁量权基准表》',
                '工业和信息化部印发《〈稀土管理条例〉设定的相关行政处罚事项裁量权基准表》（工信部原〔2026〕262号），依据《行政处罚法》《稀土管理条例》等统一规范稀土领域行政处罚裁量权，自公布之日起施行。')),

    (CAT_ZC, ni('https://news.smm.cn/news/64XYWSFGKBJNXXMNE6VMPOHYD6JROQKTUGJI2RQ',
                '上海有色网', '12-23',
                '商务部：两家在华日资企业规避出口管制擅自大量出口金属镓',
                '商务部对信越（长汀）科技、赣州三德稀土产业两家在华日资企业作出行政处罚，认定其规避出口管制、未经许可擅自大量出口管制物项金属镓，责令停止违法行为、没收违法所得并分别罚款约4.45亿元和7355.18万元。')),

    # ── 📊 市场与价格 ──────────────────────────────────────
    (CAT_SC, ni('https://www.ccmn.cn/news/ZX003/202612/62550b7a7d46465c98a4a43282863271.html',
                '长江有色网', '12-24',
                '交割库库存创三年新低，沪铝仍领跌逾2%，1.85万成本线能否托底？',
                '12月23日夜盘沪铝主力2702合约低开下行，次日01:00收18655元/吨、跌2.10%；LME三个月期铝跌58.5美元至2636.5美元/吨、跌幅2.17%。上期所周库存82757吨创逾三年新低，仍未能阻止铝价跌势。')),

    (CAT_SC, ni('https://www.ccmn.cn/news/ZX003/202612/83d5e3bdbbdb4d02a8de8d8f9bd6db40.html',
                '长江有色网', '12-24',
                '3580元高升水护盘失败，隔夜沪铜失守9.1万关口',
                '圣诞前夜海外交投清淡、获利了结升温，隔夜伦铜报11962美元/吨、微跌2美元（-0.02%）；晚间沪铜主力2702合约收90850元/吨、下跌140元（-0.15%），跌破9.1万元关口。')),

    (CAT_SC, ni('https://www.ccmn.cn/news/ZX003/202612/a910a0a9385a43a88aa7044d95723144.html',
                '长江有色网', '12-24',
                '油价塌了、加息压着，锌凭什么领涨一夜能摸到3600？',
                '12月23日夜盘沪锌主力收23935元/吨、涨0.25%，伦敦夜盘伦锌领涨1.28%、站上3600美元/吨，而沪铝跌逾2%、LME铝领跌，有色市场呈外强内弱格局。')),

    # ── 🏭 行业动态 ──────────────────────────────────────
    (CAT_HY, ni('https://news.smm.cn/news/A6MJ3YEUXZPGXUIVIRHTCRETCP4E4J45MUJZBSQ',
                '上海有色网', '12-24',
                '33.6亿元！中创新航四川眉山30万吨磷酸铁锂项目开建',
                '中创新航全资子公司立鼎材料科技年产30万吨磷酸铁锂材料项目12月22日在四川眉山彭山经开区启动，计划总投资33.6亿元；加上此前10万吨产线，中创新航在眉山已规划磷酸铁锂年产能40万吨。')),

    (CAT_HY, ni('https://news.smm.cn/news/TBISBMHUXLDTQHMCOKMLL2WRZP6VQO6HHUW25MQ',
                '上海有色网', '12-23',
                '五矿资源持续推进Khoemacau扩建 签约4.99亿港元5区尾矿设施协议',
                '五矿资源公告，Khoemacau Copper与五矿二十三冶博茨瓦纳就5区新尾矿储存设施订立建设协议，合约金额约6400万美元（约4.992亿港元），期限24个月，该尾矿设施获批预算7000万美元。')),

    (CAT_HY, ni('https://news.smm.cn/news/XH2UOJ7S77CXUUPP7WTKNIJE4LR5EMQHBRBZIBI',
                '上海有色网', '12-23',
                '格林美：锂回收率超96.5%、镍钴回收率超99.5%',
                '格林美在投资者活动中表示，公司实现锂回收率超96.5%、镍钴回收率超99.5%，动力锂电池综合回收技术居世界领先水平；2026年前三季度回收拆解动力电池超50,105吨，同比增长超36%。')),

    # ── 🔍 找矿成果与勘查技术 ───────────────────────────────────
    (CAT_ZK, ni('https://geoglobal.mnr.gov.cn/zx/tpzx/202612/t20261223_10407353.htm',
                '全球矿产资源信息系统', '12-23',
                '安哥拉拜伦多铌稀土矿钻探见富矿',
                '康奈克特矿产公司在安哥拉拜伦多碳酸岩型铌稀土矿初步钻探见富矿：最北钻孔自地表见矿83米，铌品位0.91%、总稀土氧化物（TREO）品位2.12%，其中23米深处见矿4.5米、TREO品位6.08%；另一孔自地表见矿63米、铌品位1.96%。')),

    (CAT_ZK, ni('https://geoglobal.mnr.gov.cn/zx/kcykf/resources_update/202612/t20261224_10408865.htm',
                '全球矿产资源信息系统', '12-24',
                '澳大利亚弗雷斯塔尼亚公布金资源量',
                '麦德林公司公布澳大利亚弗雷斯塔尼亚项目初步资源量：露天矿石资源量187万吨、金品位1.5克/吨，含金9.2万盎司；地下矿石资源量66万吨、金品位3.4克/吨，含金7.2万盎司，资源量更新将在明年2月进行。')),

    (CAT_ZK, ni('https://www.mining.com/nevada-king-extends-gold-mineralization-at-atlanta',
                'MINING.COM', '12-23',
                '内华达金矿公司在亚特兰大项目Splay靶区延伸金矿化',
                'Nevada King在内华达州Atlanta项目主矿体外的Splay靶区发现近地表金矿化：钻孔自6.1米深处见矿10.7米、金品位2.15克/吨、银品位24.27克/吨，其中含4.6米、金品位4.78克/吨；另一孔自7.3米见矿19.5米、金品位1.28克/吨。',
                orig_title='Nevada King extends gold mineralization at Atlanta')),

    (CAT_ZK, ni('http://static.cninfo.com.cn/finalpage/2026-12-24/1225741351.PDF',
                '巨潮资讯网', '12-24',
                '紫金矿业：巨龙矿区新增备案铜金属资源量580.32万吨',
                '紫金矿业控股子公司西藏巨龙铜业收到西藏自然资源厅复函，巨龙矿区铜矿资源储量核实报告通过评审备案：累计查明铜金属资源量3,168.36万吨、平均品位0.27%，较2024年前次备案新增资源量580.32万吨、储量548.62万吨，另新增伴生钼28.39万吨、银6,092吨。')),

    # ── 🌐 国际矿业动态 ──────────────────────────────────────
    (CAT_GJ, ni('https://geoglobal.mnr.gov.cn/zx/kydt/zhyw/202612/t20261223_10407338.htm',
                '全球矿产资源信息系统', '12-23',
                '巴西巴伊亚州成为新的稀土目的地',
                '巴西矿业管理局（ANM）研究显示，巴伊亚州自1997年以来获颁1151份矿产勘查证，其中稀土勘查证占全国32.2%；该州稀土勘查许可证覆盖面积180万公顷，占巴西全国520万公顷的34.8%，自2023年以来勘查申请覆盖面积增长537%。')),

    (CAT_GJ, ni('https://geoglobal.mnr.gov.cn/zx/kczygl/kysf/202612/t20261223_10407351.htm',
                '全球矿产资源信息系统', '12-23',
                '美国将对进口无烟煤征收100%关税',
                '特朗普宣布依据1962年《贸易扩展法》第232条款对进口无烟煤加征100%关税，2027年1月11日生效，系在现有关税基础上额外征收；日本、欧盟等上限15%、英国为10%，2025年美国进口无烟煤21.5万吨、总值4300万美元。')),

    (CAT_GJ, ni('https://geoglobal.mnr.gov.cn/zx/kygs/kygsrtz/202612/t20261223_10407354.htm',
                '全球矿产资源信息系统', '12-23',
                '流星资源公司稀土项目暂停令被解除',
                '巴西米纳斯吉拉斯州法院暂时解除流星资源公司卡尔德拉（Caldeira）稀土项目许可申请暂停令，要求州环境基金会立即恢复审查；Caldeira项目投资4.98亿美元，20多年生产期内预计年产混合稀土氧化物1.25万吨。')),

    (CAT_GJ, ni('https://www.mining.com/brightstar-clears-way-for-january-gold-mining-start',
                'MINING.COM', '12-23',
                'Brightstar完成Lord Byron首爆 拟下月开采、6月产金',
                '西澳Brightstar Resources已完成Goldfields项目Lord Byron露天矿首次爆破，计划下月开始采矿、2月产出首批矿石，Laverton选厂6月投产；该项目储量250万吨、金品位1.4克/吨，预计可采出9.2万盎司黄金。',
                orig_title='Brightstar clears way for January gold mining start')),

    (CAT_GJ, ni('https://www.mining.com/mcewen-opens-stock-mine-targets-tripling-gold-production',
                'MINING.COM', '12-23',
                'McEwen安大略Stock矿投产 目标黄金产量翻三倍',
                'McEwen在安大略Fox Complex的Stock矿投产，项目按8500万美元预算如期完工，预计2027年上半年商业化生产；Fox Complex金当量产量将从2026年的2.0万至2.3万盎司升至2029年的7.5万至8.5万盎司。',
                orig_title='McEwen opens Stock Mine, targets tripling gold production')),

    # ── 💰 并购与投资 ──────────────────────────────────────
    (CAT_MA, ni('https://geoglobal.mnr.gov.cn/zx/kygs/kygsbg/202612/t20261224_10408866.htm',
                '全球矿产资源信息系统', '12-24',
                '克里蒂卡尔公司并购乌克兰铛矿企业',
                '稀土矿商克里蒂卡尔金属公司（Critical Metals）宣布以800万股公司股票收购乌克兰铛生产商维尔塔控股（Velta Holding）全部股份，并提供1300万美元额外贷款；另签意向书拟将维尔塔出售给私人投资集团，对价包括3150万美元现金及买方33%股权，所得用于格陵兰Tanbreez稀土矿开发。')),

    (CAT_MA, ni('https://news.smm.cn/news/FIJMJVN5T7ETKA327QXNQE4OSQGT6WTJMHR3OZA',
                '上海有色网', '12-22',
                '日本住友金属矿山将全资控股菲律宾镍业子公司THPAL',
                '住友金属矿山宣布收购菲律宾镍业子公司Taganito HPAL Nickel Corp（THPAL）剩余25%股份，交易金额未披露，预计2027年1月底前完成；THPAL生产混合镍钴硫化物，此次收购有助于保障镍钴稳定供应。')),

    # ── 💼 矿权交易 ──────────────────────────────────────
    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261224_10407384.htm',
                '矿业权市场', '12-23',
                '内蒙古自治区乌拉特中旗罕乌拉地区金矿勘查探矿权挂牌出让公告',
                '巴彦淖尔市自然资源局以网上挂牌方式出让乌拉特中旗罕乌拉地区金矿勘查探矿权（巴自然探公告〔2026〕7号），勘查矿种为金矿，面积12.5569平方千米，出让年限5年，起始价75.3414万元，出让收益率2.3%。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/jggs/jjgs/202612/t20261224_10407363.htm',
                '矿业权市场', '12-23',
                '云南省大姚县菜西拉铜多金属矿普查探矿权出让结果公示',
                '云南省自然资源厅公示大姚县菜西拉铜多金属矿普查探矿权出让结果：大姚县东德矿业有限责任公司以805万元竞得，矿区面积4.1196平方千米，勘查矿种为铜矿，出让年限5年，起始价175万元。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/jggs/ckjjgs/202612/t20261224_10407366.htm',
                '矿业权市场', '12-23',
                '宜宾市2026年第4期采矿权拍卖出让成交结果公示（黄水沱）',
                '四川省兴文县黄水沱制灰用石灰岩矿采矿权以2085万元起始价成交，竞得人为兴文县志平石材建材有限责任公司，矿区面积0.1256平方千米，资源储量1042.1万吨，拟出让年限11年。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/ckzrgs/202612/t20261224_10407359.htm',
                '矿业权市场', '12-23',
                '乌海市恒实能源实业有限公司采矿权转让公示',
                '乌海市自然资源局公示乌海市恒实能源实业有限公司将其煤矿采矿权转让给内蒙古金和珵煤业有限公司（内自然资采转示〔2026〕030号），矿区面积1.6692平方千米，开采标高1168米至914米，截至2014年5月查明保有资源储量891万吨，转让价格0万元。')),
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
    ('工信部', CAT_ZC),
    ('商务部', CAT_ZC),
    ('交割库', CAT_SC),
    ('沪铜失守', CAT_SC),
    ('油价塌了', CAT_SC),
    ('中创新航', CAT_HY),
    ('五矿资源', CAT_HY),
    ('格林美', CAT_HY),
    ('安哥拉拜伦多', CAT_ZK),
    ('弗雷斯塔尼亚', CAT_ZK),
    ('内华达金矿', CAT_ZK),
    ('巨龙矿区', CAT_ZK),
    ('巴伊亚', CAT_GJ),
    ('无烟煤', CAT_GJ),
    ('流星资源', CAT_GJ),
    ('Brightstar', CAT_GJ),
    ('McEwen', CAT_GJ),
    ('克里蒂卡尔', CAT_MA),
    ('住友金属矿山', CAT_MA),
    ('罕乌拉', CAT_KQ),
    ('菜西拉', CAT_KQ),
    ('黄水沱', CAT_KQ),
    ('恒实能源', CAT_KQ),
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
