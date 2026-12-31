import { useEffect, useState } from 'react'
import { apiGet } from '../api/client'
import { useDataRefresh } from '../store/refresh'

type Gran = 'day' | 'week' | 'month'

const TL_META: Record<Gran, { label: string; def: number; opts: number[] }> = {
  day: { label: '按日', def: 5, opts: [5, 10, 20] },
  week: { label: '按周', def: 4, opts: [4, 8, 12] },
  month: { label: '按月', def: 3, opts: [3, 6, 12] },
}

/**
 * 全站统一“回放截止日”时间轴（与产业雷达同一套交互）：
 * 先选统计周期（由各页面自己的 1D/1W/1M… 按钮决定），再在这里选截止日（日/周/月粒度 + 期数 + 节点）。
 * 节点为各期最后交易日；回放按当前库历史重算（非冻结快照），非交易日不生成节点。
 */
export default function ReplayBar({ asOf, onChange, defaultGranularity = 'day' }: {
  asOf: string | null
  onChange: (v: string | null) => void
  defaultGranularity?: Gran
}) {
  const [granularity, setGranularity] = useState<Gran>(defaultGranularity)
  const [timelineCount, setTimelineCount] = useState<number>(TL_META[defaultGranularity].def)
  const [timeline, setTimeline] = useState<any[]>([])
  const dataVersion = useDataRefresh((s) => s.version)

  useEffect(() => {
    let alive = true
    apiGet(`/api/market/radar/timeline?granularity=${granularity}&count=${timelineCount}`)
      .then((d: any) => { if (alive) setTimeline(d.points || []) })
      .catch(() => {})
    return () => { alive = false }
  }, [granularity, timelineCount, dataVersion])

  const latestPoint = timeline.length ? timeline[timeline.length - 1] : null
  const currentIdx = timeline.findIndex((p: any) => p.date === (asOf || (latestPoint ? latestPoint.date : '')))
  const activePt = currentIdx >= 0 ? timeline[currentIdx] : latestPoint
  const rangeText = activePt?.range?.length === 2 ? `${activePt.range[0]} ~ ${activePt.range[1]}` : (activePt?.date || '')

  const changeGranularity = (g: Gran) => {
    setGranularity(g)
    setTimelineCount(TL_META[g].def)
    onChange(null)
  }
  const stepTimeline = (delta: number) => {
    if (!timeline.length) return
    const baseIdx = currentIdx >= 0 ? currentIdx : timeline.length - 1
    const ni = baseIdx + delta
    if (ni < 0 || ni >= timeline.length) return
    onChange(ni === timeline.length - 1 ? null : timeline[ni].date)
  }

  return (
    <div className="card mb-3 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-bold text-slate-700">回放截止日</span>
        <div className="seg text-xs">
          {(['day', 'week', 'month'] as const).map((g) => (
            <button key={g} className={granularity === g ? 'active' : ''} onClick={() => changeGranularity(g)}>{TL_META[g].label}</button>
          ))}
        </div>
        <label className="flex items-center gap-1 whitespace-nowrap text-[11px] text-slate-500">期数
          <select className="input w-20 py-0.5 text-xs" value={timelineCount} onChange={(e) => { setTimelineCount(Number(e.target.value)); onChange(null) }}>
            {TL_META[granularity].opts.map((n) => <option key={n} value={n}>{n} 期</option>)}
          </select>
        </label>
        <div className="flex items-center gap-1">
          <button className="btn btn-xs" disabled={currentIdx <= 0} onClick={() => stepTimeline(-1)}>◀ 前一期</button>
          <button className="btn btn-xs" disabled={!timeline.length || currentIdx >= timeline.length - 1} onClick={() => stepTimeline(1)}>后一期 ▶</button>
        </div>
        {asOf ? (
          <>
            <span className="badge whitespace-nowrap border border-blue-200 bg-blue-50 text-blue-700">回放截止日：{asOf}（统计区间 {rangeText}）</span>
            <button className="btn btn-xs" onClick={() => onChange(null)}>回到最新</button>
          </>
        ) : (
          <span className="badge whitespace-nowrap border border-emerald-200 bg-emerald-50 text-emerald-700">最新一期{activePt ? `（${activePt.date}）` : ''}</span>
        )}
        <span className="ml-auto text-[11px] text-slate-400">节点为各期最后交易日；回放按当前库历史截断重算，非冻结快照</span>
      </div>
      <div className="relative mt-2 px-1 pb-1">
        <div className="absolute left-3 right-3 top-[7px] h-[2px] bg-slate-200" />
        <div className="relative flex items-start">
          {timeline.map((pt: any, idx: number) => {
            const isLatest = idx === timeline.length - 1
            const active = asOf ? pt.date === asOf : isLatest
            return (
              <button
                key={pt.date}
                className="group relative flex flex-1 flex-col items-center"
                onClick={() => onChange(isLatest ? null : pt.date)}
                title={pt.title || `${pt.date}${pt.range?.length === 2 ? `（${pt.range[0]} ~ ${pt.range[1]}）` : ''}`}
              >
                <span className={`relative z-10 block h-4 w-4 rounded-full border-2 transition-colors ${active ? 'border-blue-600 bg-blue-600' : 'border-slate-300 bg-white group-hover:border-slate-500'}`} />
                <span className={`mt-1 text-[11px] ${active ? 'font-bold text-slate-900' : 'text-slate-500'}`}>{pt.date}</span>
                <span className="text-[10px] text-slate-400">
                  {granularity === 'day' ? '' : `第${pt.index}${granularity === 'week' ? '周' : '月'} · `}
                  {pt.range?.length === 2 ? `${pt.range[0].slice(5)}~${pt.range[1].slice(5)}` : ''}
                  {isLatest ? ' · 最新' : ''}
                </span>
              </button>
            )
          })}
          {!timeline.length && <span className="py-1 text-[11px] text-slate-400">时间轴加载中…（节点为该期最后交易日）</span>}
        </div>
      </div>
    </div>
  )
}
