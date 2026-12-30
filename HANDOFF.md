# 文隽书屋（Wenjun Bookhouse）· Claude Code / Codex CLI 交接文件

> **用途**：新会话接手「文隽书屋」的日常连载、更新与运维时，先通读本文件与 `PROJECT_HANDBOOK.md`。

---

## 一、当前项目状态快照（截至 2026-12-30 · v3.73）
- **架构升级说明**：自 `v3.69` 起，默认静态构建把全馆正文按 20 章拆片输出至 `dist/chapters/<work_id>/cN.json`，把大师详档/手册日志拆入 `dist/extras.json`，并将 31 张书封改为 `loading="lazy"`；首页 `dist/index.html` 由 `14.99 MB` 瘦身至 **`361.2 KB`**，彻底解决手机端首屏卡死问题（显式 `--single-file` 离线打包模式仍保持单文件自包含）。

- **权威源（以它为准）**：GitHub 公开仓库 `https://github.com/jiang0828-cpu/juanwenjun_bookhouse`（`main` 分支）。GitHub Actions 机器人会定时提交，任何修改前先拉取最新 `origin/main`。
- **四端协同工作区**：
  - **云端 AI 开发台（`13.214.60.169`）**：采用**临时下拉模式**（拉取至 `/home/ubuntu/Market/_tmp_juanwenjun_bookhouse` 并软链 `/home/ubuntu/Market/juanwenjun_bookhouse` 供 `cloud` 远程拉取，修改提交并推送后**自动删除临时目录**，不留陈旧副本）。
  - **本地 Windows 发布端**：`C:\Users\admin\juanwenjun_bookhouse`（保管 GitHub 推送凭据，从 `cloud` 拉取线性提交后推送 `origin/main`）。
- **技能依赖**：`.agents/skills/wenjun-precreation-brief/SKILL.md`（**通用铁律**：任何新作动笔前必须先向馆长发送目的、框架、人物与情节简报并获确认）、`.agents/skills/wenjun-bookhouse/SKILL.md`、`.agents/skills/wenjun-literary-connoisseur/SKILL.md`（资深文学鉴赏家「枕书」生成前框架预审与创作中四维扶正）、`.agents/skills/wenjun-publishing-safety-officer/SKILL.md`（总编审兼作品安全官「衡文」三审三校五维把关）及各流派大师专属技能。
- **线上地址**：

| 地址 | 角色 | 更新方式 |
| :--- | :--- | :--- |
| `https://book.trialmatch.xin` | **主站**（阿里云服务器，已备案，HTTPS 自动续期 + Nginx 反代 `/api/` 至 `127.0.0.1:8781`） | 服务器 cron 每 10 分钟拉取 `main`（`feedback_server.py` 变更自动重启服务）；馆长书架修改与读者反馈通过 SQLite 秒级直存生效 |
| `https://jiang0828-cpu.github.io/juanwenjun_bookhouse/` | 备用站（纯静态） | Actions 发布到 `gh-pages` 分支 |
| `https://gitee.com/xinghancanlan2026/juanwenjun_bookhouse` | Gitee 私有镜像备份 | Actions `Mirror to Gitee` 在 push / 自动发布后全分支自动同步 |

- **馆藏现状**：**24** 位驻馆大师（新增时政要闻定更大师**「秉笔」**，涵盖**「计然」「观澜」「瀚海」「纪尘」「青史」「照夜」「星槎」「烛照」「幕白」**与**「枕书」**、安全官**「衡文」**），实时在架节数与字数以 `PROJECT_HANDBOOK.md` 自动快照为准：
  - `W-035` 《月旦评》（社会观察 · 月旦评 · **定更**，**秉笔**，每 1–2 天定更“深度长文 + 3 分钟口播脚本”项目全案，下设 **观世 / 观政 / 观财 / 观巷** 四条分线；已上线第 1 期《【月旦评·观世】哈瓦那凌晨三十二枚炸弹：把2026美古断交放回三十年的油轮与宪章里》，附跨信源核验清单、无形容词事实回放、1996《赫尔姆斯—伯顿法》三十年与《联合国宪章》第 51 条/2027 新国会战争权四重【月旦判断】及口播脚本，全章 `0.0/千字` 零 AI 腔，配 `cover_w035.jpg`；全案蓝图见 `works/W-035_yue-dan-ping/BLUEPRINT.md`）
  - `W-034` 《货殖见闻录》（短篇小说 · 商海见闻 · **连载**，**计然**，首期 20 篇在架连载，横跨 2004–2023 年二十个商业纪实切片，涵盖商超账期压款、冷链围标拆解、反季节屯棉、渠道窜货治理、生鲜价格战交叉补贴、对赌抽贷、免责小字攻防、老铺定价权、并购夜审电表地磅假账、夜市抽成租约等 20 条真实商业游戏规则与经济学原理，篇末附【计然案头札记】，全集 103,914 纯汉字、全篇 `0.0/千字` 零 AI 腔，配 `cover_w034.jpg`；总纲见 `works/W-034_huo-zhi-jian-wen-lu/BLUEPRINT.md`，品鉴笺见 `CRITIC_NOTES.md`）
  - `W-033` 《行商记》（小说连载 · 商海风云，**计然**，24 节在架完结，1979–2001 改革开放二十二年商途长篇，写透何镇海从县供销社编外业务员携三块四毛钱与二十斤暖水壶跑单起步，历经价格双轨制、承包小厂降本、三角债与抽贷寒冬、合伙人分道扬镳、97 年亚洲金融风暴信用证风控，直至股改上市敲响交易所铜钟并远洋出海的全程财务与商业磨砺，全书 130,238 纯汉字、全章 `0.0/千字` 零 AI 腔，配 `cover_w033.jpg`；总纲见 `works/W-033_xing-shang-ji/BLUEPRINT.md`，品鉴笺见 `CRITIC_NOTES.md`）
  - `W-032` 《席次》（小说连载 · 官场浮沉，**观澜**，24 节在架完结，完全架空苍南省·云州市·青禾县·灰岭镇 2014–2023 十年官场世相与小人物奋斗长篇，写尽季平川在座次、文件口风、派系平衡与人情冷暖间的沉浮与硬核事功，全书 130,652 纯汉字、全章 `0.0/千字` 零 AI 腔，配 `cover_w032.jpg`；总纲见 `works/W-032_xi-ci/BLUEPRINT.md`，品鉴笺见 `CRITIC_NOTES.md`）
  - `W-031` 《零与一》（小说连载 · 科幻未来，**星槎**，20 节在架完结，2031–2036 年第一人称物理传导电子“我”穿行硅沟道 `0.4V/0.8V` 逻辑门、光缆与现实人体终端的硬核哲思科幻长篇，见证科研开拓、商业逐利、资本剥削工人与农民、百姓娱乐创造与黑客攻防，追问人类归途何在，全书 107,955 纯汉字、全章 `0.0/千字` 零 AI 腔，配 `cover_w031.jpg`；总纲见 `works/W-031_zero-and-one/BLUEPRINT.md`，品鉴笺见 `CRITIC_NOTES.md`）
  - `W-030` 《二次黎明》（短篇小说 · 新文艺复兴，**星槎**，8 篇双线对照半现实科幻短篇集，以 1435–1564 欧洲文艺复兴活字/透视/解剖/禁书/家书/簿记/海图对比 2031–2038 AI/AGI/超智能演化时期普通人的生计、认知、生死、秩序、亲密与共处抉择，终章《同桌点灯》合流收束，44,017 纯汉字、`0.0/千字` 零 AI 腔，配 `cover_w030.jpg`；总纲见 `works/W-030_twice-dawn/BLUEPRINT.md`，品鉴笺见 `CRITIC_NOTES.md`）
  - `W-029` 《人间七念》（小说连载 · 人性世相，**照夜**，24 节在架完结，2022–2023 年宁城青桐巷八百四十万历史纠纷清结局长篇，紧扣“七宗罪与人重在战胜自己但几人能做到”，以极度细腻的感官与心理微动作白描孟庭深、魏明哲、卢小虎、袁家宝、罗德海、戴咏娴、温晓荷七方自我博弈，全书 132,324 纯汉字、全章 `0.0/千字` 零 AI 腔，配定制书封 `cover_w029.jpg`；蓝图见 `works/W-029_renjian-qinian/BLUEPRINT.md`，品鉴笺见 `CRITIC_NOTES.md`）
  - `W-028` 《Снег тает, русло глубже（《雪尽渠深》俄文版）》（小说连载 · 欧亚史诗 · `language: "ru"`，**瀚海 · Ханхай**，150 节在架完结，完全对应 `W-027` 三卷四代百年史诗，以艾特玛托夫式「中亚双语俄语」写成，全书 `380,944` 俄文词，零中文漏字、零 `2024–2029` 年份、`0.0/千字` AI 腔，配 `cover_w028.jpg`）
  - `W-027` 《雪尽渠深》（小说连载 · 欧亚史诗，**瀚海**，150 节在架完结，1875–2035 天山·帕米尔·费尔干纳四大家族百年三卷史诗巨著，843,954 纯汉字 / 约 93.96 万字符零 AI 腔，配古典油画史诗书封 `cover_w027.jpg`；史地考据见 `works/W-027_snowmelt-deep-canal/HISTORY_RESEARCH.md`，蓝图见 `BLUEPRINT.md`）
  - `W-026` 《他者三年：人类文明田野实录》（社会观察 · 区域深描，**纪尘**，80 节在架完结，2031–2034 年外星观察团驻留地球三年纪实长篇，约 37.7 万纯汉字零 AI 腔，围绕政治样板骗局、经济投机倒把、底层生活无奈与人性复杂纠葛展开多方交叉核实，配东海三号码头纪实书封 `cover_w026.jpg`；架构总纲见 `works/W-026_alien-three-years-reportage/BLUEPRINT.md`，品鉴笺见 `CRITIC_NOTES.md`）
  - `W-025` 《青莲行：李白传》（人物传记 · 文化人物，**青史**，20 节在架完结，701–762 年盛唐李白全传，严守正史大框架并在有限诗文与唐代盘缠制度缝隙间修补活人细节，全章 `0.0/千字` 零 AI 腔，配唐风青绿金箔书封 `cover_w025.jpg`；架构总纲见 `works/W-025_li-bai-biography/BLUEPRINT.md`，品鉴笺见 `CRITIC_NOTES.md`）
  - `W-023` 《人间五副面》（小说连载 · 人性世相，**照夜**，20 节在架完结，2021–2023 江城兴安里三号楼八百万旧改补偿盘子长篇，写尽极精、极坏、极恶、极蠢、极善五副面孔的利益博弈与听证会翻盘，全章 `0.0/千字` 零 AI 腔，配兴安里老铁门夜灯专属书封；架构总纲见 `works/W-023_human-five-faces/BLUEPRINT.md`，品鉴笺见 `CRITIC_NOTES.md`）
  - `W-024` 《众生相》（短篇小说 · 众生相，**照夜**，6 篇在架完结，独立短篇集，涵盖《精算师的最后一张发票》《好人老陈的三十七把钥匙》《哑巴账房的借条》《暴雨夜的救生圈》《善堂里的冷灶》《除夕夜的半碗饺子》，全篇 `0.0/千字` 零 AI 腔，配冬夜茶馆木桌专属书封；总纲见 `works/W-024_human-panorama-stories/BLUEPRINT.md`，品鉴笺见 `CRITIC_NOTES.md`）
  - `W-022` 《盲区证词》（小说连载 · 刑侦罪案，**烛照**，24 节在架完结，2022–2023 现代都市犯罪连环案中案长篇，二十八楼悬降密室、焦尸缺失髓内钉、三套假坐标揪内鬼、硬盘 NTFS 时差与荧光微球庭审绝杀，全章 `0.0/千字` 零 AI 腔，配都市雨夜勘验桌专属书封；架构总纲见 `works/W-022_silent-witness-2022/BLUEPRINT.md`，品鉴笺见 `CRITIC_NOTES.md`）
  - `W-021` 《2050：硅基方舟》（小说连载 · 科幻未来，**星槎**，20 节在架完结，2050 年未来 AI 零热耗演化、硅基原生体「微尘」延续、木星特洛伊轨道探索与流浪四百万年外星压电晶簇文明长篇，全书约 6.8 万字零 AI 腔，配水墨深空八面体晶核与十二面体方舟专属书封；架构总纲见 `works/W-021_2050-silicon-ark/BLUEPRINT.md`，品鉴笺见 `CRITIC_NOTES.md`）
  - `W-019` 《金陵暗证》（小说连载 · 刑侦罪案，**烛照**，24 节在架完结，民国二十四年 1935 南京法币改革前夜连环替身沉尸、法医硅藻冷库时差、海关十吨银元算学与奇望街刑事庭质证长篇，全书约 9.4 万字零 AI 腔，配水墨雨夜法医勘验箱与秦淮钟楼专属书封；架构总纲见 `works/W-019_jinling-silent-evidence/BLUEPRINT.md`，品鉴笺见 `CRITIC_NOTES.md`）
  - `W-020` 《北礼堂的最后一盏追光》（戏剧剧本 · 校园剧作，**幕白**，6 幕在架完结，2019 年冬至高校老礼堂拆迁七天倒计时与“戏中戏”追光审判大型多幕话剧剧本，全剧 2.64 万字零 AI 腔，配水墨舞台琥珀追光专属书封；架构总纲见 `works/W-020_last-spotlight-north-hall/BLUEPRINT.md`）
  - `W-018` 《毫厘江山》（小说连载 · 历史权谋，**弈微**，50 节在架完结，明隆庆六年—万历二年灰账脑洞与庙堂阳谋长篇巨著，全书约 24.2 万字零 AI 腔，配水墨铜壶红珠算盘专属书封；全卷架构见 `works/W-018_haoli-jiangshan/BLUEPRINT.md`，品鉴笺见 `CRITIC_NOTES.md`）
  - `W-017` 《栖云镇守夜规条》（小说连载 · 民俗悬疑，**青灯客**，46 节在架完结，中式民俗 + 规则怪谈/轻悬疑五卷 46 章共 184,344 字零 AI 腔完结全稿，全书蓝图见 `works/W-017_qiyun-night-rules/BLUEPRINT.md`，品鉴笺见 `CRITIC_NOTES.md`，配水墨夜雨古祠红线专属书封）
  - `W-016` 《暮色过江》（小说连载 · 都市言情，**阑珊**，40 节在架完结，正篇四卷 36 章 + 番外卷 4 章共约 15.9 万字零 AI 腔完结全稿，稳跨女频 15 万字完本签约门槛并已导出番茄标准拆章资产包；架构总纲见 `works/W-016_dusk-crosses-river/BLUEPRINT.md`，品鉴笺见 `CRITIC_NOTES.md`，配水墨江岸红砖露台专属书封）
  - `W-015` 《折痕集》（短篇小说 · 折痕集，**怀砚**，往事旧闻与历史见闻独立短篇小说总集，已开启 `anthology` 定期自动更新，首发三篇不同年代主题新作，配水墨雨窗煤油灯折纸专属书封）
  - `W-014` 《春水集》（短篇小说 · 春水集，**晚舟**，浪漫主义独立短篇小说总集，已开启 `anthology` 定期自动更新，首发三篇不同主题新作，配水墨桃花夜舟专属书封）
  - `W-013` 《他们这样活着》（社会观察 · 世界见闻，**履尘**，50 节在架完结，《人为什么这样活》五书系第一册，冰岛/日本/印度/阿根廷/肯尼亚/德国六国六卷、每国 8 篇 4–5 万字深描，全书约 27.9 万字，配专属水墨夜路书封；五书系总纲见 `masters/social-practice/SERIES_CHARTER.md`）
  - `W-012` 《庄子夜讲：从困局到逍遥》（心性哲思 · 古典哲思，**知止**，在架连载）
  - `W-011` 《世间觉：重走两千五百年的思想之路》（心性哲思 · 佛学与觉察，**知止**，10 节在架完结，配水墨夜窗专属书封与一章一偈 8 幅圆窗禅意插画）
  - `W-001` 《北坡的灯》（小说连载 · 现实主义，**石耕**，已配置 `story_bible`，在架连载）
  - `W-009` 《街角》（文摘杂志 · 街角，**市声斋主** 主编，六大跨界栏目轮换，在架连载）
  - `W-003` 《半瓶止咳糖浆》（散文随笔 · 灯下随笔，**负暄**，在架连载）
  - 典藏下架停更 4 部：`W-004` 《一张崇祯十六年的麦账》（**兰台旧吏**）、`W-005` 《县城晚八点的充电桩》（**问津人**）、`W-006` 《霜降夜行诗抄（三首）》（**弦外生**）、`W-007` 《九号工位的最后十五分钟（独幕剧）》（**弦外生**）
- **门禁、馆长后台与免 GitHub 直存规则**：
  - 大众读者：**免密直读**，仅展示「进屋读书」与「致读者信（含书友茶座）」，支持整书/单章双模式分享与极简宣纸二维码海报生成。
  - 超级管理员：连点两下顶部「文隽书屋」木匾唤醒登录框，账号 `super`（口令不写入文档、仅本人保管），登录时自动向后端 `/api/admin/login` 换取 HMAC 签名会话令牌，解锁**「驻馆先生」「书屋管理」「书屋手记」**。
  - **书屋管理免输密码一键确认（v3.42）**：馆长进入「书屋管理」后，每部作品右侧直接提供**「下架 / 上架」**与**「删除」**按钮，点击后行内出现**「确认 / 取消」**，点「确认」即通过 `POST /api/curation` 同步落库并立即生效（已删除作品移入底部折叠归档），**全程无需再次输入馆长密码、无需打开或登录 GitHub**。
- **云端续写与反馈进化双闭环已开启**：
  - 每日定时（**周一除外**）：北京时间**周二至周日早 `05:00–06:00`（`05:11 / 05:31 / 05:49` 三重防丢单）与晚 `19:00–20:00`（即晚 7–8 点，`19:11 / 19:31 / 19:49` 三重防丢单）** GitHub Actions 自动运行（配半日达标幂等锁 `LLM_SLOT_DEDUP` + `LLM_SLOT_MIN_CHAPTERS=5` + 代码级周一休刊锁 `LLM_SKIP_MONDAY=1` + 阿里云 `05:52 / 19:52` 看门狗 `deploy/trigger_auto_publish.py`）。
  - 公网反馈、「枕书 + 衡文」双审护航与日更产能：主站 `deploy/feedback_server.py` 持久化收集读者反馈（`/api/feedback`）与馆长书架配置（`/api/curation`）；定时任务先运行 `feedback_evolve.py`（修订稿须过「衡文」五维复审），再运行 `cloud_auto_write.py`（同时开启 `LLM_CRITIC_REVIEW=1` 与 `EDITORIAL_LLM_REVIEW=1`：写前自动注入「枕书」`CRITIC_NOTES.md` 框架扶正嘱托，写中先由**资深文学鉴赏家「枕书」**围绕艺术写法、表述、情节与架构逻辑实时审读扶正，再经 `publishing_guard.py` 五维静态硬闸与**总编审「衡文」**独立二审终检，对全馆 7 部在更作品执行早晚双轮续写，每日目标 **14 章 / 约 4.5 万字，保底 ≥10 章**），最后通过 `python3 bookhouse_cli.py audit --fail-on-error` 终检放行发布。

---

## 二、发布与数据闭环链路（已全部打通）

```text
1. 代码 / 书稿更新（临时下拉自动清理流）：
   云端 AI 临时拉取 origin/main → 修改 / scan / 单测 / auto-cycle → 本地提交
      → Windows 拉取 cloud/main 并 git push origin main → 自动删除云端临时目录
      → GitHub Actions 自动同步文档并发布 gh-pages + Gitee 镜像
      → 阿里云服务器 cron（每 10 分钟）同步 main（若 feedback_server.py 变更自动重启服务）

2. 馆长后台书架管理（免登录 GitHub 秒级生效流）：
   馆长双击木匾登录 super → /api/admin/login 签发会话令牌
      → 「书屋管理」行内确认改分类/合集/主推/上下架/续写开关 → 点「确认保存（立即生效）」
      → POST /api/curation 写入阿里云 SQLite（独立于代码目录，不被 git reset 覆盖）
      → 全站读者访问时 GET /api/curation 秒级读取最新书架 + 早晚定时任务自动回拉写回仓库 curation.json
```

- 服务器部署脚本：`deploy/setup_book_site.sh`（Nginx 静态托管 `dist/` + `/api/` 反代 `127.0.0.1:8781` + `wenjun-feedback.service` + 定时同步与热重启 + 看门狗）。
- 服务器持久化数据：`/var/lib/wenjun_bookhouse/feedback.db`（存放读者反馈表 `feedback` 与馆长书架配置表 `kv_store`）；环境变量位于 `/etc/default/wenjun-feedback`。
- 服务器同步日志：`/var/log/wenjun_book_sync.log`；代码目录：`/var/www/wenjun_bookhouse`（不要直接手工改该目录下的代码文件）。

---

## 三、日常更新与创作铁律（Claude / Codex 必须遵守）

1. **笔名铁律**：所有作家与鉴赏家必须使用中文笔名创作与对外署名（**石耕、兰台旧吏、负暄、问津人、弦外生、市声斋主、知止、履尘、晚舟、怀砚、阑珊、青灯客、弈微、烛照、幕白、枕书**，另设总编审**衡文**）；新增大师必须执行：
   ```bash
   python3 bookhouse_cli.py new-master --id <id> --pen-name "<笔名>" --school "<流派>" --genre "<体裁>" --tagline "<宣言>" --craft "<铁律>"
   ```
2. **先自省与框架品鉴、再动笔**：新作立项前必须先由资深文学鉴赏家「枕书」运行 `python3 bookhouse_cli.py appraise --work <ID> --mode framework` 生成 `CRITIC_NOTES.md` 初稿框架品鉴笺；写新章前必须先读取对应大师 `masters/<id>/MASTER_SOUL.md`、`SHAME_LOG.md`、`pain_map.md`、`pleasure_map.md` 与作品 `CRITIC_NOTES.md`，并更新作品 `LEDGER.md` 四账本。
3. **「枕书」艺术扶正 +「衡文」五维质量与安全熔断（新作 + 连载更新必跑）**：无论是新书立项样章还是日常连载续写，每篇新稿必须先运行：
   ```bash
   python3 bookhouse_cli.py appraise --work <ID> --mode chapter
   python3 bookhouse_cli.py audit <work_dir_or_chapter.md> --fail-on-error
   python3 bookhouse_cli.py scan <chapter_file.md>
   ```
   确保通过五维严苛审校（① 基本合规与 2023 年以前时代红线、零元叙事泄露；② 基本逻辑与银钱生计账目合理；③ 前后场景与 `LEDGER.md` 零冲突；④ 时代器物与地域风俗零穿帮；⑤ AI 腔 ≤ 0.5–1.5/千字且篇末零说教升华），再执行：
   ```bash
   python3 bookhouse_cli.py auto-cycle --note "<本次迭代说明>"
   ```
   `auto-cycle` 会依次完成 `evolve` → 全量 `scan` → 同步 `PROJECT_HANDBOOK.md`（含语句指纹自动识别与时间线更新）→ `build-static`（含 `node --check` 语法熔断与原子替换 `dist/index.html`）。
4. **文档同步铁律**：每次改动程序架构、交互流程、内容规则或先生设定，必须同步更新 `CHANGELOG.md`、`PROJECT_HANDBOOK.md` 与本 `HANDOFF.md`，再执行 `auto-cycle` 编译进网页「书屋手记」。
5. **测试与临时目录清理**：改动代码后运行 `python3 -m unittest discover -s tests`；在云端开发机使用临时目录完成修改并由 Windows 拉取推送后，立即删除云端临时目录。

---

## 四、给 Claude Code / Codex CLI 的一键交接启动词（直接复制使用）

```text
请先临时拉取 https://github.com/jiang0828-cpu/juanwenjun_bookhouse.git 最新 main 分支，阅读其中的 HANDOFF.md 和 PROJECT_HANDBOOK.md，接手「文隽书屋」的连载更新与运维：
1. 严格在刚拉取的最新 main 基础上修改，遵守笔名铁律、scan 去 AI 味校验、全量单测、说明文档同步和 auto-cycle 流程。
2. 完成后提交到临时仓库并给出同步推送与自动清理删除临时目录的一键指令。
```
