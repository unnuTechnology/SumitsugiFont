# Sumitsugi Font

> 尚古黑体为骨，Inter 为 UI 之形，Fira Code 为 Mono 之形。

本仓库以 [FontMgever](https://github.com/unnuTechnology/FontMgever) 作为 git submodule（`vendor/FontMgever`）引入其 config-driven 流水线，把 **Shanggu Sans（尚古黑体）** 作为 CJK 基底，分别与两款西文字体合成为两个可直接安装的字体家族：

| 组合 | CJK 基底 | 西文 override | 风格变体 | 适合 |
| --- | --- | --- | --- | --- |
| `shanggu-inter` | Shanggu Sans | Inter | `default`（Regular）、`ui`（UI） | 界面、正文、中英混排 |
| `shanggu-fira` | Shanggu Sans | Fira Code | `mono`（Mono）、`ui-mono`（UI Mono） | 代码、终端、严格中英 2:1 |

每个组合产出两个风格变体，合计 **Regular / UI / Mono / UI Mono** 四个家族变体。

## 合成规则

- **Inter 组合启用 UI 特性**：`[ui]` 冻结等宽数字（`tnum`，跳过 `U+002D`）、使用西文半宽引号。`default` 变体保留默认行盒；`ui` 变体额外削减引号边距（`quote_margin = 20`）并把行盒收紧到 `ui.line_height = 1.22 em`。
- **UI 行盒不用负 `lineGap`**：`ui` / `ui-mono` 变体按 `1.22 × UPEM` 重新分配 ascent/descent——降部至少盖住 Inter 的 `0.24 em` 降部与采样墨迹，顶部保留 CJK 的 `0.88 em`；`hhea` / `OS/2` typo / `OS/2` win 与 `head` bbox 同步为同一行盒。
- **Inter 常开四个 feature**：`calt`、`dlig` 保留 lookup 并改挂到默认开启的 `rlig`；`ss01`、`ss02` 把单替换 bake 进 `cmap`。其余 `cvXX` / `ssXX` 不删除，仍可由用户开关。
- **Fira Code 组合启用 Mono 特性**：以 `U+4E2D` 的字宽为基准，把所有 `merge.donor_ranges` 内字形的 advance 强制为 `0.5 ×` CJK 字宽，超宽字形先横向缩放到目标宽度，并设置 `post.isFixedPitch = 1`，实现严格 2:1 且不粘连。`mono` 变体使用默认行盒；`ui-mono` 在 Mono 字宽的基础上叠加 UI 的引号边距与行盒。Fira Code 的编程连字来自默认开启的 `calt`，本仓库不额外冻结它。
- **字重取交集**：Shanggu 缺少 SemiBold / ExtraBold，Fira Code 缺少 ExtraLight / Heavy，因此各组合实际产出：
  - `shanggu-inter`：ExtraLight、Light、Regular、Medium、Bold、Heavy
  - `shanggu-fira`：Light、Regular、Medium、Bold
- **Unhinted / Hinted 双产物**：三个上游的 hint 先被剥掉，成品默认输出干净轮廓；需要时再对副本跑 `ttfautohint`。

## 快速开始

需要 Python ≥ 3.11、[uv](https://docs.astral.sh/uv/)，以及可选的 `ttfautohint`（只有 Hinted 产物需要）。克隆时请带上子模块：

```bash
git clone --recurse-submodules https://github.com/unnuTechnology/SumitsugiFont.git
cd SumitsugiFont
# 已经 clone 过时：git submodule update --init --recursive

uv sync --extra test
fontmgever doctor

# 1. 解析固定 tag 的上游，确认成员与字重
fontmgever plan --config configs/font-fusion.toml

# 2. 冒烟构建：两个组合各一个 Regular（4 个风格变体），不 hint
fontmgever build --config configs/font-fusion.toml \
  --weights Regular --hinting unhinted

# 3. 全量构建并打包（组合 × 变体 × 字重 × Unhinted/Hinted）
fontmgever build --config configs/font-fusion.toml --package
```

没有 `ttfautohint` 时把第 3 步换成 `--hinting unhinted`，或把 `[output].hinting` 改为 `"none"`。

## 产物

每个 7z 内含 `OFL.txt`、`ttf/*.ttf` 与 `build-info.json`。Release 附件数量 = 组合数 × 构建变体数 × Hinting 变体数（本仓库为 4 × 2 = 8 个）。

| 风格变体 | 家族名 | PostScript 前缀 | 7z 文件名 |
| --- | --- | --- | --- |
| Regular（`default`） | Sumitsugi Sans | `SumitsugiSans` | `SumitsugiSans-1.000-{Unhinted,Hinted}.7z` |
| UI（`ui`） | Sumitsugi Sans UI | `SumitsugiSansUI` | `SumitsugiSansUI-1.000-{Unhinted,Hinted}.7z` |
| Mono（`mono`） | Sumitsugi Code Mono | `SumitsugiCodeMono` | `SumitsugiCodeMono-1.000-{Unhinted,Hinted}.7z` |
| UI Mono（`ui-mono`） | Sumitsugi Code UI Mono | `SumitsugiCodeUIMono` | `SumitsugiCodeUIMono-1.000-{Unhinted,Hinted}.7z` |

## 目录

```tree
configs/font-fusion.toml   本次合成的唯一配置
vendor/FontMgever/         FontMgever 引擎（git submodule，含 src 与 tests）
assets/OFL.txt             随 7z 分发的 SIL OFL 1.1 文本
.github/workflows/         ci / watch-upstream / build + release / update-engine
```

## 上游与许可

构建引擎代码使用 MIT；生成的字体使用 SIL Open Font License 1.1。

| 上游 | 用途 | 仓库 | 许可 |
| --- | --- | --- | --- |
| Shanggu Sans | CJK 基底 | [GuiWonder/Shanggu](https://github.com/GuiWonder/Shanggu) | OFL-1.1 |
| Inter | UI 西文 | [rsms/inter](https://github.com/rsms/inter) | OFL-1.1 |
| Fira Code | Mono 西文 | [tonsky/FiraCode](https://github.com/tonsky/FiraCode) | OFL-1.1 |

引擎由 `vendor/FontMgever` 子模块提供；`update-engine` workflow 每周跟随 FontMgever 默认分支并自动派发重建。

本项目参考了 [Sarasa Gothic](https://github.com/be5invis/Sarasa-Gothic) 与 [JetBrains Maple Mono](https://github.com/SpaceTimee/Fusion-JetBrainsMapleMono) 的合成思路；流水线实现来自 FontMgever。
