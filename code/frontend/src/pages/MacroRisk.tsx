import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { apiGet } from '../api/client'
import EChart from '../components/EChart'
import { useDataRefresh } from '../store/refresh'

const PERIODS = ['1W', '1M', '3M']

function Spark({ points }: { points: Array<{ date: string; value: number }> }) {
  const option = useMemo(() => {
    if (!points?.length) return null
    return {
      animation: false,
      grid: { left: 4, right: 4, top: 6, bottom: 4 },
      xAxis: { type: 'category', show: false, data: points.map((p) => p.date) },
      yAxis: { type: 'value', show: false, scale: true },
      tooltip: {
        trigger: 'axis',
        formatter: (ps: any) => {
          const p = ps?.[0]
          return p ? `${p.axisValue}<br/>${Number(p.value).toFixed(2)}` : ''
        },
      },
      series: [{
        type: 'line', showSymbol: false, smooth: false,
        lineStyle: { width: 1.6, color: '#3B82F6' }, itemStyle: { color: '#3B82F6' },
        areaStyle: { color: '#3B82F6', opacity: 0.08 },
        data: points.map((p) => p.value),
      }],
    }
  }, [points])
  if (!points?.length || !option) return <div className="flex h-[70px] items-center justify-center text-[10px] text-slate-400">无历史序列</div>
  return <EChart option={option} height={70} />
}

export default function MacroRisk() {
  const [sp, setSp] = useSearchParams()
  const region = sp.get('region') || '全部'
  const period = sp.get('period') || '1W'
  const dataVersion = useDataRefresh((s) => s.version)
  const [d, setD] = useState<any>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    let alive = true
    setLoading(true)
    setError(null)
    const q = new URLSearchParams()
    if (region !== '全部') q.set('region', region)
    q.set('period', period)
    apiGet(`/api/macro/overview?${q.toString()}`)
      .then((x) => alive && setD(x))
      .catch((e: any) => alive && setError(e?.message || '加载失败'))
      .finally(() => alive && setLoading(false))
    return () => { alive = false }
  }, [region, period, dataVersion])

  const setParam = (patch: Record<string, string>) => {
    const next: Record<string, string> = { region, period, ...patch }
    if (next.region === '全部') delete next.region
    if (next.period === '1W') delete next.period
    setSp(next)
  }

  const curveOption = useMemo(() => {
    const c = d?.yield_curve
    if (!c) return null
    const tenors = ['2Y', '5Y', '10Y', '30Y']
    const usMap = Object.fromEntries((c.us?.points || []).map((p: any) => [p.tenor, p.value]))
    const cnMap = Object.fromEntries((c.cn?.points || []).map((p: any) => [p.tenor, p.value]))
    if (!(c.us?.points || []).length && !(c.cn?.points || []).length) return null
    return {
      animation: false,
      tooltip: { trigger: 'axis', valueFormatter: (v: any) => (v === null || v === undefined ? '—' : `${Number(v).toFixed(3)}%`) },
      legend: { top: 0, textStyle: { fontSize: 11 } },
      grid: { left: 50, right: 20, top: 32, bottom: 28 },
      xAxis: { type: 'category', data: tenors, axisLabel: { fontSize: 11 } },
      yAxis: { type: 'value', scale: true, name: '收益率 %', axisLabel: { fontSize: 10 }, nameTextStyle: { fontSize: 10 } },
      series: [
        { name: '美国国债', type: 'line', symbolSize: 6, data: tenors.map((t) => usMap[t] ?? null), lineStyle: { width: 2, color: '#3B82F6' }, itemStyle: { color: '#3B82F6' } },
        { name: '中国国债', type: 'line', symbolSize: 6, data: tenors.map((t) => cnMap[t] ?? null), lineStyle: { width: 2, color: '#F59E0B' }, itemStyle: { color: '#F59E0B' } },
      ],
    }
  }, [d])

  if (error) return <div className="mx-auto max-w-[1600px] px-4 py-6"><div className="card p-6 text-sm text-red-600">加载失败：{error}</div></div>
  if (!d) return <div className="mx-auto max-w-[1600px] px-4 py-6 text-sm text-slate-500">加载中…</div>

  const rs = d.risk_summary || {}
  return (
    <div className="mx-auto max-w-[1600px] px-3 py-3">
      <div className="card mb-3 p-3">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-base font-extrabold text-slate-900">宏观与风险雷达</h1>
          <span className="badge border border-amber-200 bg-amber-50 text-amber-700">低频数据 · 标注统计期与报告日</span>
          <span className="text-[11px] text-slate-500">宏观指标绝不伪装为实时数据；缺失领域如实显示“数据源暂未接入”。</span>
          <div className="ml-auto flex flex-wrap items-center gap-2 text-xs">
            <span className="text-slate-500">地区</span>
            <div className="seg">
              <button className={region === '全部' ? 'active' : ''} onClick={() => setParam({ region: '全部' })}>全部</button>
              {(d.regions || []).map((r: string) => (
                <button key={r} className={region === r ? 'active' : ''} onClick={() => setParam({ region: r })}>{r}</button>
              ))}
            </div>
            <span className="text-slate-500" title="仅影响下方市场代理指标的观察周期；低频宏观指标按各自发布频率展示">市场代理周期</span>
            <div className="seg">
              {PERIODS.map((p) => (
                <button key={p} className={period === p ? 'active' : ''} onClick={() => setParam({ period: p })}>{p}</button>
              ))}
            </div>
          </div>
        </div>
        <div className="mt-2 text-[11px] leading-relaxed text-slate-500">{d.low_frequency_note}</div>
      </div>

      {/* 风险概览条 */}
      <div className="mb-3 grid grid-cols-2 gap-3 md:grid-cols-4">
        <div className="card p-3">
          <div className="text-[11px] text-slate-500">市场波动（VIXY 代理）</div>
          <div className="mt-1 text-xl font-extrabold text-slate-900">{rs.vixy_percentile !== null && rs.vixy_percentile !== undefined ? `${rs.vixy_percentile}% 分位` : '—'}</div>
          <div className="mt-0.5 text-xs text-slate-500">水平：{rs.vixy_level} · 区间 {rs.vixy_raw_text || '—'}</div>
          <div className="mt-1 text-[10px] text-slate-400">VIXY 为 VIX 短期期货 ETF 代理，非 VIX 现货</div>
        </div>
        <div className="card p-3">
          <div className="text-[11px] text-slate-500">美债 10Y-2Y 期限利差</div>
          <div className="mt-1 text-xl font-extrabold text-slate-900">{rs.us_10y2y_bp !== null && rs.us_10y2y_bp !== undefined ? `${rs.us_10y2y_bp >= 0 ? '+' : ''}${rs.us_10y2y_bp}bp` : '—'}</div>
          <div className="mt-0.5 text-xs text-slate-500">{rs.spread_state} · 倒挂常被视作衰退预警信号之一</div>
          <div className="mt-1 text-[10px] text-slate-400">来自东财国债收益率数据（{d.yield_curve?.us?.date || '—'}）</div>
        </div>
        <div className="card p-3">
          <div className="text-[11px] text-slate-500">信用风险代理（{period}）</div>
          <div className="mt-1 text-xl font-extrabold text-slate-900">{rs.hyg_raw_text || '—'}</div>
          <div className="mt-0.5 text-xs text-slate-500">HYG 高收益债ETF · LQD {rs.lqd_raw_text || '—'}</div>
          <div className="mt-1 text-[10px] text-slate-400">ETF 价格代理，非直接信用利差</div>
        </div>
        <div className="card p-3">
          <div className="text-[11px] text-slate-500">数据同步</div>
          <div className="mt-1 text-sm font-bold text-slate-800">{d.last_v2_sync?.status === 'ok' ? 'V2 数据同步正常' : d.last_v2_sync ? '最近同步状态：' + d.last_v2_sync.status : '尚未同步'}</div>
          <div className="mt-0.5 text-xs text-slate-500">{d.last_v2_sync?.finished_at || '—'}</div>
          <div className="mt-1 line-clamp-2 text-[10px] text-slate-400" title={d.last_v2_sync?.message || ''}>{d.last_v2_sync?.message || '可在右上角点击“刷新数据”同步资产与宏观数据'}</div>
        </div>
      </div>

      <div className="mb-3 grid gap-3 lg:grid-cols-3">
        <div className="card p-3 lg:col-span-1">
          <div className="mb-1 flex items-center justify-between">
            <h2 className="text-sm font-bold text-slate-700">国债收益率曲线</h2>
            <span className="text-[11px] text-slate-400">截至 {d.yield_curve?.us?.date || d.yield_curve?.cn?.date || '—'}</span>
          </div>
          {curveOption ? <EChart option={curveOption} height={230} /> : <div className="py-16 text-center text-xs text-slate-400">收益率曲线数据不足</div>}
          <div className="mt-1 text-[11px] text-slate-400">{d.yield_curve?.note}</div>
        </div>
        <div className="card p-3 lg:col-span-2">
          <div className="mb-2 flex items-center justify-between">
            <h2 className="text-sm font-bold text-slate-700">市场风险与信用风险代理（{period}）</h2>
            <Link to="/asset-radar" className="text-xs text-blue-600 hover:underline">查看资产雷达 →</Link>
          </div>
          <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
            {(d.market_proxies || []).map((p: any) => (
              <Link key={p.instrument_id} to={`/asset-radar/instruments/${p.instrument_id}`} className="rounded-lg border border-slate-200 p-2.5 hover:bg-slate-50">
                <div className="flex items-center justify-between gap-1">
                  <span className="truncate text-xs font-bold text-slate-800">{p.name}</span>
                  <span className="shrink-0 text-[10px] text-slate-400">{p.symbol}</span>
                </div>
                <div className="mt-1 flex items-baseline gap-2">
                  <span className="text-sm font-extrabold text-slate-900">{p.raw_text || '—'}</span>
                  <span className="text-[11px] text-slate-500">{p.status}</span>
                </div>
                <div className="mt-0.5 text-[11px] text-slate-500">{p.role}</div>
                <div className="mt-1 flex items-center justify-between text-[10px] text-slate-400">
                  <span>{p.direction_text || p.unit}</span>
                  <span>{p.last_date || '—'}</span>
                </div>
              </Link>
            ))}
          </div>
          <div className="mt-2 text-[11px] text-slate-400">{d.proxy_note}</div>
        </div>
      </div>

      <div className="mb-2 flex items-center justify-between">
        <h2 className="text-sm font-bold text-slate-700">宏观领域指标（10 大领域）</h2>
        <span className="text-[11px] text-slate-400">{region === '全部' ? '全部地区' : region} · 周期：{d.domains.reduce((s: number, x: any) => s + x.indicators.length, 0)} 个指标</span>
      </div>
      <div className="mb-3 grid gap-3 lg:grid-cols-2">
        {(d.domains || []).map((dom: any) => (
          <div key={dom.id} className="card p-3">
            <div className="mb-2 flex items-center justify-between">
              <div>
                <span className="text-sm font-bold text-slate-800">{dom.name}</span>
                <span className="ml-2 text-[11px] text-slate-400">{dom.description}</span>
              </div>
              <span className="badge border border-slate-200 bg-slate-50 text-slate-500">{dom.indicators.length} 项</span>
            </div>
            {dom.empty ? (
              <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50/60 px-3 py-4 text-center text-xs text-slate-500">
                {dom.empty_reason || '公开数据源暂未接入该领域指标（不编造、不以代理替代）'}
              </div>
            ) : (
              <div className="grid gap-2 sm:grid-cols-2">
                {dom.indicators.map((ind: any) => (
                  <div key={ind.indicator_id} className="rounded-lg border border-slate-200 p-2.5">
                    <div className="flex items-start justify-between gap-1">
                      <div className="text-xs font-bold text-slate-800">{ind.name}</div>
                      <span className="shrink-0 badge border border-slate-200 bg-slate-50 text-slate-500">{ind.region} · {ind.frequency_label}</span>
                    </div>
                    <div className="mt-1 flex items-baseline gap-2">
                      <span className="text-xl font-extrabold text-slate-900">{ind.has_data ? ind.value_text : '暂无数据'}</span>
                      <span className="text-[11px] text-slate-500">{ind.trend_text}</span>
                    </div>
                    {ind.has_data && (
                      <div className="mt-1 flex items-center gap-2 text-[11px] text-slate-500">
                        <span>上期 {ind.prev_value_text || '—'}</span>
                        {ind.change !== null && ind.change !== undefined && <span>变化 {ind.change >= 0 ? '+' : ''}{ind.change}</span>}
                        {ind.percentile !== null && ind.percentile !== undefined && <span>历史分位 {ind.percentile}%</span>}
                      </div>
                    )}
                    <div className="mt-1 border-t border-slate-100 pt-1">
                      <Spark points={ind.sparkline || []} />
                    </div>
                    <div className="mt-1 space-y-0.5 text-[10.5px] leading-relaxed text-slate-500">
                      <div>统计所属期：<b className="text-slate-700">{ind.reference_period || '—'}</b></div>
                      <div>数据源最近报告日：<b className="text-slate-700">{ind.report_date || '—'}</b></div>
                      <div>发布日期：{ind.published_at || ind.publish_date_note || '—'}</div>
                      <div>修订状态：{ind.revision_status || '—'}</div>
                      <div className="text-slate-400">类型：{ind.indicator_type_label} · 单位：{ind.unit || '—'} · 方向：{ind.polarity_label}</div>
                    </div>
                    <div className="mt-1 rounded bg-slate-50 p-1.5 text-[10.5px] leading-relaxed text-slate-500">{ind.interpretation_rule}</div>
                  </div>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>

      <div className="card p-3">
        <h2 className="mb-2 text-sm font-bold text-slate-700">宏观发布事件时间线（按报告日；发布日期未提供时如实标注）</h2>
        {d.events?.length ? (
          <div className="space-y-1">
            {d.events.map((ev: any, i: number) => (
              <div key={`${ev.indicator_id}-${ev.date}-${i}`} className="flex flex-wrap items-center gap-2 rounded-md border border-slate-100 px-2.5 py-1.5 text-xs">
                <span className="w-20 shrink-0 font-mono text-slate-500">{ev.date}</span>
                <span className="badge border border-slate-200 bg-slate-50 text-slate-600">{ev.domain_name}</span>
                <span className="font-semibold text-slate-800">{ev.indicator_name}</span>
                <span className="text-slate-600">{ev.value_text}</span>
                <span className="text-slate-500">{ev.trend_text}</span>
                <span className="text-[11px] text-slate-400">统计期：{ev.reference_period || '—'} · {ev.frequency_label} · {ev.publish_date_note || `发布：${ev.published_at}`} · {ev.revision_status}</span>
              </div>
            ))}
          </div>
        ) : (
          <div className="py-4 text-center text-xs text-slate-400">暂无可展示的宏观发布事件</div>
        )}
      </div>
    </div>
  )
}
