import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { apiGet } from '../api/client'
import EChart from '../components/EChart'
import ReplayBar from '../components/ReplayBar'
import { useDataRefresh } from '../store/refresh'
import { useSettings } from '../store/settings'
import { signClass } from '../utils/radar'

const PERIODS = ['1D', '1W', '1M', '3M', '6M', '1Y']
const REL_LABEL: Record<string, string> = {
  supply_chain: '产业链', input_cost: '成本传导', demand_drive: '需求驱动',
  macro_sensitivity: '宏观敏感度', common_driver: '共同驱动', statistical: '统计相关',
}

export default function InstrumentDetail() {
  const { instrumentId } = useParams()
  const [sp, setSp] = useSearchParams()
  const navigate = useNavigate()
  const period = sp.get('period') || '1W'
  const asOf = sp.get('as_of') || ''
  const setAsOf = (v: string | null) => {
    const next = new URLSearchParams(sp)
    if (v) next.set('as_of', v); else next.delete('as_of')
    setSp(next, { replace: true })
  }
  const { settings } = useSettings()
  const redUp = settings.color_scheme !== 'green_up'
  const dataVersion = useDataRefresh((s) => s.version)
  const [d, setD] = useState<any>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let alive = true
    setError(null)
    apiGet(`/api/assets/instruments/${instrumentId}?period=${period}${asOf ? `&as_of=${encodeURIComponent(asOf)}` : ''}`)
      .then((x) => alive && setD(x))
      .catch((e: any) => alive && setError(e?.message || '加载失败'))
    return () => { alive = false }
  }, [instrumentId, period, asOf, dataVersion])

  const chartOption = useMemo(() => {
    const series = d?.close_series || []
    if (!series.length) return null
    const color = redUp ? '#E5484D' : '#12A594'
    const isYield = d?.indicator_type === 'yield'
    return {
      animation: false,
      tooltip: {
        trigger: 'axis',
        valueFormatter: (v: any) => (v === null || v === undefined ? '—' : `${Number(v).toFixed(3)}${isYield ? '%' : ''}`),
      },
      grid: { left: 56, right: 24, top: 24, bottom: 40 },
      xAxis: { type: 'category', data: series.map((x: any) => x.date), axisLabel: { fontSize: 10 } },
      yAxis: {
        type: 'value', scale: true, name: isYield ? '收益率（%）' : '价格', nameTextStyle: { fontSize: 10 },
        axisLabel: { fontSize: 10, formatter: (v: number) => (isYield ? `${v.toFixed(2)}%` : Number(v).toFixed(2)) },
      },
      series: [{
        name: d?.name, type: 'line', showSymbol: false, smooth: false,
        lineStyle: { width: 2, color }, itemStyle: { color },
        areaStyle: { color, opacity: 0.08 },
        data: series.map((x: any) => x.close),
      }],
    }
  }, [d, redUp])

  if (error) {
    return (
      <div className="mx-auto max-w-[1200px] px-4 py-6">
        <div className="card p-6 text-sm text-red-600">加载失败：{error}</div>
      </div>
    )
  }
  if (!d) return <div className="mx-auto max-w-[1200px] px-4 py-6 text-sm text-slate-500">加载中…</div>

  const p = d.period_data || {}
  const rawClass = p.raw_change === null || p.raw_change === undefined ? '' : signClass(p.raw_change, redUp)

  return (
    <div className="mx-auto max-w-[1280px] px-4 py-4">
      <ReplayBar asOf={asOf || null} onChange={setAsOf} />
      <div className="mb-3 flex flex-wrap items-center gap-2 text-xs text-slate-500">
        <Link to="/liquidity" className="hover:underline">← 返回资金流动性</Link>
        <span>/</span>
        <span>{d.class_name}</span>
        {d.sub_name ? <><span>/</span><span>{d.sub_name}</span></> : null}
        <span>/</span>
        <span className="text-slate-800">{d.name}</span>
        <span className="ml-auto flex items-center gap-2">
          <div className="seg">
            {PERIODS.map((pk) => (
              <button key={pk} className={period === pk ? 'active' : ''} onClick={() => setSp({ period: pk })}>{pk}</button>
            ))}
          </div>
          <button className="btn btn-xs" onClick={() => navigate(`/network?center=instrument:${d.instrument_id}`)}>查看关联观察 →</button>
        </span>
      </div>

      {d.is_special && (
        <div className="mb-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-700">{d.special_note}</div>
      )}

      <div className="card mb-3 p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-xl font-extrabold text-slate-900">{d.name}</h1>
              <span className="text-sm text-slate-400">{d.symbol}</span>
              <span className="badge border border-slate-200 bg-slate-50 text-slate-600">{d.indicator_type_label}</span>
              <span className="badge border border-slate-200 bg-slate-50 text-slate-600">{d.region} · {d.currency} · {d.unit}</span>
            </div>
            <div className="mt-1 text-xs text-slate-500">
              分类：{d.class_name}{d.sub_name ? ` / ${d.sub_name}` : ''} · 市场：{d.market} · 频率：{d.frequency === 'daily' ? '日度' : d.frequency}
            </div>
          </div>
          <div className="text-right text-[11px] text-slate-500">
            <div>数据源：{d.source_id}（{d.source_symbol}）</div>
            <div>最新数据日：<b>{d.latest?.date || '缺失'}</b> · 样本 {d.bars_count} 个交易日</div>
            <div>数据状态：{d.data_status === 'missing' ? '缺失' : '公开延迟源'}</div>
          </div>
        </div>

        <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-4">
          <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-3">
            <div className="text-[11px] text-slate-500">标准化评分（{period} · -100~+100）</div>
            <div className="mt-1 text-2xl font-extrabold" style={{ color: (p.score ?? 0) > 0 ? (redUp ? '#E5484D' : '#12A594') : (p.score ?? 0) < 0 ? (redUp ? '#12A594' : '#E5484D') : '#64748B' }}>
              {p.score === null || p.score === undefined ? '—' : `${p.score >= 0 ? '+' : ''}${Number(p.score).toFixed(1)}`}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-500">{p.status || '数据不足'}</div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-3">
            <div className="text-[11px] text-slate-500">原始变化（{period}）</div>
            <div className={`mt-1 text-2xl font-extrabold ${rawClass === 'up' ? 'text-up' : rawClass === 'down' ? 'text-down' : 'text-slate-500'}`}>
              {p.raw_text || '—'}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-500">{d.indicator_type === 'yield' ? '单位 bp（收益率变动）' : '单位 %（价格涨跌）'}</div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-3">
            <div className="text-[11px] text-slate-500">最新值 / 历史分位</div>
            <div className="mt-1 text-2xl font-extrabold text-slate-800">{d.latest?.close ?? '—'}{d.indicator_type === 'yield' ? '%' : ''}</div>
            <div className="mt-0.5 text-[11px] text-slate-500">历史分位 {d.percentile !== null && d.percentile !== undefined ? `${d.percentile}%` : '—'}</div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-3">
            <div className="text-[11px] text-slate-500">方向语义</div>
            <div className="mt-1 text-xs font-medium leading-relaxed text-slate-700">{p.direction_text || '—'}</div>
            <div className="mt-0.5 text-[11px] text-slate-500">{d.polarity_label}</div>
          </div>
        </div>

        {p.has_raw && !p.has_data && (
          <div className="mt-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-700">
            {p.status}：已有原始变化但历史波动样本不足以计算标准化评分，评分留空，不按 0 处理。
          </div>
        )}

        <div className="mt-3 grid gap-2 md:grid-cols-2">
          <div className="rounded-lg bg-blue-50/60 p-3 text-xs leading-relaxed text-slate-600">
            <b>方向规则：</b>{d.direction_rule_label}<br />
            <b>解释规则：</b>{d.interpretation_rule}
          </div>
          <div className="rounded-lg bg-slate-50 p-3 text-xs leading-relaxed text-slate-500">
            <b>标准化评分口径：</b>原始变化相对自身近 250 期同口径波动的 Z 分数映射（tanh(Z/2)×100）；不同资产原始单位不可混算，评分仅用于跨资产比较排序，不代表预期收益。
            {d.notes ? <div className="mt-1"><b>备注：</b>{d.notes}</div> : null}
          </div>
        </div>
      </div>

      <div className="card mb-3 p-4">
        <div className="mb-2 flex items-center justify-between">
          <h2 className="text-sm font-bold text-slate-700">历史走势（{d.indicator_type === 'yield' ? '收益率 %' : '价格'}）</h2>
          <span className="text-[11px] text-slate-400">近 {d.close_series?.length || 0} 个交易日 · 原始数据未经复权/指数化</span>
        </div>
        {chartOption ? <EChart option={chartOption} height={340} /> : <div className="py-16 text-center text-xs text-slate-400">暂无历史数据</div>}
      </div>

      <div className="grid gap-3 lg:grid-cols-2">
        <div className="card overflow-x-auto p-4">
          <h2 className="mb-2 text-sm font-bold text-slate-700">各观察周期表现</h2>
          <table className="table-base w-full">
            <thead>
              <tr><th>周期</th><th>原始变化</th><th>标准化评分</th><th>状态</th><th>方向解释</th></tr>
            </thead>
            <tbody>
              {d.periods.map((x: any) => (
                <tr key={x.period} className={x.period === period ? 'bg-slate-50/80' : ''}>
                  <td className="font-semibold">{x.period}</td>
                  <td>{x.raw_text || '—'}</td>
                  <td>{x.score === null || x.score === undefined ? '—' : `${x.score >= 0 ? '+' : ''}${Number(x.score).toFixed(1)}`}</td>
                  <td className="text-slate-600">{x.status}</td>
                  <td className="text-xs text-slate-500">{x.direction_text || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="card p-4">
          <div className="mb-2 flex items-center justify-between">
            <h2 className="text-sm font-bold text-slate-700">结构性关联（人工维护）</h2>
            <Link className="text-xs text-blue-600 hover:underline" to={`/network?center=instrument:${d.instrument_id}`}>在关联观察中查看 →</Link>
          </div>
          {d.relations.length ? (
            <div className="space-y-1.5">
              {d.relations.map((r: any) => (
                <Link
                  key={r.relation_id}
                  to={r.other_type === 'theme' ? `/themes/${r.other_id}` : r.other_type === 'instrument' ? `/asset-radar/instruments/${r.other_id}` : '/liquidity'}
                  className="flex items-center justify-between rounded-md border border-slate-100 px-2.5 py-1.5 text-xs hover:bg-slate-50"
                >
                  <span className="text-slate-700">
                    <span className="badge mr-1 border border-slate-200 bg-slate-50 text-slate-600">{REL_LABEL[r.relation_type] || r.relation_type}</span>
                    {r.direction} {r.other_name}
                  </span>
                  <span className="text-right text-[11px] text-slate-500">{r.label} · 强度 {r.strength}</span>
                </Link>
              ))}
            </div>
          ) : (
            <div className="py-6 text-center text-xs text-slate-400">暂无维护的结构性关联</div>
          )}
          <div className="mt-2 text-[11px] text-slate-400">结构性关系来自人工维护的产业知识；网络页可叠加统计相关系数与样本证据（统计相关不代表因果）。</div>
        </div>
      </div>
    </div>
  )
}
