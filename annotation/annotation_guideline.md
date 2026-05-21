# 变构飞行器知识图谱标注规范

## 1. 规范目的与适用范围

本规范用于构建本项目的人工金标准数据，服务于实体抽取与关系抽取算法评测。标注对象为 `sentences.csv` 中的句子，主题限定为“变构飞行器设计与控制”领域。标注输出仅允许写入以下文件：

- `annotation/entity_gold.csv`
- `annotation/relation_gold.csv`

本规范与项目根目录下 `config/entity_types.yaml`、`config/relation_types.yaml` 一致，禁止临时新增类型。

## 2. 实体标注原则

1. **最小充分语义单元**：实体边界以“能独立表达专业含义”为准，不贪大、不截断核心术语。
2. **原文优先**：实体名优先保持原句表述；归一化在后处理阶段完成，金标准可保留原表达。
3. **类型唯一**：同一句中同一 span 只能赋予一个实体类型；若存在歧义，按“上下文主语义”裁决。
4. **可追溯**：每条实体必须能回溯到 `sentence_id/doc_id/page`。
5. **低信息词不标注**：如“方法”“系统”“模型”在无专业修饰时不单独标注。

## 3. 关系标注原则

1. **关系必须有证据句**：只标注能被当前句直接支持的关系。
2. **方向严格遵循定义**：按关系类型的规定方向标注，不允许反向。
3. **先实体后关系**：仅在 head/tail 均已确认实体类型后，才建立关系。
4. **避免跨句臆断**：默认不跨句推理；除非同页短句明确承接且语义无歧义。
5. **弱关系不入金标准**：出现“相关、涉及、提到、研究了”等弱表述，不作为核心关系。

## 4. 实体类型说明（13 类）

1. **AircraftScheme（飞行器/方案）**：具体飞行器、总体设计方案、变构方案。
2. **MorphingMode（变形方式）**：折叠、展开、可变后掠、伸缩等变形形式。
3. **AerodynamicLayout（气动布局）**：飞翼布局、折叠构型、展开构型等构型/布局。
4. **StructuralPart（结构部件）**：机翼、机身、舵面、翼尖等部件实体。
5. **MorphingMechanism（变形机构）**：铰链机构、折展机构、柔性机构等执行机构。
6. **ActuationMethod（驱动/执行方式）**：作动器驱动、气动驱动、智能材料驱动等。
7. **ControlMethod（控制方法）**：模型预测控制、自学习控制、鲁棒控制等算法或策略。
8. **FlightCondition（飞行工况）**：高空高速、低马赫数、大攻角、跨域飞行等条件。
9. **PerformanceMetric（性能指标）**：升阻比、稳定性、控制品质、响应速度等指标。
10. **MissionScenario（任务场景）**：低空滑翔、跨空域飞行、航天运输等任务语境。
11. **ConstraintRisk（风险/约束）**：结构重量增加、复杂度提升、非线性扰动等。
12. **ValidationMethod（验证方式）**：CFD、风洞试验、数值仿真、对比分析等。
13. **Evidence（文档/证据）**：文档名、页码、证据句标识等证据对象。

## 5. 关系类型说明（21 类）

与 `config/relation_types.yaml`（R01–R21）完全一致；**不得**使用下列之外的 `relation_type` 取值。

1. `belongs_to`：实体属于某上位类别。
2. `has_part`：方案/飞行器包含某结构部件。
3. `adopts_morphing_mode`：方案采用某变形方式。
4. `has_configuration`：方案具有某构型/布局。
5. `transforms_to`：一种构型转换为另一构型。
6. `based_on_mechanism`：变形方式基于某机构。
7. `driven_by`：机构或方案由某驱动方式驱动。
8. `uses_control_method`：任务/方案采用某控制方法。
9. `suitable_for_condition`：方法/构型适用于某工况。
10. `targets_mission`：方案面向某任务场景。
11. `improves_metric`：对象提升某性能指标。
12. `reduces_metric`：对象降低某性能指标。
13. `affects_metric`：对象影响某性能指标（正负不明）。
14. `introduces_constraint`：对象带来风险或约束。
15. `solves_problem`：方法/方案解决某约束或风险问题。
16. `causes_disturbance`：变构或转换引起扰动/风险。
17. `validated_by`：对象由某验证方式验证。
18. `compared_with`：方案或构型之间的对比关系。
19. `is_a`：子概念到父概念的上下位关系。
20. `depends_on`：方法或性能依赖工况/约束条件。
21. `has_trend`：技术对象具有某发展趋势。

文档溯源、证据句绑定等同义或出处信息在流水线中单独处理，**不**作为本表中的关系类型写入 `relation_gold.csv`。

## 6. 不标注规则

1. 仅有泛化词而无领域修饰，不标注实体（如“方法”“性能”）。
2. 句子无法提供明确方向，不标注关系。
3. 弱证据词触发的关系不标注（相关、涉及、提到、研究）。
4. 引文编号、参考文献条目、公式编号、页眉页脚不标注。
5. 英文乱码、OCR 明显错误片段不强行标注。

## 7. 冲突处理规则

1. **边界冲突**：优先“专业术语完整性”，例如“自学习模型预测控制”优于“模型预测控制”。
2. **类型冲突**：按句内谓词决定，例如“用于低空滑翔任务”优先标为 `MissionScenario`，若表达“在低空滑翔阶段”可标 `FlightCondition`。
3. **关系冲突**：优先选择语义更具体的关系，如可判定“提升”时不用 `affects_metric`。
4. **同义冲突**：金标准允许保留原词，后续在归一阶段映射为 canonical 名称。
5. **多关系并存**：同一 head-tail 可在不同证据句出现不同关系，允许并存。

## 8. 标注示例（实体 10 条）

1. 句子：“变构飞行器采用折叠翼方案。”  
   实体：`变构飞行器(AircraftScheme)`、`折叠翼方案(MorphingMode)`
2. 句子：“展开构型在低马赫数工况下升阻比更高。”  
   实体：`展开构型(AerodynamicLayout)`、`低马赫数(FlightCondition)`、`升阻比(PerformanceMetric)`
3. 句子：“铰链机构由作动器驱动完成变形。”  
   实体：`铰链机构(MorphingMechanism)`、`作动器驱动(ActuationMethod)`
4. 句子：“模型预测控制提升姿态跟踪性能。”  
   实体：`模型预测控制(ControlMethod)`、`姿态跟踪性能(PerformanceMetric)`
5. 句子：“跨域变构飞行器面向低空滑翔任务。”  
   实体：`跨域变构飞行器(AircraftScheme)`、`低空滑翔(MissionScenario)`
6. 句子：“可变后掠会引入非线性扰动。”  
   实体：`可变后掠(MorphingMode)`、`非线性扰动(ConstraintRisk)`
7. 句子：“风洞试验用于验证折叠构型气动特性。”  
   实体：`风洞试验(ValidationMethod)`、`折叠构型(AerodynamicLayout)`
8. 句子：“机翼与舵面共同影响稳定性。”  
   实体：`机翼(StructuralPart)`、`舵面(StructuralPart)`、`稳定性(PerformanceMetric)`
9. 句子：“CFD 结果显示结构重量增加。”  
   实体：`CFD(ValidationMethod)`、`结构重量(PerformanceMetric)`
10. 句子：“该结论来自 D004 文档第 12 页。”  
    实体：`D004(Evidence)`、`第12页(Evidence)`

## 9. 标注示例（关系 10 条）

1. `变构飞行器(AircraftScheme) -> adopts_morphing_mode -> 折叠(MorphingMode)`
2. `变构飞行器(AircraftScheme) -> has_configuration -> 展开构型(AerodynamicLayout)`
3. `折叠(MorphingMode) -> based_on_mechanism -> 铰链机构(MorphingMechanism)`
4. `铰链机构(MorphingMechanism) -> driven_by -> 作动器(ActuationMethod)`
5. `模型预测控制(ControlMethod) -> suitable_for_condition -> 高空高速(FlightCondition)`
6. `模型预测控制(ControlMethod) -> improves_metric -> 姿态稳定性(PerformanceMetric)`
7. `折叠构型(AerodynamicLayout) -> introduces_constraint -> 结构重量增加(ConstraintRisk)`
8. `风洞试验(ValidationMethod) <- validated_by - 折叠构型(AerodynamicLayout)`  
   （写入 CSV 时按定义方向：`折叠构型 -> validated_by -> 风洞试验`）
9. `跨域变构飞行器(AircraftScheme) -> targets_mission -> 低空滑翔(MissionScenario)`
10. `主动控制(ControlMethod) -> solves_problem -> 颤振(ConstraintRisk)`（解决气动弹性带来的约束/风险）

## 10. 标注流程与质控

1. 按文档配额抽取句子样本。
2. 第一轮实体标注，第二轮关系标注，第三轮冲突复核。
3. 每完成 100 句执行一次一致性检查：空字段、类型合法性、关系方向。
4. 固定记录 `annotator` 与 `note`，对困难样本写明裁决理由。
5. 生成统计表并进入评测脚本。

## 11. 与评测对接要求

1. `entity_gold.csv` 与 `relation_gold.csv` 字段必须与方案一致。
2. `sentence_id + doc_id + page` 必须和 `sentences.csv` 对齐。
3. 关系金标准必须提供 `evidence_sentence` 原文。
4. 标注文件编码统一为 UTF-8。
5. 该规范作为实体与关系评测口径的唯一依据。
