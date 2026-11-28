# 架构

## 设计目标

1. **一个 TOML = 一次合成**，代码里没有具体字体名；
2. **冻结、UI/Mono 变体与 hinting 在换字体后仍然可用**，因为它们操作的是「合并前的 override」与「合并后的成品」，与字体身份无关；
   **多 base × 多 override 组合**只决定「用哪两份字体入流水线」，不影响各阶段；
3. **可离线测试**：不依赖下载真实字体也能验证合并、冻结、命名、校验；
4. **失败要响**：宁可构建失败，也不发布一个名字错、字重错、feature 没冻住的字体。

## 项目结构

```tree
src/fontmgever/
  cli.py            命令行入口：doctor / plan / check-upstream / build / package
  config.py         TOML → 强类型配置 + 占位符检查
  upstream.py       GitHub Releases 客户端（stdlib）
  fetch.py          下载、sha256 校验、7z/zip 解包、basename 匹配
  fontio.py         载入、CFF→TTF、UPEM 缩放、去 hint、subset
  freeze.py         bake / promote / drop（GSUB 重写）
  merge.py          fontTools merge + 垂直度量
  variants.py       UI / Mono 风格变体（引号边距、行距、2:1 半角化）
  naming.py         name 表、RIBBI / typographic 命名、OS/2
  hint.py           ttfautohint 封装
  verify.py         发布前硬校验
  build.py          单组合 × 变体 × 字重编排
  package.py        7z / sha256 / release notes（按组合、变体分组）
  state.py          上游状态 diff
tests/              合成字体 fixture，离线跑完整流水线
configs/            本仓库的 TOML 合成配置
docs/               架构、配置、先例分析、发布说明
.github/workflows/  ci / watch-upstream / build
```

## 流水线

```
              ┌────────────┐
  config.toml │  config.py │ 校验、默认值、权重声明
              └─────┬──────┘
                    ▼
              ┌────────────┐    GitHub Releases API
              │ upstream.py│◄──────────────┐
              └─────┬──────┘               │
                    ▼                      │
              ┌────────────┐  下载 / sha256 / 解包
              │  fetch.py  │  basename 匹配、缓存
              └─────┬──────┘
                    ▼
   ┌──────────────────────────────────────────────┐
   │ build.py（每个 combo × 变体 × 字重一次）       │
   │                                              │
   │  load base ──► strip hints ──► scale UPEM    │
   │  load override ─► strip hints ─► scale UPEM  │
   │       │                                      │
   │       ├─► freeze.apply_freeze(override)      │
   │       │     bake / promote / drop            │
   │       ├─► 计算 override_cps ∩ donor_ranges    │
   │       ├─► base_cps = cmap(base) − override_cps│
   │       ├─► subset 两个字体到互斥码位           │
   │       ├─► merge.Merger([base, override])     │
   │       ├─► 垂直度量                           │
   │       ├─► variants.apply_variant             │
   │       │     ui：引号边距 + 行距              │
   │       │     mono：字宽 2:1                   │
   │       ├─► combo/variant name 表 + OS/2        │
   │       ├─► save unhinted                      │
   │       ├─► ttfautohint → hinted（可选）        │
   │       └─► verify                             │
   └───────────────────┬──────────────────────────┘
                       ▼
              ┌──────────────────────────────┐
              │  package.py                  │
              │  按 combo × variant 打 7z     │
              │  + sha256 + GFM release notes│
              └──────────────────────────────┘
```

## 关键决策

### 1. 先冻结，再合并

Sarasa 的 `pass1` 就是先对 Latin 侧 `bakeFeature` / `dropFeature`，再 `mergeFonts`。原因是：

- 单替换 bake 只改 cmap，不需要跨字体搬运 GSUB；
- 被 drop 的 feature 不会在合并时产生 tag 冲突；
- 合并后剩下的 layout 更少，`fontTools.merge` 出问题的面更小。

因此 `freeze` 作用在 donor 的 `TTFont` 上，发生在 subset 与 merge 之前。

### 2. 按「实际 cmap 交集」切分，而不是按区间硬切

```python
donor_cps = donor_ranges.filter(cmap(donor))
base_cps  = cmap(base) - donor_cps
```

如果某个码位在 donor 区间内但 donor 并没有该字形（donor 没有制表符、没有部分箭头），base 会保留自己的字形。这样不会出现「区间写了但字没了」的空洞。

### 3. UPEM 以 base 为准

CJK 源通常是 1000 UPEM，西文源常见的 2048 UPEM 也能自动缩放。合并前用 `fontTools.ttLib.scaleUpem.scale_upem` 把 donor 缩放到 base 的 UPEM。缩放发生在 subset 之前，保证 `hmtx`、`glyf`、`OS/2` 一致。

### 4. subset 用 `layout_features = ["*"]`

默认 subsetter 只保留一份常用 feature 列表，会丢掉 `ss03`/`cv10` 之类。这里显式保留全部 feature 与全部 script，让冻结后的 `rlig` 能活到合并之后。

### 5. 命名与字重

- 先 `apply_naming`，再写 `OS/2.usWeightClass` / `fsSelection`；
- `Regular` / `Bold` 走 RIBBI 家族；其他字重走「家族名 + 字重 / Regular」的传统分组，同时写 nameID 16/17；
- `fsSelection` 固定设置 `USE_TYPO_METRICS`，避免 Windows 用 `usWinAscent` 把 CJK 行高撑坏。

### 6. 验证是流水线的一部分

`verify.py` 不是「打印警告」，而是 `raise VerifyError`。发布前必须通过：名称、字重、UPEM、必需字符、冻结结果、等宽数字、hint 状态、文件大小。任何一项失败，release job 不会执行。

### 7. 每个字重一个 CI job

合并 4 万字形 + 大 GSUB 时内存与时间都不小。matrix 按字重拆分：

- 单 job 峰值内存可控；
- 失败只重跑该字重；
- 上游 40 MB 的 7z 通过 `actions/cache` 共享，避免 6 次重复下载。

### 8. 可复现

- `SOURCE_DATE_EPOCH` 会被写入 `head.created/modified`（CI 里可设）；
- 7z 内 `build-info.json` 记录 config sha256、上游 tag、每个字重的验证结果；
- `SHA256SUMS.txt` 随 dist 生成供本地校验；Release 附件只上传 7z，校验和同时写入 Release Notes 的表格。

### 9. 纵向度量表按交集保留

CJK base 通常带 `vhea` / `vmtx`，西文 donor 通常不带；fontTools 的 merger 在一侧缺少 `vhea` 时会因 mergeMap 的 `equal` 断言失败。因此合并前会检查两端的表集合，把只在一侧存在的 `vhea` / `vmtx` / `VORG` 放进 `drop_tables` 丢弃（日志会说明），而不是让「base 有竖排、donor 没有」这种常见组合直接构建失败。

### 10. 组合是「源选择」，变体是「后处理」

- `[[sources]]` 只描述上游（base / override）；
- 自动组合或 `[[combos]]` 只决定某次构建用哪个 base、哪个 override、叫什么名字、构建哪些变体；
- 每个 combo × variant × style 独立走一次完整流水线，输出独立的 name 表与 PostScript 名，因此多套装可以共存于同一 Release。

### 11. UI / Mono 变体不改 feature

`variants.py` 只修改 `hmtx` / `glyf` / `hhea` / `OS/2`：

- **UI**：对配置的引号码位把左右边距各削减 `ui.quote_margin`，并把 `ui.line_gap` 加到 `hhea.lineGap` / `OS/2.sTypoLineGap`；
- **Mono**：以 `mono.cjk_reference` 的字宽为基准，把所有 `mono.ranges` 内字形 advance 设为 `ratio × CJK 宽度`（默认 0.5，即 2:1），可选 `fit = "center" | "scale"`。

两者都在 merge 之后、命名/校验之前执行，不触碰 GSUB/GPOS，所以 `[freeze.*]` 的结果对每个变体一致。

## 模块边界

| 模块 | 输入 | 输出 | 不做什么 |
| --- | --- | --- | --- |
| `config` | TOML | 强类型 `Config` | 不下载、不碰字体 |
| `upstream` | repo/tag | `Release`/`Asset` | 不下载大文件 |
| `fetch` | `Asset`/`member` | 本地字体路径 | 不解析字体 |
| `fontio` | 路径 | `TTFont` | 不做业务决策 |
| `freeze` | `TTFont` + `FreezeCfg` | 修改后的 `TTFont` + 报告 | 不碰轮廓 |
| `variants` | `TTFont` + 变体配置 | 修改后的度量/轮廓 | 不碰 GSUB/GPOS |
| `merge` | 两个路径 | 合并后的 `TTFont` | 不命名 |
| `naming` | `TTFont` + config | name 表 | 不校验 |
| `hint` | 路径 | hinted 路径 | 不管变体选择 |
| `verify` | 路径 + 期望值 | 通过/异常 | 不修复 |
| `package` | dist 目录 | 7z/sha/notes | 不构建 |
| `build` | 上述全部 | `BuildResult` | 不做 CLI 解析 |

## 测试策略

`tests/conftest.py` 用 `FontBuilder` + `feaLib` 造两个小字体：

- base：1000 UPEM，含 中/あ/한/，/“，以及 Latin A 和数字；
- donor：2048 UPEM，含 A/B/a/b、引号、箭头、省略号、0–9，以及 `cv10`、`ss03`、`calt`、`dlig`、`tnum` 五个 feature。

测试覆盖：bake 改写 cmap、promote 改挂 rlig、drop、排除码位、拒绝 bake 连字 feature、UPEM 缩放、半宽引号、等宽数字、命名、完整 verify；另有 UI 引号边距/行距、Mono 2:1 字宽、UI+Mono 组合、多组合解析与 7z/Release Notes 打包测试。

这套 fixture 让「换字体后是否还能冻结/hint/命名」这件事在 CI 里可回归，而不需要每次都下载上游。
