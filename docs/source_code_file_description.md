# 源代码文件说明

本文档描述**项目根目录**下各源码子目录的职责及主要脚本的输入、输出路径。字段级说明见同目录 [`data_field_dictionary.md`](data_field_dictionary.md)。

## `src/utils/`

| 文件 | 作用 |
|------|------|
| `type_registry.py` | 加载并校验 `config/` 下实体类型、关系类型、关系模板与优先级互斥配置。 |
| `text_utils.py` | 词典最长匹配、后缀规则、jieba 名词短语等文本处理工具。 |
| `pattern_utils.py` | 关系模板所需的句内距离、触发词命中与置信度估计（由 `extract_relations.py` 调用）。 |
| `metrics.py` | 评测辅助：文本归一化与 P/R/F1 等工具函数（其它脚本可复用；`evaluate_extraction.py` 当前为自包含键级评测实现）。 |
| `neo4j_utils.py` | Neo4j 批量导入：CSV 读入、分批 `UNWIND`、从环境变量读取连接信息（供 `import_neo4j.py` 与后端共用）。 |
| `__init__.py` | 包初始化占位。 |

## `src/pipeline/`

| 文件 | 输入 | 输出 |
|------|------|------|
| `extract_pdf_text.py` | `config/corpus_config.yaml`，`data/raw_pdf/*.pdf` | `data/raw_text/pdf_pages.csv`，各文档对应 `D00x.txt` |
| `extract_d002_enhanced.py` | 同上；对扫描页做 OCR 增强 | 更新 `data/raw_text/` 中 D002 增强页级 CSV 与 TXT |
| `clean_text.py` | `data/raw_text/pdf_pages_enhanced.csv` | `data/clean_text/clean_pages.csv` |
| `split_sentences.py` | `data/clean_text/clean_pages.csv` | `data/sentences/sentences.csv` |
| `build_dictionary.py` | `data/dictionaries/domain_terms.csv`，类型配置 | `data/dictionaries/domain_terms.txt` |
| `extract_entities.py` | 词典、句子表、类型配置 | `outputs/entities_raw.csv` |
| `extract_relations.py` | 句子表、实体候选、关系模板 | `outputs/relations_raw.csv`；可选读取 `outputs/quality_logs/d002_control_sentences.csv`（若存在）以对 D002 做主题句弱对齐 |
| `normalize_entities.py` | `outputs/entities_raw.csv` | `outputs/entities_normalized.csv` 及别名等中间字段 |
| `filter_triples.py` | 归一化实体、原始关系、模板配置 | `outputs/entities_final.csv`，`outputs/relations_final.csv` |
| `evaluate_extraction.py` | 金标准 `annotation/*gold*.csv`；实体 A/B/C 自 `outputs/entities_raw.csv` 按 `extract_method` 过滤，D 为 `outputs/entities_final.csv`；关系 A/B/C 自 `outputs/relations_raw.csv` 按 `confidence` 分档近似，D 为 `outputs/relations_final.csv` | `outputs/evaluation_ablation_strict.csv`；报告侧由 `2026_KG_Morphing_Aircraft/report/scripts/plot_evaluation_multimetric.py` 生成实体/关系各一张 P/R/F1 图（不写在本仓库） |

## `src/graph/`

| 文件 | 输入 | 输出 |
|------|------|------|
| `export_neo4j_csv.py` | `outputs/entities_final.csv`，`outputs/relations_final.csv` | `outputs/neo4j_nodes.csv`，`outputs/neo4j_relationships.csv` |
| `import_neo4j.py` | 上述 Neo4j CSV | 写入 Neo4j；日志写入 `outputs/neo4j_import_log.txt` |

## `src/quality/`

| 文件 | 作用摘要 |
|------|----------|
| `optimize_entities.py` | 依据规则与金标准对 `entities_final.csv` 做边界与孤立度类清洗，写回最终实体表并输出质控日志。 |
| `optimize_relations.py` | 基于最终实体白名单与互斥规则处理 `relations_raw.csv`，生成 `outputs/quality_logs/relations_after_optimization.csv`。 |
| `recover_control_relations.py` | 控制相关文献子图中的关系回补与案例导出。 |
| `recover_validation_relations.py` | 验证方式相关关系回补。 |
| `recover_metric_constraint_relations.py` | 性能指标与约束类关系回补。 |
| `recover_structure_mechanism_drive_relations.py` | 结构部件、变形机构与驱动方式链路关系回补。 |
| `recover_relations.py` | 关系侧汇总回补入口，与其余回补脚本协同使用。 |
| `recover_entities.py` | 实体侧回补或边界修正。 |
| `build_recovery_candidate_pool.py` | 构建可信回补候选池 CSV。 |
| `apply_quality_labels.py` | 为关系写入质量层级等标签。 |
| `rebalance_relations.py` | 关系类型与规模再平衡的辅助脚本。 |
| `connect_isolated_entities.py` | 孤立实体连接。 |
| `expand_relations_to_target.py` | 关系规模扩展至目标区间。 |
| `prune_isolated_entities.py` | 剪枝孤立实体。 |
| `recover_anchor_relations.py` | 锚点关系回补。 |
| `recover_isolated_relations.py` | 孤立关系回补。 |
| `generate_review_samples.py` | 生成人工复核抽样表。 |
| `write_final_graph_statistics.py` | 生成 `outputs/final_graph_statistics.md`。 |
| `check_final_consistency.py` | 校验实体与关系类型、证据字段、Neo4j CSV 与 README 声明规模等，输出 `outputs/final_consistency_check.txt`。 |

## `app/`

| 目录 | 说明 |
|------|------|
| `backend_fastapi/` | FastAPI 后端，经 Neo4j 驱动执行图谱查询。 |
| `frontend_vue/` | Vue 3 + Vite 前端：统计总览、实体检索、路径与证据展示。 |
