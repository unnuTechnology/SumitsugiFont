# 常见问题（FAQ）

构建/发布报错的逐条排查见[发布与运维](releasing.md#常见问题)；本页偏使用概念。

Q: **Inter 的 `calt` / `dlig` 已经冻结，为什么成品的 GSUB 里还能看到这两个 tag？**

A: 因为 Shanggu Sans 自己也有 `calt` / `dlig` 特性。冻结只作用于 override：Inter 的 lookup 被改挂到 `rlig`（默认开启、不可关闭），而 Shanggu 的同名特性原样保留。校验因此只要求「override 的冻结 tag 不再残留」，不会误报 base 自带的 tag。想看 Inter 的连字是否生效，应检查 `rlig` 与 `ss01` / `ss02` 是否已从 Inter 的 feature 列表中消失。

Q: **为什么只构建出 5、6 个字重？Thin / SemiBold 去哪了？**

A: `weights = "auto"` 取的是该组合的 base 与 override 都真实存在的字重交集。CJK 源没有的字重会被跳过，而不是拿邻近字重复制——那会产出字重标注错误的文件。想要完整 Thin–Heavy，换一个 9 字重的 CJK 源即可，只改 `sources`，代码不动。

Q: **提示 `ttfautohint is not installed` 怎么办？**

A: 安装 `ttfautohint`（Ubuntu/Debian：`sudo apt install ttfautohint`；macOS：`brew install ttfautohint`），或用 `--hinting unhinted`，或把 `output.hinting` 设为 `"none"`。构建开始前就会报错，不会白跑一遍再失败。

Q: **Hinted 和 Unhinted 该发哪个？**

A: 两个都发。Unhinted 是干净轮廓，适合高分屏与现代渲染；Hinted 加了 bytecode，低分屏更锐利，但 CJK 提示是通用策略。文件名与 7z 包名已经区分，用户可自选。

Q: **为什么 `calt` 不能 `bake`？**

A: `bake` 只处理单替换（直接改写 `cmap`）。`calt` / `dlig` 是上下文或连字替换，无法用 cmap 表达；默认 `contextual = "promote"` 把它改挂到 `rlig`，或对该 tag 用 `drop`。强行 bake 会报错，这是刻意的。

Q: **上游重新上传了同名 asset，watcher 能发现吗？**

A: 能。state 比较的是 `tag + asset size + sha256`，不只是 tag；同名资产内容变了也会触发构建。

Q: **换一款字体要改什么？**

A: 只改配置：`[[sources]]` 的 repo / asset / member、`weight_map`（两侧字重命名不同时）、`donor_ranges`（哪些码位归西文）、家族名与 PostScript 前缀、`upem`（base 不是 1000 时）、`required_chars`（字符集不同时）。完整清单见[使用指南](quickstart.md#5-换字体后要改什么)。

Q: **合并后超过 65535 个字形怎么办？**

A: 当前流水线输出标准 TrueType `glyf` 表，最多 65535 个字形。Noto CJK 全家桶 TTC（65,535 字形）再叠加西文补字后容易越界；fontTools 会切到 beyond-64k 的大写表，而后续校验与 `ttfautohint` 不支持这种形态。请改用区域子集字体（如 Google Fonts 的 Noto Sans SC，约 3 万字形），或用 `merge.drop_base_ranges` 缩小字符集；越界时构建会给出明确错误而不是产出不可用字体。

Q: **能完全离线构建吗？**

A: 可以，但需要本地字体：`fontmgever build --base path/to/cjk.ttf --donor path/to/latin.ttf`（两者必须成对，且仅适用于单组合配置）。仓库内的 28 个测试本身就是离线的。

Q: **UI 变体做了什么？**

A: 参考 Sarasa UI：对 `ui.quote_ranges` 内的引号左右各削减 `ui.quote_margin` 个 font units，并把 `ui.line_gap` 加到行距上（默认 `-50`）。它只改 `hmtx`/`glyf`/`hhea`/`OS/2`，不会改变 `[freeze.*]` 的 feature 冻结结果。

Q: **Mono 变体怎么做到中英 2:1？**

A: 以 `mono.cjk_reference`（默认 `U+4E2D`）的字宽为基准，把 `mono.ranges`（默认 `merge.donor_ranges`）内所有字形的 advance 强制为目标宽度（默认 `0.5 × CJK 字宽`），可选 `fit = "center"` 居中或 `"scale"` 超宽时水平缩放。适合「CJK 等宽 + 西文等宽」的合并。

Q: **多个 base / override 会怎样输出？**

A: 不写 `[[combos]]` 时自动做笛卡尔积；Release 会输出每个组合 × 每个组合变体 × 每个 Hinting 变体的 7z，文件名形如 `{组合 PS 前缀}{变体后缀}-{version}-{Unhinted|Hinted}.7z`。只想输出部分组合时用显式 `[[combos]]`。
