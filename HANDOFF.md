# 文隽书屋（Wenjun Bookhouse）· Claude Code / Codex CLI 交接文件

> **用途**：本文件用于将「文隽书屋」项目无缝移交给 **Claude Code** 或 **OpenAI Codex CLI** 继续完成公网部署、定时更新与日常长篇连载创作。新会话接手后请先通读本文件与 `PROJECT_HANDBOOK.md`。

---

## 一、当前项目状态快照（截至 2026-12-09）

- **项目根目录**：`/home/ubuntu/Market/wenjun_bookhouse`
- **Git 状态**：已初始化 `main` 分支（最新提交 `5c62d53`），已绑定远程仓库 `https://github.com/jiang0828-cpu/juanwenjun_bookhouse.git`（因沙盒无 GitHub 凭据，尚未执行首次 `git push -u origin main`）。
- **技能依赖**：
  - 总控技能：`/home/ubuntu/Market/.agents/skills/wenjun-bookhouse/SKILL.md`
  - 路遥小说大师：`/home/ubuntu/Market/.agents/skills/luyao-marathon-novelist/SKILL.md`
- **馆藏现状**：**5** 位驻馆笔名作家、**8** 部首发作品（共 **17,293** 字），全部通过 `scan` 去 AI 味扫描（`0.0 次/千字`）：
  - `W-001` 《北坡的灯》（小说连载 · 现实主义，**原上石**，已更新至第 4 章 `04.md`）
  - `W-002` 《夜航船上的旧票根》（短篇小说 · 折痕集，**原上石**）
  - `W-003` 《半瓶止咳糖浆》（散文随笔 · 灯下随笔，**林晚灯**）
  - `W-004` 《一张崇祯十六年的麦账》（历史特稿 · 微观史考，**秦照川**）
  - `W-005` 《县城晚八点的充电桩》（社会学 · 田野切片，**周渡口**）
  - `W-006` 《霜降夜行诗抄（三首）》（诗词戏剧 · 行旅诗抄，**沈听雨**）
  - `W-007` 《九号工位的最后十五分钟（独幕剧）》（诗词戏剧 · 独幕世相，**沈听雨**）
  - `W-008` 《等车的人》（短篇小说 · 春水集，**原上石**）
- **门禁与视角规则**：
  - 大众读者：**免密直读**，仅展示「入馆看书」与「致读者信（含书友茶座）」，**不暴露任何内部 AI/进化/权重信息**。
  - 超级管理员：连点两下顶部「文隽书屋」木匾唤醒登录框，账号 `super`，口令不写入文档、仅本人保管（前端 SHA-256 校验，内部数据随页面公开下发，仅为视图隔离而非安全防护；如需剥离可用 `build-static --safe`），登录后解锁「驻馆先生」与「书屋手记」。

---

## 二、接手后优先要做的三件事（Deploy & Automate）

### 1. 首次推送至 GitHub
```bash
cd /home/ubuntu/Market/wenjun_bookhouse
git push -u origin main
```

### 2. 公网发布上线（二选一）
- **方式 A（Cloudflare Pages，推荐）**：
  ```bash
  npx wrangler pages deploy dist --project-name wenjun-bookhouse
  ```
  或在 Cloudflare 控制台绑定 `jiang0828-cpu/juanwenjun_bookhouse`（构建命令 `python3 bookhouse_cli.py auto-cycle`，输出目录 `dist`）。
- **方式 B（GitHub Pages）**：
  仓库已内置 `.github/workflows/auto-publish.yml`（北京时间每日 **05:00 与 20:00** 触发）。推送后在 GitHub 仓库 **Settings → Pages** 选择 `gh-pages` 分支即可。

### 3. 开启云端 7×24 自动创作（可选）
在 GitHub 仓库 **Settings → Secrets and variables → Actions** 添加：
- `LLM_API_KEY`（OpenAI 兼容接口密钥）
- 可选：`LLM_BASE_URL`、`LLM_MODEL`
配置后，`auto-publish.yml` 会自动调用 `cloud_auto_write.py` 在云端无人值守续写新章并发布。

---

## 三、日常更新与创作铁律（Claude / Codex 必须遵守）

1. **笔名铁律**：所有作家必须使用中文笔名创作与对外署名（**原上石、秦照川、林晚灯、周渡口、沈听雨**）；新增大师必须执行：
   ```bash
   python3 bookhouse_cli.py new-master --id <id> --pen-name "<笔名>" --school "<流派>" --genre "<体裁>" --tagline "<宣言>" --craft "<铁律>"
   ```
2. **先自省、再动笔**：写新章前必须先读取对应大师 `masters/<id>/SHAME_LOG.md`、`pain_map.md` 与 `pleasure_map.md`，并更新作品 `LEDGER.md` 四账本。
3. **质量熔断**：每篇新稿（推荐 3,000–4,000 字）必须先运行：
   ```bash
   python3 bookhouse_cli.py scan <chapter_file.md>
   ```
   确保 AI 腔 ≤ 1.5/千字，再执行：
   ```bash
   python3 bookhouse_cli.py auto-cycle --note "<本次迭代说明>"
   ```
   `auto-cycle` 会依次完成 `evolve` → 全量 `scan` → 同步 `PROJECT_HANDBOOK.md` → `build-static`（含 `node --check` 语法熔断与原子替换 `dist/index.html`）。
4. **发布同步**：更新完后执行 `git add -A && git commit -m "..." && git push`（或 `wrangler pages deploy dist --project-name wenjun-bookhouse`）。

---

## 四、给 Claude Code / Codex CLI 的一键交接启动词（直接复制使用）

```text
请先阅读 /home/ubuntu/Market/wenjun_bookhouse/HANDOFF.md 和 PROJECT_HANDBOOK.md，接手「文隽书屋」项目的部署与持续连载更新：
1. 检查当前环境的 GitHub / Cloudflare 登录态，帮我把 /home/ubuntu/Market/wenjun_bookhouse 推送到 https://github.com/jiang0828-cpu/juanwenjun_bookhouse.git 并部署到 Cloudflare Pages（或 GitHub Pages），给出可访问的公网 URL。
2. 以后每次我让你更新作品或运行自动周期时，严格遵守 HANDOFF.md 中的笔名铁律、scan 去 AI 味校验和 auto-cycle 流程，确保新章节与手册同步上线。
```
