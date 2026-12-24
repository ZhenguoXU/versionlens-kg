# P0 工程化分期实施与验证

## 1. 本次建设位置与边界

2026-12-24：P0 原定工程出口已通过验收；本次仅做独立可验证的工程化增强，P1 尚未启动。
目标是保证研究代码可重复使用、可回归、可封装，不增加 API 覆盖、风险规则、LLM 或 Agent 功能。
本项目的运行时只依赖 Python 标准库。构建 wheel 的 setuptools 与 wheel 是构建工具而非运行时依赖；本次仅使用本机已有版本，不安装、下载或发布。

## 2. 结构与接口

```text
versionlens-kg/
  versionlens_kg/      # 唯一当前实现：数据验证、扫描、规则、报告、CLI
    __init__.py
    __main__.py
    paths.py          # 源码目录 / wheel 内的证据资源定位
    models.py
    evidence.py
    changes.py
    scanner.py
    assessment.py
    report.py
    cli.py
  data/p0/            # 官方证据、评测数据、原始结果与验收材料
    archive/          # 公开原基线子集；完整历史档案仅本地
    packaging_regression.json
  tests/              # 原始 P0 回归及包入口回归
  scripts/            # 无运行时依赖的本地/CI 检查与可选 wheel 验证
  .github/workflows/  # 手动触发的 CI 配置，尚未远端执行
  pyproject.toml       # 包元数据、构建配置及命令入口
```

根目录原 `models.py`、`evidence.py`、`changes.py`、`scanner.py`、`assessment.py`、`report.py`、`cli.py` 保留兼容导入层，指向同一个包模块，而非复制维护两份实现。
原 `cli.py` 命令仍可运行，当前建议使用 `python -B -m versionlens_kg`。
从源码使用时读取 `data/p0/` 的唯一正式证据与变化目录；wheel 构建将这两份 JSON 按字节装入包内 `_catalogue/`，避免独立维护副本。
安装包若缺资源，应由原校验流程报告证据不足，不从工作目录或无关相邻目录猜测数据位置。
`evaluate_p0.py`、`verify_real_case.py`、`replay_pair.py` 仍是仓库研究工具，不纳入运行时 wheel。
包名 versionlens-kg、模块名 versionlens_kg、命令名 versionlens；版本 0.1.0.dev0 仅为未发布的开发标识。
元数据 Python 下限为 3.11，已知本地基线为 CPython 3.11.8；其他版本的兼容性尚不能由该下限推断。

## 3. 无依赖运行与自动化验收

从项目根目录，以既有 Python 3.11.8 执行：

```powershell
python -B -m versionlens_kg data/p0/controlled_cases --source 3.12 --target 3.13
python -B cli.py data/p0/controlled_cases --source 3.12 --target 3.13
python -B scripts/check_project.py --public-only
```

第一、二条应产生同一报告和退出状态。第三条是公开检查与 CI 共用入口：
1. 校验公开的原基线子集（52 个原文件及 1 个子集清单）和原基线摘要；
2. 运行 unittest（85 项中 80 项通过，5 项明确跳过仅本地原件相关验证）；
3. 重算 40 例开发基线，核对全部字段，只有预先记录的代码指纹变化被允许；
4. 公开检查不会重新读取本地完整档案或外部原始报告。

具备原始本地保留材料时，执行不带 `--public-only` 的 `python -B scripts/check_project.py`：额外校验完整 79 文件档案并执行全部 85 项测试及原始报告校验，不下载、扫描或执行候选源码。

原始 P0 基线的 analyzer_python 是 3.11.8，门禁严格核对此版本；新解释器验证须另记结果，不能忽略版本差异。运行失败以非零退出码结束。
GitHub Actions 工作流 `.github/workflows/p0-checks.yml` 使用 Windows 与 Ubuntu 矩阵以及指定 Python 3.11.8，仅配置 workflow_dispatch 手动触发、只读仓库权限、不保留 checkout 凭据，不安装 Python 项目依赖，不执行外部候选源码。
工作流已配置为公开检查模式，尚未触发或远端验证；未来运行时 runner 可通过 Actions 提供指定解释器（若未缓存会获取），与本次本地不下载约束分开。待用户批准远端流程后再开启并按需要加入 push/PR 自动触发。

## 4. 本地 wheel 验证（可选，非安装）

现有环境已经有 setuptools 68.2.2 / wheel 0.41.2，可运行：

```powershell
python -B scripts/check_wheel.py
```

脚本先检查构建工具是否存在，缺失时失败，不自动安装。使用已安装的 setuptools 构建后端在被忽略的临时目录构建本地 wheel，检查文件清单、入口元数据和两份证据数据的字节，解包到临时目录后从仓库外运行模块及 console entry 对应函数，对比完整报告。它没有安装发行包、生成系统命令、留存发布产物或发布到任何平台。
发布前另在获授权的新隔离环境验证真实安装后的 `versionlens` 命令、sdist（源代码分发包）、发行许可和多版本/多平台兼容性。

## 5. 历史证据与本次结果

打包前完整自有项目文件（78 个 manifest 条目与 manifest 自身，共 79 个成员）封存于本地 `data/p0/archive/p0-pre-packaging.zip`，不是已提交 Git 快照，不包含 .git、IDE 缓存、外部候选源码或原始外部 ZIP，但包含原扫描报告，故不纳入公开提交。每个成员的字节与打包前清单核验；原 manifest 内原有记录与摘要不回填或重写。
`data/p0/baseline_result.json`、40 例数据和标签、官方证据、ChangeEvent、真实案例记录和原始报告以及 P0 原验收文档均保持原样。
`data/p0/packaging_regression.json` 记录原基线和档案摘要及迁移后的代码指纹；本次重新计算的语义指标、位置、参数、对象/保护、事件及证据结果均与原基线一致，而代码指纹因实际模块路径、导入、入口及资源定位发生变化。
本地 `worktree_manifest.json` 是此前工程化后的工作树清单，而不是公开提交；其原文件保持不变。公开文件清单使用独立的 `public_snapshot_manifest.json`，以拟提交 Git blob 字节为准。
注意：`.gitattributes` 令当前 Python/配置文本使用 LF，并对原始证据、受控样本、原基线、真实封存报告及配对树使用不进行文本换行转换的规则。尤其保留原报告 CRLF/BOM 字节，不能因 Git 换行转换使原始哈希失效。

### 2026-12-24 本地实现验证

- `python -B scripts/check_project.py`：退出 0，84/84 unittest 通过（新增 10 项），40 例的所有非代码指纹字段与原基线一致。
- `python -B scripts/check_wheel.py`：退出 0，本机构建 wheel，10 个 Python 模块、2 份正式证据数据完整，从解包目录运行的模块及 console entry 对应函数与源码报告完全一致。没有安装或留存发行产物。
- 在临时目录仅解包本项目打包前档案，重新执行其中原 `evaluate_p0.py`，与原保存基线的全部 JSON 字段一致（包括原代码指纹）。未执行外部被扫描源码。
- `verify_real_case.py` 使用既有 ZIP、源码树和原始报告进行完整性校验：26 个 ZIP 成员、26 个提取文件匹配，原报告逐字节一致；未重新扫描或运行候选程序。
- 本地 YAML 解析验证工作流结构（手动触发、Windows/Ubuntu 矩阵、只读权限），未运行远端工作流；未重新运行双版本机制实验。

### 公开准备复核（2026-12-24）

上游固定快照未发现明确许可，原扫描报告包含源码表达式。因此完整报告、包含该报告的 79 成员历史档案及本地工作树清单均保留但排除出公开提交；公开保留追溯记录、数据摘要和自建受控样例。公开原基线子集 `data/p0/archive/p0-public-baseline.zip` 是单独的 53 成员档案，不替代、不重命名、不冒充完整档案。原文件内容未删除。真实案例来源记录与原始 SHA-256 保持不变。

本轮完整本地检查 85/85 通过；公开检查 80 通过、5 明确跳过本地原件相关验证。后者不代表真实报告重新验证。当前 CI 仍为手动触发、尚未远端运行。没有下载、安装依赖或重新扫描外部仓库。

## 6. 分期工程化待办

| 时机 | 工作 | 前置条件或理由 |
| --- | --- | --- |
| 现在之后的归档关口 | 审核已有 Git 暂存项、完整变更、远程访问范围、正式版本标签 | 本次仅准备适于公开的本地提交；远端推送、标签和发行仍需另行确认 |
| CI 首次远端验证 | Windows/Ubuntu 实跑、锁定 action 版本、再按需求启用自动触发 | 需要用户授权提交推送/远端触发；本地运行不是远端结果 |
| 接口稳定后（P1 开发过程中） | 对核心数据契约逐步补类型标注和可验证 schema，必要时拆分复杂分析逻辑 | 避免在新图谱接口尚未设计时预先抽象或改变 P0 规则 |
| 引入开发依赖获批后 | pytest、覆盖率、lint/format、静态类型检查、pre-commit | 当前 unittest 门禁已可用，未安装 pytest/ruff 等；确定工具、来源与版本后再申请授权 |
| 真实数据扩充/P1 | 多 API、多版本、多仓库、留出集、真实负例、知识检索评测和性能基线 | 这些依赖独立样本、P1 研究方案、实测资源；不把当前 40 个开发样本当真实精度 |
| P2/Release | FastAPI、服务接口、鉴权与资源限制、运行超时/并发、监控日志、Docker、CI/CD、发行许可、安装与源码分发测试 | 后续 API、知识库与 Agent 设计稳定且环境获授权后再建设；避免为尚不存在的系统部署功能过度工程化 |

本阶段没有扩大 P0 的两项迁移变化覆盖，没验证整个仓库安全性，也没有开展 P1 研究实验。
