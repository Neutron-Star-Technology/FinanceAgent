import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import EChart from '../EChart'

const LEVEL_STYLE: Record<string, string> = {
  high: 'border-amber-400 bg-amber-50 text-amber-800',
  medium: 'border-blue-200 bg-blue-50 text-blue-700',
  info: 'border-slate-200 bg-slate-50 text-slate-600',
}

function ContrastBars({ items, colorUp, colorDown }: { items: any[]; colorUp: string; colorDown: string }) {
  // 仅同一尺度（单位 %，不含计数分母）才画在同一对照条上；计数/Z-score 用标签展示，避免尺度混淆
  const nums = items.filter((x) => x.num !== undefined && x.num !== null && typeof x.num === 'number'
    && x.unit === '%' && !x.denom)
  if (!nums.length) return null
  const maxAbs = Math.max(...nums.map((x) => Math.abs(Number(x.num))), 0.01)
  return (
    <div className="mt-1.5 space-y-1">
      {nums.map((ev, i) => {
        const n = Number(ev.num)
        const width = Math.min(100, (Math.abs(n) / maxAbs) * 50)
        const color = n > 0 ? colorUp : n < 0 ? colorDown : '#94A3B8'
        return (
          <div key={i} className="flex items-center gap-2 text-[11px]">
            <span className="w-28 shrink-0 truncate text-slate-600" title={ev.label}>{ev.label}</span>
            <div className="relative h-3.5 flex-1 rounded bg-slate-100">
              <div className="absolute left-1/2 top-0 h-full w-px bg-slate-300" />
              <div
                className="absolute top-0 h-full rounded"
                style={{
                  left: n >= 0 ? '50%' : `${50 - width}%`,
                  width: `${width}%`,
                  backgroundColor: color,
                  opacity: 0.85,
                }}
              />
            </div>
            <span className="w-24 shrink-0 text-right font-mono text-[10.5px] font-semibold" style={{ color }}>
              {ev.value}{ev.denom ? ` / ${ev.denom}` : ''}
            </span>
          </div>
        )
      })}
    </div>
  )
}

export default function DivergenceCenter({ data, loading, error, colorUp, colorDown, redUp, onRetry }: {
  data: any; loading?: boolean; error?: string | null; colorUp: string; colorDown: string; redUp: boolean; onRetry?: () => void
}) {
  const [levelFilter, setLevelFilter] = useState<'all' | 'high' | 'medium'>('all')
  const events = useMemo(() => {
    const list = data?.events || []
    return levelFilter === 'all' ? list : list.filter((e: any) => e.level_key === levelFilter)
  }, [data, levelFilter])

  return (
    <div className="card p-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-bold text-slate-800">异常与背离观察中心</h2>
        <span className="text-[11px] text-slate-500">每条事件展示：类型 / 涉及对象 / 触发周期 / 触发条件 / 当前数值 / 历史对照 / 数据可信度 / 详情入口；对照条显示两端各自方向与数值</span>
        <div className="ml-auto flex flex-wrap items-center gap-2 text-xs">
          <div className="seg">
            <button className={levelFilter === 'all' ? 'active' : ''} onClick={() => setLevelFilter('all')}>全部（{data?.total ?? 0}）</button>
            <button className={levelFilter === 'high' ? 'active' : ''} onClick={() => setLevelFilter('high')}>重要（{data?.counts?.high ?? 0}）</button>
            <button className={levelFilter === 'medium' ? 'active' : ''} onClick={() => setLevelFilter('medium')}>关注（{data?.counts?.medium ?? 0}）</button>
          </div>
          <button className="btn btn-xs" onClick={() => { setLevelFilter('all'); onRetry?.() }} title="仅重置本模块（等级筛选）">重置本模块</button>
        </div>
      </div>

      {error ? (
        <div className="py-8 text-center text-xs text-red-600">观察中心加载失败：{error} <button className="btn btn-xs" onClick={onRetry}>重试</button></div>
      ) : !data ? (
        <div className="py-8 text-center text-xs text-slate-400">加载异常与背离事件中…</div>
      ) : (
        <>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
            <span>等级：</span>
            {(data.levels || []).map((lv: any) => (
              <span key={lv.key} className={`badge border ${LEVEL_STYLE[lv.key] || ''}`}>{lv.label}：{lv.rule}</span>
            ))}
            {loading && <span className="text-blue-500">更新中…</span>}
          </div>
          {events.length ? (
            <div className="mt-2 grid gap-2 lg:grid-cols-2">
              {events.map((e: any) => (
                <div key={`${e.source}-${e.id}`} className="rounded-lg border border-slate-200 p-2.5 text-xs">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className={`badge border font-semibold ${LEVEL_STYLE[e.level_key] || ''}`}>{e.level}</span>
                    <span className="badge border border-slate-200 bg-slate-50 text-slate-600">{e.type}</span>
                    {e.short_term_divergence && <span className="badge border border-amber-200 bg-amber-50 text-amber-700">短期背离（1M 与 3M 反向）</span>}
                    <span className="text-[10.5px] text-slate-400">周期 {e.period} · 触发日 {e.detected_date || '—'}</span>
                  </div>
                  <div className="mt-1 text-sm font-bold text-slate-900">{e.title}</div>
                  <div className="mt-0.5 text-[11px] text-slate-600">触发条件：{e.trigger}</div>
                  <ContrastBars items={e.numeric_evidence || []} colorUp={colorUp} colorDown={colorDown} />
                  <div className="mt-1 flex flex-wrap items-center gap-1">
                    {(e.numeric_evidence || []).filter((x: any) => x.num !== undefined && x.num !== null && typeof x.num === 'number' && !(x.unit === '%' && !x.denom)).map((x: any, i: number) => (
                      <span key={i} className="rounded border border-slate-200 bg-white px-1.5 py-0.5 text-[10.5px] text-slate-700">
                        {x.label}：<b>{x.value}{x.denom ? ` / ${x.denom}` : ''}</b>
                      </span>
                    ))}
                  </div>
                  <div className="mt-1 text-[10.5px] text-slate-500">
                    {e.numeric_note || '对照条仅绘制单位为 % 的原始变化'}
                    {e.delta !== null && e.delta !== undefined && <span> · 两端 % 同尺度差值：<b>{e.delta} 个百分点</b></span>}
                  </div>
                  {e.pair_chart && (
                    e.pair_chart.available ? (
                      <div className="mt-1.5 rounded-md border border-slate-100 bg-slate-50/60 p-1">
                        <div className="px-1 text-[10px] text-slate-500">双线小图：{e.pair_chart.a_name} vs {e.pair_chart.b_name}（{e.pair_chart.note}）</div>
                        <EChart height={120} option={{
                          animation: false,
                          grid: { left: 34, right: 12, top: 12, bottom: 22 },
                          tooltip: {
                            trigger: 'axis',
                            valueFormatter: (v: any) => (v === null || v === undefined ? '—' : Number(v).toFixed(2)),
                          },
                          legend: { top: 0, textStyle: { fontSize: 9 } },
                          xAxis: { type: 'category', data: e.pair_chart.dates, axisLabel: { fontSize: 9 } },
                          yAxis: { type: 'value', scale: true, axisLabel: { fontSize: 9 } },
                          series: [
                            { name: e.pair_chart.a_name, type: 'line', showSymbol: false, data: e.pair_chart.a, lineStyle: { width: 1.8, color: colorUp }, itemStyle: { color: colorUp } },
                            { name: e.pair_chart.b_name, type: 'line', showSymbol: false, data: e.pair_chart.b, lineStyle: { width: 1.8, color: '#3B82F6' }, itemStyle: { color: '#3B82F6' } },
                          ],
                        }} />
                      </div>
                    ) : <div className="mt-1 text-[10.5px] text-slate-400">{e.pair_chart.note}</div>
                  )}
                  <div className="mt-1.5 flex flex-wrap gap-1">
                    {(e.evidence || []).filter((x: any) => x.num === undefined || x.num === null).map((ev: any, i: number) => (
                      <span key={i} className="rounded border border-slate-200 bg-white px-1.5 py-0.5 text-[10.5px] text-slate-600">{ev.label}：<b>{ev.value}</b></span>
                    ))}
                  </div>
                  <div className="mt-1 text-[10.5px] leading-relaxed text-slate-500">{e.hint}</div>
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-[10.5px]">
                    {(e.detail_links || []).map((l: any, i: number) => (
                      <Link key={i} to={l.url || '/network'} className="text-blue-600 hover:underline">{l.name} →</Link>
                    ))}
                    <span className="ml-auto text-slate-400">{e.credibility} · {e.rule_ref}</span>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="py-8 text-center text-xs text-slate-400">当前筛选/周期下无触发事件（不展示虚假事件）</div>
          )}
          <details className="mt-2 rounded-lg border border-slate-200 bg-slate-50/50 p-2 text-[11px] text-slate-600">
            <summary className="cursor-pointer font-semibold text-slate-700">查看背离规则与阈值（可复核；等级不代表事件会继续发展）</summary>
            <div className="mt-1 grid gap-1 md:grid-cols-2">
              <div>
                <div><b>触发依据：</b>{data.rules?.generated_from}</div>
                <div><b>等级规则：</b>{data.rules?.level_note}</div>
                <div><b>价格-资金流：</b>{data.rules?.price_flow_note}</div>
              </div>
              <div className="font-mono text-[10.5px] leading-relaxed">
                {Object.entries(data.rules?.thresholds || {}).map(([k, v]) => (
                  <div key={k}>{k} = {String(v)}</div>
                ))}
              </div>
            </div>
            <div className="mt-1 text-[10.5px] text-slate-500">颜色：红/绿=原始涨跌方向（跟随系统配色 {redUp ? '红涨绿跌' : '绿涨红跌'}）；等级色仅表示规则触发强度，不暗示后续走势。</div>
          </details>
        </>
      )}
    </div>
  )
}
