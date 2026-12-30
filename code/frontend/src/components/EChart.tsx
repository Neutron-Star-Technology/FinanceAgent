import { useEffect, useRef } from 'react'
import * as echarts from 'echarts'

export default function EChart({
  option,
  height = 360,
  className = '',
  onClick,
}: {
  option: any
  height?: number
  className?: string
  onClick?: (params: any) => void
}) {
  const ref = useRef<HTMLDivElement>(null)
  const chartRef = useRef<echarts.ECharts | null>(null)

  useEffect(() => {
    if (!ref.current) return
    const chart = echarts.init(ref.current)
    chartRef.current = chart
    chart.setOption(option, true)
    if (onClick) {
      chart.on('click', onClick)
    }
    const ro = new ResizeObserver(() => chart.resize())
    ro.observe(ref.current)
    return () => {
      ro.disconnect()
      chart.dispose()
      chartRef.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [option])

  return <div ref={ref} style={{ height }} className={className} />
}
