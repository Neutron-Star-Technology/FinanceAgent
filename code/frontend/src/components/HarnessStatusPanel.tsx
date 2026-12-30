import { useEffect, useState } from 'react'
import { apiGet, apiPost } from '../api/client'

const PERIODS = ['1D', '1W', '1M', '3M', '6M', '1Y']
const STATUS_STYLE: Record<string, string> = {
  ok: 'border-emerald-300 bg-emerald-50 text-emerald-700',
  warn: 'border-amber-300 bg-amber-50 text-amber-800',
  fail: 'border-red-300 bg-red-50 text-red-700',
  not_tested: 'border-slate-200 bg-slate-50 text-slate-500',
}
const STATUS_TEXT: Record<string, string> = { ok: '正常', warn: '需注意', fail: '故障', not_tested: '待实测' }
const STATUS_ICON: Record<string, string> = { ok: '✓', warn: '!', fail: '✕', not_tested: '○' }
const OVERALL: Record<string, { label: string; cls: string }> = {
  ok: { label: 'Harness 通路正常', cls: 'border-emerald-300 bg-emerald-50 text-emerald-700' },
  degraded: { label: 'Harness 通路降级', cls: 'border-amber-300 bg-amber-50 text-amber-800' },
  unavailable: { label: 'Harness 通路不可用', cls: 'border-red-300 bg-red-50 text-red-700' },
}

export default function HarnessStatusPanel() {
  const [period, setPeriod] = useState('1W')
  const [data, setData] = useState<any>(null)
  const [loading, setLoading] = useState(false)
  const [testing, setTesting] = useState(false)
  const [resetting, setResetting] = useState(false)
  const [testResult, setTestResult] = useState<any>(null)
  const [error, setError] = useState<string | null>(null)

  const load = () => {
    setLoading(true)
    setError(null)
    apiGet('/api/system/harness-status')
      .then((d: any) => setData(d))
      .catch((e: any) => setError(e?.message || '加载 Harness 通路状态失败'))
      .finally(() => setLoading(false))
  }
  useEffect(() => { load() }, [])

  const runTest = async () => {
    if (!window.confirm(`将创建/调用一次 DSH 原生会话（GMR 市场结论｜${period}）并消耗少量 DeepSeek 账号额度，是否继续？`)) return
    setTesting(true)
    setTestResult(null)
    setError(null)
    try {
      const r: any = await apiPost('/api/system/harness-test', { period })
      setTestResult(r)
      if (r?.status) setData(r.status)
    } catch (e: any) {
      setTestResult({ ok: false, code: 'HTTP_ERROR', error: e?.message || '实测请求失败', faults: [] })
    } finally {
      setTesting(false)
    }
  }

  const resetSession = async () => {
    if (!window.confirm(`确认归档并重置「GMR 市场结论｜${period}」的 DSH 会话？下次生成会创建新会话。`)) return
    setResetting(true)
    try {
      const r: any = await apiPost('/api/system/harness-reset', { period })
      setTestResult(r?.ok
        ? { ok: true, period, session_title: `已重置（上一会话 ${r?.result?.previousSessionId || '无'}，下一代会话将在下次生成时创建）` }
        : { ok: false, code: r?.code, error: r?.error, faults: r?.faults || [] })
      load()
    } catch (e: any) {
      setTestResult({ ok: false, code: 'HTTP_ERROR', error: e?.message || '重置失败', faults: [] })
    } finally {
      setResetting(false)
    }
  }

  const ov = data?.overall ? (OVERALL[data.overall] || OVERALL.unavailable) : null
  const cfg = data?.config || {}
  const bh = cfg.bridge_health || {}
  const steps = data?.steps || []
  const faults = data?.faults || []

  return (
    <div id="harness-status" className="card mb-3 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-bold text-slate-800">DeepSeek Harness 通路检测（无需 Key 生成市场结论）</h2>
        {ov && <span className={`badge border font-semibold ${ov.cls}`}>{ov.label}</span>}
        {data?.ready && <span className="badge border border-emerald-200 bg-white text-emerald-700">可生成 AI 结论</span>}
        {loading && <span className="text-[11px] text-blue-500">检测中…</span>}
        <div className="ml-auto flex flex-wrap items-center gap-2 text-xs">
          <label className="flex items-center gap-1 whitespace-nowrap text-slate-500">测试周期
            <select className="input w-16 py-0.5 text-xs" value={period} onChange={(e) => setPeriod(e.target.value)}>
              {PERIODS.map((p) => <option key={p} value={p}>{p}</option>)}
            </select>
          </label>
          <button className="btn btn-xs" disabled={loading} onClick={load}>{loading ? '检测中…' : '检测通路'}</button>
          <button className="btn btn-xs btn-primary" disabled={testing || resetting || !data} onClick={runTest}
                  title="会创建/调用一次 DSH 原生会话并消耗少量账号额度">
            {testing ? '实测生成中…' : '实测生成结论'}
          </button>
          <button className="btn btn-xs" disabled={resetting || testing} onClick={resetSession} title="归档当前 GMR 会话，下次生成使用新一代会话">
            {resetting ? '重置中…' : '重置 GMR 会话'}
          </button>
        </div>
      </div>

      <p className="mt-1 text-[11px] leading-relaxed text-slate-500">
        链路：GMR 后端 → 只读接口（/api/snapshot、/api/liquidity/radar、/api/overview/conclusion?use_ai=false）→ DeepSeek Harness Desktop 进程 →
        dsh-gmr 本机桥接 → DSH 原生会话（deepseek-account 登录态）→ 插件工具 → 市场结论页。点击「实测生成结论」会真实创建/调用一次 DSH 会话（消耗少量账号额度）。
      </p>

      {error && (
        <div className="mt-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
          {error} <button className="ml-2 underline" onClick={load}>重试</button>
        </div>
      )}

      {data && (
        <>
          {data.summary && (
            <div className={`mt-2 rounded-lg border px-3 py-2 text-xs ${ov?.cls || 'border-slate-200 bg-slate-50 text-slate-700'}`}>
              {data.summary} · 检测时间 {data.checked_at}
            </div>
          )}

          {/* 链路节点 */}
          <div className="mt-3 flex flex-wrap items-stretch gap-1.5">
            {steps.map((s: any, i: number) => (
              <div key={s.id} className="flex items-center gap-1.5">
                <div className={`min-w-[148px] flex-1 rounded-lg border px-2.5 py-2 text-xs ${STATUS_STYLE[s.status] || STATUS_STYLE.not_tested}`}
                     title={s.detail}>
                  <div className="flex items-center justify-between gap-1">
                    <span className="font-semibold">{STATUS_ICON[s.status] || '○'} {s.name.split('（')[0]}</span>
                    <span className="text-[10px]">{STATUS_TEXT[s.status] || s.status}</span>
                  </div>
                  <div className="mt-1 line-clamp-2 text-[10.5px] leading-snug opacity-80">{s.detail}</div>
                </div>
                {i < steps.length - 1 && <span className="shrink-0 text-slate-300">→</span>}
              </div>
            ))}
          </div>

          {/* 配置与桥接摘要 */}
          <div className="mt-3 grid gap-2 text-[11px] text-slate-600 md:grid-cols-2 xl:grid-cols-4">
            <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-2">
              <div className="text-[10px] font-semibold text-slate-400">桥接地址 / 版本</div>
              <div className="font-mono text-slate-800">{cfg.harness_url || '—'}</div>
              <div>插件版本：<b>{cfg.plugin_version || '未连接'}</b>{cfg.plugin_version && cfg.plugin_version !== '1.1.1' ? <span className="ml-1 text-amber-700">（建议更新到 1.1.1+ 并重启 DSH）</span> : null}</div>
              <div>端口：{bh.port ?? '—'} · pendingTurns：{bh.pendingTurns ?? '—'} · 活跃会话：{(bh.activeSessions || []).length}</div>
              <div>工作区：{bh.workspaceName || '—'}{bh.workspace ? `（${bh.workspace}）` : ''}</div>
            </div>
            <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-2">
              <div className="text-[10px] font-semibold text-slate-400">账号与模型（由 DSH 提供）</div>
              <div>provider：<b>{cfg.plugin_provider || '—'}</b> · model：<b>{cfg.plugin_model || '—'}</b></div>
              <div>DSH 进程：{cfg.dsh_process?.status === 'running' ? <b className="text-emerald-700">运行中</b> : <b className="text-red-600">{cfg.dsh_process?.detail || '未检测'}</b>}</div>
              <div>GMR_AI_PROVIDER：<b>{cfg.ai_provider_pref || 'auto'}</b> · Harness 启用：<b>{String(cfg.harness_enabled)}</b></div>
              <div>DeepSeek API Key：{cfg.deepseek_configured ? '已配置（auto 时优先）' : '未配置（走 Harness 桥接）'}</div>
            </div>
            <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-2">
              <div className="text-[10px] font-semibold text-slate-400">插件工具上报</div>
              {Array.isArray(cfg.plugin_tools) && cfg.plugin_tools.length ? (
                cfg.plugin_tools.map((t: string) => <div key={t} className="font-mono text-emerald-700">✓ {t}</div>)
              ) : <div className="text-amber-700">未上报工具列表：可能仍是旧插件或未完整重启 DSH；以「检测通路」故障提示为准。</div>}
            </div>
            <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-2">
              <div className="text-[10px] font-semibold text-slate-400">GMR 侧安全/端口</div>
              <div>GMR 后端：{cfg.gmr_backend_url}</div>
              <div>GMR_API_TOKEN：{cfg.gmr_api_token_configured ? '已配置（插件/请求需一致）' : '未配置'}</div>
              <div>插件 baseUrl 与 GMR 端口需一致；修改插件后需完整重启 DSH。</div>
            </div>
          </div>

          {/* 故障点与解决方案 */}
          <div className="mt-3">
            {faults.length > 0 ? (
              <div className="space-y-2">
                {faults.map((f: any) => (
                  <div key={`${f.id}-${f.code}`} className="rounded-lg border border-red-200 bg-red-50/60 p-2.5 text-xs">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="badge border border-red-300 bg-white text-red-700">故障点</span>
                      <span className="font-bold text-red-900">{f.title}</span>
                      {f.code && <span className="font-mono text-[10px] text-red-500">{f.code}</span>}
                    </div>
                    <div className="mt-1 text-[11px] leading-relaxed text-slate-700"><b>原因：</b>{f.reason}</div>
                    <div className="mt-1.5 text-[11px] font-semibold text-slate-800">解决方案：</div>
                    <ol className="mt-1 list-decimal space-y-0.5 pl-5 text-[11px] leading-relaxed text-slate-700">
                      {(f.solutions || []).map((s: string, i: number) => <li key={i}>{s}</li>)}
                    </ol>
                  </div>
                ))}
              </div>
            ) : (
              <div className="rounded-lg border border-emerald-200 bg-emerald-50/60 px-3 py-2 text-xs text-emerald-800">
                未发现通路故障。{data.ready ? '可点击「实测生成结论」验证一次完整 DSH 会话。' : '仍有待确认项，请查看上方步骤详情。'}
              </div>
            )}
          </div>

          {/* 实测结果 */}
          {testResult && (
            <div className={`mt-3 rounded-lg border p-3 text-xs ${testResult.ok ? 'border-emerald-200 bg-emerald-50/70' : 'border-red-200 bg-red-50/70'}`}>
              {testResult.ok ? (
                <>
                  <div className="font-bold text-emerald-800">实测生成成功（周期 {testResult.period}）</div>
                  <div className="mt-1 text-[11px] text-slate-700">
                    会话：<b>{testResult.session_title || '—'}</b> · sessionId：<span className="font-mono">{testResult.session_id || '—'}</span>
                    {testResult.elapsed_ms !== undefined ? ` · 耗时 ${testResult.elapsed_ms}ms` : ''}
                    {testResult.parse_status ? ` · 解析：${testResult.parse_status}` : ''}
                  </div>
                  {testResult.headline && <div className="mt-1 text-sm font-semibold text-slate-900">{testResult.headline}</div>}
                  {testResult.text_preview && <div className="mt-1 max-h-32 overflow-y-auto rounded bg-white/70 p-2 font-mono text-[10.5px] text-slate-600">{testResult.text_preview}</div>}
                  <div className="mt-1 text-[10.5px] text-slate-500">该测试不写入结论缓存；可在「市场结论」页点击“刷新结论”使用正式生成与缓存。</div>
                </>
              ) : (
                <>
                  <div className="font-bold text-red-800">实测生成失败{testResult.code ? `（${testResult.code}）` : ''}</div>
                  <div className="mt-1 text-[11px] text-slate-700">{testResult.error || '未知错误'}{testResult.period ? ` · 周期 ${testResult.period}` : ''}</div>
                  {(testResult.faults || []).map((f: any) => (
                    <div key={`${f.id}-${f.code}`} className="mt-2 rounded border border-red-200 bg-white/70 p-2">
                      <div className="font-semibold text-red-900">{f.title}</div>
                      <div className="mt-0.5 text-[11px] text-slate-700">{f.reason}</div>
                      <ol className="mt-1 list-decimal space-y-0.5 pl-5 text-[11px] text-slate-700">
                        {(f.solutions || []).map((s: string, i: number) => <li key={i}>{s}</li>)}
                      </ol>
                    </div>
                  ))}
                </>
              )}
            </div>
          )}

          {/* 逐段详情 */}
          <details className="mt-3 rounded-lg border border-slate-200 bg-slate-50/40 p-2 text-[11px] text-slate-600" open={faults.length > 0}>
            <summary className="cursor-pointer font-semibold text-slate-700">逐段检测详情（{steps.length} 步；点击折叠）</summary>
            <div className="mt-2 overflow-x-auto">
              <table className="table-base w-full">
                <thead><tr><th>步骤</th><th>状态</th><th>详情 / 错误</th><th>解决方案</th></tr></thead>
                <tbody>
                  {steps.map((s: any) => (
                    <tr key={s.id}>
                      <td className="whitespace-nowrap text-xs font-semibold text-slate-700">{s.name}</td>
                      <td><span className={`badge border ${STATUS_STYLE[s.status] || STATUS_STYLE.not_tested}`}>{STATUS_ICON[s.status]} {STATUS_TEXT[s.status] || s.status}</span></td>
                      <td className="max-w-[420px] text-[11px] leading-relaxed text-slate-600">
                        {s.detail}
                        {s.endpoints?.length > 0 && (
                          <div className="mt-1 space-y-0.5">
                            {s.endpoints.map((e: any) => (
                              <div key={e.id} className={e.status === 'ok' ? 'text-emerald-700' : 'text-red-700'}>
                                {e.status === 'ok' ? '✓' : '✕'} {e.name}（{e.path}）{e.http_status ? ` HTTP ${e.http_status}` : ''} {e.elapsed_ms !== undefined ? `· ${e.elapsed_ms}ms` : ''}{e.error ? ` · ${e.error}` : ''}
                              </div>
                            ))}
                          </div>
                        )}
                      </td>
                      <td className="max-w-[320px] text-[10.5px] leading-relaxed text-slate-500">
                        {(s.suggestions || []).length ? (s.suggestions || []).map((x: string, i: number) => <div key={i}>· {x}</div>) : <span className="text-slate-300">—</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>

          {/* 常见故障速查 */}
          <details className="mt-2 rounded-lg border border-slate-200 bg-slate-50/40 p-2 text-[11px] text-slate-600">
            <summary className="cursor-pointer font-semibold text-slate-700">常见故障点速查（错误码 → 原因 → 解决方案）</summary>
            <div className="mt-2 grid gap-2 md:grid-cols-2">
              {(data.quick_reference || []).map((q: any) => (
                <div key={q.code} className="rounded border border-slate-200 bg-white p-2">
                  <div className="font-mono text-[10.5px] font-semibold text-slate-700">{q.code}</div>
                  <div className="mt-0.5 font-semibold text-slate-800">{q.problem}</div>
                  <ol className="mt-1 list-decimal space-y-0.5 pl-5 text-[10.5px] leading-relaxed text-slate-600">
                    {(q.solutions || []).map((s: string, i: number) => <li key={i}>{s}</li>)}
                  </ol>
                </div>
              ))}
            </div>
          </details>
        </>
      )}
    </div>
  )
}
