# 流水线运行顺序说明

所有命令均在**项目根目录**执行（即包含 `src/`、`config/`、`data/`、`annotation/`、`outputs/` 的目录）。脚本均使用相对路径；仓库克隆或拷贝后目录名称可以任意，只要保持上述子目录结构不变即可。

在同一根目录下已包含 `annotation/` 时，评测脚本与一致性检查脚本可直接运行，无需另行配置路径。

## 一、预处理

```bash
python src/pipeline/extract_pdf_text.py
python src/pipeline/extract_d002_enhanced.py
python src/pipeline/clean_text.py
python src/pipeline/split_sentences.py
```

## 二、词典构建与抽取主线

```bash
python src/pipeline/build_dictionary.py
python src/pipeline/extract_entities.py
python src/pipeline/extract_relations.py
python src/pipeline/normalize_entities.py
python src/pipeline/filter_triples.py
```

## 三、评测与 Neo4j 导出

```bash
python src/pipeline/evaluate_extraction.py
python src/graph/export_neo4j_csv.py
```

`evaluate_extraction.py` 在 `outputs/` 生成 `evaluation_ablation_strict.csv`。

## 四、Neo4j 入库

配置环境变量 `NEO4J_URI`、`NEO4J_USER`、`NEO4J_PASSWORD` 后执行：

```bash
python src/graph/import_neo4j.py
```

## 五、质量控制与关系回补

```bash
python src/quality/build_recovery_candidate_pool.py
python src/quality/optimize_relations.py
python src/quality/recover_control_relations.py
python src/quality/recover_validation_relations.py
python src/quality/recover_metric_constraint_relations.py
python src/quality/recover_structure_mechanism_drive_relations.py
python src/quality/recover_relations.py
python src/quality/recover_entities.py
python src/quality/optimize_entities.py
python src/quality/apply_quality_labels.py
python src/quality/rebalance_relations.py
python src/quality/prune_isolated_entities.py
python src/quality/connect_isolated_entities.py
python src/quality/expand_relations_to_target.py
python src/quality/recover_anchor_relations.py
python src/quality/recover_isolated_relations.py
python src/quality/generate_review_samples.py
```

本仓库中**作为图谱正式结果的权威数据**为 `outputs/entities_final.csv` 与 `outputs/relations_final.csv`。`outputs/quality_logs/`、`outputs/recovery/` 等目录存放过程记录与辅助表，不作为图谱主数据使用；目录含义见根目录 `README.md`。

## 六、统计输出与一致性检查

```bash
python src/quality/write_final_graph_statistics.py
python src/quality/check_final_consistency.py
```

## 七、Web 应用

后端与前端启动方式见项目根目录 [`README.md`](../README.md) 中的「Web 应用」一节。
