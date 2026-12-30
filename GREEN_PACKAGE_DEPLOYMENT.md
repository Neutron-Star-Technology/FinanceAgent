# Global Market Radar 绿色包部署说明

适用产物：`global-market-radar-v0.1.0-<时间>.zip`（GitHub Releases 附件）或 `code/release/global-market-radar/` 目录。  
适用环境：Windows 10/11 x64；Python 3.14 x64（`py -3` 可用）。全程本地运行，不上传数据、不依赖外部服务器。

---

## 1. 包内包含什么

| 路径 | 说明 |
|---|---|
| `一键启动-桌面版.cmd` | 启动后台 + 用 Edge/Chrome `--app` 打开独立应用窗口（无地址栏/无标签页）；窗口关闭时停止由本次启动的后台 |
| `一键启动-网页版.cmd` | 启动后台 + 默认浏览器打开 `http://127.0.0.1:<端口>/` |
| `一键关闭.cmd` | 关闭桌面窗口 + 后台服务并释放端口（桌面版/网页版通用） |
| `一键启动并生成图.cmd` | 启动后台 → 生成全部界面快照（HTML）到 `runtime\exports\` → 自动关闭后台 |
| `backend/` | FastAPI 后端源码、种子配置 `seed/`、`requirements.txt`、`.env.example` |
| `frontend/dist/` | 已构建前端静态页面（后端单端口托管，无需 Node/npm） |
| `runtime/scripts/gmr-desktop.cmd` | 桌面版控制脚本：`start / stop / status / capture / run-all` |
| `runtime/scripts/gmr-web.cmd` | 网页版控制脚本：同上 |
| `runtime/config/app.conf` | 端口配置（默认 `GMR_PORT=8000`） |
| `runtime/wheels/` | 离线 Python 依赖 wheels（CPython 3.14 win_amd64，约 26 个包） |
| `runtime/gmr.db` | 打包时数据库快照（含行情/资产/宏观/复盘指数数据与种子） |
| `runtime/simulated/market_data_sim.json` | 模拟行情数据集 |
| `runtime/exports/` | 界面快照默认输出目录 |
| `README.md` | 包内简要说明 |

> 绿色包**不包含**：`code/dsh-plugin`（DeepSeek Harness 插件源码，见仓库 `code/dsh-plugin/`）、`runtime/backups/` 历史备份、开发日志、`node_modules`。

---

## 2. 首次启动步骤

1. 将 zip **解压到本地目录**（例如 `D:\apps\global-market-radar`），建议路径不含特殊权限限制；不要直接在压缩包内双击。
2. 确认本机有 Python 3.14 x64：
   ```bat
   py -3 --version
   ```
   若没有，请先安装 Python 3.14 x64（勾选 Add to PATH / 保留 `py` 启动器）。
3. 双击包根目录 **`一键启动-桌面版.cmd`** 或 **`一键启动-网页版.cmd`**。
   - 首次启动会执行 `python -m app.tools.deps` 依赖自检：缺少依赖时优先用 `runtime/wheels` 离线安装，无离线包时回退在线 `pip install -r requirements.txt`；
   - 随后启动后端（默认端口 8000）并打开界面；
   - 首次启动若数据库为空，会自动建种子库；数据库已有打包时数据，可直接查看。
4. 浏览器/应用窗口地址：`http://127.0.0.1:8000/`（默认首页为「市场结论」）。

> 若使用其他 Python 版本（非 3.14），离线 wheels 不兼容，首次启动会回退在线安装依赖，需联网。

---

## 3. 端口与启动控制

- 默认端口 8000；修改 `runtime\config\app.conf`：
  ```ini
  GMR_PORT=8080
  ```
  修改后所有脚本、桌面窗口、快照保存自动跟随。
- 临时指定端口（不改配置文件）：
  ```bat
  runtime\scripts\gmr-desktop.cmd start --port 8080
  ```
- 优先级：`--port N` / 环境变量 `GMR_PORT` > `runtime\config\app.conf` > 8000。

命令行控制（在 `runtime\scripts\` 下）：
```bat
gmr-web.cmd start                                   :: 启动后台并打开默认浏览器
gmr-desktop.cmd start                               :: 启动后台并打开浏览器应用窗口
gmr-web.cmd status                                  :: 查看运行状态
gmr-web.cmd stop                                    :: 关闭后台并释放端口
gmr-web.cmd capture all --out D:\gmr_exports        :: 保存全部界面快照（默认 HTML）
gmr-web.cmd run-all --out D:\gmr_exports            :: 启动 → 生成全部快照 → 关闭
```
- `GMR_NO_OPEN=1` 可只启动后台不打开窗口/浏览器；
- 桌面窗口由本机 Edge/Chrome `--app` 模式实现（独立 profile：`runtime\desktop_profile_<端口>`）；若后台由桌面脚本启动，关闭窗口会自动停后台；后台原本已运行时关闭窗口不影响后台。

---

## 4. 数据与同步

- 数据库：`runtime\gmr.db`（SQLite，WAL）。打包时已包含行情快照；首次/后续联网可更新。
- **刷新数据**：
  - 页面右上角「↻ 刷新数据」触发后台同步，完成后自动刷新页面；
  - 系统设置 → 立即同步行情；
  - 同步范围：158 个产业代表产品日线、63 个资产标的、11 个宏观指标、上证指数+8 只对照指数（新浪公开延迟源、东财等）；
  - 启动时若距上次同步超过 12 小时也会自动后台同步（可用环境变量 `GMR_AUTO_SYNC=false` 关闭）。
- **离线/断网**：可继续使用打包时数据库；或在系统设置/右上角开启**模拟数据开关**（仅作用于产业雷达/产品行情，全站标注“模拟数据”；资产/宏观独立观测库不受影响）。
- 同步失败时保留旧数据并在 `runtime\logs\backend.log` 与 `sync_log` 记录；东财 push2 偶发失败/熔断属已知限制。
- 数据来自公开延迟源，仅供观察，不构成投资建议。

---

## 5. AI 结论（可选，两种方式）

1. **DeepSeek API Key（最简单）**：系统设置 → DeepSeek API Key 填写并保存（或设置环境变量 `GMR_DEEPSEEK_API_KEY`）；无 Key 时一直可用规则结论。
2. **DeepSeek Harness（不配置 Key）**：需要本机安装并登录 DeepSeek Harness Desktop，并启用 `dsh-gmr` 插件（从源码仓库 `code/dsh-plugin` 安装，版本 v1.1.1+；详见 `DEPLOYMENT.md` 第 7 节）：
   - 从托盘完整退出并重开 DSH 后，访问 `http://127.0.0.1:11232/health` 应为 `ok:true`；
   - 系统设置 →「DeepSeek Harness 通路检测」→ 检测通路 → 实测生成结论；
   - 插件不在绿色包内，只装在 DSH Desktop 本机。
3. 无 Key、无 DSH 桥接或调用失败时自动回退为规则结论，不影响使用。

---

## 6. 界面快照（存图）

- 默认输出为 **自包含离线 HTML**（内嵌数据与 ECharts，可离线打开），保存到 `runtime\exports\` 或 `--out` 指定目录；
- 系统设置可把某配置 format 改为 `png` / `both`（用本机 Edge/Chrome 无头截图）；
- 修改快照配置后可点击「生成启动脚本」刷新 `gmr-desktop.cmd` / `gmr-web.cmd`（快照配置会进入脚本的 `CAPTURE_ALL`）；
- 一键启动并生成图脚本完成后会自动关闭后台。

---

## 7. 备份、更新与回滚

- **备份**：退出程序后复制 `runtime\gmr.db`（以及需要保留的 `runtime\exports`、`runtime\config\app.conf`）到安全位置；
- **更新绿色包**：
  1. 先运行 `一键关闭.cmd`（或 `gmr-web.cmd stop`）释放端口与数据库；
  2. 解压新版本到新目录，或保留自有 `runtime\gmr.db` 覆盖新包的 `runtime\gmr.db`（保留本地设置与数据）；
  3. 如端口/脚本有自定义，保留 `runtime\config\app.conf`；
- **回滚**：保留旧版本目录与备份的 `runtime\gmr.db`，退出新版本后切换回旧目录/旧库即可。

---

## 8. 已知限制

- 公开免费源为延迟行情，不提供实时/Level-2；东财 push2 偶发不可用（熔断/重试，保留旧数据）。
- BTC 历史需每日累积快照（当前样本不足时按“数据不足”处理）；ETH 以 ETHA 代理。
- 「上证复盘」为 MVP：当前仅上证+8 对照指数、交易日历、质量条、冻结快照；全市场广度/成交额/消息板块/情绪/技术回放/明日情景观察明确标注待接入/未启用。
- 全球产业 V2 新版全球综合值等待外部客观区域权重数据源，当前仅展示覆盖审计，不发布新全球结果。
- 资金流向仍不可用，不以价格/成交额推断；结构性关系/统计相关不代表因果。
- 仅面向本机单机使用，默认无用户鉴权；不要直接暴露公网；若开放局域网/多人使用请加反向代理与访问控制，并设置 `GMR_API_TOKEN`。

---

## 9. 常见问题

| 现象 | 处理 |
|---|---|
| 双击脚本闪退/提示 Python 错误 | 在 `runtime\scripts` 打开 cmd 执行 `gmr-web.cmd start` 查看报错；确认 `py -3 --version` 为 3.14 x64；检查依赖自检输出 |
| 端口被占用 | 退出旧后台（`一键关闭.cmd` 或 `gmr-web.cmd stop`）；或修改 `runtime\config\app.conf` 的 `GMR_PORT` |
| 页面无数据/旧数据 | 检查 `runtime\logs\backend.log` 与系统设置数据状态；联网点击「刷新数据」；查看数据源失败摘要；可开模拟模式演示 |
| 界面快照失败 | 默认 HTML 模式无需浏览器；若设为 png 请确认本机有 Edge/Chrome；确认 `--out` 目录可写 |
| 右键/双击打开的是旧端口 | 改端口后重新用脚本启动；顶部/系统设置显示当前端口 |
| 系统设置显示 Harness 通路降级 | 按面板故障点与解决方案处理；通常是 DSH 未运行、未登录、插件未启用/版本旧或未完整重启 |
