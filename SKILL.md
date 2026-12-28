---
name: video-to-illustrated-note
description: 把视频（本地 mp4/mov，或小红书/短视频分享链接）转成带关键帧配图的中文图文稿：先用内置转写拿到带时间戳的逐句文本，按停顿语义分段，每段配一张该段中点的画面关键帧，成品必存为 Markdown 图文稿（.md 是唯一成品格式，HTML 为派生预览）。当用户说「把这个视频转成图文」「视频转口播稿」「把视频整理成带配图的文章」「视频笔记转文字稿加截图」「这条链接的视频转成图文」时使用。产出是可阅读、可发布的图文文档，不是卡片图。
license: MIT
displayName: 视频转图文稿
version: 1.3.2
agent_created: true
metadata:
  displayName: 视频转图文稿
  version: 1.3.2
  description_zh: 视频（本地文件或分享链接）→ 带时间戳逐句转写 → 语义分段 → 每段配关键帧 → 校订后保存为 Markdown 图文稿（含要点速览表、画面图注、每段「本段重点」引用块），可派生单文件 HTML 预览。v1.3.1：高光句不再单独提炼，改为在正文原文里用 <mark> 黄色高亮（md_to_html.py 支持渲染）；本段重点用引用块呈现。v1.2.0 批量模式沿用：links.json 分波无人值守跑机器活，专名词典程序替换 + OCR 自动图注 + 成品落盘后自动删原片，助手只抽查补导读与重点，省 token 省磁盘。v1.3.2：交付改为自包含目录（成稿/<标题>/ 内含 md 与 frames/），只保留被引用的关键帧（实测省 82% 体积），新增 tidy_note.py 整理旧稿与 --copy-frames 自包含参数。
---

# 视频转图文稿

把一条视频转成「按时间戳分段 + 每段配画面关键帧」的中文图文稿。**Markdown 是唯一成品格式**：校订完成后的图文稿必须保存为 `.md` 文件（默认放 `成稿/` 目录），HTML 只是用 `scripts/md_to_html.py` 从 MD 派生的预览，不做手工维护；需要小红书竖版卡片图时，**默认用 `scripts/html_to_cards.py` 把派生 HTML 原样分页**成 1080×1440 卡片（内容与格式 100% 保留：时间戳/关键帧/图注/本段重点/黄色高光/表格；按块边界分页不硬切，唯一调整是竖屏大图限高等比缩小）。用户明确要「重新提炼排版的卡片」时才交给 `xhs-purple-card`。

## 何时使用

- 「把这个视频转成图文」「视频转口播稿」「把视频整理成带配图的文档」
- 「这条小红书链接的视频，帮我转成图文」
- 已有视频要存档成文稿、要提炼口播观点、要拿画面核对专名

不适用：只想要视频剪辑；只想把已有长文排成卡片（那是 `xhs-purple-card` / `xhs-text-card`）。

## 核心原则

1. **音频转写一律用内置 `AudioTranscribe`**：先用 ToolSearch 查 `AudioTranscribe`，再用 DeferExecuteTool 调用，参数只有 `filePath`。不要依赖 `faster-whisper` / `opencv` / `ffmpeg`——本机通常没装，装了也容易与 PyAV 冲突。
2. **抽帧用 macOS 自带 Swift + AVFoundation**（`scripts/extract_frames.swift`），零依赖。
3. **专有名词必须对照画面核对**，不能只信转写。语音识别会把品牌名、型号、英文听错（真实案例：质谱→智谱、西语科技→稀宇科技、街悦星辰→阶跃星辰、Webbody→WorkBuddy、v四 pro→V4 Pro）。已抓到的误识别固化在 `scripts/terms_dict.json`，由 build_note.py `--dict` 程序化替换；词典只收实跑中真正出现过的误识别，避免误伤。
4. **保留时间戳**，让读者能对回原视频；每段配一张该段中点附近的画面。
5. **批量跑知识库时走批量模式**（见文末）：机器活脚本全包，助手不逐条读稿看图，只抽查 + 补「要点速览」；原视频 mp4 是中间素材，成品落盘校验后**立即删除**（INDEX 里留原始链接，需要时可重下）。

## 工作流程

### 第 1 步：拿到视频文件

本地视频直接跳到第 2 步。分享链接（小红书等）按下面走：

```bash
curl -sL -m 20 -A "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1" "<短链>" -o /tmp/note.html -w "%{http_code} %{url_effective}\n"
```

在返回 HTML 里找 `noteData` 的 JSON：`noteData.video.media.stream.h264[0].masterUrl` 是视频直链，同一份还能拿到标题、作者、话题。再带 `Referer: https://www.xiaohongshu.com/` 用 `curl -sL` 下载到 `素材/原视频.mp4`。细节见 `references/xhs-link.md`。

### 第 2 步：抽关键帧

```bash
swift scripts/extract_frames.swift "素材/原视频.mp4" "素材/frames" 4.0 720
# 参数：视频路径、帧输出目录、抽帧间隔秒（默认 4.0）、最大宽度（默认 720）
```

命名 `f_<序号3位>_<秒数4位>.jpg`，供第 4 步按时间匹配。

### 第 3 步：转写音频

用 `AudioTranscribe` 转整段视频（mp4 可直接转）。返回形如：

```
[0:0.120,0:4.230,0]  Workbody很好用，但是呢，它搭载的十几个模型到底该怎么选？
[0:4.230,0:9.270,0]  刚接触的时候还是很傻眼…
```

格式为 `[开始,结束,说话人]  文本`，时间是 `分:秒.毫秒`。把原始输出原样存成 `素材/transcript.txt`。

### 第 4 步：分段 + 配帧 + 出稿

```bash
python3 scripts/build_note.py "素材/transcript.txt" \
  --frames "素材/frames" \
  --title "视频标题" \
  --source "原视频.mp4" \
  --duration "04:12" \
  --copy-frames \
  -o "素材/原视频_转稿"
```

脚本做的事：按停顿（≥1.2s）或单段超长（≥25s）合并成段 → 每段取中点时间对应最近帧 → 写 Markdown：

```
# 视频标题 · 口播稿

> 来源视频：`xxx.mp4`　时长 04:12　转写 AudioTranscribe

## 1. 00:00–00:28

![关键帧 1](frames/f_001_0014.jpg)

（这一段的口播文字）
```

可选参数：

- `--gap 1.2`（停顿阈值）、`--max-len 25`（单段最长秒数）、`--title` 默认取输出目录名
- `--dict scripts/terms_dict.json`：专名词典程序替换（批量模式必开，替换计数会打印，替换后仍按 watch 清单抽查）
- `--ocr <ocr输出>`：ocr_frames.swift 的 OCR 结果，给每张插图自动写「画面：」图注（无文字的纯人像帧落「口播/讲解画面」），助手不再逐张看图
- `--frame-every N`：每 N 段插 1 帧（默认 1）。纯口播/白板视频设 2-3，关键帧磁盘占用直接减半
- **`--copy-frames`（自包含，单条模式必开）**：只把实际被引用的帧拷进 `<输出目录>/frames/`，并删掉该目录里未被引用的旧帧。不开启时会按 `os.path.relpath` 引用外部帧目录，多篇稿子共用 `成稿/frames/` 会互相覆盖——这是必须避免的。

### 第 5 步：校订并保存成品 MD（必做，不要跳过）

逐段对着 frames 里的图核对，重点改：

- **品牌与型号**：智谱 GLM、DeepSeek V4.1 Flash、小米 MiMo、Kimi K3.1-Pro、阶跃星辰 Step-5、MiniMax / 稀宇、混元4
- **英文与数字**：token、Flash、Pro、倍率（0.08x 这类）
- **同音错字**：轮波→轮播、干特图→甘特图、仕图→视图、证文→正文、摘药→摘要、Scale→Skill、Codex、Obsidian

只订正专名和明显错字，保留口播原意；口语词（嗯、呢、然后）可按需清理，但不要改写成书面摘要——用户要的是逐字稿。

校订完成后，把第 4 步的草稿升级为**成品 MD**，并按下面的**自包含目录**规则落到交付目录（默认 `成稿/`）。

**自包含目录是硬要求**（v1.3.2）：一篇笔记 = 一个目录，MD 与它引用的图片同目录，整个目录拷走即可用，不依赖外部文件夹。

```
成稿/<标题>/
    <标题>_口播稿.md          ← 主交付
    frames/f_*.jpg            ← 只含本文引用的帧（实测 17 张 / 2.4MB，而非全部抽帧 99 张 / 14MB）
    transcript_原始转写.txt   ← 可选，便于复查
    <标题>.html               ← 可选，md_to_html 派生
```

单条手动跑时若用了 `--copy-frames`，第 4 步产出的目录已经自包含，把校订后的 MD 写回同一目录即可。**不要把 MD 零散放在 `成稿/` 根目录再共用一个 `成稿/frames/`**——多篇会互相覆盖，且搬运时必然漏图。

已存在的不规范旧稿用 `scripts/tidy_note.py` 整理：

```bash
python3 scripts/tidy_note.py "成稿/某某_口播稿.md"           # 预演，只报告不修改
python3 scripts/tidy_note.py "成稿/某某_口播稿.md" --apply   # 建目录、搬 MD 与引用图、删多余帧
python3 scripts/tidy_note.py "成稿/" --scan                  # 扫描整目录冗余帧总量
```

成品 MD 结构固定为：

```
# 标题 · 口播稿
> 来源视频 / 时长 / 转写工具 / 关键帧数 / 原作者与笔记名
## 要点速览（导读，非口播原文）
  核心心智一段 + 要点表格（| # | 打法 | 一句话做法 |）+ 收尾观点
## 1. MM:SS–MM:SS
![关键帧 N](frames/f_xxx.jpg)
> 画面：这一帧实际是什么（一行图注，校订时对着图写，帮助读者理解截图）
> **本段重点**：这一段在讲什么（一句话，让扫读的人不用读全文就 get 到核心）
（该段正文，其中最值得记住的原句用 <mark>原句</mark> 包起来高亮）
```

要点速览必须标注「导读，非口播原文」，避免读者把摘要当逐字稿；每条正文段的图都要有「画面：」图注；**每段必备「本段重点」引用块**（`> **本段重点**：…`，放在图注之后、正文之前）。**口播高光不单独提炼**（跟正文重复、啰嗦），改为在正文原文里把那句金句用 `<mark>…</mark>` 包住——`md_to_html.py` 会渲染成黄色高亮；高光必须是口播原文里真实存在的连续子句（可删冗余语气词，不可改写）。

### 第 5.5 步（可选）：派生 HTML 预览

```bash
python3 scripts/md_to_html.py "成稿/xxx_口播稿.md" -o "outputs/xxx_视频图文稿.html"
```

单文件离线可看（图片内嵌 base64）。**HTML 永远从成品 MD 派生**，不要在 HTML 上手工改内容；要改就改 MD 再重跑。

### 第 6 步（可选）：出卡片

需要小红书竖版卡片时，把定稿正文交给 `xhs-purple-card`：先写 `content.json`（含 `title/subtitle/lead/pages`），再跑它的 `scripts/render_cards.py` 出 1080×1440 图。

## 批量模式（账号知识库，v1.2.0 新增）

批量把整个账号的视频笔记转成知识库时用。核心思想：**机器活脚本全包、助手只抽查补导读**，把单条 token 消耗从 10-20K 压到 5-8K，同时原片用完即删（磁盘从 ~10GB 降到 ~3-5GB）。

**前置：links.json 清单**。用浏览器（登录态）滚动博主主页收集，结构为 `{"meta":{...},"notes":[{"id","type":"视频","title","status"}]}`，存到 `素材/<博主名>主页/links.json`。status 流转：`pending → prepared → transcribed → drafted → done`，done 自动跳过、崩了重跑即断点续跑。

**xsec_token 时效坑**：主页收集的链接带 xsec_token，几分钟就过期；匿名直接抓 `/explore/<id>` 只有 notFoundPage 空壳。所以**分波跑**（每波 15-20 条）：

1. **取波**：浏览器重滚主页，把本波 pending 条目的新鲜链接存成 `wave.json`（`{"<id>": "<链接>"}`）。
2. **prepare**：`python3 scripts/batch_video.py --links <links.json> --dir <工作区> --stage prepare --wave wave.json --limit 15`——逐条抓页面取视频流地址、下载 mp4 到 `素材/原视频_转稿/<id>.mp4`、抽帧到 `素材/frames_<id>/`（纯口播加 `--interval 8`）。全程脚本，不占对话 token。
3. **转写**：`--stage transcribe-list` 列出待转写 mp4，助手逐条调内置 `AudioTranscribe`，结果存 `素材/transcript_<id>.txt`。转写是唯一必须助手做的环节，但不读稿不占 token；长回放（>30min）单独放一波夜间跑。
4. **assemble**：`--stage assemble`——每条自动：frames 拷入 `成稿/<标题>/frames/` → swift OCR 全部帧 → build_note 带 `--dict --ocr --frame-every 2` 出骨架稿 → 转写原稿归档 → **删除原 mp4** → status 置 drafted。
5. **抽查 + 补导读与重点**：助手按波抽查骨架稿（重点看词典 watch 清单的专名上下文、OCR 图注是否离谱），统一补写每条「要点速览」、每段「本段重点」引用块和正文内 `<mark>` 高光（v1.3.1 起为成品必备），然后把 status 改 done。每波只读摘要级内容，token 摊薄约一半。

每波跑完用 `--stage status` 看进度；全部 done 后生成/更新 `INDEX.md` 索引表（标题/类型/日期/点赞/话题/原链接）。

## 输出物

| 文件 | 说明 |
|---|---|
| `成稿/<标题>/<标题>_口播稿.md` | **主交付（唯一成品格式）**：校订成品 Markdown，含要点速览表、时间戳分段、每段关键帧与「画面：」图注、逐字正文 |
| `成稿/<标题>/frames/f_*.jpg` | 关键帧，**只含本文引用的帧**，与 MD 同目录，整个 `<标题>/` 目录可独立归档搬运 |
| `成稿/<标题>/transcript_原始转写.txt` | 原始转写，便于复查 |
| `outputs/<视频名>_图文稿.html` | 可选预览，由 `md_to_html.py` 从成品 MD 派生，不手工维护（单文件内嵌图片，可单独分发） |

注意：

1. **原视频 mp4 不是输出物**，是中间素材——assemble 成功后自动删除（批量模式），单条手动跑时校订验收后也应删掉。
2. **`素材/` 可用完即弃**：note.json、ocr 文本、完整 transcript、抽帧目录 `frames_<id>/` 都在这里，成品落盘并校验后即可清理。
3. **只保留被引用的帧**：抽帧是「多抽备用」，成稿只需要每段一张。实测一篇 6 分钟视频抽 99 帧共 13.5MB，实际引用 17 帧仅 2.3MB，**多余帧占 82%**。`--copy-frames`（单条）与 assemble（批量）都会自动只留引用帧；漏做时用 `tidy_note.py` 补。

## 常见问题

- **MD 拷到别处后图片全部加载失败**：MD 里是相对路径引用，图片本体在同目录的 `frames/`。只有整个 `<标题>/` 目录一起搬才不会坏。要单文件分发就用 `md_to_html.py` 派生 HTML（图片 base64 内嵌，3MB 左右，双击即看）。
- **`成稿/frames/` 越来越大、越攒越乱**：这是旧版平铺结构的遗留。跑 `tidy_note.py --scan` 看冗余总量，再逐篇 `--apply` 拆成自包含目录。
- **转写大段重复或漏句**：BGM 太响或人声过小。先确认音轨正常，必要时让用户重录，不要硬编。
- **抽帧全黑或错位**：脚本已处理旋转；若仍异常，改用 2 秒加密抽帧（可变帧率视频常见）。
- **视频超 1GB 或 5 小时**：`AudioTranscribe` 不收，先用 QuickTime 或 `avconvert` 切段。
- **抓不到视频直链**：小红书页面结构会变，退回让用户在客户端保存视频，再走本地文件路径。
