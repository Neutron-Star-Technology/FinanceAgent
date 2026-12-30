import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import EChart from '../EChart'

const ORDER = ['cn_gdp', 'cn_cpi', 'cn_ppi', 'cn_pmi_mfg', 'cn_pmi_nmfg', 'cn_m1', 'cn_m2', 'cn_m2_m1_gap', 'us_10y2y']

export default function MacroMatrix({ data, loading, error, onRetry }: {
  data: any; loading?: boolean; error?: string | null; onRetry?: () => void
}) {
  const [q, setQ] = useState('')
  const indicators = useMemo(() => {
    const all: any[] = []
    ;(data?.domains || []).forEach((d: any) => d.indicators.forEach((i: any) => all.push({ ...i, domain_name: d.name })))
    const rank = (id: string) => (ORDER.indexOf(id) >= 0 ? ORDER.indexOf(id) : 99)
    all.sort((a, b) => rank(a.indicator_id) - rank(b.indicator_id) || a.indicator_id.localeCompare(b.indicator_id))
    if (!q.trim()) return all
    const s = q.trim().toLowerCase()
    return all.filter((i) => i.name.toLowerCase().includes(s) || i.indicator_id.includes(s) || (i.domain_name || '').toLowerCase().includes(s))
  }, [data, q])

  return (
    <div className="card p-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-bold text-slate-800">宏观经济与流动性（小 multiples 趋势矩阵）</h2>
        <span className="badge border border-amber-200 bg-amber-50 text-amber-700">低频数据 · 横轴按统计期</span>
        <span className="text-[11px] text-slate-500">每个小图展示指标值、统计所属期、最近报告日、频率、单位、较上期变化、数据源与修订状态；PMI 标 50 荣枯线；利差单位 bp；同比/环比/累计同比不混用</span>
        <div className="ml-auto flex items-center gap-2 text-xs">
          <input className="input w-36 py-0.5 text-xs" placeholder="筛选指标…" value={q} onChange={(e) => setQ(e.target.value)} />
          <button className="btn btn-xs" onClick={() => { setQ(''); onRetry?.() }} title="仅重置本模块（指标搜索）">重置本模块</button>
        </div>
      </div>

      {error ? (
        <div className="py-8 text-center text-xs text-red-600">宏观矩阵加载失败：{error} <button className="btn btn-xs" onClick={onRetry}>重试</button></div>
      ) : !data ? (
        <div className="py-8 text-center text-xs text-slate-400">加载宏观指标矩阵中…</div>
      ) : (
        <>
          {loading && <div className="mt-1 text-[11px] text-blue-500">更新中…</div>}
          <div className="mt-2 grid gap-2 md:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
            {indicators.map((ind: any) => {
              const hist = ind.history || []
              const refValue = ind.indicator_type === 'diffusion' ? 50 : (ind.indicator_type === 'spread' || ind.indicator_type === 'macro_spread' ? 0 : null)
              const refLabel = ind.indicator_type === 'diffusion' ? '荣枯线 50' : (ind.indicator_type === 'spread' ? '零轴 0bp' : '零轴 0')
              const option = hist.length ? {
                animation: false,
                grid: { left: 36, right: 8, top: 14, bottom: 20 },
                tooltip: {
                  trigger: 'axis',
                  formatter: (ps: any) => {
                    const p = ps?.[0]
                    if (!p) return ''
                    const h = hist[p.dataIndex]
                    return `${h.reference_period || h.date}<br/>值：<b>${Number(p.value).toFixed(2)}${ind.unit === '%' ? '%' : ind.unit === 'bp' ? 'bp' : ''}</b><br/>报告日：${h.date}`
                  },
                },
                xAxis: {
                  type: 'category', data: hist.map((h: any) => h.reference_period || h.date),
                  axisLabel: { fontSize: 8, interval: Math.max(0, Math.floor(hist.length / 4)) },
                },
                yAxis: { type: 'value', scale: true, axisLabel: { fontSize: 8 } },
                series: [{
                  type: 'line', showSymbol: false, step: ind.indicator_type === 'diffusion' ? 'middle' : false,
                  data: hist.map((h: any) => h.value),
                  lineStyle: { width: 1.6, color: '#2563EB' }, itemStyle: { color: '#2563EB' },
                  areaStyle: { color: '#2563EB', opacity: 0.07 },
                  markLine: refValue !== null ? {
                    silent: true, symbol: 'none',
                    lineStyle: { color: '#D97706', type: 'dashed', width: 1 },
                    label: { formatter: refLabel, fontSize: 8, color: '#B45309' },
                    data: [{ yAxis: refValue }],
                  } : undefined,
                }],
              } : null
              return (
                <div key={ind.indicator_id} className="rounded-lg border border-slate-200 p-2.5">
                  <div className="flex items-start justify-between gap-1">
                    <div>
                      <Link to="/macro" className="text-xs font-bold text-slate-800 hover:text-blue-700 hover:underline">{ind.name}</Link>
                      <div className="text-[10px] text-slate-400">{ind.domain_name} · {ind.region} · {ind.frequency_label}</div>
                    </div>
                    <span className="shrink-0 rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[9.5px] text-slate-500">{ind.indicator_type_label} · {ind.unit || '无单位'}</span>
                  </div>
                  <div className="mt-1 flex items-baseline gap-2">
                    <span className="text-xl font-extrabold text-slate-900">{ind.has_data ? ind.value_text : '暂无数据'}</span>
                    <span className="text-[11px] text-slate-500">{ind.trend_text}</span>
                  </div>
                  <div className="mt-0.5 flex flex-wrap items-center gap-x-2 text-[10px] text-slate-500">
                    <span>上期 {ind.prev_value_text || '—'}</span>
                    {ind.change !== null && ind.change !== undefined && <span>较上期 {ind.change >= 0 ? '+' : ''}{ind.change}</span>}
                    {ind.percentile !== null && ind.percentile !== undefined && <span>历史分位 {ind.percentile}%</span>}
                  </div>
                  <div className="mt-1 border-t border-slate-100 pt-1">
                    {option ? <EChart option={option} height={112} /> : (
                      <div className="flex h-[112px] items-center justify-center rounded bg-slate-50 text-[10.5px] text-slate-400">暂无历史序列（不绘制虚假曲线）</div>
                    )}
                  </div>
                  <div className="mt-1 space-y-0.5 text-[10px] leading-relaxed text-slate-500">
                    <div className="flex flex-wrap gap-x-2">
                      <span>统计所属期：<b className="text-slate-700">{ind.reference_period || '—'}</b></span>
                      <span>最近报告日：<b className="text-slate-700">{ind.report_date || '—'}</b></span>
                    </div>
                    <div>发布日期：{ind.published_at || ind.publish_date_note || '—'} · 修订：{ind.revision_status || '—'}</div>
                    <div>数据源：{ind.source_id}（{ind.source_symbol}） · 样本 {ind.observations_count} 期</div>
                  </div>
                </div>
              )
            })}
            {!indicators.length && <div className="col-span-full py-6 text-center text-xs text-slate-400">无匹配指标</div>}
          </div>
          <div className="mt-2 text-[10.5px] leading-relaxed text-slate-500">
            {data?.low_frequency_note} 说明：本小图矩阵不包含政策利率/央行资产负债表等未接入数据源；未接入领域见“宏观与风险”页（如实显示待接入，不以代理填充）。
          </div>
        </>
      )}
    </div>
  )
}
