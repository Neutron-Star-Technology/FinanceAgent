import { useEffect, useState } from 'react'
import { apiGet } from '../api/client'
import FlowTabs from '../components/FlowTabs'
import ReplayBar from '../components/ReplayBar'
import { useDataRefresh } from '../store/refresh'

const PERIODS = ['1D', '1W', '1M', '3M']

function stateCls(state: string) {
  if (state === 'expand') return 'border-red-200 bg-red-50'
  if (state === 'contract') return 'border-teal-200 bg-teal-50'
  if (state === 'neutral') return 'border-slate-200 bg-white'
  return 'border-slate-200 bg-slate-50'
}

function stateTextCls(state: string) {
  if (state === 'expand') return 'text-red-700'
  if (state === 'contract') return 'text-teal-700'
  if (state === 'neutral') return 'text-slate-700'
  return 'text-slate-400'
}

export default function Liquidity() {
  const [period, setPeriod] = useState('1W')
  const [asOf, setAsOf] = useState<string | null>(null)
  const [d, setD] = useState<any>(null)
  const [error, setError] = useState<string | null>(null)
  const version = useDataRefresh((s) => s.version)

  useEffect(() => {
    setError(null)
    apiGet(`/api/v2/liquidity/environment?period=${period}${asOf ? `&as_of=${encodeURIComponent(asOf)}` : ''}`)
      .then(setD)
      .catch((e: any) => setError(e?.message || '加载流动性环境失败'))
  }, [period, asOf, version])

  if (error) return <div className="mx-auto max-w-[1400px] px-4 py-6"><div className="card p-6 text-sm text-red-600">加载失败：{error}</div></div>
  if (!d) return <div className="mx-auto max-w-[1400px] px-4 py-6 text-sm text-slate-500">加载中…</div>

  const allMetrics = ((d.dims || []) as any[]).flatMap((dim) => (dim.metrics || []).map((m: any) => ({ ...m, dim_name: dim.name })))

  return (
    <div className="mx-auto max-w-[1400px] px-4 py-4">
      <FlowTabs />
      <ReplayBar asOf={asOf} onChange={setAsOf} />

      <div className="card mb-3 p-4">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-lg font-extrabold text-slate-900">全球流动性环境</h1>
          <span className="badge border border-amber-300 bg-amber-50 text-amber-800">环境代理，不回答资金去向</span>
          <span className="text-[11px] text-slate-500">数据至 {d.as_of || '—'}</span>
          <div className="ml-auto seg text-xs">
            {PERIODS.map((p) => <button key={p} className={period === p ? 'active' : ''} onClick={() => setPeriod(p)}>{p}</button>)}
          </div>
        </div>
        <p className="mt-2 text-xs leading-relaxed text-slate-600">
          本页观察全球金融体系的货币供给、融资环境与跨境流动性，判断流动性“环境”在扩张还是收缩；
          资金具体流向了哪里，请看“全球资金流向”和“全球资金配置”。
        </p>
      </div>

      {/* 四维状态卡 */}
      <div className="mb-3 grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        {((d.dims || []) as any[]).map((dim) => (
          <div key={dim.key} className={`card p-4 ${stateCls(dim.state)}`}>
            <div className="flex items-center justify-between">
              <div className="text-xs font-semibold text-slate-500">{dim.name}</div>
              <span className="text-[10px] text-slate-400">覆盖 {dim.cover}</span>
            </div>
            <div className={`mt-1 text-lg font-extrabold ${stateTextCls(dim.state)}`}>{dim.status_label}</div>
            <div className="mt-2 space-y-1">
              {(dim.metrics || []).slice(0, 4).map((m: any) => (
                <div key={m.id} className="flex items-center justify-between gap-2 rounded-md bg-white/70 px-2 py-1 text-[11px] text-slate-700">
                  <span className="truncate">{m.name}</span>
                  <span className="shrink-0 font-semibold">{m.display || '数据不足'} · {m.state_label}</span>
                </div>
              ))}
              {(dim.metrics || []).length === 0 && (
                <div className="rounded-md bg-white/70 px-2 py-2 text-[11px] text-slate-500">{dim.note}</div>
              )}
            </div>
            {dim.state !== 'not_supported' && (
              <div className="mt-2 text-[10px] leading-relaxed text-slate-500">{dim.note}</div>
            )}
          </div>
        ))}
      </div>

      {/* 综合观察 */}
      <div className="card mb-3 p-4">
        <h2 className="mb-1 text-sm font-bold text-slate-800">分维度观察结论</h2>
        <div className="grid gap-2 md:grid-cols-2">
          {((d.dims || []) as any[]).map((dim) => (
            <div key={dim.key} className="rounded-lg border border-slate-200 p-2 text-xs text-slate-600">
              <span className="font-semibold text-slate-700">{dim.name}：</span>
              <span className={stateTextCls(dim.state)}>{dim.status_label}</span>
              <span className="ml-1 text-slate-400">（有效指标 {dim.cover}）</span>
            </div>
          ))}
        </div>
        <p className="mt-2 text-[11px] leading-relaxed text-slate-500">{d.conclusion_note}</p>
        <p className="mt-1 text-[11px] text-slate-500">规则：{d.dimension_rule}</p>
      </div>

      {/* 指标明细 */}
      <div className="card p-4">
        <h2 className="mb-2 text-sm font-bold text-slate-800">指标明细</h2>
        <div className="overflow-x-auto">
          <table className="table-base w-full text-xs">
            <thead>
              <tr>
                <th>维度</th><th>口径</th><th>指标</th><th>最新值</th><th>变化</th><th>状态</th><th>日期</th><th>来源</th><th>说明</th>
              </tr>
            </thead>
            <tbody>
              {allMetrics.map((m: any) => (
                <tr key={`${m.dim_name}-${m.id}-${m.scope}`}>
                  <td>{m.dim_name}</td>
                  <td>{m.scope_name}</td>
                  <td>{m.name}</td>
                  <td>{m.display || '数据不足'}</td>
                  <td>{m.change === null || m.change === undefined ? '—' : m.change}</td>
                  <td>{m.state_label}</td>
                  <td>{m.as_of || '—'}</td>
                  <td>{m.source_name || m.source}</td>
                  <td className="text-slate-500">{m.proxy_note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-[11px] text-slate-500">
          仅展示全球、中国、美国三个口径；样本不足的指标保留在明细并标记数据不足，不填 0。
          覆盖情况：有效 {d.coverage?.valid ?? 0} / 登记 {d.coverage?.metrics ?? 0} 个指标。
        </p>
        <p className="mt-1 text-[11px] text-slate-500">{d.disclaimer}</p>
      </div>
    </div>
  )
}
