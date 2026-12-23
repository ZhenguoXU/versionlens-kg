# VersionLens-KG

面向研发团队的 API 版本升级影响评估与知识增强研究项目。目前处于 P0 早期开发阶段：已实现证据筛选和源码调用提取的基础模块，但尚不是端到端的升级评估工具。


## 项目目标

项目希望结合源码静态分析、版本化知识和证据检索，识别依赖升级可能影响的 API 调用，并提供可追溯的判断依据。例如，Python 3.13 的 `pathlib.Path.glob` 文档包含 `recurse_symlinks` 参数，而 3.12 的签名不包含该参数。缺少目标版本的证据不等于证明该功能不受支持。

## 当前实现

- `evidence.py`：按 API 名称精确匹配，并检查目标版本是否在记录的 `applies_to` 中；返回匹配列表，无匹配时返回空列表。
- `scanner.py`：读取 UTF-8 源码并遍历 AST 的调用节点，返回文件、行号、原始表达式及 `api` 字段；`api` 目前固定为 `None`，尚未解析真实 API 身份。
- `tests/fixtures/`：包含手工整理的 3.12/3.13 `Path.glob` 文档证据和待扫描源码样本；`tests/test_evidence.py` 与 `tests/test_scanner.py` 提供 5 项自动化测试。

## 运行与验证

当前代码仅使用 Python 标准库，无需第三方依赖；以下命令在项目根目录执行。已在 Python 3.11.8 下通过 5 项测试。

```bash
python -m unittest discover -s tests -v
```

调用提取示例：

```bash
python -c "from scanner import scan_calls; print(scan_calls('tests/fixtures/scan_sample.py'))"
```

示例输出包含 `root.glob("*.txt")` 的调用记录；`api` 为 `None`，不能据此判断真实 API 身份或升级风险。

## 当前限制

证据仍是少量手工样本；扫描结果尚未与证据关联，也不能替代人工核对和测试。

## 后续计划

以下为规划，不代表已经实现：

- **P0**：完善 API 身份解析和版本匹配，关联调用与证据，生成可追溯的风险报告。
- **P1**：扩充版本知识与证据，探索知识图谱和检索。
- **P2**：探索 Agent 辅助分析与升级建议。
