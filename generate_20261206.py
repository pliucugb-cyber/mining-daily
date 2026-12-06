# -*- coding: utf-8 -*-
"""
生成 2026-12-06 矿业资讯速览 index.html（周日）
- 12-05 的「今日新增」滚入「往期内容」（去 NEW 标记、按同类目合并）
- 30 天窗口（ARCHIVE_DAYS=30）回补历史条目
- 换入 12-05/12-06 采集的 17 条（is-new + NEW），更新计数
- 价格卡：国内 SHFE/上金所/GFEX 与 LME 均为最近已收盘交易日（12-04），全部由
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

REPORT = '2026-12-06'
GRAB = '2026-12-06'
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
                         r'\g<1>2026年12月06日 星期日', html)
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
    (CAT_SC, ni('https://news.smm.cn/news/FIYGQZDJTHWS56B42M5CY4QPV4UCGLQD6ZNFF4Y',
                '上海有色网', '12-05',
                '智利11月铜出口11.44万吨，对华出口1.75万吨',
                '智利海关数据显示，11 月铜出口量 114,405 吨，其中对中国出口 17,465 吨；当月铜矿石及精矿出口 976,744 吨，对中国出口 457,772 吨。')),

    (CAT_SC, ni('https://news.smm.cn/news/X6OXRFQX6PF65A4CUZS2F7WIAKPO2SZT344IWNY',
                '上海有色网', '12-05',
                '基金八周削减97亿美元铜押注，折合61万吨铜',
                'GEM 矿业咨询援引 CFTC 数据，纽约 COMEX 铜期货净敞口由 9 月 22 日的 140 亿美元降至 11 月 17 日的 43 亿美元，八周减仓折合 61 万吨铜，为 2006 年以来第二大降幅；同期经通胀调整铜价下跌 12%。')),

    (CAT_SC, ni('https://news.smm.cn/news/GE2ELXKCTLP6BYEVXQ2YLERAX5BZEBVI3HI7T7A',
                '上海有色网', '12-04',
                'IMF：央行购金潮被夸大，实物储备八年仅增8.5%',
                'IMF 货币与资本市场部撰文指出，2018 年以来各国央行黄金储备价值接近翻四倍，但金库实物数量仅增加 8.5%，称“大规模购金潮”言过其实；文章列出五大误区，提示金价波动可能高于股市、持有无利息且储存安保成本高。')),

    (CAT_SC, ni('https://news.smm.cn/news/MDH6HCTUGM7ZS6TWIRYUDR52JGQUGPONQPPGNFY',
                '上海有色网', '12-03',
                '高盛：“去全球化陷阱”令铜、油短缺周期拉长',
                '高盛《去全球化陷阱》报告测算，2020 年以来铜价每上涨 1,000 美元/吨仅吸引约 4 亿美元新增资本开支，较历史均值约 30 亿美元萎缩逾六倍；2019 年以来全球新增贸易限制措施增至约三倍，铜、油紧平衡状态或比以往周期更持久。')),

    (CAT_SC, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475714',
                '中国有色金属报', '12-05',
                '印尼镍矿配额收紧：明年用矿需求3.247亿湿吨',
                '中国有色金属报测算，印尼今年全年约需镍矿 2.88 亿湿吨，若在建项目按期投产，明年用矿量将增至 3.247 亿湿吨。若配额降至 2.75 亿湿吨，存量冶炼厂对进口矿依赖明显上升；降至 2.5 亿湿吨则需进口 3,800 万湿吨，约为今年预计进口量的 1.9 倍。')),

    (CAT_SC, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475713',
                '中国有色金属报', '12-05',
                '缺口溢价降温，机构预计铜价短期维持弱势',
                '中信建投期货认为，10 月中国铜精矿进口同比降 11.6%、现货原料仍紧，但巴拿马与第一量子重启谈判抬升远期供给预期，11 月冶炼检修集中使电解铜产量环比减少 3.8 万吨；终端淡季临近，缺口溢价降温，铜价短期偏弱。')),

    # ── 🌐 国际矿业动态 ─────────────────────────────────────────
    (CAT_GJ, ni('https://news.smm.cn/news/RSJYXKOMC3XOQAKUSAOTODA7WQMFFPDMTOT7B4Y',
                '上海有色网', '12-05',
                '阿曼两座重启铜矿投产，第三个项目2027年启动',
                '阿曼能源与矿产部投资总司长 Dhahab 称，该国两个重启的铜项目已于 2024—2025 年恢复生产，第三个计划 2027 年投运；新设国有贸易机构将集中铬铁矿出口并探索中游加工。勘探支出已从每年不足 2,000 万美元增至逾 1 亿美元。')),

    (CAT_GJ, ni('https://www.mining.com/when-congress-comes-calling-for-critical-minerals-companies',
                'MINING.COM', '12-04',
                '美民主党掌控两院，关键矿产企业面临国会问询',
                'MINING.COM 报道，民主党在 11 月赢下参众两院后，可能将对获得联邦支持的关键矿产企业从索要资料升级为传票，追查补贴流向与纳税人回报；业内建议相关企业提前建立资料保存与回应机制。',
                orig_title='When Congress comes calling for critical minerals companies')),

    # ── 🔍 找矿成果与勘查技术 ───────────────────────────────────
    (CAT_ZK, ni('https://www.mining.com/australias-largest-rare-earth-deposit-tied-to-ancient-continental-breakup',
                'MINING.COM', '12-04',
                '澳最大稀土矿床Mt Weld成因改写：源于20.75亿年前大陆裂解',
                '科廷大学牵头的研究将西澳 Goldfields 地区 Mt Weld 碳酸岩精确测年约 20.75 亿年前，挑战其源于南部非洲大规模火山活动的旧认识；研究认为古元古代大陆裂解可为西澳寻找新的稀土矿床提供线索。',
                orig_title='Australia’s largest rare earth deposit tied to ancient continental breakup')),

    # ── 🏭 行业动态 ─────────────────────────────────────────────
    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475701',
                '中国有色金属报', '12-05',
                '江铜德铜入选国家卓越级智能工厂',
                '江铜德铜入选 2026 年度国家卓越级智能工厂。该矿以“AI+视觉”实现浮选关键参数动态调参与皮带运行状态实时检测预警，并推进矿山专属业务模型、通用知识库驱动的 AI 智能体建设。')),

    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475711',
                '中国有色金属报', '12-05',
                '酒钢首次试制成功稀土大梁钢',
                '酒钢首次试制稀土大梁钢，检测显示晶粒更细、屈服强度与抗拉强度优于同规格普通大梁钢、低温冲击性能稳定，指标满足国标并优于高寒地区重卡车架用钢标准；下一步攻关冶炼工艺以打通稳定量产路径。')),

    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475725',
                '中国有色金属报', '12-05',
                '兰溪镁材料产业园迎来首家投产企业',
                '兰溪镁材料产业园迎来首家投产企业。园区规划面积 500 亩，重点发展镁、铝合金等轻金属材料，已招引镁合金轻量化结构件、轮毂等 10 个项目落地，总投资 28.8 亿元。')),

    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475727',
                '中国有色金属报', '12-05',
                '矿鸿联盟工作委员会成立，拟向有色矿山复制',
                '中国矿山安全学会矿鸿联盟工作委员会成立。矿鸿由华为与国家能源集团共建，截至 10 月生态汇聚 220 余家装备商、认证设备超 1,073 款、落地 52 个以上场景；委员会拟将成熟框架向有色金属等非煤矿山复制推广。')),

    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475794',
                '中国有色金属报', '12-05',
                '中国宏桥从“卖铝水”转向航空级高端铝材',
                '中国有色金属报报道，中国宏桥由“卖铝水”转向高端加工，铝材已用于火箭、机器人、海工装备、储能电站等领域。张波称十年前布局轻量化着眼减碳与交通轻量化，定位“不做搅局者，做整合者”。')),

    (CAT_HY, ni('https://www.cnmn.com.cn/ShowNews1.aspx?id=475772',
                '中国有色金属报', '12-05',
                '2026年中国再生铜产业绿色发展大会在赤峰召开',
                '2026 年中国再生铜产业绿色发展大会在赤峰召开。会议披露前三季度我国再生铜产量 375 万吨、同比增长 4.2%，全年有望超 510 万吨，可替代逾 2,000 万吨铜精矿资源；赤峰铜冶炼产能居北方城市前列。')),

    # ── 💼 矿权交易 ─────────────────────────────────────────────
    (CAT_KQ, ni('https://ky.mnr.gov.cn/zrgs/tkzrgs/202612/t20261205_10385065.htm',
                '矿业权市场', '12-04',
                '科右中旗墩德乌苏叶蜡石详查探矿权转让公示',
                '兴安盟自然资源局公示，嘉石矿业（兴安盟科尔沁右翼中旗）有限公司受让内蒙古自治区科右中旗墩德乌苏叶蜡石详查探矿权，公示文号兴自然资探转示〔2026〕007 号，公示期内可书面提出异议。')),

    (CAT_KQ, ni('https://ky.mnr.gov.cn/jggs/jjgs/202612/t20261205_10385069.htm',
                '矿业权市场', '12-04',
                '克州阿克陶砖瓦用页岩矿探矿权挂牌成交',
                '克孜勒苏柯尔克孜自治州自然资源局公示，新疆阿克陶县克孜勒陶托云都克集中开采 2 区 1 号砖瓦用页岩矿普查探矿权以公开挂牌方式成交，受让人为莎车县尤力吐孜农业开发有限公司，竞得人须在成交确认后 10 个工作日内缴清出让收益。')),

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
    ('智利', CAT_SC),
    ('COMEX', CAT_SC),
    ('IMF', CAT_SC),
    ('高盛', CAT_SC),
    ('印尼镍矿', CAT_SC),
    ('缺口溢价', CAT_SC),
    ('阿曼', CAT_GJ),
    ('国会', CAT_GJ),
    ('Mt Weld', CAT_ZK),
    ('德铜', CAT_HY),
    ('稀土大梁钢', CAT_HY),
    ('兰溪', CAT_HY),
    ('矿鸿', CAT_HY),
    ('宏桥', CAT_HY),
    ('再生铜', CAT_HY),
    ('叶蜡石', CAT_KQ),
    ('页岩矿', CAT_KQ),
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
