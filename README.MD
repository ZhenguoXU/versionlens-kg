# VersionLens-KG

**Evidence-backed API migration impact assessment and knowledge engineering research.**

面向研发团队的 API 版本升级影响评估与知识增强研究项目。当前公开内容对应 **P0 确定性、可复现的研究原型**：在不调用大模型、不执行被扫描源码的情况下，依据版本化官方证据及代码上下文生成可追溯的升级影响报告。P1、P2 尚未实现。

[项目网站](https://zhenguoxu.github.io/versionlens-kg/) · [40 个受控案例](https://zhenguoxu.github.io/versionlens-kg/#cases) · [评测结果](https://zhenguoxu.github.io/versionlens-kg/#benchmarks) · [使用文档](https://zhenguoxu.github.io/versionlens-kg/#docs)

## 当前支持范围

Python **3.12 → 3.13** 的 `pathlib.Path.glob`，两个独立变化：

- 签名：新增仅限关键字参数 `recurse_symlinks`。
- 行为：以独立 `**` 路径分量结尾的模式在 3.13 可以返回普通文件及目录。本阶段重点判断新增非目录结果进入 `iterdir()` 的条件风险，并区分同一结果的 `is_dir()` 保护与根目录检查。

`risk` 表示有证据和静态上下文支持的潜在风险；`not_impacted` 仅排除特定变化或风险机制；`unknown` 表示身份、版本、参数、证据或覆盖不足。不作整个仓库的安全结论，不涵盖所有 Python 迁移问题。

## 系统结构

```text
官方文档 → Evidence → ChangeEvent
                           ↓
Python 仓库 → AST → CallSite / 调用上下文
                           ↓
                 版本、API、条件匹配
                           ↓
            确定性评估 → JSON 升级报告
```

| 位置 | 职责 |
| --- | --- |
| `versionlens_kg/models.py`、`evidence.py`、`changes.py` | 数据契约、证据校验与变更事件（均为包内模块） |
| `versionlens_kg/scanner.py` | AST 调用识别、位置、参数、绑定和保护条件 |
| `versionlens_kg/assessment.py` | 确定性逐调用、逐变化评估 |
| `versionlens_kg/report.py`、`cli.py` | 只读仓库扫描、JSON 报告和命令入口（包内） |
| `data/p0/` | 官方证据、40 个开发案例、标签、原基线和来源记录 |
| `evaluate_p0.py`、`replay_pair.py` | 基线评测、固定目录双版本机制复现 |
| `scripts/check_project.py`、`tests/` | 本地/公开检查、自动化回归 |
| `pyproject.toml`、`scripts/check_wheel.py` | 开发包元数据、本地 wheel 构建验证 |
| `docs/` | 设计、验收、复现和工程化分期 |

根目录旧模块是兼容入口，实际实现集中在 `versionlens_kg/`。

## 快速运行

仅需 Python 标准库。原基线和本地验证使用 CPython 3.11.8，当前没有验证所有 Python 版本。从仓库根目录运行：

```powershell
python -B -m versionlens_kg data/p0/controlled_cases --source 3.12 --target 3.13
python -B scripts/check_project.py --public-only
python -B evaluate_p0.py
```

将目录参数替换为授权检查的 Python 仓库即可；原 `python -B cli.py` 入口仍兼容。报告输出 JSON 到标准输出，不自动安装依赖或执行被扫描源码。CLI 退出 0 仅代表报告没有覆盖诊断，仍可能包含风险或未知；退出 2 表示输入、证据或扫描诊断，详见 [P0 设计](docs/P0.md)。

可选择使用已安装的构建工具执行 `python -B scripts/check_wheel.py`，在临时目录构建并验证 wheel，不安装、发布或保留发行产物。开发版本为 0.1.0.dev0。

## P0 验证结果（2026-12-24）

| 检查 | 实际结果与限制 |
| --- | --- |
| 完整本地测试 | 85/85 通过；包括原 74 项、包化回归及公开基线子集校验 |
| 公开检查 | 85 项中 80 项通过、5 项明确跳过本地保留材料相关验证 |
| 合成开发集 | 40/40 标签一致：10 risk、6 not_impacted、24 unknown；确定性覆盖率 40%；非留出集，非真实世界精度 |
| 旧基线 | 原始结果文件保留；包化后所有非代码指纹字段一致；打包前原代码复跑能完全匹配旧基线 |
| 双版本固定目录 | 既有 CPython 3.12.16/3.13.16 本地复核报告 verified；固定树上的机制验证，原始运行 JSON 未留存，本轮未复跑 |
| 真实案例 | 既有 MusicOrganizer 固定提交报告经校验；没有重新下载、扫描或执行外部仓库 |
| CI | 已配置手动触发 Windows/Ubuntu 检查；尚未触发，未宣称远端通过 |

固定目录配对复现需要两套已有且受信的解释器：

```powershell
python -B replay_pair.py --python312 "<已有 3.12 解释器>" --python313 "<已有 3.13 解释器>"
```

## 真实仓库案例与证据公开边界

来源：[MusicOrganizer 固定提交](https://github.com/BangaWanga/MusicOrganizer/blob/b4be2599a77c5efbeec56ca1eef381d2d30c2455/files.py#L7-L15)。
9 个 Python 文件中 8 个完成扫描，`recorder.py:21` 的 IndentationError 是覆盖缺口。149 个语法调用中，1 个为确认目标、2 个为其他已解析 API、146 个身份未解析；逐事件判断为 risk=1、not_impacted=1、unknown=146。目标位于 `files.py:9` 与下游 `files.py:11`，风险取决于非目录结果实际到达后续遍历。真实程序未运行，不代表实际故障、整仓安全或真实精度。

[来源、哈希和标注记录](data/p0/real_case_musicorganizer/record.json) 已保留。上游固定快照未发现明确再分发许可证，包含其源码表达式的完整原始扫描报告及完整历史档案仅本地保留，未纳入公开提交。公开项目不提供外部源码、历史原件或现成完整报告；公开检查不会冒充对这些资料的再次验证。具备合法原件的本地环境可单独执行 `python -B verify_real_case.py` 或完整 `python -B scripts/check_project.py`。

`data/p0/archive/p0-public-baseline.zip` 仅包含经过审查的原 P0 分析代码、受控开发样例、证据与原基线，另带子集清单；它不是本地 79 成员完整历史档案。原验收历史和局限见 [P0 验收记录](docs/P0_ACCEPTANCE.md)；详细工程化计划与公开/本地检查区分见 [工程化分期实施](docs/ENGINEERING.md)。

## 后续计划（未实现）

- **P1：** 版本化知识图谱、语义建模、智能检索及上下文感知证据子图选择算法，对比结构化、文本和图检索的公平基线。
- **P2：** 有边界的 Agent 多步补证与 Harness 执行控制，对照固定工作流。
- **Release：** 完善接口、部署、观测、许可和跨环境复现。

P0 已按限定范围验收。当前项目不宣称生产级交付、普遍迁移安全、独立真实世界精度或图检索算法增益。公开可见不等于授予软件再分发许可；项目发行许可待明确。


## 技术文章

- [Python 3.13 的 Path.glob("**") 变了：为什么检查了 is_dir() 仍可能出错？](https://zhenguoxu.github.io/posts/my-first-note/)
- [40 个样例全部符合预期，为什么系统的确定性覆盖率只有 40%？](https://zhenguoxu.github.io/posts/judgment-coverage/)
