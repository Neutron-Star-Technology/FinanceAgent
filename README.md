# Global Market Radar（FinanceAgent）

全球金融市场波动与产业关联观察系统：本地单机部署的 Web 应用（FastAPI + SQLite + React/Vite/ECharts），提供市场结论、市场态势驾驶舱、资金流动性代理、31 个产业主题雷达、关联观察、历史趋势、上证指数复盘（MVP）、管理中心与系统设置。

> 数据来自公开延迟源，仅供观察，不构成投资建议；缺失数据不按 0 处理；代理指标与结构性/统计关系均有明确标注。

## 文档导航

- [部署与环境配置说明](./DEPLOYMENT.md) — 开发/本地部署、环境变量、前端构建、测试、打包、排障
- [绿色包部署说明](./GREEN_PACKAGE_DEPLOYMENT.md) — 免安装绿色包（Windows）使用与部署
- [code/README.md](./code/README.md) — 架构、模块、接口、数据口径与已知限制
- [code/dsh-plugin/README.md](./code/dsh-plugin/README.md) — DeepSeek Harness 插件与免 API Key 结论桥接

## 目录结构

```text
code/
├── backend/         FastAPI + SQLite 后端（数据源适配、指标、服务、API、测试、种子）
├── frontend/        React + TypeScript + Vite + ECharts 前端
├── dsh-plugin/      DeepSeek Harness 插件（dsh-gmr：只读工具 + 本机结论桥接）
├── scripts/         本地打包（pack_release.py）、审计脚本
├── audit/           全球产业覆盖审计报告与 CSV
├── runtime/         运行期数据（首次启动自动生成；不提交 Git）
└── release/         本地打包产物（不提交 Git，发布到 GitHub Releases）
```

## 快速开始（本地开发）

```bash
# 1) 后端
cd code/backend
py -3 -m pip install -r requirements.txt
py -3 -m app.main                    # http://127.0.0.1:8000 ；首次启动自动建库、种子并后台同步

# 2) 前端（另开终端）
cd code/frontend
npm ci
npm run build                        # 构建到 dist/，由后端单端口托管
# 或开发模式：npm run dev（默认 5173，代理 /api → 127.0.0.1:8000）
```

更完整的 Python/Node 版本、环境变量、DSH Harness 插件、数据同步与排障见 [DEPLOYMENT.md](./DEPLOYMENT.md)。

## 当前能力概览

- **市场结论** `/`：规则结论 + 可选 AI 归纳（DeepSeek API Key 或本机 DeepSeek Harness 插件桥接，无 Key 走 DSH 登录态）
- **市场态势驾驶舱** `/dashboard`：六维状态、资产 Treemap、区域、产业热力、广度、分层网络、背离
- **资金流动性** `/asset-radar`：中国/美国/全球流动性代理（明确非真实资金净流入）
- **产业雷达** `/industry`：31 主题圆形雷达（周期、指标、时间回放、右侧详情/代表产品/关联观察）
- **关联观察** `/network`、**历史趋势** `/history`
- **上证复盘** `/review`（MVP）：上证指数 + 8 只对照指数、交易日历、唯一交易日期、质量条、不可变日终快照；全市场广度/量能/消息板块/情绪/推演明确待接入
- **管理中心** `/themes`、**系统设置** `/settings`（同步、快照存图、Harness 通路检测、API Token、DeepSeek Key）

## 许可与使用提示

- 公开免费数据源（新浪财经、东方财富等）为**延迟行情**，仅适合本地观察与研究；不代表具备商业使用/再分发授权，长期或商用请改用合规授权数据源。
- 本项目不提供投资建议、不预测收益、不给出买卖/仓位建议。
