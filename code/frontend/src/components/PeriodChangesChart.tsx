import { useEffect, useMemo, useState } from 'react'
import { apiGet } from '../api/client'
import EChart from './EChart'
import { useSettings } from '../store/settings'
import { useDataRefresh } from '../store/refresh'

type Gran = 'day' | 'week' | 'month'

const G_LABEL: Record<Gran, string> = { day: '按日', week: '按周', month: '按月' }
const COUNT_DEFAULT: Record<Gran, number> = { day: 5, week: 4, month: 3 }
const COUNT_OPTIONS: Record<Gran, number[]> = { day: [5, 10, 20], week: [4, 8, 12], month: [3, 6, 12] }

export default function PeriodChangesChart({
  level,
  id,
  period,
  metric = 'return_rate',
}: {
  level: 'theme' | 'product'
  id: string
  period: string
  metric?: string
}) {
  const { settings } = useSettings()
  const dataVersion = useDataRefresh((s) => s.version)
  const redUp = settings.color_scheme !== 'green_up'
  const colorUp = redUp ? '#E5484D' : '#12A594'
  const colorDown = redUp ? '#12A594' : '#E5484D'
  const [granularity, setGranularity] = useState<Gran>('day')
  const [count, setCount] = useState<number>(COUNT_DEFAULT.day)
  const [data, setData] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)

  useEffect(() => {
    if (!id) return
    let alive = true
    setErr(null)
    apiGet(
      `/api/market/period-changes?level=${level}&id=${encodeURIComponent(id)}&period=${encodeURIComponent(period)}&metric=${encodeURIComponent(metric)}&granularity=${granularity}&count=${count}`,
    )
      .then((d) => alive && setData(d))
      .catch((e) => alive && setErr(e?.message || '加载失败'))
    return () => {
      alive = false
    }
  }, [level, id, period, metric, granularity, count, settings.simulated_mode, dataVersion])

  const option = useMemo(() => {
    const pts: any[] = data?.points || []
    if (!pts.length) return null
    return {
      animation: false,
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        formatter: (params: any) => {
          const p = Array.isArray(params) ? params[0] : params
          const pt = pts[p?.dataIndex ?? 0]
          if (!pt) return ''
          const v = pt.value === null || pt.value === undefined ? '—' : `${Number(pt.value).toFixed(2)}%`
          return `${pt.title || pt.label}<br/>${period} 涨跌幅快照：<b>${v}</b>`
        },
      },
      grid: { left: 50, right: 16, top: 24, bottom: count > 8 ? 42 : 28 },
      xAxis: {
        type: 'category',
        data: pts.map((p) => p.label),
        axisLabel: { fontSize: 10, interval: 0, rotate: count > 8 ? 30 : 0 },
      },
      yAxis: { type: 'value', axisLabel: { fontSize: 10, formatter: '{value}%' }, splitLine: { lineStyle: { color: '#EEF2F7' } } },
      series: [
        {
          name: `${period} 涨跌幅`,
          type: 'bar',
          barMaxWidth: 26,
          data: pts.map((p) => ({
            value: p.value === null || p.value === undefined ? null : Number(p.value),
            itemStyle: {
              color: (p.value || 0) >= 0 ? colorUp : colorDown,
              borderRadius: 2,
            },
          })),
        },
      ],
    }
  }, [data, colorUp, colorDown, period, count])

  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div className="text-sm font-bold text-slate-700">
          近期各期变化
          <span className="ml-1.5 text-xs font-normal text-slate-400">
            回看粒度：{G_LABEL[granularity]} · 截至各期最后交易日的 {period}（统计周期）涨跌幅快照（点/悬停看明细）
          </span>
        </div>
        <div className="flex items-center gap-2">
          <div className="seg">
            {(['day', 'week', 'month'] as Gran[]).map((g) => (
              <button
                key={g}
                className={granularity === g ? 'active' : ''}
                onClick={() => {
                  setGranularity(g)
                  setCount(COUNT_DEFAULT[g])
                }}
              >
                {G_LABEL[g]}
              </button>
            ))}
          </div>
          <select
            className="input w-20 py-1 text-xs"
            value={count}
            onChange={(e) => setCount(Number(e.target.value))}
          >
            {COUNT_OPTIONS[granularity].map((n) => (
              <option key={n} value={n}>
                {n} 期
              </option>
            ))}
          </select>
        </div>
      </div>
      {err ? (
        <div className="py-6 text-center text-xs text-red-500">{err}</div>
      ) : option ? (
        <EChart option={option} height={180} />
      ) : (
        <div className="py-8 text-center text-xs text-slate-400">加载中…</div>
      )}
    </div>
  )
}
