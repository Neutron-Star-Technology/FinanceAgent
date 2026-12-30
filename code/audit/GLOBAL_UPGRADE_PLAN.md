# Global Market Radar V2.0 · 全球产业数据体系重构与升级实施方案（Phase 0 提交稿）

> 依据：`requirements/全球产业数据体系重构与全球化升级需求文档.md`、实际数据库审计结果（`code/audit/PHASE0_AUDIT_REPORT.md`）。
> 本文为**第三步“提交实现方案”**交付物；在方案与待确认事项获批前，不修改数据库结构、不新增/调整产品、不改变现有 31 主题/资产雷达/历史趋势/管理中心的计算与展示。
> 原则：旧版结果保留、新版结果独立并存；不删除旧页面/旧表；缺失不填 0；不按产品数量决定全球权重；不凑产品；所有计算可追溯、可回滚。

## 1. 审计结论（实际数据库复核，2026-12-21 行情）

| 项目 | 实测结果 |
|---|---|
| 范围 | 31 一级主题、134 二级分类、158 活跃产品（默认核心 153 + 扩展观察 5） |
| 核心产品区域（按交易所归属） | CN 105（68.6%）、US 41、HK 2、GLOBAL(OTC/CRYPTO) 5 |
| 核心产品区域（按底层暴露初判） | CN 105（68.6%）、GLOBAL 32、US 14、HK 2；**EU/JP/KR/TW/IN 均为 0** |
| 中国权重 | 全部核心产品权重约 70.1%；**24/31 主题 >60%，19/31 >70%**；8 个主题 100% 中国产品 |
| 覆盖等级 | 文档初始完整率规则：A=30、C=1（会高估）；建议增强版（含区域多样性）：A=3、B=18、C=10、D=0 |
| 全球 vs 中国 | 8 个主题完全相同；2 个高度相似（T24/T28）；3M 差值 ≥5pp 仅 4 个（T02 +8.36pp、T03 −6.02pp、T13 −14.21pp、T16 −5.92pp） |
| 数据质量 | 无行情 0；BTC 仅 2 根日线（无效，T31 为 C）；其余核心产品最少 91 根、最多 425 根；无 >14 天过期；权重缺失 0、合计异常 0、缺失币种 0 |
| 区域标注问题 | 27 个核心产品“交易所归属 ≠ 底层暴露初判”（商品期货、全球行业 ETF、外汇、加密、美债等） |
| 数据源 | 主源：sina_cn 76、sina_inner 28、sina_us 26、sina_hf 10、sina_fx 4、eastmoney 5、eastmoney_dc 3、sina_crypto 1；18 个主题单一主源 ≥80% |
| 海外候选探针 | 53 个美股上市候选（半导体/行业 ETF/区域宽基等）经 `sina_us` 实测全部可取数（≥30 根日线）；本地 KRX/TWSE/TSE/欧股尚未验证数据源 |

## 2. 数据库变更方案（Phase 1；渐进迁移，不删旧表）

### 2.1 复用与扩展现有表（不重复造表）
- `product`（全球产品主数据，扩展字段）：
  - 新增：`region_code`（底层暴露区域，来自 `market_regions`）、`listing_region_code`（上市交易所区域）、`enabled_global`（是否参与新版全球计算，默认 0 待审核）、`adjustment_method`（none/qfq/back_adjusted/continuous_unadjusted）、`quality_status`（GOOD/DELAYED/STALE/PARTIAL/SUSPECT/INVALID/NO_TRADING/FX_MISSING）、`history_start`、`last_update`、`exposure_group`（防重复计权分组，如行业 ETF 与成分股同组）、`audit_status`（NOT_AUDITED/AUDITED/MAPPING_READY/DATA_READY/CALC_READY/PUBLISHED/BLOCKED）。
  - 既有：`ticker`→symbol、`exchange`、`currency`、`asset_type`、`theme_id`、`sub_theme_id`（保留为 `category_id` 二级分类）、`product_role`、`active`→enabled；`product_source` 即 provider/provider_symbol/priority/fallback；`product_weight` 保留为旧版权重，新版权重独立版本化表（见下），避免旧页面数值变化。
- `theme`：一级主题不变（31 个严禁删除/替换）；二级分类保留。
- `entity_relation`：复用为产业关联（补充 `confidence`、`effective_date`、`evidence_source`、`direction`、`status` 字段），区分结构性关联与统计相关。
- `data_source`：扩展 provider 登记字段（timezone/interval/adjustment_method/delay_level/last_success_at/last_observation_at/fallback_provider/license_status）。
- `sync_log`/`indicator`/`theme_indicator`：保持旧版不动（旧版结果永久保留，标记 `legacy_config_v1` 口径）。

### 2.2 新增表（全部 `CREATE TABLE IF NOT EXISTS`，不修改/删除旧表）
| 表 | 主要字段 | 用途 |
|---|---|---|
| `market_regions` | region_code(PK), name, kind(country/global), default_currency, timezone, calendar_id, display_order, enabled | 区域配置化（CN/US/EU/JP/KR/TW/IN/HK/CA/AU/SEA/LATAM/ME/GLOBAL 可扩展，不写死） |
| `theme_region_weights` | id, theme_id, region_code, weight, weight_basis(market_cap/production/trade/index_constituents/model_observation), version, effective_date, status(draft/approved/published/archived), note, created_by, approved_by | 每主题独立区域权重 + 版本/生效日/依据 |
| `theme_region_product_weights` | id, theme_id, region_code, product_id, weight, weight_basis, version, effective_date, status, note | 区域内产品权重（优先行业指数/ETF、可验证市值/流动性权重、人工审核观察权重；不默认等权冒充市值） |
| `weight_versions` | version(PK), theme_id, kind(region/product), effective_date, status, note, created_at, published_at | 权重版本头表，便于整体发布/回滚 |
| `industry_chain_nodes` | node_id(PK), theme_id, parent_node_id, name, stage(upstream/midstream/downstream), display_order, enabled | L3 产业链细分节点 |
| `product_chain_nodes` | product_id, chain_node_id, link_type, is_primary, PRIMARY KEY(product_id, chain_node_id) | 产品与产业链节点多对多；防重复计权：同主题聚合按 product_id 去重；节点内部计算使用 `is_primary` 或显式 `allocation_weight`，禁止同一产品在节点内重复累计 |
| `fx_rates` | date, base_currency, quote_currency, rate(USD per 1 unit base), source_id, data_status, PRIMARY KEY(date, base_currency) | 美元口径汇率（明确方向：1 单位本币=? USD） |
| `calculation_runs` | run_id(PK), trigger, started_at, finished_at, status, rule_version, weight_version, periods_json, currency_bases_json, config_snapshot_json, duration_ms, error | 计算任务记录（幂等、耗时、样本/规则/权重版本快照） |
| `theme_region_results` | id, run_id, theme_id, region_code, period, currency_basis(local/usd), as_of, return_pct, breadth_up, breadth_down, breadth_total, valid_products, coverage_ratio, quality_status, value_status(published/estimated/blocked/partial) | 区域产业结果（两口径独立） |
| `theme_global_results` | id, run_id, theme_id, period, currency_basis, as_of, global_return, breadth, valid_regions, planned_regions, coverage_ratio, valid_products, publication_status(published/estimated/blocked), quality_grade, rule_version, weight_version, quality_status, warnings_json | 全球综合结果（含覆盖不足不发布标记） |
| `calculation_contributions` | id, run_id, theme_id, region_code, period, currency_basis, planned_weight, effective_weight, region_return, contribution, included, excluded_products_json, exclude_reason | 贡献解释与排除原因（可追溯到产品） |
| `macro_industry_observations` | id, theme_id, chain_node_id, region_code, metric_type(demand/supply/inventory/price/company/trade/cycle), indicator_name, value, unit, reference_period, report_date, published_at, ingested_at, source_id, revision_status | 产业基本面（Phase 5 预留） |
| `config_audit_log` | id, entity_type, entity_id, action, version, before_json, after_json, operator, reason, created_at | 所有配置/权重/发布/回滚审计留痕 |
| `theme_migration_status` | theme_id(PK), state(NOT_AUDITED/AUDITED/MAPPING_READY/DATA_READY/CALC_READY/PUBLISHED/BLOCKED), pilot, updated_at, note | 每主题独立迁移状态（允许回退旧版） |

迁移脚本：`backend/app/migrations/001_global_industry.py`（幂等、可重复执行；执行前 `runtime/backups/` 备份 `gmr.db` 并 checkpoint WAL；执行后校验表存在与行数，不删旧表）。

### 2.3 新旧模型映射
| 旧对象 | 新对象 | 说明 |
|---|---|---|
| `product` | 新版 `product` 扩展行 | 同 product_id；新增 region/audit 字段；旧 API 继续按旧逻辑读取，不受新字段影响 |
| `product_weight` | 旧版权重（legacy_config_v1） | 旧圆形雷达仍用；新版权重写入 `theme_region_product_weights` 新版本，不改旧值 |
| `product_source` | provider / provider_symbol / fallback | 纳入数据源健康与质量状态 |
| `theme`(L1) | L1 全球产业主题 | 不变 |
| `theme`(L2 二级分类) | `category_id` 二级分类 | 保留展示；新增独立 L3 产业链节点（不强行混用） |
| `theme_indicator` | 旧版结果（保留） | 新版结果只写 `theme_region_results`/`theme_global_results`；新旧并行对比 |
| `entity_relation` | 产业关联（扩展字段） | 结构性关联与统计相关分开展示 |

## 3. 全球计算引擎设计（Phase 3）

### 3.1 服务拆分（`backend/app/services/global_v2/`）
`MarketDataNormalizer`（行情标准化/交易日历/复权/期货换月与跳空标记）→ `ReturnCalculator`（区间收益）→ `FxConverter`（本币→美元）→ `ProductEligibilityService`（有效性与质量筛选）→ `RegionalThemeCalculator`（区域内部聚合）→ `GlobalThemeAggregator`（区域合成）→ `BreadthCalculator`、`DivergenceDetector`、`CoverageAuditor`、`IndustryChainCalculator`、`CalculationExplainer`、`ResultStore`（预计算落库 `calculation_runs` 等表）。

### 3.2 关键公式与规则
- 区间收益：`R_local = (P_end / P_start - 1) × 100%`；周期 1D/1W/1M/3M/6M/1Y；每个市场/产品按**各自交易日历**取 `<= as_of` 的最后交易日与回看起点；休市/停牌/历史不足/数据源故障分别标记状态，不将休市当作价格不变（不跨市场前向填充价格）。
- 股票/ETF 复权：优先复权价；当前源缺失时 `adjustment_method=none` 显式登记并在结果 `warnings` 标注，不静默使用。
- 期货：登记 `adjustment_method=continuous_unadjusted` 或接入可验证换月数据；计算时检测换月跳空（单日异常跳空且无涨跌停/事件标记→`SUSPECT`），单元测试用合成连续合约验证换月/跳空处理；利率用 bp、外汇用明确报价方向，**禁止**进入股票收益聚合/广度。
- 美元口径：定义 `FX = USD per 1 unit 本币`（USD 本币=1；CNY 用 USD/CNY 报价取倒数，HKD/JPY/EUR 等按报价方向分别处理并单测）；`R_USD = (1 + R_local) × (FX_end / FX_start) - 1`；缺汇率 → 该产品 USD 口径排除并标 `FX_MISSING`；某区域 USD 有效权重不足（如 <95%）则区域 USD 结果不发布；USD 全球结果只使用美元口径有效的区域，缺汇率不混入。
- 两阶段聚合：
  1. 区域内：`R_region = Σ(w_region_product_i × R_i) / Σ(w_region_product_i)`（仅有效产品，权重来自版本化配置；失效产品按规则剔除并在贡献中记录实际权重/原因，不做简单等权默认）。
  2. 全球：`effective_weight_r = planned_weight_r / Σ_valid planned_weight`；`R_global = Σ(effective_weight_r × R_region_r)`；`coverage_ratio = Σ_valid planned_weight_r / Σ_all planned_weight_r`；发布规则：`≥80% → published`；`60%–80% → estimated`（突出覆盖不足）；`<60% → blocked`（不输出全球值，仅展示区域）；若配置的主导区域缺失，允许直接 `blocked`。缺失区域绝不当 0。
- 防重复计权：同主题同区域按 `product_id` 去重；`exposure_group` 相同的行业指数与其成分股二选一（计算前校验并写入 warnings/贡献）；多主题产品按主题分别计权、各主题内独立权重。
- 广度：`上涨广度 = 上涨产品数 / 有效产品总数`，仅在同类资产/同口径内统计（利率/收益率/外汇/商品不与股票混算）；按区域与产业链节点分别计算。
- 区域分化：`spread = max(region_return) - min(region_return)`；记录最强/最弱区域、与全球方向相反区域数量、同步程度。
- 覆盖审计：按文档阈值（A/B/C/D 可配置），并叠加建议增强版区域多样性等级（见审计报告）；支持人工审核覆盖等级（记录原因与审计日志）；自动异常标记（中国/美国权重过高、单区域主导、无海外、数据源集中、长期未更新、全球与中国高度相似、有效产品不足）。
- 可解释性：每个全球结果输出区域贡献（planned/effective weight、region_return、contribution）、有效产品清单、排除产品与原因、规则版本、权重版本、数据更新时间；全部落库 `calculation_contributions`。
- 历史与版本：每次权重/规则变更生成新 `run_id`/版本，不覆盖旧结果；支持按 `as_of` 查询历史；API 默认返回最新 `PUBLISHED`（或按主题迁移状态决定旧/新）。

## 4. API 设计（`/api/v2`，沿用统一封套）

| 接口 | 功能 |
|---|---|
| `GET /api/v2/coverage/themes` | 覆盖审计矩阵（31 主题 × 区域 × 覆盖等级/异常/建议） |
| `GET /api/v2/themes/{id}/regions?period=&currency_basis=` | 主题区域表现 + 区域权重 + 贡献 + 覆盖率 + 发布状态 |
| `GET /api/v2/themes/{id}/products?region=&period=` | 主题核心产品（含区域/币种/权重/质量/纳入排除） |
| `GET /api/v2/industry/global-matrix?period=&currency_basis=` | 全球产业热力矩阵（主题 × 区域，缺失返回 null + status 而非 0） |
| `GET /api/v2/themes/{id}/chain?period=&region=` | 产业链节点表现（上中下游、广度、有效产品、覆盖率） |
| `GET /api/v2/results/{run_id}/explain?theme_id=&period=&currency_basis=` | 计算贡献解释/排除原因/样本清单/版本 |
| `GET /api/v2/data-sources/health` | 数据源健康（成功率/延迟/失败次数/缺失比例/异常比例/受影响主题） |
| 管理写接口（Phase 4/管理页） | 区域权重/产品权重草稿→预览→提交审核→发布→回滚；产品区域/链节点/启用全球计算；配置审计日志 |

统一元数据：`as_of, period, currency_basis, rule_version, coverage_ratio, valid_product_count, valid_region_count, quality_grade, publication_status, data_freshness, warnings`。

## 5. 前端设计（Phase 4，保留旧页面）

- 导航：在「全球市场雷达」子页签新增「全球产业全景」`/global-industry`；旧「全球产业雷达」`/industry` 保留并明确标注“旧版配置口径（legacy_config_v1）”；两者数值不混用。
- **全球产业全景** `/global-industry`：
  - A 摘要：全球走强/走弱主题数、区域分化明显主题数、覆盖不足主题数、最近数据更新时间、当前口径（本币/美元、周期、规则版本）。
  - B 全球产业热力矩阵（核心）：横轴 全球/美国/中国/欧洲/日本/韩国/台湾/印度/其他，纵轴 31 主题；颜色=涨跌幅；缺失灰色+状态（未覆盖/数据故障/休市/停牌/历史不足/FX缺失），绝不显示 0；周期 1D…1Y 切换；本币/美元口径切换；点击单元格进入主题区域详情；图例标币种、周期、更新时间、口径。
  - C 区域对比：选中主题的区域表现、贡献（有效权重×区域收益）、最强/最弱/极差、上涨广度；突出“全球平均不掩盖区域分化”。
  - D 产业链展示：上/中/下游节点表现、方向差异、相关产品。
  - E 数据质量：有效产品数/有效区域数/全球覆盖率/覆盖等级（文字+颜色双通道）/数据源健康摘要/警告。
- **全球产业主题详情** `/global-industry/themes/:id`：8 个标签（全球概览 / 区域对比 / 产业链细分 / 核心产品 / 基本面（Phase 5 预留占位）/ 历史趋势 / 关联与背离 / 计算说明），支持逐层下钻。
- **全球覆盖审计管理**：管理中心新增标签页：覆盖矩阵/异常清单、产品区域与产业链标签审核、区域权重/产品权重草稿与版本、预览计算前后差异、审核/发布/回滚、审计日志、数据源健康。
- 视觉：沿用现有风格；红涨绿跌/绿涨红跌跟随设置；缺失灰色；重要性排序与涨跌幅排序分离；导出包含币种、周期、更新时间、口径/版本。

## 6. 分阶段实施与验收

### Phase 1 数据模型升级（不改旧计算）
- 备份 DB → 迁移脚本建表/加字段 → 初始化 `market_regions`（含 GLOBAL、计划 P0/P1/P2 区域）→ 迁移脚本导入产品区域初判（`listing_region_code`/`region_code` 初值均置 `audit_status=NOT_AUDITED`，**不直接启用全球计算**）→ 旧 API/页面回归测试（31 主题、雷达、管理、历史趋势、资产/宏观/驾驶舱全量回归）。
- 验收：旧功能零回归；所有核心产品有明确区域/币种/数据来源/权重版本；无产品启用状态被误改。

### Phase 2 海外产品补充（先 T13 半导体试点）
- 候选池：`audit/overseas_supplement_candidates.csv` + `overseas_us_candidate_probe.csv`（53 个美股上市候选已实测可取数，仅代表基础可用，不代表审核通过）。
- 逐只核验：代码/交易所/币种/产业代表性/历史长度/源稳定性/合法使用权限；`sina_us` 可覆盖美国 ETF/ADR/美股；KRX/TWSE/TSE/欧股本地日线需新增或验证数据源（未验证前不得以宽基国家 ETF 冒充行业暴露，仅在“区域基准/辅助观察”角色登记或暂不纳入行业全球权重）。
- 半导体 T13 区域建议（**模型观察权重，非全球市值权重，待人工审核**）：美国 35%、中国 20%、韩国 15%、中国台湾 20%、日本 6%、欧洲 4%；产品池候选见清单；缺失区域按覆盖规则处理（不能为凑覆盖加入无代表性产品）。
- 审核通过产品 `audit_status=DATA_READY` 后才允许进入试点计算；其余 30 主题在试点验收后逐主题推进。

### Phase 3 全球计算引擎（新旧并行）
- 实现服务、FX 换算、两阶段聚合、覆盖发布规则、贡献解释、预计算落库、任务幂等/重试/耗时记录。
- 单测强制覆盖 12 项计算验收：区域内权重、全球区域权重、缺失不当 0、覆盖不足不发布、美元汇率方向（含正向/反向报价货币）、本币与美元独立复算、利率 bp 不进入股票收益、期货换月/跳空、休市与缺失区分、全球指数与成分不重复计权、权重修改生成新版本、结果可追溯到产品。
- 并行对比：同 as_of/period 下旧版（legacy）与新版（v2）逐主题差异报告，核对中国权重/区域权重/覆盖不足阻断结果合理性。

### Phase 4 全球产业前端
- 开发 `/global-industry`、主题详情 8 标签、覆盖审计管理页、数据源健康页；保留旧页面并标注口径；实现导出与可访问性；前端验收逐项对照文档 13.3。

### Phase 5 产业基本面与关联网络（预留）
- 建立 `macro_industry_observations` 表并接入订单/库存/产量/产能/营收/贸易等（标注统计期/发布日期/入库时间/单位/地区/来源/修订）；先只读展示，后续做价格 vs 基本面四象限与背离。

### 逐主题切换与回滚（第十五章）
- 每主题独立状态：`NOT_AUDITED → AUDITED → MAPPING_READY → DATA_READY → CALC_READY → PUBLISHED`（有阻断→`BLOCKED`）；
- 默认只发布 T13 试点；其他主题新结果可在后台预览但不对外发布；出现异常可切回旧版结果（旧表/旧 API 不动）；所有修改/发布/回滚写 `config_audit_log`。

## 7. 待确认事项（进入 Phase 1/2 前需要确认）

1. **区域权重依据**：初期无全球行业市值/产量/贸易自动数据时，是否接受“模型观察权重（人工维护、有依据、版本化，明确标注非市值权重）”？若要求客观市值权重，需先确定外部数据源（付费指数/行业数据）与使用许可。
2. **非美国市场本地行情数据源**：韩国/台湾/日本/欧洲本地日线当前免费源未验证；是新增数据源，还是接受先用美股 ADR/行业 ETF 代理并在区域归属中显式标注（例如 TSM 为“中国台湾暴露、美股 ADR、USD 计价”）？
3. **T01 货币与外汇、T31 加密资产**：是否作为“全球型资产/宏观主题”单列（不参与国家区域拆分与覆盖等级）？
4. **覆盖等级规则**：是否采用“文档初始规则 + 区域多样性增强版”双轨展示（初始规则用于合规留档，增强版用于全球代表性判断），阈值与人工调整审批流程如何设定？
5. **试点范围**：先只做 T13 半导体，试点验收后再逐步推广其余 30 主题，是否同意？
6. **新旧口径展示**：旧产业雷达是否继续作为默认入口，新「全球产业全景」作为并列子页签（推荐），还是其他入口策略？

> 以上方案与审计报告均在 `code/audit/`；确认后再开始 Phase 1 数据库迁移与 Phase 2 半导体试点，并按阶段提交验收结果。

## 8. 决策确认记录与 Phase 1 执行状态（已更新）

**用户确认（2026-12-21）：**
1. **区域权重依据：等待外部客观数据源**（全球行业市值 / 区域行业规模 / 产量 / 贸易额 / 可靠指数的区域成分等）。在录入并审核客观区域权重前，**不发布任何新版全球综合值**，不使用模型观察权重或产品数量权重。待接入数据格式建议（每主题 CSV/表，一行）：
   `theme_id, region_code, weight(0-100), weight_basis(market_cap|production|trade|index_constituents), evidence_source(报告/指数/URL/日期), effective_date, version, note`；同一主题 `sum(weight)=100`，缺失区域不填 0 而应明确“未配置/无数据”；主区域可标记 `dominant=1` 用于缺失阻断。
2. **非美国市场数据源：混合推进**（T13 先用已核验可取数的美股上市行业 ETF/ADR：SMH、NVDA、AMD、AVGO、MU、AMAT、LRCX、KLAC、TSM ADR、ASML ADR；同时在 Phase 2 验证 KRX/TWSE/TSE/欧股本地源；区域基准宽基 ETF 只作辅助/基准，不冒充行业暴露）。
3. **T01 货币与外汇、T31 加密资产与数字金融：单列为全球型主题**，不参与国家区域拆分与覆盖等级异常统计（API 已按非全球型 29 个主题统计覆盖异常）。
4. **试点与等级：T13 芯片与半导体 试点 + 双轨覆盖等级**（文档初始完整率规则 + 区域多样性增强版）。

**Phase 1 已完成（2026-12-21）：**
- 备份：`code/runtime/backups/gmr_before_v001_20261221_195133.db`。
- 迁移脚本：`code/backend/app/migrations/v001_global_industry.py`（幂等；二次执行通过；只新增表/字段，不删旧表/旧数据；不改变旧计算）。
- 新增表：`market_regions`(15 区域)、`theme_region_weights`、`theme_region_product_weights`、`weight_versions`、`industry_chain_nodes`、`product_chain_nodes`、`fx_rates`、`calculation_runs`、`theme_region_results`、`theme_global_results`、`calculation_contributions`、`macro_industry_observations`、`config_audit_log`、`theme_migration_status`。
- `product` 扩展字段：`region_code`、`listing_region_code`、`enabled_global`(全部默认 0，未启用新版全球计算)、`adjustment_method`、`quality_status`、`history_start`、`last_update`、`exposure_group`、`audit_status`；158 个活跃产品完成区域/上市区域初判与审计状态 `AUDITED`。
- `theme_migration_status`：31 主题 `AUDITED`，T13 标记 `pilot=1`（备注：等待外部客观区域权重数据源后再进入计算，全球综合值暂不发布）。
- 新增服务 `backend/app/services/global_v2_service.py` 与路由 `backend/app/api/global_v2.py`：
  - `GET /api/v2/coverage/themes`（31 主题覆盖矩阵/双轨等级/异常/客观权重状态 `WAITING_EXTERNAL_OBJECTIVE_SOURCE`/发布状态 `blocked_waiting_objective_region_weights`）
  - `GET /api/v2/data-sources/health`（按产品主源与观测统计的可用率/质量分布/新鲜度/许可说明；逐源成功率待 Phase 3 同步日志）
  - `GET /api/v2/themes/{id}/regions`（区域结构 + 产品清单 + 迁移状态；新版区域收益未计算前返回 `pending` 与 blocked，不填 0）
  - `GET /api/v2/themes/{id}/products`、`GET /api/v2/industry/global-matrix`（单元格 `value=null`、`待发布`，不伪造 0）、`GET /api/v2/results/{id}/explain`（占位：尚未发布）
- 管理中心新增「全球覆盖审计（V2）」页签（`/themes?tab=v2`）：覆盖矩阵、双轨等级、中国权重/相似度/缺失区域/数据源集中标记、客观权重等待状态、数据源健康子页签；旧版产业主题管理/资产/宏观标签与旧圆形雷达不变。
- 老功能回归：后端单测 14/14，前端 `tsc --noEmit && vite build` 通过，旧 `/api/market/radar` 等接口正常。

**当前阻塞与下一步（待外部数据/确认后继续）：**
- Phase 2：T13 海外产品需按“候选核验→人工审核→入库并 `audit_status=DATA_READY`”推进；美股上市候选已探针可取数，台/韩/日/欧本地行情源需验证或确认以 ADR 代理及区域归属规则。
- Phase 2/3 前置：需要你提供或指定 **T13（及后续主题）客观区域权重数据源**（上述 CSV 字段/来源/生效版本）；未提供前 `theme_region_weights` 保持为空，T13 及其他主题的全球综合值保持 `blocked`，不输出自造权重。
- Phase 3：实现 `global_v2` 计算引擎（两阶段聚合、FX 双向单测、覆盖发布规则、贡献解释、预计算与并行对比）；Phase 4：`/global-industry` 全景页与主题详情 8 标签（当前仅管理中心审计页，未用假数据占位全景页）。
