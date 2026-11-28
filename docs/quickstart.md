# 使用指南

本指南覆盖从零开始使用 FontMgever 的完整步骤：环境检查、安装、填充配置、构建、冻结与 hinting。想先了解项目定位，请回到 [README](../README.md)。

## 0. 确认条件

- **Python ≥ 3.11**。CI 与本地开发环境使用 3.12 / 3.13。
- 运行依赖：`fonttools >= 4.50`、`py7zr >= 0.21`，`pip` / `uv` 会自动安装。
- 需要能访问 GitHub Releases。建议设置 `GITHUB_TOKEN`，否则 60 次/小时的无认证限额在 matrix 构建下很容易打满。
- 只有需要 **Hinted** 产物时才需要 `ttfautohint`；没有它也能构建 Unhinted。安装方式：Ubuntu/Debian `sudo apt install ttfautohint`，macOS `brew install ttfautohint`，Windows 见 <https://freetype.org/ttfautohint/>。
- 平台：任何能跑 Python 的系统。CI 跑在 `ubuntu-latest`，本地 Windows / macOS 同样可用（`ttfautohint` 需自行安装）。

## 1. 下载与安装

```bash
git clone https://github.com/unnuTechnology/MgeverFusion.git
cd FontMgever
```

使用 pip：

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -e ".[test]"
```

或者使用 [uv](https://docs.astral.sh/uv/)：

```bash
uv sync --extra test
```

确认安装：

```console
$ fontmgever doctor
{
  "fontmgever": "0.1.0",
  "python": "3.13.9",
  "fonttools": "4.69.1",
  "py7zr": "1.1.4",
  "ttfautohint": null,
  "github_token": false
}
```

`ttfautohint` 为 `null` 只影响 Hinted 产物，其余功能正常。`github_token` 为 `false` 时，访问 GitHub API 会受限。

> [!WARNING]
>
> 从 Releases 下载 7z 包后，请对照 Release Notes 表格中的 SHA-256 核对，再安装任何字体文件。

## 2. 调整配置

本仓库的 [`configs/font-fusion.toml`](../configs/font-fusion.toml) 已经填好并可直接构建，不再是待填充模板。发布前需要改的是字体身份，完整清单见[元信息修改指南](metadata.md)。

当前上游与产物：

| 项 | 值 |
| --- | --- |
| CJK base | `GuiWonder/Shanggu` @ `1.028`，`ShangguSansTTFs.7z`，成员 `ShangguSans-{style}.ttf` |
| Inter override | `rsms/inter` @ `v4.1`，`Inter-4.1.zip`，成员 `extras/ttf/Inter-{style}.ttf` |
| Fira Code override | `tonsky/FiraCode` @ `6.2`，`Fira_Code_v6.2.zip`，成员 `ttf/FiraCode-{style}.ttf` |
| 组合 | `shanggu-inter`（`ui`）、`shanggu-fira`（`mono`） |
| Inter 冻结 | `calt` / `dlig` → `rlig`；`ss01` / `ss02` → bake |

仍然可以按需要调整：

- `[project]` / `[family]` / `[[combos]]`：项目名、家族名、PS 前缀、版本、厂商 ID、设计师、版权；
- `merge.donor_ranges`：哪些码位从西文源取。当前含 `U+2000-206F`，即 UI 半宽引号；删掉它可保留 Shanggu 的全宽标点。
- `[output].variants` / `[[combos]].variants`：默认只给 Inter 出 UI、给 Fira Code 出 Mono；要加 `default` / `ui-mono` 时在这里改。
- `verify.required_chars` / `min_glyphs` / `max_size_mb`：按最终字符集和体积调整。
- `[[sources]].release`：当前固定 tag，保证可复现；要跟随最新 Release 时改成 `"latest"`。

`project.license` 目前仅支持 `OFL-1.1`；`family.license_url` 省略时会自动取 OFL 的规范 URL。字段全集与默认值见[配置参考](configuration.md)。

### 多 Base / 多 Override / 组合 / 变体

- 每个 `[[sources]]` 用 `role = "base"`（CJK 基底）或 `role = "override"`（拉丁/补充字体，旧写法 `donor` 仍可用）。
- 配置多个 base 与多个 override 时，**所有 base × override 自动组合**；不想全量构建时用显式 `[[combos]]` 只挑需要的组合，并为每个组合单独设置 `variants`。
- 风格变体固定为：`default`、`ui`、`mono`、`ui-mono`。`ui` 削减引号边距并收紧行距；`mono` 把英文/符号宽度强制为 CJK 字宽的一半；两者只动度量/轮廓，不影响 `[freeze.*]` 的 feature 冻结。
- 组合需要唯一的 `postscript_prefix` 与家族名；多组合时请用 `{base}` / `{override}` / `{name}` 等模板，或直接写显式 `[[combos]]`。

```toml
[[combos]]
id = "shanggu-inter"
base = "shanggu"
override = "inter"
name = "Mgever Sans Shanggu Inter"
postscript_prefix = "MgeverSansShangguInter"
variants = ["ui"]
```

## 3. 基本使用

先让 `plan` 解析上游，确认 tag 与成员匹配：

```bash
fontmgever plan --config configs/font-fusion.toml
```

它会打印实际解析到的上游 tag、可用字重，以及每个字重的下载成员。确认无误后，先构建一个 Unhinted 字重做冒烟测试：

```bash
fontmgever build --config configs/font-fusion.toml \
  --weights Regular --hinting unhinted --keep-work
```

再全量构建并打包：

```bash
fontmgever build --config configs/font-fusion.toml --package
```

产物（以当前两个组合的 Regular 为例）：

```tree
dist/
├── ttf/MgeverSansShangguInterUI-Regular.ttf      # Unhinted / Inter UI
├── ttf/MgeverCodeShangguFiraMono-Regular.ttf     # Unhinted / Fira Code Mono
├── ttf-hinted/...                                # 同名 ttfautohint 版本
├── verify/shanggu-inter__ui__Regular.json
├── verify/shanggu-fira__mono__Regular.json
├── MgeverSansShangguInterUI-1.000-Unhinted.7z
├── MgeverSansShangguInterUI-1.000-Hinted.7z
├── MgeverCodeShangguFiraMono-1.000-Unhinted.7z
├── MgeverCodeShangguFiraMono-1.000-Hinted.7z
├── SHA256SUMS.txt                        # 本地校验用，不随 Release 上传
└── release-notes.md
```

每个 7z 内含 `OFL.txt`、`ttf/*.ttf` 与 `build-info.json`（记录组合、变体、上游 tag、config 哈希、码位切分与验证结果）。Release 附件数量 = 组合数 × 构建变体数 × Hinting 变体数。

本地没有 `ttfautohint` 时，用 `--hinting unhinted`，或把 `output.hinting` 设为 `"none"`。

> [!TIP]
>
> 已经下载过字体、想跳过 GitHub 时，用 `--base` 与 `--donor` 直接指向本地两个文件（必须成对使用；仅适用于单组合配置）。

## 4. 冻结与 hinting（可选）

冻结发生在合并之前，作用在 override 上，只影响「默认字形」与「feature 是否可关闭」，不改变 base 的轮廓。三种动作：

| 动作 | 语义 | 典型对象 |
| --- | --- | --- |
| `bake` | 把单替换结果写进 `cmap`，删除 feature record。所有应用立即生效，也无法关闭。 | `cv10`、单替换型 `ssXX`、`tnum` |
| `promote` | 保留 lookup，把 feature record 改挂到 `rlig`（默认开启），再删除原 tag。 | `calt`、`dlig`、上下文型 `ssXX` |
| `drop` | 移除 feature record，lookup 交给 subsetter 清理。 | 不想暴露的变体 |

本仓库对 Inter 冻结 `calt` / `dlig` / `ss01` / `ss02`：

- `calt`、`dlig` 是上下文/连字替换，保留 lookup 并 promote 到 `rlig`（默认开启、不可关闭）；
- `ss01`、`ss02` 是单替换，bake 进 `cmap`（会改变默认字形）；
- UI 的 `tnum` 单独 bake，跳过 `U+002D`。

Fira Code 不做额外冻结：它的编程连字来自默认开启的 `calt`，仍可由用户关闭。Shanggu 自带的 `calt` / `dlig` 与 Inter 同名但独立保留，因此成品的 GSUB 里仍能看到这两个 tag。

若想临时给所有 override 追加冻结 tag：

```bash
fontmgever build --config configs/font-fusion.toml --freeze ss03
```

请先想清楚代价：单替换会被**全局 bake，改变默认字形**；上下文 feature 的 `promote` 只是让它不可关闭。设计依据与 Sarasa 源码对照见[先例分析](prior-art.md)。

Hinting 采用「先 Unhinted、再对副本 hint」：

- 输入先剥掉上游 hint（`strip_hints = true`），避免两套 bytecode 混在一起；
- `output.hinting = "both"` 时，对成品跑 `ttfautohint --no-info`，参数在 `hint_args` 里改；
- 验证阶段检查「Unhinted 确实无 bytecode」「Hinted 确实有 `fpgm` / glyph program」。

需要坦白一点：Sarasa 的 CJK hinting 使用自研 `@chlorophytum/cli`，每个字重一份参数；`ttfautohint` 对 CJK 是通用策略，效果可接受但不等同。这个取舍换来「一个 apt 包就能在 Actions 里跑」的简洁。若要替换，`hint.hint_file` 是唯一需要动的接口。

## 5. 换字体后要改什么

只改配置：

1. `[[sources]]` 的 repo / asset / member / role；
2. `weight_map`（如果两侧字重命名不同）；
3. `donor_ranges`（哪些码位归 override）；
4. 多组合时的 `[[combos]]`（base / override / variants / 名称）；
5. `family.name` / `postscript_prefix` / `project.id`；
6. `[merge] upem`（如果 base 不是 1000）；
7. `[verify] required_chars`（如果字符集不同）。

`freeze`、`hinting`、`package`、`release` 流程完全复用。发布侧的操作见[发布与运维](releasing.md#换字体后要改什么)。
