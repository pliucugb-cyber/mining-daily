# -*- coding: utf-8 -*-
"""
生成 2026-11-29 矿业资讯速览 index.html（周日）
- 11-28 的「今日新增」滚入「往期内容」（去 NEW 标记、按同类目合并）
- 30 天窗口（ARCHIVE_DAYS=30）回补历史条目
- 换入 11-27/11-28 采集的条目（is-new + NEW），更新计数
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

REPORT = '2026-11-29'
GRAB = '2026-11-29'
ARCHIVE_DAYS = 30
REPORT_DT, CUTOFF_DT = window(REPORT, ARCHIVE_DAYS)
item_after_cutoff = partial(_item_after_cutoff, report_dt=REPORT_DT, cutoff_dt=CUTOFF_DT)
DATA_ASOF = '09-09'   # 电解钴：SMM 无连续日K，保留最近一次人工值

# ============ 1. 标题 / 日期 / build-version ============
html, _n_title = re.subn(r'<title>[^<]*</title>',
                         '<title>%s · %s</title>' % (SITE_NAME, REPORT), html, count=1)
assert _n_title == 1, 'title 替换次数异常: %d' % _n_title
assert '<title>%s · %s</title>' % (SITE_NAME, REPORT) in html, '站点标题格式不符'

html, _n_badge = re.subn(r'(<span class="date-badge"[^>]*>)2026年11月\d{2}日 星期.',
                         r'\g<1>2026年11月29日 星期日', html)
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
    (CAT_SC, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475628',
                '中国有色金属报', '11-26',
                '金银比持续抬升，银价超跌风险减弱',
                '中国有色金属报 11 月 26 日分析，7 月底以来白银结束反弹重回下跌，截至 11 月 17 日沪银主力 2702 合约累计下跌约 35%、最低逼近 11000 点，跌幅明显大于黄金。美国 10 月 CPI 环比上涨 0.4%、核心 CPI 上涨 0.3% 且连续 3 个月维持，市场对 12 月加息预期升至 95%，金银比持续抬升，银价超跌风险有所减弱。')),

    (CAT_SC, ni('https://www.ccmn.cn/news/ZX003/202611/2af9b2e004c64445af9437f1d7f1a1ba.html',
                '长江有色网', '11-27',
                '四氧化三钴周内四连涨，原料偏紧叠加正极补库',
                '长江有色金属网 11 月 27 日指出，四氧化三钴价格周内四次上调，短期行情强弱高度绑定钴原料供应：海外钴矿供应扰动延续、原料到货持续偏紧，叠加下游三元正极材料补库，价格仍有偏强动力；若钴矿到港恢复、原料紧张缓解且下游高价采购意愿回落，涨势或放缓、转入震荡整理。')),

    (CAT_SC, ni('https://news.smm.cn/news/JJOSDG7WVP3LTBDUQOHM7T2DX3T2GM57XXDRANQ',
                '上海有色网', '11-29',
                '汇丰：金价若跌破3400美元/盎司意味牛市里程碑逆转',
                '汇丰首席贵金属分析师斯蒂尔认为判断金价见底为时过早：若股市继续走弱，为弥补亏损的流动性卖盘可能把金价压至每盎司 3400 美元下方，意味着本轮牛市重要里程碑被逆转。盛宝银行汉森则称抛售动能已有减弱迹象，金价若日收盘站上 3590 美元可确认反弹、看向 3700 美元，白银关键门槛在 41.50 美元；今年黄金累计下跌约 19%、白银跌约 43%。')),

    # ── 🔍 找矿成果与勘查技术 ────────────────────────────────────
    (CAT_ZK, ni('https://www.cgs.gov.cn/ywdt/dwdt/202611/t20261128_873495.html',
                '中国地质调查局', '11-28',
                '智能找矿（AI-OreSeeking）培训交流班在南京开班',
                '中国地质调查局自然资源综合调查指挥中心 11 月 27 日在江苏南京举办智能找矿（AI-OreSeeking）培训交流班，20 余家局属单位及部分省地勘单位近 70 名业务人员参加。培训聚焦地质数据处理分析、智能预测评价与找矿靶区圈定开展实操演练，并分享甘肃李子园—花崖沟金矿重点调查区、山东 1:5 万朱吴幅等智能找矿预测示范案例。')),

    # ── 🏭 行业动态 ─────────────────────────────────────────────
    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475651',
                '中国有色金属报', '11-27',
                '矿鸿联盟工委会在鄂尔多斯成立，三座标杆矿成果发布',
                '11 月 26 日，中国矿山安全学会矿鸿联盟工作委员会在鄂尔多斯康巴什成立，主任委员单位为华为技术有限公司，同期发布鄂尔多斯市煤炭行业人工智能及矿鸿应用三年行动计划示范阶段标杆矿成果，麻地梁、色连二、红庆河三矿亮相。麻地梁煤矿完成 255 台套矿鸿改造、按 12 类物模型接入，基于 50 类 AI 视觉算法使告警闭环准确率达 90% 以上。')),

    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475579',
                '中国有色金属报', '11-25',
                '中色科技铝加工装备产业化推广10余项成果',
                '中铝国际所属中色科技围绕有色金属加工装备推进科技成果产业化，已实现铝带冷轧机组、铝带热轧机组、全油回收系统等 10 余项技术推广应用。其中 2300mm 与 2800mm 六辊铝带冷轧机组成为核心产品，公司以“技术+装备”“技术+EPC”等模式推动装备供货与工程总承包合同落地签约。')),

    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475574',
                '中国有色金属报', '11-25',
                '炬申股份发布铜铝锌现货价格与电子仓单系统',
                '11 月 18 日，炬申股份在海口举行的有色金属行业贸易物流高质量发展论坛上发布“炬申价格”与“炬申现货电子仓单”。“炬申价格”首发铜、铝、锌 3 个品种，以在库实物为锚做第三方现货价格评估；电子仓单系统跑通仓单签发、质押登记、银行放款、还款解押、凭单提货全流程，防范“一货多单”与重复质押。')),

    (CAT_HY, ni('http://static.cninfo.com.cn/finalpage/2026-11-27/1225690378.PDF',
                '巨潮资讯网', '11-27',
                '湖南白银子公司宝山矿业11月26日起停产检修15天',
                '湖南白银公告，全资子公司湖南宝山有色金属矿业于 11 月 25 日报送年终停产检修报告，计划自 2026 年 11 月 26 日起停产检修，检修时长约 15 天、预计 12 月 10 日完成，期间开展设备设施隐患排查与保养维护。公司称已提前做好采矿、提升、选矿各环节衔接安排，本次检修不会对经营情况造成影响。')),

    # ── 🎯 并购与投资 ───────────────────────────────────────────
    (CAT_MA, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475637',
                '中国有色金属报', '11-26',
                '五矿二十三冶签约香炉山钨业3年采掘工程',
                '11 月 23 日，五矿二十三冶与江西省修水香炉山钨业签署矿山采掘工程合同，服务周期 3 年，施工范围覆盖香炉山矿区巷道掘进、天井施工、采场采矿、锚网喷浆支护、井下及地表矿石运输、采空区治理及配套辅助工程等全部工序。该项目为中国五矿内部首个自建采掘队伍建设项目，将成建制接收原有作业人员。')),

    # ── 🌐 国际矿业动态 ─────────────────────────────────────────
    (CAT_GJ, ni('https://news.smm.cn/news/5BIMXVAI67PIJXWRWYBGNKNBOVKCILFOPCVXLVA',
                '上海有色网', '11-26',
                '秘鲁Reinfo到期倒计时，非正规采矿改革陷僵局',
                '秘鲁正赶在 12 月 31 日矿业正规化综合登记系统（Reinfo）到期前推动新监管框架，数百名矿工在利马与胡利亚卡游行要求延长四年。政府提出的 MAPE 法案拟给已登记矿工至 2028 年 6 月的正规化时间，目前仍停滞在国会委员会；矿业协会 SNMPE 反对续期，称该机制为非法活动提供掩护。秘鲁为全球第三大铜生产国，非正规采矿扩张加剧矿权冲突。')),

    # ── 💼 矿权交易（仅入月库 → 前端 #rightsCards，不进主列表）─────────
    (CAT_KQ, ni('https://ky.mnr.gov.cn/xycrgs/tkq/202611/t20261124_10371471.htm',
                '矿业权市场', '11-23',
                '察右后旗石英硅砂矿上部及深部勘查探矿权协议出让',
                '乌兰察布市自然资源局公示，以协议方式向察右后旗红格尔图乡沸石硅砂矿出让察右后旗陈家地、穆家地石英硅砂矿采矿权上部及深部勘查探矿权（公示文号：乌自然资探协议出让〔2026〕015号）。勘查矿种为冶金用石英岩，区块面积 0.417 平方千米，位于乌兰察布市察右后旗红格尔图镇。')),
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
    ('秘鲁', CAT_GJ),
    ('汇丰', CAT_SC),
    ('四氧化三钴', CAT_SC),
    ('金银比', CAT_SC),
    ('智能找矿', CAT_ZK),
    ('矿鸿', CAT_HY),
    ('中色科技', CAT_HY),
    ('炬申', CAT_HY),
    ('湖南白银', CAT_HY),
    ('香炉山', CAT_MA),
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
