# -*- coding: utf-8 -*-
"""
生成 2026-12-15 矿业资讯速览 index.html（周二）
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

REPORT = '2026-12-15'
GRAB = '2026-12-15'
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
                         r'\g<1>2026年12月15日 星期二', html)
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
    (CAT_ZC, ni('https://www.mnr.gov.cn/dt/ywbb/202612/t20261214_2944823.html',
                '自然资源部', '12-14',
                '自然资源部出台矿业权登记暂行办法',
                '自然资源部印发《矿业权登记暂行办法》，共38条并配套4个附件，系统规范矿业权登记范围、机构、簿册、类型与程序；明确探矿权以勘查区域坐标范围、采矿权以开采区域坐标和开采深度构成的封闭空间为不动产单元，登记办理时限为受理之日起20个工作日，2025年7月1日前颁发且仍在有效期内的勘查、采矿许可证在换发新证前继续具有不动产物权证明效力。')),

    (CAT_ZC, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475858',
                '中国有色金属报', '12-07',
                '印度出台新政补齐电池矿物加工短板',
                '印度政府11月4日批复281.4亿卢比“促进关键矿产加工资本支出支持计划”，以合格资本支出30%为补贴基准、通过竞争性招标支持建设两座锂加工厂和两座镍加工厂；预计撬动1000亿卢比投资，到2030年形成6万吨锂、10万吨镍年加工能力，推动其从电池材料进口国转向原料进口、本土精炼。')),

    (CAT_ZC, ni('https://geoglobal.mnr.gov.cn/zx/kczygl/kysf/202612/t20261214_10394294.htm',
                '全球矿产资源信息系统', '12-14',
                '阿根廷2027年矿权使用费将上调1/3',
                '据BNAmericas报道，阿根廷经济部矿业局第104/2026号决议自12月13日生效，按国家统计与普查局10月同比CPI 33.1%的水平将2027年矿权使用费上调约33.1%，分6月30日和12月31日两期预付。一类矿产矿权费由17,740.09比索升至23,624.04比索，每500公顷勘查或普查许可费由90,381.06比索升至120,297.19比索，铜、锂等项目集中的西北部省份受影响最大。')),

    # ── 📊 市场与价格 ───────────────────────────────────────────
    (CAT_SC, ni('https://news.smm.cn/news/JQFKYZOZYOB76K6RGKZ7JCGXMC3UTEKHUV67IEI',
                '上海有色网', '12-10',
                '海关总署：前11个月铜材进口降3.5%稀土进口增2.1%铝材出口增16.7%',
                '海关总署数据显示，2026年前11个月我国未锻轧铜及铜材累计进口471.4万吨、同比减少3.5%，其中11月进口50.3万吨、同比增加17.8%；同期未锻轧铝及铝材累计出口652.4万吨、同比增长16.7%，稀土累计进口93,002.3吨、同比增长2.1%，累计出口53,226.6吨、同比减少8.5%，铜矿砂及其精矿累计进口2,639.0万吨、同比减少4.4%。')),

    (CAT_SC, ni('https://news.smm.cn/news/3YUUD637NO4NTX63K6KUNLPUDITG5UR3TCJCMFA',
                '上海有色网', '12-14',
                '宏观情绪不佳 沪铜弱势运行【12月14日SHFE市场收盘评论】',
                '12月14日沪铜早间低开、日内期价继续走弱，主力合约收跌1.94%至91,020元/吨。SMM消息称中国主流铜冶炼企业倡议联合减产，会议提出严控新增矿铜冶炼产能、主动压降投料量，在设计产能基础上整体减产10%以上；国内精炼铜社会库存低位回升，换月后现货升水仍然坚挺。')),

    (CAT_SC, ni('https://news.smm.cn/news/LKMZ4PSX5ZTKUQ3ADATFM4KWPMAU3EXH4G5WAWI',
                '上海有色网', '12-11',
                '11月俄罗斯铝占LME可用库存的比例为97%',
                'LME数据显示，截至11月底LME注册可用铝库存环比下降5%至205,850吨，其中俄罗斯原产铝库存下降8%至198,925吨、占比97%，其余为印度产铝6,925吨；同期LME可用铜库存环比激增23%至303,750吨，中国产铜占比由两个月前的28%降至1.3%，智利和刚果（金）产铜分别占32%和29%。')),

    # ── 🏭 行业动态 ─────────────────────────────────────────────
    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=476014',
                '中国有色金属报', '12-14',
                '金诚信股份与默迪卡公司举行TB铜金矿开采项目签约仪式',
                '12月8日金诚信矿业管理股份有限公司与默迪卡公司就印度尼西亚东爪哇省Tujuh Bukit（TB）铜金矿地下开采矿山开拓项目签约，合同总价款预估3.6亿美元，该矿矿石资源总量达数十亿吨。金诚信自项目概念设计阶段起已参与基建方案研究、设计优化与崩落采矿法采矿方案比选。')),

    # ── 🔍 找矿成果与勘查技术 ───────────────────────────────────
    (CAT_ZK, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=476021',
                '中国有色金属报', '12-14',
                '西矿玉龙茶亭矿业项目取得关键性资质突破',
                '12月4日安徽西矿玉龙茶亭矿业有限公司宣州区茶亭铜多金属矿（上长村矿段）完成采矿权合规确权登记并取得采矿权证。项目历时4个月完成超10万米钻探，勘探报告提交矿石资源量8.2亿吨，其中铜金属量239万吨、金金属资源量313吨、银金属量1,420吨。')),

    (CAT_ZK, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475981',
                '中国有色金属报', '12-11',
                '在中亚草原打响品牌——江西地质局五队境外分院实施哈萨克斯坦找矿项目纪实',
                '江西省地质局第五大队境外分院在哈萨克斯坦卡拉干达州铅锌矿区探获中型铅锌矿，单工程矿体厚度6.27至22.7米且向下仍有增厚趋势；埃基巴斯图兹-巴彦阿乌尔地区铜多金属矿调查评价项目完成全部野外施工，圈定多条铜多金属矿化蚀变带，多处露头铜品位超1%，并取得埃基巴斯图兹、斯鲁宗两宗铜金多金属自有矿权。')),

    (CAT_ZK, ni('https://news.smm.cn/news/LMVLHO2SJIPGKMF4PFFZQ5MVK6QVPJFCCGAFJMQ',
                '上海有色网', '12-10',
                '保加利亚切洛佩奇铜金矿发现新矿床',
                'DPM金属公司公布保加利亚切洛佩奇（Chelopech）铜金矿资源量更新结果，在“楔形区”区块250发现高品位矿床：推测矿石资源量450万吨，金品位6.6克/吨、银9.94克/吨、铜0.26%，含金94.6万盎司、银142万盎司、铜1.134万吨；最近钻探在60米深处见矿46米、金当量品位11.89克/吨，项目预计2028年底前不会投产。')),

    (CAT_ZK, ni('https://news.smm.cn/news/7U4GDHOEVF2NKEU57ANFDO7MNCKOZPJDGQRFKZY',
                '上海有色网', '12-11',
                '西澳州纳纳迪铜金矿钻探进展',
                '索斯蒂斯矿产公司（Solstice Minerals）在西澳州纳纳迪（Nanadie）铜金矿钻探见矿：在355.6米深处见矿44.2米，铜品位1.63%、金0.26克/吨，其中15.1米铜品位3.53%、金0.5克/吨；三台钻机继续钻探，预计明年上半年更新资源量，投资咨询公司加通贝祥估算项目矿石资源量有望达1.4亿至2亿吨。')),

    # ── 💰 并购与投资 ───────────────────────────────────────────
    (CAT_MA, ni('https://news.smm.cn/news/DT342BLFEXNMPY6SR5XO4GRPGSCFMPWVDDVIDOI',
                '上海有色网', '12-14',
                '力拓拟斥资40亿美元加快铜业务增长，释放120亿美元资本',
                '12月14日力拓（Rio Tinto）宣布计划额外投资40亿美元加快铜产量增长，并拟通过资产出售等交易释放约120亿美元资本：到2027年底预计获得约100亿美元现金，一半用于铜业务增长与偿债、20%即20亿美元经董事会批准后回报股东。公司预计2027年铜产量升至89万至98万吨、接近2030年100万吨目标，并拟增持McEwen Copper股权至约一倍。')),

    # ── 🌐 国际矿业动态 ─────────────────────────────────────────
    (CAT_GJ, ni('https://www.mining.com/copper-miners-on-course-for-worst-quarter-since-2022-as-price-touches-year-low',
                'MINING.COM', '12-15',
                '铜价触及一年低点，铜矿商或迎2022年以来最差季度',
                '受中国冶炼厂计划减产、美元走强及交易所库存上升影响，铜价触及一年低点，铜矿商正走向2022年以来最差季度。Comex交投最活跃的3月期铜一度跌3%至每磅5.3005美元（合每吨11,686美元），LME三个月期铜跌2.4%至每吨11,627.50美元；MINING.COM TOP 50中十家大型铜矿商自9月底以来市值合计蒸发1,400亿美元、跌幅28%，Southern Copper跌31%、Freeport-McMoRan跌29%。',
                orig_title='Copper miners on course for worst quarter since 2022 as price touches year low')),

    (CAT_GJ, ni('https://news.smm.cn/news/KBXO4FMXJCWZVWWORECVJ6SYFLX7XGYUCKZRFYI',
                '上海有色网', '12-10',
                '克里蒂卡尔格陵兰稀土中试厂建成',
                '克里蒂卡尔金属公司（Critical Metals）宣布完成格陵兰南部坦布里兹（Tanbreez）稀土项目中试厂建设安装并启用选冶实验室，中试厂每小时可处理约500公斤矿石，已储备约600吨大样矿石；该项目TREO资源量2,820万吨、重稀土占比约27%，公司计划2027年第一季度向承购商交付10至20吨重稀土精矿样品。')),

    # ── 💼 矿权交易 ─────────────────────────────────────────────
    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261215_10394322.htm',
                '矿业权市场', '12-14',
                '新疆民丰县东昆仑苍岩山锑矿勘查探矿权挂牌出让公告',
                '自然资源部组织新疆维吾尔自治区自然资源厅挂牌出让该锑矿探矿权（公告文号ZRZYBKYQCR〔2026〕025-08号），勘查矿种为锑矿，位于和田地区民丰县，面积4.2246平方千米，拟出让年限5年，起始价25.3476万元，出让收益率2.3%；网上报名时间为2026年12月15日至2027年1月26日，挂牌时间为2027年1月27日至2月16日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261215_10394325.htm',
                '矿业权市场', '12-14',
                '新疆乌恰县恰克马克钼多金属矿二区勘查探矿权挂牌出让公告',
                '该钼矿探矿权（公告文号ZRZYBKYQCR〔2026〕025-06号）位于克孜勒苏柯尔克孜自治州乌恰县，勘查矿种为钼矿，面积15.269平方千米，拟出让年限5年，起始价45.807万元，出让收益率2.3%；挂牌时间为2027年1月27日至2月16日，采用增价报价方式，每次增价幅度为10万元或其整数倍。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/jggs/jjgs/202612/t20261215_10394306.htm',
                '矿业权市场', '12-14',
                '湖南省临武县香花岭矿区三合圩锡多金属矿勘查探矿权出让结果公示',
                '湖南省公共资源交易中心公示，湖南省临武县香花岭矿区三合圩锡多金属矿勘查探矿权由江西懿鹏建设工程有限公司竞得（公示文号湘矿网挂〔2026〕28号），成交时间2026年11月27日，成交价18,030万元；面积23.2087平方千米，勘查矿种为锡矿，拟出让年限5年，起始价140万元，公示期2026年12月15日至12月29日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/xycrgs/tkq/202612/t20261215_10394374.htm',
                '矿业权市场', '12-13',
                '辽宁省凌源市柏杖子金矿外围金矿普查探矿权协议出让公示',
                '辽宁省自然资源厅公示，拟以协议方式向凌源日兴矿业有限公司出让凌源市柏杖子金矿外围金矿普查探矿权（公示文号辽探协示字〔2026〕15号），勘查矿种为金矿，位于朝阳市凌源市柏杖子村，面积0.2931平方千米；公示期2026年12月14日至12月28日。')),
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
    ('矿业权登记', CAT_ZC),
    ('印度出台新政', CAT_ZC),
    ('阿根廷2027年矿权', CAT_ZC),
    ('海关总署', CAT_SC),
    ('沪铜', CAT_SC),
    ('俄罗斯铝', CAT_SC),
    ('金诚信', CAT_HY),
    ('茶亭', CAT_ZK),
    ('江西地质局', CAT_ZK),
    ('切洛佩奇', CAT_ZK),
    ('纳纳迪', CAT_ZK),
    ('格陵兰稀土', CAT_GJ),
    ('Copper miners', CAT_GJ),
    ('力拓', CAT_MA),
    ('民丰县', CAT_KQ),
    ('乌恰县', CAT_KQ),
    ('香花岭', CAT_KQ),
    ('柏杖子', CAT_KQ),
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
