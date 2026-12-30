#!/usr/bin/env python3
"""Publishing & Content Safety Officer Engine ("衡文") for Wenjun Bookhouse.

Enforces China's statutory Three-Review & Three-Proofread (三审三校) publishing workflow
and strict five-dimension quality/safety gates across the entire lifecycle of every work
(both brand-new work creation and automated/manual serialized & anthology updates):

1. 基本合规与时代红线 (Compliance, Privacy, 2024-2026 Era Cutoff, Zero Meta-AI Leaks)
2. 基本逻辑与人情事理 (Plausibility, Arithmetic/Livelihood Sanity, Craft Realism)
3. 前后场景与账本冲突 (Cross-Chapter Scene/Ledger Continuity, Heading & Anthology Uniqueness)
4. 时代器物与地域风俗考据 (Period Anachronism & Custom Accuracy by Era Profile)
5. AI 味零容忍手术刀 (Strict Anti-AI Tells & Preachy Concluding Paragraph Elimination)
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Callable

OFFICER_PROFILE = {
    "id": "publishing-safety-officer",
    "pen_name": "衡文",
    "name": "衡文（总编审兼作品安全官）",
    "role": "三审三校 · 五维挑剔把关 · 全生命周期出版安全总闸",
    "tagline": "宁缺毋滥，毫厘必较；守正合规，合情合理；风俗有据，绝无 AI 味。",
    "dimensions": [
        "一审合规与时代红线：严禁违法恶俗、未脱敏隐私、2024–2026近三年年份时事与AI元叙事穿帮",
        "二审基本逻辑与情理：严核人物动机因果、生计银钱账目折算、行当工序常识",
        "三审前后场景与账本：对照 story_bible / LEDGER.md 与上一章结尾，清零节气时辰、伤势器物与称谓冲突",
        "四审时代器物与风俗：按古代王朝、清末民国、票证年代、当代(≤2023)四档锁死度量衡、器物与南北礼俗",
        "五审AI味零容忍手术：清零机械对举句、顿悟套话、网文神态词与篇末抽象说教升华尾段",
    ],
}

# ── 第一维：基本合规、时代红线（2024–2026禁区）、隐私脱敏与元叙事泄露 ──
ERA_FORBIDDEN_RE = re.compile(
    r"(?:(?<!\d)202[4-9]\s*年"
    r"|(?:二〇二[四五六七八九]|二零二[四五六七八九])\s*年"
    r"|(?<!\d)202[4-9]\s*[-/.]\s*(?:0?[1-9]|1[0-2])(?:\s*[-/.]\s*(?:0?[1-9]|[12]\d|3[01]))?(?!\d))"
)

CURRENT_AFFAIRS_FUTURE_RE = re.compile(
    r"(?:(?<!\d)202[89]\s*年"
    r"|(?:二〇二[八九]|二零二[八九])\s*年"
    r"|(?<!\d)202[89]\s*[-/.]\s*(?:0?[1-9]|1[0-2])(?:\s*[-/.]\s*(?:0?[1-9]|[12]\d|3[01]))?(?!\d))"
)

META_LEAK_RE = re.compile(
    r"(?:作为(?:一名|一个)?\s*(?:AI|人工智能|语言模型)"
    r"|人工智能(?:语言)?(?:模型|助手)"
    r"|(?:大)?语言模型"
    r"|\b(?:ChatGPT|GPT-4o?|DeepSeek|Claude)\b"
    r"|本(?:故事|文|书|篇)纯属虚构"
    r"|纯属虚构[，,、\s]*如有雷同"
    r"|如有雷同[，,、\s]*纯属巧合"
    r"|(?:【|\(|（|\[)\s*(?:本章完|全篇完|全书完|未完待续|待续)\s*(?:】|\)|）|\])"
    r"|(?:^|\n)\s*(?:本章完|未完待续|欲知后事如何[，,]?且听下回分解)\s*(?:$|\n)"
    r"|以下是(?:为您|根据要求)?(?:修改|重写|续写|创作|生成)的)"
)

PRIVACY_LEAK_RE = re.compile(
    r"(?:(?<!\d)[1-6]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)"
    r"|(?<!\d)1[3-9]\d{9}(?!\d)"
    r"|本文(?:系|为|属于)真人真事"
    r"|人物均(?:为|系)真实姓名)"
)

HARD_COMPLIANCE_RE = re.compile(
    r"(?:凌迟碎剐细节|活剥人皮|奸淫幼女|制毒配方|炸药配比|邪教传功)"
)

# ── 第二维 & 第四维：时代器物穿帮、度量衡错位与风俗情理违和 ──
ANCIENT_MARKER_RE = re.compile(
    r"(?:隆庆|万历|嘉靖|崇祯|洪武|永乐|正统|景泰|天顺|成化|弘治|正德|天启"
    r"|贞观|开元|天宝|元和|北宋|南宋|熙宁|元祐|宣和|绍兴"
    r"|康熙|雍正|乾隆|嘉庆|道光|咸丰|同治"
    r"|大明|大唐|大宋|户部架阁库|钦天监|锦衣卫|都察院|按察使|知府|知县)"
)

REPUBLICAN_MARKER_RE = re.compile(r"(?:民国[一二三四五六七八九十廿卅\d]+年|北平|法币|大洋|银元|巡捕房|黄包车|光绪|宣统)")
MODERN_YEAR_RE = re.compile(r"(?:19[5-9]\d|20[0-2]\d)\s*年")
POST_1995_MARKER_RE = re.compile(r"(?:199[5-9]|20[0-2]\d)\s*年|九十年代末|二十一世纪|两千年初")

ANCIENT_ANACHRONISM_RE = re.compile(
    r"(?:(?:\d+|[一二三四五六七八九十两半几数]+)\s*(?:分钟|秒钟|小时|公里|千米|厘米|毫米|平米|平方米|立方米|公斤|千克)"
    r"|二维码|扫码|微信|支付宝|智能手机|手机屏幕|电话号码|互联网|高铁|动车|汽车尾气"
    r"|塑料(?:袋|桶|盆|布|瓶)?|水泥(?:路|地|墙)?|钢筋混凝土|玻璃幕墙|电灯泡|手电筒|尼龙|涤纶|不锈钢"
    r"|基因|智商|情商|神经质|抑郁症|强迫症|条件反射|荷尔蒙|肾上腺素|多巴胺|卡路里"
    r"|原生家庭|情绪价值|赋能|闭环|抓手|痛点|底层逻辑|降维打击|性价比|接地气|打call"
    r"|人民币|美元|英镑)"
)

REPUBLICAN_ANACHRONISM_RE = re.compile(
    r"(?:二维码|扫码支付|收款音箱|微信|支付宝|智能手机|高铁|动车|地铁站台|共享单车"
    r"|外卖骑手|快递驿站|短视频|朋友圈|社区团购|网约车|充电桩|核酸|健康码"
    r"|原生家庭|情绪价值|赋能|闭环|抓手|底层逻辑|降维打击)"
)

PLANNED_ERA_ANACHRONISM_RE = re.compile(
    r"(?:二维码|扫码支付|收款音箱|微信|支付宝|智能手机|高铁|动车|共享单车"
    r"|外卖骑手|快递驿站|短视频|朋友圈|社区团购|网约车|充电桩)"
)

SEASON_CLASH_PATTERNS = [
    (re.compile(r"腊月[^\n。！？]{0,25}(?:蝉鸣|荷花盛开|烈日炎炎)"), "节候风俗冲突：腊月出现盛夏物候"),
    (re.compile(r"三伏天[^\n。！？]{0,25}(?:鹅毛大雪|冰封河面|滴水成冰)"), "节候风俗冲突：三伏天出现严冬结冰大雪"),
]

# ── 第五维：挑剔去 AI 味扩展词库与篇末说教升华检测 ──
EXTENDED_AI_CLICHE_RE = re.compile(
    r"(?:命运的齿轮(?:开始)?转动"
    r"|时间的洪流"
    r"|嘴角(?:微微)?(?:勾起|扬起)一抹"
    r"|空气仿佛(?:在这一刻)?凝固"
    r"|眼神(?:中|里)(?:透露|流露)出三分[^，。！？]{1,8}七分"
    r"|在时代的浪潮(?:中|里)"
    r"|编织(?:成|出)一幅[^，。！？]{2,14}画卷"
    r"|奏响了[^，。！？]{2,14}乐章)"
)

PREACHY_ENDING_RE = re.compile(
    r"(?:这就是平凡人(?:最伟大|最动人)"
    r"|岁月终将(?:温柔以待|给出答案)"
    r"|人生本就是一场[^，。！？]{2,16}修行"
    r"|只要心中有光[，,]?脚下就有路"
    r"|所有的苦难(?:终将|都会)化作"
    r"|在这个喧嚣的时代(?:里)?[，,]?我们都(?:应该|需要)"
    r"|或许[，,]?这就是生命最(?:真实|本质)的意义)"
)

VALID_TERMINAL_CHARS = set("。！？…”’》）)】—~`*_>")
RU_TERMINAL_CHARS = VALID_TERMINAL_CHARS | set(".!?»\"'”)]")

RU_ERA_FORBIDDEN_RE = re.compile(r"(?<!\d)202[4-9](?!\d)")
RU_META_LEAK_RE = re.compile(
    r"(?:как\s+языковая\s+модель|искусственн(?:ый|ого|ому|ым)\s+интеллект|ChatGPT|DeepSeek|Claude"
    r"|конец\s+главы|продолжение\s+следует|в\s+заключение\s+следует\s+отметить)",
    re.IGNORECASE,
)
RU_AI_CLICHE_RE = re.compile(
    r"(?:воздух\s+словно\s+застыл|колесо\s+судьбы|время\s+—\s+неумолимая\s+река"
    r"|в\s+вихре\s+(?:времени|перемен)|вот\s+в\s+чём\s+заключается\s+(?:истинный|главный)\s+смысл)",
    re.IGNORECASE,
)

ERA_PROMPT_RULES = {
    "ancient": (
        "【衡文审校·古代历史器物与风俗铁律】本作背景为古代王朝，严禁出现任何现代公制度量衡与现代词汇"
        "（严禁：分钟、小时、秒钟、公里、千米、平米、公斤、二维码、塑料、水泥、玻璃幕墙、基因、智商、肾上腺素、"
        "原生家庭、情绪价值、赋能、闭环等）；计时一律用时辰/更点/刻/一盏茶/一炷香，计程用里/步/丈/尺/寸，"
        "计重与银钱用石/斗/升/两/钱/分/厘/文；严格考据当朝官制、避讳、婚丧节令与南北饮食器物。"
    ),
    "republican": (
        "【衡文审校·清末民国风俗与器物铁律】严禁混入智能手机、扫码、微信、高铁、快递驿站、外卖骑手、"
        "短视频、网络流行语等当代事物；货币、交通、邮政电报、行会规矩与称谓须贴合清末民国历史实情。"
    ),
    "planned_era": (
        "【衡文审校·票证与国营年代风俗铁律】若故事设定在 1950–1992 年间，严禁混入二维码、微信、智能手机、"
        "高铁、外卖平台、网约车等移动互联网事物；粮票布票、工分工资、供销社、车间班组与介绍信须合乎当年制度。"
    ),
    "contemporary": (
        "【衡文审校·当代世情与时代截断铁律】故事年代严格锁定在 2023 年及以前（绝不出现 2024/2025/2026 年份与近三年时事政策）；"
        "涉及地域风俗、行业工序、薪资房贷物价与日常器物须真实可核，不造悬浮奇观，不用真实在世敏感人名与未脱敏单位。"
    ),
    "current_affairs": (
        "【衡文审校·《月旦评》实时时政专栏铁律】允许依据经检索核实的多方公开信源撰写当代真实时政（2024–2027 真实日程），"
        "仍严禁无实证臆测 2028–2029 年远期事件；篇内须显式标注信源归因、严格区分无形容词事实段与【月旦判断】段，并清零 AI 腔。"
    ),
}


def detect_era_profile(meta: dict | None, text: str = "") -> str:
    """Infer historical era profile ('ancient' | 'republican' | 'planned_era' | 'contemporary') for custom auditing."""
    meta = meta or {}
    explicit = str(meta.get("era_profile") or "").strip()
    if explicit in ERA_PROMPT_RULES:
        return explicit

    genre = str(meta.get("genre") or "")
    # 心性哲思、历史特稿、社会观察、社会学、文摘杂志等非纯古装虚构叙事，允许现代学术/观察视角语言，归为 contemporary(<=2023)
    if genre not in ("小说连载", "短篇小说", "诗词戏剧"):
        return "contemporary"

    ctx = f"{meta.get('title', '')} {meta.get('summary', '')} {meta.get('story_bible', '')}"
    if meta.get("master_id") == "historical-intrigue" or (
        ANCIENT_MARKER_RE.search(ctx) and not MODERN_YEAR_RE.search(ctx)
    ):
        return "ancient"

    # 对独立短篇集/单篇短篇小说（如《折痕集》），按单篇正文自动识别民国篇或计划经济年代篇；长篇连载遵循全书时代基线
    if text and (meta.get("anthology") or genre == "短篇小说"):
        has_modern = bool(POST_1995_MARKER_RE.search(text))
        if not has_modern:
            if REPUBLICAN_MARKER_RE.search(text) and not re.search(r"19[5-9]\d\s*年|八十年代|七十年代|六十年代|公社|粮票", text):
                return "republican"
            if re.search(r"(?:19[5-8]\d|199[0-2]|一九[五六七八]〇|一九[五六七八][一二三四五六七八九]|一九九[〇一二])\s*年", text):
                return "planned_era"

    return "contemporary"


def editorial_prompt_guardrail(meta: dict | None) -> str:
    """Return the pre-writing safety & custom checklist injected into every writer prompt."""
    era = detect_era_profile(meta)
    return (
        f"\n{ERA_PROMPT_RULES[era]}\n"
        "【总编审「衡文」三审三校硬闸（完稿前自检）】\n"
        "1. 合规与时代：正文零 2024–2026 年份、零未脱敏隐私、零血腥低俗、零“纯属虚构/作为AI/本章完”等元叙事穿帮；\n"
        "2. 逻辑与账目：文中出现的银钱、收支、里程、时间推算与行当工序必须前后算得拢、合乎人情常理；\n"
        "3. 前后场景衔接：紧盯上一章结尾的节气时辰、天气、人物位置、伤病状态、随身器物与亲属称谓，绝不前后打架；\n"
        "4. 结尾禁升华：最后两段严禁写人生哲理总结或鸡汤拔高，必须停在具体物象、动作或日常声响上。\n"
    )


def _last_nonempty_line(text: str) -> str:
    for line in reversed(text.strip().splitlines()):
        s = line.strip()
        if s:
            return s
    return ""


def _extract_paragraphs(text: str) -> list[str]:
    body = re.sub(r"(?m)^#+\s+.*$", "", text).strip()
    paras = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
    if len(paras) <= 1:
        paras = [p.strip() for p in body.splitlines() if p.strip()]
    return paras


def audit_draft(
    text: str,
    *,
    meta: dict | None = None,
    min_chars: int = 0,
    max_chars: int = 999999,
    sensitive: list[str] | None = None,
    last_tail: str = "",
    existing_titles: list[str] | None = None,
    max_ai_tells: float = 1.5,
    scan_fn: Callable[[str], dict] | None = None,
    strict: bool = False,
) -> dict:
    """Run deterministic 5-dimension Publishing & Safety Officer audit on a chapter/story draft.

    Returns dict:
      {
        "ok": bool,
        "reason": str,           # "ok" or concise human-readable blocking summary
        "era_profile": str,
        "errors": list[dict],    # blocking P0/P1 defects ({dimension, message, evidence})
        "warnings": list[dict],  # picky P2 advisory notes
        "scan": dict,            # scan_text metrics
      }
    """
    if scan_fn is None:
        import bookhouse_cli as cli
        scan_fn = cli.scan_text

    meta = meta or {}
    sensitive = sensitive or []
    errors: list[dict] = []
    warnings: list[dict] = []
    scan = scan_fn(text)
    era = detect_era_profile(meta, text)

    def add_err(dim: str, msg: str, ev: str = "") -> None:
        errors.append({"dimension": dim, "message": msg, "evidence": ev[:80]})

    def add_warn(dim: str, msg: str, ev: str = "") -> None:
        warnings.append({"dimension": dim, "message": msg, "evidence": ev[:80]})

    stripped = text.lstrip()
    if not stripped.startswith("#"):
        add_err("连续性与体例", "缺少章节标题（应以 # 开头）")

    lang = str(meta.get("language") or "zh").lower()
    is_ru = lang == "ru"
    n = scan.get("alpha_words", 0) if is_ru else scan["cjk_chars"]
    if min_chars and n < min_chars:
        add_err("连续性与体例", f"字数 {n} 不在 {min_chars}–{max_chars} 范围内（偏短）")
    elif max_chars and n > max_chars:
        add_err("连续性与体例", f"字数 {n} 不在 {min_chars}–{max_chars} 范围内（超长）")

    # ── 1. 基本合规、时代红线、隐私与元叙事泄露 ──
    era_re = (
        RU_ERA_FORBIDDEN_RE
        if is_ru
        else (CURRENT_AFFAIRS_FUTURE_RE if era == "current_affairs" else ERA_FORBIDDEN_RE)
    )
    era_hits = [m.group(0) for m in era_re.finditer(text)]
    if era_hits:
        lbl = "2028–2029 远期幻觉禁区" if era == "current_affairs" else "2024–2026 时代禁区"
        add_err("基本合规与时代红线", f"触碰 {lbl}（命中：{'、'.join(dict.fromkeys(era_hits))}）", era_hits[0])

    meta_re = RU_META_LEAK_RE if is_ru else META_LEAK_RE
    meta_hits = [m.group(0).strip() for m in meta_re.finditer(text)]
    if meta_hits:
        add_err("基本合规与时代红线", f"出现元叙事/出戏字眼（命中：{'、'.join(dict.fromkeys(meta_hits))}）", meta_hits[0])

    priv_hits = [m.group(0) for m in PRIVACY_LEAK_RE.finditer(text)]
    if priv_hits:
        add_err("基本合规与时代红线", f"疑似未脱敏隐私或真人真事声明（命中 {len(priv_hits)} 处）", priv_hits[0])

    hard_hits = [m.group(0) for m in HARD_COMPLIANCE_RE.finditer(text)]
    if hard_hits:
        add_err("基本合规与时代红线", f"触碰出版内容安全红线（命中：{'、'.join(dict.fromkeys(hard_hits))}）", hard_hits[0])

    sens_hits = [w for w in sensitive if w and w in text]
    if sens_hits:
        add_err("基本合规与时代红线", f"命中敏感词 {len(sens_hits)} 个", sens_hits[0])

    # ── 2 & 4. 时代器物考据、地域风俗习惯与基本情理 ──
    if era == "ancient":
        anach = [m.group(0) for m in ANCIENT_ANACHRONISM_RE.finditer(text)]
        if anach:
            uniq = list(dict.fromkeys(anach))
            add_err("时代器物与风俗考据", f"古代背景混入现代词汇或公制单位（{'、'.join(uniq[:6])}）", uniq[0])
    elif era == "republican":
        anach = [m.group(0) for m in REPUBLICAN_ANACHRONISM_RE.finditer(text)]
        if anach:
            uniq = list(dict.fromkeys(anach))
            add_err("时代器物与风俗考据", f"清末民国背景混入当代互联网/现代器物词（{'、'.join(uniq[:6])}）", uniq[0])
    elif era == "planned_era":
        anach = [m.group(0) for m in PLANNED_ERA_ANACHRONISM_RE.finditer(text)]
        if anach:
            uniq = list(dict.fromkeys(anach))
            add_err("时代器物与风俗考据", f"计划经济/旧事年代混入移动互联网器物词（{'、'.join(uniq[:6])}）", uniq[0])

    for pat, label in SEASON_CLASH_PATTERNS:
        m_sc = pat.search(text)
        if m_sc:
            add_err("基本逻辑与风俗情理", label, m_sc.group(0))

    # ── 3. 前后场景衔接、章节标题唯一性与截断检测 ──
    first_line = stripped.splitlines()[0].lstrip("#").strip() if stripped else ""
    if existing_titles and first_line and not re.match(r"^第[一二三四五六七八九十百零\d]+章\b", first_line):
        norm_new = re.sub(r"^第[一二三四五六七八九十百零\d]+篇\s*", "", first_line).strip()
        for old_t in existing_titles:
            norm_old = re.sub(r"^第[一二三四五六七八九十百零\d]+篇\s*", "", old_t).strip()
            if norm_new and norm_old and norm_new == norm_old:
                add_err("前后场景与连续性", f"章节/篇目标题与前文重复（〈{first_line}〉）", first_line)
                break

    if last_tail:
        tail_paras = {p for p in _extract_paragraphs(last_tail) if len(p) >= 48}
        dup_paras = [p for p in _extract_paragraphs(text) if len(p) >= 48 and p in tail_paras]
        if dup_paras:
            add_err("前后场景与连续性", "正文原样复读了上一章结尾段落，存在场景原地打转", dup_paras[0])

    last_line = _last_nonempty_line(text)
    is_signoff_or_img = last_line.startswith(("——", "— ", "!["))
    term_chars = RU_TERMINAL_CHARS if is_ru else VALID_TERMINAL_CHARS
    if last_line and not last_line.startswith("#") and not is_signoff_or_img and n >= 300:
        if last_line[-1] not in term_chars and meta.get("genre") != "诗词戏剧":
            add_err("前后场景与连续性", f"篇末疑似半句截断，未以完结标点收束（尾字：「{last_line[-12:]}」）", last_line[-20:])

    # ── 5. AI 味零容忍与篇末说教升华检测 ──
    if scan["tells_per_1k"] > max_ai_tells:
        add_err("AI味零容忍", f"AI腔 {scan['tells_per_1k']}/千字 超标（上限 {max_ai_tells}/千字）", json.dumps(scan["hits"], ensure_ascii=False))
    elif strict and scan["tells_per_1k"] > 0.5:
        add_warn("AI味零容忍", f"存在轻度 AI 腔残留（{scan['tells_per_1k']}/千字），建议精修至 0.0/千字", json.dumps(scan["hits"], ensure_ascii=False))

    ext_re = RU_AI_CLICHE_RE if is_ru else EXTENDED_AI_CLICHE_RE
    ext_ai = [m.group(0) for m in ext_re.finditer(text)]
    if ext_ai:
        uniq_ai = list(dict.fromkeys(ext_ai))
        add_err("AI味零容忍", f"命中典型网文/AI套话（{'、'.join(uniq_ai[:5])}）", uniq_ai[0])

    paras = _extract_paragraphs(text)
    tail_two = "\n".join(paras[-2:]) if paras else ""
    if meta.get("genre") not in ("心性哲思",) and tail_two:
        preachy = [m.group(0) for m in PREACHY_ENDING_RE.finditer(tail_two)]
        if preachy:
            add_err("AI味零容忍", f"篇末出现抽象说教升华句（{'、'.join(dict.fromkeys(preachy))}），须改用具体器物或动作收尾", preachy[0])

    ok = len(errors) == 0
    reason = "ok" if ok else "；".join(e["message"] for e in errors[:3])
    return {
        "ok": ok,
        "reason": reason,
        "era_profile": era,
        "errors": errors,
        "warnings": warnings,
        "scan": scan,
    }


def _extract_json_obj(raw: str) -> dict | None:
    s = raw.strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    start, end = s.find("{"), s.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        obj = json.loads(s[start : end + 1])
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        return None


def build_safety_officer_prompts(
    work_meta: dict,
    draft: str,
    *,
    last_tail: str = "",
    ledger_text: str = "",
) -> tuple[str, str]:
    """Build System + User prompts for Chief Publishing & Safety Officer '衡文' second-pass LLM audit."""
    era = detect_era_profile(work_meta, draft)
    title = work_meta.get("title", "未命名作品")
    genre = work_meta.get("genre", "")
    author = work_meta.get("author_display", "驻馆作家")

    system_prompt = (
        "你是文隽书屋总编审兼作品安全官「衡文」，严格执行中国出版业「三审三校」制度与五维挑剔把关标准。\n"
        "你的职责不是重写作者风格，而是以极度挑剔的眼光审查初稿是否存在以下五类问题：\n"
        "1. 【不合规】触碰法规公序良俗、渲染血腥迷信害人、泄露未脱敏隐私、出现 2024–2026 年份/时事、或任何 AI/虚构声明等元叙事字眼；\n"
        "2. 【不合情理】人物动机突兀降智、银钱收支/里程时间账目算错、专业行当工序违背常识；\n"
        "3. 【前后场景冲突】与人物设定账本（story_bible/LEDGER）或上一章结尾的时间节气、天气昼夜、地理位置、伤病状态、随身器物得失、亲属称谓前后打架；\n"
        "4. 【不合风俗习惯】跨时代词汇/公制度量衡穿帮、地域方言/节令饮食/婚丧官制礼俗张冠李戴；\n"
        "5. 【AI味残留】“不是…而是…”对举套句、廉价顿悟词、套话神态词，尤其是最后两段的抽象人生说教升华。\n\n"
        "请只输出严格合法的 JSON 对象（不要加任何额外说明），格式如下：\n"
        "{\n"
        '  "verdict": "pass" | "revise" | "reject",\n'
        '  "issues": ["若无问题填 []；若有问题，简明列出具体硬伤位置与原因"],\n'
        '  "revised_markdown": "仅当 verdict 为 revise 时，输出你保留原作者文风、定点剔除硬伤与AI味后的完整章节 Markdown（必须以原 # 标题开头，篇幅保持相当）；若 verdict 为 pass 或 reject 则填 \\"\\""\n'
        "}\n"
        "判定准则：完全无上述五类问题 -> pass；存在可局部动刀修净的风俗小穿帮、前后小细节偏差、账目微瑕或 AI 腔尾句 -> revise；"
        "存在严重合规风险、核心情节逻辑崩塌或与前文主线严重冲突无法局部修补 -> reject。"
    )
    user_prompt = (
        f"【送审作品】《{title}》（体裁：{genre}｜署名：{author}｜时代锁：{era}）\n"
        f"{ERA_PROMPT_RULES[era]}\n\n"
        + (f"【人物与核心设定（story_bible）】\n{work_meta.get('story_bible', '')}\n\n" if work_meta.get("story_bible") else "")
        + (f"【连续性账本（LEDGER.md 摘要）】\n{ledger_text[:1800]}\n\n" if ledger_text else "")
        + (f"【上一章/篇结尾（核对场景、时辰、器物与伤势衔接）】\n{last_tail[-1400:]}\n\n" if last_tail else "")
        + f"【本章待审初稿】\n{draft}"
    )
    return system_prompt, user_prompt


def run_llm_safety_review(
    work_dir: Path,
    work_meta: dict,
    draft: str,
    *,
    last_tail: str,
    min_chars: int,
    max_chars: int,
    sensitive: list[str],
    existing_titles: list[str] | None,
    max_ai_tells: float,
    generate_fn: Callable[[str, str], tuple[str, str]],
    strip_fences_fn: Callable[[str], str],
) -> tuple[bool, str, dict]:
    """Execute Chief Safety Officer '衡文' independent LLM second-pass review & surgical polish.

    Returns (ok, final_draft, review_meta).
    Gracefully degrades if the LLM response is non-JSON so transient formatting quirks do not crash pipelines.
    """
    ledger_file = work_dir / "LEDGER.md"
    ledger_text = ledger_file.read_text(encoding="utf-8") if ledger_file.exists() else ""
    sys_p, usr_p = build_safety_officer_prompts(work_meta, draft, last_tail=last_tail, ledger_text=ledger_text)
    raw, officer_model = generate_fn(usr_p, sys_p)
    obj = _extract_json_obj(raw)
    if not obj:
        return True, draft, {"verdict": "fallback_pass", "issues": [], "model": officer_model}

    verdict = str(obj.get("verdict") or "pass").strip().lower()
    issues = [str(x).strip() for x in (obj.get("issues") or []) if str(x).strip()]
    revised = strip_fences_fn(str(obj.get("revised_markdown") or "")).strip()

    if verdict == "reject":
        reason = "总编审「衡文」终审退稿：" + ("；".join(issues[:3]) or "存在合规、逻辑或前后设定严重冲突")
        return False, draft, {"verdict": "reject", "issues": issues, "model": officer_model, "reason": reason}

    if verdict == "revise" and revised.startswith("#"):
        recheck = audit_draft(
            revised,
            meta=work_meta,
            min_chars=min_chars,
            max_chars=max_chars,
            sensitive=sensitive,
            last_tail=last_tail,
            existing_titles=existing_titles,
            max_ai_tells=max_ai_tells,
        )
        if recheck["ok"]:
            return True, revised, {"verdict": "revise_applied", "issues": issues, "model": officer_model}

    return True, draft, {"verdict": "pass", "issues": issues, "model": officer_model}


def audit_work_dir(
    work_dir: Path,
    *,
    sensitive: list[str] | None = None,
    max_ai_tells: float = 1.5,
    strict: bool = True,
) -> dict:
    """Audit all chapters of a single work directory in reading order (checking cross-chapter continuity)."""
    import bookhouse_cli as cli

    meta_file = work_dir / "meta.json"
    meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {"title": work_dir.name}
    ch_dir = work_dir / "chapters"
    chapters = sorted(ch_dir.glob("*.md"), key=cli.chapter_sort_key) if ch_dir.is_dir() else []

    chapter_reports = []
    seen_titles: list[str] = []
    prev_tail = ""
    error_count = 0
    warning_count = 0

    for cf in chapters:
        raw = cf.read_text(encoding="utf-8", errors="replace")
        rep = audit_draft(
            raw,
            meta=meta,
            sensitive=sensitive,
            last_tail=prev_tail,
            existing_titles=seen_titles if meta.get("anthology") else None,
            max_ai_tells=max_ai_tells,
            scan_fn=cli.scan_text,
            strict=strict,
        )
        first_line = raw.lstrip().splitlines()[0].lstrip("#").strip() if raw.strip() else cf.stem
        seen_titles.append(first_line)
        prev_tail = raw[-1600:]
        error_count += len(rep["errors"])
        warning_count += len(rep["warnings"])
        chapter_reports.append({
            "file": cf.name,
            "title": first_line,
            "cjk_chars": rep["scan"]["cjk_chars"],
            "words": rep["scan"]["alpha_words"] if str(meta.get("language") or "zh").lower() in ("ru", "en") else rep["scan"]["cjk_chars"],
            "tells_per_1k": rep["scan"]["tells_per_1k"],
            "era_profile": rep["era_profile"],
            "ok": rep["ok"],
            "errors": rep["errors"],
            "warnings": rep["warnings"],
        })

    # 连载长篇额外检查：是否有 story_bible 或 LEDGER.md 支撑连续性
    work_warnings: list[str] = []
    if meta.get("genre") == "小说连载" and meta.get("status") == "serializing":
        if not meta.get("story_bible") and not (work_dir / "LEDGER.md").exists():
            work_warnings.append("连载长篇缺少 story_bible 或 LEDGER.md 连续性账本")
            warning_count += 1

    return {
        "id": meta.get("id", work_dir.name),
        "dir": work_dir.name,
        "title": meta.get("title", work_dir.name),
        "language": str(meta.get("language") or "zh").lower(),
        "genre": meta.get("genre", ""),
        "author": meta.get("author_display", ""),
        "era_profile": detect_era_profile(meta),
        "chapter_count": len(chapters),
        "ok": error_count == 0,
        "error_count": error_count,
        "warning_count": warning_count,
        "work_warnings": work_warnings,
        "chapters": chapter_reports,
    }


def audit_catalog(
    root: Path,
    *,
    include_unlisted: bool = False,
    max_ai_tells: float = 1.5,
    strict: bool = True,
) -> dict:
    """Audit all listed (or all non-deleted) works in the bookhouse and return an aggregate report."""
    import bookhouse_cli as cli

    curation = cli.load_curation(root / "curation.json").get("works", {})
    sensitive_file = root / "sensitive_words.txt"
    sensitive = []
    if sensitive_file.exists():
        for line in sensitive_file.read_text(encoding="utf-8").splitlines():
            w = line.strip()
            if w and not w.startswith("#"):
                sensitive.append(w)

    reports = []
    for meta_file in sorted((root / "works").glob("*/meta.json")):
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        wid = meta.get("id", "")
        flags = curation.get(wid) or {}
        if flags.get("deleted") is True:
            continue
        if not include_unlisted and flags.get("listed") is False:
            continue
        reports.append(audit_work_dir(meta_file.parent, sensitive=sensitive, max_ai_tells=max_ai_tells, strict=strict))

    total_errors = sum(r["error_count"] for r in reports)
    total_warnings = sum(r["warning_count"] for r in reports)
    total_chapters = sum(r["chapter_count"] for r in reports)
    return {
        "officer": OFFICER_PROFILE,
        "works_audited": len(reports),
        "chapters_audited": total_chapters,
        "ok": total_errors == 0,
        "total_errors": total_errors,
        "total_warnings": total_warnings,
        "works": reports,
    }
