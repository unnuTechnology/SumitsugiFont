# 先例分析：Sarasa Gothic、JetBrains Maple Mono，以及本次的两个上游

这份笔记只记录**能从仓库源码/文档直接核实**的事实，作为本项目设计的依据。链接均指向对应文件。

> 本文件是模板的**参考实现分析**：文中的 Shanggu / Inter 仅作为具体案例，不代表 `configs/font-fusion.toml` 必须使用它们。

## 1. Sarasa Gothic（be5invis/Sarasa-Gothic）

### 1.1 构建系统

仓库根目录：

- [`config.json`](https://github.com/be5invis/Sarasa-Gothic/blob/main/config.json)：家族、字重、字重映射、拉丁组、地区子集、版权
- [`verdafile.mjs`](https://github.com/be5invis/Sarasa-Gothic/blob/main/verdafile.mjs)：构建图（verda，Node.js）
- `make/{kanji,hangul,non-kanji,punct,pass1,pass2}`：各阶段字体变换脚本
- [`hcfg/*.json`](https://github.com/be5invis/Sarasa-Gothic/tree/main/hcfg)：每个字重的 CJK hinting 参数
- `sources/`：Source Han Sans、Inter、Iosevka 与上海古子集
- `tools/`：release notes、SHA-256

`verdafile.mjs` 的流水线（按需构建）：

```
sources/shs/*.ttc --otc2otf--> *.otf --otf2ttf--> *.ttf
  → make/kanji（汉字） / make/hangul（谚文） / make/non-kanji（非汉字）
  → make/punct（ws / as / fe-misc 标点变体）
  → LatinSource（Inter/Iosevka → ttfautohint）
  → make/pass1：冻结、merge Latin+标点、写 name/OS/2
  → make/pass2：merge 汉字+谚文
  → Hinted：ttfautohint（pass1） + Chlorophytum（CJK，按 hcfg）
  → TTF / TTF-Unhinted / TTC / SuperTTC
```

几个可以直接对照的细节：

- 输出两套 TTF：`out/TTF` 与 `out/TTF-Unhinted`，后者是「没有微调字形」的版本；两者都进入 7z/zip 发布（`_Start` 里 `AllFamilyTtfArchive(..., "TTF-Unhinted", ...)`）。
- TTF 之上还有 TTC 与 SuperTTC；`otb-ttc-bundle` 负责打包。
- Hinted 版不是简单对成品跑一次 ttfautohint：Latin 在 `LatinSource` 阶段先 hint，CJK 由 `Chlorophytum` 分 pass1 / 汉字 / 谚文三组 hint，再用 `hint.gz` + `instruct` 注入。

### 1.2 家族与「冻结」

`config.json` 里家族 flags：

| 家族 | flags | 含义（README） |
| --- | --- | --- |
| Gothic | `isGothic` | 标准，全宽引号 |
| Ui | `isPWID`, `isTNUM` | UI 设计，半宽引号；`pwid` 会把标点转成比例宽度（`make/punct/as.mjs` 的 `toPWID`） |
| Mono / Term / Fixed | `isMono`, `isTerm` | 等宽变体（Term 半宽破折号，Fixed 无连字） |
| MonoSlab / TermSlab / FixedSlab | 同上 + Slab | 粗衬线 |

`README.zh_CN.md` 明确：「Gothic: 标准字型，全宽引号。UI: 专为 UI 界面设计的字型，半宽引号。」

冻结发生在 [`make/pass1/index.mjs`](https://github.com/be5invis/Sarasa-Gothic/blob/main/make/pass1/index.mjs)：

```js
// Bake tnum for UI
if (argv.tnum) bakeFeature("tnum", main, c => c !== 0x2d);
if (argv.latinCfg?.bakeFeatures) {
  for (const feature of argv.latinCfg.bakeFeatures) { ... bakeFeature(feature.tag, main, filter); }
}
if (argv.latinCfg?.dropFeatures) {
  dropFeature(main.gsub, argv.latinCfg.dropFeatures);
  dropFeature(main.gpos, argv.latinCfg.dropFeatures);
}
```

对应 `config.json` 的 Inter 组：

```json
"Inter": {
  "isCff": false,
  "bakeFeatures": [{ "tag": "ss03" }, { "tag": "cv10" }],
  "dropFeatures": ["cv01", ..., "cv13", "ss01", ..., "ss08"]
}
```

`bakeFeature` 的实现（[`make/helpers/bake-feature.mjs`](https://github.com/be5invis/Sarasa-Gothic/blob/main/make/helpers/bake-feature.mjs)）只做一件事：遍历 `cmap.unicode`，把码位映射到该 feature 替换后的 glyph：

```js
for (const [c, g] of font.cmap.unicode.entries()) {
  if (!filter(c)) continue;
  font.cmap.unicode.set(c, find.subst(tag, g, scriptTag, languageTag));
}
```

结论（与你的记忆一致）：

- **是的，Sarasa 冻结了等宽数字**（UI 的 `tnum`，并特意跳过 `U+002D` 连字符）；
- **是的，Sarasa 冻结了「带尾巴的 G」**：Inter 的 `cv10` 是 “Capital G with spur”（见 Inter 的 [feature_samples.yml](https://github.com/rsms/inter/blob/v4.1/docs/_data/feature_samples.yml)）；
- 它还冻结了 `ss03`（“Round quotes & comma”，圆引号/逗号）；
- **它没有冻结 `calt` / `dlig`**：`pass1` 里没有对这两个 tag 的 bake/drop，`config.json` 的 `bakeFeatures` 也只有 ss03/cv10。

另一个值得注意的事实：Sarasa 的 `shsSourceMap.classicalOverridePrefix = "ShangguSansTC"`，即 CL（传承字形）地区是用上海古 TC 子集覆盖的。本项目反过来，直接拿 Shanggu 标准版当整个 CJK base。

### 1.3 地区与子家族

`subfamilyOrder = ["CL","SC","TC","HC","J","K"]`，每个地区一套 `os2encodings` / name tuple，加上 5 个 upright 字重（ExtraLight / Light / Regular / SemiBold / Bold）与斜体。这是 Sarasa 体积巨大的主要原因，也是本项目明确不做的事：不要地区子家族，不要 KR 覆盖，不要等宽。

## 2. JetBrains Maple Mono（SpaceTimee/Fusion-JetBrainsMapleMono）

仓库：<https://github.com/SpaceTimee/Fusion-JetBrainsMapleMono>

来自其 README：

- 「基于 Github Workflows (Bash)」的 JetBrains Mono + Maple Mono 合成字体；
- 「每 5 - 30 分钟自动向上游 JetBrains Mono & Maple Mono 存储库检查 Release 和 Commit 更新」；
- 合成后的优化流程：「覆写元数据，设置锚点顺序，插入 Instr 和 Hint 信息，添加极值控制点，整理轮廓和起始点，清理冗余控制点，舍入控制点坐标，移除重叠路径」；
- 发布变体：`NF`（Nerd Font）、`NR`（CN Narrow，缩小中日字间距）、`NL`（No Ligatures）、`HT`（Hinted），组合成 `JetBrainsMapleMono-[NF]-[NR]-[NL]-[HT].zip`；
- 「完整执行一次脚本流程约需耗时 3h」。

工作流本身（[`fuse_fonts.yaml`](https://github.com/SpaceTimee/Fusion-JetBrainsMapleMono/blob/main/.github/workflows/fuse_fonts.yaml)）里可以核实到的具体做法：

- `schedule: cron: "*/5 * * * *"`，每 5 分钟同时检查 Release 与 Commit；
- 先用 Maple 自己的 `build.py --normal --liga --cn --hinted --ttf-only` 构建 CJK 侧，再 `sudo apt-get install fontforge`；
- 对 16 个 style 循环调用 `fontforge "fuse_fonts.ff" <maple> <jetbrains> ...` 完成合并；
- 合并后：`ttx` 改 `xAvgCharWidth` / `ulCodePageRange`，`gftools rename-font`、`gftools update-nameids` 重写元数据；
- `gftools drop-hints` 从 HT 版本派生 XX（Unhinted）版本；
- `NL` 变体用 `fontforge strip_ligas.py` 去连字；`NF` 变体从 Maple 的 NF-CN 目录取源。

可借鉴之处：

1. **变体维度用文件名表达**（NF/NR/NL/HT），而不是维护多套分支；
2. **同一份 Hinted 产物 `drop-hints` 得到 Unhinted**，保证两者除 hint 外完全一致；
3. **定时轮询 + 强制手动触发**，并把最近检查时间写进 README（它用 bot 更新）；
4. **合成后统一做元数据/度量清理**，把「合成」和「工程化打磨」分成两步。

不照搬之处：它是 Bash + FontForge 的巨石工作流，3 小时一次；本项目用 Python + fontTools 拆成可测试的模块，并让 hinting 成为可开关的阶段。它没有 config-driven 的目标，换字体要改脚本；这是本项目最想避免的。`gftools drop-hints` 的思路值得学习，但本项目选择「先构建 Unhinted，再对副本 hint」以避免依赖上游是否带 hint。

## 3. 两个上游的事实

### Shanggu Sans（GuiWonder/Shanggu）

- 基于 Source Han Sans / Serif / Mono，核心是传承字形（舊字形）；
- 版本描述：无后缀 = 舊字形增強版（TC 居中标点）；TC / SC / JP 是地区标点版；ST 是简转繁；
- 发布资产：`ShangguSansTTFs.7z`、`ShangguSansOTFs.7z`、`ShangguSansTTCs.7z`、`ShangguSansVF_TTFs.7z` 等；
- 授权：OFL-1.1（LICENSE.txt 是标准 OFL 文本，未声明 Reserved Font Name）；
- 构建脚本 [`build/buildstatic.py`](https://github.com/GuiWonder/Shanggu/blob/main/build/buildstatic.py) 里 `wtsans = ['Bold','ExtraLight','Heavy','Light','Medium','Normal','Regular']`——**黑体没有 Thin / SemiBold / ExtraBold**；
- 输出命名逻辑在 [`main/step02.py`](https://github.com/GuiWonder/Shanggu/blob/main/step02.py)：`psname = 家族名 + '-' + 原 PS 名的字重后缀`，目录为 `ShangguSansTTFs/ShangguSans/`，因此成员 basename 形如 `ShangguSans-Regular.ttf`。

这解释了为什么示例配置最终只有 6 个字重：Thin 与 SemiBold/ExtraBold 在 CJK 源里不存在，硬造只能复制邻近字重，属于造假。

### Inter（rsms/inter）

- v4.1 Release 提供 `Inter-4.1.zip`（含静态 TTF 与可变字体）；
- Inter 的 feature 语义（官方 [feature_samples.yml](https://github.com/rsms/inter/blob/v4.1/docs/_data/feature_samples.yml)）：
  - `calt`：上下文替换，**默认开启**，示例包含 `->`、`-->`、`=>`；
  - `dlig`：自由连字，**默认关闭**，示例是 `ff`/`fi`/`ft`；
  - `tnum`：等宽数字；
  - `ss01`：Alternate digits；
  - `ss02`：Disambiguation（增加形近字差异）；
  - `ss03`：Round quotes & comma；
  - `cv10`：Capital G with spur。
- 静态字重命名：Thin / ExtraLight / Light / Regular / Medium / SemiBold / Bold / ExtraBold / Black（900 叫 Black，不叫 Heavy，所以配置里需要 `weight_map = { Heavy = "Black" }`）。

## 4. 这些先例如何落到本项目

| 先例 | 本项目对应 |
| --- | --- |
| Sarasa 的 pass1 先 bake/drop 再 merge | `build.py` 先 `apply_freeze(donor)` 再 subset/merge |
| Sarasa 的 `bakeFeature` 只改 cmap | `freeze.bake_feature` 只改 cmap + 删 feature record |
| Sarasa 的 UI = tnum + 半宽引号 | `ui.tnum` + `merge.donor_ranges` 含 `U+2000-206F` |
| Sarasa UI 的引号/行距取向 | `ui` 变体：`ui.quote_ranges` / `ui.quote_margin` / `ui.line_gap` |
| Sarasa Mono / Maple 的等宽取向 | `mono` 变体：`mono.ranges` / `mono.ratio` / `mono.fit` |
| Sarasa 的 hcfg 每字重一份 | 换成可选的 `ttfautohint`（接口可替换） |
| Sarasa 双份 TTF（Hinted/Unhinted） | `dist/ttf` 与 `dist/ttf-hinted` + 两个 7z |
| Maple 的文件名变体维度 | 组合 × `variants` × `hinting` 多维矩阵，7z 名带变体后缀 |
| Maple 的定时轮询 | `watch-upstream.yml` 每小时 + state diff + dispatch |
| Maple 的「合成后清理」 | 本项目只保留度量/命名/验证，轮廓清理交给上游 |

## 参考链接

- Sarasa Gothic：<https://github.com/be5invis/Sarasa-Gothic>
  - <https://github.com/be5invis/Sarasa-Gothic/blob/main/config.json>
  - <https://github.com/be5invis/Sarasa-Gothic/blob/main/make/pass1/index.mjs>
  - <https://github.com/be5invis/Sarasa-Gothic/blob/main/verdafile.mjs>
  - <https://github.com/be5invis/Sarasa-Gothic/blob/main/README.zh_CN.md>
- JetBrains Maple Mono：<https://github.com/SpaceTimee/Fusion-JetBrainsMapleMono>
- Shanggu：<https://github.com/GuiWonder/Shanggu>
- Inter：<https://github.com/rsms/inter> · <https://github.com/rsms/inter/blob/v4.1/docs/_data/feature_samples.yml>
- fontTools merge：<https://fonttools.readthedocs.io/en/latest/merge.html>
