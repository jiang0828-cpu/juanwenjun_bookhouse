# 文隽书屋（Wenjun Bookhouse）· Claude Code / Codex CLI 交接文件

> **用途**：新会话接手「文隽书屋」的日常连载、更新与运维时，先通读本文件与 `PROJECT_HANDBOOK.md`。

---

## 一、当前项目状态快照（截至 2026-12-10）

- **权威源（以它为准）**：GitHub 公开仓库 `https://github.com/jiang0828-cpu/juanwenjun_bookhouse`（`main` 分支）。GitHub Actions 机器人会定时提交，本地修改前先 `git pull`。
- **本地工作区**：`E:\AI\Harness\02【生活统筹】\05我的理想国（兴趣爱好）\04皆以文书（写作／自然流淌）\01【文隽书屋】AI阅读写作\文隽书屋_部署工作区\wenjun_bookhouse`（Windows + PowerShell）。
- **原始交付包（只读存档）**：同级目录 `文隽书屋_全量源码与技能交付包 20261210\`，其中仍含旧版文档；不要再在里面修改。
- **技能依赖**：交付包内 `.agents/skills/wenjun-bookhouse/SKILL.md` 与 `.agents/skills/luyao-marathon-novelist/SKILL.md`。
- **线上地址**：

| 地址 | 角色 | 更新方式 |
| :--- | :--- | :--- |
| `https://book.trialmatch.xin` | **主站**（阿里云服务器，已备案，HTTPS 证书 certbot 自动续期） | 服务器 cron 每 10 分钟从 GitHub 拉取 `main` |
| `https://jiang0828-cpu.github.io/juanwenjun_bookhouse/` | 备用站 | Actions 发布到 `gh-pages` 分支 |
| `https://gitee.com/xinghancanlan2026/juanwenjun_bookhouse` | Gitee 私有镜像备份 | Actions `Mirror to Gitee` 在 push / 自动发布后全分支自动同步 |

- **馆藏现状**：**6** 位驻馆笔名作家、**9** 部作品（共 **33** 节 / **52,821** 字；其中 **5** 部在架续写、**4** 部暂下架停更，实时数字以 `PROJECT_HANDBOOK.md` 自动快照为准）：
  - `W-001` 《北坡的灯》（小说连载 · 现实主义，**石耕**，已更新至第 10 章 `10.md`，已配置 `story_bible`）
  - `W-002` 《夜航船上的旧票根》（短篇小说 · 折痕集，**石耕**）
  - `W-003` 《半瓶止咳糖浆》（散文随笔 · 灯下随笔，**负暄**）
  - `W-008` 《等车的人》（短篇小说 · 春水集，**石耕**）
  - `W-009` 《街角》（文摘杂志 · 街角，**市声斋主**，含 `magazine.json` 栏目轮换）
  - 暂下架停更 4 部：`W-004` 《一张崇祯十六年的麦账》（**兰台旧吏**）、`W-005` 《县城晚八点的充电桩》（**问津人**）、`W-006` 《霜降夜行诗抄（三首）》（**弦外生**）、`W-007` 《九号工位的最后十五分钟（独幕剧）》（**弦外生**）
- **门禁与视角规则**：
  - 大众读者：**免密直读**，仅展示「进屋读书」与「致读者信（含书友茶座）」。
  - 超级管理员：连点两下顶部「文隽书屋」木匾唤醒登录框，账号 `super`，口令不写入文档、仅本人保管（前端 SHA-256 校验，内部数据随页面公开下发，仅为视图隔离而非安全防护；如需剥离可用 `build-static --safe`），登录后解锁「驻馆先生」与「书屋手记」。
- **云端续写已开启**（2026-12-10）：主接口 DeepSeek（`LLM_*`），可选备用接口（`LLM_FALLBACK_*`，当前未配置），全部作品早晚更新，每部每天 1–2 章、全站每天最多 10 章，详见手册「每日定时更新」；生成记录见 `cloud_write_log.json`。
- **尚未开启**：公网读者反馈入库（静态站 `/api/feedback` 返回 404，反馈只存读者本机浏览器）。

---

## 二、发布链路（已全部打通）

```text
本地 / 机器人提交 → GitHub main
   ├─ GitHub Actions（push 触发 + 北京时间每日 05:00 / 20:00）
   │     cloud_auto_write.py（有 LLM_API_KEY 才续写）→ auto-cycle → 提交回 main → 发布 gh-pages
   └─ 阿里云服务器 cron（每 10 分钟）git fetch + reset → nginx 直接托管 dist/
```

- 服务器部署脚本：`deploy/setup_book_site.sh`（新增 nginx 站点、定时同步、可选 HTTPS；只新增文件，可回滚）。
- 服务器同步日志：`/var/log/wenjun_book_sync.log`；代码目录：`/var/www/wenjun_bookhouse`。**不要在服务器上直接改文件**，会被下一次同步覆盖。
- Vercel 项目已于 2026-12-10 删除；`wrangler.toml` 为旧 Cloudflare 配置，当前未使用。

---

## 三、日常更新与创作铁律（Claude / Codex 必须遵守）

1. **笔名铁律**：所有作家必须使用中文笔名创作与对外署名（**石耕、兰台旧吏、负暄、问津人、弦外生、市声斋主、知止**）；新增大师必须执行：
   ```bash
   python bookhouse_cli.py new-master --id <id> --pen-name "<笔名>" --school "<流派>" --genre "<体裁>" --tagline "<宣言>" --craft "<铁律>"
   ```
2. **先自省、再动笔**：写新章前必须先读取对应大师 `masters/<id>/SHAME_LOG.md`、`pain_map.md` 与 `pleasure_map.md`，并更新作品 `LEDGER.md` 四账本。
3. **质量熔断**：每篇新稿（推荐 3,000–4,000 字）必须先运行：
   ```bash
   python bookhouse_cli.py scan <chapter_file.md>
   ```
   确保 AI 腔 ≤ 1.5/千字，再执行：
   ```bash
   python bookhouse_cli.py auto-cycle --note "<本次迭代说明>"
   ```
   `auto-cycle` 会依次完成 `evolve` → 全量 `scan` → 同步 `PROJECT_HANDBOOK.md` → `build-static`（含 `node --check` 语法熔断与原子替换 `dist/index.html`）。
4. **发布同步（四端标准流程）**：
   - 若在云端 AI 服务器（`13.214.60.169`）修改：先 `git fetch origin && git rebase origin/main`，跑完单测与 `auto-cycle` 后本地 `git commit`；随后在本地 Windows 执行 `git fetch cloud main; git reset --hard cloud/main; git push origin main` 一键无冲突推送。
   - 若直接修改了任意章节语句、标题或按语：`auto-cycle`（以及 GitHub Actions 的 `push` 自动任务）会通过 `.doc_sync_state.json` 自动识别变更的章节/字数并实时同步到 `PROJECT_HANDBOOK.md` 与线上「书屋手记」。
5. **测试**：改动代码后运行 `python3 -m unittest discover -s tests`。

---

## 四、给 Claude Code / Codex CLI 的一键交接启动词（直接复制使用）

```text
请先阅读本地工作区 wenjun_bookhouse 下的 HANDOFF.md 和 PROJECT_HANDBOOK.md，接手「文隽书屋」的连载更新与运维：
1. 先 git pull 同步 GitHub main（以它为准），再动手。
2. 更新作品或运行自动周期时，严格遵守 HANDOFF.md 中的笔名铁律、scan 去 AI 味校验和 auto-cycle 流程；完成后 git push，并确认 https://book.trialmatch.xin 在 10 分钟内同步。
```
