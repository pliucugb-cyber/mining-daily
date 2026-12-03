# -*- coding: utf-8 -*-
"""
生成 2026-12-04 矿业资讯速览 index.html（周五）
- 12-02 的「今日新增」滚入「往期内容」（去 NEW 标记、按同类目合并）
- 30 天窗口（ARCHIVE_DAYS=30）回补历史条目
- 换入 12-03/12-04 采集的条目（is-new + NEW），更新计数
- 价格卡：国内 SHFE/上金所/GFEX 与 LME 均为最近已收盘交易日，全部由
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

REPORT = '2026-12-04'
GRAB = '2026-12-04'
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
                         r'\g<1>2026年12月04日 星期五', html)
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
    (CAT_SC, ni('https://geoglobal.mnr.gov.cn/zx/kysc/kcpjg/202612/t20261203_10383740.htm',
                '全球矿产资源信息系统', '12-03',
                '周三国际钯价飙升9%，LME锡涨逾4%',
                '周三国际矿产品价格多数上涨，钯收于 973.50 美元/盎司、涨 8.95%，为当日最强品种。LME 锡 42,455 美元/吨涨 4.29%，铜 12,402.50 美元/吨涨 1.23%，铝 2,854.50 美元/吨涨 0.67%；锌、镍分别跌 0.18%、0.56%。纽约金 3,660.7 美元/盎司涨 1.47%、银 44.52 美元/盎司涨 3.10%。')),

    (CAT_SC, ni('https://news.metal.com/newscontent/LVU6VL2MVDLFHGCY64GDQUMSMLQA6MDBWXXRZ5A-state-grid-aluminum-tender-volume-hits-2026-high-as-hq-material-batches-concentrate-smm-analysis',
                'SMM 国际站', '12-03',
                '国网11月铝招标289,413吨创年内新高',
                'SMM 统计，国家电网 11 月铝招标量 289,413 吨（含金属量），环比增 46.6%、为去年同期两倍，创 2026 年新高。三次总部物资招标占 57%，逾 96% 吨位将于 2027 年交付，订单后移特征明显。',
                orig_title='State Grid aluminum tender volume hits 2026 high as HQ material batches concentrate')),

    (CAT_SC, ni('https://news.metal.com/newscontent/W7QL3CRB5WSK6DLWZUWYBSHK5N4T4RAJTYMJO3A-smm-nickel-flash-indonesia-eyes-225',
                'SMM 国际站', '12-03',
                '印尼拟将2027年镍矿配额控制在2.25亿—2.5亿吨',
                'SMM 镍快讯称，印尼 2027 年镍矿配额拟控制在 2.25 亿至 2.5 亿吨（wmt）。对比 APNI 公布的 2026 年已批配额 3.72 亿吨，若按该区间收紧，降幅将超过三成，镍矿供应预期趋紧。',
                orig_title='Indonesia Eyes 225-250 Million mt Nickel Ore Quota for 2027')),

    (CAT_SC, ni('https://news.metal.com/newscontent/GOO7ISBF62UAU54A4Q2FD2J4ROA73HBXHKRI7NA-national-copper-cathode-social-inventory-hits-a-new-low-shanghai-spot-copper-premiums-stabilize-after-rising-smm-shanghai-spot-copper-weekly-review',
                'SMM 国际站', '12-03',
                '中国铜阴极社会库存创新低，上海现货升水企稳',
                'SMM 周度调研显示，中国铜阴极社会库存降至历史新低，上海地区现货升水在走高后趋于企稳。货源偏紧与下游刚需采购并存，现货端对铜价形成支撑。',
                orig_title='National copper cathode social inventory hits a new low; Shanghai spot copper premiums stabilize after rising')),

    # ── 📜 政策与监管 ───────────────────────────────────────────
    (CAT_ZC, ni('https://www.cgs.gov.cn/ywdt/ddyw/202612/t20261203_873773.html',
                '中国地质调查局', '12-03',
                '地调局印发地质调查成果转化管理规定并办首场培训',
                '中国地质调查局印发《地质调查成果转化管理规定》并举办首场专题培训会。《规定》共六章二十八条，界定可转化成果范围，明确权益获取、运营、出售和技术咨询服务四类转化方式及收益分配口径。局机关及局属单位负责人等 300 余人线上参会。')),

    # ── 🔍 找矿成果与勘查技术 ───────────────────────────────────
    (CAT_ZK, ni('https://geoglobal.mnr.gov.cn/zx/kcykf/resources_update/202612/t20261203_10383739.htm',
                '全球矿产资源信息系统', '12-03',
                '巴西马拉卡切塔石墨矿资源量增70%，成拉美最大',
                '阿特拉斯关键矿产公司公布巴西米纳斯吉拉斯州马拉卡切塔石墨矿更新资源量：矿石量由 2,420 万吨增至 4,120 万吨、增 70%，石墨矿物量由 136 万吨增至 217 万吨、增 59%，成为拉美已知最大石墨矿床。其中推定矿石量 2,800 万吨、品位 5.48%。')),

    (CAT_ZK, ni('https://geoglobal.mnr.gov.cn/zx/kygs/kygsrtz/202612/t20261203_10383738.htm',
                '全球矿产资源信息系统', '12-03',
                '金达利麦克德米特锂矿可副产镁，镁金属量6,410万吨',
                '金达利锂业（Jindalee Lithium）确认美国俄勒冈州麦克德米特项目可在产锂同时回收镁，首次公布镁资源量：推定镁矿石量 16 亿吨、品位 3.97%，折镁金属 6,410 万吨（氧化镁 1.06 亿吨）。更新后锂矿石资源量 32 亿吨、品位 0.131%，折碳酸锂当量 2,240 万吨、增 4%。')),

    # ── 🏭 行业动态 ─────────────────────────────────────────────
    (CAT_HY, ni('http://static.cninfo.com.cn/finalpage/2026-12-02/1225698988.PDF',
                '巨潮资讯网', '12-02',
                '中钨高新：五矿股份拟无偿划转30.60%股份',
                '中钨高新收到实际控制人中国五矿通知，控股股东五矿股份拟将其持有的 697,212,812 股 A 股（占总股本 30.60%）无偿划转至五矿集团湖南金属矿产有限公司。划转后直接控股股东变更，实际控制人仍为中国五矿；事项尚处筹划阶段。')),

    (CAT_HY, ni('http://static.cninfo.com.cn/finalpage/2026-12-03/1225703893.PDF',
                '巨潮资讯网', '12-03',
                '焦作万方：间接控股股东锦江集团被证监会立案',
                '焦作万方公告，第一大股东宁波中曼的间接控股股东杭州锦江集团 12 月 2 日收到证监会《立案告知书》，因涉嫌未按规定暂停证券交易被立案。公司称事项系锦江集团在其他上市公司的证券交易，与公司无关，生产经营正常。')),

    # ── 🌐 国际矿业动态 ─────────────────────────────────────────
    (CAT_GJ, ni('https://news.smm.cn/news/H3NOJMDHBAOWQV5G6DUNODMIEFKTBR3SCTOXHNA',
                '上海有色网', '12-03',
                '必和必拓与伦丁批准阿根廷Vicuña铜矿一期，投资87亿美元',
                '必和必拓与伦丁矿业批准阿根廷 Vicuña 铜矿一期最终投资决定，投资 87 亿美元，较 2026 年初估的 71 亿美元高约 23%。一期投产前五年年均产铜约 30 万吨铜当量，首批铜目标 2030 年下半年。必和必拓按 50% 权益出资 43 亿美元。')),

    (CAT_GJ, ni('https://news.smm.cn/news/5IGFYCSRGWKBPCSV4T247PVPAZ7GRFKT6ACU5QI',
                '上海有色网', '12-03',
                'Aurubis汉堡铜冶炼厂2027年中停产50天检修',
                '德国 Aurubis 称汉堡冶炼厂将于 2027 年中期停产约 50 天进行计划内维护，预计影响 2026-27 财年收益 3,400 万欧元。该厂年产能 40 万吨，满负荷下 50 天产量近 5.5 万吨精炼铜，相当于 LME 当前铜库存（35.2 万吨）的 15% 以上。')),

    (CAT_GJ, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475773',
                '中国有色金属报', '12-03',
                '有色协会与哈萨克斯坦矿业联盟签署合作备忘录',
                '12 月 2 日，中国有色金属工业协会与哈萨克斯坦矿业联盟在京签署合作备忘录，双方将在矿产资源开发、技术交流与项目对接方面深化合作。哈方表示在精深加工、关键金属提取及工业固废综合利用领域合作空间较大。')),

    # ── 💰 并购与投资 ───────────────────────────────────────────
    (CAT_MA, ni('http://static.cninfo.com.cn/finalpage/2026-12-04/1225705043.PDF',
                '巨潮资讯网', '12-04',
                '金钼股份243,000万元收购金仓矿业35%股权',
                '金钼股份以自有资金 243,000 万元受让中国冶金地质总局第一地质勘查院持有的金仓矿业 35% 股权，12 月 3 日签署产权交易合同。金仓矿业主营内蒙古东乌珠穆沁旗迪彦钦阿木铅锌银钼矿采选，该矿备案钼金属量 777,957 吨、平均品位 0.097%。')),

    (CAT_MA, ni('http://static.cninfo.com.cn/finalpage/2026-12-03/1225703925.PDF',
                '巨潮资讯网', '12-03',
                '海南矿业收购洛阳丰瑞氟业69.90%股权报告书修订',
                '海南矿业披露发行股份及支付现金购买资产报告书（修订稿），拟向王中喜、王琛及上海柏帝投资收购洛阳丰瑞氟业 69.90% 股权并配套募资。公司已按上交所并购重组委意见落实函补充标的公司历史沿革等内容，交易方案不变。')),

    # ── 💼 矿权交易 ─────────────────────────────────────────────
    (CAT_KQ, ni('http://static.cninfo.com.cn/finalpage/2026-12-02/1225703243.PDF',
                '巨潮资讯网', '12-02',
                '天华新能子公司取得江西奉新—宜丰锂矿采矿权',
                '天华新能控股子公司宜春盛源取得自然资源部颁发的江西省奉新县金子峰—宜丰县左家里矿区锂矿《不动产权证书（采矿权）》。矿区面积 0.8427 平方千米，权利期限自 2026 年 11 月 18 日至 2048 年 3 月 6 日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/kyqcrgg/tkq/202612/t20261203_10382390.htm',
                '矿业权市场', '12-02',
                '江西赣县大湖北区金多金属矿勘查探矿权挂牌出让',
                '江西省自然资源厅以网上挂牌方式出让赣州市赣县区大湖北区金多金属矿勘查探矿权（赣自然资网交矿〔2026〕47 号），勘查矿种为金矿，区块面积 1.25 平方千米。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/xycrgs/tkq/202612/t20261203_10382422.htm',
                '矿业权市场', '12-02',
                '辽宁凤城高家堡子金矿普查探矿权协议出让公示',
                '辽宁省自然资源厅公示凤城市青城子镇高家堡子金矿普查探矿权协议出让（辽探协示字〔2026〕12 号），受让人为丹东丹银矿冶有限责任公司，勘查矿种为金矿，区块面积 0.1013 平方千米。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/xycrgs/ckq/202612/t20261203_10382421.htm',
                '矿业权市场', '12-02',
                '喀左华星陶土矿业采矿权上部扩界协议出让公示',
                '朝阳市自然资源局公示喀左县华星陶土矿业有限公司采矿权上部扩界协议出让（朝采协示字〔2026〕5 号），开采矿种为陶瓷土，开采规模 5.0 万吨/年，矿区面积 0.256 平方千米。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/tkzrgs/202612/t20261203_10382369.htm',
                '矿业权市场', '12-02',
                '辽宁本溪盘岭铜铅锌矿勘探探矿权转让公示',
                '辽宁省自然资源厅公示本溪县盘岭（铜）铅锌矿勘探探矿权转让（辽自然资探转公字〔2026〕33 号），转让人凤城市鑫汇矿业、受让人本溪厚德矿业，勘查面积 8.3502 平方千米，有效期至 2028 年 8 月 1 日。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/ckzrgs/202612/t20261203_10382368.htm',
                '矿业权市场', '12-02',
                '承德兴隆申家胡同耐火粘土、灰岩矿采矿权转让',
                '承德市自然资源和规划局公示兴隆县生华矿业申家胡同耐火粘土、建筑石料用石灰岩矿采矿权转让（承采矿交易示字〔2026〕6 号），受让人为兴隆县博信矿业，有效期至 2034 年 8 月 26 日。')),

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
    ('钯价', CAT_SC),
    ('国网11月铝招标', CAT_SC),
    ('印尼拟将2027年镍矿配额', CAT_SC),
    ('铜阴极社会库存创新低', CAT_SC),
    ('地质调查成果转化', CAT_ZC),
    ('马拉卡切塔', CAT_ZK),
    ('麦克德米特', CAT_ZK),
    ('中钨高新', CAT_HY),
    ('焦作万方', CAT_HY),
    ('阿根廷Vicu', CAT_GJ),
    ('Aurubis', CAT_GJ),
    ('哈萨克斯坦矿业联盟', CAT_GJ),
    ('金仓矿业', CAT_MA),
    ('丰瑞氟业', CAT_MA),
    ('天华新能', CAT_KQ),
    ('大湖北区', CAT_KQ),
    ('高家堡子', CAT_KQ),
    ('华星陶土', CAT_KQ),
    ('盘岭', CAT_KQ),
    ('申家胡同', CAT_KQ),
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
