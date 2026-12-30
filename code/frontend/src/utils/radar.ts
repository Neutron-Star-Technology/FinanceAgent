import type { MetricMeta, RadarItem } from '../api/types'

export type SignMode = 'center_out' | 'bidirectional'
export type ScaleMode = 'fixed' | 'auto'

export const NEAR_ZERO_RATIO = 0.03
export const ZERO_COLOR = '#9CA3AF'
export const ABNORMAL_COLOR = '#F59E0B'
export const SELECTED_COLOR = '#3B82F6'

export function niceCeil(v: number): number {
  if (!isFinite(v) || v <= 0) return 1
  const exp = Math.floor(Math.log10(v))
  const base = Math.pow(10, exp)
  const f = v / base
  const steps = [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]
  const sf = steps.find((s) => f <= s + 1e-9) ?? 10
  return Number((sf * base).toPrecision(4))
}

export function computeVmax(items: RadarItem[], metric: MetricMeta, scaleMode: ScaleMode): number {
  const fixed = metric.fixed_scale || 10
  if (scaleMode === 'fixed') return fixed
  const vals = items
    .filter((i) => i.has_data && i.value !== null && i.value !== undefined && !Number.isNaN(Number(i.value)))
    .map((i) => Math.abs(Number(i.value)))
  if (!vals.length) return fixed
  const mx = Math.max(...vals)
  return niceCeil(Math.max(mx * 1.12, fixed * 0.12))
}

export function formatValue(v: number | null | undefined, unit: string): string {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '—'
  const n = Number(v)
  const sign = n >= 0 ? '+' : ''
  if (unit === '%') return `${sign}${n.toFixed(2)}%`
  if (unit === 'z' || unit === '') return `${sign}${n.toFixed(2)}`
  return `${n.toFixed(2)}${unit}`
}

export function formatPlain(v: number | null | undefined, unit = ''): string {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '—'
  return `${Number(v).toFixed(2)}${unit}`
}

export function signClass(v: number | null | undefined, redUp: boolean): 'up' | 'down' | 'flat' {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return 'flat'
  const n = Number(v)
  if (Math.abs(n) < 1e-9) return 'flat'
  const isUp = n > 0
  const isRed = (isUp && redUp) || (!isUp && !redUp)
  return isRed ? 'up' : 'down'
}

export interface RayGeometry {
  rStart: number
  rTip: number
}

export function rayGeometry(v: number, vmax: number, mode: SignMode, R: number, rInner: number): RayGeometry {
  const safeMax = vmax || 1
  const clamped = Math.max(-safeMax, Math.min(safeMax, v))
  if (mode === 'bidirectional') {
    const rZero = R * 0.45
    if (clamped >= 0) {
      return { rStart: rZero, rTip: rZero + (clamped / safeMax) * (R - rZero) }
    }
    return { rStart: rZero, rTip: rZero + (clamped / safeMax) * (rZero - rInner) }
  }
  return { rStart: 0, rTip: rInner + (Math.abs(clamped) / safeMax) * (R - rInner) }
}

export function polarXY(cx: number, cy: number, r: number, theta: number): [number, number] {
  return [cx + Math.cos(theta) * r, cy + Math.sin(theta) * r]
}
