# Global Market Radar 的 DeepSeek Harness 插件（dsh-gmr）

让 DeepSeek Harness（DSH）读取本机 Global Market Radar（GMR）数据，并支持 **GMR 无需配置 DeepSeek API Key**，在 DSH 内创建原生会话、调用插件工具生成市场结论。

## 两套能力

### 1. DSH 会话只读工具（原有）
| 工具 | 请求 |
|---|---|
| `gmr_get_snapshot` | `GET /api/snapshot?period=` |
| `gmr_get_liquidity` | `GET /api/liquidity/radar?period=` |
| `gmr_get_rule_conclusion` | `GET /api/overview/conclusion?period=&use_ai=false` |

`period` 默认 `1W`，可用 `1D/1W/1M/3M/6M/1Y`。工具成功时原样返回 GMR 压缩 JSON，不附加额外解读。分析约束：

- 流动性是代理指标，不是真实资金净流入。
- 当前不能据此判断全球产业趋势。
- 结果仅供观察，不构成买卖建议。
- 缺失数据保持缺失，不能当成 0。

### 2. 本机结论桥接（v1.1+，供 GMR「市场结论」页无需 Key 生成结论）
插件在 DSH Desktop 进程内启动一个仅绑定回环地址的 HTTP 服务（默认 `127.0.0.1:11232`）：

| 接口 | 说明 |
|---|---|
| `GET /health` | 插件桥接健康状态、provider/model、端口、会话映射 |
| `GET /sessions` | 当前 `GMR 市场结论｜<周期>` 会话映射与运行状态 |
| `POST /conclusion` | 请求体 `{period:"1W", newSession?:false}`；在 DSH 内创建/复用原生会话，模型按提示词调用三个 `gmr_*` 工具后返回结论文本（JSON 文本） |
| `POST /session/reset` | `{period:"1W"}` 归档旧会话并让下一周期创建新一代原生会话 |

实现方式（与 WeChatAgent 的 `dsh-social-bridge-plugin` 同思路）：
- 插件 `inject = ['tools', 'agents', 'sessions']`，直接使用 DSH 原生 `ctx.agents.create/resume`、`ctx.sessions.flush`、`ctx.agents.get`、`sessionTitle.rename`、`workspaceRegistry.attachSession`；
- 使用 `provider: deepseek-account`（默认）、`model: deepseek-flash`，复用 **DSH Desktop 已登录账号**，因此 GMR 无需配置 Key；
- 每个周期对应一个原生 DSH 会话（标题 `GMR 市场结论｜1W` 等），会出现在 DSH 会话/工作区列表中；会话被归档后自动换代；
- 强制约束：提示词要求模型只调用三个 `gmr_*` 工具、只基于工具返回数据归纳、不得补充外部事实/买卖建议、保留“不能判断全球产业趋势”等限制；GMR 后端还会对返回文本做 JSON/文本兜底解析与规则结论回退。

## 运行前提
1. 本机已安装并登录 DeepSeek Harness Desktop（验证版本 `0.3.0-rc.2`）。
2. GMR 后端已启动，并包含 `/api/snapshot`、`/api/liquidity/radar`、`/api/overview/conclusion` 路由（`main.py` 已挂载 `insight` 路由），默认地址 `http://127.0.0.1:8000`；可在 `cordis.patch.yml` 修改 `baseUrl`（只允许回环地址）。
3. 如设置了 `GMR_API_TOKEN`，插件会作为 `X-GMR-Token` 发送给本机后端；可选 `bridgeToken` 用于保护桥接 HTTP。

## 安装与更新
官方安装路径是 profile 的插件管理，不要手改 `package.json` 或 `cordis.patch.yml`。

### 方法一：Desktop 界面
1. 打开 DeepSeek Harness → **Plugins（插件）** → **Add plugin**。
2. 填入本目录绝对路径：`F:\01-mydeepseek\deepseekStanderd\02-others\03_finance_code\code\dsh-plugin`
3. 确认安装并启用 `dsh-gmr`；新开一个会话确认工具列表出现三个 `gmr_*` 工具。

### 方法二：官方 CLI
```powershell
& "F:\01-mydeepseek\DSH Desktop\resources\runtime\cli\bin\dsh.cmd" plugin --profile desktop add --ignore-scripts "F:\01-mydeepseek\deepseekStanderd\02-others\03_finance_code\code\dsh-plugin"
```
`plugin add` 只完成依赖安装，不会自动写入 `dsh.profile.bundles`；需要在 DSH **Plugins** 里启用 `dsh-gmr`，然后 **从托盘完整退出并重新打开 DSH**（DSH 会缓存已加载插件代码，修改 `index.js`/`cordis.patch.yml` 后同样需要完整重启）。

## 配置（插件自带 `cordis.patch.yml`，可在 profile 覆盖）
```yaml
baseUrl: http://127.0.0.1:8000
timeoutMs: 20000
bridgeEnabled: true
port: 11232
provider: deepseek-account
model: deepseek-flash
turnTimeoutMs: 120000
workspaceName: Global Market Radar
# statePath 默认 ~/.dsh/dsh-gmr-bridge/sessions.json
# 可选: bridgeToken / agentPreset / cwd / sessionPrefix
```

## GMR 侧对接（无需 Key）
- 默认 `GMR_AI_PROVIDER=auto`：若系统设置或 `GMR_DEEPSEEK_API_KEY` 配置了 DeepSeek Key，则用 DeepSeek API；否则自动尝试 `GMR_HARNESS_URL`（默认 `http://127.0.0.1:11232`）的 DSH 桥接。
- 强制使用 Harness：`GMR_AI_PROVIDER=harness`；关闭桥接：`GMR_HARNESS_ENABLED=false`；可设 `GMR_HARNESS_TIMEOUT=130`、`GMR_HARNESS_TOKEN`。
- 「市场结论」页点击「刷新结论」会强制重算（`force=true`）；生成成功后显示 `DeepSeek Harness 会话：GMR 市场结论｜<周期>` 与耗时/token（若有）。桥接不可用或失败时自动回退规则结论并提示原因。
- 正常生成后结果按快照哈希缓存在本地，避免重复消耗 DSH 账号额度。

## 冒烟测试
```powershell
# 1) GMR 后端三个接口
node "F:\01-mydeepseek\deepseekStanderd\02-others\03_finance_code\code\dsh-plugin\smoke-test.mjs"
# 2) DSH 桥接（需 DSH 已重启加载插件）
curl http://127.0.0.1:11232/health
```
- 后端未启动：`"backend":"down"`，退出码 2；接口失败退出码 1；全部成功退出码 0。
- 桥接 `/health` 返回 `ok: true` 且 `provider: deepseek-account` 表示插件桥接已加载。

## 常见问题
- `/health` 连接失败：DSH 未重启加载新版插件、插件未启用、或端口被占用（改 `port`）。
- `/conclusion` 返回 `ACCOUNT_SIGN_IN_REQUIRED` / 账号错误：确认 DSH Desktop 已登录账号并保持运行；桥接依赖 DSH 宿主内账号态，不依赖外部 CLI。
- GMR 页面仍显示规则结论：确认 GMR 后端已重启加载新版 `conclusion_service`，且 `curl http://127.0.0.1:11232/health` 正常；必要时点击「刷新结论」强制重算。
- 会话出现在 DSH 的「Global Market Radar」工作区下，标题为 `GMR 市场结论｜<周期>`；重置会话使用 `POST /session/reset`。
- 仅当显式配置 `agentPreset` 时插件才挂载指定 DSH preset；默认使用 DSH 默认 preset。提示词已限制仅使用 GMR 只读工具。

## 卸载
在 DSH **Plugins** 中移除 `dsh-gmr`，或执行：
```powershell
& "F:\01-mydeepseek\DSH Desktop\resources\runtime\cli\bin\dsh.cmd" plugin --profile desktop remove dsh-gmr
```
