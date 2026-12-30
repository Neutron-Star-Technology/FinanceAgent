import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import EChart from '../EChart'
import { scoreTint } from './AssetTreemap'

function retColor(v: number | null | undefined, colorUp: string, colorDown: string): string {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '#E2E8F0'
  const n = Number(v)
  const base = n >= 0 ? colorUp : colorDown
  const h = base.replace('#', '')
  const rgb = [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)]
  const strength = Math.min(1, Math.abs(n) / 8)
  const f = 0.15 + 0.75 * strength
  const mix = rgb.map((c) => Math.round(255 + (c - 255) * f))
  return `rgb(${mix[0]},${mix[1]},${mix[2]})`
}

const REGION_SHAPES: Array<{ key: string; label: string; shapes: string[]; labelXY: [number, number] }> = [
  { key: '加拿大', label: '加拿大', shapes: ['M 118 62 L 252 54 L 268 86 L 236 98 L 150 96 L 112 82 Z'], labelXY: [185, 78] },
  { key: '美国', label: '美国', shapes: ['M 132 104 L 238 98 L 252 132 L 224 162 L 170 160 L 136 136 Z'], labelXY: [190, 132] },
  { key: '新兴市场', label: '新兴市场', shapes: ['M 262 226 L 318 236 L 332 306 L 292 352 L 254 298 Z', 'M 432 196 L 500 206 L 520 292 L 472 336 L 432 276 Z', 'M 676 216 L 728 232 L 722 264 L 686 256 Z'], labelXY: [466, 264] },
  { key: '欧洲', label: '欧洲（英/德/法）', shapes: ['M 388 78 L 458 72 L 472 112 L 436 128 L 398 126 L 378 102 Z'], labelXY: [424, 100] },
  { key: '中国', label: '中国内地', shapes: ['M 596 118 L 664 112 L 690 158 L 640 180 L 604 160 Z'], labelXY: [638, 145] },
  { key: '印度', label: '印度', shapes: ['M 556 146 L 598 148 L 594 198 L 568 208 L 552 176 Z'], labelXY: [576, 176] },
  { key: '日本', label: '日本', shapes: ['M 716 128 L 742 116 L 750 144 L 730 162 L 712 148 Z'], labelXY: [732, 142] },
  { key: '韩国', label: '韩国', shapes: ['M 700 150 L 712 146 L 714 164 L 702 166 Z'], labelXY: [708, 170] },
  { key: '台湾', label: '台湾', shapes: ['M 678 178 L 688 176 L 688 196 L 678 198 Z'], labelXY: [682, 208] },
  { key: '香港', label: '香港', shapes: ['M 650 178 L 660 178 L 660 188 L 650 188 Z'], labelXY: [652, 198] },
  { key: '澳大利亚', label: '澳大利亚', shapes: ['M 708 298 L 772 296 L 782 338 L 738 354 L 702 328 Z'], labelXY: [742, 326] },
]

export default function RegionMap({ data, loading, error, redUp, colorUp, colorDown, onRetry }: {
  data: any; loading?: boolean; error?: string | null; redUp: boolean; colorUp: string; colorDown: string; onRetry?: () => void
}) {
  const [metricMode, setMetricMode] = useState<'raw' | 'standardized'>('raw')
  const [selectedRegion, setSelectedRegion] = useState<string | null>(null)
  const regions = data?.regions || []
  const byName = useMemo(() => Object.fromEntries(regions.map((r: any) => [r.region, r])), [regions])
  const valid = useMemo(() => regions.filter((r: any) => r.value !== null), [regions])
  const selected = selectedRegion ? byName[selectedRegion] : null

  const valueText = (r: any) => {
    if (!r?.has_data) return '待接入'
    return metricMode === 'raw' ? r.value_text : `评分 ${r.standardized >= 0 ? '+' : ''}${r.standardized}`
  }

  const barOption = useMemo(() => {
    if (!valid.length) return null
    const sorted = [...valid].sort((a: any, b: any) => (metricMode === 'raw' ? a.value - b.value : a.standardized - b.standardized))
    return {
      animation: false,
      tooltip: {
        trigger: 'axis', axisPointer: { type: 'shadow' },
        formatter: (ps: any) => {
          const r = ps?.[0]?.data?.raw
          if (!r) return ''
          return `<b>${r.region}</b><br/>区间涨跌均值：${r.value_text}（${r.total_count} 只 ETF）<br/>标准化评分均值：${r.standardized_text}<br/>上涨广度：${r.up_count}/${r.total_count}<br/>数据至 ${r.data_date || '—'} · 未做汇率调整（代理）`
        },
      },
      grid: { left: 52, right: 44, top: 10, bottom: 24 },
      xAxis: {
        type: 'value', name: metricMode === 'raw' ? '%' : '评分', nameTextStyle: { fontSize: 10 },
        axisLabel: { fontSize: 10 },
      },
      yAxis: {
        type: 'category', data: sorted.map((r: any) => r.region),
        axisLabel: { fontSize: 10, color: (v: string) => (byName[v]?.is_focus ? '#1D4ED8' : '#475569'), fontWeight: (v: any) => (byName[v]?.is_focus ? 700 : 400) } as any,
      },
      series: [{
        type: 'bar', barMaxWidth: 16,
        data: sorted.map((r: any) => ({
          value: metricMode === 'raw' ? r.value : r.standardized, raw: r,
          itemStyle: {
            color: metricMode === 'raw' ? retColor(r.value, colorUp, colorDown) : scoreTint(r.standardized, redUp),
            borderRadius: 3,
            borderColor: r.is_focus ? '#1D4ED8' : 'transparent', borderWidth: r.is_focus ? 2 : 0,
          },
        })),
        label: {
          show: true, position: 'right', fontSize: 10, color: '#475569',
          formatter: (p: any) => (metricMode === 'raw' ? p.data.raw.value_text : p.data.raw.standardized_text),
        },
      }],
    }
  }, [valid, metricMode, colorUp, colorDown, redUp, byName])

  return (
    <div className="card p-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-bold text-slate-800">全球股票区域分化地图</h2>
        <span className="badge border border-orange-200 bg-orange-50 text-orange-700">区域市场价格表现代理</span>
        <span className="text-[11px] text-slate-500">代表 ETF 区间涨跌（美元计价，未做汇率调整；交易时段/跟踪误差存在差异）· 示意地图</span>
        <div className="ml-auto flex flex-wrap items-center gap-2 text-xs">
          <div className="seg">
            <button className={metricMode === 'raw' ? 'active' : ''} onClick={() => setMetricMode('raw')}>原始涨跌幅</button>
            <button className={metricMode === 'standardized' ? 'active' : ''} onClick={() => setMetricMode('standardized')}>标准化表现</button>
          </div>
          <button className="btn btn-xs" onClick={() => { setMetricMode('raw'); setSelectedRegion(null) }} title="仅重置本模块（指标切换与选中地区）">重置本模块</button>
        </div>
      </div>

      <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
        {data?.strongest && <span className="rounded border border-red-200 bg-red-50 px-2 py-0.5 text-red-700">最强：{data.strongest.region} <b>{data.strongest.value_text}</b></span>}
        {data?.weakest && <span className="rounded border border-teal-200 bg-teal-50 px-2 py-0.5 text-teal-700">最弱：{data.weakest.region} <b>{data.weakest.value_text}</b></span>}
        {data?.spread !== null && data?.spread !== undefined && <span className="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 text-slate-700">最强-最弱差值：<b>{data.spread} 个百分点</b></span>}
        {data?.focus_region && <span className="rounded border border-violet-300 bg-violet-50 px-2 py-0.5 font-semibold text-violet-700">顶部筛选聚焦地区：{data.focus_region}</span>}
        <span className="inline-flex items-center gap-1">
          <span>图例：价格表现代理</span>
          <span className="inline-block h-2.5 w-8 rounded" style={{ background: `linear-gradient(90deg, ${colorDown} 0%, #F1F5F9 50%, ${colorUp} 100%)` }} />
          <span>{redUp ? '绿=跌' : '红=跌'} · {redUp ? '红=涨' : '绿=涨'}</span>
          <span>仅展示当前有有效样本的区域</span>
        </span>
        {loading && <span className="text-blue-500">更新中…</span>}
      </div>

      {error ? (
        <div className="flex h-[320px] flex-col items-center justify-center gap-2 text-xs text-red-600">
          <div>区域地图加载失败：{error}</div>
          <button className="btn btn-xs" onClick={onRetry}>重试</button>
        </div>
      ) : (
        <div className="mt-2 grid gap-3 lg:grid-cols-5">
          <div className="lg:col-span-3">
            <div className="relative rounded-xl border border-slate-200 bg-slate-50 p-1">
              <svg viewBox="0 0 820 400" className="h-auto w-full" role="img" aria-label="全球股票区域表现示意地图">
                <rect x="0" y="0" width="820" height="400" fill="#F8FAFC" rx="10" />
                {/* 背景大陆示意轮廓 */}
                <g fill="#EEF2F7" stroke="#E2E8F0" strokeWidth="1">
                  <path d="M 96 58 L 280 48 L 300 120 L 250 182 L 180 186 L 100 130 Z" />
                  <path d="M 244 222 L 340 230 L 350 320 L 294 370 L 244 304 Z" />
                  <path d="M 366 64 L 486 62 L 500 158 L 450 210 L 380 176 Z" />
                  <path d="M 420 190 L 520 200 L 540 306 L 470 358 L 420 282 Z" />
                  <path d="M 544 104 L 764 94 L 780 190 L 720 272 L 620 250 L 552 190 Z" />
                  <path d="M 690 290 L 790 288 L 796 348 L 730 366 L 688 328 Z" />
                </g>
                {REGION_SHAPES.filter((rs) => byName[rs.key]?.has_data).map((rs) => {
                  const r = byName[rs.key]
                  const fill = metricMode === 'raw' ? retColor(r.value, colorUp, colorDown) : scoreTint(r.standardized, redUp)
                  const isSel = selectedRegion === rs.key
                  return (
                    <g key={rs.key} className="cursor-pointer" onClick={() => setSelectedRegion(rs.key)}>
                      {rs.shapes.map((d, i) => (
                        <path
                          key={i} d={d} fill={fill}
                          stroke={isSel ? '#1D4ED8' : r?.is_focus ? '#7C3AED' : '#fff'}
                          strokeWidth={isSel || r?.is_focus ? 2.5 : 1.2}
                          opacity={r && !r.has_data ? 0.75 : 0.95}
                        />
                      ))}
                      <text x={rs.labelXY[0]} y={rs.labelXY[1]} textAnchor="middle" fontSize="9.5" fontWeight={700} fill="#0F172A" pointerEvents="none">
                        {rs.label}
                      </text>
                      <text x={rs.labelXY[0]} y={rs.labelXY[1] + 12} textAnchor="middle" fontSize="9" fill="#334155" pointerEvents="none">
                        {r ? valueText(r) : '—'}
                      </text>
                    </g>
                  )
                })}
                <text x="16" y="386" fontSize="9" fill="#94A3B8">示意地图（非精确地理边界）；绿色/红色仅表示区域 ETF 价格表现代理，不代表资金流或经济景气。</text>
              </svg>
              {selected && (
                <div className="absolute right-2 top-2 w-64 rounded-lg border border-slate-200 bg-white/95 p-2 text-[11px] shadow-sm">
                  <div className="flex items-center justify-between">
                    <b className="text-slate-800">{selected.region}</b>
                    <button className="text-slate-400 hover:text-slate-700" onClick={() => setSelectedRegion(null)}>×</button>
                  </div>
                  <div className="mt-1 text-slate-600">区间涨跌均值：<b>{selected.value_text}</b> · 标准化：{selected.standardized_text}</div>
                  <div className="text-slate-600">代表产品 {selected.total_count} 只 · 上涨 {selected.up_count} · 币种 {selected.currencies.join('/') || '—'} · 汇率调整：否</div>
                  <div className="mt-1 max-h-24 space-y-0.5 overflow-y-auto">
                    {(selected.members || []).map((m: any) => (
                      <Link key={m.instrument_id} to={m.detail_url} className="flex items-center justify-between rounded px-1 py-0.5 hover:bg-slate-50">
                        <span className="truncate text-slate-700">{m.name} <span className="text-slate-400">{m.symbol}</span></span>
                        <span className="ml-1 shrink-0 font-semibold" style={{ color: (m.raw_change ?? 0) >= 0 ? colorUp : colorDown }}>{m.raw_text || '—'}</span>
                      </Link>
                    ))}
                  </div>
                  <div className="mt-1 text-[10px] text-slate-400">数据至 {selected.data_date || '—'} · {selected.proxy_description}</div>
                  <Link to={`/dashboard?class=A01&region=${encodeURIComponent(selected.region)}`} className="mt-1 inline-block text-blue-600 hover:underline">打开该地区资产列表 →</Link>
                </div>
              )}
            </div>
          </div>
          <div className="lg:col-span-2">
            {barOption ? (
              <EChart option={barOption} height={360} onClick={(p: any) => p?.data?.raw && setSelectedRegion(p.data.raw.region)} />
            ) : (
              <div className="flex h-[320px] items-center justify-center text-xs text-slate-400">{loading ? '加载区域数据中…' : '暂无区域有效数据'}</div>
            )}
          </div>
        </div>
      )}
      <div className="mt-2 grid gap-1 text-[10.5px] leading-relaxed text-slate-500 md:grid-cols-2">
        <div>口径：区域使用已配置代表性 ETF（美国 SPY/QQQ/IWM、欧洲 EWG/EWU/EWQ、中国 510300/159915、香港 EWH、日本 EWJ、印度 INDA、韩国 EWY、台湾 EWT、新兴市场 EEM、全球 ACWI）；每区域先等权平均。</div>
        <div>{data?.proxy_note}{data?.missing_note ? ` ${data.missing_note}` : ''}</div>
      </div>
    </div>
  )
}
