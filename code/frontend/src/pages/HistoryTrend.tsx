import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { apiGet } from '../api/client'
import EChart from '../components/EChart'
import { useSettings } from '../store/settings'
import { useDataRefresh } from '../store/refresh'
import { formatValue, signClass } from '../utils/radar'

const PERIODS = ['1M', '3M', '6M', '1Y']
const PALETTE = ['#E5484D', '#3B82F6', '#F59E0B', '#8B5CF6', '#0EA5E9', '#EC4899', '#14B8A6', '#64748B']

export default function HistoryTrend() {
  const [sp, setSp] = useSearchParams()
  const idsParam = sp.get('ids') || 'gc_comex,btc'
  const period = sp.get('period') || '1Y'
  const selected = useMemo(() => idsParam.split(',').map((s) => s.trim()).filter(Boolean), [idsParam])
  const { settings } = useSettings()
  const dataVersion = useDataRefresh((s) => s.version)
  const redUp = settings.color_scheme !== 'green_up'
  const [data, setData] = useState<any>(null)
  const [options, setOptions] = useState<any[]>([])
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    apiGet('/api/products/selector').then(setOptions).catch(() => {})
  }, [])

  useEffect(() => {
    let alive = true
    setError(null)
    apiGet(`/api/market/history-trend?ids=${encodeURIComponent(selected.join(','))}&period=${period}`)
      .then((d) => alive && setData(d))
      .catch((e) => alive && setError(e?.message || '加载失败'))
    return () => {
      alive = false
    }
  }, [selected, period, settings.simulated_mode, dataVersion])

  const update = (nextIds: string[], nextPeriod = period) => {
    setSp({ ids: nextIds.join(','), period: nextPeriod })
  }

  const addId = (id: string) => {
    if (!id || selected.includes(id) || selected.length >= 8) return
    update([...selected, id])
  }
  const removeId = (id: string) => update(selected.filter((x) => x !== id))

  const chartOption = useMemo(() => {
    const items = data?.items || []
    if (!items.length) return null
    return {
      animation: false,
      tooltip: { trigger: 'axis' },
      legend: { top: 0, textStyle: { fontSize: 11 } },
      grid: { left: 56, right: 24, top: 36, bottom: 40 },
      xAxis: { type: 'time', axisLabel: { fontSize: 10 } },
      yAxis: { type: 'value', scale: true, name: '归一化（起点=100）', nameTextStyle: { fontSize: 10 }, axisLabel: { fontSize: 10 } },
      series: items.map((it: any, i: number) => ({
        name: it.name, type: 'line', showSymbol: false, smooth: true,
        lineStyle: { width: 2, color: PALETTE[i % PALETTE.length] },
        itemStyle: { color: PALETTE[i % PALETTE.length] },
        data: it.series,
      })),
    }
  }, [data])

  const nameOf = (pid: string) => {
    const p = options.find((o: any) => o.product_id === pid)
    return p ? p.product_name : pid
  }

  return (
    <div className="mx-auto max-w-[1400px] px-4 py-4">
      <div className="mb-3 flex items-center gap-3 text-xs text-slate-500">
        <Link to="/" className="hover:underline">← 返回全球市场雷达</Link>
        <span>/</span>
        <span>历史趋势</span>
      </div>

      <div className="card mb-3 p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-xl font-extrabold text-slate-900">多周期历史趋势对比</h1>
            <p className="mt-1 text-xs text-slate-500">多产品归一化净值曲线（起点=100） · 最多同时对比 8 个产品{settings.simulated_mode === 'true' ? ' · 模拟数据' : ''}</p>
          </div>
          <div className="seg">
            {PERIODS.map((p) => (
              <button key={p} className={period === p ? 'active' : ''} onClick={() => update(selected, p)}>{p}</button>
            ))}
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-2">
          {selected.map((id) => (
            <span key={id} className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs text-slate-700">
              {nameOf(id)}
              <button className="text-slate-400 hover:text-red-500" onClick={() => removeId(id)} title="移除">×</button>
            </span>
          ))}
          <select
            className="input w-56 py-1 text-xs"
            value=""
            onChange={(e) => {
              addId(e.target.value)
              e.target.value = ''
            }}
          >
            <option value="">+ 添加对比产品…</option>
            {options
              .filter((o: any) => !selected.includes(o.product_id))
              .map((o: any) => (
                <option key={o.product_id} value={o.product_id}>
                  {o.theme_name} / {o.product_name}（{o.ticker}）{o.product_tier === 'extended' ? ' [扩展]' : ''}
                </option>
              ))}
          </select>
        </div>
      </div>

      {error && <div className="card mb-3 p-4 text-sm text-red-600">加载失败：{error}</div>}

      <div className="card mb-3 p-4">
        <h2 className="mb-1 text-sm font-bold text-slate-700">归一化走势（{period}）</h2>
        <p className="mb-2 text-[11px] text-slate-400">{data?.normalization_note || '归一化：区间首日收盘价=100；未复权、未做汇率调整，仅供相对走势观察。'}</p>
        {chartOption ? <EChart option={chartOption} height={430} /> : <div className="py-16 text-center text-xs text-slate-400">{data ? '所选产品暂无可用历史数据' : '加载中…'}</div>}
      </div>

      <div className="card overflow-x-auto p-4">
        <h2 className="mb-2 text-sm font-bold text-slate-700">区间表现</h2>
        <table className="table-base w-full">
          <thead>
            <tr><th>产品</th><th>类型 / 币种</th><th>交易所 / 市场</th><th>{period} 涨跌幅</th><th>频率 / 样本</th><th>数据区间</th><th>操作</th></tr>
          </thead>
          <tbody>
            {(data?.items || []).map((it: any) => (
              <tr key={it.product_id}>
                <td><Link className="font-medium text-slate-800 hover:underline" to={`/products/${it.product_id}`}>{it.name}</Link> <span className="text-xs text-slate-400">{it.ticker}</span></td>
                <td className="text-slate-500">{[it.asset_type, it.market_type].filter(Boolean).join(' / ') || it.exchange} {it.currency ? `· ${it.currency}` : ''}</td>
                <td className="text-slate-500">{it.exchange} · {it.quote_unit || '—'}</td>
                <td className={`font-bold ${signClass(it.period_return, redUp) === 'up' ? 'text-up' : signClass(it.period_return, redUp) === 'down' ? 'text-down' : ''}`}>
                  {formatValue(it.period_return, '%')}
                </td>
                <td className="text-slate-500">{it.frequency || '日线'} · {it.sample_count ?? it.series?.length ?? 0} 个样本</td>
                <td className="text-[11px] text-slate-500">{it.first_date || '—'} ~ {it.last_date || '—'}</td>
                <td><button className="btn btn-xs" onClick={() => removeId(it.product_id)}>移除</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
