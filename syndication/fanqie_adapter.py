#!/usr/bin/env python3
"""Intelligent adaptation engine for Fanqie Novel Writer Workspace.

Capabilities:
1. Track & word-count router (Lv.0/1 full-book signing 150k/300k threshold vs Lv.2+ serialized debut);
2. Semantic cliffhanger chapter splitter (splits 3,800–5,200 CJK literary chapters into 2,000–2,450 CJK
   Fanqie gold chapters at high-tension dramatic paragraph boundaries without breaking quotes);
3. CTR packaging generator (3 A/B test book titles, 300-char hook synopsis, tags, character cards);
4. 600x800 vertical cover generator (both titled cover and pure art background via Pillow).
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bookhouse_cli as cli  # noqa: E402
from syndication import fanqie_guard as fg  # noqa: E402
from syndication import vault_manager as vm  # noqa: E402

TRACK_PROFILES: dict[str, dict[str, Any]] = {
    "都市言情": {
        "channel": "女频",
        "category": "现代言情",
        "sub_category": "职场婚恋",
        "lv0_min_cjk": 150_000,
        "lv0_safe_cjk": 155_000,
        "eligible_webnovel": True,
        "tags": ["现代言情", "职场婚恋", "双向奔赴", "熟龄男女", "建筑投行", "强强联手"],
    },
    "历史权谋": {
        "channel": "男频",
        "category": "历史古代",
        "sub_category": "历史脑洞",
        "lv0_min_cjk": 300_000,
        "lv0_safe_cjk": 305_000,
        "eligible_webnovel": True,
        "tags": ["历史脑洞", "明朝", "权谋阳谋", "智商在线", "草蛇灰线", "朝堂商战"],
    },
    "民俗悬疑": {
        "channel": "男频",
        "category": "悬疑脑洞",
        "sub_category": "规则怪谈",
        "lv0_min_cjk": 300_000,
        "lv0_safe_cjk": 305_000,
        "eligible_webnovel": True,
        "tags": ["悬疑脑洞", "规则怪谈", "中式民俗", "推理破局", "无系统", "古镇迷案"],
    },
    "现实主义": {
        "channel": "男频/出版",
        "category": "都市日常",
        "sub_category": "年代世情",
        "lv0_min_cjk": 200_000,
        "lv0_safe_cjk": 210_000,
        "eligible_webnovel": True,
        "tags": ["都市生活", "现实世情", "小人物逆袭", "人间烟火"],
    },
}

CURATED_CTR_PRESETS: dict[str, dict[str, Any]] = {
    "W-016": {
        "title_candidates": [
            "暮色过江",
            "七十二小时清场令：周总算漏了心动",
            "栖梧里十七号：与投行宿敌并肩破局",
        ],
        "golden_synopsis": (
            "【古建修缮女主 × 投行并购男主｜双强职场博弈 + 成年人克制拉扯 + 跨年偷梁旧案】\n"
            "立冬雨夜，盛宏铁链锁门，14.6万测绘尾款冻结，工作室账上只剩最后68400元。\n"
            "新接盘的投行执行董事周叙白撑黑伞站在天井，给沈知微开出72小时清场死线：周四上午十点，拿不出老洋房不可拆的技术铁证与8.5%收益率模型，立刻退场。\n"
            "深夜比对外公1998年蓝晒底图，沈知微发现二楼壁炉夹墙凭空消失了38公分——停电夹墙内被圆锯截断的金丝楠木副梁，竟牵出五年前3200万坏账与两位恩师的清白。\n"
            "她以为他是冷血逐利的资本推手，却不知两年前唯一顶住压力、匿名否决贷款保住她职业底线的人，正是周叙白。"
        ),
        "characters": [
            {"name": "沈知微", "role": "女主角", "age": "29", "tags": "清冷利落·古建修缮建筑师", "quote": "泛水坡度千分之二十，焊缝探伤合格，周总，账算清了，以后风雪天记得留灯。"},
            {"name": "周叙白", "role": "男主角", "age": "32", "tags": "克制冷峻·投行并购执行董事", "quote": "一年前只给你留了七十二小时，现在想向沈建筑师续签一份不设期限的驻场约。"},
            {"name": "唐棠", "role": "女配角", "age": "28", "tags": "爽利义气·旧物咖啡店主理人", "quote": "谈恋爱可以慢半拍，合同尾款一分不能少。"},
            {"name": "林嘉树", "role": "男配角", "age": "25", "tags": "耿直热血·青年结构测绘师", "quote": "师父指哪我测哪，砖窑底单我连夜跑回来！"},
        ],
    },
    "W-018": {
        "title_candidates": [
            "毫厘江山",
            "大明灰档房：从半寸水尺算翻朝堂",
            "架阁库小吏的毫厘阳谋",
        ],
        "golden_synopsis": (
            "【大明隆庆万历变局 × 边角料灰账推理 × 顶级金融朝堂阳谋】\n"
            "官面奏销册全是做平的假账，但没人会给废纸堆里的边角料造假。\n"
            "隆庆六年夏，户部架阁库丙字灰档房九品试司吏沈砚之，从宫烛多耗的十二斤白蜡、通州脚夫草鞋损耗单与两淮盐灶补锅生铁片里，算出了京通仓七十八万石空心粮与三十二万道幽灵盐引！\n"
            "不靠严刑逼供（一查必纵火烧仓），他签发大明第一批「实米认购仓钞」、铸「火漆免剪公估银饼」、办一文钱市井活字小报《京华毫厘录》，用算学阳谋逼得满城勋贵盐商连夜抢买真米白银自己填平亏空！"
        ),
        "characters": [
            {"name": "沈砚之", "role": "男主角", "age": "24", "tags": "温吞腹黑·灰档房算学奇才", "quote": "鹤山先生算的是官轿稳不稳，晚辈算的是抬轿人的腿断没断。"},
            {"name": "苏枕月", "role": "女主角", "age": "23", "tags": "聪慧飒爽·听潮舫与平准寮掌盘人", "quote": "银色真假瞒不过指腹，人心冷暖算得进平码。"},
            {"name": "赵铁衣", "role": "男配角", "age": "47", "tags": "重诺如山·无刃铁尺前锦衣百户", "quote": "铁尺无刃，专量不平账。"},
            {"name": "韩似道", "role": "男配角", "age": "39", "tags": "官场太极·护犊四川司郎中", "quote": "洪武二十六年祖制，调档须逐页数清虫眼数目！"},
        ],
    },
    "W-017": {
        "title_candidates": [
            "栖云镇守夜规条",
            "古镇淹没前四十九天：我的守夜规条全是反的",
            "百工祠守夜须知：数出第七张傩面别回被窝",
        ],
        "golden_synopsis": (
            "【中式民俗 × 矛盾规则推理 × 四十九天淹镇倒计时｜零系统无血腥高智商破局】\n"
            "下游水库将在49天后下闸淹没千年古镇栖云镇。省博古籍修复员陆知行为寻失踪恩师入驻镇水百工祠，接班当夜却发现两份逐条相反的守夜规条：\n"
            "墙上崭新塑封的《夜间值班守则》写：东厢供着七尊目连戏傩面，少一尊立刻锁门回屋睡觉；\n"
            "恩师遗留方志夹页的朱砂《守夜旧规》却警告：祠里只供六尊面具，若数出第七张白脸书生，千万别锁门，更别回自己的被窝——它替你进门房了！"
        ),
        "characters": [
            {"name": "陆知行", "role": "男主角", "age": "27", "tags": "沉静理性·省博古籍修复师", "quote": "把规则当古籍伪书来校勘，生漆与墨迹不会撒谎。"},
            {"name": "沈青禾", "role": "女主角", "age": "25", "tags": "干脆飒爽·驻镇女医兼法医协理", "quote": "哪有什么撞邪，是洋金花混了樟脑烟，氨水棉球醒醒神！"},
            {"name": "陈半斤", "role": "男配角", "age": "54", "tags": "油滑知义·胡椒猪肚面与扎纸掌柜", "quote": "多一事不如少半斤阳寿，先喝完这碗滚水胡椒汤再说老规矩。"},
        ],
    },
}

CLIFFHANGER_SIGNAL_RE = re.compile(
    r"(?:[？！][”’]?$|——$|……$"
    r"|忽然|猛地|骤然|不料|偏偏|恰在此时|就在这时|话音未落|定睛|低头一看|抬眼"
    r"|响起|敲响|推开|攥住|露出来|裂开|停在|顿住|震了一下|电话|铃声|脚步声)"
)

ANCHOR_NOUN_RE = re.compile(
    r"([\u4e00-\u9fff]{2,4}(?:折尺|夹墙|水单|蓝图|红联|露台|阳春面|木匣|指环|算盘|银饼|盐引|仓钞|小报|铜壶|牡蛎|铁尺|傩面|更锣|灯笼|船票|神像|竹排|红绳|米仓|账本|借书卡|寄存柜|千斤顶|鲁班尺|茶席|急诊灯|新约|江声|铅笔))"
)


def _load_work_source(work_id_or_slug: str, *, root: Path = ROOT, vault_root: Path | None = None) -> tuple[Path, dict[str, Any], list[Path]]:
    """Load work metadata and full chapter list, preferring ``vault/works`` when it has more chapters."""
    root = Path(root)
    wdir = vm.resolve_work_dir(work_id_or_slug, root=root)
    vault_base = Path(vault_root) if vault_root else (root / "vault" / "works")
    vdir = vault_base / wdir.name

    pub_chs = sorted((wdir / "chapters").glob("*.md"), key=cli.chapter_sort_key) if (wdir / "chapters").is_dir() else []
    v_chs = sorted((vdir / "chapters").glob("*.md"), key=cli.chapter_sort_key) if (vdir / "chapters").is_dir() else []

    use_dir = vdir if len(v_chs) > len(pub_chs) else wdir
    chs = v_chs if len(v_chs) > len(pub_chs) else pub_chs
    meta = json.loads((use_dir / "meta.json").read_text(encoding="utf-8"))
    return use_dir, meta, chs


def diagnose_work_for_fanqie(
    work_id_or_slug: str,
    *,
    author_level: str = "lv0",
    target_chapter_chars: int = 2150,
    root: Path = ROOT,
    vault_root: Path | None = None,
) -> dict[str, Any]:
    """Evaluate a work's readiness, target channel, signing mode, and word-count gap for Fanqie Novel."""
    src_dir, meta, ch_files = _load_work_source(work_id_or_slug, root=root, vault_root=vault_root)
    genre = str(meta.get("genre") or "")
    collection = str(meta.get("collection") or "")
    status = str(meta.get("status") or "")

    total_cjk = 0
    for cf in ch_files:
        _, plain = fg.strip_markdown_to_fanqie_text(cf.read_text(encoding="utf-8", errors="replace"))
        total_cjk += cli.count_cjk(plain)

    if genre != "小说连载" or collection not in TRACK_PROFILES:
        return {
            "work_id": meta.get("id", ""),
            "title": meta.get("title", ""),
            "source_dir": str(src_dir),
            "eligible_webnovel": False,
            "recommended_mode": "skip_or_ebook",
            "reason": f"体裁「{genre}·{collection}」非网文长篇连载赛道，建议保留为书屋独占或走出版电子书通道，勿投番茄网文签约以免浪费评估机会。",
            "source_chapters": len(ch_files),
            "total_cjk": total_cjk,
            "gap_to_lv0_min": 0,
            "gap_to_lv0_safe": 0,
        }

    prof = TRACK_PROFILES[collection]
    lvl = author_level.strip().lower()
    is_newbie = lvl in ("lv0", "lv1", "new")
    lv0_min = int(prof["lv0_min_cjk"])
    lv0_safe = int(prof["lv0_safe_cjk"])
    gap_min = max(0, lv0_min - total_cjk)
    gap_safe = max(0, lv0_safe - total_cjk)
    est_split_chapters = max(1, round(total_cjk / max(1500, target_chapter_chars)))

    if is_newbie:
        rec_mode = "completion_sign" if gap_min == 0 else "expand_bonus_then_completion_sign"
    else:
        rec_mode = "serialized_schedule"

    return {
        "work_id": meta.get("id", ""),
        "title": meta.get("title", ""),
        "status": status,
        "source_dir": str(src_dir),
        "eligible_webnovel": True,
        "channel": prof["channel"],
        "category": prof["category"],
        "sub_category": prof["sub_category"],
        "author_level": lvl,
        "recommended_mode": rec_mode,
        "source_chapters": len(ch_files),
        "total_cjk": total_cjk,
        "lv0_min_cjk": lv0_min,
        "lv0_safe_cjk": lv0_safe,
        "gap_to_lv0_min": gap_min,
        "gap_to_lv0_safe": gap_safe,
        "estimated_fanqie_chapters": est_split_chapters,
    }


def _strip_chapter_prefix(raw_title: str) -> str:
    """Extract clean descriptive subtitle from headings like ``第三十六章 暮色过江`` or ``番外一：...``."""
    s = re.sub(r"^#+\s*", "", (raw_title or "").strip())
    s = re.sub(r"^第[一二三四五六七八九十百零\d]+[章节篇回]\s*", "", s).strip()
    s = re.sub(r"^番外[一二三四五六七八九十\d]*[：:·\s]+", "番外·", s).strip()
    return s or "暗流初动"


def _derive_part_subtitle(base_core: str, part_idx: int, total_parts: int, part_text: str, used_subtitles: set[str]) -> str:
    """Derive a punchy, authentic Fanqie chapter subtitle for each split segment without mechanical (1)/(2)."""
    if total_parts == 1 and base_core not in used_subtitles:
        used_subtitles.add(base_core)
        return base_core

    if part_idx == 0 and base_core not in used_subtitles:
        used_subtitles.add(base_core)
        return base_core

    # Look for a concrete object/scene phrase or crisp dramatic short clause near the climax of part_text
    paras = [p.strip() for p in part_text.split("\n\n") if p.strip()]
    search_pool = "\n".join(paras[-4:] + paras[:2])
    candidates: list[str] = []

    for m in ANCHOR_NOUN_RE.finditer(search_pool):
        phrase = m.group(1).strip("，。！？、“”‘’：；— ")
        if 4 <= len(phrase) <= 10 and phrase != base_core and phrase not in used_subtitles:
            candidates.append(phrase)

    # Extract crisp non-dialogue clauses of 5–9 CJK chars from closing paragraphs
    for p in reversed(paras[-5:]):
        if "“" in p or "”" in p:
            continue
        for cl in reversed(re.split(r"[，。！？；：——]+", p)):
            cl_clean = re.sub(r"^[却又便就只但而并也还更]+", "", cl.strip())
            if 5 <= cli.count_cjk(cl_clean) <= 9 and re.fullmatch(r"[\u4e00-\u9fff]+", cl_clean):
                if cl_clean != base_core and cl_clean not in used_subtitles:
                    candidates.append(cl_clean)

    for cand in candidates:
        used_subtitles.add(cand)
        return cand

    fallback = f"{base_core}·余响" if part_idx == 1 else f"{base_core}·破局"
    if fallback in used_subtitles:
        fallback = f"{base_core}（{'下' if part_idx == total_parts - 1 else '中'}）"
    used_subtitles.add(fallback)
    return fallback


def split_chapter_smart(
    orig_title: str,
    plain_body: str,
    *,
    target_chars: int = 2150,
    min_chars: int = 1650,
    max_chars: int = 2950,
    used_subtitles: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Split a long plain-text chapter into 2,000–2,450 CJK Fanqie segments at peak cliffhanger points."""
    if target_chars < 1200:
        raise ValueError("target_chars must be >= 1200")
    used = used_subtitles if used_subtitles is not None else set()
    normalized = fg.split_long_paragraphs_for_mobile(plain_body, max_para_cjk=400)
    paras = [p.strip() for p in normalized.split("\n\n") if p.strip()]
    para_lens = [cli.count_cjk(p) for p in paras]
    total_cjk = sum(para_lens)
    base_core = _strip_chapter_prefix(orig_title)

    if total_cjk <= max(max_chars, min_chars * 2 + 60) or len(paras) < 2:
        sub = _derive_part_subtitle(base_core, 0, 1, normalized, used)
        return [{"subtitle": sub, "body": normalized, "cjk_chars": total_cjk, "part_index": 1, "part_total": 1}]

    num_parts = max(2, round(total_cjk / target_chars))
    while num_parts > 1 and (total_cjk / num_parts) < (min_chars + 40):
        num_parts -= 1
    if num_parts <= 1:
        sub = _derive_part_subtitle(base_core, 0, 1, normalized, used)
        return [{"subtitle": sub, "body": normalized, "cjk_chars": total_cjk, "part_index": 1, "part_total": 1}]
    while (total_cjk / num_parts) > max_chars and (total_cjk / (num_parts + 1)) >= min_chars:
        num_parts += 1

    # Find optimal paragraph split indices one by one
    segments_paras: list[list[str]] = []
    start_idx = 0
    rem_cjk = total_cjk

    for part_no in range(num_parts - 1):
        parts_left = num_parts - part_no
        ideal_part_len = rem_cjk / parts_left
        best_end = -1
        best_score = -1e9
        acc = 0

        for i in range(start_idx, len(paras) - (parts_left - 1)):
            acc += para_lens[i]
            tail_rem = rem_cjk - acc
            min_tail_needed = (parts_left - 1) * min_chars
            if acc < min_chars:
                continue
            if tail_rem < min_tail_needed:
                if best_end != -1:
                    break
                continue
            if acc > max_chars * 1.05 and best_end != -1:
                break

            # Distance penalty from ideal_part_len (smooth quadratic)
            dist_penalty = abs(acc - ideal_part_len) / 120.0
            score = -dist_penalty

            p_cur = paras[i]
            p_next = paras[i + 1] if i + 1 < len(paras) else ""
            # Bonus for cliffhanger ending signals
            if CLIFFHANGER_SIGNAL_RE.search(p_cur[-45:]):
                score += 2.6
            if p_cur.endswith(("？”", "！”", "？", "！", "——")):
                score += 1.8
            # Bonus if next paragraph opens a new time/location beat
            if re.match(r"^(?:次日|第二天|半小时后|一刻钟后|凌晨|傍晚|入夜|到了|回到|推开|走廊|电梯|会议室)", p_next):
                score += 2.2
            # Penalty if splitting right between two short rapid-fire dialogue lines
            if p_cur.startswith("“") and p_next.startswith("“") and para_lens[i] < 45 and para_lens[i + 1] < 45:
                score -= 2.0
            # Never split if quotes are unbalanced or paragraph ends with a lead-in colon / non-terminal punctuation
            if p_cur.count("“") != p_cur.count("”"):
                score -= 50.0
            if p_cur.endswith(("：", ":", "，", ",", "、", "；", ";")) or p_cur[-1] not in fg.pg.VALID_TERMINAL_CHARS:
                score -= 80.0

            if score > best_score:
                best_score = score
                best_end = i

        if best_end == -1:
            # Fallback cumulative midpoint
            acc2 = 0
            best_end = start_idx
            for i in range(start_idx, len(paras) - (parts_left - 1)):
                acc2 += para_lens[i]
                best_end = i
                if acc2 >= ideal_part_len:
                    break

        seg = paras[start_idx : best_end + 1]
        segments_paras.append(seg)
        rem_cjk -= sum(para_lens[start_idx : best_end + 1])
        start_idx = best_end + 1

    segments_paras.append(paras[start_idx:])
    out_segments: list[dict[str, Any]] = []
    actual_total = len(segments_paras)
    for idx, seg_p in enumerate(segments_paras):
        seg_body = "\n\n".join(seg_p)
        sub = _derive_part_subtitle(base_core, idx, actual_total, seg_body, used)
        out_segments.append({
            "subtitle": sub,
            "body": seg_body,
            "cjk_chars": cli.count_cjk(seg_body),
            "part_index": idx + 1,
            "part_total": actual_total,
        })
    return out_segments


def _find_cjk_font(size: int) -> Any:
    """Load an installed Windows/Linux Chinese TrueType font for 600x800 cover rendering."""
    from PIL import ImageFont

    candidates = [
        r"C:\Windows\Fonts\stzhongs.ttf",
        r"C:\Windows\Fonts\simsun.ttc",
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    ]
    for fp in candidates:
        if os.path.exists(fp):
            try:
                return ImageFont.truetype(fp, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def build_fanqie_cover(
    src_cover: Path | None,
    dst_cover: Path,
    *,
    title: str,
    subtitle: str = "",
    author: str = "",
    dst_art_only: Path | None = None,
) -> dict[str, Any]:
    """Generate Fanqie-standard ``600x800`` vertical cover (both pure artwork and titled edition)."""
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

    W, H = 600, 800
    dst_cover = Path(dst_cover)
    dst_cover.parent.mkdir(parents=True, exist_ok=True)

    if src_cover and Path(src_cover).exists():
        with Image.open(src_cover) as raw_im:
            im = raw_im.convert("RGB")
            src_w, src_h = im.size
            target_ratio = W / H
            cur_ratio = src_w / max(1, src_h)
            if abs(cur_ratio - target_ratio) > 0.01:
                if cur_ratio > target_ratio:
                    new_w = int(src_h * target_ratio)
                    left = (src_w - new_w) // 2
                    im = im.crop((left, 0, left + new_w, src_h))
                else:
                    new_h = int(src_w / target_ratio)
                    top = (src_h - new_h) // 2
                    im = im.crop((0, top, src_w, top + new_h))
            base_art = im.resize((W, H), Image.Resampling.LANCZOS)
            base_art = base_art.filter(ImageFilter.UnsharpMask(radius=1.2, percent=115, threshold=3))
            base_art = ImageEnhance.Contrast(base_art).enhance(1.06)
    else:
        base_art = Image.new("RGB", (W, H), (38, 28, 24))
        draw_bg = ImageDraw.Draw(base_art)
        for y in range(H):
            r = int(34 + 28 * (y / H))
            g = int(26 + 22 * (y / H))
            b = int(28 + 30 * (y / H))
            draw_bg.line([(0, y), (W, y)], fill=(r, g, b))

    if dst_art_only:
        Path(dst_art_only).parent.mkdir(parents=True, exist_ok=True)
        base_art.save(dst_art_only, format="JPEG", quality=93, optimize=True)

    # Overlay subtle top/bottom dark vignette for high-contrast mobile thumbnail legibility
    titled = base_art.convert("RGBA")
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    for y in range(0, 360):
        alpha = int(155 * (1.0 - y / 360.0) ** 1.35)
        odraw.line([(0, y), (W, y)], fill=(18, 14, 12, alpha))
    for y in range(560, H):
        alpha = int(175 * ((y - 560) / (H - 560)) ** 1.2)
        odraw.line([(0, y), (W, y)], fill=(16, 12, 10, alpha))

    # Subtle literary double frame
    odraw.rectangle([22, 22, W - 23, H - 23], outline=(240, 224, 196, 115), width=2)
    titled = Image.alpha_composite(titled, overlay).convert("RGB")

    draw = ImageDraw.Draw(titled)
    clean_t = (title or "").strip("《》 ")
    font_kicker = _find_cjk_font(22)
    font_title = _find_cjk_font(76 if len(clean_t) <= 5 else (60 if len(clean_t) <= 7 else 46))
    font_sub = _find_cjk_font(23)
    font_author = _find_cjk_font(26)

    def _draw_centered(y_pos: int, txt: str, fnt: Any, fill: tuple[int, int, int], shadow: bool = True) -> None:
        if not txt:
            return
        bbox = draw.textbbox((0, 0), txt, font=fnt)
        tw = bbox[2] - bbox[0]
        x_pos = max(36, (W - tw) // 2)
        if shadow:
            draw.text((x_pos + 2, y_pos + 3), txt, font=fnt, fill=(10, 8, 8))
        draw.text((x_pos, y_pos), txt, font=fnt, fill=fill)

    _draw_centered(52, "文隽书屋 · 精品长篇", font_kicker, (232, 212, 178))
    _draw_centered(108, clean_t, font_title, (250, 243, 228))
    if subtitle:
        sub_short = subtitle[:20]
        _draw_centered(210, sub_short, font_sub, (228, 210, 182))
    if author:
        auth_clean = author.split("·")[0].strip()
        _draw_centered(712, f"{auth_clean} 著", font_author, (242, 230, 206))

    titled.save(dst_cover, format="JPEG", quality=93, optimize=True)
    return {
        "cover_path": str(dst_cover),
        "art_only_path": str(dst_art_only) if dst_art_only else "",
        "size": (W, H),
        "bytes": dst_cover.stat().st_size,
    }


def generate_ctr_package(meta: dict[str, Any], diag: dict[str, Any]) -> dict[str, Any]:
    """Build Fanqie CTR metadata (title A/B/C, 300-char hook synopsis, tags, character cards)."""
    wid = str(meta.get("id", ""))
    collection = str(meta.get("collection") or "")
    prof = TRACK_PROFILES.get(collection, {})
    preset = CURATED_CTR_PRESETS.get(wid)

    if preset:
        titles = list(preset["title_candidates"])
        synopsis = preset["golden_synopsis"]
        characters = list(preset["characters"])
    else:
        base_t = str(meta.get("title") or wid)
        sub_t = str(meta.get("cover_subtitle") or "")
        titles = [base_t, f"{base_t}：{sub_t[:10]}" if sub_t else f"{base_t}·破局"]
        synopsis = str(meta.get("summary") or "")
        characters = []

    return {
        "selected_title": titles[0],
        "title_candidates": titles,
        "channel": prof.get("channel", "男频"),
        "category": prof.get("category", "都市日常"),
        "sub_category": prof.get("sub_category", ""),
        "tags": list(prof.get("tags", [])),
        "golden_synopsis": synopsis,
        "characters": characters,
        "ai_declaration_note": "如实按照番茄作家工作台最新规则勾选辅助创作声明，并在账户协议设置中自主确认是否解除AI训练补充授权。",
    }


def adapt_work_to_fanqie(
    work_id_or_slug: str,
    *,
    out_dir: Path | None = None,
    author_level: str = "lv0",
    target_chars: int = 2150,
    min_chapter_chars: int = 1600,
    max_chapter_chars: int = 3200,
    root: Path = ROOT,
    vault_root: Path | None = None,
) -> dict[str, Any]:
    """Run full adaptation pipeline on a completed work and export its Fanqie submission package."""
    root = Path(root)
    src_dir, meta, ch_files = _load_work_source(work_id_or_slug, root=root, vault_root=vault_root)
    wid = str(meta.get("id", src_dir.name))
    diag = diagnose_work_for_fanqie(
        wid,
        author_level=author_level,
        target_chapter_chars=target_chars,
        root=root,
        vault_root=vault_root,
    )
    if not diag["eligible_webnovel"]:
        raise ValueError(diag["reason"])

    pkg_dir = Path(out_dir) if out_dir else (root / "vault" / "packages" / src_dir.name)
    ch_txt_dir = pkg_dir / "chapters_txt"
    if ch_txt_dir.exists():
        for old_txt in ch_txt_dir.glob("*.txt"):
            old_txt.unlink()
    ch_txt_dir.mkdir(parents=True, exist_ok=True)

    used_subtitles: set[str] = set()
    exported_chapters: list[dict[str, Any]] = []
    seq = 0
    total_cjk = 0

    for src_cf in ch_files:
        raw_md = src_cf.read_text(encoding="utf-8", errors="replace")
        orig_title, plain_body = fg.strip_markdown_to_fanqie_text(raw_md)
        segments = split_chapter_smart(
            orig_title or src_cf.stem,
            plain_body,
            target_chars=target_chars,
            min_chars=min_chapter_chars,
            max_chars=max_chapter_chars,
            used_subtitles=used_subtitles,
        )
        for seg in segments:
            seq += 1
            fq_title = f"第{seq}章 {seg['subtitle']}"
            fname = f"{seq:03d}.txt"
            (ch_txt_dir / fname).write_text(seg["body"] + "\n", encoding="utf-8")
            total_cjk += seg["cjk_chars"]
            exported_chapters.append({
                "seq": seq,
                "fanqie_title": fq_title,
                "subtitle": seg["subtitle"],
                "file": fname,
                "cjk_chars": seg["cjk_chars"],
                "source_file": src_cf.name,
                "source_title": orig_title,
                "part_index": seg["part_index"],
                "part_total": seg["part_total"],
            })

    cover_rel = str(meta.get("cover_image") or "")
    src_cover = (root / "public" / cover_rel) if cover_rel else None
    if src_cover and not src_cover.exists():
        alt_cover = root / "dist" / cover_rel
        src_cover = alt_cover if alt_cover.exists() else None

    cover_info = build_fanqie_cover(
        src_cover,
        pkg_dir / "cover_600x800.jpg",
        title=str(meta.get("cover_short_title") or meta.get("title") or wid),
        subtitle=str(meta.get("cover_subtitle") or ""),
        author=str(meta.get("author_display") or ""),
        dst_art_only=pkg_dir / "cover_600x800_art.jpg",
    )

    ctr = generate_ctr_package(meta, diag)
    target_min_book_cjk = diag["lv0_min_cjk"] if author_level.lower() in ("lv0", "lv1", "new") else 20_000

    manifest = {
        "work_id": wid,
        "slug": meta.get("slug", ""),
        "source_title": meta.get("title", ""),
        "author_display": meta.get("author_display", ""),
        "adapted_at": cli.now_str(),
        "author_level": author_level,
        "recommended_mode": diag["recommended_mode"],
        "target_min_book_cjk": target_min_book_cjk,
        "min_chapter_chars": min_chapter_chars,
        "max_chapter_chars": max_chapter_chars,
        "source_chapter_count": len(ch_files),
        "fanqie_chapter_count": len(exported_chapters),
        "total_cjk_chars": total_cjk,
        "avg_chapter_cjk": round(total_cjk / max(1, len(exported_chapters))),
        "cover_file": "cover_600x800.jpg",
        "cover_art_only_file": "cover_600x800_art.jpg",
        "cover_bytes": cover_info["bytes"],
        **ctr,
        "source_meta": {
            "id": wid,
            "title": meta.get("title", ""),
            "genre": meta.get("genre", "小说连载"),
            "collection": meta.get("collection", ""),
            "master_id": meta.get("master_id", ""),
            "story_bible": meta.get("story_bible", ""),
        },
        "chapters": exported_chapters,
    }
    (pkg_dir / "fanqie_package.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    # Also write a human-friendly submission cheat-sheet for the 1-minute book creation step
    card_lines = [
        f"# 《{manifest['selected_title']}》番茄作家工作台建书与投放速查卡",
        "",
        f"- **源作品**：`{wid}` 《{meta.get('title', '')}》（署名：{meta.get('author_display', '')}）",
        f"- **全书纯汉字**：**{total_cjk:,} 字**（源 {len(ch_files)} 章 → 智能卡点拆分为 **{len(exported_chapters)} 章**，均章 **{manifest['avg_chapter_cjk']:,} 字**）",
        f"- **目标频道与分类**：`{ctr['channel']} · {ctr['category']} · {ctr['sub_category']}`",
        f"- **推荐投放模式**：`{diag['recommended_mode']}`（账号等级：`{author_level}`）",
        f"- **600×800 竖版封面**：`cover_600x800.jpg`（含书名排版）/ `cover_600x800_art.jpg`（纯底图，可用番茄后台模板套字）",
        "",
        "## 一、 备选测试书名（支持首秀前后台改名测点击率）",
        *[f"{i}. **《{t}》**" for i, t in enumerate(ctr["title_candidates"], start=1)],
        "",
        "## 二、 黄金三行简介（直接复制填入作品简介）",
        "```text",
        ctr["golden_synopsis"],
        "```",
        "",
        "## 三、 标签与角色卡",
        f"- **标签**：{' / '.join(ctr['tags'])}",
        *[
            f"- **{c['role']} · {c['name']}（{c['age']}岁）**：{c['tags']}｜台词：「{c['quote']}」"
            for c in ctr["characters"]
        ],
        "",
        "## 四、 前 15 章拆分预览",
        "| 番茄章序 | 番茄章节名 | 字数(纯汉字) | 对应原书章节 |",
        "| :---: | :--- | :---: | :--- |",
        *[
            f"| {c['seq']:03d} | {c['fanqie_title']} | {c['cjk_chars']:,} | {c['source_file']} ({c['part_index']}/{c['part_total']}) |"
            for c in exported_chapters[:15]
        ],
    ]
    (pkg_dir / "FANQIE_SUBMISSION_CARD.md").write_text("\n".join(card_lines) + "\n", encoding="utf-8")

    audit_rep = fg.audit_fanqie_package(pkg_dir)
    return {
        "package_dir": str(pkg_dir),
        "manifest": manifest,
        "audit": audit_rep,
    }
