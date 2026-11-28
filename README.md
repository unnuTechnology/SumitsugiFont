# Mgever Fusion

> 尚古黑体为骨，Inter 为 UI 之形，Fira Code 为 Mono 之形。

本仓库用 [FontMgever](https://github.com/unnuTechnology/FontMgever) 的 config-driven 流水线，把 **Shanggu Sans（尚古黑体）** 作为 CJK 基底，分别与两款西文字体合成为两个可直接安装的字体家族：

| 组合 | CJK 基底 | 西文 override | 风格变体 | 适合 |
| --- | --- | --- | --- | --- |
| `shanggu-inter` | Shanggu Sans | Inter | `ui` | 界面、正文、中英混排 |
| `shanggu-fira` | Shanggu Sans | Fira Code | `mono` | 代码、终端、严格中英 2:1 |

字体身份（家族名、PostScript 前缀、版权、厂商 ID）目前是**占位值**，发布前请按 [docs/metadata.md](docs/metadata.md) 修改 `configs/font-fusion.toml` 中列出的字段。

## 合成规则

- **Inter 组合启用 UI 特性**：`[ui]` 冻结等宽数字（`tnum`，跳过 `U+002D`）、使用西文半宽引号，并对 `ui` 变体削减引号边距、收紧行距。
- **Inter 常开四个 feature**：`calt`、`dlig` 保留 lookup 并改挂到默认开启的 `rlig`；`ss01`、`ss02` 把单替换 bake 进 `cmap`。其余 `cvXX` / `ssXX` 不删除，仍可由用户开关。
- **Fira Code 组合启用 Mono 特性**：以 `U+4E2D` 的字宽为基准，把所有 `merge.donor_ranges` 内字形的 advance 强制为 `0.5 ×` CJK 字宽，超宽字形先横向缩放到目标宽度，并设置 `post.isFixedPitch = 1`，实现严格 2:1 且不粘连。Fira Code 的编程连字来自默认开启的 `calt`，本仓库不额外冻结它。
- **字重取交集**：Shanggu 缺少 SemiBold / ExtraBold，Fira Code 缺少 ExtraLight / Heavy，因此各组合实际产出：
  - `shanggu-inter`：ExtraLight、Light、Regular、Medium、Bold、Heavy
  - `shanggu-fira`：Light、Regular、Medium、Bold
- **Unhinted / Hinted 双产物**：三个上游的 hint 先被剥掉，成品默认输出干净轮廓；需要时再对副本跑 `ttfautohint`。

## 快速开始

需要 Python ≥ 3.11、[uv](https://docs.astral.sh/uv/)，以及可选的 `ttfautohint`（只有 Hinted 产物需要）。

```bash
uv sync --extra test
fontmgever doctor

# 1. 解析固定 tag 的上游，确认成员与字重
fontmgever plan --config configs/font-fusion.toml

# 2. 冒烟构建：两个组合各一个 Regular，不 hint
fontmgever build --config configs/font-fusion.toml \
  --weights Regular --hinting unhinted

# 3. 全量构建并打包（组合 × 变体 × 字重 × Unhinted/Hinted）
fontmgever build --config configs/font-fusion.toml --package
```

没有 `ttfautohint` 时把第 3 步换成 `--hinting unhinted`，或把 `[output].hinting` 改为 `"none"`。

## 产物

```tree
dist/
├── ttf/MgeverSansShangguInterUI-Regular.ttf
├── ttf/MgeverCodeShangguFiraMono-Regular.ttf
├── ttf-hinted/...
├── verify/shanggu-inter__ui__Regular.json
├── verify/shanggu-fira__mono__Regular.json
├── MgeverSansShangguInterUI-1.000-Unhinted.7z
├── MgeverSansShangguInterUI-1.000-Hinted.7z
├── MgeverCodeShangguFiraMono-1.000-Unhinted.7z
├── MgeverCodeShangguFiraMono-1.000-Hinted.7z
├── SHA256SUMS.txt
└── release-notes.md
```

每个 7z 内含 `OFL.txt`、`ttf/*.ttf` 与 `build-info.json`。Release 附件数量 = 组合数 × 构建变体数 × Hinting 变体数。

## 要改的元信息

完整清单与逐项说明见 **[docs/metadata.md](docs/metadata.md)**。最短版本：

| 改什么 | 位置 |
| --- | --- |
| 项目 id / 名称 / 描述 | `configs/font-fusion.toml` 的 `[project]` |
| 家族名、PS 前缀、版本、厂商 ID、设计师、版权 | `[family]` |
| 英文 / 中文家族名 | `[family.names.en_US]`、`[family.names.zh_CN]`，以及每个 `[[combos]]` 的 `name` 与 `[combos.names.*]` |
| 仓库链接与说明文字 | `README.md`、`.github/ISSUE_TEMPLATE/` |
| 上游版本 | `[[sources]]` 的 `release`（当前固定为 Shanggu `1.028`、Inter `v4.1`、Fira Code `6.2`） |

> `[family].copyright` 必须保留三个上游的版权声明；7z 内附带的 `assets/OFL.txt` 是通用 OFL 文本，上游字体各自的版权与 Reserved Font Name 以 `[family].copyright` 和上游许可证为准。

## 目录

```tree
configs/font-fusion.toml   本次合成的唯一配置
src/fontmgever/            构建引擎（来自 FontMgever 模板）
tests/                     离线合成字体回归测试（28 个）
docs/                      配置、架构、先例、发布、元信息说明
.github/workflows/         ci / watch-upstream / build + release
assets/OFL.txt             随 7z 分发的 SIL OFL 1.1 文本
```

## 文档

- [元信息修改指南](docs/metadata.md)：发布前必须改哪些字段
- [使用指南](docs/quickstart.md)：安装、构建、冻结与 hinting
- [配置参考](docs/configuration.md)：全部配置键与语义
- [常见问题](docs/faq.md)：字重、hinting、离线构建
- [架构说明](docs/architecture.md)：流水线与模块边界
- [发布与运维](docs/releasing.md)：Workflow、缓存、Release 与排查

## 上游与许可

构建引擎代码使用 MIT；生成的字体使用 SIL Open Font License 1.1。

| 上游 | 用途 | 仓库 | 许可 |
| --- | --- | --- | --- |
| Shanggu Sans | CJK 基底 | [GuiWonder/Shanggu](https://github.com/GuiWonder/Shanggu) | OFL-1.1 |
| Inter | UI 西文 | [rsms/inter](https://github.com/rsms/inter) | OFL-1.1 |
| Fira Code | Mono 西文 | [tonsky/FiraCode](https://github.com/tonsky/FiraCode) | OFL-1.1 |

本项目参考了 [Sarasa Gothic](https://github.com/be5invis/Sarasa-Gothic) 与 [JetBrains Maple Mono](https://github.com/SpaceTimee/Fusion-JetBrainsMapleMono) 的合成思路；流水线实现来自 FontMgever。
