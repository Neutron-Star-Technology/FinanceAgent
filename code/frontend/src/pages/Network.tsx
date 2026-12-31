import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { apiGet } from '../api/client'
import ReplayBar from '../components/ReplayBar'
import { useDataRefresh } from '../store/refresh'

const QUICK = [
  ['theme:T03', '贵金属'],
  ['theme:T13', '芯片与半导体'],
  ['theme:T14', '人工智能'],
  ['theme:T04', '能源'],
  ['instrument:cm_gold', '黄金'],
]

export default function Network() {
  const [sp, setSp] = useSearchParams()
  const center = sp.get('center') || 'theme:T03'
  const period = sp.get('period') || '1W'
  const asOf = sp.get('as_of') || ''
  const setAsOf = (v: string | null) => {
    const next = new URLSearchParams(sp)
    if (v) next.set('as_of', v); else next.delete('as_of')
    setSp(next, { replace: true })
  }
  const dataVersion = useDataRefresh((s) => s.version)
  const [entities, setEntities] = useState<any>({ themes: [], instruments: [], macros: [] })
  const [d, setD] = useState<any>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [q, setQ] = useState('')

  useEffect(() => {
    apiGet('/api/network/entities').then(setEntities).catch(() => {})
  }, [dataVersion])

  useEffect(() => {
    setLoading(true)
    setError(null)
    apiGet(`/api/network/graph?center=${encodeURIComponent(center)}&period=${period}&limit=8${asOf ? `&as_of=${encodeURIComponent(asOf)}` : ''}`)
      .then(setD)
      .catch((e: any) => { setError(e?.message || '加载关联失败'); setD(null) })
      .finally(() => setLoading(false))
  }, [center, period, asOf, dataVersion])

  const options = useMemo(() => {
    const all = [...(entities.themes || []), ...(entities.instruments || [])]
    const s = q.trim().toLowerCase()
    return s ? all.filter((x: any) => `${x.name} ${x.id}`.toLowerCase().includes(s)).slice(0, 20) : all.slice(0, 20)
  }, [entities, q])

  const setCenter = (c: string) => {
    const next = new URLSearchParams(sp)
    if (c === 'theme:T03') next.delete('center')
    else next.set('center', c)
    setSp(next)
  }

  const structural = (d?.edges || []).filter((e: any) => e.relation_group === 'structural')
  const statistical = (d?.edges || []).filter((e: any) => e.relation_group === 'statistical')
  const nodeName = (key: string) => (d?.nodes || []).find((n: any) => n.key === key)?.name || key

  return (
    <div className="mx-auto max-w-[1100px] px-4 py-4">
      <ReplayBar asOf={asOf || null} onChange={setAsOf} />
      <div className="card mb-3 p-4">
        <h1 className="text-lg font-extrabold text-slate-900">关联观察</h1>
        <p className="mt-1 text-xs leading-relaxed text-slate-500">
          先选一个对象，再看它的直接关联。结构性关系是人工维护的产业联系，统计相关只是历史同步程度，二者都不代表因果。
        </p>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {QUICK.map(([c, label]) => (
            <button key={c} className={`btn btn-xs ${center === c ? 'btn-primary' : ''}`} onClick={() => setCenter(c)}>{label}</button>
          ))}
          <input className="input w-48 py-1 text-xs" placeholder="搜索主题或产品" value={q} onChange={(e) => setQ(e.target.value)} />
          <select className="input w-56 py-1 text-xs" value={center} onChange={(e) => setCenter(e.target.value)}>
            {options.map((x: any) => <option key={`${x.type}:${x.id}`} value={`${x.type}:${x.id}`}>{x.name}</option>)}
          </select>
        </div>
      </div>

      {loading && <div className="card mb-3 p-4 text-sm text-slate-500">加载中…</div>}
      {error && <div className="card mb-3 p-4 text-sm text-red-600">{error}</div>}

      {d && (
        <>
          <div className="card mb-3 p-4">
            <div className="text-xs text-slate-500">当前对象</div>
            <div className="mt-1 text-xl font-extrabold text-slate-900">{d.center?.name}</div>
            <div className="mt-1 text-sm text-slate-600">{d.center?.value_text || '暂无最新表现'} · {period}</div>
          </div>

          <div className="mb-3 grid gap-3 md:grid-cols-2">
            <div className="card p-4">
              <h2 className="mb-2 text-sm font-bold text-slate-800">直接相关的产业联系（{structural.length}）</h2>
              <div className="space-y-2">
                {structural.map((e: any) => {
                  const other = e.source === `${d.center.type}:${d.center.id}` ? e.target : e.source
                  return (
                    <button key={e.id} className="w-full rounded-lg border border-slate-200 p-2 text-left hover:bg-slate-50" onClick={() => setCenter(other)}>
                      <div className="text-sm font-semibold text-slate-800">{nodeName(other)}</div>
                      <div className="mt-0.5 text-xs text-slate-500">{e.relation_type_label} · {e.label || e.evidence}</div>
                    </button>
                  )
                })}
                {!structural.length && <div className="text-xs text-slate-400">当前对象没有已配置的直接产业联系。</div>}
              </div>
            </div>
            <div className="card p-4">
              <h2 className="mb-2 text-sm font-bold text-slate-800">近期走势比较同步的对象（{statistical.length}）</h2>
              <div className="space-y-2">
                {statistical.map((e: any) => {
                  const other = e.source === `${d.center.type}:${d.center.id}` ? e.target : e.source
                  return (
                    <button key={e.id} className="w-full rounded-lg border border-slate-200 p-2 text-left hover:bg-slate-50" onClick={() => setCenter(other)}>
                      <div className="text-sm font-semibold text-slate-800">{nodeName(other)}</div>
                      <div className="mt-0.5 text-xs text-slate-500">{typeof e.window === 'number' ? `近 ${e.window} 日` : (e.window || '近期')}相关系数 {e.pearson_r ?? '—'} · 样本 {e.sample_size ?? '—'} · 不是因果</div>
                    </button>
                  )
                })}
                {!statistical.length && <div className="text-xs text-slate-400">当前没有足够样本计算统计相关。</div>}
              </div>
            </div>
          </div>
        </>
      )}

      <div className="text-[11px] text-slate-500">
        需要看具体行情时，可回到 <Link to="/industry" className="text-blue-600 hover:underline">产业雷达</Link> 或 <Link to="/fund-flows" className="text-blue-600 hover:underline">资金流动性</Link>。
      </div>
    </div>
  )
}
