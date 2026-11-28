# 发布与运维

## Workflow 全景

| 文件 | 触发 | 作用 |
| --- | --- | --- |
| `ci.yml` | push / PR | 离线测试 + 配置校验 |
| `watch-upstream.yml` | 每小时 / 手动 | 比对上游 Release，提交 state，派发构建 |
| `build.yml` | 手动 / 被 watch 通过 `workflow_dispatch` 调起 | 按组合 × 变体 × 字重 matrix 构建、打包、发布 Release |

## 仓库设置清单

仓库文件只能描述模板与工作流部分，以下设置需要在 GitHub 网页端完成：

1. **Labels**：创建 `Bug`、`New` 标签；`Bug` 表单（[`.github/ISSUE_TEMPLATE/1-Bugs.yml`](../.github/ISSUE_TEMPLATE/1-Bugs.yml)）会在新建 Issue 时自动引用它们。
2. **Issue Types**：在仓库 Issues 设置中启用 `Bug`、`Feat` 两种类型。
3. **Discussions**：开启讨论区，[`.github/ISSUE_TEMPLATE/config.yml`](../.github/ISSUE_TEMPLATE/config.yml) 的「GitHub 讨论区」链接指向它。
4. **联系邮箱**：`config.yml` 中的维护者邮箱为 `meng-yc@outlook.com`，如需更换请同步修改。
5. **Issue 文件**：Issue 表单与联系方式已经在 `.github/ISSUE_TEMPLATE/` 中；[`CONTRIBUTING.md`](../CONTRIBUTING.md) 已在 README 中链接。
6. **编辑器**：`.vscode/settings.json` 开启 Markdown 链接校验（`markdown.validate.enabled`）。

## 首次上线清单

1. 仓库默认分支为 `main`；`state/upstream.json` 允许被 bot 提交。
2. Settings → Actions → General → Workflow permissions：**Read and write**。
3. 手动执行一次 **watch upstream**：
   - 若上游解析成功且 state 有变化，会提交 `state/upstream.json` 并派发构建；
   - 也可直接在 **build** 里点 `Run workflow`，`reason` 填 `initial build`。
4. 第一次构建建议先只跑一个 Regular：
   - 手动 dispatch 目前不支持选字重；可临时把 `[family] weights = ["Regular"]` 提交后再改回，或在本地 `--weights Regular` 验证。
5. 确认 Release 附件数量与配置一致：`组合数 × 构建变体数 × Hinting 变体数`。每个附件形如 `{combo PS 前缀}{变体后缀}-{version}-{Unhinted|Hinted}.7z`；各文件 SHA-256 见 Release Notes 表格。

## 手动构建

```bash
gh workflow run build.yml -f reason="manual test" -f freeze="calt,dlig"
```

`freeze` 为空时使用配置里的冻结列表。该输入会走 `fontmgever build --freeze ...`。

本地只想构建某个组合/变体时：

```bash
fontmgever build --config configs/font-fusion.toml \
  --combo shanggu-inter --variant ui --weights Regular --hinting unhinted
```

`--combo` / `--variant` 支持逗号分隔多个值；`--variant` 是风格变体（`default` / `ui` / `mono` / `ui-mono`），与 Hinting 是两个独立维度。

## 上游状态

`state/upstream.json`：

```json
{
  "schema": 1,
  "checked_at": "2026-11-28T04:00:00+00:00",
  "sources": {
    "cjk": {"repo": "owner/cjk-font", "tag": "1.000", "asset": "XxxSansTTFs.7z", "size": 0, "sha256": "..."},
    "latin": {"repo": "owner/latin-font", "tag": "v1.0", "asset": "Xxx-1.0.zip", "size": 0, "sha256": "..."}
  }
}
```

比较的是 `tag + asset size + sha256`。即使上游「重新上传同名 asset」也能发现。

`check-upstream` 只在有变化时写文件，所以不会每小时产生空提交。

## 构建矩阵

`prepare` 的 `plan` 会展开成 matrix，每个条目是一个「组合 × 风格变体 × 字重」：

- 组合来自自动 `base × override` 或显式 `[[combos]]`；
- 变体来自 `output.variants` 或组合级 `variants`；
- 字重 = 该组合 base 与 override 都存在的交集（`weights = "auto"` 时）；
- 上游新增/删除字重会自动增减 matrix 条目。

`build` 的每个 job：

1. `actions/cache` 复用 `.cache/downloads`（key 含 state 与 config 的 hash）；
2. `apt-get install ttfautohint`；
3. `fontmgever build --combo <id> --variant <variant> --weights <style> --hinting config`；
4. 上传 `dist/`。

`release` 汇总所有 artifact → `fontmgever package`（按组合/变体分组打 7z）→ `gh release create`。

Tag 形如 `v2026.11.28-42`（日期 + run number），避免同一天多次构建冲突。

## 缓存与体积

- 上游归档可能有几十 MB，单 job 只解出一个组合/变体/字重；
- 组合/变体越多 matrix 条目越多，但上游缓存命中时下载只发生一次；
- GitHub Release 单资产上限 2 GB，实测单字重 TTF 约 20–40 MB，整套 7z 在数百 MB 量级，注意仓库配额与 Actions 存储。

## 常见问题

**`ttfautohint is not installed`**
CI 已安装；本地请装 ttfautohint，或用 `--hinting unhinted` / `output.hinting = "none"`。构建开始前就会报错，不会白跑。

**`GitHub API rate limit reached`**
设置 `GITHUB_TOKEN`（Actions 里自动注入）。未认证的 60 次/小时在 matrix 下很容易打满。

**`member pattern ... is ambiguous`**
说明同一模式在 archive 里命中多个文件。把 `member` 写得更具体（带目录前缀，如 `path/to/MySans-Regular.ttf`）。错误信息会列出候选。

**`no member matches ... for style 'SemiBold'`**
该上游没有这个字重。用 `weights = "auto"`，或从 `[family] weights` 里删掉它。不要用 `weight_map` 把 SemiBold 指向 Medium——那会产出字重标注错误的文件。

**`no member matches ... for style 'Regular'`（但字体明明存在）**
说明 `member` 模式与压缩包内布局不一致。错误信息会列出压缩包里的 `.ttf/.otf/.otc` 成员；把模式改成实际 basename，或对西文源使用 `path/to/Xxx-{style}.ttf` 这种带目录的完整路径。

**`feature 'calt' ... cannot be baked`**
`calt` 是上下文/连字 feature，不能 bake。把 `contextual = "promote"`（默认），或对该 tag 用 `drop`。

**Hinted 版在低分屏发虚**
ttfautohint 对 CJK 的 hint 是通用策略。可尝试调整 `hint_args`（例如 `--hinting-range-max=48`），或只发布 Unhinted。Sarasa 使用自研 Chlorophytum，效果不同。

**Release 发布成功但字体名重复/不显示**
检查 `family.names` 与 `postscript_prefix` 是否与其他已安装字体冲突；并确认 `state` 对应的是预期上游版本。

## 换字体后要改什么

只改 config：

1. `[[sources]]` 的 repo/asset/member/role；
2. `weight_map`（如果两侧字重命名不同）；
3. `donor_ranges`（哪些码位归 override）；
4. 多组合时的 `[[combos]]`（base/override/variants/名称）；
5. `family.name` / `postscript_prefix` / `project.id`；
6. `[merge] upem`（如果 base 不是 1000）；
7. `[verify] required_chars`（如果字符集不同）。

`freeze`、`hinting`、`package`、`release` 流程完全复用。
