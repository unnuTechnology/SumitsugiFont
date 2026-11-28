# 元信息修改指南

本仓库的字体身份全部集中在 [`configs/font-fusion.toml`](../configs/font-fusion.toml)。构建引擎不会从代码里读取任何字体名，改完配置后重新构建即可。

> 当前值（`Mgever Fusion`、`Mgever Sans …`、`墨格黑体 …`、`MGEV`）是本地测试用的**占位身份**。发布前至少要改完下面第 1～4 节。

## 1. 项目信息

位置：`[project]`

| 键 | 作用 | 当前值 |
| --- | --- | --- |
| `id` | build-info / Release Notes 里的项目短名 | `mgever-fusion` |
| `name` | 人类可读项目名，也是 Release 标题 | `Mgever Fusion` |
| `description` | nameID 10 与 Release Notes 首段 | `Shanggu Sans fused with …` |
| `license` | 仅支持 `OFL-1.1`，决定 nameID 13 与 7z 内许可证 | `OFL-1.1` |

## 2. 家族级信息

位置：`[family]`

| 键 | 作用 | 注意 |
| --- | --- | --- |
| `name` | 回退家族名 | 实际由 `[[combos]]` 覆盖，但建议一起改 |
| `postscript_prefix` | 回退 PS 前缀 | 不能有空格；最终会做标识符清洗 |
| `version` | nameID 5 / `head.fontRevision` / 7z 文件名 | 改版本号会改变产物文件名 |
| `vendor_id` | OS/2 `achVendID` | 正好 4 个字符，不足会右补空格 |
| `designer` | nameID 9 | 建议列全上游作者 |
| `copyright` | nameID 0（仅 en_US） | **必须保留 Shanggu / Inter / Fira Code 的版权声明** |
| `license_url` | nameID 14 | 省略时按 OFL 默认值 |
| `version` / `weights` | 版本与字重 | `weights = "auto"` 表示取组合内两源的交集 |

## 3. 本地化家族名

位置：

```toml
[family.names.en_US]
[family.names.zh_CN]
```

以及每个组合自己的覆盖：

```toml
[[combos]]
...
[combos.names.en_US]
family = "..."
[combos.names.zh_CN]
family = "..."
```

规则：

- `family.names.<locale>.family` 是中文/英文家族名，写入 nameID 1 / 16 / 21；
- 多组合时每个组合的最终家族名必须唯一，否则加载配置就会报错；
- `ui` / `mono` 变体会自动追加 ` UI` / ` Mono` 后缀，**不要**在基础家族名里再写一遍；
- 支持 `en_US` / `zh_CN` / `zh_TW` / `zh_HK` / `ja_JP` / `ko_KR`，但 Mac 平台记录只写英文。

## 4. 每个组合的名称与前缀

位置：两个 `[[combos]]`

| 键 | 当前值（Inter） | 当前值（Fira Code） |
| --- | --- | --- |
| `id` | `shanggu-inter` | `shanggu-fira` |
| `name` | `Mgever Sans Shanggu Inter` | `Mgever Code Shanggu Fira` |
| `postscript_prefix` | `MgeverSansShangguInter` | `MgeverCodeShangguFira` |
| `variants` | `["ui"]` | `["mono"]` |

- `id` 只用于 CLI 选择（`--combo`）、中间目录和 build-info，允许字母、数字、`.`、`_`、`-`；
- `postscript_prefix` 决定 nameID 6 与 TTF/7z 文件名，例如 `MgeverSansShangguInterUI-Regular.ttf`；
- 两个组合的前缀必须不同；变体后缀 `UI` / `Mono` 会自动追加，不要手写；
- 改 `variants` 才会改变产物类型。当前设计是 **Inter 只出 UI、Fira Code 只出 Mono**；要同时出 default，改成 `["ui", "default"]` 即可。

## 5. 上游版本

位置：`[[sources]]` 的 `release`

| source | 当前固定 tag | 资产 |
| --- | --- | --- |
| `shanggu` | `1.028` | `ShangguSansTTFs.7z` |
| `inter` | `v4.1` | `Inter-4.1.zip` |
| `fira` | `6.2` | `Fira_Code_v6.2.zip` |

固定 tag 可复现；改成 `"latest"` 则由 `watch-upstream` 跟随最新 Release。升级上游后如果字重命名变化，需要同步 `style_candidates` / `weight_map`。

## 6. 不需要改的

- `[merge].donor_ranges`：决定哪些码位从西文取。当前包含 `U+2000-206F`，即半宽引号；想保留 Shanggu 的全宽标点，删掉这一行。
- `[freeze.inter]`：已按要求冻结 `calt` / `dlig` / `ss01` / `ss02`。
- `[ui]` / `[mono]`：UI 引号边距、行距与 Mono 2:1 的实现参数；除非要调整观感，一般不动。
- `[verify]`：发布前硬校验；`required_chars` 可按最终字符集增删。

## 7. 改完后的自检

```bash
fontmgever plan --config configs/font-fusion.toml
fontmgever build --config configs/font-fusion.toml \
  --weights Regular --hinting unhinted
```

然后检查：

- `dist/verify/<combo>__<variant>__Regular.json` 的 `family` / `postscript` 是否是预期名称；
- `dist/ttf/` 文件名是否与 PS 名一致；
- 字体属性面板里的家族名、样式名、版本、版权是否为预期值；
- `nameID 1/2/6/16/17` 是否同时正确（Windows 传统分组与现代应用会读不同字段）。
