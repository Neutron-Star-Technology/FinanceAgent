/**
 * dsh-gmr — 只读访问本机 Global Market Radar，并提供 DSH 原生会话桥接，
 * 让 GMR 无需配置 DeepSeek API Key 也能通过插件工具生成市场结论。
 *
 * 两条链路：
 * 1) 常规 DSH 会话工具：gmr_get_snapshot / gmr_get_liquidity / gmr_get_rule_conclusion
 * 2) 本机桥接 HTTP（默认 127.0.0.1:11232）：POST /conclusion?period=
 *    → 在 DSH 内部创建/复用原生会话（deepseek-account 登录态）→ 模型调用上述工具 → 返回最终结论文本
 */
import { defineTool } from '@deepseek-ai/dsh-tools'
import http from 'node:http'
import crypto from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'

export const name = 'dsh-gmr'
export const inject = ['tools', 'agents', 'sessions', 'agentPresets']

const PLUGIN_VERSION = '1.1.1'
const PERIODS = new Set(['1D', '1W', '1M', '3M', '6M', '1Y'])
const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '::1'])
const DEFAULT_BASE_URL = 'http://127.0.0.1:8000'
const DEFAULT_TIMEOUT_MS = 20_000
const DEFAULT_BRIDGE_PORT = 11232
const DEFAULT_TURN_TIMEOUT_MS = 120_000
const MAX_RPC_BYTES = 16 * 1024

const ANALYSIS_RULES = [
  '流动性是代理指标，不是真实资金净流入。',
  '当前不能据此判断全球产业趋势。',
  '结果仅供观察，不构成买卖建议。',
  '缺失数据保持缺失，不能当成 0。',
].join('')

function logLine(level, ...args) {
  const text = `[dsh-gmr] ${args.map(a => (typeof a === 'string' ? a : JSON.stringify(a))).join(' ')}`
  if (level === 'error') console.error(text)
  else console.log(text)
}

function resolveBaseUrl(raw) {
  const text = String(raw || DEFAULT_BASE_URL).trim() || DEFAULT_BASE_URL
  let url
  try { url = new URL(text) } catch { throw new Error(`GMR baseUrl 无效: ${text}`) }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') throw new Error('GMR baseUrl 只允许 http/https')
  if (!LOOPBACK_HOSTS.has(url.hostname)) throw new Error('GMR 插件只连接本机回环地址，拒绝非本地主机')
  return url.origin
}

function resolvePeriod(raw) {
  const period = String(raw || '1W').trim().toUpperCase() || '1W'
  if (!PERIODS.has(period)) throw new Error(`不支持的周期: ${period}。可用值: 1D, 1W, 1M, 3M, 6M, 1Y`)
  return period
}

function authHeaders() {
  const token = String(process.env.GMR_API_TOKEN || '').trim()
  return token ? { 'X-GMR-Token': token } : {}
}

async function fetchGmrJson(baseUrl, requestPath, timeoutMs, signal) {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeoutMs)
  const onAbort = () => controller.abort()
  if (signal) {
    if (signal.aborted) controller.abort()
    else signal.addEventListener('abort', onAbort, { once: true })
  }
  try {
    const response = await fetch(`${baseUrl}${requestPath}`, {
      method: 'GET',
      headers: { Accept: 'application/json', ...authHeaders() },
      signal: controller.signal,
    })
    const text = await response.text()
    let body
    try { body = text ? JSON.parse(text) : null } catch { body = { detail: text.slice(0, 500) } }
    if (!response.ok) return { ok: false, status: response.status, path: requestPath, body }
    return body
  } catch (error) {
    const aborted = error && (error.name === 'AbortError' || controller.signal.aborted)
    return {
      ok: false, path: requestPath,
      error: aborted ? 'GMR 请求超时或已取消' : 'GMR 后端不可用',
      detail: error instanceof Error ? error.message : String(error),
    }
  } finally {
    clearTimeout(timer)
    if (signal) signal.removeEventListener('abort', onAbort)
  }
}

function jsonOutput() {
  return {
    schema: { type: 'json' },
    render: (_args, value) => [{ type: 'text', text: JSON.stringify(value) }],
  }
}

function periodParam() {
  return { type: 'string', description: '观察周期，默认 1W。可用值: 1D, 1W, 1M, 3M, 6M, 1Y。' }
}

function deepFreeze(value) {
  if (!value || typeof value !== 'object' || Object.isFrozen(value)) return value
  for (const key of Object.keys(value)) deepFreeze(value[key])
  return Object.freeze(value)
}

function createGmrUserMessage(text) {
  return deepFreeze(structuredClone({
    id: crypto.randomUUID(),
    role: 'user',
    content: [{ type: 'text', text }],
    source: { kind: 'gmr-conclusion-bridge' },
  }))
}

// 只取最终 assistant 文本；带工具调用的中间消息不当作最终回复
function assistantReplyText(message) {
  const blocks = Array.isArray(message?.content) ? message.content : []
  if (message?.toolCalls?.length || blocks.some(b => ['tool-call', 'tool_call', 'tool_use'].includes(b?.type))) return ''
  return blocks.filter(b => b?.type === 'text' && typeof b.text === 'string').map(b => b.text).join('')
}

function conclusionPrompt(period) {
  return [
    `你是 Global Market Radar 的市场观察助手。本次观察周期：${period}。`,
    '请严格按顺序调用以下本机 GMR 只读工具（不要调用其他工具，不要访问外部网络）：',
    `1. gmr_get_rule_conclusion，period="${period}"（返回规则结论与压缩依据）；`,
    `2. gmr_get_snapshot，period="${period}"（返回压缩市场快照）；`,
    `3. gmr_get_liquidity，period="${period}"（返回流动性雷达）。`,
    '强制约束：',
    '- 只能依据上述工具返回的 JSON 归纳，不得补充任何外部事实、新闻、行情或推测；',
    '- 流动性是代理指标，不得写成真实资金净流入；成交/货币供应/利率/美元都不能单独解释为资金流；',
    '- 当前不能判断全球产业趋势，必须保留这一限制；',
    '- 缺失数据保持缺失，不得当作 0；',
    '- 不得给出买卖、仓位、目标价或收益预测建议；结果仅供观察；',
    '- 只用中文，简洁准确。',
    '输出要求：只输出一个合法 JSON 对象，不要 markdown 代码块，不要输出额外前后缀文字。格式：',
    '{"headline":"一句话结论","paragraphs":["要点1","要点2","要点3"],"watchouts":["需要核查项"],"confidence":"low|medium|high","limitations":["不能判断的事项"]}',
  ].join('\n')
}

export function apply(ctx, config = {}) {
  const baseUrl = resolveBaseUrl(config.baseUrl)
  const timeoutMs = Number.isFinite(Number(config.timeoutMs))
    ? Math.max(1000, Number(config.timeoutMs))
    : DEFAULT_TIMEOUT_MS
  const bridgeEnabled = config.bridgeEnabled !== false
  const bridgePort = Number.isFinite(Number(config.port)) ? Number(config.port) : DEFAULT_BRIDGE_PORT
  const bridgeToken = String(config.bridgeToken || '').trim()
  const provider = String(config.provider || 'deepseek-account').trim() || 'deepseek-account'
  const model = String(config.model || 'deepseek-flash').trim() || 'deepseek-flash'
  const turnTimeoutMs = Number.isFinite(Number(config.turnTimeoutMs))
    ? Math.max(10_000, Number(config.turnTimeoutMs))
    : DEFAULT_TURN_TIMEOUT_MS
  const workdir = path.resolve(String(config.cwd || process.cwd()))
  const agentPresetId = String(config.agentPreset || 'standard').trim() || 'standard'
  const workspaceName = String(config.workspaceName || 'Global Market Radar')
  const sessionPrefix = String(config.sessionPrefix || 'gmr-conclusion')
  const statePath = path.resolve(
    String(config.statePath || path.join(process.env.DSH_HOME || path.join(os.homedir(), '.dsh'), 'dsh-gmr-bridge', 'sessions.json')),
  )

  // ---------------- 工具（保持原有 3 个只读工具） ----------------
  ctx.tools.register(defineTool({
    name: 'gmr_get_snapshot',
    description: `读取本机 GMR 压缩市场快照 GET /api/snapshot?period=。返回接口原始 JSON。${ANALYSIS_RULES}`,
    parameters: { period: periodParam() },
    timeoutMs,
    output: jsonOutput(),
    isConcurrencySafe: () => true,
    async execute(args, exec) {
      const period = resolvePeriod(args.period)
      return fetchGmrJson(baseUrl, `/api/snapshot?period=${encodeURIComponent(period)}`, timeoutMs, exec.signal)
    },
  }))

  ctx.tools.register(defineTool({
    name: 'gmr_get_liquidity',
    description: `读取本机 GMR 流动性雷达 GET /api/liquidity/radar?period=。返回接口原始 JSON。${ANALYSIS_RULES}`,
    parameters: { period: periodParam() },
    timeoutMs,
    output: jsonOutput(),
    isConcurrencySafe: () => true,
    async execute(args, exec) {
      const period = resolvePeriod(args.period)
      return fetchGmrJson(baseUrl, `/api/liquidity/radar?period=${encodeURIComponent(period)}`, timeoutMs, exec.signal)
    },
  }))

  ctx.tools.register(defineTool({
    name: 'gmr_get_rule_conclusion',
    description: `读取本机 GMR 规则结论 GET /api/overview/conclusion?period=&use_ai=false。固定关闭 AI，返回接口原始 JSON。${ANALYSIS_RULES}`,
    parameters: { period: periodParam() },
    timeoutMs,
    output: jsonOutput(),
    isConcurrencySafe: () => true,
    async execute(args, exec) {
      const period = resolvePeriod(args.period)
      return fetchGmrJson(
        baseUrl,
        `/api/overview/conclusion?period=${encodeURIComponent(period)}&use_ai=false`,
        timeoutMs,
        exec.signal,
      )
    },
  }))

  if (!bridgeEnabled) return

  // ---------------- 原生会话桥接 ----------------
  const sidFor = (key, generation = 0) => {
    const digest = crypto.createHash('sha256').update(generation ? `${key}\0${generation}` : key).digest('hex').slice(0, 32)
    return `${sessionPrefix}-${digest}`
  }
  const mappings = {} // key -> { sessionId, generation, title, updatedAt }
  const handles = new Map() // sid -> handle from ctx.agents.create/resume
  const pending = new Map() // sid -> { resolve, reject, timer, turnId, text, usage }
  const operations = new Map() // key -> Promise tail (serialize requests per key)

  function loadState() {
    try {
      if (!fs.existsSync(statePath)) return
      const data = JSON.parse(fs.readFileSync(statePath, 'utf8'))
      if (data && typeof data.sessions === 'object') Object.assign(mappings, data.sessions)
    } catch (error) {
      logLine('error', 'load state failed:', error?.message ?? error)
    }
  }
  function saveState() {
    try {
      fs.mkdirSync(path.dirname(statePath), { recursive: true })
      fs.writeFileSync(statePath, JSON.stringify({ version: 1, updatedAt: Date.now(), sessions: mappings }, null, 2), { mode: 0o600 })
    } catch (error) {
      logLine('error', 'save state failed:', error?.message ?? error)
    }
  }
  loadState()

  function sessionTitle(period) {
    return `GMR 市场结论｜${period}`
  }

  function titleService() {
    return (typeof ctx.get === 'function' ? ctx.get('sessionTitle') : undefined) ?? ctx.sessionTitle
  }

  async function applySessionTitle(agent, title) {
    const titles = titleService()
    try {
      const current = titles?.get?.(agent.session) ?? agent.session.snapshotEvents?.().filter(e => e.type === 'session/title').at(-1)?.data
      if (current?.title === title) return
      if (titles?.rename) titles.rename(agent.session, title)
      else agent.session.append('session/title', { title, messageSeqs: [], source: { kind: 'user' } })
    } catch (error) {
      logLine('error', 'rename session failed:', error?.message ?? error)
    }
  }

  async function attachWorkspace(sid) {
    try {
      const registry = typeof ctx.get === 'function' ? ctx.get('workspaceRegistry') : undefined
      if (!registry) return
      let workspace = typeof registry.resolveByPath === 'function' ? await registry.resolveByPath(workdir) : null
      if (!workspace && typeof registry.create === 'function') workspace = await registry.create(workdir, workspaceName)
      if (workspace?.attachSession) await workspace.attachSession(sid)
    } catch (error) {
      logLine('error', 'workspace attach unavailable:', error?.message ?? error)
    }
  }

  function archivedSet() {
    try {
      const registry = typeof ctx.get === 'function' ? ctx.get('workspaceRegistry') : undefined
      return new Set(registry?.archivedSessionIds ?? [])
    } catch { return new Set() }
  }

  async function ensureAgent(period, { forceNew = false } = {}) {
    const key = `gmr:conclusion:${period}`
    const title = sessionTitle(period)
    const archived = archivedSet()
    let mapping = mappings[key]
    let generation = mapping?.generation ?? 0
    let sid = mapping?.sessionId ?? sidFor(key, generation)
    const nextSid = () => {
      do {
        generation += 1
        if (generation > 10000) throw Object.assign(new Error('会话代数超限'), { code: 'SESSION_GENERATION_LIMIT' })
        sid = sidFor(key, generation)
      } while (archived.has(sid) || ctx.agents.get?.(sid))
    }
    let rotated = false
    const mustRotate = forceNew || (mapping && archived.has(sid))
    if (mustRotate && mapping) { nextSid(); rotated = true }

    const live = ctx.agents.get?.(sid)
    if (live) {
      await applySessionTitle(live, title)
      mappings[key] = { sessionId: sid, generation, title, updatedAt: Date.now() }
      saveState()
      return { key, sid, agent: live, title }
    }

    // 已有未归档会话：尝试 resume；失败则换代新建
    const agentOptions = { provider, model }
    let handle = null
    if (mapping && !forceNew && !rotated) {
      try {
        handle = await ctx.agents.resume({ resumeSessionId: sid, agentOptions })
      } catch (error) {
        logLine('error', 'resume failed, will create new session:', error?.message ?? error)
      }
    }
    if (!handle) {
      if (mapping && !forceNew && !rotated) nextSid()
      const presetService = ctx.agentPresets ?? (typeof ctx.get === 'function' ? ctx.get('agentPresets') : undefined)
      const setup = typeof presetService?.mount === 'function'
        ? async agentCtx => {
          const mounted = await presetService.mount(agentCtx, agentPresetId)
          if (mounted?.id && mounted.id !== agentPresetId) throw new Error(`GMR preset mount failed: ${agentPresetId}`)
        }
        : undefined
      handle = await ctx.agents.create({
        sessionId: sid,
        meta: { cwd: workdir, agentPreset: agentPresetId },
        agentOptions,
        ...(setup ? { setup } : {}),
      })
      handles.set(sid, handle)
      await attachWorkspace(sid)
    } else {
      handles.set(sid, handle)
    }
    const agent = ctx.agents.get?.(sid) ?? handle?.agent
    if (!agent) throw Object.assign(new Error('DSH Agent 未发布'), { code: 'AGENT_NOT_PUBLISHED' })
    await applySessionTitle(agent, title)
    mappings[key] = { sessionId: sid, generation, title, updatedAt: Date.now() }
    saveState()
    return { key, sid, agent, title }
  }

  // 全局事件监听：捕获目标 session 的 turn 完成与最终回复
  ctx.on('session/event', (session, event) => {
    const sid = String(session?.id ?? '')
    const item = pending.get(sid)
    if (!item) return
    if (event.type === 'turn/start' && item.turnId === null) {
      item.turnId = event.data?.turn ?? null
    }
    if (event.type === 'assistant/message' && item.turnId !== null && event.data?.turn === item.turnId) {
      const text = assistantReplyText(event.data?.message)
      if (text) item.text = text
      if (event.data?.usage) item.usage = event.data.usage
    }
    if (event.type === 'assistant/attempt' && item.turnId !== null && event.data?.turn === item.turnId && event.data?.usage) {
      item.usage = event.data.usage
    }
    if (event.type === 'turn/end' && item.turnId !== null && event.data?.turn === item.turnId) {
      pending.delete(sid)
      clearTimeout(item.timer)
      const reason = event.data?.reason?.kind
      const failure = event.data?.reason?.error
      if (reason === 'completed') {
        item.resolve({
          ok: true, sessionId: sid, title: item.title, text: item.text || '',
          turn: item.turnId, usage: item.usage || null,
        })
      } else {
        item.reject(Object.assign(new Error(`turn_${reason || 'failed'}`), {
          code: failure?.code ? String(failure.code) : `TURN_${String(reason || 'failed').toUpperCase()}`,
          detail: String(failure?.message ?? '').slice(0, 1000),
        }))
      }
    }
  }, { global: true })

  async function runConclusion(period, { forceNew = false } = {}) {
    const key = `gmr:conclusion:${period}`
    const previous = operations.get(key) ?? Promise.resolve()
    const task = previous.catch(() => {}).then(async () => {
      const { sid, agent, title } = await ensureAgent(period, { forceNew })
      if (pending.has(sid) || agent.status === 'running') {
        throw Object.assign(new Error('该周期的 GMR 结论会话正忙，请稍后重试'), { code: 'SESSION_BUSY', status: 409 })
      }
      const message = createGmrUserMessage(conclusionPrompt(period))
      const output = await new Promise((resolve, reject) => {
        const item = {
          resolve, reject, turnId: null, text: '', usage: null, title,
          timer: setTimeout(() => {
            if (pending.get(sid) !== item) return
            pending.delete(sid)
            try { agent.cancel?.({ kind: 'user' }) } catch { /* ignore */ }
            reject(Object.assign(new Error('DSH 结论生成超时'), { code: 'TURN_TIMEOUT', status: 504 }))
          }, turnTimeoutMs),
        }
        pending.set(sid, item)
        try {
          agent.followup(message)
        } catch (error) {
          clearTimeout(item.timer)
          pending.delete(sid)
          reject(error)
        }
      })
      try { await ctx.sessions.flush?.(agent.session) } catch { /* ignore */ }
      mappings[key] = { ...(mappings[key] || {}), sessionId: sid, title, updatedAt: Date.now() }
      saveState()
      return output
    })
    operations.set(key, task)
    try { return await task } finally { if (operations.get(key) === task) operations.delete(key) }
  }

  function readBody(req) {
    return new Promise((resolve, reject) => {
      const chunks = []
      let size = 0
      req.on('data', chunk => {
        size += chunk.length
        if (size > MAX_RPC_BYTES) { reject(Object.assign(new Error('请求体过大'), { status: 413, code: 'REQUEST_TOO_LARGE' })); req.destroy(); return }
        chunks.push(chunk)
      })
      req.on('end', () => {
        if (!chunks.length) return resolve({})
        try { resolve(JSON.parse(Buffer.concat(chunks).toString('utf8'))) }
        catch { reject(Object.assign(new Error('请求体不是合法 JSON'), { status: 400, code: 'INVALID_JSON' })) }
      })
      req.on('error', reject)
    })
  }

  const server = http.createServer(async (req, res) => {
    const reply = (code, body) => {
      if (res.destroyed || res.writableEnded) return
      res.writeHead(code, { 'content-type': 'application/json; charset=utf-8' })
      res.end(JSON.stringify(body))
    }
    try {
      if (bridgeToken) {
        const supplied = String(req.headers.authorization || '').replace(/^Bearer /i, '').trim() || String(req.headers['x-gmr-bridge-token'] || '').trim()
        const a = Buffer.from(supplied), b = Buffer.from(bridgeToken)
        if (a.length !== b.length || !crypto.timingSafeEqual(a, b)) return reply(401, { ok: false, error: 'unauthorized', code: 'UNAUTHORIZED' })
      }
      const url = new URL(req.url || '/', `http://127.0.0.1:${bridgePort}`)
      if (req.method === 'GET' && url.pathname === '/health') {
        return reply(200, {
          ok: true, plugin: name, version: PLUGIN_VERSION, bridge: 'native-session-v1',
          tools: ['gmr_get_snapshot', 'gmr_get_liquidity', 'gmr_get_rule_conclusion'],
          agentPreset: agentPresetId,
          provider, model, port: bridgePort, gmrBaseUrl: baseUrl,
          activeSessions: Object.values(mappings).map(m => ({ ...m, running: pending.has(m.sessionId) })),
          pendingTurns: pending.size, workspace: workdir, workspaceName,
        })
      }
      if (req.method === 'GET' && url.pathname === '/sessions') {
        return reply(200, { ok: true, sessions: Object.entries(mappings).map(([key, m]) => ({ key, ...m, running: pending.has(m.sessionId) })) })
      }
      if (req.method === 'POST' && url.pathname === '/conclusion') {
        const body = await readBody(req)
        let period
        try { period = resolvePeriod(body.period ?? url.searchParams.get('period') ?? '1W') }
        catch (error) { return reply(400, { ok: false, error: error.message, code: 'INVALID_PERIOD' }) }
        const forceNew = body.newSession === true || url.searchParams.get('newSession') === '1'
        const startedAt = Date.now()
        const result = await runConclusion(period, { forceNew })
        return reply(200, {
          ok: true, provider: 'deepseek-harness', plugin: name, pluginVersion: PLUGIN_VERSION,
          period, sessionId: result.sessionId, sessionTitle: result.title,
          text: result.text, usage: result.usage, elapsedMs: Date.now() - startedAt,
          model, dshProvider: provider,
        })
      }
      if (req.method === 'POST' && url.pathname === '/session/reset') {
        const body = await readBody(req)
        const period = resolvePeriod(body.period ?? '1W')
        const key = `gmr:conclusion:${period}`
        if (pending.has(mappings[key]?.sessionId)) return reply(409, { ok: false, error: '会话正在生成，稍后再重置', code: 'SESSION_BUSY' })
        const result = await runSessionResetOnly(period)
        return reply(200, { ok: true, ...result })
      }
      return reply(404, { ok: false, error: 'not_found', code: 'NOT_FOUND' })
    } catch (error) {
      const code = String(error?.code || 'BRIDGE_ERROR')
      const status = Number(error?.status) || (code === 'SESSION_BUSY' ? 409 : code === 'TURN_TIMEOUT' ? 504 : 503)
      return reply(status, { ok: false, error: String(error?.message || error), code, detail: error?.detail || '' })
    }
  })

  async function runSessionResetOnly(period) {
    const key = `gmr:conclusion:${period}`
    const old = mappings[key]
    const archived = archivedSet()
    let generation = (old?.generation ?? 0) + 1
    let sid = sidFor(key, generation)
    while (archived.has(sid) || ctx.agents.get?.(sid)) { generation += 1; sid = sidFor(key, generation) }
    try {
      const registry = typeof ctx.get === 'function' ? ctx.get('workspaceRegistry') : undefined
      if (old?.sessionId && registry?.archiveSession) await registry.archiveSession(old.sessionId)
    } catch { /* ignore archive failure */ }
    if (old?.sessionId && handles.has(old.sessionId)) {
      const h = handles.get(old.sessionId); handles.delete(old.sessionId)
      try { await h?.dispose?.() } catch { /* ignore */ }
    }
    mappings[key] = { sessionId: null, generation, title: sessionTitle(period), updatedAt: Date.now() }
    saveState()
    return { period, previousSessionId: old?.sessionId ?? null, nextGeneration: generation, nextSessionId: sid, note: '下次生成结论时会创建新的 DSH 原生会话' }
  }

  server.on('error', error => logLine('error', 'bridge server error:', error?.message ?? error))
  server.listen(bridgePort, '127.0.0.1', () => logLine('info', `bridge listening on 127.0.0.1:${bridgePort} provider=${provider} model=${model} gmr=${baseUrl}`))
  logLine('info', `plugin loaded v${PLUGIN_VERSION}; tools=3; bridge=127.0.0.1:${bridgePort}`)

  let disposed = false
  async function dispose() {
    if (disposed) return
    disposed = true
    for (const item of pending.values()) {
      clearTimeout(item.timer)
      item.reject(Object.assign(new Error('插件已停止'), { code: 'PLUGIN_STOPPED' }))
    }
    pending.clear()
    try { server.closeAllConnections?.() } catch { /* ignore */ }
    if (server.listening) await new Promise(resolve => server.close(resolve))
    for (const handle of handles.values()) { try { await handle?.dispose?.() } catch { /* ignore */ } }
    handles.clear()
  }
  if (typeof ctx.effect === 'function') ctx.effect(() => dispose)
  else if (typeof ctx.on === 'function') ctx.on('dispose', dispose)
}
