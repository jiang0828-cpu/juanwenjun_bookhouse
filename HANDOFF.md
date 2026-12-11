# 文隽书屋（Wenjun Bookhouse）· Claude Code / Codex CLI 交接文件

> **用途**：新会话接手「文隽书屋」的日常连载、更新与运维时，先通读本文件与 `PROJECT_HANDBOOK.md`。

---

## 一、当前项目状态快照（截至 2026-12-12 · v3.41）

- **权威源（以它为准）**：GitHub 公开仓库 `https://github.com/jiang0828-cpu/juanwenjun_bookhouse`（`main` 分支）。GitHub Actions 机器人会定时提交，任何修改前先拉取最新 `origin/main`。
- **四端协同工作区**：
  - **云端 AI 开发台（`13.214.60.169`）**：采用**临时下拉模式**（拉取至 `/home/ubuntu/Market/_tmp_juanwenjun_bookhouse` 并软链 `/home/ubuntu/Market/juanwenjun_bookhouse` 供 `cloud` 远程拉取，修改提交并推送后**自动删除临时目录**，不留陈旧副本）。
  - **本地 Windows 发布端**：`C:\Users\admin\juanwenjun_bookhouse`（保管 GitHub 推送凭据，从 `cloud` 拉取线性提交后推送 `origin/main`）。
- **技能依赖**：`.agents/skills/wenjun-bookhouse/SKILL.md` 与 `.agents/skills/luyao-marathon-novelist/SKILL.md`。
- **线上地址**：

| 地址 | 角色 | 更新方式 |
| :--- | :--- | :--- |
| `https://book.trialmatch.xin` | **主站**（阿里云服务器，已备案，HTTPS 自动续期 + Nginx 反代 `/api/` 至 `127.0.0.1:8781`） | 服务器 cron 每 10 分钟拉取 `main`（`feedback_server.py` 变更自动重启服务）；馆长书架修改与读者反馈通过 SQLite 秒级直存生效 |
| `https://jiang0828-cpu.github.io/juanwenjun_bookhouse/` | 备用站（纯静态） | Actions 发布到 `gh-pages` 分支 |
| `https://gitee.com/xinghancanlan2026/juanwenjun_bookhouse` | Gitee 私有镜像备份 | Actions `Mirror to Gitee` 在 push / 自动发布后全分支自动同步 |

- **馆藏现状**：**12** 位驻馆笔名作家、**17** 部作品（其中 **13** 部在架、**4** 部典藏停更，实时节数与字数以 `PROJECT_HANDBOOK.md` 自动快照为准）：
  - `W-017` 《栖云镇守夜规条》（小说连载 · 民俗悬疑，**青灯客**，中式民俗 + 规则怪谈/轻悬疑五卷 46 章长篇连载，全书蓝图见 `works/W-017_qiyun-night-rules/BLUEPRINT.md`，已首发试写前 3 章共 1.32 万字，配水墨夜雨古祠红线专属书封）
  - `W-016` 《暮色过江》（小说连载 · 都市言情，**阑珊**，四卷 36 章架构总纲见 `works/W-016_dusk-crosses-river/BLUEPRINT.md`，当前首发试写前 5 章共 1.97 万字完整第一单元，配水墨江岸红砖露台专属书封，`auto_write` 已锁定关闭待馆长确认后按任务续更）
  - `W-015` 《折痕集》（短篇小说 · 折痕集，**怀砚**，往事旧闻与历史见闻独立短篇小说总集，已开启 `anthology` 定期自动更新，首发三篇不同年代主题新作，配水墨雨窗煤油灯折纸专属书封）
  - `W-014` 《春水集》（短篇小说 · 浪漫主义，**晚舟**，独立短篇小说总集，已开启 `anthology` 定期自动更新，首发三篇不同主题新作，配水墨桃花夜舟专属书封）
  - `W-013` 《他们这样活着》（社会观察 · 世界见闻，**履尘**，50 节在架完结，《人为什么这样活》五书系第一册，冰岛/日本/印度/阿根廷/肯尼亚/德国六国六卷、每国 8 篇 4–5 万字深描，全书约 27.9 万字，配专属水墨夜路书封；五书系总纲见 `masters/social-practice/SERIES_CHARTER.md`）
  - `W-012` 《庄子夜讲：从困局到逍遥》（心性哲思 · 古典哲思，**知止**，在架连载）
  - `W-011` 《世间觉：重走两千五百年的思想之路》（心性哲思 · 佛学与觉察，**知止**，10 节在架完结，配水墨夜窗专属书封与一章一偈 8 幅圆窗禅意插画）
  - `W-001` 《北坡的灯》（小说连载 · 现实主义，**石耕**，已配置 `story_bible`，在架连载）
  - `W-009` 《街角》（文摘杂志 · 街角，**市声斋主** 主编，六大跨界栏目轮换，在架连载）
  - `W-010` 《那年夏末的绿皮车》（短篇小说 · 春水集，**石耕**，在架连载）
  - `W-008` 《等车的人》（短篇小说 · 春水集，**石耕**，在架连载）
  - `W-002` 《夜航船上的旧票根》（短篇小说 · 折痕集，**石耕**，在架连载）
  - `W-003` 《半瓶止咳糖浆》（散文随笔 · 灯下随笔，**负暄**，在架连载）
  - 典藏下架停更 4 部：`W-004` 《一张崇祯十六年的麦账》（**兰台旧吏**）、`W-005` 《县城晚八点的充电桩》（**问津人**）、`W-006` 《霜降夜行诗抄（三首）》（**弦外生**）、`W-007` 《九号工位的最后十五分钟（独幕剧）》（**弦外生**）
- **门禁、馆长后台与免 GitHub 直存规则**：
  - 大众读者：**免密直读**，仅展示「进屋读书」与「致读者信（含书友茶座）」，支持整书/单章双模式分享与极简宣纸二维码海报生成。
  - 超级管理员：连点两下顶部「文隽书屋」木匾唤醒登录框，账号 `super`（口令不写入文档、仅本人保管），登录时自动向后端 `/api/admin/login` 换取 HMAC 签名会话令牌，解锁**「驻馆先生」「书屋管理」「书屋手记」**。
  - **书屋管理直连生效（v3.37）**：书架分类/合集支持行内输入框与「确认 / 取消」直接操作（无浏览器 `prompt/confirm` 弹窗）；修改陈列、主推、上下架、停更、角标或分类后，直接点**「确认保存（立即生效）」**即可通过 `POST /api/curation` 存入主站 SQLite（`/var/lib/wenjun_bookhouse/feedback.db`），全站读者刷新即刻生效，**全程无需打开或登录 GitHub**。
- **云端续写与反馈进化双闭环已开启**：
  - 每日定时：北京时间 `05:07` / `20:07` GitHub Actions 错峰运行（配半日防重 `LLM_SLOT_DEDUP` + 阿里云 `05:25` / `20:25` 看门狗 `deploy/trigger_auto_publish.py` 自动补触发）。
  - 公网反馈与书架回拉：主站 `deploy/feedback_server.py` 持久化收集读者反馈（`/api/feedback`）与馆长书架配置（`/api/curation`）；定时任务首先运行 `feedback_evolve.py` 自动从主站同步最新 `curation.json` 并对读者反馈执行章节精修（含历史备份与 AI 腔熔断）与先生档案进化，随后运行 `cloud_auto_write.py` 续写新章（每部每天 ≤2 章、全站每天 ≤20 章）。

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

1. **笔名铁律**：所有作家必须使用中文笔名创作与对外署名（**石耕、兰台旧吏、负暄、问津人、弦外生、市声斋主、知止、履尘、晚舟、怀砚、阑珊、青灯客**）；新增大师必须执行：
   ```bash
   python3 bookhouse_cli.py new-master --id <id> --pen-name "<笔名>" --school "<流派>" --genre "<体裁>" --tagline "<宣言>" --craft "<铁律>"
   ```
2. **先自省、再动笔**：写新章前必须先读取对应大师 `masters/<id>/MASTER_SOUL.md`、`SHAME_LOG.md`、`pain_map.md` 与 `pleasure_map.md`，并更新作品 `LEDGER.md` 四账本。
3. **质量熔断**：每篇新稿必须先运行：
   ```bash
   python3 bookhouse_cli.py scan <chapter_file.md>
   ```
   确保 AI 腔 ≤ 1.5/千字，再执行：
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
