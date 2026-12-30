import { describe, expect, it } from 'vitest'
import { computeVmax, formatValue, niceCeil, rayGeometry, signClass } from './radar'

const metric = { key: 'return_rate', label: '涨跌幅', unit: '%', fixed_scale: 15 }

describe('radar utils', () => {
  it('niceCeil picks a clean upper bound', () => {
    expect(niceCeil(3.2)).toBe(4)
    expect(niceCeil(7.1)).toBe(8)
    expect(niceCeil(12)).toBe(15)
    expect(niceCeil(0)).toBe(1)
  })

  it('computeVmax fixed vs auto', () => {
    const items = [
      { id: 'a', name: 'A', value: 6, has_data: true },
      { id: 'b', name: 'B', value: -9, has_data: true },
    ]
    expect(computeVmax(items, metric, 'fixed')).toBe(15)
    expect(computeVmax(items, metric, 'auto')).toBeGreaterThanOrEqual(9 * 1.12)
    const weekItems = [
      { id: 'a', name: 'A', value: 5.21, has_data: true },
      { id: 'b', name: 'B', value: -2.42, has_data: true },
    ]
    expect(computeVmax(weekItems, metric, 'auto')).toBe(6)
  })

  it('formatValue respects units', () => {
    expect(formatValue(1.234, '%')).toBe('+1.23%')
    expect(formatValue(-0.5, 'z')).toBe('-0.50')
    expect(formatValue(null, '%')).toBe('—')
  })

  it('signClass respects color scheme', () => {
    expect(signClass(1, true)).toBe('up')
    expect(signClass(1, false)).toBe('down')
    expect(signClass(-1, true)).toBe('down')
    expect(signClass(0, true)).toBe('flat')
  })

  it('rayGeometry center_out vs bidirectional', () => {
    const R = 200
    const rInner = 16
    const fixed = rayGeometry(10, 10, 'center_out', R, rInner)
    expect(fixed.rStart).toBe(0)
    expect(fixed.rTip).toBe(R)
    const pos = rayGeometry(10, 10, 'bidirectional', R, rInner)
    expect(pos.rStart).toBeCloseTo(R * 0.45)
    expect(pos.rTip).toBe(R)
    const neg = rayGeometry(-10, 10, 'bidirectional', R, rInner)
    expect(neg.rTip).toBe(rInner)
  })
})
