#!/usr/bin/env python3
"""Wenjun Bookhouse (文隽书屋) unified CLI & dual-evolution engine (standard library only).

Commands:
  init          Initialize the Wenjun Bookhouse workspace and 5 Master Guild brains
  status        Print masters, works, issues, and evolution weights
  scan          Scan a markdown manuscript for AI tells and concrete texture
  evolve        Aggregate reader feedback into masters' SHAME_LOG/maps and platform_weights.json
  build-static  Compile catalog + full texts into dist/index.html (self-contained) & dist/data.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MASTERS_DIR = ROOT / "masters"
WORKS_DIR = ROOT / "works"
ISSUES_DIR = ROOT / "issues"
PUBLIC_DIR = ROOT / "public"
DIST_DIR = ROOT / "dist"
FEEDBACK_FILE = ROOT / "feedback.json"
WEIGHTS_FILE = ROOT / "platform_weights.json"
CURATION_FILE = ROOT / "curation.json"
WRITE_LOG_FILE = ROOT / "cloud_write_log.json"
CRITIC_LOG_FILE = ROOT / "critic_review_log.json"
BADGES = ("", "新书", "推荐", "限时", "完结")
MAX_FEATURED = 3  # 首页主推最多 3 部


def load_curation(path: Path | None = None) -> dict:
    """Read the shelf curation file (书屋管理): featured work, display order, per-work flags.

    Missing or malformed file -> empty curation (every work listed, default order).
    """
    p = path or CURATION_FILE
    try:
        cur = json.loads(p.read_text(encoding="utf-8-sig"))  # 兼容记事本保存带 BOM 的文件
    except (OSError, ValueError):
        return {"featured": [], "order": [], "works": {}, "shelves": []}
    if not isinstance(cur, dict):
        return {"featured": [], "order": [], "works": {}, "shelves": []}
    feat = cur.get("featured")
    feat = [feat] if isinstance(feat, str) else (feat if isinstance(feat, list) else [])
    cur["featured"] = list(dict.fromkeys(x for x in feat if isinstance(x, str) and x))  # 旧版单个字符串也兼容
    cur["order"] = [x for x in cur.get("order") or [] if isinstance(x, str)]
    cur["works"] = cur.get("works") if isinstance(cur.get("works"), dict) else {}
    shelves = []
    for s in cur.get("shelves") or []:
        if isinstance(s, dict) and isinstance(s.get("name"), str) and s["name"].strip():
            cols = [c.strip() for c in s.get("collections") or [] if isinstance(c, str) and c.strip()]
            shelves.append({**s, "name": s["name"].strip(), "collections": cols})
    cur["shelves"] = shelves
    return cur


def apply_curation(works: list[dict], cur: dict) -> list[dict]:
    """Annotate works with listed / auto_write / badge / featured and sort by curated order.

    Works not named in cur["order"] keep their original order after the named ones.
    Featured works (首页主推) are the listed ones in cur["featured"], at most MAX_FEATURED, ranked
    by display order (w["featured_rank"] = 1..3). If none is valid, the first listed work becomes featured.
    """
    feat = cur.get("featured") or []
    feat = [feat] if isinstance(feat, str) else list(feat)
    rank = {wid: i for i, wid in enumerate(cur.get("order") or [])}
    flags = cur.get("works") or {}
    out = sorted(works, key=lambda w: (rank.get(w.get("id"), len(rank)), works.index(w)))
    for w in out:
        f = flags.get(w.get("id")) or {}
        # 书屋管理可把作品挪到其他书架分类 / 合集（只影响展示；续写体裁仍按 meta.json 原值）
        if isinstance(f.get("genre"), str) and f["genre"].strip():
            w["genre"] = f["genre"].strip()
        if isinstance(f.get("collection"), str):
            w["collection"] = f["collection"].strip()
        deleted = f.get("deleted") is True
        w["deleted"] = deleted
        w["listed"] = False if deleted else (f.get("listed", True) is not False)
        w["auto_write"] = False if deleted else (f.get("auto_write", True) is not False)
        badge = f.get("badge", "")
        w["badge"] = badge if badge in BADGES else ""
        w["featured"] = False
        w["featured_rank"] = 0
        syn = f.get("syndication")
        if isinstance(syn, dict) and syn.get("enabled") is True:
            preview_n = max(1, int(syn.get("preview_chapters") or 3))
            full_chs = list(w.get("chapters") or [])
            full_words = int(w.get("total_words") or sum(c.get("words", 0) for c in full_chs))
            platform = str(syn.get("platform") or "番茄小说").strip() or "番茄小说"
            ext_url = str(syn.get("external_url") or "").strip()
            w["syndication"] = {
                "enabled": True,
                "platform": platform,
                "preview_chapters": preview_n,
                "external_url": ext_url,
                "full_chapter_count": int(syn.get("full_chapter_count") or len(full_chs)),
                "full_total_words": int(syn.get("full_total_words") or full_words),
            }
            if len(full_chs) > preview_n:
                kept = [dict(c) for c in full_chs[:preview_n]]
                w["chapters"] = kept
                w["total_words"] = sum(int(c.get("words", 0)) for c in kept)
    listed = [w for w in out if w["listed"]]
    leads = [w for w in listed if w.get("id") in feat][:MAX_FEATURED]  # 主推顺序跟随陈列顺序
    if not leads and listed:
        leads = listed[:1]
    for rank_no, w in enumerate(leads, 1):
        w["featured"] = True
        w["featured_rank"] = rank_no
    return out

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
WORD_RE = re.compile(r"[A-Za-zА-Яа-яЁё0-9]+(?:[-'’][A-Za-zА-Яа-яЁё0-9]+)*")
RU_ANCHOR_RE = re.compile(
    r"(?:\b\d+\b|"
    r"(?:год[ау]?|лет|верст[аы]?|километр(?:ов|а)?|метр(?:ов|а)?|пуд(?:а|ов)?|десятин[аы]?|"
    r"рубл(?:ей|я|ь)|копеек|градус(?:ов|а)?|час(?:а|ов)?|минут[аы]?|"
    r"кетмен(?:ь|ём|я)|арык[ае]?|рейк[аеу]|шлюз[ае]?|юрт[аыу]|чапан[ае]?|пиал[ау]))",
    re.IGNORECASE,
)

TELLS_RE = {
    "preachy": r"(?:这一刻|此时此刻)[^。！？\n]{0,25}(?:终于明白|懂得了)|这(?:才是|就是)真正的(?:成长|生活|人生)|生活(?:就是|总是)这样",
    "ai_cliche": r"眸中闪过|眼中闪过一丝|嘴角勾起一抹|不由自主地|不禁感到|心中五味杂陈|心如刀绞|百感交集|仿佛置身于",
    "not_but": r"(?:不是|并非|不只是|不仅仅是)[^。！？\n]{1,28}(?:而是|更是)|，而非",
    "signpost": r"值得注意的是|需要指出的是|总而言之|综上所述|换句话说",
    "inflated": r"赋能|闭环|抓手|底层逻辑|范式转移|全景|深度洞察|重塑|里程碑式|彰显|见证了",
}

ANCHOR_RE = re.compile(
    r"(?:\d+(?:\.\d+)?\s*(?:块|元|角|分|斤|两|公里|米|平米|小时|分钟|点|岁|年|月|日|号|楼|路))"
    r"|(?:一[碗杯根支张袋盒瓶件双把口阵股])"
)

MASTERS_SPEC = {
    "luyao-fiction": {
        "pen_name": "石耕",
        "name": "石耕（路遥派 · 现实主义小说）",
        "genre": "小说",
        "tagline": "大时代与小人物的命运咬合，在物质与劳动肌理中守住尊严",
        "craft": "开篇 800 字必见人物困境与具体物象；单章五拍强节奏；严格维护四账本；严禁说教升华。",
    },
    "history-chronicle": {
        "pen_name": "兰台旧吏",
        "name": "兰台旧吏（微观史 · 历史叙事）",
        "genre": "历史",
        "tagline": "从一只陶罐、一份账册或一条驿道，看见大历史的真实转身",
        "craft": "微观切口进入宏观变局；时间、官制、器物与数字必须有史料依据；绝不虚构戏说。",
    },
    "philosophy-prose": {
        "pen_name": "负暄",
        "name": "负暄（哲思与生命散文）",
        "genre": "散文",
        "tagline": "不端哲学架子，从日常疼痛、老物件与四季光影里向内发问",
        "craft": "具体器物起兴；克制留白；允许悬而未决的诚实思考；严禁心灵鸡汤与空洞排比。",
    },
    "sociology-field": {
        "pen_name": "问津人",
        "name": "问津人（社会学田野观察）",
        "genre": "社会学",
        "tagline": "把田野搬进书页，用普通人的账本与处境照亮 2026 年的真实结构",
        "craft": "一手田野切片 + 真实收支/制度约束；用白话讲透结构性困境；严禁居高临下批判。",
    },
    "poetry-drama": {
        "pen_name": "弦外生",
        "name": "弦外生（诗词与戏剧）",
        "genre": "诗词戏剧",
        "tagline": "诗以极简意象刺穿日常，剧以潜台词与行动碰撞撕开人性",
        "craft": "诗词注重声韵与意象留白；戏剧全靠动作提示与高张力对白推进，零旁白解说。",
    },
    "digest-editor": {
        "pen_name": "市声斋主",
        "name": "市声斋主（文摘杂志 · 《街角》主编）",
        "genre": "文摘杂志",
        "tagline": "不碰宏大，不喊口号，只从日子里提炼一点光；负责选题、选材、编排、改写与原创短章",
        "craft": "一篇只讲一件小事；三句内有人有事有物；至少一个硬细节；人物自己说话；结尾落在动作或家常话上，不升华；不碰政治口号，不搬运他刊，不把故事说成真人真事。",
    },
    "mind-philosophy": {
        "pen_name": "知止",
        "name": "知止（心性哲思 · 哲学讲席）",
        "genre": "心性哲思",
        "tagline": "脱下讲台长衫，在深夜灯下把两千五百年的哲思拆成照见自己的白话",
        "craft": "原典偈句破题；现代切肤处境切入；大白话剥开哲学概念外壳；诚实剖白自身卡点；章末附一句原典寄语收束；严禁居高临下说教与廉价鸡汤。",
    },
    "social-practice": {
        "pen_name": "履尘",
        "name": "履尘（社会观察与实践纪实）",
        "genre": "社会观察",
        "tagline": "去别人的屋檐下同吃同劳三十天，用五种尺度解剖同一颗星球上人为什么这样活",
        "craft": "躬身入局同劳同食；统一六层骨架（土地→历史→社会→三代人→信仰→人）；靠跨国与跨阶层对照说话；算清每一户的真实收支与生存契约；平视克制，绝不猎奇俯视与说教升华。",
    },
    "romantic-fiction": {
        "pen_name": "晚舟",
        "name": "晚舟（浪漫主义 · 诗意短篇小说）",
        "genre": "短篇小说",
        "tagline": "在算计精密的尘世冻土上，替那些不合时宜的深情、奇遇与微光留一叶春水渡船",
        "craft": "融汇中外二十篇经典浪漫主义短篇名作基因；以节令风物与气味通感入画；把纯粹理想与深情埋入粗粝尘埃（尘埃筛金法）；通篇写情不着爱字（克制留白法）；借大雾春雪奇遇与核心信物完成时光回响；结尾停在风物与器物动作上，零甜腻辞藻、零说教升华。",
    },
    "oldtimes-fiction": {
        "pen_name": "怀砚",
        "name": "怀砚（往事旧闻 · 时代折痕短篇小说）",
        "genre": "短篇小说",
        "tagline": "不涂柔光怀旧滤镜，只从老行当的真规矩、旧账册的硬折痕与茶酒闲谈里，打捞大时代碾过小人物的真实印记",
        "craft": "融汇鲁迅、汪曾祺、白先勇、林海音、冯骥才、茨威格等二十篇中外追忆旧事短篇名作基因；先撒风俗与老行当真规矩大网，后收人物宿命冷扣；以茶馆酒肆或孩童限知视角照见今昔隔膜；核心旧物物理折痕咬合命运；平实白话切合实际，结尾落于实景器物，零煽情、零说教升华。",
    },
    "urban-romance": {
        "pen_name": "阑珊",
        "name": "阑珊（都市言情 · 熟龄世情长篇）",
        "genre": "小说连载",
        "tagline": "在玻璃幕墙与老弄堂灯火之间，写两个有账单、有盔甲也有脊梁的成年人如何寸寸破防、平视同渡",
        "craft": "融汇古今中外十部经典言情与都市长篇名作基因；傲慢与偏见双螺旋错位开局；硬核行业战场咬合情感推拉；算清都市生计账单与阶层重力；善用密闭差旅共困与饭局不响留白；埋设旧案暗线钩子；严禁工业糖精、霸总降智与AI套话。",
    },
    "folklore-mystery": {
        "pen_name": "青灯客",
        "name": "青灯客（中式民俗 · 规则轻悬疑）",
        "genre": "小说连载",
        "tagline": "一纸老规条藏着阴阳裂缝，半盏青油灯照破人心鬼蜮——惊而不秽，诡而有理，于民俗禁忌深处守住人间契约与微光",
        "craft": "融汇《动物园规则怪谈》《聊斋志异》《阅微草堂笔记》《河神》《七根凶简》《古董局中局》《十日终焉》等十二部代表作技艺；以日常公文与老铺规条植入矛盾规则博弈；七分民俗悬疑推理配三分市井热食烟火；靠器物墨迹与医学考据实现民俗与现实双解；严守五账本与49天倒计时，章末留具象悬念钩子，零血腥重口、零说教升华。",
    },
    "historical-intrigue": {
        "pen_name": "弈微",
        "name": "弈微（历史权谋 · 微观脑洞长篇）",
        "genre": "小说连载",
        "tagline": "执算珠入史隙，于毫厘见江山；以最冷的边角灰账拆解庙堂阳谋，以最热的市井烟火护住账册下的活人",
        "craft": "融汇《大明王朝1566》《长安的荔枝》《显微镜下的大明》《胡雪岩全传》《雍正王朝》《张居正》《万历十五年》《琅琊榜》《红拂夜奔》《赘婿》《家园》《狼厅》十二部历史权谋与脑洞名作基因；从真实制度缝隙大开历史脑洞（灰档边角料推演朝局、仓钞飞票阳谋对冲、市井牌价小报破天变舆情）；庙堂冷隽留白、算学紧凑推演、衙门冷面幽默、市井茶酒醇厚四调多元切换；严守五账本与零AI腔铁律。",
    },
    "crime-detective": {
        "pen_name": "烛照",
        "name": "烛照（刑侦罪案 · 司法悬疑长篇）",
        "genre": "小说连载",
        "tagline": "口供会顺风改口，报纸会看钱说话，唯独骨殖创口与卷宗墨痕永远诚实——以最冷的物证铁链钉死罪恶，替无名枯骨讨回真名",
        "craft": "融汇宋慈《洗冤集录》、阿加莎《罗杰疑案》、钱德勒《漫长的告别》、松本清张《砂器》、麦克班恩《第八十七分局》、陀思妥耶夫斯基《罪与罚》、卡波特《冷血》、图罗《无罪的罪人》、紫金陈《长夜难明》与埃科《玫瑰的名字》十部古今中外刑侦罪案经典；坚持现场物证第一性、检警司法程序硬咬合、脚板摸排连接时代病灶、审讯攻心与法庭质证双高潮；冷硬白描配市井早茶烟火，严守五账本与零AI腔铁律。",
    },
    "stage-playwright": {
        "pen_name": "幕白",
        "name": "幕白（戏剧剧本 · 多幕话剧与影视剧作）",
        "genre": "戏剧剧本",
        "tagline": "大幕未启皆是暗涌，追光落处只留真言——不用旁白替人心做注，仅凭三丈舞台的走位、器物与潜台词，剖开体面底下的滚烫灵魂",
        "craft": "融汇索福克勒斯《俄狄浦斯王》、莎士比亚《哈姆雷特》、王实甫《西厢记》、汤显祖《牡丹亭》、易卜生《玩偶之家》、契诃夫《海鸥》、曹禺《雷雨》、老舍《茶馆》、阿瑟·米勒《推销员之死》与阿伦·索金《社交网络》十部中外戏剧经典；严循七阶剧作工程（两难立桩→心理冰山→锁闭时钟→电荷翻转→三层潜台词→砌末流转→动作收光），舞台提示只写物理动作与声光调度，零旁白说教、零AI腔。",
    },
    "scifi-future": {
        "pen_name": "星槎",
        "name": "星槎（科幻未来 · 硬核AI与深空文明长篇）",
        "genre": "小说连载",
        "tagline": "算力会折旧，碳基会老去，唯有跨越热力学悬崖的契约与好奇心，能让两个素昧平生的文明在深空黑夜里同时亮起第一盏信号灯",
        "craft": "融汇刘慈欣《三体》、阿西莫夫《我，机器人》、莱姆《索拉里斯星》、特德·姜《软件体的生命周期》、班克斯《游戏玩家》、安迪·威尔《火星救援》、迪克《仿生人会梦见电子羊吗？》、赫伯特《沙丘》、克拉克《2001：太空漫游》与《博物志》星槎十部古今中外科幻经典；严守光速延迟、热力学散热与航天工程物理边界；以分布式低功耗AI演化、硅基生命拓扑延续与去人类中心主义外星文明构建逻辑缜密、通俗易读的长篇叙事；严守五账本与零AI腔铁律。",
    },
    "human-nature": {
        "pen_name": "照夜",
        "name": "照夜（人性洞察 · 世相长篇与短篇总集）",
        "genre": "小说连载",
        "tagline": "一盏灯照不亮整条长街，却足够照清同一张饭桌上极精、极善、极坏、极恶与极蠢的五张面孔——看透人情凉薄而不失悲悯，写尽世态荒诞仍守微光",
        "craft": "融汇巴尔扎克《高老头》、陀思妥耶夫斯基《卡拉马佐夫兄弟》、鲁迅《肥皂》、张爱玲《金锁记》、钱钟书《围城》、莫泊桑《羊脂球》、契诃夫《变色龙》、余华《活着》、毛姆《月亮与六便士》与芥川龙之介《罗生门》十部中外人性经典；写透极坏、极善、极精、极恶、极蠢五副面孔的真实生存算计与反差反转；人物无工具人、动机自洽、细节扎进柴米油盐账本，严守零AI腔与禁说教铁律。",
    },
    "biography": {
        "pen_name": "青史",
        "name": "青史（人物传记 · 帝王/政经/文化名士大传）",
        "genre": "人物传记",
        "tagline": "不改大史一字春秋，却在残诗、旧账与驿道灰尘的缝隙里，把一个活人的一生从头到脚写热",
        "craft": "融汇司马迁《史记》、班固《汉书》、梁启超《李鸿章传》、林语堂《苏东坡传》、朱东润《张居正大传》、黄仁宇《万历十五年》、茨威格《人类群星闪耀时》、罗曼·罗兰《贝多芬传》、普鲁塔克《希腊罗马名人传》与吴晗《朱元璋传》十部古今中外传记经典；专写古代帝王、政治人物、经济人物、文学家与特殊人物的一生；严守正史大框架与真实年表不可违背，于有限史料与诗文缝隙间以器物、账目、交通与心理逻辑做克制而鲜活的细节修补；严守零AI腔与禁说教铁律。",
    },
    "field-reportage": {
        "pen_name": "纪尘",
        "name": "纪尘（记录文学 · 现场采访/口述实录/深度非虚构）",
        "genre": "社会观察",
        "tagline": "先有现场，先有采访，先有核实，再谈文学性——它们不是被编出来的故事，而是从人间烟火与档案缝隙里记录出来的文学",
        "craft": "融汇阿列克谢耶维奇《切尔诺贝利的悲祷》、盖·特立斯《弗兰克·辛纳屈感冒了》、约翰·赫西《广岛》、奥威尔《向加泰罗尼亚致敬》、卡波特《冷血》、司马迁《史记》实录笔法、梁鸿《中国在梁庄》、何伟《江城》、张彤禾《打工女孩》与琼·狄迪恩纪实笔法十部经典；坚持时间地点可溯、人物口述带方言口癖与情绪停顿、多方交叉核实账目物证、克制白描绝不替受访者拔高抒情；严守零AI腔与禁说教铁律。",
    },
    "eurasian-epic": {
        "pen_name": "瀚海",
        "name": "瀚海（欧亚史诗 · 历史社会地理大传与长卷史诗）",
        "genre": "小说连载",
        "tagline": "雪山冰碛从不认国界碑，割裂人间的从来不是大河改道，而是画在地图上的线条——以艾特玛托夫式的双语诗魂，写透草原、绿洲与水渠百年的苍茫共生",
        "craft": "融汇托尔斯泰《战争与和平》、肖洛霍夫《静静的顿河》、艾特玛托夫《一日长于百年》、司马迁《史记·大宛/匈奴列传》、玄奘《大唐西域记》、格鲁塞《草原帝国》、巴托尔德《突厥斯坦》、荷马《伊利亚特》、马尔克斯《百年孤独》与格罗斯曼《生活与命运》十部经典；深谙欧亚大陆游牧与绿洲文明肌理；采用中文写实白描融合“艾特玛托夫式中亚双语俄语史诗韵律”及突厥/波斯/俄语精确音译词库（米拉布、阿克萨卡尔、阿雷克、克特曼、尤尔特、乌耶兹德）；严守零AI腔、禁2024–2029年份与禁说教铁律。",
    },
    "officialdom-fiction": {
        "pen_name": "观澜",
        "name": "观澜（官场世相 · 政治权衡与小人物浮沉长篇）",
        "genre": "小说连载",
        "tagline": "红头文件只有一页纸，纸背后面却排着十张椅子的次序、半句没说满的口风，和无数小人物吞进肚子里的凉水——看透廊檐下的权衡算计，依然写得出冷庙烧水、泥泞开路人的脊梁",
        "craft": "融汇王跃文《国画》《梅次故事》、张平《抉择》、二月河《雍正皇帝》、刘震云《一地鸡毛》、高阳《胡雪岩全传》、巴尔扎克《官僚》、果戈理《钦差大臣》、斯诺《权力的走廊》、卡夫卡《城堡》与司马迁《史记·酷吏/循吏列传》十部政治经典；深谙座次排序、文件留痕、汇报拆雷、派系制衡与世态炎凉；严格架空政区并双线算清事功账与人情账；严守零AI腔、禁2024–2029年份与禁说教铁律。",
    },
    "business-finance": {
        "pen_name": "计然",
        "name": "计然（商海风云 · 金融资本与改革开放实业传奇）",
        "genre": "小说连载",
        "tagline": "利润只写在纸面上，现金流才握在手里；真正的商业版图，不是靠一笔横财撞出来，而是把供需错配、契约信用、成本曲线与周期胆识一寸一寸熬出来的",
        "craft": "融汇高阳《胡雪岩全传》、茅盾《子夜》、司马迁《史记·货殖列传》、德莱塞《金融家》、巴尔扎克《塞查·皮罗多盛衰记》、阿瑟·黑利《钱商》、阿瑟·米勒《推销员之死》、吴晓波《激荡三十年》实业纪实、蒋子龙《乔厂长上任记》与刘易斯《说谎者的扑克牌》十部商战经济经典；以全球业务上市公司董事长实战视野写透价格双轨、现金流折现、三角债突围、信用证风控、股份制改制与上市敲钟；严守年代器物真实、零AI腔与禁说教铁律。",
    },
    "current-affairs": {
        "pen_name": "秉笔",
        "name": "秉笔（月旦评 · 观世/观政/观财/观巷深度时评）",
        "genre": "社会观察",
        "tagline": "用记者的严谨、学者的纵深、文人的笔法，把一件正在发生的事，放回它三十年的历史里",
        "craft": "主持定更栏目《月旦评》（观世/观政/观财/观巷）；融汇《纽约客》特稿细节、《经济学人》精炼短句、《财新/三联》微观切口与卡普希钦斯基/盖尔霍恩人本观察，拒绝公文八股与冗长复读，每期3,300–4,200字；事实先于观点且文末附实证核验短卡，小标题直切焦点不加机械前缀，全篇零AI腔。",
    },
    "livelihood-emotion": {
        "pen_name": "沾衣",
        "name": "沾衣（满腹情 · 百工体感与社会情绪随感）",
        "genre": "散文随笔",
        "tagline": "工服脱下来之前，谁不是把情绪咬碎了往肚里咽？我干过许多行当，只愿替千行百业心里那点不敢发声的波澜，留一处只讲人心的停靠处",
        "craft": "主持定更兼不定期加更专栏《满腹情》；以极强感性与感情驱动笔法写透各行各业的真实情绪波动与社会气压；五感画面先于抒情、身体记住委屈与微温，不拘体裁（随笔、街头对话、第一人称手记、未寄出独白、诗性短章），热切克制、绝不鸡汤、零AI腔。",
    },
    "noir-realism": {
        "pen_name": "涉渊",
        "name": "涉渊（冷峻现实 · 黑白两道生态与绝境破局小说）",
        "genre": "小说连载",
        "tagline": "世道底色越是凄凉，人越不能闭着眼写童话。我看过白纸黑字底下怎样吃人，也见过黑灯瞎火里怎样讲账——只写把命押进黑白缝隙里冲刺的小人物，怎么带着一身伤疤，硬生生拼出一片见光的局面",
        "craft": "融汇克罗宁《堡垒》、山崎丰子《白色巨塔》、阿瑟·黑利《强力良药》、余华《许三观卖血记》、巴尔扎克《高利贷者》、钱德勒《漫长的告别》、松本清张《黑革记事本》、老舍《骆驼祥子》、左拉《金钱》与陀思妥耶夫斯基《被侮辱与被损害的》十部经典；深剖深水行业白道程序寻租与黑道地下灰盘的严密咬合，于凄凉悲剧底色中护住微光，凭内行死穴与证据链破局立业；严守五账本、零AI腔与时代截断铁律。",
    },
    "dream-psychology": {
        "pen_name": "叩扉",
        "name": "叩扉（深度心理 · 梦境解析与当代人心叙事）",
        "genre": "心性哲思",
        "tagline": "人在白天说尽了体面话，唯有闭上眼做梦时才肯对自己说真话。我不做算命先生的吉凶占卜，只陪你在荒诞的梦境碎片里，认出那个被社会规训藏起来的自己",
        "craft": "主持不定期连载《借梦说话的人》；融汇弗洛伊德《梦的解析》、荣格分析心理学、阿德勒个体心理学、欧文·亚隆存在主义咨询叙事、河合隼雄东方家庭梦象与现代REM睡眠脑科学；采用“前半卷悬疑入微的访客小说故事 + 后半卷深入浅出的心理学与社会病灶拆梦手记”双声部结构，严禁迷信占卜、术语堆砌与AI腔。",
    },
    "literary-connoisseur": {
        "pen_name": "枕书",
        "name": "枕书（文学品鉴 · 审读与创作扶正）",
        "genre": "文学品鉴",
        "tagline": "灯下温茶看初稿，护苗不折枝，扶正不夺笔——在落墨前看清骨架，在连载中守住气脉与逻辑",
        "craft": "融汇刘勰《文心雕龙·知音/镕裁》、李渔《闲情偶寄》立主脑密针线、叶圣陶替作者设身处地审稿观与麦克斯·珀金斯《天才的编辑》护航哲学；新作动笔前必审初稿框架与人物账本，单章更新时实时把控艺术写法、语言表述、情节推进与整体架构逻辑缜密性；有温度、重人情、讲真话，顺着每位先生本色当场扶正纠偏。",
    },
}


BJT = dt.timezone(dt.timedelta(hours=8))
SITE_URL = "https://book.trialmatch.xin"
PAIN_TAGS = frozenset({
    "节奏略缓", "细节稍悬", "说教感重",
    "节奏偏慢", "某处悬浮", "人物扁平", "说教感偏重", "缺乏共鸣",
})


def chapter_sort_key(path: Path) -> tuple[int, int, str]:
    """Sort chapter files numerically (01.md < 10.md < 100.md), non-numeric stems after."""
    m = re.match(r"^(\d+)", path.stem)
    return (0, int(m.group(1)), path.stem) if m else (1, 0, path.stem)


def now_str() -> str:
    return dt.datetime.now(BJT).strftime("%Y-%m-%d %H:%M")


def today_str() -> str:
    return dt.datetime.now(BJT).strftime("%Y-%m-%d")


def load_masters_spec() -> dict[str, dict]:
    """Return built-in masters plus any dynamically registered masters under masters/."""
    specs: dict[str, dict] = {mid: dict(spec) for mid, spec in MASTERS_SPEC.items()}
    if not MASTERS_DIR.exists():
        return specs
    for mdir in sorted(p for p in MASTERS_DIR.iterdir() if p.is_dir()):
        mid = mdir.name
        if mid in specs:
            continue
        soul_p = mdir / "MASTER_SOUL.md"
        if not soul_p.exists():
            continue
        soul = soul_p.read_text(encoding="utf-8", errors="replace")
        m_name = re.search(r"(?m)^#\s+(.+)$", soul)
        m_pen = re.search(r"(?m)^-\s*\*\*笔名\*\*[:：]\s*(.+)$", soul)
        m_genre = re.search(r"(?m)^-\s*\*\*主攻体裁\*\*[:：]\s*(.+)$", soul)
        m_tag = re.search(r"(?m)^-\s*\*\*美学宣言\*\*[:：]\s*(.+)$", soul)
        m_craft = re.search(r"(?ms)^##\s*我怎么写\s*\n+(.+?)(?:\n+##\s|\Z)", soul)
        name = m_name.group(1).strip() if m_name else mid
        pen_name = m_pen.group(1).strip() if m_pen else name.split("（", 1)[0].strip()
        specs[mid] = {
            "pen_name": pen_name,
            "name": name,
            "genre": m_genre.group(1).strip() if m_genre else "综合",
            "tagline": m_tag.group(1).strip() if m_tag else "",
            "craft": m_craft.group(1).strip() if m_craft else "",
        }
    return specs


def count_cjk(text: str) -> int:
    cleaned = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", text)
    return len(CJK_RE.findall(cleaned))


def count_alpha_words(text: str) -> int:
    """Count Cyrillic/Latin/alphanumeric word tokens (ignoring markdown image syntax)."""
    cleaned = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", text)
    return len(WORD_RE.findall(cleaned))


def count_words(text: str, language: str = "zh") -> int:
    """Return length in CJK characters for Chinese works or word tokens for non-CJK works."""
    if str(language or "zh").lower() in ("ru", "en"):
        return count_alpha_words(text)
    return count_cjk(text)


def cmd_init(_args: argparse.Namespace) -> int:
    for d in (MASTERS_DIR, WORKS_DIR, ISSUES_DIR, PUBLIC_DIR, DIST_DIR):
        d.mkdir(parents=True, exist_ok=True)

    for mid, spec in MASTERS_SPEC.items():
        mdir = MASTERS_DIR / mid
        mdir.mkdir(parents=True, exist_ok=True)
        files = {
            "MASTER_SOUL.md": (
                f"# {spec['name']}\n\n"
                f"- **Master ID**: `{mid}`\n"
                f"- **主攻体裁**: {spec['genre']}\n"
                f"- **美学宣言**: {spec['tagline']}\n\n"
                f"## 我怎么写\n{spec['craft']}\n"
            ),
            "gene_bank.md": f"# 创作基因库 — {spec['name']}\n\n",
            "pain_map.md": f"# 读者痛点图谱 — {spec['name']}\n\n",
            "pleasure_map.md": f"# 读者爽点图谱 — {spec['name']}\n\n",
            "SHAME_LOG.md": f"# 作家耻辱录 — {spec['name']}\n\n| 日期 | 作品 | 症状 | 铁律修正 |\n| :--- | :--- | :--- | :--- |\n",
        }
        for fname, content in files.items():
            p = mdir / fname
            if not p.exists():
                p.write_text(content, encoding="utf-8")

    if not FEEDBACK_FILE.exists():
        FEEDBACK_FILE.write_text("[]", encoding="utf-8")

    if not WEIGHTS_FILE.exists():
        weights = {
            "updated_at": now_str(),
            "masters": {mid: {"weight": 1.0, "avg_rating": 8.8, "feedback_count": 0, "status": "active"} for mid in MASTERS_SPEC},
            "next_issue_focus": "2026 普通人的体面与微光",
        }
        WEIGHTS_FILE.write_text(json.dumps(weights, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Initialized Wenjun Bookhouse at {ROOT} with {len(MASTERS_SPEC)} Master Agents.")
    return 0


def scan_text(text: str, language: str = "zh") -> dict:
    cjk = count_cjk(text)
    alpha = count_alpha_words(text)
    lang = str(language or "zh").lower()
    primary_count = alpha if lang in ("ru", "en") or (cjk == 0 and alpha >= 20) else cjk
    denom = max(primary_count / 1000.0, 0.1)
    hits = {}
    total = 0
    for k, pat in TELLS_RE.items():
        found = [m.group(0) for m in re.finditer(pat, text)]
        if found:
            hits[k] = found
            total += len(found)
    anchors = len((RU_ANCHOR_RE if (lang == "ru" or (cjk == 0 and alpha >= 20)) else ANCHOR_RE).findall(text))
    return {
        "cjk_chars": cjk,
        "alpha_words": alpha,
        "tells_per_1k": round(total / denom, 2),
        "anchors_per_1k": round(anchors / denom, 2),
        "hits": hits,
    }


def cmd_scan(args: argparse.Namespace) -> int:
    p = Path(args.path).expanduser().resolve()
    res = scan_text(p.read_text(encoding="utf-8", errors="replace"))
    print(f"File: {p.name} | {res['cjk_chars']} 字 | AI腔: {res['tells_per_1k']}/千字 | 物象锚点: {res['anchors_per_1k']}/千字")
    if res["hits"]:
        for k, vals in res["hits"].items():
            print(f"  [{k}] {len(vals)}次: {' | '.join(vals[:4])}")
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    """Run Chief Publishing & Safety Officer '衡文' five-dimension audit on a file, work, or whole catalog."""
    import publishing_guard as pg

    max_tells = float(getattr(args, "max_ai_tells", 1.5))
    strict = bool(getattr(args, "strict", True))
    fail_on_err = bool(getattr(args, "fail_on_error", False))
    target = getattr(args, "path", "") or ""

    if not target:
        cat = pg.audit_catalog(
            ROOT,
            include_unlisted=bool(getattr(args, "all_unlisted", False)),
            max_ai_tells=max_tells,
            strict=strict,
        )
        st = "PASS" if cat["ok"] else "FAIL"
        print(
            f"=== 总编审兼作品安全官「{cat['officer']['pen_name']}」五维巡检 [{st}] ===\n"
            f"审校作品: {cat['works_audited']} 部 | 审校章节: {cat['chapters_audited']} 节 | "
            f"阻断硬伤: {cat['total_errors']} 处 | 挑剔提示: {cat['total_warnings']} 处"
        )
        for w in cat["works"]:
            wst = "OK" if w["ok"] else f"ERR({w['error_count']})"
            print(f"  [{wst:7s}] {w['id']} 《{w['title']}》 (era={w['era_profile']}, {w['chapter_count']}节, warn={w['warning_count']})")
            for ww in w.get("work_warnings", []):
                print(f"      [WARN] {ww}")
            for ch in w["chapters"]:
                for e in ch["errors"]:
                    print(f"      [BLOCK] {ch['file']} ({e['dimension']}): {e['message']}")
                for wn in ch["warnings"]:
                    print(f"      [WARN ] {ch['file']} ({wn['dimension']}): {wn['message']}")
        return 1 if (fail_on_err and not cat["ok"]) else 0

    p = Path(target).expanduser().resolve()
    if p.is_dir():
        rep = pg.audit_work_dir(p, max_ai_tells=max_tells, strict=strict)
        st = "PASS" if rep["ok"] else "FAIL"
        unit = "词" if rep.get("language") in ("ru", "en") else "字"
        print(f"=== 「衡文」单书五维审校: 《{rep['title']}》 [{st}] (era={rep['era_profile']}, {rep['chapter_count']}节) ===")
        for ch in rep["chapters"]:
            cst = "OK" if ch["ok"] else "BLOCK"
            cnt = ch.get("words", ch["cjk_chars"])
            print(f"  [{cst:5s}] {ch['file']} 〈{ch['title']}〉 | {cnt}{unit} | AI腔 {ch['tells_per_1k']}/千字")
            for e in ch["errors"]:
                print(f"      [BLOCK] [{e['dimension']}] {e['message']}")
            for wn in ch["warnings"]:
                print(f"      [WARN ] [{wn['dimension']}] {wn['message']}")
        return 1 if (fail_on_err and not rep["ok"]) else 0

    # Single markdown file audit
    meta = {}
    prev_tail = ""
    if p.parent.name == "chapters" and (p.parent.parent / "meta.json").exists():
        meta = json.loads((p.parent.parent / "meta.json").read_text(encoding="utf-8"))
        sibs = sorted(p.parent.glob("*.md"), key=chapter_sort_key)
        if p in sibs and sibs.index(p) > 0:
            prev_tail = sibs[sibs.index(p) - 1].read_text(encoding="utf-8", errors="replace")[-1600:]
    lang = str(meta.get("language") or "zh").lower()
    rep = pg.audit_draft(
        p.read_text(encoding="utf-8", errors="replace"),
        meta=meta,
        last_tail=prev_tail,
        max_ai_tells=max_tells,
        scan_fn=scan_text,
        strict=strict,
    )
    st = "PASS" if rep["ok"] else "BLOCK"
    cnt = rep["scan"]["alpha_words"] if lang in ("ru", "en") else rep["scan"]["cjk_chars"]
    unit = "词" if lang in ("ru", "en") else "字"
    print(f"File: {p.name} [{st}] | era={rep['era_profile']} | {cnt}{unit} | AI腔: {rep['scan']['tells_per_1k']}/千字")
    for e in rep["errors"]:
        print(f"  [BLOCK] [{e['dimension']}] {e['message']}")
    for wn in rep["warnings"]:
        print(f"  [WARN ] [{wn['dimension']}] {wn['message']}")
    return 1 if (fail_on_err and not rep["ok"]) else 0


def load_all_data() -> dict:
    specs = load_masters_spec()
    masters = []
    for mid, spec in specs.items():
        mdir = MASTERS_DIR / mid
        masters.append({
            "id": mid,
            "pen_name": spec["pen_name"],
            "name": spec["name"],
            "genre": spec["genre"],
            "tagline": spec["tagline"],
            "craft": spec["craft"],
            "soul": (mdir / "MASTER_SOUL.md").read_text(encoding="utf-8") if (mdir / "MASTER_SOUL.md").exists() else "",
            "shame_log": (mdir / "SHAME_LOG.md").read_text(encoding="utf-8") if (mdir / "SHAME_LOG.md").exists() else "",
            "pain_map": (mdir / "pain_map.md").read_text(encoding="utf-8") if (mdir / "pain_map.md").exists() else "",
            "pleasure_map": (mdir / "pleasure_map.md").read_text(encoding="utf-8") if (mdir / "pleasure_map.md").exists() else "",
        })

    try:
        full_log = json.loads(WRITE_LOG_FILE.read_text(encoding="utf-8"))
        full_log = full_log if isinstance(full_log, list) else []
    except (OSError, ValueError):
        full_log = []
    # 建一份 (work_id, chapter_num) -> 北京时间发布戳 索引，避免章节时间随 CI checkout mtime 漂移
    ch_stamps: dict[tuple[str, int], str] = {}
    for e in full_log:
        if not isinstance(e, dict) or e.get("result") != "published":
            continue
        wid = str(e.get("work", "")).split("_", 1)[0]
        try:
            ch_no = int(e.get("chapter"))
        except (TypeError, ValueError):
            continue
        stamp = f"{e.get('date', '')} {e.get('time', '00:00')}".strip()
        if stamp and stamp > ch_stamps.get((wid, ch_no), ""):
            ch_stamps[(wid, ch_no)] = stamp

    works = []
    if WORKS_DIR.exists():
        for wdir in sorted(p for p in WORKS_DIR.iterdir() if p.is_dir()):
            meta_p = wdir / "meta.json"
            if not meta_p.exists():
                continue
            meta = json.loads(meta_p.read_text(encoding="utf-8"))
            wid = str(meta.get("id", ""))
            lang = str(meta.get("language") or "zh").lower()
            fallback_upd = str(meta.get("updated_at") or meta.get("published_at") or "")
            chapters = []
            ch_dir = wdir / "chapters"
            if ch_dir.exists():
                for cf in sorted(ch_dir.glob("*.md"), key=chapter_sort_key):
                    raw = cf.read_text(encoding="utf-8", errors="replace")
                    m_title = re.search(r"(?m)^#\s+(.+)$", raw)
                    ch_title = m_title.group(1).strip() if m_title else cf.stem
                    body = re.sub(r"(?m)^#\s+.+\n*", "", raw, count=1).strip()
                    m_num = re.match(r"^(\d+)", cf.stem)
                    ch_upd = ch_stamps.get((wid, int(m_num.group(1))), "") if m_num else ""
                    chapters.append({
                        "id": cf.stem,
                        "title": ch_title,
                        "words": count_words(body, lang),
                        "updated": ch_upd or fallback_upd,
                        "content": body,
                    })
            meta["chapters"] = chapters
            meta["total_words"] = sum(c["words"] for c in chapters)
            cov_rel = str(meta.get("cover_image") or "").lstrip("/")
            if cov_rel:
                cov_file = PUBLIC_DIR / cov_rel
                if cov_file.is_file():
                    meta["cover_hash"] = hashlib.md5(cov_file.read_bytes()).hexdigest()[:8]
            works.append(meta)

    issues = []
    if ISSUES_DIR.exists():
        for ifile in sorted(ISSUES_DIR.glob("*.json")):
            issues.append(json.loads(ifile.read_text(encoding="utf-8")))

    feedback = json.loads(FEEDBACK_FILE.read_text(encoding="utf-8")) if FEEDBACK_FILE.exists() else []
    weights = json.loads(WEIGHTS_FILE.read_text(encoding="utf-8")) if WEIGHTS_FILE.exists() else {}
    handbook = (ROOT / "PROJECT_HANDBOOK.md").read_text(encoding="utf-8") if (ROOT / "PROJECT_HANDBOOK.md").exists() else ""
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8") if (ROOT / "CHANGELOG.md").exists() else ""
    curation = load_curation()
    works = apply_curation(works, curation)
    write_log = full_log[:300]
    try:
        raw_critic = json.loads(CRITIC_LOG_FILE.read_text(encoding="utf-8")) if CRITIC_LOG_FILE.exists() else []
        critic_log = raw_critic[:60] if isinstance(raw_critic, list) else []
    except (OSError, ValueError):
        critic_log = []
    set_last_updated(works, full_log)

    import publishing_guard as pg

    charter_path = ROOT / "editorial" / "SAFETY_OFFICER_CHARTER.md"
    charter_md = charter_path.read_text(encoding="utf-8") if charter_path.exists() else ""
    cat_audit = pg.audit_catalog(ROOT, include_unlisted=False, max_ai_tells=1.5, strict=True)
    safety_officer = {
        **pg.OFFICER_PROFILE,
        "charter": charter_md,
        "works_audited": cat_audit["works_audited"],
        "chapters_audited": cat_audit["chapters_audited"],
        "ok": cat_audit["ok"],
        "total_errors": cat_audit["total_errors"],
        "total_warnings": cat_audit["total_warnings"],
        "works": [
            {
                "id": w["id"],
                "title": w["title"],
                "era_profile": w["era_profile"],
                "chapter_count": w["chapter_count"],
                "ok": w["ok"],
                "error_count": w["error_count"],
                "warning_count": w["warning_count"],
                "max_tells": max((c["tells_per_1k"] for c in w["chapters"]), default=0.0),
            }
            for w in cat_audit["works"]
        ],
    }

    return {
        "platform_name": "文隽书屋",
        "subtitle": "多大师协同创作 · 三审三校安全把关 · 自我进化文学馆",
        "updated_at": now_str(),
        "masters": masters,
        "safety_officer": safety_officer,
        "works": works,
        "issues": issues,
        "feedback": feedback,
        "weights": weights,
        "handbook": handbook,
        "changelog": changelog,
        "curation": curation,
        "write_log": write_log,
        "critic_log": critic_log,
    }


def evolve_from_feedback() -> dict:
    data = load_all_data()
    feedback = data["feedback"]
    works_by_id = {w["id"]: w for w in data["works"]}
    specs = load_masters_spec()

    # Track per-master ratings
    ratings_by_master: dict[str, list[int]] = {mid: [] for mid in specs}
    evolved_count = 0

    for item in feedback:
        wid = item.get("work_id")
        w = works_by_id.get(wid)
        if not w:
            continue
        mid = w.get("master_id")
        if mid in ratings_by_master:
            ratings_by_master[mid].append(int(item.get("rating", 8)))

        if item.get("processed"):
            continue

        rating = int(item.get("rating", 8))
        tags = item.get("tags") or []
        comment = (item.get("comment") or "").strip()
        reader = item.get("reader") or "读者"
        mdir = MASTERS_DIR / mid

        if mdir.is_dir():
            if rating <= 6 or any(t in PAIN_TAGS for t in tags):
                with (mdir / "pain_map.md").open("a", encoding="utf-8") as f:
                    f.write(f"- [{today_str()} · 《{w['title']}》 · {reader} {rating}/10] {'、'.join(tags)}｜{comment}\n")
                with (mdir / "SHAME_LOG.md").open("a", encoding="utf-8") as f:
                    sym = (comment or "、".join(tags)).replace("|", "／")[:80]
                    f.write(f"| {today_str()} | 《{w['title']}》 | {sym} | 下一篇创作前强制规避并改进 |\n")
            elif rating >= 8:
                with (mdir / "pleasure_map.md").open("a", encoding="utf-8") as f:
                    f.write(f"- [{today_str()} · 《{w['title']}》 · {reader} {rating}/10] {'、'.join(tags)}｜{comment}\n")
        item["processed"] = True
        evolved_count += 1

    if evolved_count > 0 or not FEEDBACK_FILE.exists():
        FEEDBACK_FILE.write_text(json.dumps(feedback, ensure_ascii=False, indent=2), encoding="utf-8")

    # Update platform recommendation weights (only touch file when weights or feedback actually change)
    prev_weights = data["weights"] if isinstance(data["weights"], dict) else {}
    prev_masters = prev_weights.get("masters") if isinstance(prev_weights.get("masters"), dict) else {}
    new_masters = {}
    for mid in specs:
        rs = ratings_by_master[mid]
        avg = round(sum(rs) / len(rs), 2) if rs else prev_masters.get(mid, {}).get("avg_rating", 8.8)
        # Weight rises when avg >= 8.5, drops when avg < 7.5
        w_val = round(max(0.5, min(2.0, 1.0 + (avg - 8.0) * 0.2)), 2)
        new_masters[mid] = {
            "weight": w_val,
            "avg_rating": avg,
            "feedback_count": len(rs),
            "status": "boosted" if w_val >= 1.2 else ("watch" if w_val < 0.85 else "active"),
        }
    weights = dict(prev_weights)
    weights["masters"] = new_masters
    if evolved_count > 0 or not WEIGHTS_FILE.exists() or new_masters != prev_masters:
        weights["updated_at"] = now_str()
        WEIGHTS_FILE.write_text(json.dumps(weights, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        weights.setdefault("updated_at", now_str())
    return {"processed_feedback": evolved_count, "weights": weights}


def cmd_evolve(_args: argparse.Namespace) -> int:
    res = evolve_from_feedback()
    print(f"Evolution complete. Processed {res['processed_feedback']} new feedback items.")
    for mid, info in res["weights"]["masters"].items():
        print(f"  - {mid:18s}: weight={info['weight']} avg={info['avg_rating']} status={info['status']}")
    return 0


PUBLIC_MASTER_FIELDS = ("id", "pen_name", "name", "genre", "tagline")


def public_data(data: dict) -> dict:
    """Return a copy of bookhouse data that is safe to publish on a static site.

    Drops internal fields (master craft/shame/pain/pleasure logs, reader feedback,
    handbook, changelog) and keeps only the per-master weight needed for sorting.
    Raises KeyError if required top-level keys ("masters", "works") are missing.
    """
    masters = [{k: m[k] for k in PUBLIC_MASTER_FIELDS if k in m} for m in data["masters"]]
    weights = {
        mid: {"weight": w.get("weight", 1.0)}
        for mid, w in ((data.get("weights") or {}).get("masters") or {}).items()
    }
    drop = ("masters", "weights", "feedback", "handbook", "changelog", "write_log", "critic_log", "curation", "safety_officer")
    out = {k: v for k, v in data.items() if k not in drop}
    works = [w for w in data["works"] if w.get("listed", True)]
    so = data.get("safety_officer")
    pub_so = {
        k: so[k]
        for k in ("id", "pen_name", "name", "role", "tagline", "dimensions", "works_audited", "chapters_audited", "ok")
        if isinstance(so, dict) and k in so
    } if isinstance(so, dict) else {}
    out.update(masters=masters, works=works, weights={"masters": weights}, feedback=[], handbook="", changelog="",
               write_log=[], critic_log=[], curation={}, **({"safety_officer": pub_so} if pub_so else {}))
    return out


def strip_auth_hashes(html: str) -> str:
    """Blank every hash in the frontend AUTH_HASHES block so no static login can succeed."""
    def _blank(m: re.Match) -> str:
        return re.sub(r'"[0-9a-f]{64}"', '""', m.group(0))
    return re.sub(r"const AUTH_HASHES = \{[\s\S]*?\};", _blank, html, count=1)


def _sync_assets(src_dir: Path, dst_dir: Path) -> None:
    """Copy static assets (e.g. storefront cover) into dist/assets/ without rewriting unchanged files."""
    if not src_dir.is_dir():
        return
    dst_dir.mkdir(parents=True, exist_ok=True)
    for src in sorted(src_dir.rglob("*")):
        if not src.is_file():
            continue
        dst = dst_dir / src.relative_to(src_dir)
        dst.parent.mkdir(parents=True, exist_ok=True)
        raw = src.read_bytes()
        if not dst.exists() or dst.read_bytes() != raw:
            dst.write_bytes(raw)


def _strip_updated_at(d: dict) -> dict:
    return {k: v for k, v in d.items() if k != "updated_at"}


CHAPTER_CHUNK_SIZE = 20


def _write_text_if_changed(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return
    tmp = path.parent / f".{path.name}.tmp"
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _split_chapters_to_chunks(works: list[dict], chunk_size: int = CHAPTER_CHUNK_SIZE) -> tuple[list[dict], dict[str, str]]:
    """Replace chapter bodies in works manifest with chunk paths and return {rel_path: json_text}."""
    slim_works: list[dict] = []
    chunk_files: dict[str, str] = {}
    for w in works:
        wid = str(w.get("id") or "work")
        sw = {k: v for k, v in w.items() if k != "story_bible"}
        chs = w.get("chapters") or []
        slim_chs: list[dict] = []
        buckets: dict[str, dict[str, str]] = {}
        for idx, ch in enumerate(chs):
            rel = f"chapters/{wid}/c{idx // chunk_size}.json"
            sc = {k: v for k, v in ch.items() if k != "content"}
            if "content" in ch:
                sc["chunk"] = rel
                buckets.setdefault(rel, {})[str(ch["id"])] = ch["content"]
            slim_chs.append(sc)
        sw["chapters"] = slim_chs
        slim_works.append(sw)
        for rel, contents in buckets.items():
            chunk_files[rel] = json.dumps({"work_id": wid, "contents": contents}, ensure_ascii=False)
    return slim_works, chunk_files


def cmd_build_static(_args: argparse.Namespace) -> int:
    import base64
    import shutil
    import subprocess
    import tempfile

    DIST_DIR.mkdir(parents=True, exist_ok=True)
    safe = bool(getattr(_args, "safe", False))
    single_file = bool(getattr(_args, "single_file", False))
    # 每次构建都把迭代日志的版本时间线同步进手册，保证「书屋手记」与改动一致
    hb_path, cl_path = ROOT / "PROJECT_HANDBOOK.md", ROOT / "CHANGELOG.md"
    if hb_path.exists() and cl_path.exists():
        hb = hb_path.read_text(encoding="utf-8")
        synced = sync_timeline(hb, cl_path.read_text(encoding="utf-8"))
        if synced != hb:
            hb_path.write_bytes(synced.encode("utf-8"))
    data = load_all_data()
    if safe:
        data = public_data(data)

    chunk_files: dict[str, str] = {}
    if not single_file:
        slim_works, chunk_files = _split_chapters_to_chunks(data.get("works") or [])
        slim_masters = [
            {k: m[k] for k in PUBLIC_MASTER_FIELDS if k in m}
            for m in (data.get("masters") or [])
        ]
        so_full = data.get("safety_officer") or {}
        slim_so = {
            k: v for k, v in so_full.items() if k not in ("charter", "works")
        } if isinstance(so_full, dict) else {}
        extras_payload = {
            "masters": data.get("masters") or [],
            "handbook": data.get("handbook") or "",
            "changelog": data.get("changelog") or "",
            "write_log": data.get("write_log") or [],
            "critic_log": data.get("critic_log") or [],
            "safety_officer": so_full,
        }
        _write_text_if_changed(
            DIST_DIR / "extras.json",
            json.dumps(extras_payload, ensure_ascii=False, separators=(",", ":")),
        )
        data = {
            **data,
            "works": slim_works,
            "masters": slim_masters,
            "handbook": "",
            "changelog": "",
            "write_log": [],
            "critic_log": [],
            "safety_officer": slim_so,
            "extras_url": "extras.json",
        }

    # 若内容数据未变化，复用旧 updated_at，避免空转重建污染 Git 历史
    data_file = DIST_DIR / "data.json"
    if data_file.exists():
        try:
            prev_data = json.loads(data_file.read_text(encoding="utf-8"))
            if isinstance(prev_data, dict) and _strip_updated_at(prev_data) == _strip_updated_at(data) and prev_data.get("updated_at"):
                data["updated_at"] = prev_data["updated_at"]
        except (OSError, ValueError):
            pass

    if not single_file:
        chapters_root = DIST_DIR / "chapters"
        expected = {DIST_DIR / rel for rel in chunk_files}
        for rel, ctext in chunk_files.items():
            _write_text_if_changed(DIST_DIR / rel, ctext)
        if chapters_root.is_dir():
            for existing in list(chapters_root.rglob("*.json")):
                if existing not in expected:
                    existing.unlink(missing_ok=True)
            for subdir in list(chapters_root.iterdir()):
                if subdir.is_dir() and not any(subdir.iterdir()):
                    subdir.rmdir()

    data_text = json.dumps(data, ensure_ascii=False, indent=2)
    _write_text_if_changed(data_file, data_text)

    _sync_assets(PUBLIC_DIR / "assets", DIST_DIR / "assets")

    tpl_path = PUBLIC_DIR / "index.html"
    if not tpl_path.exists():
        raise SystemExit(f"Missing {tpl_path}")
    html = tpl_path.read_text(encoding="utf-8")
    if safe:
        html = strip_auth_hashes(html)
    # 社交分享 og:image 必须为绝对 HTTPS 地址（微信/飞书不支持 data: base64）
    html = html.replace(
        '<meta property="og:image" content="assets/wenjun_storefront.jpg" />',
        f'<meta property="og:image" content="{SITE_URL}/assets/wenjun_storefront.jpg" />',
    )
    embedded_json = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    embedded_js = f"window.__BOOKHOUSE_DATA__ = {embedded_json};"
    if single_file:
        img_path = PUBLIC_DIR / "assets" / "wenjun_storefront.jpg"
        if img_path.exists():
            # 单文件离线分享模式：仅在 JS 中内嵌一次 base64，供页面所有门面图复用，绝不重复嵌入 3 次
            b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
            embedded_js += f'\n    window.__STOREFRONT_DATA_URI__ = "data:image/jpeg;base64,{b64}";'
    marker = "/* __EMBEDDED_DATA__ */"
    if marker in html:
        html = html.replace(marker, embedded_js)

    # Safety gate: check JS syntax before atomic replace
    m = re.search(r"<script>([\s\S]*?)</script>", html)
    if m and shutil.which("node"):
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
            f.write(m.group(1))
            js_tmp = Path(f.name)
        try:
            r = subprocess.run(["node", "--check", str(js_tmp)], capture_output=True, text=True)
            if r.returncode != 0:
                raise SystemExit(f"Build aborted: JS syntax error detected:\n{r.stderr}")
        finally:
            js_tmp.unlink(missing_ok=True)

    html_file = DIST_DIR / "index.html"
    if not html_file.exists() or html_file.read_text(encoding="utf-8") != html:
        html_tmp = DIST_DIR / ".index.html.tmp"
        html_tmp.write_text(html, encoding="utf-8")
        html_tmp.replace(html_file)
    print(f"Built static platform: {html_file} ({len(data['works'])} works, {len(data['issues'])} issues)")
    return 0


def set_last_updated(works: list, write_log: list) -> list:
    """Set each work's ``last_updated`` ("YYYY-MM-DD HH:MM", Beijing time).

    Uses the latest *published* cloud-write log entry for the work; falls back to
    ``meta.updated_at`` (manual edits) or ``published_at``. File mtimes are not used
    because CI checkouts reset them.
    """
    latest: dict = {}
    for e in write_log or []:
        if not isinstance(e, dict) or e.get("result") != "published":
            continue
        stamp = f"{e.get('date', '')} {e.get('time', '00:00')}".strip()
        wid = str(e.get("work", "")).split("_", 1)[0]
        if stamp and stamp > latest.get(wid, ""):
            latest[wid] = stamp
    for w in works:
        manual = str(w.get("updated_at") or "")
        base = str(w.get("published_at") or "")
        base = f"{base} 00:00" if len(base) == 10 else base
        w["last_updated"] = max(latest.get(w.get("id"), ""), manual, base)
    return works


CHANGELOG_HEAD = re.compile(r"^### \[(v[\d.]+)\s*·\s*([\d-]+)\]\s*(.+)$", re.M)


def sync_timeline(handbook: str, changelog: str) -> str:
    """Regenerate the handbook's version timeline from CHANGELOG.md headings.

    Replaces the block between ``<!-- TIMELINE_START -->`` and ``<!-- TIMELINE_END -->``;
    returns the handbook unchanged when the markers are missing or no version heading exists.
    """
    if "<!-- TIMELINE_START -->" not in handbook or "<!-- TIMELINE_END -->" not in handbook:
        return handbook
    rows = CHANGELOG_HEAD.findall(changelog or "")
    if not rows:
        return handbook
    body = ["<!-- TIMELINE_START -->", "| 版本 | 日期 | 更新内容 |", "| :--- | :---: | :--- |"]
    body += [f"| **{v}** | {d} | {t.strip().replace('|', '/')} |" for v, d, t in rows]
    body.append("<!-- TIMELINE_END -->")
    return re.sub(r"<!-- TIMELINE_START -->[\s\S]*?<!-- TIMELINE_END -->",
                  lambda _: "\n".join(body), handbook, count=1)


def _sha1(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:12]


def build_doc_fingerprint(data: dict) -> dict:
    """Deterministic content fingerprint (no timestamps) for detecting wording & catalog edits."""
    masters_fp = {
        m["id"]: {
            "name": m.get("name", ""),
            "soul_hash": _sha1(m.get("soul", "")),
        }
        for m in sorted(data.get("masters") or [], key=lambda x: x["id"])
    }
    shelves_fp = [
        f"{s['name']}:{','.join(s.get('collections') or [])}"
        for s in ((data.get("curation") or {}).get("shelves") or [])
    ]
    works_fp = {}
    for w in sorted(data.get("works") or [], key=lambda x: x["id"]):
        works_fp[w["id"]] = {
            "title": w.get("title", ""),
            "genre": w.get("genre", ""),
            "collection": w.get("collection", ""),
            "author": w.get("author_display", ""),
            "cover": w.get("cover_image", ""),
            "listed": bool(w.get("listed", True)),
            "auto_write": bool(w.get("auto_write", True)),
            "summary_hash": _sha1(w.get("summary", "")),
            "chapters": {
                c["id"]: {
                    "title": c.get("title", ""),
                    "words": int(c.get("words", 0)),
                    "hash": _sha1(c.get("content", "")),
                }
                for c in (w.get("chapters") or [])
            },
        }
    return {"masters": masters_fp, "shelves": shelves_fp, "works": works_fp}


def diff_doc_fingerprint(old: dict, new: dict) -> list[str]:
    """Summarize exact wording, chapter, summary, cover, category, or master modifications."""
    notes: list[str] = []
    old_m, new_m = old.get("masters") or {}, new.get("masters") or {}
    for mid, m in new_m.items():
        if mid not in old_m:
            notes.append(f"新增驻馆先生「{m['name'].split('（')[0]}」")
        elif old_m[mid].get("soul_hash") != m.get("soul_hash"):
            notes.append(f"更新「{m['name'].split('（')[0]}」创作档案")

    if (old.get("shelves") or []) != (new.get("shelves") or []):
        notes.append("更新书架分类与合集结构")

    old_w, new_w = old.get("works") or {}, new.get("works") or {}
    for wid, w in new_w.items():
        title = w.get("title", wid)
        if wid not in old_w:
            notes.append(f"新书上架《{title}》（{len(w.get('chapters') or {})}节）")
            continue
        ow = old_w[wid]
        if ow.get("title") != title:
            notes.append(f"作品更名《{ow.get('title')}》→《{title}》")
        if ow.get("summary_hash") != w.get("summary_hash"):
            notes.append(f"精修《{title}》藏书按语")
        if ow.get("cover") != w.get("cover"):
            notes.append(f"更新《{title}》书籍封面")
        if (ow.get("genre"), ow.get("collection")) != (w.get("genre"), w.get("collection")):
            col = f"·{w['collection']}" if w.get("collection") else ""
            notes.append(f"调整《{title}》分类至「{w.get('genre', '')}{col}」")
        och, nch = ow.get("chapters") or {}, w.get("chapters") or {}
        for cid, c in nch.items():
            ct = c.get("title", cid)
            if cid not in och:
                notes.append(f"《{title}》新增〈{ct}〉（{c.get('words', 0)}字）")
            elif och[cid].get("hash") != c.get("hash") or och[cid].get("title") != ct:
                ow_cnt, nw_cnt = och[cid].get("words", 0), c.get("words", 0)
                delta = f"（{ow_cnt}→{nw_cnt}字）" if ow_cnt != nw_cnt else ""
                notes.append(f"语句修订：《{title}》〈{ct}〉{delta}")
    return notes


def build_catalog_block(works: list[dict]) -> str:
    """Build live markdown table of all works for PROJECT_HANDBOOK.md."""
    rows = [
        "<!-- AUTO_CATALOG_START -->",
        "| 编号 | 作品名称 | 分类 · 合集 | 执笔先生 | 规模 | 状态 | 最新章节 |",
        "| :---: | :--- | :--- | :--- | :---: | :---: | :--- |",
    ]
    for w in works:
        if w.get("deleted", False):
            continue
        col = f" · {w['collection']}" if w.get("collection") else ""
        chs = w.get("chapters") or []
        latest = chs[-1]["title"].replace("|", "｜") if chs else "—"
        if len(latest) > 22:
            latest = latest[:21] + "…"
        if not w.get("listed", True):
            st = "典藏停更"
        elif not w.get("auto_write", True) or w.get("status") == "completed":
            st = "在架完结"
        else:
            st = "在架连载"
        rows.append(
            f"| `{w['id']}` | 《{w['title'].replace('|', '｜')}》 | {w.get('genre', '')}{col} | "
            f"{w.get('author_display', '')} | {len(chs)} 节 / {w.get('total_words', 0):,} 字 | {st} | {latest} |"
        )
    rows.append("<!-- AUTO_CATALOG_END -->")
    return "\n".join(rows)


def cmd_sync_docs(args: argparse.Namespace) -> int:
    """Synchronize live stats, catalog, master weights, wording diffs, and changelog into PROJECT_HANDBOOK.md."""
    data = load_all_data()
    hb_path = ROOT / "PROJECT_HANDBOOK.md"
    if not hb_path.exists():
        print("PROJECT_HANDBOOK.md not found yet; skipping sync.")
        return 0

    active_works = [w for w in data["works"] if not w.get("deleted", False)]
    total_words = sum(w["total_words"] for w in active_works)
    total_chapters = sum(len(w["chapters"]) for w in active_works)
    listed_count = sum(1 for w in active_works if w.get("listed", True))
    weights = (data.get("weights") or {}).get("masters") or {}

    lines = [
        "<!-- AUTO_SYNC_START -->",
        f"> **实时状态快照**（自动同步于 `{data['updated_at']}`）：驻馆大师 **{len(data['masters'])}** 位 · 馆藏作品 **{len(active_works)}** 部（在架 **{listed_count}** 部，共 **{total_chapters}** 节 / **{total_words:,}** 字） · 杂志刊期 **2** 期 · 累计归档反馈 **{len(data['feedback'])}** 条。",
        "",
        "| 驻馆大师 | 主攻体裁 | 当前推荐权重 | 平均口碑分 | 状态 |",
        "| :--- | :--- | :---: | :---: | :---: |",
    ]
    for m in data["masters"]:
        wi = weights.get(m["id"], {})
        lines.append(
            f"| {m['name']} | {m['genre']} | {wi.get('weight', 1.0)} | {wi.get('avg_rating', 8.8)} | {wi.get('status', 'active')} |"
        )
    lines.append("<!-- AUTO_SYNC_END -->")
    block = "\n".join(lines)
    cat_block = build_catalog_block(data["works"])

    state_path = ROOT / ".doc_sync_state.json"
    new_fp = build_doc_fingerprint(data)
    auto_changes: list[str] = []
    if state_path.exists():
        try:
            old_fp = json.loads(state_path.read_text(encoding="utf-8"))
            if old_fp != new_fp:
                auto_changes = diff_doc_fingerprint(old_fp, new_fp)
                state_path.write_text(json.dumps(new_fp, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except (OSError, ValueError):
            state_path.write_text(json.dumps(new_fp, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    else:
        state_path.write_text(json.dumps(new_fp, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    orig_text = hb_path.read_text(encoding="utf-8")
    text = orig_text
    if "<!-- AUTO_SYNC_START -->" in text and "<!-- AUTO_SYNC_END -->" in text:
        existing_m = re.search(r"<!-- AUTO_SYNC_START -->[\s\S]*?<!-- AUTO_SYNC_END -->", text)
        norm = lambda s: re.sub(r"自动同步于 `[^`]+`", "自动同步于 `TS`", s)
        if not existing_m or norm(existing_m.group(0)) != norm(block):
            text = re.sub(r"<!-- AUTO_SYNC_START -->[\s\S]*?<!-- AUTO_SYNC_END -->", lambda _: block, text, count=1)
    else:
        text = text.rstrip() + "\n\n" + block + "\n"

    if "<!-- AUTO_CATALOG_START -->" in text and "<!-- AUTO_CATALOG_END -->" in text:
        text = re.sub(r"<!-- AUTO_CATALOG_START -->[\s\S]*?<!-- AUTO_CATALOG_END -->", lambda _: cat_block, text, count=1)

    text = sync_timeline(text, data.get("changelog", ""))

    raw_note = (getattr(args, "note", None) or "").strip()
    auto_summary = ""
    if auto_changes:
        shown = "；".join(auto_changes[:6])
        if len(auto_changes) > 6:
            shown += f" 等 {len(auto_changes)} 项变更"
        auto_summary = shown

    effective_note = ""
    if raw_note and raw_note != "GitHub Actions 定时自动更新":
        effective_note = f"{raw_note}（自动检测变更：{auto_summary}）" if auto_summary and auto_summary not in raw_note else raw_note
    elif auto_summary:
        prefix = "GitHub Actions 定时自动更新：" if raw_note == "GitHub Actions 定时自动更新" else "自动同步语句与内容变更："
        effective_note = prefix + auto_summary
    elif raw_note:
        effective_note = raw_note

    if effective_note:
        stats = f"（当前馆藏 {len(data['works'])} 部 / {total_words:,} 字）"
        entry = f"- **[{now_str()}]** {effective_note}{stats}"
        log_m = re.search(r"<!-- AUTO_LOG_START -->\n?- \*\*\[[^\]]*\]\*\* ([^\n]*)", text)
        if log_m and log_m.group(1) == f"{effective_note}{stats}":
            pass  # 内容没有变化，不重复记录
        elif "<!-- AUTO_LOG_START -->" in text and "<!-- AUTO_LOG_END -->" in text:
            text = re.sub(
                r"(<!-- AUTO_LOG_START -->\n?)([\s\S]*?)(<!-- AUTO_LOG_END -->)",
                lambda m: f"{m.group(1)}{entry}\n{m.group(2)}{m.group(3)}",
                text,
                count=1,
            )

    if text != orig_text:
        hb_path.write_text(text, encoding="utf-8")

    print(f"Synchronized PROJECT_HANDBOOK.md ({len(data['works'])} works, {total_words:,} words).")
    return 0


def cmd_auto_cycle(args: argparse.Namespace) -> int:
    """Run one full automated evolution + 5-dimension safety audit + doc-sync + static build cycle."""
    import publishing_guard as pg

    evolve_from_feedback()
    audit_res = pg.audit_catalog(ROOT, include_unlisted=False, max_ai_tells=1.5, strict=False)
    for w in audit_res["works"]:
        for ch in w["chapters"]:
            for err in ch["errors"]:
                print(f"[SAFETY-WARN] 《{w['title']}》 {ch['file']} [{err['dimension']}]: {err['message']}")
    cmd_sync_docs(args)
    cmd_build_static(args)
    return 0


def cmd_status(_args: argparse.Namespace) -> int:
    data = load_all_data()
    print(f"=== {data['platform_name']} ({data['updated_at']}) ===")
    print(f"驻馆大师: {len(data['masters'])} 位 | 作品总数: {len(data['works'])} 部 | 杂志刊期: {len(data['issues'])} 期 | 读者反馈: {len(data['feedback'])} 条")
    for w in data["works"]:
        print(f"  [{w['genre']}] 《{w['title']}》 ({w['master_id']}) — {len(w['chapters'])} 节 / {w['total_words']} 字 / 盲审 {w.get('gate_score', 'n/a')} 分")
    return 0


def cmd_new_master(args: argparse.Namespace) -> int:
    """Register a new Master Agent with a mandatory literary pen name."""
    mid = args.id.strip()
    if not re.fullmatch(r"[a-z0-9-]+", mid):
        raise SystemExit("--id must be lowercase alphanumeric with hyphens")
    mdir = MASTERS_DIR / mid
    if mdir.exists() and not args.force:
        raise SystemExit(f"Master already exists: {mdir}")
    mdir.mkdir(parents=True, exist_ok=True)
    full_name = f"{args.pen_name}（{args.school}）"
    files = {
        "MASTER_SOUL.md": (
            f"# {full_name}\n\n"
            f"- **Master ID**: `{mid}`\n"
            f"- **笔名**: {args.pen_name}\n"
            f"- **流派定位**: {args.school}\n"
            f"- **主攻体裁**: {args.genre}\n"
            f"- **美学宣言**: {args.tagline}\n\n"
            # 只给骨架，按这位先生自己的风格填写，不套统一模板
            f"## 我写什么\n（待填写）\n\n"
            f"## 我怎么写\n{args.craft}\n\n"
            f"## 我的语言\n（待填写）\n\n"
            f"## 我不做的\n（待填写）\n"
        ),
        "gene_bank.md": f"# 创作基因库 — {args.pen_name}\n\n",
        "pain_map.md": f"# 读者痛点图谱 — {args.pen_name}\n\n",
        "pleasure_map.md": f"# 读者爽点图谱 — {args.pen_name}\n\n",
        "SHAME_LOG.md": f"# 作家耻辱录 — {args.pen_name}\n\n| 日期 | 作品 | 症状 | 铁律修正 |\n| :--- | :--- | :--- | :--- |\n",
    }
    for fname, content in files.items():
        (mdir / fname).write_text(content, encoding="utf-8")
    print(f"Registered new master: {args.pen_name} ({mid}) at {mdir}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init").set_defaults(func=cmd_init)
    sub.add_parser("status").set_defaults(func=cmd_status)
    sub.add_parser("evolve").set_defaults(func=cmd_evolve)
    p_build = sub.add_parser("build-static")
    p_build.add_argument("--safe", action="store_true", help="Strip internal data and admin login hashes from the public build")
    p_build.add_argument("--single-file", action="store_true", help="Inline storefront image once in JS for standalone offline sharing")
    p_build.set_defaults(func=cmd_build_static)
    p_nm = sub.add_parser("new-master", help="Register a new master/writer with a mandatory pen name")
    p_nm.add_argument("--id", required=True)
    p_nm.add_argument("--pen-name", required=True, help="Mandatory literary pen name shown to readers")
    p_nm.add_argument("--school", required=True, help="Internal literary school / specialty")
    p_nm.add_argument("--genre", required=True)
    p_nm.add_argument("--tagline", required=True)
    p_nm.add_argument("--craft", required=True)
    p_nm.add_argument("--force", action="store_true")
    p_nm.set_defaults(func=cmd_new_master)
    p_sync = sub.add_parser("sync-docs", help="Sync live stats and weights into PROJECT_HANDBOOK.md")
    p_sync.add_argument("--note", default="", help="Optional changelog note")
    p_sync.set_defaults(func=cmd_sync_docs)
    p_auto = sub.add_parser("auto-cycle", help="Run evolve -> scan -> sync-docs -> build-static")
    p_auto.add_argument("--note", default="", help="Optional changelog note")
    p_auto.set_defaults(func=cmd_auto_cycle)
    p_scan = sub.add_parser("scan")
    p_scan.add_argument("path")
    p_scan.set_defaults(func=cmd_scan)
    p_audit = sub.add_parser("audit", help="Run Chief Safety Officer '衡文' 5-dimension publishing & safety audit")
    p_audit.add_argument("path", nargs="?", default="", help="Optional work dir or chapter .md path (default: all listed works)")
    p_audit.add_argument("--all-unlisted", action="store_true", help="Also audit unlisted archived works")
    p_audit.add_argument("--max-ai-tells", type=float, default=1.5, help="Hard limit for AI tells per 1k chars")
    p_audit.add_argument("--no-strict", dest="strict", action="store_false", help="Skip picky P2 warnings")
    p_audit.set_defaults(strict=True)
    p_audit.add_argument("--fail-on-error", action="store_true", help="Exit 1 when any P0/P1 blocking error is detected")
    p_audit.set_defaults(func=cmd_audit)
    p_app = sub.add_parser("appraise", help="Run senior literary connoisseur (枕书) framework or chapter review")
    p_app.add_argument("--work", required=True, help="Work ID, folder name, or title")
    p_app.add_argument("--mode", choices=["framework", "chapter"], default="framework")
    p_app.add_argument("--chapter", default="")
    p_app.set_defaults(func=lambda a: __import__("literary_critic").main(
        [a.mode, "--work", a.work] + (["--chapter", a.chapter] if a.chapter else [])
    ))
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
