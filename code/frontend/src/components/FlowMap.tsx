import { useState } from 'react'

export interface MapCell {
  value: number | null
  display?: string | null
  status?: 'available' | 'accumulating' | 'not_supported' | 'unavailable'
  note?: string
}

// 与驾驶舱“全球股票区域分化地图”同一套示意轮廓（非精确地理边界）
const SHAPES: Array<{ key: string; label: string; shapes: string[]; labelXY: [number, number] }> = [
  { key: '加拿大', label: '加拿大', shapes: ['M 118 62 L 252 54 L 268 86 L 236 98 L 150 96 L 112 82 Z'], labelXY: [185, 78] },
  { key: '美国', label: '美国', shapes: ['M 132 104 L 238 98 L 252 132 L 224 162 L 170 160 L 136 136 Z'], labelXY: [190, 132] },
  { key: '新兴市场', label: '新兴市场', shapes: ['M 262 226 L 318 236 L 332 306 L 292 352 L 254 298 Z', 'M 432 196 L 500 206 L 520 292 L 472 336 L 432 276 Z', 'M 676 216 L 728 232 L 722 264 L 686 256 Z'], labelXY: [466, 264] },
  { key: '欧洲', label: '欧洲', shapes: ['M 388 78 L 458 72 L 472 112 L 436 128 L 398 126 L 378 102 Z'], labelXY: [424, 100] },
  { key: '中国内地', label: '中国内地', shapes: ['M 596 118 L 664 112 L 690 158 L 640 180 L 604 160 Z'], labelXY: [638, 145] },
  { key: '印度', label: '印度', shapes: ['M 556 146 L 598 148 L 594 198 L 568 208 L 552 176 Z'], labelXY: [576, 176] },
  { key: '日本', label: '日本', shapes: ['M 716 128 L 742 116 L 750 144 L 730 162 L 712 148 Z'], labelXY: [732, 142] },
  { key: '韩国', label: '韩国', shapes: ['M 700 150 L 712 146 L 714 164 L 702 166 Z'], labelXY: [712, 170] },
  { key: '中国台湾', label: '中国台湾', shapes: ['M 678 178 L 688 176 L 688 196 L 678 198 Z'], labelXY: [706, 204] },
  { key: '中国香港', label: '中国香港', shapes: ['M 650 178 L 660 178 L 660 188 L 650 188 Z'], labelXY: [618, 232] },
  { key: '澳大利亚', label: '澳大利亚', shapes: ['M 708 298 L 772 296 L 782 338 L 738 354 L 702 328 Z'], labelXY: [742, 326] },
]

function fillOf(cell: MapCell | undefined, maxAbs: number): { fill: string; text: string } {
  if (!cell || cell.status !== 'available' || cell.value === null || cell.value === undefined) {
    return { fill: '#E2E8F0', text: '待接入' }
  }
  const ratio = maxAbs > 0 ? Math.min(1, Math.abs(cell.value) / maxAbs) : 0
  const alpha = 0.18 + 0.72 * ratio
  if (cell.value > 0) return { fill: `rgba(220, 38, 38, ${alpha.toFixed(2)})`, text: cell.display || `+${cell.value.toFixed(2)} 亿元` }
  if (cell.value < 0) return { fill: `rgba(13, 148, 136, ${alpha.toFixed(2)})`, text: cell.display || `${cell.value.toFixed(2)} 亿元` }
  return { fill: '#F1F5F9', text: cell.display || '0.00 亿元' }
}

export default function FlowMap({ cells, maxAbs, footnote }: {
  cells: Record<string, MapCell>
  maxAbs: number
  footnote: string
}) {
  const [sel, setSel] = useState<string | null>(null)
  const selected = sel ? cells[sel] : null

  return (
    <div className="mt-1 grid gap-3 lg:grid-cols-4">
      <div className="relative rounded-xl border border-slate-200 bg-slate-50 p-1 lg:col-span-3">
        <svg viewBox="0 0 820 400" className="h-auto w-full" role="img" aria-label="全球资金流向示意地图">
          <rect x="0" y="0" width="820" height="400" fill="#F8FAFC" rx="10" />
          <g fill="#EEF2F7" stroke="#E2E8F0" strokeWidth="1">
            <path d="M 96 58 L 280 48 L 300 120 L 250 182 L 180 186 L 100 130 Z" />
            <path d="M 244 222 L 340 230 L 350 320 L 294 370 L 244 304 Z" />
            <path d="M 366 64 L 486 62 L 500 158 L 450 210 L 380 176 Z" />
            <path d="M 420 190 L 520 200 L 540 306 L 470 358 L 420 282 Z" />
            <path d="M 544 104 L 764 94 L 780 190 L 720 272 L 620 250 L 552 190 Z" />
            <path d="M 690 290 L 790 288 L 796 348 L 730 366 L 688 328 Z" />
          </g>
          {SHAPES.map((rs) => {
            const cell = cells[rs.key]
            const { fill, text } = fillOf(cell, maxAbs)
            const pending = !cell || cell.status !== 'available'
            const pendingLabel = cell?.status === 'accumulating' ? '累积中' : (cell?.status === 'unavailable' ? '暂无可靠数据' : '待接入')
            return (
              <g key={rs.key} className="cursor-pointer" onClick={() => setSel(rs.key)}>
                {rs.shapes.map((d, i) => (
                  <path key={i} d={d} fill={fill}
                        stroke={sel === rs.key ? '#1D4ED8' : '#fff'}
                        strokeWidth={sel === rs.key ? 2.5 : 1.2} opacity={0.95} />
                ))}
                <text x={rs.labelXY[0]} y={rs.labelXY[1]} textAnchor="middle" fontSize="9.5" fontWeight={700} fill="#0F172A" pointerEvents="none">
                  {rs.label}
                </text>
                <text x={rs.labelXY[0]} y={rs.labelXY[1] + 12} textAnchor="middle" fontSize="9" fill="#334155" pointerEvents="none">
                  {pending ? pendingLabel : text}
                </text>
              </g>
            )
          })}
          <text x="16" y="386" fontSize="9" fill="#94A3B8">{footnote || '示意地图（非精确地理边界）；仅对有数据依据的市场着色，不绘制方向箭头。'}</text>
        </svg>
        {selected && (
          <div className="absolute right-2 top-2 w-56 rounded-lg border border-slate-200 bg-white/95 p-2 text-[11px] shadow-sm">
            <div className="flex items-center justify-between">
              <b className="text-slate-800">{sel}</b>
              <button className="text-slate-400 hover:text-slate-700" onClick={() => setSel(null)}>×</button>
            </div>
            <div className="mt-1 text-slate-600">
              {selected.status === 'available' ? <>估算净申购：<b>{selected.display || '—'}</b></> : (selected.note || (selected.status === 'accumulating' ? '份额自接入日起累积' : '无公开份额数据源，待接入'))}
            </div>
          </div>
        )}
      </div>
      <div>
        <div className="flex h-full flex-col gap-2 rounded-xl border border-slate-200 bg-white p-3 text-[11px] text-slate-600">
          <div className="text-xs font-bold text-slate-800">读图说明</div>
          <div className="flex items-center gap-1">
            <span className="inline-block h-3 w-6 rounded-sm" style={{ background: 'rgba(220,38,38,0.8)' }} /> 净流入（越深金额越大）
          </div>
          <div className="flex items-center gap-1">
            <span className="inline-block h-3 w-6 rounded-sm" style={{ background: 'rgba(13,148,136,0.8)' }} /> 净流出（越深金额越大）
          </div>
          <div className="flex items-center gap-1">
            <span className="inline-block h-3 w-6 rounded-sm border border-slate-200" style={{ background: '#E2E8F0' }} /> 待接入 / 暂无可靠数据
          </div>
          <div className="mt-1 leading-relaxed text-slate-500">
            尚未取得官方双边资金流数据，因此只按市场着色、不绘制国家之间的方向箭头；
            颜色仅代表“资金去向市场”的可确认净申购口径。
          </div>
        </div>
      </div>
    </div>
  )
}
