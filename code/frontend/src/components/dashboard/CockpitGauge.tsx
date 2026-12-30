import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'

const ORDER = ['equity', 'fx', 'commodities', 'vol_credit', 'liquidity', 'rates']
const ANGLES: Record<string, number> = {
  equity: -90, fx: -30, commodities: 30, vol_credit: 90, liquidity: 150, rates: 210,
}
const STATUS_LABEL: Record<string, string> = {
  available: '正常', delayed: '公开延迟', stale: '过期', partial: '部分样本', unavailable: '不可用',
  pending: '待接入', error: '失败',
}
const TONE_TEXT: Record<string, string> = {
  up: '▲ 上涨/改善', down: '▼ 下跌/走弱', flat: '● 窄幅/不足', warn: '◆ 需核查', neutral: '● 中性', mixed: '◆ 分化',
}

export default function CockpitGauge({ dims, period, colorUp, colorDown }: {
  dims: any[]; period: string; colorUp: string; colorDown: string
}) {
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [hoverId, setHoverId] = useState<string | null>(null)
  const byId = useMemo(() => Object.fromEntries((dims || []).map((d: any) => [d.id, d])), [dims])
  const ordered = useMemo(() => ORDER.map((id) => byId[id]).filter(Boolean), [byId])
  const selected = selectedId ? byId[selectedId] : null
  const hoverDim = hoverId ? byId[hoverId] : null

  const tone = (key: string) => {
    if (key === 'up') return { border: colorUp, bg: `${colorUp}14`, text: colorUp }
    if (key === 'down') return { border: colorDown, bg: `${colorDown}14`, text: colorDown }
    if (key === 'warn') return { border: '#D97706', bg: '#FFFBEB', text: '#B45309' }
    if (key === 'neutral') return { border: '#93C5FD', bg: '#EFF6FF', text: '#1D4ED8' }
    if (key === 'mixed') return { border: '#C4B5FD', bg: '#F5F3FF', text: '#6D28D9' }
    return { border: '#CBD5E1', bg: '#F8FAFC', text: '#475569' }
  }

  const renderCard = (d: any) => {
    const t = tone(d.color_key)
    return (
      <button
        key={d.id}
        type="button"
        onClick={() => setSelectedId(d.id)}
        onMouseEnter={() => setHoverId(d.id)}
        onMouseLeave={() => setHoverId(null)}
        onFocus={() => setHoverId(d.id)}
        onBlur={() => setHoverId(null)}
        className="w-full rounded-xl border-2 bg-white p-2.5 text-left shadow-sm transition-shadow hover:shadow-md focus:outline-none focus:ring-2 focus:ring-slate-400"
        style={{ borderColor: t.border }}
        title={`${d.name}｜${d.state}｜${d.key_indicator}｜周期 ${period}｜来源 ${d.source}`}
      >
        <div className="flex items-center justify-between gap-1">
          <span className="text-sm font-extrabold text-slate-900">{d.name}</span>
          <span className="rounded px-1.5 py-0.5 text-[10px] font-semibold" style={{ backgroundColor: t.bg, color: t.text }}>
            {TONE_TEXT[d.color_key] || d.color_key}
          </span>
        </div>
        <div className="mt-1 text-xs font-bold leading-snug" style={{ color: t.text }}>{d.state}</div>
        <div className="mt-0.5 truncate text-[11px] text-slate-600" title={d.key_indicator}>{d.key_indicator}</div>
        <div className="mt-1.5 flex flex-wrap items-center gap-1 text-[10px]">
          <span className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-600">{d.period}</span>
          {d.isProxy && <span className="rounded border border-orange-200 bg-orange-50 px-1.5 py-0.5 text-orange-600">代理指标</span>}
          {d.status === 'pending' && <span className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-500">待接入</span>}
          {d.status === 'unavailable' && <span className="rounded bg-amber-50 px-1.5 py-0.5 text-amber-700">数据不足</span>}
          <span className="rounded bg-slate-50 px-1.5 py-0.5 text-slate-500">{STATUS_LABEL[d.status] || d.status}</span>
        </div>
      </button>
    )
  }

  return (
    <div>
      {/* 桌面环形布局 */}
      <div className="relative mx-auto hidden h-[590px] w-full max-w-[1180px] xl:block">
        <svg className="absolute inset-0 h-full w-full" viewBox="0 0 1180 590" aria-hidden="true">
          <ellipse cx="590" cy="295" rx="380" ry="225" fill="none" stroke="#E2E8F0" strokeDasharray="4 6" />
          {ordered.map((d: any) => {
            const a = (ANGLES[d.id] * Math.PI) / 180
            const x = 50 + 40 * Math.cos(a)
            const y = 50 + 38 * Math.sin(a)
            return (
              <line
                key={`ln-${d.id}`}
                x1="590" y1="295" x2={(x / 100) * 1180} y2={(y / 100) * 590}
                stroke={selectedId === d.id ? '#3B82F6' : '#CBD5E1'} strokeWidth={selectedId === d.id ? 2 : 1}
                strokeDasharray={selectedId === d.id ? undefined : '3 4'}
              />
            )
          })}
          <circle cx="590" cy="295" r="118" fill="#fff" stroke="#0F172A" strokeWidth="2.5" />
        </svg>
        <div className="absolute left-1/2 top-1/2 z-10 w-56 -translate-x-1/2 -translate-y-1/2 text-center">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">六维市场状态</div>
          <div className="mt-1 text-base font-extrabold leading-tight text-slate-900">按语义方向评估</div>
          <div className="mt-1 text-[10.5px] leading-relaxed text-slate-500">红/绿仅用于价格表现<br />利率、流动性、波动率等用中性/警示色</div>
          <div className="mt-1 text-[10px] text-slate-400">周期 {period} · 点击卡片刻度查看口径</div>
        </div>
        {ordered.map((d: any) => {
          const a = (ANGLES[d.id] * Math.PI) / 180
          const x = 50 + 40 * Math.cos(a)
          const y = 50 + 38 * Math.sin(a)
          return (
            <div key={d.id} className="absolute z-10 w-[248px]" style={{ left: `${x}%`, top: `${y}%`, transform: 'translate(-50%, -50%)' }}>
              {renderCard(d)}
            </div>
          )
        })}
        {hoverDim && (
          <div className="pointer-events-none absolute bottom-1 left-1/2 z-30 w-[560px] -translate-x-1/2 rounded-lg border border-slate-200 bg-white/95 p-2 text-[11px] text-slate-600 shadow-lg">
            <b className="text-slate-800">{hoverDim.name}</b> · {hoverDim.state} · 指标：{hoverDim.key_indicator} · 周期：{hoverDim.period}
            {hoverDim.observationDate ? ` · 观测/统计期：${hoverDim.observationDate}` : ''} · 来源：{hoverDim.source}
            {hoverDim.isProxy ? ` · 代理：${hoverDim.proxyDescription || '是'}` : ''}
            <div className="mt-0.5 text-slate-500">{hoverDim.caveat}</div>
          </div>
        )}
      </div>

      {/* 中小屏网格 */}
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:hidden">
        {ordered.map((d: any) => renderCard(d))}
      </div>

      {/* 选中维度解释面板 */}
      <div className="mt-3">
        {selected ? (
          <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-sm font-extrabold text-slate-900">{selected.name}</span>
              <span className="badge border border-slate-200 bg-white text-slate-700">{selected.state}</span>
              <span className="badge border border-slate-200 bg-white text-slate-600">周期 {selected.period}</span>
              {selected.isProxy && <span className="badge border border-orange-200 bg-orange-50 text-orange-600">代理指标</span>}
              <span className="badge border border-slate-200 bg-white text-slate-600">{STATUS_LABEL[selected.status] || selected.status}</span>
              <button className="ml-auto text-[11px] text-slate-400 hover:text-slate-700" onClick={() => setSelectedId(null)}>收起解释</button>
            </div>
            <div className="mt-2 grid gap-2 md:grid-cols-2">
              <div className="space-y-1 rounded-lg border border-slate-200 bg-white p-2.5">
                {selected.metrics?.map((m: any, i: number) => (
                  <div key={i} className="flex items-center justify-between gap-2">
                    <span className="text-slate-500">{m.label}</span>
                    <span className="font-semibold text-slate-800">{m.value}</span>
                  </div>
                ))}
                {!selected.metrics?.length && <div className="text-slate-400">暂无指标值（数据不足/待接入）</div>}
                <div className="mt-1 border-t border-slate-100 pt-1 text-[10.5px] text-slate-500">
                  数据来源：{selected.source} · 样本数：{selected.sampleCount ?? '—'}
                  {selected.observationDate ? ` · 观测/统计期：${selected.observationDate}` : ''}
                  {selected.reportedDate ? ` · 报告日：${selected.reportedDate}` : ''}
                </div>
              </div>
              <div className="space-y-1.5 text-[11px] leading-relaxed text-slate-600">
                <div><b>颜色/方向语义：</b>{selected.color_meaning || selected.color_key}</div>
                <div><b>解释：</b>{selected.explain}</div>
                <div className="text-amber-700"><b>口径提示：</b>{selected.caveat}</div>
                {selected.isProxy && selected.proxyDescription && <div className="text-orange-700"><b>代理说明：</b>{selected.proxyDescription}</div>}
                <Link to={selected.link} className="btn btn-xs btn-primary mt-1">查看详情：{selected.link_label} →</Link>
              </div>
            </div>
          </div>
        ) : (
          <div className="text-center text-[11px] text-slate-400">点击任一维度卡片查看完整指标值、单位、周期、来源、口径与解释；“查看详情”跳转原有资产雷达/宏观页面。</div>
        )}
      </div>
    </div>
  )
}
