import React, { useEffect, useMemo, useRef, useState } from 'react'
import type { MetricMeta, RadarItem } from '../api/types'
import {
  ABNORMAL_COLOR,
  NEAR_ZERO_RATIO,
  SELECTED_COLOR,
  ZERO_COLOR,
  computeVmax,
  formatValue,
  polarXY,
  rayGeometry,
  type ScaleMode,
  type SignMode,
} from '../utils/radar'

const W = 1000
const H = 700
const CX = W / 2
const CY = H / 2
const R = 235
const R_INNER = 16

interface Props {
  items: RadarItem[]
  metric: MetricMeta
  signMode: SignMode
  scaleMode: ScaleMode
  colorUp: string
  colorDown: string
  selectedId: string | null
  onSelect: (item: RadarItem | null) => void
  onDoubleClick?: (item: RadarItem) => void
  zoom: number
  rotation: number
  onZoomChange: (z: number) => void
  onRotationChange: (r: number) => void
  svgRef?: React.RefObject<SVGSVGElement>
  watermark?: boolean
  caption?: string
  showEnvelope?: boolean
  labelFocusIds?: string[]
  focusCount?: number
  fillHeight?: boolean
  className?: string
}

function textWidth(s: string, fs: number) {
  let w = 0
  for (const ch of s) w += ch.charCodeAt(0) > 255 ? fs : fs * 0.62
  return w
}

interface LabelLine {
  text: string
  fs: number
  fill: string
  fw: number
}

export default function RadarChart(props: Props) {
  const {
    items, metric, signMode, scaleMode, colorUp, colorDown, selectedId,
    onSelect, onDoubleClick, zoom, rotation, onZoomChange, onRotationChange, svgRef, watermark, caption,
    showEnvelope = true, labelFocusIds, focusCount = 5, fillHeight = false, className = '',
  } = props
  const wrapRef = useRef<HTMLDivElement>(null)
  const [hover, setHover] = useState<{ item: RadarItem; x: number; y: number } | null>(null)

  const zoomRef = useRef(zoom)
  const rotationRef = useRef(rotation)
  const zoomCbRef = useRef(onZoomChange)
  const rotCbRef = useRef(onRotationChange)
  zoomRef.current = zoom
  rotationRef.current = rotation
  zoomCbRef.current = onZoomChange
  rotCbRef.current = onRotationChange

  useEffect(() => {
    const el = wrapRef.current
    if (!el) return
    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      const factor = e.deltaY < 0 ? 1.08 : 0.92
      const next = Math.min(1.55, Math.max(0.65, zoomRef.current * factor))
      zoomCbRef.current(Number(next.toFixed(3)))
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [])

  const dragRef = useRef<{ startX: number; startRot: number; moved: boolean } | null>(null)

  const onPointerDown = (e: React.PointerEvent) => {
    if (e.button !== 0) return
    dragRef.current = { startX: e.clientX, startRot: rotationRef.current, moved: false }
    const move = (ev: PointerEvent) => {
      const d = dragRef.current
      if (!d) return
      const dx = ev.clientX - d.startX
      if (Math.abs(dx) > 4) d.moved = true
      if (d.moved) rotCbRef.current(Math.round((d.startRot + dx * 0.25) * 10) / 10)
    }
    const up = () => {
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
      setTimeout(() => {
        dragRef.current = null
      }, 0)
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
  }

  const vmax = useMemo(() => computeVmax(items, metric, scaleMode), [items, metric, scaleMode])
  const unit = metric.unit || ''
  const bidir = signMode === 'bidirectional'
  const Rz = R * zoom
  const rZero = Rz * 0.45
  const nearZero = vmax * NEAR_ZERO_RATIO

  const n = Math.max(items.length, 1)
  const rings = [1, 2, 3, 4, 5]

  const hasValue = (it: RadarItem) => !!it.has_data && it.value !== null && it.value !== undefined && !Number.isNaN(Number(it.value))
  const isAbnormal = (it: RadarItem) => it.status === '异常波动'

  // 标签优先级：选中/悬停 > 指定重点（前后 N） > 其余按 |值| 降序
  const focusSet = useMemo(() => {
    if (labelFocusIds && labelFocusIds.length) return new Set(labelFocusIds)
    const withData = items.filter(hasValue).sort((a, b) => Number(b.value) - Number(a.value))
    const ids = new Set<string>()
    withData.slice(0, focusCount).forEach((i) => ids.add(i.id))
    withData.slice(-focusCount).forEach((i) => ids.add(i.id))
    return ids
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [items, labelFocusIds, focusCount])

  const envelopePoints: Array<{ x: number; y: number; v: number }> = []
  if (showEnvelope) {
    items.forEach((it, i) => {
      if (!hasValue(it)) return
      const val = Number(it.value)
      const theta = -Math.PI / 2 + (i * 2 * Math.PI) / n + (rotation * Math.PI) / 180
      const geometry = rayGeometry(val, vmax, signMode, Rz, R_INNER)
      const [x, y] = polarXY(CX, CY, geometry.rTip, theta)
      envelopePoints.push({ x, y, v: val })
    })
  }
  const envelopeEl =
    envelopePoints.length >= 3 ? (
      (() => {
        const meanV = envelopePoints.reduce((s, p) => s + p.v, 0) / envelopePoints.length
        const eCol = meanV >= 0 ? colorUp : colorDown
        return (
          <polygon
            points={envelopePoints.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ')}
            fill={eCol}
            fillOpacity={0.1}
            stroke={eCol}
            strokeOpacity={0.55}
            strokeWidth={1.5}
            strokeLinejoin="round"
          />
        )
      })()
    ) : null

  const rays: React.ReactNode[] = []
  const labels: React.ReactNode[] = []
  const placed: Array<[number, number, number, number]> = []
  const isFree = (x0: number, y0: number, x1: number, y1: number) => {
    for (const [a0, b0, a1, b1] of placed) {
      if (!(x1 < a0 || x0 > a1 || y1 < b0 || y0 > b1)) return false
    }
    return true
  }

  const renderMarker = (x: number, y: number, kind: 'up' | 'down' | 'near' | 'abnormal', color: string, big: boolean) => {
    const s = big ? 1.25 : 1
    if (kind === 'abnormal') {
      return (
        <g>
          <path
            d={`M ${x} ${y - 8 * s} L ${x + 8 * s} ${y} L ${x} ${y + 8 * s} L ${x - 8 * s} ${y} Z`}
            fill={ABNORMAL_COLOR} stroke="#fff" strokeWidth={1.2}
          />
          <text x={x} y={y + 3} textAnchor="middle" fontSize={9} fontWeight={800} fill="#fff">!</text>
        </g>
      )
    }
    if (kind === 'up') {
      return (
        <path
          d={`M ${x} ${y - 8 * s} L ${x + 7 * s} ${y + 5.5 * s} L ${x - 7 * s} ${y + 5.5 * s} Z`}
          fill={color} stroke="#fff" strokeWidth={1.2} strokeLinejoin="round"
        />
      )
    }
    if (kind === 'down') {
      return (
        <path
          d={`M ${x} ${y + 8 * s} L ${x + 7 * s} ${y - 5.5 * s} L ${x - 7 * s} ${y - 5.5 * s} Z`}
          fill={color} stroke="#fff" strokeWidth={1.2} strokeLinejoin="round"
        />
      )
    }
    return <circle cx={x} cy={y} r={5 * s} fill={color} stroke="#fff" strokeWidth={1.2} />
  }

  items.forEach((it, i) => {
    const theta = -Math.PI / 2 + (i * 2 * Math.PI) / n + (rotation * Math.PI) / 180
    const val = it.value
    const has = hasValue(it)
    const isSel = selectedId === it.id
    const isHover = hover?.item.id === it.id

    let color = ZERO_COLOR
    let geometry: { rStart: number; rTip: number } | null = null
    let kind: 'up' | 'down' | 'near' | 'abnormal' = 'near'
    let clipped = false
    if (has) {
      const v = Number(val)
      geometry = rayGeometry(v, vmax, signMode, Rz, R_INNER)
      color = v > nearZero ? colorUp : v < -nearZero ? colorDown : ZERO_COLOR
      kind = v > nearZero ? 'up' : v < -nearZero ? 'down' : 'near'
      clipped = Math.abs(v) > vmax + 1e-9
      if (isAbnormal(it)) {
        kind = 'abnormal'
        color = ABNORMAL_COLOR
      }
    }

    const [lx, ly] = polarXY(CX, CY, Rz, theta)
    rays.push(
      <line key={`axis-${it.id}`} x1={CX} y1={CY} x2={lx} y2={ly} stroke="#CBD5E1" strokeWidth={0.6} opacity={0.55} />,
    )

    const showTip = (e: React.MouseEvent) => {
      const rect = wrapRef.current?.getBoundingClientRect()
      if (rect) setHover({ item: it, x: e.clientX - rect.left + 16, y: e.clientY - rect.top + 12 })
    }

    if (has && geometry) {
      const [x0, y0] = polarXY(CX, CY, geometry.rStart, theta)
      const [x1, y1] = polarXY(CX, CY, geometry.rTip, theta)
      rays.push(
        <g
          key={`ray-${it.id}`}
          className="cursor-pointer"
          onMouseEnter={showTip}
          onMouseMove={showTip}
          onMouseLeave={() => setHover(null)}
          onClick={(e) => {
            e.stopPropagation()
            if (!dragRef.current?.moved) onSelect(isSel ? null : it)
          }}
          onDoubleClick={(e) => {
            e.stopPropagation()
            onDoubleClick?.(it)
          }}
        >
          <line x1={x0} y1={y0} x2={x1} y2={y1} stroke="transparent" strokeWidth={14} />
          <line
            x1={x0} y1={y0} x2={x1} y2={y1} stroke={color}
            strokeWidth={isSel ? 4 : isHover ? 3.6 : 2.6} strokeLinecap="round"
            opacity={isSel || isHover ? 1 : 0.92}
          />
          {isSel && <circle cx={x1} cy={y1} r={12} fill="none" stroke={SELECTED_COLOR} strokeWidth={2} opacity={0.85} />}
          {clipped && <circle cx={x1} cy={y1} r={11} fill="none" stroke={color} strokeWidth={1.2} strokeDasharray="3 3" />}
          {renderMarker(x1, y1, kind, color, isSel || isHover)}
        </g>,
      )
    } else {
      const rm = (bidir ? rZero : R_INNER) + 14
      const [xm, ym] = polarXY(CX, CY, rm, theta)
      rays.push(
        <g
          key={`missing-${it.id}`}
          className="cursor-pointer"
          onMouseEnter={showTip}
          onMouseMove={showTip}
          onMouseLeave={() => setHover(null)}
          onClick={(e) => {
            e.stopPropagation()
            if (!dragRef.current?.moved) onSelect(isSel ? null : it)
          }}
        >
          <circle cx={xm} cy={ym} r={9} fill="transparent" />
          <circle cx={xm} cy={ym} r={4.2} fill="#fff" stroke="#94A3B8" strokeWidth={1.3} strokeDasharray="2 2" />
        </g>,
      )
    }
  })

  // 标签布局：先放选中/悬停，再放重点（前后 N），其余紧凑弱化；碰撞则降级/省略，悬停仍可看完整信息
  const order = items
    .map((it, i) => ({ it, i }))
    .sort((a, b) => {
      const pr = (x: RadarItem) => (selectedId === x.id || hover?.item.id === x.id ? 0 : focusSet.has(x.id) ? 1 : 2)
      const pa = pr(a.it)
      const pb = pr(b.it)
      if (pa !== pb) return pa - pb
      return Math.abs(Number(b.it.value || 0)) - Math.abs(Number(a.it.value || 0))
    })
  order.forEach(({ it, i }) => {
    const theta = -Math.PI / 2 + (i * 2 * Math.PI) / n + (rotation * Math.PI) / 180
    const ct = Math.cos(theta)
    const val = it.value
    const has = hasValue(it)
    const isSel = selectedId === it.id
    const isHover = hover?.item.id === it.id
    const focused = isSel || isHover || focusSet.has(it.id)
    const name = it.name
    const valTxt = has ? formatValue(Number(val), unit) : '缺失/不足'
    const valueColor = has ? (Number(val) > 0 ? colorUp : Number(val) < 0 ? colorDown : '#64748B') : '#94A3B8'
    const anchor: 'start' | 'end' | 'middle' = ct > 0.22 ? 'start' : ct < -0.22 ? 'end' : 'middle'
    const baseR = Rz + 18
    const [bx, by] = polarXY(CX, CY, baseR, theta)
    const allLines: LabelLine[] = [
      { text: name, fs: focused ? 12 : 10, fill: focused ? '#0F172A' : '#64748B', fw: focused ? 700 : 500 },
      { text: valTxt, fs: 11, fill: valueColor, fw: 600 },
    ]
    if (it.status && it.status !== '震荡' && focused) {
      allLines.push({ text: it.status, fs: 9.5, fill: it.status === '异常波动' ? '#B45309' : '#94A3B8', fw: 400 })
    }
    const variants: LabelLine[][] = isSel || isHover
      ? [allLines, allLines.slice(0, 2), allLines.slice(0, 1)]
      : focused
        ? [allLines, allLines.slice(0, 2), allLines.slice(0, 1), allLines.slice(0, 1).map((l) => ({ ...l, fs: 10 }))]
        : [allLines.slice(0, 1), allLines.slice(0, 1).map((l) => ({ ...l, fs: 9.5 }))]
    const offsets = [0, -30, 30, -58, 58, -86, 86]
    let done = false
    for (const dy of offsets) {
      for (const variant of variants) {
        const lh = 14 * variant.length
        const wMax = Math.max(...variant.map((l) => textWidth(l.text, l.fs))) + 4
        const x0 = anchor === 'start' ? bx : anchor === 'end' ? bx - wMax : bx - wMax / 2
        const x1 = x0 + wMax
        const y0 = by + dy - (anchor === 'middle' ? lh / 2 : 0) - 10
        const y1 = y0 + lh
        if (isFree(x0, y0, x1, y1)) {
          placed.push([x0, y0, x1, y1])
          let ty = y0 + 11
          labels.push(
            <g key={`lbl-${it.id}`} className="cursor-pointer" pointerEvents="none">
              {variant.map((l, li) => (
                <text
                  key={li}
                  x={bx}
                  y={ty + li * 14}
                  textAnchor={anchor}
                  fontSize={l.fs}
                  fontWeight={l.fw}
                  fill={l.fill}
                  opacity={focused ? 1 : 0.85}
                >
                  {l.text}
                </text>
              ))}
            </g>,
          )
          done = true
          break
        }
      }
      if (done) break
    }
  })

  const legendY = H - 16
  const hoverHas = hover ? hasValue(hover.item) : false
  return (
    <div ref={wrapRef} className={`relative select-none ${className}`} onPointerDown={onPointerDown}>
      <svg
        ref={svgRef}
        xmlns="http://www.w3.org/2000/svg"
        viewBox={`0 0 ${W} ${H}`}
        preserveAspectRatio="xMidYMid meet"
        className={`${fillHeight ? 'h-full w-full' : 'h-auto w-full'} cursor-grab active:cursor-grabbing`}
        fontFamily='"Microsoft YaHei", "PingFang SC", sans-serif'
        onClick={() => {
          if (!dragRef.current?.moved) onSelect(null)
        }}
      >
        <rect x={0} y={0} width={W} height={H} fill="#ffffff" />
        {caption && (
          <text x={20} y={28} fontSize={13} fontWeight={700} fill="#334155" letterSpacing={1}>
            {caption}
          </text>
        )}

        {/* 同心圆刻度 */}
        {rings.map((k) => {
          const r = R_INNER + ((Rz - R_INNER) * k) / 5
          return (
            <circle key={`ring-${k}`} cx={CX} cy={CY} r={r} fill="none" stroke="#E2E8F0" strokeWidth={1} strokeDasharray="3 4" />
          )
        })}
        {bidir && (
          <>
            <circle cx={CX} cy={CY} r={rZero} fill="none" stroke="#64748B" strokeWidth={1.4} />
            <text x={CX + 6} y={CY - rZero + 14} fontSize={11} fill="#64748B" fontWeight={600}>
              零轴 0{unit}
            </text>
          </>
        )}
        {!bidir && (
          <>
            <circle cx={CX} cy={CY} r={R_INNER} fill="none" stroke="#94A3B8" strokeWidth={1} strokeDasharray="2 3" />
            <text x={CX + 8} y={CY - R_INNER - 4} fontSize={10} fill="#64748B">圆心=0 · 近零带 ±{Number(nearZero.toFixed(2))}{unit}</text>
          </>
        )}
        {rings.map((k) => {
          const v = (vmax * k) / 5
          const label = `${Number(v.toFixed(2))}${unit}`
          if (bidir) {
            const rp = rZero + ((Rz - rZero) * k) / 5
            const rn = rZero - ((rZero - R_INNER) * k) / 5
            return (
              <g key={`rl-${k}`}>
                <text x={CX + 5} y={CY - rp + 4} fontSize={10} fill="#94A3B8">+{label}</text>
                <text x={CX + 5} y={CY - rn + 4} fontSize={10} fill="#94A3B8">-{label}</text>
              </g>
            )
          }
          const r = R_INNER + ((Rz - R_INNER) * k) / 5
          return (
            <text key={`rl-${k}`} x={CX + 5} y={CY - r + 4} fontSize={10} fill="#94A3B8">
              {label}
            </text>
          )
        })}
        <circle cx={CX} cy={CY} r={2.5} fill="#64748B" />

        {envelopeEl}
        {rays}
        {labels}

        {watermark && (
          <text
            x={CX} y={CY} textAnchor="middle" fontSize={72} fontWeight={800} fill="#F59E0B" opacity={0.16}
            transform={`rotate(-24 ${CX} ${CY})`}
          >
            模拟数据
          </text>
        )}

        {/* 图例（形状+文字双通道，不依赖颜色） */}
        <g fontSize={10.5} fill="#475569">
          <path d={`M ${W / 2 - 360} ${legendY - 8} l 4 -7 l 4 7 Z`} fill={colorUp} />
          <text x={W / 2 - 348} y={legendY}>▲ 上涨</text>
          <path d={`M ${W / 2 - 300} ${legendY - 1} l 4 -7 l 4 7 Z`} fill={colorDown} transform={`rotate(180 ${W / 2 - 296} ${legendY - 4})`} />
          <text x={W / 2 - 288} y={legendY}>▼ 下跌</text>
          <circle cx={W / 2 - 238} cy={legendY - 4} r={4} fill={ZERO_COLOR} />
          <text x={W / 2 - 228} y={legendY}>● 近零</text>
          <path d={`M ${W / 2 - 182} ${legendY - 8} l 6 4 l -6 4 l -6 -4 Z`} fill={ABNORMAL_COLOR} />
          <text x={W / 2 - 172} y={legendY}>◆ 异常波动</text>
          <circle cx={W / 2 - 96} cy={legendY - 4} r={4} fill="#fff" stroke="#94A3B8" strokeWidth={1.2} strokeDasharray="2 2" />
          <text x={W / 2 - 86} y={legendY}>○ 缺失/不足</text>
          <circle cx={W / 2 - 10} cy={legendY - 4} r={6} fill="none" stroke={SELECTED_COLOR} strokeWidth={1.6} />
          <text x={W / 2} y={legendY}>选中</text>
          <circle cx={W / 2 + 40} cy={legendY - 4} r={8} fill="none" stroke="#64748B" strokeWidth={1} strokeDasharray="3 3" />
          <text x={W / 2 + 52} y={legendY}>超量程（真实值见明细）</text>
        </g>
      </svg>

      {hover && (
        <div
          className="pointer-events-none absolute z-30 w-72 rounded-lg border border-slate-200 bg-white/95 p-3 text-xs shadow-lg"
          style={{ left: hover.x, top: hover.y }}
        >
          <div className="flex items-center gap-1.5 text-sm font-bold text-slate-900">
            {hover.item.name}
            {hover.item.ticker && <span className="text-[11px] font-normal text-slate-400">{hover.item.ticker}</span>}
            {hover.item.is_proxy && <span className="badge badge-proxy">代理</span>}
          </div>
          <div className="mt-1 flex items-baseline gap-2">
            <span
              className="text-lg font-extrabold"
              style={{ color: hoverHas ? ((hover.item.value ?? 0) > 0 ? colorUp : (hover.item.value ?? 0) < 0 ? colorDown : '#64748B') : '#94A3B8' }}
            >
              {hoverHas ? formatValue(hover.item.value, unit) : '缺失/数据不足'}
            </span>
            <span className="text-slate-500">{metric.label}</span>
          </div>
          <div className="mt-1.5 space-y-0.5 text-slate-600">
            <div>状态：{hover.item.status || '—'} {hover.item.trend_label ? `· ${hover.item.trend_label}` : ''}</div>
            {hover.item.trend_score !== null && hover.item.trend_score !== undefined && (
              <div>趋势评分：{Number(hover.item.trend_score).toFixed(2)}</div>
            )}
            {hover.item.coverage !== undefined && <div>覆盖率：{Math.round((hover.item.coverage || 0) * 100)}%</div>}
            {hoverHas && vmax > 0 && Math.abs(Number(hover.item.value)) > vmax + 1e-9 && (
              <div className="text-amber-600">已超出当前刻度（超量程裁剪显示真值不丢失）</div>
            )}
            {hover.item.status_reason && <div className="text-slate-400">{hover.item.status_reason}</div>}
            {hover.item.notes && <div className="text-slate-400">{hover.item.notes}</div>}
            {hover.item.note && <div className="text-slate-400">{hover.item.note}</div>}
          </div>
        </div>
      )}
    </div>
  )
}
