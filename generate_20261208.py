# -*- coding: utf-8 -*-
"""
生成 2026-12-08 矿业资讯速览 index.html（周二）
- 12-07 的「今日新增」滚入「往期内容」（去 NEW 标记、按同类目合并）
- 30 天窗口（ARCHIVE_DAYS=30）回补历史条目
- 换入 12-08 采集的 20 条（is-new + NEW），更新计数
- 价格卡：国内 SHFE/上金所/GFEX 与 LME 均为最近已收盘交易日（12-07 收盘；LME 12-08 亚洲盘进行中），全部由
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

REPORT = '2026-12-08'
GRAB = '2026-12-08'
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
                         r'\g<1>2026年12月08日 星期二', html)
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
    (CAT_SC, ni('https://news.smm.cn/news/EGBVDHBWJ7D4XB2SPVA5DMLGL35HJSYV7BDEVSY',
                '上海有色网', '12-08',
                '金价两周涨近10%，CTA仓位转为近两年最大规模做空',
                '金价从11月25日每盎司约3426美元的15个月低点反弹至约3770美元，两周累计上涨近10%。美国11月就业岗位减少6000个，远低于市场预期的新增约9万个，前两个月数据合计下修7.8万个，美元指数从105.31的21个月高位回落。高盛交易台称趋势跟踪基金黄金仓位已转为近两年最大规模做空，空头回补成为本轮反弹主要买盘。')),

    (CAT_SC, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475857',
                '中国有色金属报', '12-08',
                '铅市四季度“此消彼长”：原生铅减产、再生铅复产',
                '1—10月国内原生铅产量332.53万吨、同比增长4.3%，再生铅271.9万吨、同比下降15.9%；进口铅精矿加工费降至-240美元/干吨，国产加工费由300元/金属吨降至-200元/金属吨。四季度原生铅产量预计下降，再生铅因废电动车电池价格回落、周度开工率自20%回升至39%而增产。LME铅库存自7月15日的45.66万吨累计去库20.28万吨，且基本集中在新加坡仓库。')),

    (CAT_SC, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475855',
                '中国有色金属报', '12-08',
                '锡价低位反弹属情绪修复，需求尚未实质改善',
                '沪锡、伦锡期货价格宽幅震荡后自低位反弹，但焊料厂实际订单与下游开工数据未明显改善，下游追涨补库有限，机构判断本轮反弹更多是情绪与估值修复而非需求反转。支撑来自缅甸锡矿复产进度低于预期、矿石品位下降，以及国内社会库存、上期所仓单与LME锡库存均处历史偏低分位、现货升水坚挺。')),

    # ── 🔍 找矿成果与勘查技术 ───────────────────────────────────
    (CAT_ZK, ni('https://geoglobal.mnr.gov.cn/zx/kcykf/resources_update/202612/t20261208_10388239.htm',
                '全球矿产资源信息系统', '12-08',
                '南澳托尔莫金矿首报资源量，银820万盎司、金5.9万盎司',
                '巴顿黄金公司首次提交南澳州塔库拉附近托尔莫金矿资源量：推测矿石资源量314万吨，银品位82克/吨、金0.59克/吨，折银金属820万盎司、金5.9万盎司；西部矿段贡献211万吨、银品位119克/吨。公司称西矿段可能是澳交所上市矿企中品位最高的银矿床之一，复合样已送珀斯ALS做重选与淋滤试验，结果预计2027年一季度出炉。')),

    # ── 📜 政策与监管 ───────────────────────────────────────────
    (CAT_ZC, ni('https://news.smm.cn/news/7KUWMICWDXMNVDR23RXAZYU6LNITA72KCBD2XQQ',
                '上海有色网', '12-08',
                '工信部就《锂离子电池编码规则》等3项强制性国标征求意见',
                '12月7日工业和信息化部科技司公示《锂离子电池编码规则》等3项强制性国家标准（征求意见稿）及编制说明，公示期为2026年12月8日至2027年2月5日，意见可反馈至kjbz@miit.gov.cn。')),

    (CAT_ZC, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475858',
                '中国有色金属报', '12-08',
                '印度批复281.4亿卢比关键矿产加工补贴，瞄准锂镍精炼',
                '11月4日印度政府批复“促进关键矿产加工资本支出支持计划”，规模281.4亿卢比，首次对锂、镍精炼环节给予资本支出补贴，按合格资本支出的30%、经竞争性招标遴选承建主体并分里程碑拨付，拟支持建设两座锂加工厂与两座镍加工厂。印度政府预计撬动1000亿卢比投资，到2030年形成6万吨锂、10万吨镍年加工能力。')),

    (CAT_ZC, ni('https://news.smm.cn/news/QAGJWGAGSL3DQCMGKTNUHWJT4OUNFPUFLAQIRPI',
                '上海有色网', '12-08',
                '上期所新增锌期货交割库仓储租金，库房0.50元/吨/天',
                '12月7日上海期货交易所发布〔2026〕283号公告，自发布之日起新增设置锌期货交割库仓储租金：库房0.50元/吨/天，货场0.30元/吨/天维持不变，上期综合业务平台同步调整。')),

    # ── 🏭 行业动态 ─────────────────────────────────────────────
    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475843',
                '中国有色金属报', '12-08',
                '中色协与哈萨克斯坦矿业联盟签署合作备忘录',
                '12月2日中国有色金属工业协会与哈萨克斯坦矿业联盟签署合作备忘录，协会副会长贾明星与哈方主席雷斯帕诺夫·努尔兰代表双方签约。双方将完善项目信息共享机制、加强重点领域技术交流，推动哈方矿产资源精深加工、关键金属提取及工业固废综合利用与中国采选冶技术、产业化经验对接。')),

    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475856',
                '中国有色金属报', '12-08',
                '印尼2027年镍矿配额降至2.25亿~2.5亿吨，或推动镍钴价格上行',
                '印尼能矿部将2027年镍矿RKAB产量配额目标定为2.25亿~2.5亿吨，较2026年实际配额2.9亿吨收紧0.4亿~0.65亿吨；印尼2025年占全球镍矿供给的67%。机构测算按2.35亿吨配额、湿法镍矿削减30%计，全球镍供需将由过剩48万金属吨转为紧缺约2万金属吨，叠加刚果（金）11月23日重启钴出口禁令，2027年钴供需缺口占需求比例或由9%扩大至14%。')),

    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475847',
                '中国有色金属报', '12-08',
                '铜精矿TC跌入负值，滇中有色前10月降本增效1207万元',
                '铜精矿加工费跌入负值，原料采购不仅赚不到加工费甚至需倒贴，叠加硫酸等副产品价格波动，冶炼企业利润空间被极限挤压。滇中有色2026年1—10月累计降本增效1207.27万元，其中外委转自检417.44万元、修旧利废789.83万元，年度降本目标完成率80%；公司推行“技术指标财务化管理”，把物耗、能耗、回收率等指标换算成成本效益并分解到班组。')),

    # ── 🌐 国际矿业动态 ─────────────────────────────────────────
    (CAT_GJ, ni('https://www.mining.com/glencore-trims-copper-outlook-but-eyes-output-rebound',
                'MINING.COM', '12-07',
                '嘉能可下调2026年铜产量指引上限，2028年目标超100万吨',
                '嘉能可将2026年铜产量指引上限由87万吨下调至83万吨（区间81万~83万吨），主因年内把加拿大Kidd铜锌矿出售给Discovery Silver、减少约1.1万吨产量；2025年产量85.16万吨，低于2024年的约95.2万吨。公司预计2027年产量回升至85.5万~90.5万吨，并计划2028年底基础铜业务年产量超过100万吨、2035年达160万吨。',
                orig_title='Glencore trims copper outlook but eyes output rebound in 2027')),

    (CAT_GJ, ni('https://www.mining.com/eldorado-gold-starts-copper-concentrate-shipments-from-skouries-mine-',
                'MINING.COM', '12-07',
                'Eldorado旗下Skouries矿开始向保加利亚Aurubis发运铜精矿',
                'Eldorado Gold 12月7日宣布，希腊北部Skouries矿的铜金精矿已开始发运，经约450公里公路运至保加利亚Pirdop的Aurubis冶炼厂。公司称这标志该项目进入欧洲加工市场，铜被欧盟同时列为关键金属与战略金属，其精矿销售策略以欧盟境内冶炼厂为主、辅以贸易商。',
                orig_title='Eldorado Gold starts copper concentrate shipments from Skouries mine to Aurubis smelter')),

    (CAT_GJ, ni('https://geoglobal.mnr.gov.cn/zx/kczygl/zcdt/202612/t20261208_10388236.htm',
                '全球矿产资源信息系统', '12-08',
                '美国对巴西稀土兴趣上升，多笔协议锁定供应',
                '澳大利亚圣乔治公司为其巴西米纳斯吉拉斯州阿拉萨稀土项目与美国菲尼克斯尾矿公司签署长期供货协议，投产后前5年产品的20%供美方，首批对美出口有望2029年开始。此前美国稀土公司以28亿美元并购塞拉贝尔德，美国进出口银行亦有意为阿克拉拉在路易斯安那州的戴纳莫项目提供7.5亿美元融资。巴西稀土储量居世界第二，正成为对美关税谈判的重要筹码。')),

    (CAT_GJ, ni('https://news.smm.cn/news/35HOYVXF3LFG2BL5APJXPSBVTLRTVRGI7FUZA4Y',
                '上海有色网', '12-08',
                '刚果（金）重启钴出口禁令，巨量库存削弱提振效果',
                '12月7日刚果（金）战略矿产监管机构ARECOMS宣布再次全面禁止钴出口直至另行通知，此前钴价于11月初再度跌破每磅20美元。2026年前10个月全球主要加工国进口氢氧化钴中间品仅7.4万公吨，远低于去年同期的30.1万吨，但下游前期囤货与当地最大生产商持续累积的未售库存（去年二季度末已达5.7万吨）正在削弱禁令效果。')),

    # ── 💰 并购与投资 ───────────────────────────────────────────
    (CAT_MA, ni('https://www.mining.com/latin-metals-lands-42-6-million-peru-copper-deal-with-minsur',
                'MINING.COM', '12-07',
                'Latin Metals与Minsur签4262万美元Lacsha铜矿期权协议',
                'Latin Metals与秘鲁Minsur签署最终期权协议：Minsur先支付262万美元并在5年内出资6万米钻探，取得Lacsha铜矿首期75%权益，交易总额可达4262万美元，较8月公布的初稿缩短一年。Minsur还可在完成首期后180天内以2000万美元收购剩余25%，Latin Metals则保留永久生产权益金。',
                orig_title='Latin Metals lands $42.6 million Peru copper deal with Minsur')),

    (CAT_MA, ni('https://news.metal.com/newscontent/FFX7QVPJDJON5B7TSMTPBGW4AIAII422REZLVPA-smm-flash-santacruz-silver-to-acquire-southern-silver-in-all-share-deal-expanding-mexican-silver-lead-zinc-footprint',
                'SMM 国际站', '12-08',
                'Santacruz以2.05亿加元全股票收购Southern Silver',
                '12月3日Santacruz Silver与Southern Silver签署最终收购协议，以约2.05亿加元全股票交易收购后者全部股份，从而把墨西哥杜兰戈州尚未开发的Cerro Las Minitas银铅锌项目纳入资产组合，该项目含铅资源量约43.36万吨。Santacruz现有在产矿山2025年产铅金属11094吨，交易尚需2027年3月股东批准及监管许可。',
                orig_title='Santacruz Silver to Acquire Southern Silver in All-Share Deal, Expanding Mexican Silver-Lead-Zinc Footprint')),

    # ── 💼 矿权交易 ─────────────────────────────────────────────
    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261208_10386651.htm',
                '矿业权市场', '12-07',
                '湖北阳新阮家湾东铜多金属矿勘查探矿权网上挂牌出让',
                '湖北省自然资源厅委托省矿业权储备交易中心以网上挂牌方式出让阳新县阮家湾东矿区铜多金属矿勘查探矿权，勘查矿种为铜矿，面积22.6332平方千米，公告文号鄂矿网挂〔2026〕14号，交易平台为湖北省公共资源产权交易平台。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261208_10386653.htm',
                '矿业权市场', '12-07',
                '湖北武穴田冲金矿勘查探矿权挂牌，起始价3.231万元',
                '湖北省自然资源厅以网上挂牌方式出让武穴市田冲矿区金矿勘查探矿权，面积1.077平方千米、勘查工作程度为草根，拟出让年限5年，起始价3.231万元、起始出让收益率2.3%，挂牌时间为2027年1月20日至2月16日，公告文号鄂矿网挂〔2026〕17号。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/tkzrgs/202612/t20261208_10386643.htm',
                '矿业权市场', '12-07',
                '湖南郴州荷花坪锡多金属矿普查探矿权以作价出资转让',
                '湖南省自然资源厅公示，湖南省矿产资源调查所将郴州市苏仙区荷花坪矿区锡多金属矿普查探矿权以作价出资方式转让给湖南黄金集团地质勘探有限责任公司，勘查面积2.0324平方千米、矿种为锡矿，公示文号湘自然资探矿权转让公示〔2026〕16号，公示期2026年12月8日至12月21日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/tkzrgs/202612/t20261208_10386642.htm',
                '矿业权市场', '12-07',
                '内蒙古乌拉特中旗巴音杭盖玉髓矿探矿权1060万元转让',
                '巴彦淖尔市自然资源局公示，乌拉特中旗戈壁红奇玉矿业开发有限责任公司将巴音杭盖苏木玉髓矿详查探矿权以1060万元出售给巴彦淖尔市萤鑫舟矿业有限责任公司，勘查面积0.8408平方千米，公示文号巴自然资探转示〔2026〕1号。')),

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
    ('金价', CAT_SC),
    ('铅市', CAT_SC),
    ('锡价', CAT_SC),
    ('托尔莫', CAT_ZK),
    ('工信部', CAT_ZC),
    ('印度', CAT_ZC),
    ('上期所', CAT_ZC),
    ('中色协', CAT_HY),
    ('印尼', CAT_HY),
    ('滇中', CAT_HY),
    ('嘉能可', CAT_GJ),
    ('Skouries', CAT_GJ),
    ('巴西稀土', CAT_GJ),
    ('刚果', CAT_GJ),
    ('Latin Metals', CAT_MA),
    ('Santacruz', CAT_MA),
    ('阮家湾', CAT_KQ),
    ('田冲', CAT_KQ),
    ('荷花坪', CAT_KQ),
    ('巴音杭盖', CAT_KQ),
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
