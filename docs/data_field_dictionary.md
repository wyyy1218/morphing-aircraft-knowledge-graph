# 主要数据文件字段说明

下列字段名与仓库内 CSV 表头一致，可与本体配置、`src/pipeline/evaluate_extraction.py` 等脚本对照阅读。

## `outputs/entities_final.csv`（最终实体）

| 字段 | 含义 |
|------|------|
| `entity_id` | 最终实体唯一编号 |
| `entity_name` | 规范实体名称 |
| `entity_type` | 实体类型英文名，须属于 `config/entity_types.yaml` 中定义的 13 类之一 |
| `aliases` | 别名或合并前称谓；多值以 `|` 分隔 |
| `source_docs` | 来源文档编号（如 `D001`）；多文档以 `|` 连接 |
| `mention_count` | 语料中聚合提及次数 |
| `degree` | 在最终关系无向图上的度数 |
| `quality_level` | 实体质量层级：本仓库中出现 `core`、`evidence_supported`、`recovered`（与 `check_final_consistency.py` 中关系侧取值命名体系一致） |
| `recover_reason` | 经质控或回补时的原因标识；未参与回补的实体多为 `existing_final_entity` |
| `review_status` | 人工或规则复核状态，如 `accepted` |

## `outputs/relations_final.csv`（最终关系）

| 字段 | 含义 |
|------|------|
| `relation_id` | 最终关系唯一编号 |
| `head_name` / `head_type` | 头实体名称与类型 |
| `relation_type` | 关系类型英文名，须属于 `config/relation_types.yaml` |
| `tail_name` / `tail_type` | 尾实体名称与类型 |
| `source_documents` | 证据来源文档编号；多值以 `|` 分隔 |
| `pages` | 对应页码；多值以 `|` 分隔 |
| `evidence_sentences` | 证据句文本；多条以 `||` 连接 |
| `evidence_count` | 聚合后的证据条数 |
| `extract_methods` | 抽取通道摘要（如 `rule_pattern`） |
| `confidence` | 关系置信度 |
| `quality_score` | 综合质量得分 |
| `quality_level` | 关系质量层级；本仓库与一致性脚本中出现 `core`、`evidence_supported`、`recovered`、`limited_weak`、`manually_accepted` 等 |
| `recover_reason` | 回补或优化原因标识 |
| `review_status` | 复核状态 |

## `outputs/neo4j_nodes.csv` / `outputs/neo4j_relationships.csv`

| 文件 | 关键字段 |
|------|----------|
| 节点表 | `node_id`（与 `entities_final.csv` 中实体一一对应）、`name`、`label`（Neo4j 节点标签，对应实体类型）、`aliases`、`source_docs`、`description` |
| 关系表 | `start_id`、`end_id`（节点 `node_id`）、`type`（关系类型）、`evidence_sentence`、`evidence_sentences`、`source_document`、`page`、`confidence` |

## `annotation/entity_gold.csv`（实体金标准）

| 字段 | 含义 |
|------|------|
| `gold_entity_id` | 金标准条目编号 |
| `sentence_id` | 证据句编号，与 `data/sentences/sentences.csv` 一致 |
| `entity_name` / `entity_type` | 标注实体名称与类型 |
| `start_pos` / `end_pos` | 句内字符偏移（与证据句文本对齐） |
| `doc_id` / `page` | 文献编号与页码 |
| `annotator` | 标注责任人标识 |
| `note` | 备注 |

## `annotation/relation_gold.csv`（关系金标准）

| 字段 | 含义 |
|------|------|
| `gold_relation_id` | 金标准关系编号 |
| `sentence_id` | 证据句编号 |
| `head_name` / `head_type` / `relation_type` / `tail_name` / `tail_type` | 关系三元组 |
| `doc_id` / `page` | 文献编号与页码 |
| `evidence_sentence` | 证据原句 |
| `annotator` | 标注责任人标识 |
| `note` | 备注 |

## `outputs/entities_raw.csv` / `outputs/relations_raw.csv`（候选层）

字段与最终表相近，通常另含 `sentence_id`、`page`、单条 `evidence_sentence`、`extract_method` 等，用于承载自动抽取原始结果并作为过滤与归一阶段的输入。

### 实体候选表 `extract_method` 取值与其它说明中的用语对照

下列英文取值与本仓库 CSV 列取值对应如下（便于与外部说明或接口字段命名对齐）。

| CSV 取值 | 含义 | 其它说明中的常用等价写法 |
|----------|------|------------------|
| `dict` | 领域词典精确匹配 | `dictionary` |
| `rule` | 后缀与形态规则命中 | `suffix_rule` |
| `nlp` | jieba 分词与名词短语等开放候选 | `noun_phrase` |
