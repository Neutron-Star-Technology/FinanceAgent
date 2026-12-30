# Global Market Radar 项目部署及环境配置说明

本文档说明从源码在本地部署/运行 Global Market Radar（下称 GMR）所需的软件环境、依赖安装、配置项、数据初始化、AI 结论（可选）、测试与打包流程。绿色包用户请直接看 [GREEN_PACKAGE_DEPLOYMENT.md](./GREEN_PACKAGE_DEPLOYMENT.md)。

---

## 1. 运行环境要求

| 组件 | 要求 | 说明 |
|---|---|---|
| 操作系统 | Windows 10/11 x64（推荐） | 后端为纯 Python，可移植到 Linux/macOS；绿色包脚本仅 Windows `.cmd` |
| Python | 3.14.x x64（已验证）；建议 ≥3.10 | 离线 wheels 对应 CPython 3.14 win_amd64；其他版本可用在线 pip |
| Node.js / npm | Node 22.13+ / npm 10+（仅构建前端或运行 Vite dev 需要） | 生产运行只需要构建好的 `frontend/dist` |
| 数据库 | SQLite（Python 内置，无需单独安装） | 数据库文件 `code/runtime/gmr.db`，首次启动自动建表与种子导入 |
| 内存/磁盘 | 建议 ≥2GB 内存，源码+运行库约数 GB | `runtime/backups`、`runtime/desktop_profile_*` 会随运行增长 |
| 网络 | 可选（仅同步真实行情/宏观数据时需要） | 无网时可使用模拟模式或已有数据库快照 |

可选组件：
- **DeepSeek Harness Desktop（DSH）**：不配置 DeepSeek API Key 时，通过 `code/dsh-plugin` 插件在 DSH 内创建原生会话生成市场结论（见第 7 节）。
- **Git**：拉取/提交代码与 GitHub Releases；运行程序不需要。

---

## 2. 获取代码与目录

```bash
git clone <你的仓库地址> FinanceAgent
cd FinanceAgent
```

重要目录：
- `code/backend/`：Python 后端（`app/`、`seed/`、`tests/`、`requirements.txt`、`.env.example`）
- `code/frontend/`：React/TypeScript 前端
- `code/dsh-plugin/`：DeepSeek Harness 插件
- `code/scripts/`：`pack_release.py` 打包脚本与审计脚本
- `code/runtime/`：**运行期目录**（数据库、日志、快照导出、备份、浏览器 profile），首次运行自动创建，不提交 Git
- `code/release/`：本地打包产物，不提交 Git；发布使用 GitHub Releases

---

## 3. 后端环境与启动

### 3.1 安装依赖

```bash
cd code/backend
py -3 -m pip install -r requirements.txt
```

`requirements.txt` 包含：FastAPI、Uvicorn、Pydantic、Requests、httpx、pytest。离线环境可使用绿色包内 `runtime/wheels/`（CPython 3.14 win_amd64）：
```bash
py -3 -m pip install --no-index --find-links=../release/global-market-radar/runtime/wheels -r requirements.txt
```

### 3.2 启动方式

```bash
# 开发态（前台运行，日志直接输出到终端）
cd code/backend
py -3 -m app.main

# 或后台服务方式（Windows，日志写入 code/runtime/logs/backend.log）
py -3 -m app.tools.service start
py -3 -m app.tools.service status
py -3 -m app.tools.service stop
```

- 默认监听 `127.0.0.1:8000`（仅本机）。
- 启动时自动执行：建目录 → 建表/种子导入 → 迁移检查（`schema_migrations`，幂等执行并备份）→ 写 PID → 条件自动同步（库为空或距上次 `sync_all` 超过 12 小时）。
- 健康检查：`GET http://127.0.0.1:8000/api/health`；接口文档：`/docs`。
- 手动同步：顶栏「↻ 刷新数据」、`POST /api/system/sync`，或 `py -3 -m app.tools.sync_once`（同步产业产品、资产标的、宏观指标、上证复盘指数）。

### 3.3 前端构建与开发

```bash
cd code/frontend
npm ci
npm run build        # tsc --noEmit && vite build → dist/，后端自动托管
npm test             # vitest（radar 工具函数测试）
npm run dev          # 开发模式：http://localhost:5173，/api 代理到 127.0.0.1:8000
```

> 生产运行只需构建后的 `code/frontend/dist`，由 FastAPI 在 8000 端口单端口托管；刷新前端后强制刷新浏览器缓存即可。

---

## 4. 配置项（环境变量与端口配置）

### 4.1 端口配置

优先级：**命令行 `--port N` / 环境变量 `GMR_PORT` > `code/runtime/config/app.conf` > 默认 8000**。

`code/runtime/config/app.conf`（纯 ASCII）：
```ini
GMR_PORT=8000
```

### 4.2 后端环境变量

参考 `code/backend/.env.example`（可直接复制为 `.env` 或设置系统环境变量；`.env` 不应提交 Git）：

| 变量 | 默认 | 说明 |
|---|---|---|
| `GMR_HOST` | `127.0.0.1` | 监听地址；建议保持本机回环 |
| `GMR_PORT` | `8000` | 服务端口（优先级高于 app.conf） |
| `GMR_AUTO_SYNC` | `true` | 启动时条件自动同步（库空或距上次同步 >12h） |
| `GMR_SYNC_LIMIT` | `420` | 同步保留日 K 条数（满足 1Y 与 Z-score 窗口） |
| `GMR_EM_INTERVAL` | `1.2` | 东财 push2 请求间隔秒数（防封禁节流） |
| `GMR_EM_CIRCUIT_SECONDS` | `600` | 东财熔断持续秒数 |
| `GMR_API_TOKEN` | 空 | 可选接口令牌；设置后除 `/api/health` 外请求需带 `X-GMR-Token`（前端可在系统设置保存到浏览器 localStorage；DSH 插件读取同名环境变量） |
| `GMR_DEEPSEEK_API_KEY` | 空 | 可选 DeepSeek API Key（也可在系统设置保存；优先于 SQLite 设置） |
| `GMR_DEEPSEEK_MODEL` | `deepseek-chat` | DeepSeek 模型名 |
| `GMR_AI_PROVIDER` | `auto` | `auto`（有 Key 用 DeepSeek，否则尝试 DSH Harness）/ `harness` / `deepseek` |
| `GMR_HARNESS_ENABLED` | `true` | 是否启用本机 DSH 桥接（`false` 时只能规则结论或 DeepSeek） |
| `GMR_HARNESS_URL` | `http://127.0.0.1:11232` | dsh-gmr 插件桥接地址（仅回环） |
| `GMR_HARNESS_TIMEOUT` | `130`（秒） | 等待 DSH 会话生成结论上限 |
| `GMR_HARNESS_TOKEN` | 空 | 可选：与插件 `bridgeToken` 一致 |
| `GMR_LOG_LEVEL` | `INFO` | 预留日志级别配置 |
| `GMR_PYTHON` | `py -3` | 启动脚本使用的 Python 命令 |
| `GMR_NO_OPEN` | 空 | 设为 `1` 时启动脚本不打开浏览器/桌面窗口（自动化/服务场景） |

### 4.3 前端环境变量

| 变量 | 说明 |
|---|---|
| `VITE_GMR_API_TOKEN` | 可选；构建/开发时注入 `X-GMR-Token`（也可在系统设置中把令牌保存到 localStorage） |
| `GMR_API_TOKEN` 后端一致 | 若后端启用令牌，前端必须持有相同值 |

> 首次启动自动生成 `runtime/`：`gmr.db`、`backups/`（迁移/恢复备份）、`logs/`、`run/`、`exports/`、`scripts/`（生成的 `gmr-desktop.cmd` / `gmr-web.cmd`）、`config/`、`simulated/`。请勿把这些本地运行文件提交到 Git；`runtime/gmr.db` 可能包含 DeepSeek Key、结论缓存等本地设置。

---

## 5. 数据初始化与同步

- **自动建库**：首次启动 `db.seed_if_empty()` 导入 31 个一级主题、158 个产品、15 个区域、63 个资产标的、宏观领域/指标、41+ 关系种子、截图配置等。
- **自动迁移**：启动时通过 `schema_migrations` 幂等执行 `v001_global_industry`（仅新增表/字段，不删旧表），执行前自动备份至 `runtime/backups/gmr_before_v001_<时间>.db`。
- **同步范围**：
  - 产业观察：158 个代表产品日线（新浪 A股/ETF、国内/外盘期货、美股/ETF、外汇、加密快照、东财等）
  - 资产/宏观：63 个资产标的（`instrument_observation`）与 11 个宏观指标（`macro_observation`）
  - 上证复盘 MVP：上证指数 + 8 只对照指数日线（新浪财经），并推导 A 股交易日历
- **同步频率**：启动条件同步（>12h）+ 顶栏手动刷新；当前无独立定时调度器（盘后自动任务尚未实现）。
- **数据源说明**：全部为公开延迟源，非实时；东方财富 push2 偶发熔断/失败时保留旧数据并标 partial；BTC 仅快照，历史需累积。
- **模拟模式**：右上角开关或系统设置启用；仅作用于产业雷达/产品行情与相关驾驶舱观察，不影响资产与宏观独立观测库；全站标注“模拟数据”。

---

## 6. 测试与验证

```bash
# 后端（unittest；当前 28 项）
cd code/backend
py -3 -m unittest discover -s tests -v

# 前端
cd code/frontend
npm test          # vitest 5 项
npm run build     # TypeScript 检查 + Vite 构建
```

---

## 7. 可选：DeepSeek Harness 插件（无需 API Key 生成结论）

不配置 DeepSeek Key 时，可让 GMR 的「市场结论」页通过 DeepSeek Harness Desktop（DSH）已登录账号 + `dsh-gmr` 插件生成结论。链路：
`GMR 页面 → /api/overview/conclusion → 本机 127.0.0.1:11232 桥接 → DSH 原生会话（deepseek-account）→ 调用 gmr_* 只读工具 → 返回结论`。

1. 本机安装并登录 **DeepSeek Harness Desktop**（验证版本 0.3.0-rc.2）。
2. 在 DSH → **Plugins** → Add plugin，填入插件目录绝对路径：
   ```text
   <项目目录>\code\dsh-plugin
   ```
   确认启用 `dsh-gmr`（v1.1.1+）。
3. **从托盘完整退出并重新打开 DSH**（DSH 缓存插件代码；修改插件后同样需要重启）。
4. 验证桥接：`curl http://127.0.0.1:11232/health`，应返回 `ok: true`、`version: 1.1.1`、`tools` 包含三个 `gmr_*` 工具、`provider: deepseek-account`。
5. 打开 GMR → **系统设置 → DeepSeek Harness 通路检测**，点「检测通路」→ 应显示 `Harness 通路正常`；点「实测生成结论」验证一次真实会话（会消耗少量 DSH 账号额度）。
6. 也可配置 DeepSeek API Key（`GMR_DEEPSEEK_API_KEY` 或系统设置）作为替代；`GMR_AI_PROVIDER=auto` 时优先 DeepSeek Key，无 Key 走 Harness。

> 插件配置在 `code/dsh-plugin/cordis.patch.yml`：`baseUrl`（GMR 后端地址，默认 `http://127.0.0.1:8000`，仅允许回环）、`port`（默认 11232）、`provider`/`model`（默认 deepseek-account/deepseek-flash）。如本机路径不同请调整 `cwd`；`bridgeToken` 可选。详见 `code/dsh-plugin/README.md`。

---

## 8. 打包绿色包（本地）

```bash
cd code
py -3 scripts/pack_release.py                # 构建前端 + 组装绿色包 + 下载离线 wheels + zip
py -3 scripts/pack_release.py --skip-build   # 复用现有 frontend/dist
py -3 scripts/pack_release.py --no-wheels    # 不带离线 wheels（目标机器需联网装依赖）
py -3 scripts/pack_release.py --version 0.1.0
```

- 产物：`code/release/global-market-radar/` 与 `code/release/global-market-radar-v<version>-<时间>.zip`。
- 打包前会修正 SQLite WAL；复制 `backend/`、`frontend/dist/`、`runtime/gmr.db`（行情快照）、种子/配置、生成启动脚本与 4 个一键 `.cmd`；不包含 `code/runtime/backups`、日志、导出文件等本地文件。
- 打包流程纯本地，不探测/连接任何业务服务器；wheels 下载使用 pip（需要网络或缓存）。
- 绿色包的具体运行说明见 [GREEN_PACKAGE_DEPLOYMENT.md](./GREEN_PACKAGE_DEPLOYMENT.md)。

---

## 9. 常见问题与排障

| 现象 | 排查/解决 |
|---|---|
| 端口 8000 被占用 | 改 `runtime/config/app.conf` 的 `GMR_PORT` 或 `--port 8080`；检查 `netstat -ano | findstr :8000`，用 `gmr-web.cmd stop` 关闭旧进程 |
| 启动时依赖缺失 | `py -3 -m app.tools.deps` 自检；离线包使用 `runtime/wheels`；或 `py -3 -m pip install -r requirements.txt` |
| `/api/v2/*` 或迁移报错 | 查看 `runtime/logs/backend.log`；迁移失败会自动从 `runtime/backups/` 备份排查；检查 `schema_migrations` |
| 页面只显示规则结论，没有 AI | 系统设置 → Harness 通路检测查看故障与解决方案；或配置 DeepSeek API Key；纯规则结论无 Key 也可用 |
| Harness 桥接 11232 不可达 | DSH 未运行 / 插件未启用 / DSH 未完整重启 / `GMR_HARNESS_URL` 与插件端口不一致；按设置面板故障方案处理 |
| 出现 `cannot get property "agentPresets" without inject` | 加载的是旧版 dsh-gmr（<1.1.1）；更新 `code/dsh-plugin` 后从托盘完整退出重开 DSH |
| 出现 `ACCOUNT_SIGN_IN_REQUIRED` | 在 DSH Desktop 登录账号；不要用外部 `dsh headless` 测试（账号登录态仅 DSH 应用内有效） |
| 行情不同步/某标的失败 | 公开源偶发失败会保留旧数据并标 partial；查看 `sync_log`/日志；点击刷新重试；检查 `GMR_EM_CIRCUIT_SECONDS` 熔断 |
| 页面数据日期与 A 股不一致 | 顶栏按市场显示最新日期（A股/美股/港股/全球品种/资产）；A 股与海外交易日不同属正常，不要只看最大日期 |
| 快照存图失败 | 默认 `format=html` 不依赖浏览器；改 `png/both` 需本机 Edge/Chrome；检查输出目录权限 |
| 绿色包双击没反应/闪退 | 确认 `py -3` 可用且为 Python 3.14 x64（离线 wheels 匹配）；用命令行运行 `runtime\scripts\gmr-web.cmd start` 查看报错；检查杀毒/路径权限 |

---

## 10. 安全与合规

- 默认仅监听 `127.0.0.1`，无用户体系；**不要直接暴露到公网**。多人/局域网使用前请配置反向代理 + 访问控制，并设置 `GMR_API_TOKEN`。
- 写接口（管理/同步/快照/关机）默认无鉴权；本地单机使用；生产化前应补鉴权与操作审计。
- 不要在代码、脚本、Issue、PR 中提交任何 API Key / Token / `.env` / `runtime/gmr.db` / `runtime/backups` / 日志。
- 公开免费行情与宏观接口为延迟数据，不代表具备商业软件长期抓取/再分发授权；生产或商业使用请使用授权数据源并自行确认合规。
- 本项目输出仅供观察与研究，不构成投资建议；上证复盘 MVP 暂只提供指数总览与质量骨架，全市场广度/消息板块/情绪/推演明确标注待接入，不以旧样本代替。
