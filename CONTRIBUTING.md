# 贡献指南

感谢你愿意为 Mgever Fusion 的字体配置、文档或构建引擎（FontMgever）贡献代码与反馈。本文件说明参与方式与开发约定；项目定位与使用方式见 [README](README.md)。

## 可以贡献什么

- **Bug 报告**：构建失败、产物命名/度量异常、发布流程问题等。
- **功能建议**：新的配置项、上游解析方式、校验规则等。请先说明使用场景与代价。
- **文档**：错别字、失效链接、表述不清、缺失的排错案例。
- **代码**：修复 Bug、补测试、实现已讨论过的功能。

## 提交 Issue 前

1. 先在 [Issues](https://github.com/unnuTechnology/MgeverFusion/issues) 中检索，确认不是重复问题。
2. 阅读[常见问题](docs/faq.md)与[使用指南](docs/quickstart.md)，确认不是用法问题。
3. Bug 请使用仓库的 Issue 模板，并尽量附上：
   - FontMgever 版本、Python 版本、操作系统与安装方式；
   - 完整命令与相关 TOML 片段（隐去 `GITHUB_TOKEN`、私有路径等敏感信息）；
   - 完整报错/traceback，而不是只有截图。
4. 多个问题请分开提交；不要提交无意义、重复或批量生成的 Issue。

## 开发环境

项目要求 **Python ≥ 3.11**，推荐使用 [uv](https://docs.astral.sh/uv/)：

```bash
git clone https://github.com/unnuTechnology/MgeverFusion.git
cd MgeverFusion
uv sync --extra dev
```

使用 pip 时：

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
```

## 本地验证

提交前请至少跑完以下检查：

```bash
uv run pytest -q          # 28 个离线测试，不联网
uv run ruff check .       # 静态检查
uv run ty check src       # 类型检查
```

测试使用 `tests/conftest.py` 中的合成字体，覆盖 freeze → subset → merge → naming → verify 全流程；新增行为请补对应测试。

需要验证真实上游时，可执行：

```bash
uv run fontmgever doctor
uv run fontmgever plan --config configs/font-fusion.toml
```

当前配置里的字体身份是本地占位值；发布前请按 [元信息修改指南](docs/metadata.md) 替换。

## 代码约定

- **配置驱动**：代码里不写具体字体名或上游仓库；字体相关决定放进 `configs/font-fusion.toml`。
- **失败要响**：校验与解析失败应抛出 `FontMgeverError` 子类异常，而不是打印警告后继续。
- **模块边界**：按[架构说明](docs/architecture.md)的模块职责放置新逻辑；CLI 只做参数解析与编排。
- **测试隔离**：新增测试必须离线可跑，不依赖下载真实字体。
- **风格**：保持已有类型标注与命名；`ruff check .` 必须通过。
- **文档**：README 只保留概览与链接，细节写进 `docs/`；改动链接后确认可跳转。

## 提交 Pull Request

1. 从 `main` 切出分支，命名如 `fix/member-pattern`、`feat/cache-resume`。
2. 提交信息使用 Conventional Commits，例如：
   - `fix(freeze): reject baking contextual lookups`
   - `docs(quickstart): clarify placeholder table`
   - `test(merge): cover UPEM scaling`
3. PR 描述中说明：动机、改动范围、验证方式；如有关联 Issue 请一并引用。
4. 确保 CI（pytest + 配置校验）通过。
5. 不要混入无关的格式化或重排改动。

> [!CAUTION]
>
> 无意义、低质量或批量生成的 PR 可能会被**不加说明的关闭**。

## 文档与本地化

- 文档以中文为主，术语与现有文档保持一致（Unhinted / Hinted、`bake` / `promote` / `drop`）。
- 使用 GitHub Flavored Markdown；提示框用 `> [!NOTE]`、`> [!WARNING]`、`> [!TIP]`、`> [!CAUTION]`。
- 相对链接必须能在仓库内直接打开；提交前可用编辑器的 Markdown 链接校验（`.vscode` 已开启 `markdown.validate.enabled`）。

## 许可

- 代码贡献按 [MIT 许可](LICENSE)提交；提交即表示你同意以该许可分发你的贡献。
- 生成字体按 SIL Open Font License 1.1 分发，见 [`assets/OFL.txt`](assets/OFL.txt)。
- 请勿提交版权不明或与 OFL 不兼容的字体、截图或上游资产。

## 行为准则

- 就事论事、保持友善；对不同使用场景保持耐心。
- 提问前先自行检索文档与 Issue；得到帮助后欢迎回帖补充结论。
- 维护者有权关闭不符合上述约定的 Issue / PR。
