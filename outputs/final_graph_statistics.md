# 最终单一知识图谱统计

生成时间：2026-04-28

## 最终文件口径
- outputs/entities_final.csv（已覆盖为优化后唯一最终实体表）
- outputs/relations_final.csv（已覆盖为优化后唯一最终关系表）
- outputs/neo4j_nodes.csv / outputs/neo4j_relationships.csv（由最终表导出）

## 规模与覆盖
- **最终实体数**：750
- **最终关系数**：1864
- **实体类型覆盖**：13/13
- **关系类型覆盖**：21（要求 ≥18）

## 质量指标（最终口径）
- **证据覆盖率**：100.00%
- **关系端点合法率**：100.00%（端点均应存在于 entities_final）
- **孤立实体比例**：24.53%（degree=0 的实体占比）
- **弱语义关系占比**：9.50%（is_a/compared_with/has_trend/belongs_to）
- **quality_level: core+evidence_supported+manually_accepted 占比**：65.18%
- **quality_level: limited_weak 占比**：9.50%
- **review_status=pending_review 计数**：0
- **人工抽样关系明显误连率（抽样复核口径）**：0.00%（n=150）
- **关系置信度均值**：0.7394

## 子图规模（按关系计数）
- **控制子图关系数**：139
- **性能关系数**：682
- **约束关系数**：199
- **验证关系数**：135

## Neo4j 导入状态
- import_neo4j.py：若本机 Neo4j 未启动（localhost:7687 连接被拒绝），请先启动 Neo4j 再重跑导入脚本。
- 导入日志位置：outputs/neo4j_import_log.txt
