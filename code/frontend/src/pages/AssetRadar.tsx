import { useEffect, useState } from 'react'
import { apiGet } from '../api/client'
import { useDataRefresh } from '../store/refresh'

const PERIODS = ['1D', '1W', '1M', '3M']

function stateClass(state: string) {
  if (state === 'loose') return 'border-red-200 bg-red-50 text-red-700'
  if (state === 'tight') return 'border-teal-200 bg-teal-50 text-teal-700'
  if (state === 'unknown') return 'border-slate-200 bg-slate-50 text-slate-500'
  return 'border-slate-200 bg-white text-slate-700'
}

export default function AssetRadar() {
  const [period, setPeriod] = useState('1W')
  const [d, setD] = useState<any>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const dataVersion = useDataRefresh((s) => s.version)

  useEffect(() => {
    setLoading(true)
    setError(null)
    apiGet(`/api/liquidity/radar?period=${period}`)
      .then(setD)
      .catch((e: any) => setError(e?.message || '加载流动性观察失败'))
      .finally(() => setLoading(false))
  }, [period, dataVersion])

  if (error) return <div className="mx-auto max-w-[1400px] px-4 py-6"><div className="card p-6 text-sm text-red-600">加载失败：{error}</div></div>
  if (!d) return <div className="mx-auto max-w-[1400px] px-4 py-6 text-sm text-slate-500">加载中…</div>

  return (
    <div className="mx-auto max-w-[1400px] px-4 py-4">
      <div className="card mb-3 p-4">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-lg font-extrabold text-slate-900">资金流动性观察</h1>
          <span className="badge border border-amber-300 bg-amber-50 text-amber-800">流动性代理，不是真实资金净流入</span>
          <span className="text-[11px] text-slate-500">数据至 {d.as_of || '—'}</span>
          <div className="ml-auto seg text-xs">
            {PERIODS.map((p) => <button key={p} className={period === p ? 'active' : ''} onClick={() => setPeriod(p)}>{p}</button>)}
          </div>
        </div>
        <p className="mt-2 text-xs leading-relaxed text-slate-600">{d.disclaimer}</p>
        {loading && <div className="mt-1 text-xs text-blue-500">更新中…</div>}
      </div>

      <div className="mb-3 grid gap-3 lg:grid-cols-3">
        {(d.scopes || []).map((s: any) => (
          <div key={s.scope} className={`card p-4 ${stateClass(s.state)}`}>
            <div className="text-xs font-semibold opacity-70">{s.name}</div>
            <div className="mt-1 text-xl font-extrabold">{s.state_label}</div>
            <div className="mt-1 text-[11px] opacity-70">有效指标 {s.valid_count} 个</div>
            <div className="mt-3 space-y-1.5">
              {(s.available_metrics || []).slice(0, 4).map((m: any) => (
                <div key={m.id} className="flex items-center justify-between gap-2 rounded-md bg-white/70 px-2 py-1 text-xs text-slate-700">
                  <span className="truncate">{m.name}</span>
                  <span className="shrink-0 font-semibold">{m.display || '—'} · {m.state_label}</span>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>

      <div className="card p-4">
        <h2 className="mb-2 text-sm font-bold text-slate-800">指标明细</h2>
        <div className="overflow-x-auto">
          <table className="table-base w-full text-xs">
            <thead>
              <tr>
                <th>口径</th><th>指标</th><th>最新值</th><th>变化</th><th>状态</th><th>日期</th><th>来源</th><th>说明</th>
              </tr>
            </thead>
            <tbody>
              {(d.scopes || []).flatMap((s: any) => (s.metrics || []).map((m: any) => (
                <tr key={m.id}>
                  <td>{s.name}</td>
                  <td>{m.name}</td>
                  <td>{m.display || '数据不足'}</td>
                  <td>{m.change === null || m.change === undefined ? '—' : m.change}</td>
                  <td>{m.state_label}</td>
                  <td>{m.as_of || '—'}</td>
                  <td>{m.source}</td>
                  <td className="text-slate-500">{m.proxy_note}</td>
                </tr>
              )))}
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-[11px] text-slate-500">{d.note}</p>
      </div>
    </div>
  )
}
