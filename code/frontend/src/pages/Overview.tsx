import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { apiGet } from '../api/client'
import ReplayBar from '../components/ReplayBar'
import { useDataRefresh } from '../store/refresh'

const PERIODS = ['1D', '1W', '1M', '3M', '6M', '1Y']

export default function Overview() {
  const [period, setPeriod] = useState('1W')
  const [asOf, setAsOf] = useState<string | null>(null)
  const [d, setD] = useState<any>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const dataVersion = useDataRefresh((s) => s.version)

  const load = (useAi = true, force = false) => {
    setLoading(true)
    setError(null)
    apiGet(`/api/overview/conclusion?period=${period}&use_ai=${useAi ? 'true' : 'false'}${force ? '&force=true' : ''}${asOf ? `&as_of=${encodeURIComponent(asOf)}` : ''}`)
      .then(setD)
      .catch((e: any) => setError(e?.message || '加载结论失败'))
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    load(true, false)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [period, asOf, dataVersion])

  if (error) return <div className="mx-auto max-w-[980px] px-4 py-6"><div className="card p-6 text-sm text-red-600">加载失败：{error}</div></div>
  if (!d) return <div className="mx-auto max-w-[980px] px-4 py-6 text-sm text-slate-500">正在生成市场结论…</div>

  const rule = d.rule || {}
  const ai = d.ai
  const headline = ai?.headline || rule.headline
  const paragraphs = ai?.paragraphs?.length
    ? ai.paragraphs
    : [rule.industry_cn, rule.industry_us, rule.liquidity_cn, rule.liquidity_us, rule.liquidity_global].filter(Boolean)

  return (
    <div className="mx-auto max-w-[980px] px-4 py-4">
      <ReplayBar asOf={asOf} onChange={setAsOf} />
      <div className="card mb-3 p-4">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-lg font-extrabold text-slate-900">市场结论</h1>
          <span className="badge border border-slate-200 bg-slate-50 text-slate-600">{d.mode === 'simulated' ? '模拟数据' : '真实数据 · 公开延迟源'}</span>
          <span className="text-[11px] text-slate-500">数据至 {d.as_of || '—'}</span>
          <div className="ml-auto flex flex-wrap items-center gap-2 text-xs">
            <div className="seg">
              {PERIODS.map((p) => <button key={p} className={period === p ? 'active' : ''} onClick={() => setPeriod(p)}>{p}</button>)}
            </div>
            <button className="btn btn-xs" disabled={loading} onClick={() => load(true, true)}>{loading ? '生成中…' : '刷新结论'}</button>
          </div>
        </div>
        <p className="mt-3 text-base font-bold leading-relaxed text-slate-900">{headline}</p>
        <div className="mt-2 text-[11px] text-slate-500">
          {d.ai_status === 'ok' || d.ai_status === 'cached' ? '当前展示 AI 归纳结论' : '当前展示规则结论'}
          {' · '}{d.ai_message}
          {ai?.provider === 'deepseek-harness' && (ai?.session_title || ai?.session_id) ? ` · DeepSeek Harness 会话：${ai.session_title || ai.session_id}` : ''}
          {ai?.usage?.total_tokens ? ` · 本次约 ${ai.usage.total_tokens} tokens` : (ai?.usage && (ai.usage.inputTokens || ai.usage.outputTokens) ? ` · 本次约 ${(ai.usage.inputTokens || 0) + (ai.usage.outputTokens || 0)} tokens` : '')}
        </div>
        {d.ai_status !== 'ok' && d.ai_status !== 'cached' && (
          <div className="mt-3 rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-sm text-blue-800">
            如需 AI 归纳结论，无需配置 Key 的方式：启动 DeepSeek Harness Desktop 并启用 dsh-gmr 插件（使用 DSH 已登录账号，本页会自动通过本机桥接创建 DSH 会话并调用插件生成结论）；也可到
            <Link to="/settings" className="mx-1 font-semibold underline">系统设置</Link>
            填写 DeepSeek API Key。不配置也可以继续看规则结论。
          </div>
        )}
      </div>

      <div className="card mb-3 p-4">
        <h2 className="mb-2 text-sm font-bold text-slate-800">说明</h2>
        <div className="space-y-2 text-sm leading-relaxed text-slate-700">
          {paragraphs.map((p: string, i: number) => <p key={i}>{p}</p>)}
        </div>
      </div>

      <div className="mb-3 grid gap-3 md:grid-cols-2">
        <div className="card p-4">
          <h2 className="mb-2 text-sm font-bold text-slate-800">需要核查</h2>
          {(ai?.watchouts || rule.risks || []).length ? (
            <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
              {(ai?.watchouts || rule.risks || []).map((x: string, i: number) => <li key={i}>{x}</li>)}
            </ul>
          ) : <div className="text-sm text-slate-500">当前没有需要优先核查的异常。</div>}
        </div>
        <div className="card p-4">
          <h2 className="mb-2 text-sm font-bold text-slate-800">当前不能判断</h2>
          <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
            {(rule.cannot_judge || []).map((x: string, i: number) => <li key={i}>{x}</li>)}
          </ul>
        </div>
      </div>

      <div className="card mb-3 p-4">
        <h2 className="mb-2 text-sm font-bold text-slate-800">依据</h2>
        <div className="space-y-1 text-xs text-slate-600">
          {(rule.evidence || []).map((e: any) => <div key={e.id + e.text}>{e.text}</div>)}
        </div>
      </div>

      <div className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-[11px] leading-relaxed text-slate-500">
        {(rule.disclaimer || []).join(' ')} 结论仅供观察，不构成投资建议。
      </div>
    </div>
  )
}
