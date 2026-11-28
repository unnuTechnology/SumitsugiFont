# 配置参考

一个 TOML 描述一次「字体合成」。本仓库的 `configs/font-fusion.toml` 已按「Shanggu Sans 基底 + Inter / Fira Code 覆盖」填好，可直接构建；字体元信息（项目名、家族名、PS 前缀、版权等）的改法见[元信息修改指南](metadata.md)。

## 顶层

| 键 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `schema_version` | int | `2` | 必须为 `2`；其他值会拒绝加载 |

## `[project]`

| 键 | 必填 | 说明 |
| --- | --- | --- |
| `id` | ✓ | 项目短名，用于 build-info / release notes |
| `name` | ✓ | 人类可读项目名，同时作为 Release 标题 |
| `description` | | 写入 nameID 10 与 Release Notes 首段 |
| `license` | | 默认 `OFL-1.1`，当前仅支持该值；决定 nameID 13 文案、`license_url` 默认值与 7z 内随附的许可证文件 |

## `[output]`

| 键 | 默认 | 说明 |
| --- | --- | --- |
| `dir` | `dist` | 产物根目录（CLI 的 `--dist` 优先） |
| `hinting` | `both` | `none` / `hint` / `both`；`both` = Unhinted + Hinted |
| `hint_args` | `["--no-info"]` | 原样传给 `ttfautohint` |
| `variants` | `["default"]` | 默认构建的风格变体：`default` / `ui` / `mono` / `ui-mono`，可同时列多个 |
| `keep_intermediate` | `false` | 保留 `work/<combo>__<variant>/<style>/` 中间文件 |

## `[family]`

| 键 | 默认 | 说明 |
| --- | --- | --- |
| `name` | ✓ | 家族名模板；单组合时直接使用，多组合时建议写 `{base}` / `{override}` 等占位符 |
| `postscript_prefix` | ✓ | PostScript 名前缀模板；多组合时必须能生成唯一前缀 |
| `version` | `1.000` | nameID 5 / `head.fontRevision` / 7z 文件名 |
| `weights` | `"auto"` | `auto` = 每个组合的 base 与 override 都存在的字重交集；也可写数组 |
| `style_candidates` | Thin…Heavy | auto 检测的候选顺序 |
| `vendor_id` | `FUSN` | OS/2 `achVendID`（4 字符，不足时右补空格） |
| `designer` | | nameID 9 |
| `copyright` | | nameID 0（仅 en_US） |
| `license_url` | OFL 规范 URL | nameID 14；省略时按 `project.license` 取默认值 |
| `weight_classes` | `{}` | 覆盖某个 style 的 `usWeightClass` |

### 家族名模板

`family.name`、`family.postscript_prefix` 与 `family.names.<locale>.family` 支持以下占位符：

| 占位符 | 值 |
| --- | --- |
| `{base}` / `{override}` | 对应 source 的 `label`（未设置时为 id） |
| `{base_id}` / `{override_id}` | source 的 `id` |
| `{name}` | 已解析出的组合名（组合名本身可再引用前 4 个占位符） |

多组合时若 `family.name` 不含占位符，自动组合会在名字后追加 `base × override`；若 `postscript_prefix` 不含占位符，会自动追加两个 CamelCase id，避免文件重名。`family.names.<locale>` 同理，不含占位符时会追加 `base × override`。

`[family.names.<locale>]` 定义本地化家族名，`family` 是唯一必需字段。支持 `en_US` / `zh_CN` / `zh_TW` / `zh_HK` / `ja_JP` / `ko_KR`；Windows name 记录总是写入，Mac 记录仅英文（MacRoman 限制）。

命名规则：

- Regular：nameID 1 = 家族名，nameID 2 = `Regular`
- Bold：nameID 1 = 家族名，nameID 2 = `Bold`
- 其他字重：nameID 1 = `家族名 <Weight>`，nameID 2 = `Regular`（Windows 传统分组）
- nameID 16/17 始终是「家族名 / 真实字重」，现代应用会显示为一个家族的多个字重
- nameID 6 = `<postscript_prefix>-<Weight>`
- 非 `default` 风格变体会在家族名后追加 ` UI` / ` Mono` / ` UI Mono`，PostScript 前缀追加 `UI` / `Mono` / `UIMono`

## `[[sources]]`

至少一个 `role = "base"`（CJK 基底）与一个 `role = "override"`（拉丁/补充字体）。可配置任意多个；`override` 的旧写法 `donor` 仍可用。

| 键 | 默认 | 说明 |
| --- | --- | --- |
| `id` | ✓ | 唯一 id；`[freeze.<id>]` 与 `[[combos]]` 会引用它 |
| `role` | `override` | `base` 或 `override`（`donor` 为别名） |
| `label` | id | 组合命名/日志里的显示名 |
| `repo` | ✓ | `owner/name` |
| `release` | `latest` | `latest` 或固定 tag（固定 tag 更可复现） |
| `asset` | ✓ | Release asset 文件名，如 `XxxSansTTFs.7z` |
| `archive` | `auto` | `auto`（按后缀）/ `zip` / `7z` / `raw` |
| `member` | | 打包内成员模式，支持 `{style}` 与 `*` |
| `weight_map` | `{}` | 本项目字重名 → 上游字重名，如 `Heavy = "Black"` |
| `strip_hints` | `true` | 载入后先去掉上游 hint |

### member 匹配规则

- 模式含 `/`：匹配完整路径（`path/to/MySans-Regular.ttf`）；
- 模式不含 `/`：只匹配 basename（`MySans-{style}.ttf`），自动忽略 7z 内部的目录前缀；
- 支持 `fnmatch` 通配符；
- 命中多个会报错并列出候选，命中零个会提示该字重不可用。

`{style}` 会先查 `weight_map`，例如 `Heavy` → 上游的 `Black`，得到 `Xxx-Black.ttf`。

## `[[combos]]`

省略时自动生成 **所有 base × override** 组合。显式声明时只构建列出的组合，并可逐组合指定名称与风格变体。

| 键 | 默认 | 说明 |
| --- | --- | --- |
| `id` | `<base>--<override>` | 组合 id，只能包含字母、数字、`. _ -` |
| `base` | ✓ | `role = "base"` 的 source id |
| `override` | ✓ | `role = "override"` 的 source id |
| `name` | `family.name` | 家族名（支持模板占位符） |
| `postscript_prefix` | `family.postscript_prefix` | PostScript 前缀（支持模板占位符） |
| `variants` | `output.variants` | 该组合构建的风格变体列表 |
| `[combos.names.<locale>]` | — | 覆盖该组合的本地化家族名 |

组合 id、PostScript 前缀与本地化家族名都必须唯一，否则加载时报错。

## `[merge]`

| 键 | 默认 | 说明 |
| --- | --- | --- |
| `donor_ranges` | ✓ | 从 override 取用的 Unicode 区间数组 |
| `drop_base_ranges` | `[]` | 额外从 base 丢弃的区间（做二次清理时用） |
| `drop_tables` | `["DSIG"]` | 合并时额外丢弃的表；`vhea` / `vmtx` / `VORG` 若只在一侧源中存在，会在合并前自动丢弃 |
| `upem` | 自动 | 目标 UPEM；默认取 base 的，override 自动缩放 |

> `[merge].base` / `[merge].donor` 已移除，请在 `[[combos]]` 或自动组合里指定 base / override。

区间写法：`U+002D`、`U+0000-02FF`。`donor_ranges` 决定「哪些码位听 override 的」：

- 包含 `U+2000-206F` → UI 风格半宽引号；
- 不包含 → 保留 CJK 全宽标点（Gothic 风格）；
- `[ui] quote_source` 会在运行时对 `U+2000-206F` 做同样的加减，二者取其一即可。

只取 override 实际覆盖的码位：如果 override 没有 `U+2500` 制表符，base 的制表符会保留，不会出现空洞。

## `[freeze.<source-id>]`

按 override（或 base）配置冻结策略，可配置多个。

| 键 | 默认 | 说明 |
| --- | --- | --- |
| `tags` | `[]` | 要处理的 feature tag |
| `single` | `bake` | 单替换 lookup 的策略：`bake`/`promote`/`drop`/`keep` |
| `contextual` | `promote` | 上下文/连字 lookup 的策略 |
| `promote_as` | `rlig` | promote 的目标 tag（必须 4 字符） |
| `drop` | `[]` | 无条件移除的 tag |
| `exclude` | `{}` | 按 tag 排除码位，如 `{ tnum = ["U+002D"] }` |

策略细节：

- `bake`：沿 `cmap` 的每个码位做一次单替换（支持链式，最多 8 跳），改写 `cmap`，再删除 feature record。**会永久改变默认字形**。
- `promote`：保留 lookups，把 record 重挂到 `promote_as`，从所有 LangSys 的 FeatureIndex 里替换；原 tag 不再存在，用户无法关闭。
- `drop`：删除 record；后续 subset 会清掉无人引用的 lookup。
- `keep`：不动。

`bake` 遇到上下文/连字 lookup 会**报错**而不是悄悄跳过——这是刻意的，避免「以为冻了其实没冻」。UI / Mono 变体不修改这里的冻结结果。

## `[ui]`

| 键 | 默认 | 说明 |
| --- | --- | --- |
| `tnum` | `true` | 是否冻结等宽数字（Sarasa UI 的 `isTNUM`） |
| `tnum_exclude` | `["U+002D"]` | 不参与 tnum 的码位（Sarasa 跳过连字符） |
| `quote_source` | `latin` | `latin` = 半宽引号；`base` = 全宽引号 |
| `quote_ranges` | ASCII/弯引号等 | `ui` 变体要削减边距的引号码位 |
| `quote_margin` | `20` | `ui` 变体从每个引号左右各削减的 font units，advance 相应减少 `2 × margin` |
| `line_gap` | `-50` | `ui` 变体加到 `hhea.lineGap` 与 `OS/2.sTypoLineGap` 上的增量（负值更紧） |

`quote_margin` 与 `line_gap` **只在构建 `ui` / `ui-mono` 变体时生效**。

## `[mono]`

| 键 | 默认 | 说明 |
| --- | --- | --- |
| `ranges` | `merge.donor_ranges` | 参与半角化的码位；省略时使用 `donor_ranges` |
| `ratio` | `0.5` | 目标宽度 = CJK 字宽 × `ratio`，0.5 即严格 2:1 |
| `cjk_reference` | `U+4E2D` | 用哪个码位测量 CJK 字宽 |
| `fit` | `center` | `center` = 居中到目标宽度；`scale` = 超宽时先水平缩放再居中 |

Mono 变体会把 `ranges` 内的所有字形 advance 强制为目标宽度，并把 `post.isFixedPitch` 置 1。它只改度量/轮廓，不改变 feature 冻结结果。

## `[metrics]`

全部可省略。省略时：`ascender = 0.88 * UPEM`，`descender = -0.12 * UPEM`，`lineGap = 0`，`usWinAscent/Descent` 取「配置值」与「实际字形极值」的较大者，并设置 `fsSelection.USE_TYPO_METRICS`。

| 键 |
| --- |
| `ascender` / `descender` / `line_gap` |
| `typo_ascender` / `typo_descender` / `typo_line_gap` |
| `win_ascent` / `win_descent` |

## `[verify]`

| 键 | 默认 | 说明 |
| --- | --- | --- |
| `required_chars` | `["A","a","0","中","あ","한","→","…","—"]` | 必须出现在 cmap |
| `min_glyphs` | `1000` | 最小字形数 |
| `max_size_mb` | `80` | 单文件大小上限 |

验证项（任一失败即失败）：

1. sfnt 版本为 TrueType、UPEM 符合预期；
2. 字形数、必需字符；
3. nameID 1/2/6/16、`usWeightClass`、`USE_TYPO_METRICS`；
4. 冻结 tag 已从 GSUB 消失；
5. `ui.tnum` 时 ASCII 数字 advance 全相等；
6. `mono` 变体时 `mono.ranges` 内所有 advance 等于目标宽度；
7. 文件大小；
8. Unhinted 无 bytecode / Hinted 有 bytecode。

## 常见变体写法

**多 Base × 多 Override（自动组合）**

```toml
[[sources]]
id = "cjk"
role = "base"
label = "Shanggu Sans"
repo = "GuiWonder/Shanggu"
asset = "ShangguSansTTFs.7z"
member = "ShangguSans-{style}.ttf"

[[sources]]
id = "source-han"
role = "base"
label = "Source Han Sans"
repo = "adobe-fonts/source-han-sans"
asset = "SourceHanSans.ttc.zip"
member = "SourceHanSans-{style}.ttf"

[[sources]]
id = "inter"
role = "override"
label = "Inter"
repo = "rsms/inter"
asset = "Inter-4.1.zip"
member = "extras/ttf/Inter-{style}.ttf"
```

上面会得到 2 个组合：`cjk--inter` 与 `source-han--inter`。

**只构建部分组合，并逐组合指定变体**

```toml
[[combos]]
id = "shanggu-inter"
base = "cjk"
override = "inter"
name = "Mgever Sans Shanggu Inter"
postscript_prefix = "MgeverSansShangguInter"
variants = ["default", "ui"]

[[combos]]
id = "shanggu-inter-mono"
base = "cjk"
override = "inter"
name = "Mgever Mono Shanggu Inter"
postscript_prefix = "MgeverMonoShangguInter"
variants = ["mono", "ui-mono"]
```

**Gothic（全宽引号）**

```toml
[ui]
quote_source = "base"
```

**宽松引号 + Mono 2:1**

```toml
[ui]
quote_margin = 10
line_gap = -20

[mono]
ratio = 0.5
fit = "scale"
```

**冻结编程连字**

```bash
fontmgever build --freeze calt,dlig,ss01,ss02
```

或在 `[freeze.latin]` 的 `tags` 里加上，并同时从 `drop` 中移除。

**固定只构建 Regular/Bold**

```toml
[family]
weights = ["Regular", "Bold"]
```
