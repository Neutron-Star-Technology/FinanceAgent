# Global Market Radar

> 文档可能包含历史版本说明；**当前实际导航与页面命名以 `frontend/src/components/TopBar.tsx` 为准**。
 · 第一版（P0）+ V2 补充 + 市场态势驾驶舱实现说明

本目录（`code/`）包含第一版（P0）与 V2 补充需求（全球资产雷达 / 全球宏观与风险雷达 / 关联网络 / 全球总览 + 前端展示逻辑优化）的全部源码与运行期文件。需求见 `../requirements/`：`需求.md`、`Global_Market_Radar_V2_新增需求与关联方案.md`、`Global_Market_Radar_前端展示逻辑优化方案.md`、`Global_Market_Radar_市场态势驾驶舱_新增需求说明.md`。

## 目录结构

```
code/
├── backend/                     # Python FastAPI 后端 + SQLite + 数据适配器 + 指标引擎 + 界面快照
│   ├── app/
│   │   ├── main.py              # FastAPI 入口（python -m app.main）
│   │   ├── config.py            # 路径/周期/指标/市场/数据源常量
│   │   ├── db.py                # SQLite schema + 种子导入 + 设置
│   │   ├── utils.py             # IPv4 强制、时间、工具
│   │   ├── indicators.py        # 纯函数指标引擎（收益率/波动率/Z/MACD/RSI/趋势分/主题状态规则）
│   │   ├── providers/           # 数据源适配器：sina_inner / sina_hf / sina_us / sina_cn / sina_fx /
│   │   │                        #   sina_crypto / eastmoney / eastmoney_dc / eastmoney_macro / sim（真实+模拟）
│   │   ├── services/            # market_service、indicator_service、sync_service、sim_service、
│   │   │                        #   v2_service（资产雷达/宏观）、network_service（关联网络）、overview_service（总览/背离）、v2_sync、
│   │   │                        #   dashboard_service（驾驶舱概览/六维/Treemap/区域/产业热力/广度）、dashboard_network（分层网络/背离中心）
│   │   ├── snapshot/            # html_report（离线单文件 HTML）、png_headless（Edge/Chrome 无头）、
│   │   │                        #   script_gen（生成 gmr-desktop.cmd / gmr-web.cmd）、capture（执行快照）
│   │   ├── api/                 # themes / products / market / system / screenshots / assets / macro / network / overview / dashboard 路由
│   │   ├── tools/               # init_db / sync_once / gen_sim_data / deps（依赖自检）/ service（启停）/ desktop_window（桌面窗口）
│   │   └── static/vendor/       # echarts.min.js（HTML 离线内嵌用）
│   ├── seed/                    # 种子配置：themes/products/weights/screenshot_configs/relations/status_rules /
│   │                            #   asset_classes / asset_instruments / macro_domains / macro_indicators / relationships_v2
│   ├── tests/test_core.py / test_dashboard.py  # 单元测试（unittest，可被 pytest 收集）
│   ├── requirements.txt / .env.example
├── scripts/pack_release.py      # 本地一键打包（绿色包 + 离线依赖）
├── frontend/                    # React + TypeScript + Vite + ECharts + Tailwind CSS
│   ├── src/components/RadarChart.tsx   # SVG 360° 雷达（两种正负模式、缩放/旋转、悬停/点击/双击、标签避让）
│   ├── src/pages/               # Overview（总览）/ MarketDashboard（市场态势驾驶舱）/ AssetRadar / InstrumentDetail / MacroRisk / Network /
│   │                            #   Dashboard（产业雷达）/ ThemesAdmin（管理中心）/ ThemeDetail / ProductDetail / HistoryTrend / Settings
│   ├── src/components/dashboard/# CockpitGauge / AssetTreemap / RegionMap / IndustryHeatmap / BreadthBars / LayeredNetwork / DivergenceCenter / MacroMatrix
│   ├── src/utils/radar.ts(+test.ts)    # 极坐标/刻度/颜色/格式化纯函数（vitest）
│   └── dist/                    # 构建产物（由后端单端口托管）
└── runtime/                     # 运行期文件（自动生成，均在 code/ 内）
    ├── scripts/gmr-desktop.cmd       # 桌面版：启动后台 + Electron 桌面窗口（全量子命令）
    ├── scripts/gmr-web.cmd           # 网页版：启动后台 + 默认浏览器打开（全量子命令）
    ├── config/app.conf               # 端口配置（GMR_PORT=8000，--port 可临时覆盖）
    ├── gmr.db                   # SQLite 数据库
    ├── exports/                 # 界面快照默认输出目录
    ├── logs/backend.log         # 后端日志
    ├── run/backend.pid          # PID 文件
    ├── config/screenshot_configs.json  # 快照配置导出副本
    └── simulated/market_data_sim.json  # 模拟行情数据集（交付物）
```

## 快速开始（Windows）

系统生成两个启动脚本（都包含 `start/stop/status/capture/run-all` 全量子命令），在 `code\runtime\scripts` 下执行：

```bat
gmr-desktop.cmd start                              rem 启动后台 + 浏览器应用窗口（Edge/Chrome --app 独立窗口，无地址栏/标签页）
gmr-web.cmd start                                  rem 启动后台 + 默认浏览器打开网页版
gmr-web.cmd stop                                   rem 关闭后端并确认端口释放
gmr-web.cmd status                                 rem 查看运行状态
gmr-web.cmd capture all --out D:\gmr_exports       rem 生成 5 个界面快照（默认离线单文件 HTML）
gmr-web.cmd capture radar_overview --out D:\gmr_exports
gmr-web.cmd run-all --out D:\gmr_exports           rem 一键：启动 -> 全部快照 -> 关闭
gmr-desktop.cmd start --port 8080                  rem 临时指定端口（不改配置文件）
```

- **端口可配置**：编辑 `code\runtime\config\app.conf` 的 `GMR_PORT=8000`（对所有脚本/后台/桌面窗口/存图生效）；优先级：`--port N` / 环境变量 `GMR_PORT` > `app.conf` > 8000。网页版地址：`http://127.0.0.1:<端口>/`。
- **桌面窗口**：`gmr-desktop.cmd start` 用本机 Edge/Chrome 的 `--app` 模式打开独立应用窗口（无地址栏/无标签页，独立 profile `runtime/desktop_profile_<端口>`），由 `app/tools/desktop_window.py` 实现。**若后台由该桌面脚本启动，关闭桌面窗口会自动停止后台**；若后台原本已在运行，关闭窗口不会影响后台。
- 在系统设置页点击“生成启动脚本（桌面版/网页版）”可重新生成两个脚本（快照配置变化会反映到 `CAPTURE_ALL` 与注释命令列表）。
- Python 命令可用 `GMR_PYTHON` 覆盖（默认 `py -3`）；`GMR_NO_OPEN=1` 可只启动后台不打开窗口/浏览器（自动化场景）。

### 开发模式

```bash
# 后端
cd code/backend && py -3 -m app.main                # 或 py -3 -m app.tools.service start

# 前端（Vite dev server，代理 /api -> 127.0.0.1:8000）
cd code/frontend && npm install && npm run dev       # http://localhost:5173
npm run build                                        # 构建到 code/frontend/dist，由后端托管
```

### 首次/重新同步行情

- 顶栏提供「↻ 刷新数据」按钮（触发后台同步并显示进度，完成后自动刷新当前页面数据；徽标显示“数据至 YYYY-MM-DD”）；后台启动时若数据库为空或距上次同步超过 12 小时会自动后台同步一次（可用 `GMR_AUTO_SYNC=false` 关闭）；也可在“系统设置 → 立即同步行情”或命令行执行：
  `cd code/backend && py -3 -m app.tools.sync_once`
- 同步 158 个产品（153 默认核心 + 5 扩展观察），约 60–100 秒；新浪系列为主源、东财数据中心补收益率、东财 push2 仅少量（强制 IPv4 + 熔断 + A股/ETF 自动回退新浪）。
- 模拟数据交付物：`py -3 -m app.tools.gen_sim_data --days 400` → `code/runtime/simulated/market_data_sim.json`；界面右上角“模拟开关”或系统设置可切换模拟数据模式（全站醒目标注“模拟数据”，快照同样带水印）。

## 打包（绿色包 + 离线依赖，纯本地）

```bash
cd code
py -3 scripts/pack_release.py                # 前端重新构建 + 组装绿色包 + 下载离线 wheels + 生成 zip
py -3 scripts/pack_release.py --skip-build   # 跳过前端构建（复用现有 frontend/dist）
py -3 scripts/pack_release.py --no-wheels    # 不下载离线 wheels（目标机器需联网装依赖）
```

- 产物：`code/release/global-market-radar/`（可直接运行的绿色包目录）和 `code/release/global-market-radar-v<version>-<时间>.zip`（约 11MB）
- 包内容：`backend/`（源码+seed+requirements）、`frontend/dist/`、`runtime/scripts/gmr-desktop.cmd` 与 `gmr-web.cmd`、`runtime/config/app.conf`（端口配置）、`runtime/wheels/`（离线 Python 依赖，26 个 wheel ≈6MB，CPython 3.14 win_amd64）、`runtime/gmr.db`（打包时行情快照）、`runtime/simulated/market_data_sim.json`、`runtime/config/screenshot_configs.json`、`README.md`（绿色包使用说明）
- 目标机器用法：解压 → `runtime\scripts\gmr-desktop.cmd start`（浏览器应用窗口）或 `gmr-web.cmd start`（默认浏览器）→ `http://127.0.0.1:8000/`
- 依赖自检：`gmr-desktop.cmd/gmr-web.cmd start` / `service start` 会先执行 `python -m app.tools.deps`——缺 fastapi/uvicorn/pydantic/requests 时优先用 `runtime/wheels` 离线安装（`pip install --no-index --find-links`），无离线包时回退在线 `pip install -r requirements.txt`；缺前端 dist 时给出中文提示
- 打包脚本纯本地执行，不探测/不连接任何业务服务器

## 核心功能（第一版 P0）

| 模块 | 说明 |
|---|---|
| 市场结论 `/` | 规则结论为主，配置 DeepSeek Key 后可生成 AI 归纳；输入为压缩快照 `gmr.snapshot.v1`，无 Key 不报错 |
| 产业雷达 `/industry` | 31 个一级主题 360° 圆形雷达；默认中国市场，仅保留中国/美国；已取消全球综合口径 |
| 一级主题管理 `/themes` | 主题/二级分类/产品 CRUD；默认核心每主题 ≤5、扩展观察每二级 ≤5；权重配置（同主题合计 100%）；数据类型/角色/数据源映射维护 |
| 主题详情 `/themes/:id` | 状态与判定理由、加权涨跌幅、趋势评分、覆盖率、波动率、1M/3M、产品极差；主题综合走势；产品排名与明细表；异常信号；相关主题；扩展产品 |
| 产品详情 `/products/:id` | 最新价/当日、区间涨跌幅、趋势、波动率、Z-score、成交量/持仓变化；K 线 + 成交量 + MACD + MA5/20/60；技术指标；相关产品；产业链关联；跨主题关联；数据源与状态 |
| 历史趋势 `/history` | 多产品归一化净值对比（起点=100，最多 8 个）；1M/3M/6M/1Y；支持 `?ids=&period=` 直达（供快照/分享） |
| 系统设置 `/settings` | 显示设置（正负模式/颜色/刻度/模拟模式）；界面快照配置 CRUD + “生成脚本” + 执行快照；数据状态与同步 |

## 界面快照（存图）说明

- 配置存储：`screenshot_config` 表 + `seed/screenshot_configs.json`（首次导入）+ `runtime/config/screenshot_configs.json`（修改后导出）；系统设置页可增删改。
- 预置 5 条：`radar_overview`（雷达）、`themes_admin`（主题管理）、`theme_detail`（主题详情）、`product_detail`（产品详情）、`history_trend`（历史趋势）。
- 产物格式 `format`：`html`（默认，**自包含离线可交互单文件**：内嵌数据/样式/ECharts 运行时，无外链，SVG 雷达 + ECharts 图表，带生成时间/来源/状态/模拟水印）、`png`（本机 Edge/Chrome 无头渲染 SPA 页面按视口截图）、`both`。
- 输出目录：`--out` 覆盖（相对路径按 `code/` 解析），否则用配置的 `output_dir`；文件名按 `file_template`（`{config_id}`/`{name}`/`{datetime}`）并自动追加序号避免覆盖。
- `gmr-desktop.cmd` 与 `gmr-web.cmd` 中的 `CAPTURE_ALL` 与每个配置的注释/循环调用均由系统按启用的快照配置生成；接口 `POST /api/system/script/generate` 可重新生成两个脚本。

## 主要 API（统一封套 `{data, timestamp, source, status, metadata}`）

- `GET /api/themes`、`GET/POST/PUT/DELETE /api/themes[/{id}]`、`GET/PUT /api/themes/{id}/weights`
- `GET /api/products`、`GET /api/products/selector`、`GET/POST/PUT/DELETE /api/products[/{id}]`、`GET /api/products/{id}/history`
- `GET /api/market/radar?period=&metric=&level=&theme=&market=`、`/api/market/trends`、`/api/market/history-trend?ids=&period=`、`/api/market/relations`、`/api/market/heatmap`(P1 占位)、`/api/market/flows`(P2 占位)
- `GET /api/settings`、`PUT /api/settings`、`GET /api/meta`
- `GET /api/system/data-status`、`POST /api/system/sync`、`GET /api/system/sync-state`、`POST /api/system/shutdown`
- `GET/POST/PUT/DELETE /api/screenshot-configs[/{id}]`、`GET /api/system/script`、`POST /api/system/script/generate`、`POST /api/system/capture`
- `GET /api/health`；FastAPI 自动文档：`/docs`

## 数据源与口径

- 真实数据源：新浪（国内期货主连/外盘期货/美股/A股/外汇/BTC 快照）+ 东财数据中心（美债 2Y/10Y/30Y、中债 10Y 收益率）+ 东方财富 push2his（美元指数、港股个股、碳交易板块等少量）+ 腾讯备用；免费公开源均为延迟行情，界面标注“真实数据 · 公开延迟源”。
- 缺失/陈旧：无数据产品标“数据缺失/不可用”；外盘持仓量缺失为 NULL（指标显示不可用，不参与聚合）；BTC 仅快照（历史需每日累积，日线不足时显示“数据不足”）。
- 口径：周期 1D/1W/1M/3M/6M/1Y 按各产品交易日回看 1/5/21/63/126/250 根；波动率=20 日对数收益年化（×√252）；Z-score=当前周期收益相对近 250 日同窗口收益分布；趋势评分=0.3 短期+0.4 中期+0.3 长期，映射五档标签；主题状态按 `seed/status_rules.json` 可配置规则（数据不足 > 异常波动 > 趋势反转 > 五档趋势）。
- 代理/扩展：proxy 产品带“代理”徽标与说明；`core_default` 参与默认权重与主题评分，`extended` 不占默认 5 席、不设默认权重；华友钴业通过 `product_theme_link` 跨主题共享到 T30 钴。

## 测试

```bash
cd code/backend && py -3 -m unittest discover -s tests -v     # 14 tests（原 7 + 驾驶舱规则/语义方向 7）
cd code/frontend && npm test                                   # 5 tests（radar 工具函数）
cd code/frontend && npm run build                              # tsc --noEmit + vite build
```

## 2026-12 改造（流动性 / 结论 / 口径收敛）

- 产业雷达取消全球综合口径，默认中国，仅保留中国与美国。
- `/asset-radar` 改为全球/中国/美国资金流动性代理观察，明确不是真实资金净流入。
- `/` 改为市场结论页：规则结论始终可用；配置 `GMR_DEEPSEEK_API_KEY` 或系统设置中的 Key 后可生成 AI 归纳。
- 删除宏观与风险页面；宏观数据仍供流动性与结论复用。`/macro` 会跳转到流动性页。
- `/network` 简化为一跳列表。
- 统一快照：`GET /api/snapshot`，schema `gmr.snapshot.v1`。
- DeepSeek Harness 插件见 `code/dsh-plugin/`。

## V2 补充实现（统一资产观测库 / 关联观察 / 市场结论）

### 导航与页面
| 路由 | 页面 | 说明 |
|---|---|---|
| `/` | 市场结论（默认首页） | 规则结论 + 可选 AI 归纳；展示依据、不能判断项与免责声明 |
| `/asset-radar` | 资金流动性 | 全球 / 中国 / 美国流动性代理；缺失不填 0；标的详情仍保留 `/asset-radar/instruments/:id` |
| `/industry` | 产业雷达 | 默认中国市场，仅中国/美国；左栏搜索/分组折叠/全选/全不选/恢复默认 |
| `/network` | 关联观察 | 先选对象，再看直接产业联系与近期同步对象；统计相关不代表因果 |
| `/themes` | 管理中心 | 三个标签页：产业主题管理（保持原有 CRUD/权重）、资产类别与标的（只读查看口径/数据状态/最新日期/样本数）、宏观指标（只读查看类型/频率/统计期/发布日期/修订/样本数） |
| `/history`、`/themes/:id`、`/products/:id`、`/settings` | 保持并在头部补充关联网络入口/口径提示 | 历史趋势新增产品类型/币种/频率/样本/数据区间与归一化说明；主题/产品详情补充“价格表现≠景气改善”与关联网络入口 |

### V2 数据模型与种子
- 新增表：`asset_class`、`asset_instrument`、`instrument_observation`、`macro_domain`、`macro_indicator`、`macro_observation`、`entity_relation`。
- 种子：`asset_classes.json`（12 L1 + 44 L2）、`asset_instruments.json`（63 个标的：ETF/期货/国债收益率/外汇/加密等，含 `indicator_type`、`economic_polarity`、`direction_rule`、`interpretation_rule`）、`macro_domains.json`（10 领域）、`macro_indicators.json`（11 个可用真实指标 + 其余领域如实待接入）、`relationships_v2.json`（41 条结构性关系：产业链/成本/需求/宏观敏感度/共同驱动）。
- 标准化评分口径：原始变化（价格/波动率 %；收益率 bp）相对自身近 250 期同口径波动的 Z 分数 → `tanh(Z/2)×100`（-100~+100）；收益率与波动率代理按方向规则反向；不同原始单位不可相加/平均；样本不足时评分留空并标注。
- 宏观指标：东财数据中心报表（GDP/PMI/CPI/PPI/货币供应 M0/M1/M2/70 城房价均值）+ 派生美债 10Y-2Y；低频数据展示 `reference_period`（统计所属期）与 `report_date`（数据源最近报告日）；公开报表不含发布日期/修订标记字段时如实显示“数据源未提供”，不编造实时性。
- 关联：结构性关系来自人工维护种子；统计相关基于主题加权日收益 / 资产日涨跌（收益率用日变动 bp）计算 Pearson r，要求共同样本 ≥ max(20, 窗口×0.5)，仅展示 |r|≥0.25（可叠加最小强度过滤），标注窗口、样本数、样本区间与更新时间。
- 背离检测：产业内部（主题加权方向 vs 核心产品广度）、结构性关联对（方向相反且超阈值）、跨区域股票分化、风险-资产背离（VIXY 代理 vs SPY）；每条事件附触发条件、证据与核查提示；价格-资金流背离因资金流不可用不生成。
- V2 同步：`sync_service.run_sync` 末尾调用 `v2_sync.sync_all`（63 个资产标的 + 11 个宏观指标），并在 `sync_log` 记录 `v2_sync`；失败保留旧观测（缺失不显示为 0）。顶栏「↻ 刷新数据」同时覆盖产业 + 资产 + 宏观。

### 新增 API
- `GET /api/assets/tree`、`GET /api/assets/radar?period=&level=class|sub|instrument&class_id=&sub_id=&region=&currency=&market=&as_of=`、`GET /api/assets/instruments/{id}?period=`、`GET /api/assets/admin`
- `GET /api/macro/overview?region=&period=`、`GET /api/macro/admin`
- `GET /api/network/entities`、`GET /api/network/graph?center=theme:T03&window=&group=&min_strength=&period=&limit=`、`GET /api/network/divergences?period=`
- `GET /api/overview?period=`
- `GET /api/liquidity/radar?period=`
- `GET /api/snapshot?period=`
- `GET /api/overview/conclusion?period=&use_ai=`
- `/api/system/data-status` 增加 `latest_industry_date` / `latest_asset_date` / `latest_macro_report_date`；`/api/market/history-trend` 增加产品类型/币种/频率/样本/区间与归一化说明；`/api/products/selector` 增加 `market_type/asset_type/currency/quote_unit`。

### 说明
- 全球资产与宏观数据来自独立观测库，**模拟开关仅作用于产业雷达/产品行情**，不影响资产与宏观真实数据（页面已标注）。
- 资金流数据不可用：不根据价格或成交额推断资金流向。
- 宏观就业（M03）、信用风险（M06 低频）、市场风险（M07 低频）、全球贸易（M08）、经济预期（M10）公开免费报表暂未接入，如实显示“数据源暂未接入”；市场风险/信用风险页以 VIXY、HYG/LQD、期限利差等市场代理补充展示（明确标注代理与局限）。

## 市场态势驾驶舱（独立新增页面 `/dashboard`，不替换全球总览）

- 导航：顶层页签为「全球市场雷达」「管理中心」「系统设置」；原 7 个分析页面收纳为「全球市场雷达」下的子页签（全球总览 / 市场态势驾驶舱 / 全球资产雷达 / 全球产业雷达 / 宏观与风险 / 关联网络 / 历史趋势），主题/产品详情归属「全球产业雷达」子页签；所有原页面与路由全部保留。
- 定位：同一数据源、同一指标口径、两种观察方式（总览适合深入查数；驾驶舱适合快速理解状态/强弱/关系）；不预测、不给出买卖/仓位建议、不把价格/成交额当资金流、不把结构性关系或统计相关说成因果。
- 布局（纵向分区、宽屏优先，非首屏模块按需延迟加载并独立报错/重试）：
  1. **整体状态摘要**：观察周期（1D/1W/1M/3M/6M/1Y）与统一筛选（市场区域/资产大类/产业主题/指标类型/数据状态/清除筛选）；规则化整体状态（风险偏好改善/风险偏好降温/风险规避增强/市场方向分化/窄幅震荡/信号混合·暂无法判断）；规则得分、2-3 个重点信号、最强/最弱维度、异常/背离数、数据完整度（资产 63 个/代理指标数/缺失数/维度覆盖）。
  2. **六维市场状态仪表盘**：全球股票 / 债券与利率 / 美元与外汇 / 大宗商品 / 全球流动性 / 市场波动与信用风险 六卡环形（中小屏自动网格）；每卡含状态、关键指标、周期、数据质量、代理/待接入标记；“查看详情”跳转原页面；点击卡片刻度查看完整指标/单位/来源/口径/解释；图例明确“红/绿仅用于价格类，收益率/流动性/波动率/宏观用中性或警示色，灰=不足/待接入”。
  3. **全球资产强弱 Treemap**：ECharts treemap，面积=已配置标的数量（非市值/权重）；颜色=标准化评分（-100~+100）；点击大类展开、点击标的进资产详情；支持最强/最弱/全部及本模块重置；缺失/样本不足灰色不按 0；附可访问性数据表。
  4. **全球股票区域分化地图**：简化示意地图（明确标注非精确地理边界/区域价格表现代理）+ 区域条形图；切换原始涨跌幅/标准化表现；最强/最弱/差值；点击地区查看代表 ETF 列表；加拿大、澳大利亚如实显示待接入；标注美元计价未做汇率调整。
  5. **31 个产业主题热力矩阵**：全部 31 主题；展示加权涨跌幅、状态、核心产品涨/跌/平数量、内部广度、数据完整度；广度与加权方向不一致时标记“内部广度偏弱/下跌集中或权重拖累”；点击进入主题详情。
  6. **市场广度与上涨/下跌结构**：全球股票 ETF、大宗商品、全部核心产品、区域代表资产四组的堆叠条；同时展示等权均值+上涨广度+缺失数；提示“上涨集中/下跌集中或权重拖累”；提供分母说明与成员清单。
  7. **资产—产业—宏观分层关联网络**：三层布局（A 宏观驱动 6 节点 / B 资产表现 12 节点 / C 产业主题 12 节点）；默认最多 24 条结构性关系 + 6 条强统计相关（|r|≥0.6），避免拥挤；每条边含关系类型、依据、定义、实证检验（近 120 日 Pearson r/样本/区间/更新时间）、当前同步/反向/待核查/不明显/数据不足状态；语义方向先转换（收益率上行→债券价格承压、VIXY 上行→风险情绪走弱、宏观低频按报告期变化）；点击节点看当前指标/语义方向/历史趋势/关联对象并可跳详情；点击边看完整解释；顶部筛选聚焦主题/大类/地区相关节点；结构化关系假设与统计相关明确区分（均非因果）；附可访问性关系表。
  8. **异常与背离观察中心**：复用现有背离检测 + 异常波动，按透明规则分“重要/关注/提示”；每条含类型、对象、周期、触发条件、当前数值、证据；对 A/B 背离提供**同尺度（仅 %）双向对照条**（计数/Z-score 用标签，避免尺度混淆）+ 近 20 个共同交易日归一化**双线小图**；标注短期背离（1M 与 3M 反向）、可信度、详情入口、阈值/规则折叠面板。
  9. **宏观经济与流动性小 multiples**：11 个已接入低频指标卡（GDP/CPI/PPI/PMI 制造与非制造/M0/M1/M2/M2-M1/美债 10Y-2Y/70 城房价），横轴按统计期；PMI 画 50 荣枯线、利差标 bp；同时展示统计所属期、最近报告日、发布日期（数据源未提供如实标注）、频率、单位、较上期变化、数据源、修订状态；无历史序列不画假曲线。
  10. **全球资金流向**：因无真实申赎/持仓/跨境资金数据，显示“资金流数据尚未接入”与 4 类口径区分说明，禁止生成模拟资金流图。
  11. **页脚**：数据状态定义（available/delayed/stale/partial/unavailable/pending/error）、观测日/产业/资产/宏观日期、方法版本、代理与口径说明、跳转入口。
- 统一数据状态与输出字段：新增 dashboard 接口的六维/广度等条目带 `id/name/category/value/displayValue/unit/period/observationDate/reportedDate/direction/status/source/isProxy/proxyDescription/sampleCount/methodVersion`；`unavailable/pending/error` 不转为 0。
- 交互与状态保持：筛选/周期写入 URL 并记录到 sessionStorage；返回页面自动恢复上次筛选与滚动位置（支持 `?scroll=assets|regions|industry|breadth|network|divergence|macro|flows` 深链）；各模块独立重置按钮；图表失败仅影响本模块；支持键盘焦点与数据列表替代方式；刷新数据不重置筛选。
- 新增 API：`GET /api/dashboard/overview?period=`、`/treemap?period=&region=&class_id=&indicator_type=&data_status=`、`/regions?period=&region=`、`/industry-map?period=&theme=`、`/breadth?period=&region=`、`/network?period=&theme=&class_id=&region=&relation_type=&min_strength=`、`/divergences?period=&theme=&region=`；宏观矩阵复用 `GET /api/macro/overview`。
- 规则核对（详见页面折叠面板与单测）：整体状态 = 各维度语义方向信号加权平均（股票 1.5 / 信用与波动率 1.25 / 美元 0.5 / 利率 0.5 / 商品 0.5；流动性低频不计分）；可用方向维度 <3 → 信号混合/暂无法判断；正负信号权重均 ≥1.0 → 市场方向分化；score≥0.55 → 风险偏好改善；0.15≤score<0.55 → 风险偏好改善（强度有限）；score≤-0.55 → 风险规避增强；-0.55<score≤-0.15 → 风险偏好降温；|score|<0.15 → 窄幅震荡。单测覆盖：`tests/test_dashboard.py`（7 项）。

## 全球产业数据体系升级（V2 · Phase 0 审计 + Phase 1 数据模型）

- 需求文档：`../requirements/全球产业数据体系重构与全球化升级需求文档.md`；Phase 0 审计报告与 CSV、实施方案见 `code/audit/`（`PHASE0_AUDIT_REPORT.md`、`GLOBAL_UPGRADE_PLAN.md` 及各类 CSV）。
- 审计脚本：`py -3 scripts/audit_global_coverage.py`（只读），报告生成 `py -3 scripts/build_audit_report.py`。
- 迁移（幂等，执行前自动备份 `runtime/backups/`）：`cd code/backend && py -3 -m app.migrations.v001_global_industry`；只新增表/字段（`market_regions`、`theme_region_weights`、`industry_chain_nodes`、`theme_region_results`、`theme_global_results`、`fx_rates` 等 14 张表 + `product` 区域/审计字段），不删旧表、不改旧计算，旧圆形雷达标记为旧版配置口径并继续保留。
- 已确认决策：区域权重等待外部客观数据源（未录入审核前不发布新版全球综合值）；T13 半导体试点 + 双轨覆盖等级；T01/T31 单列全球型主题；非美市场混合推进（美股 ETF/ADR 先试，本地源后续验证）。
- 雷达止血包（2026-12-24）：修复驾驶舱失效深链（`/macro` → `/asset-radar`、`/asset-radar?class=` → `/dashboard?class=`）与导航文案；产业雷达回放时右侧主题详情/代表产品/主题走势统一按 `as_of` 截断重算并标注“按当前库重算，非冻结快照”（不改变圆形雷达展示模式）；顶栏按市场分别展示 A 股/资产日期；`api/client` 自动携带 `X-GMR-Token`（系统设置可保存到浏览器 localStorage）；迁移纳入启动流程（`schema_migrations` + `v001_global_industry` 自动幂等执行/备份）。
- 上证指数每日复盘 MVP（2026-12-24，独立业务域 `/review`，子页签「上证复盘」）：新增 `trade_calendar`、`index_daily`、`review_snapshots`、`review_jobs`；同步上证指数与 8 只对照指数日线（新浪公开延迟源）；页面提供全页唯一交易日期（URL `date`，上一/下一交易日、最近交易日、近一周/近一月）、非交易日提示与最近交易日跳转、指数总览与对照表、数据质量条、冻结不可变快照（`POST /api/review/snapshot/freeze`）；全市场广度/风格/量能/消息板块/短线情绪/技术回放/明日情景观察均明确标记待接入/未启用，不以旧产业样本代替。接口：`/api/review/calendar`、`/api/review/daily?trade_date=`、`/api/review/snapshot/freeze`、`/api/review/snapshots`、`/api/review/sync`；`run_sync` 末尾同步复盘指数。
- 系统设置新增「DeepSeek Harness 通路检测」面板（2026-12-24）：`GET /api/system/harness-status` 逐段检测 GMR 后端、`/api/snapshot` `/api/liquidity/radar` `/api/overview/conclusion?use_ai=false`、DSH 进程、`11232` 桥接、插件版本/工具、provider 配置，输出故障点与解决方案；`POST /api/system/harness-test` 执行一次真实 DSH 会话实测（消耗少量账号额度、不写结论缓存），`POST /api/system/harness-reset` 归档并重置指定周期的 GMR 会话。
- 市场结论 AI 双通道（2026-12-24）：`/api/overview/conclusion` 在未配置 DeepSeek API Key 时自动尝试 DeepSeek Harness 本机插件桥接（`GMR_HARNESS_URL` 默认 `http://127.0.0.1:11232`，`GMR_AI_PROVIDER=auto|harness|deepseek`）；`dsh-gmr` 插件升级为在 DSH 内创建原生会话（`GMR 市场结论｜<周期>`，使用 `deepseek-account` 登录态）并调用 `gmr_*` 工具生成结论，结果缓存并可 `force=true` 强制重算；桥接不可用/失败自动回退规则结论。详见 `dsh-plugin/README.md`；修改插件后需完整重启 DSH Desktop 与 GMR 后端。
- Phase 1 新增只读接口：`GET /api/v2/coverage/themes`、`/api/v2/data-sources/health`、`/api/v2/themes/{id}/regions|products`、`/api/v2/industry/global-matrix`、`/api/v2/results/{id}/explain`（占位）；管理中心新增「全球覆盖审计（V2）」页签 `/themes?tab=v2`。新版 `/global-industry` 全景页与计算引擎 (`global_v2`) 在客观区域权重数据源就绪后实施，当前不以 0 或自造权重占位。

## 已知限制

- 免费公开源为延迟行情，不提供实时/Level-2；东财 push2 对突发请求敏感（已强制 IPv4 + 节流 + 熔断 + A股/ETF 新浪回退），东财相关少量标的（如美元指数、碳板块、个别港股/房地产产品）偶发同步失败，保留旧数据并在日志标注 partial。
- BTC 历史需自首次运行起每日累积（当前样本不足时评分留空）；ETH 以 ETHA 代理；铂金/钯金以 PPLT/PALL 代理。
- 宏观公开报表无发布日期与修订标记字段，页面如实标注“数据源未提供”；宏观指标为低频数据，不是实时指标。
- 结构性关系为人工维护的产业知识种子（当前 41 条），可继续扩充；统计相关仅为历史相关系数，不代表因果，可能受共同驱动/伪回归影响。
- 资金流向仍不可用（不以涨跌/成交额推断；驾驶舱与总览均明确显示“资金流数据尚未接入”）；总览页行业热力图仍为 P1 占位。
- 驾驶舱区域地图为离线简化示意地图（非精确地理边界/无 GeoJSON），以区域 ETF 价格表现代理展示；加拿大、澳大利亚未配置代表性 ETF，如实显示待接入。
- 驾驶舱分层网络为精选默认视图（6 宏观 + 12 资产 + 12 产业，默认最多 24 条结构性边 + 6 条统计相关边）；完整关系网络见“关联网络”页；结构性关系为人工维护假设，统计相关不等于因果。
- PNG 无头截图按配置视口截取（整页自动滚动截全页未实现）；`format=html` 的离线报告仍为按界面数据生成的导出模板（更完整交互请使用在线页面）。
- 前端构建产物 1.4MB（ECharts 全量引入），首屏为单页应用；资产/宏观/网络页已做按需请求与缓存，未做路由级代码拆分。
