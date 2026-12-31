import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { apiGet } from '../api/client'
import type { MetricMeta, RadarData, RadarItem, ThemeNode } from '../api/types'
import RadarChart from '../components/RadarChart'
import { useSettings } from '../store/settings'
import { useDataRefresh } from '../store/refresh'
import { ABNORMAL_COLOR, NEAR_ZERO_RATIO, computeVmax, formatValue, type ScaleMode, type SignMode } from '../utils/radar'

const PERIODS = ['1D', '1W', '1M', '3M', '6M', '1Y']
const METRICS: Array<MetricMeta & { description: string }> = [
  { key: 'return_rate', label: '涨跌幅', unit: '%', fixed_scale: 15, description: '观察周期内价格/点位相对变动（%）' },
  { key: 'volume_change', label: '成交量变化', unit: '%', fixed_scale: 60, description: '观察周期内成交量相对近期均量的变化（%）' },
  { key: 'volatility', label: '波动率', unit: '%', fixed_scale: 60, description: '近 20 日收益率年化波动率（%）' },
  { key: 'z_score', label: '标准化波动', unit: 'z', fixed_scale: 3, description: '观察周期收益相对自身近 250 期同口径波动的 Z 分数' },
  { key: 'trend_score', label: '趋势动能', unit: '', fixed_scale: 1, description: '短/中/长期趋势综合动能评分（约 -1~+1）' },
  { key: 'open_interest_change', label: '持仓量变化', unit: '%', fixed_scale: 30, description: '观察周期内持仓量变化（%，仅期货等有持仓数据的产品）' },
]
const TL_META: Record<'day' | 'week' | 'month', { label: string; def: number; opts: number[] }> = {
  day: { label: '按日', def: 5, opts: [5, 10, 20] },
  week: { label: '按周', def: 4, opts: [4, 8, 12] },
  month: { label: '按月', def: 3, opts: [3, 6, 12] },
}
const MARKETS = [
  { key: 'cn', label: '中国市场' },
  { key: 'us', label: '美国市场' },
]
const PREF_KEY = 'gmr_industry_radar_prefs_v1'
const STATUS_BADGE: Record<string, string> = {
  强势上涨: 'bg-red-50 text-red-600 border border-red-200',
  温和上涨: 'bg-red-50/60 text-red-500 border border-red-100',
  震荡: 'bg-slate-100 text-slate-600 border border-slate-200',
  温和下跌: 'bg-teal-50/70 text-teal-600 border border-teal-100',
  强势下跌: 'bg-teal-50 text-teal-700 border border-teal-200',
  趋势反转: 'bg-violet-50 text-violet-700 border border-violet-200',
  异常波动: 'bg-amber-50 text-amber-700 border border-amber-200',
  数据不足: 'bg-slate-100 text-slate-400 border border-slate-200',
}
const REL_LABEL: Record<string, string> = {
  supply_chain: '产业链', input_cost: '成本传导', demand_drive: '需求驱动',
  macro_sensitivity: '宏观敏感度', common_driver: '共同驱动', statistical: '统计相关',
}

function loadPrefs(): any {
  try {
    return JSON.parse(localStorage.getItem(PREF_KEY) || '{}') || {}
  } catch {
    return {}
  }
}

function StatusBadge({ status }: { status?: string }) {
  if (!status) return null
  return <span className={`badge ${STATUS_BADGE[status] || STATUS_BADGE['震荡']}`}>{status}</span>
}

export default function Dashboard() {
  const navigate = useNavigate()
  const [sp] = useSearchParams()
  const { settings, load, update } = useSettings()
  const redUp = settings.color_scheme !== 'green_up'
  const colorUp = redUp ? '#E5484D' : '#12A594'
  const colorDown = redUp ? '#12A594' : '#E5484D'
  const prefs = useMemo(loadPrefs, [])

  const urlSign = sp.get('sign_mode') as SignMode | null
  const urlScale = sp.get('scale_mode') as ScaleMode | null

  const [period, setPeriod] = useState(sp.get('period') || prefs.period || '1W')
  const [metric, setMetric] = useState(sp.get('metric') || prefs.metric || 'return_rate')
  const [market, setMarket] = useState(() => {
    const raw = sp.get('market') || prefs.market || 'cn'
    return raw === 'us' ? 'us' : 'cn'
  })
  const [level, setLevel] = useState<'theme' | 'sub' | 'product'>((sp.get('level') as any) || 'theme')
  const [themeId, setThemeId] = useState<string | null>(sp.get('theme') || sp.get('theme_id') || null)
  const [subFilter, setSubFilter] = useState<string | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [themes, setThemes] = useState<ThemeNode[]>([])
  const [radar, setRadar] = useState<RadarData | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [hidden, setHidden] = useState<Set<string>>(new Set(Array.isArray(prefs.hidden) ? prefs.hidden : []))
  const [zoom, setZoom] = useState(1)
  const [rotation, setRotation] = useState(0)
  const [showEnvelope, setShowEnvelope] = useState(sp.get('envelope') !== '0')
  const [signLocal, setSignLocal] = useState<SignMode | null>(urlSign)
  const [scaleLocal, setScaleLocal] = useState<ScaleMode | null>(urlScale)
  const [sideOpen, setSideOpen] = useState(true)
  const [rightOpen, setRightOpen] = useState(true)
  const [radarFull, setRadarFull] = useState(false)
  const [search, setSearch] = useState('')
  const [groupOpen, setGroupOpen] = useState<{ selected: boolean; hidden: boolean }>({ selected: true, hidden: true })
  const [advancedOpen, setAdvancedOpen] = useState(false)
  const initGran: 'day' | 'week' | 'month' = (sp.get('timeline') === 'week' || sp.get('timeline') === 'month') ? (sp.get('timeline') as 'week' | 'month') : 'day'
  const [granularity, setGranularity] = useState<'day' | 'week' | 'month'>(initGran)
  const [timelineCount, setTimelineCount] = useState<number>(TL_META[initGran].def)
  const [timeline, setTimeline] = useState<any[]>([])
  const [asOf, setAsOf] = useState<string | null>(sp.get('as_of') || null)
  const [latestDataDate, setLatestDataDate] = useState('')
  const [themeDetail, setThemeDetail] = useState<any>(null)
  const [relGraph, setRelGraph] = useState<any>(null)
  const svgRef = useRef<SVGSVGElement>(null)

  useEffect(() => {
    if (!radarFull) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setRadarFull(false)
    }
    window.addEventListener('keydown', onKey)
    const prevOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      window.removeEventListener('keydown', onKey)
      document.body.style.overflow = prevOverflow
    }
  }, [radarFull])

  const signMode: SignMode = signLocal || settings.sign_mode
  const scaleMode: ScaleMode = scaleLocal || settings.scale_mode
  const metricMeta = useMemo(() => METRICS.find((m) => m.key === metric) || METRICS[0], [metric])
  const simulated = settings.simulated_mode === 'true'
  const dataVersion = useDataRefresh((s) => s.version)

  useEffect(() => {
    load()
    apiGet<ThemeNode[]>('/api/themes').then(setThemes).catch(() => {})
    apiGet('/api/system/data-status').then((d: any) => setLatestDataDate(d.latest_industry_date || d.latest_data_date || '')).catch(() => {})
  }, [load, dataVersion])

  useEffect(() => {
    try {
      localStorage.setItem(PREF_KEY, JSON.stringify({ hidden: Array.from(hidden), market, period, metric }))
    } catch {
      // ignore storage errors
    }
  }, [hidden, market, period, metric])

  useEffect(() => {
    if (level !== 'theme' && !themeId) setLevel('theme')
  }, [level, themeId])

  const radarUrl = useMemo(() => {
    let u = `/api/market/radar?period=${period}&metric=${metric}&level=${level}&market=${market}`
    if (level !== 'theme' && themeId) u += `&theme=${encodeURIComponent(themeId)}`
    if (asOf) u += `&as_of=${encodeURIComponent(asOf)}`
    return u
  }, [period, metric, level, market, themeId, asOf])

  useEffect(() => {
    let alive = true
    apiGet(`/api/market/radar/timeline?granularity=${granularity}&count=${timelineCount}`)
      .then((d: any) => { if (alive) setTimeline(d.points || []) })
      .catch(() => {})
    return () => { alive = false }
  }, [granularity, timelineCount, settings.simulated_mode, dataVersion])

  const latestPoint = timeline.length ? timeline[timeline.length - 1] : null
  const currentIdx = timeline.findIndex((p: any) => p.date === (asOf || (latestPoint ? latestPoint.date : '')))
  const activePt = currentIdx >= 0 ? timeline[currentIdx] : latestPoint
  const rangeText = activePt?.range?.length === 2 ? `${activePt.range[0]} ~ ${activePt.range[1]}` : (activePt?.date || '')
  const changeGranularity = (g: 'day' | 'week' | 'month') => {
    setGranularity(g)
    setTimelineCount(TL_META[g].def)
    setAsOf(null)
  }
  const stepTimeline = (delta: number) => {
    if (!timeline.length) return
    const baseIdx = currentIdx >= 0 ? currentIdx : timeline.length - 1
    const ni = baseIdx + delta
    if (ni < 0 || ni >= timeline.length) return
    const pt = timeline[ni]
    setAsOf(ni === timeline.length - 1 ? null : pt.date)
  }

  useEffect(() => {
    let alive = true
    setLoading(true)
    setError(null)
    apiGet<RadarData>(radarUrl)
      .then((d) => { if (alive) setRadar(d) })
      .catch((e) => { if (alive) { setError(e?.message || '加载雷达数据失败'); setRadar(null) } })
      .finally(() => alive && setLoading(false))
    return () => { alive = false }
  }, [radarUrl, settings.simulated_mode, dataVersion])

  // 选中主题后加载代表产品与关联观察（结构性 + 统计相关）
  useEffect(() => {
    let alive = true
    if (level === 'theme' && selectedId) {
      apiGet(`/api/themes/${selectedId}?period=${period}${asOf ? `&as_of=${encodeURIComponent(asOf)}` : ''}`).then((d: any) => alive && setThemeDetail(d)).catch(() => alive && setThemeDetail(null))
      apiGet(`/api/network/graph?center=theme:${selectedId}&window=120&group=all&period=${period}&limit=5`)
        .then((d: any) => alive && setRelGraph(d))
        .catch(() => alive && setRelGraph(null))
    } else {
      setThemeDetail(null)
      setRelGraph(null)
    }
    return () => { alive = false }
  }, [level, selectedId, period, asOf, dataVersion, settings.simulated_mode])

  const allItems = radar?.items || []
  const items = useMemo(() => {
    let list = allItems
    if (level === 'theme') list = list.filter((it) => !hidden.has(it.id))
    if (level === 'product' && subFilter) list = list.filter((it) => it.sub_theme_id === subFilter)
    return list
  }, [allItems, level, hidden, subFilter])

  const selectedItem: RadarItem | null = useMemo(
    () => allItems.find((it) => it.id === selectedId) || null,
    [allItems, selectedId],
  )
  const themeName = useMemo(() => themes.find((t) => t.theme_id === themeId)?.theme_name || themeId || '', [themes, themeId])
  const subName = useMemo(() => {
    if (!themeId) return ''
    const t = themes.find((x) => x.theme_id === themeId)
    return t?.sub_themes.find((s) => s.theme_id === subFilter)?.theme_name || ''
  }, [themes, themeId, subFilter])

  const vmax = useMemo(() => computeVmax(allItems, metricMeta, scaleMode), [allItems, metricMeta, scaleMode])
  const nearZero = vmax * NEAR_ZERO_RATIO
  const itemById = useMemo(() => Object.fromEntries(allItems.map((it) => [it.id, it])), [allItems])

  const statusOf = (tid: string) => {
    const it = itemById[tid]
    if (!it || !it.has_data || it.value === null || it.value === undefined) return { glyph: '○', label: '缺失/数据不足', color: '#94A3B8' }
    if (it.status === '异常波动') return { glyph: '◆', label: '异常波动', color: ABNORMAL_COLOR }
    const v = Number(it.value)
    if (v > nearZero) return { glyph: '▲', label: '上涨', color: colorUp }
    if (v < -nearZero) return { glyph: '▼', label: '下跌', color: colorDown }
    return { glyph: '●', label: '近零', color: '#94A3B8' }
  }

  const themeIds = useMemo(() => themes.map((t) => t.theme_id), [themes])
  const selectedThemeIds = useMemo(() => themeIds.filter((id) => !hidden.has(id)), [themeIds, hidden])
  const selectedCount = selectedThemeIds.length
  const filterBySearch = (t: ThemeNode) => {
    if (!search.trim()) return true
    const q = search.trim().toLowerCase()
    return t.theme_name.toLowerCase().includes(q) || t.theme_id.toLowerCase().includes(q)
  }
  const checkedThemes = themes.filter((t) => !hidden.has(t.theme_id) && filterBySearch(t))
  const uncheckedThemes = themes.filter((t) => hidden.has(t.theme_id) && filterBySearch(t))

  const selectAll = () => setHidden(new Set())
  const selectNone = () => setHidden(new Set(themeIds))
  const restoreDefault = () => {
    setHidden(new Set())
    try { localStorage.removeItem(PREF_KEY) } catch { /* ignore */ }
    setMarket('cn')
    setPeriod('1W')
    setMetric('return_rate')
  }

  const resetView = () => {
    setZoom(1)
    setRotation(0)
    setSelectedId(null)
    setLevel('theme')
    setThemeId(null)
    setSubFilter(null)
    setAsOf(null)
    setGranularity('day')
    setTimelineCount(TL_META.day.def)
    restoreDefault()
  }

  const goBackLevel = () => {
    if (level === 'product') {
      setLevel('sub')
      setSubFilter(null)
      setSelectedId(null)
    } else if (level === 'sub') {
      setLevel('theme')
      setThemeId(null)
      setSubFilter(null)
      setSelectedId(null)
    }
  }

  const expandSelected = () => {
    if (!selectedItem) return
    if (level === 'theme') {
      setThemeId(selectedItem.id)
      setLevel('sub')
      setSubFilter(null)
      setSelectedId(null)
    } else if (level === 'sub') {
      setSubFilter(selectedItem.id)
      setLevel('product')
      setSelectedId(null)
    }
  }

  const jumpToTheme = (tid: string) => {
    setThemeId(tid)
    setLevel('sub')
    setSubFilter(null)
    setSelectedId(null)
  }

  const selectFromList = (id: string) => {
    setSelectedId(id)
    if (level === 'theme') {
      setHidden((prev) => {
        if (!prev.has(id)) return prev
        const next = new Set(prev)
        next.delete(id)
        return next
      })
    }
  }

  const handleDoubleClick = (item: RadarItem) => {
    if (level === 'theme') navigate(`/themes/${item.id}`)
    else if (level === 'product') navigate(`/products/${item.id}`)
    else {
      setSubFilter(item.id)
      setLevel('product')
      setSelectedId(null)
    }
  }

  const toggleHidden = (tid: string) => {
    setHidden((prev) => {
      const next = new Set(prev)
      if (next.has(tid)) next.delete(tid)
      else next.add(tid)
      return next
    })
  }

  const setSign = async (m: SignMode) => {
    setSignLocal(null)
    try { await update({ sign_mode: m }) } catch (e: any) { alert(e?.message || '保存设置失败') }
  }
  const setScale = async (m: ScaleMode) => {
    setScaleLocal(null)
    try { await update({ scale_mode: m }) } catch (e: any) { alert(e?.message || '保存设置失败') }
  }

  const stamp = () => new Date().toISOString().replace(/[^0-9]/g, '').slice(0, 14)
  const exportPNG = async () => {
    const svg = svgRef.current
    if (!svg) return
    const xml = new XMLSerializer().serializeToString(svg)
    const url = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(xml)
    const img = new Image()
    await new Promise<void>((res, rej) => {
      img.onload = () => res()
      img.onerror = () => rej(new Error('SVG 渲染失败'))
      img.src = url
    })
    const canvas = document.createElement('canvas')
    const scale = 2
    canvas.width = 1000 * scale
    canvas.height = 700 * scale
    const ctx = canvas.getContext('2d')!
    ctx.fillStyle = '#fff'
    ctx.fillRect(0, 0, canvas.width, canvas.height)
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height)
    canvas.toBlob((blob) => {
      if (!blob) return
      const a = document.createElement('a')
      a.href = URL.createObjectURL(blob)
      a.download = `gmr_radar_${period}_${metric}_${stamp()}.png`
      a.click()
    }, 'image/png')
  }
  const exportSVG = () => {
    const svg = svgRef.current
    if (!svg) return
    const xml = new XMLSerializer().serializeToString(svg)
    const blob = new Blob([xml], { type: 'image/svg+xml;charset=utf-8' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `gmr_radar_${period}_${metric}_${stamp()}.svg`
    a.click()
  }

  const topList = useMemo(() => {
    const withData = allItems.filter((i) => i.has_data && i.value !== null)
    const sorted = [...withData].sort((a, b) => Number(b.value) - Number(a.value))
    return { top: sorted.slice(0, 5), bottom: sorted.slice(-5).reverse() }
  }, [allItems])

  const focusIds = useMemo(() => {
    const withData = [...items].filter((i) => i.has_data && i.value !== null).sort((a, b) => Number(b.value) - Number(a.value))
    return [...withData.slice(0, 5), ...withData.slice(-5)].map((i) => i.id)
  }, [items])

  const validCount = allItems.filter((i) => i.has_data).length
  const levelLabel = level === 'theme' ? '一级主题' : level === 'sub' ? '二级分类' : '核心产品'
  const reps = useMemo(() => {
    const list = [...(themeDetail?.products || [])]
    list.sort((a: any, b: any) => (Number(b.weight) || 0) - (Number(a.weight) || 0))
    return list.slice(0, 3)
  }, [themeDetail])
  const nodeByKey = useMemo(() => {
    const m: Record<string, any> = {}
    ;(relGraph?.nodes || []).forEach((n: any) => { m[n.key] = n })
    return m
  }, [relGraph])
  const structEdges = (relGraph?.edges || []).filter((e: any) => e.relation_group === 'structural').slice(0, 5)
  const statEdges = (relGraph?.edges || []).filter((e: any) => e.relation_group === 'statistical').slice(0, 3)

  const caption = `GLOBAL INDUSTRY RADAR · ${metricMeta.label}${metricMeta.unit ? `(${metricMeta.unit})` : ''} · 观察周期 ${period} · ${levelLabel}${level !== 'theme' && themeName ? ' · ' + themeName : ''}${asOf ? ' · 回放 ' + asOf : ''}`
  const currentThemeLink = level === 'theme' && selectedItem ? selectedItem.id : (themeId || '')

  return (
    <div className="mx-auto max-w-[1680px] px-3 py-3">
      <div className="flex flex-col gap-3 xl:flex-row">
        {/* 左侧主题筛选与选择 */}
        <aside className={`${sideOpen ? 'block' : 'hidden'} card w-full shrink-0 self-start p-3 xl:w-60 xl:block`}>
          <div className="mb-2 flex items-center justify-between">
            <span className="text-xs font-bold text-slate-500">主题选择</span>
            <button className="text-[10px] text-slate-400 hover:text-slate-700 xl:hidden" onClick={() => setSideOpen(false)}>收起</button>
          </div>
          <label className="mb-2 block">
            <span className="sr-only">搜索主题</span>
            <input
              className="input py-1 text-xs"
              placeholder="搜索主题名称 / 编号…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </label>
          <div className="mb-2 flex items-center justify-between text-xs">
            <span className="font-semibold text-slate-700">已选 {selectedCount}/{themeIds.length || 31}</span>
            <button className="text-[10px] text-blue-600 hover:underline" onClick={restoreDefault}>恢复默认</button>
          </div>
          <div className="mb-3 flex gap-1.5">
            <button className="btn btn-xs flex-1" onClick={selectAll}>全选</button>
            <button className="btn btn-xs flex-1" onClick={selectNone}>全不选</button>
          </div>
          <label className="label">市场筛选</label>
          <select value={market} onChange={(e) => setMarket(e.target.value)} className="input mb-3 py-1 text-xs">
            {MARKETS.map((m) => <option key={m.key} value={m.key}>{m.label}</option>)}
          </select>

          {level === 'theme' ? (
            <div className="max-h-[470px] space-y-1 overflow-y-auto pr-1">
              {/* 已选分组 */}
              <button
                className="flex w-full items-center justify-between rounded px-1 py-1 text-[11px] font-bold text-slate-500 hover:bg-slate-50"
                onClick={() => setGroupOpen((g) => ({ ...g, selected: !g.selected }))}
              >
                <span>{groupOpen.selected ? '▾' : '▸'} 已选主题（{checkedThemes.length}）</span>
              </button>
              {groupOpen.selected && checkedThemes.map((t) => {
                const st = statusOf(t.theme_id)
                return (
                  <div key={t.theme_id} className={`flex items-center gap-1 rounded-md px-1 py-1 text-xs hover:bg-slate-50 ${selectedId === t.theme_id ? 'bg-slate-100' : ''}`}>
                    <input
                      type="checkbox"
                      checked
                      onChange={() => toggleHidden(t.theme_id)}
                      className="h-3.5 w-3.5 accent-slate-900"
                      title="取消显示该主题"
                    />
                    <span className="w-3.5 text-center text-[11px] font-bold" style={{ color: st.color }} title={st.label}>{st.glyph}</span>
                    <button
                      className="flex-1 truncate text-left text-slate-700 hover:text-slate-900"
                      onClick={() => setSelectedId(t.theme_id)}
                      title={`${t.theme_name} · ${st.label}`}
                    >
                      {t.theme_name}
                    </button>
                    <span className="text-[10px] text-slate-400">{t.core_count}</span>
                  </div>
                )
              })}
              {/* 已隐藏分组 */}
              {uncheckedThemes.length > 0 && (
                <>
                  <button
                    className="mt-2 flex w-full items-center justify-between rounded px-1 py-1 text-[11px] font-bold text-slate-500 hover:bg-slate-50"
                    onClick={() => setGroupOpen((g) => ({ ...g, hidden: !g.hidden }))}
                  >
                    <span>{groupOpen.hidden ? '▾' : '▸'} 已隐藏（{uncheckedThemes.length}）</span>
                  </button>
                  {groupOpen.hidden && uncheckedThemes.map((t) => {
                    const st = statusOf(t.theme_id)
                    return (
                      <div key={t.theme_id} className="flex items-center gap-1 rounded-md px-1 py-1 text-xs text-slate-400 hover:bg-slate-50">
                        <input type="checkbox" checked={false} onChange={() => toggleHidden(t.theme_id)} className="h-3.5 w-3.5 accent-slate-900" title="显示该主题" />
                        <span className="w-3.5 text-center text-[11px]" style={{ color: st.color }}>{st.glyph}</span>
                        <button className="flex-1 truncate text-left hover:text-slate-700" onClick={() => toggleHidden(t.theme_id)} title={t.theme_name}>{t.theme_name}</button>
                        <span className="text-[10px]">{t.core_count}</span>
                      </div>
                    )
                  })}
                </>
              )}
              {!checkedThemes.length && !uncheckedThemes.length && <div className="py-4 text-center text-xs text-slate-400">无匹配主题</div>}
              <div className="mt-2 border-t border-slate-100 pt-2 text-[10px] leading-relaxed text-slate-400">
                状态标记：▲ 涨 · ▼ 跌 · ● 近零 · ◆ 异常 · ○ 缺失/不足（当前观察周期与指标）。选择自动保存，可一键恢复默认。
              </div>
            </div>
          ) : (
            <div className="space-y-1 text-xs text-slate-500">
              <div>当前：<b className="text-slate-800">{themeName}</b>（{themeId}）</div>
              {level === 'sub' && <div>展示 {items.length} 个二级分类</div>}
              {level === 'product' && <div>展示 {items.length} 个核心产品{subFilter ? `（${subName}）` : ''}</div>}
              <button className="btn btn-xs mt-2" onClick={goBackLevel}>← 返回上一级</button>
              <div className="mt-2 text-[10px] leading-relaxed text-slate-400">二级/产品视图下，左侧圆点仅表示该主题在雷达上的状态；请用顶部面包屑或右侧操作返回。</div>
            </div>
          )}
        </aside>

        {/* 中央区 */}
        <main className="min-w-0 flex-1">
          <div className="card mb-3 p-3">
            <div className="flex flex-wrap items-center gap-2">
              <button className="btn btn-xs" onClick={() => setSideOpen((v) => !v)}>{sideOpen ? '收起主题栏' : '主题选择'}</button>
              <button className="btn btn-xs" onClick={() => setRightOpen((v) => !v)}>{rightOpen ? '收起详情栏' : '展开详情栏'}</button>
              <div className="flex items-center gap-1 text-xs text-slate-500">
                <button
                  className={`rounded px-1.5 py-0.5 hover:bg-slate-100 ${level === 'theme' ? 'font-bold text-slate-900' : ''}`}
                  onClick={() => { setLevel('theme'); setThemeId(null); setSubFilter(null); setSelectedId(null) }}
                >
                  产业雷达
                </button>
                {level !== 'theme' && themeId && (
                  <>
                    <span>/</span>
                    <button
                      className={`rounded px-1.5 py-0.5 hover:bg-slate-100 ${level === 'sub' ? 'font-bold text-slate-900' : ''}`}
                      onClick={() => { setLevel('sub'); setSubFilter(null); setSelectedId(null) }}
                    >
                      {themeId} {themeName}
                    </button>
                  </>
                )}
                {level === 'product' && subFilter && (
                  <>
                    <span>/</span>
                    <span className="font-bold text-slate-900">{subName || subFilter}</span>
                  </>
                )}
                {level !== 'theme' && <button className="btn btn-xs ml-2" onClick={goBackLevel}>← 返回上一级</button>}
              </div>
              <div className="ml-auto flex flex-wrap items-center gap-1.5">
                <button className="btn btn-xs" onClick={exportSVG}>导出 SVG</button>
                <button className="btn btn-xs" onClick={exportPNG}>导出 PNG</button>
                <button className="btn btn-xs" onClick={resetView}>恢复默认视图</button>
              </div>
            </div>
            {simulated && (
              <div className="mt-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs font-medium text-amber-700">
                当前为模拟数据模式：以下雷达与数值均为程序模拟生成，不代表真实市场行情（可在右上角关闭；流动性观察不受影响）。
              </div>
            )}
          </div>

          {/* 观察设置（观察周期 / 回看方式 / 展示指标 / 高级设置） */}
          <div className="card mb-3 p-3 text-xs">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
              <span className="text-sm font-bold text-slate-700">观察设置</span>
              <div className="flex items-center gap-1.5" title="观察周期 = 每个回放点按多长的窗口计算指标，如 1W=截至该点前一周；回放时使用截至回放日的数据">
                <span className="whitespace-nowrap text-slate-500">观察周期</span>
                <div className="seg">
                  {PERIODS.map((p) => <button key={p} className={period === p ? 'active' : ''} onClick={() => setPeriod(p)}>{p}</button>)}
                </div>
              </div>
              <div className="flex items-center gap-1.5">
                <span className="whitespace-nowrap text-slate-500">展示指标</span>
                <div className="seg">
                  {METRICS.map((m) => <button key={m.key} className={metric === m.key ? 'active' : ''} onClick={() => setMetric(m.key)}>{m.label}</button>)}
                </div>
              </div>
              <button className="btn btn-xs ml-auto" onClick={() => setAdvancedOpen((v) => !v)}>{advancedOpen ? '收起高级设置 ▴' : '高级设置 ▾'}</button>
            </div>
            <div className="mt-1.5 text-[11px] text-slate-500">
              <b>{metricMeta.label}</b>{metricMeta.unit ? `（单位 ${metricMeta.unit}）` : ''}：{metricMeta.description}。
              观察周期与回看方式区别：<b>观察周期</b>决定每个点“算多长”（如 1W），<b>回看方式</b>决定“多久取一次快照”（按日/按周/按月）。
            </div>

            {advancedOpen && (
              <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg bg-slate-50 p-2">
                <div className="flex items-center gap-1.5">
                  <span className="text-slate-500">刻度</span>
                  <div className="seg">
                    <button className={scaleMode === 'fixed' ? 'active' : ''} onClick={() => setScale('fixed')}>固定</button>
                    <button className={scaleMode === 'auto' ? 'active' : ''} onClick={() => setScale('auto')}>自适应</button>
                  </div>
                </div>
                <div className="flex items-center gap-1.5">
                  <span className="text-slate-500">正负模式</span>
                  <div className="seg">
                    <button className={signMode === 'center_out' ? 'active' : ''} onClick={() => setSign('center_out')}>圆心向外</button>
                    <button className={signMode === 'bidirectional' ? 'active' : ''} onClick={() => setSign('bidirectional')}>双向极坐标</button>
                  </div>
                </div>
                <div className="flex items-center gap-1.5">
                  <span className="text-slate-500">轮廓范围</span>
                  <div className="seg">
                    <button className={showEnvelope ? 'active' : ''} onClick={() => setShowEnvelope(true)}>显示</button>
                    <button className={!showEnvelope ? 'active' : ''} onClick={() => setShowEnvelope(false)}>隐藏</button>
                  </div>
                </div>
                <span className="text-[10.5px] text-slate-400">正负模式与刻度保存为全局设置（影响默认显示）；超量程数据自动裁剪但真实值保留在悬停/明细中。</span>
              </div>
            )}

            <div className="mt-3 border-t border-slate-100 pt-2">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                <span className="whitespace-nowrap font-semibold text-slate-600">时间回放 · 回看方式</span>
                <div className="seg">
                  {(['day', 'week', 'month'] as const).map((g) => (
                    <button key={g} className={granularity === g ? 'active' : ''} onClick={() => changeGranularity(g)}>{TL_META[g].label}</button>
                  ))}
                </div>
                <label className="flex items-center gap-1 whitespace-nowrap text-slate-500">期数
                  <select className="input w-20 py-0.5 text-xs" value={timelineCount} onChange={(e) => { setTimelineCount(Number(e.target.value)); setAsOf(null) }}>
                    {TL_META[granularity].opts.map((n) => <option key={n} value={n}>{n} 期</option>)}
                  </select>
                </label>
                <div className="flex items-center gap-1">
                  <button className="btn btn-xs" disabled={currentIdx <= 0} onClick={() => stepTimeline(-1)}>◀ 前一期</button>
                  <button className="btn btn-xs" disabled={!timeline.length || currentIdx >= timeline.length - 1} onClick={() => stepTimeline(1)}>后一期 ▶</button>
                </div>
                {asOf ? (
                  <>
                    <span className="badge whitespace-nowrap border border-blue-200 bg-blue-50 text-blue-700">回放日期：{asOf}（统计区间 {rangeText}）</span>
                    <button className="btn btn-xs" onClick={() => setAsOf(null)}>回到最新</button>
                  </>
                ) : (
                  <span className="badge whitespace-nowrap border border-emerald-200 bg-emerald-50 text-emerald-700">最新一期{activePt ? `（${activePt.date}）` : ''}</span>
                )}
                <span className="ml-auto text-[11px] text-slate-500">
                  最新数据日期：<b className="text-slate-700">{latestDataDate || latestPoint?.date || '—'}</b>
                  {asOf ? <span> · 当前回放日期：<b className="text-blue-700">{asOf}</b>（区间 {rangeText}）</span> : null}
                </span>
              </div>
              <div className="relative mt-3 px-1 pb-1">
                <div className="absolute left-3 right-3 top-[7px] h-[2px] bg-slate-200" />
                <div className="relative flex items-start">
                  {timeline.map((pt: any, idx: number) => {
                    const isLatest = idx === timeline.length - 1
                    const active = asOf ? pt.date === asOf : isLatest
                    return (
                      <button
                        key={pt.date}
                        className="group relative flex flex-1 flex-col items-center"
                        onClick={() => setAsOf(isLatest ? null : pt.date)}
                        title={pt.title || `${pt.date}${pt.range?.length === 2 ? `（${pt.range[0]} ~ ${pt.range[1]}）` : ''}`}
                      >
                        <span className={`relative z-10 block h-4 w-4 rounded-full border-2 transition-colors ${active ? 'border-blue-600 bg-blue-600' : 'border-slate-300 bg-white group-hover:border-slate-500'}`} />
                        <span className={`mt-1 text-[11px] ${active ? 'font-bold text-slate-900' : 'text-slate-500'}`}>{pt.date}</span>
                        <span className="text-[10px] text-slate-400">
                          {granularity === 'day' ? '' : `第${pt.index}${granularity === 'week' ? '周' : '月'} · `}
                          {pt.range?.length === 2 ? `${pt.range[0].slice(5)}~${pt.range[1].slice(5)}` : ''}
                          {isLatest ? ' · 最新' : ''}
                        </span>
                      </button>
                    )
                  })}
                  {!timeline.length && <span className="py-1 text-[11px] text-slate-400">时间轴加载中…（节点为该期最后交易日）</span>}
                </div>
              </div>
              <div className="mt-1 text-[10.5px] text-slate-400">
                回放口径：先选观察周期（如 1W），再选回看方式（多久取一次快照）与期数；节点为各期最后交易日，非交易日无新数据、不生成独立节点；回放日期与最新数据日期分开展示。
              </div>
            </div>
          </div>

          <div className={radarFull ? 'fixed inset-0 z-[100] flex flex-col overflow-hidden bg-white p-3 sm:p-4' : 'card relative p-3'}>
            <button
              className="btn btn-xs absolute right-3 top-3 z-30 bg-white/95 shadow-sm"
              onClick={() => setRadarFull((v) => !v)}
              title={radarFull ? '退出全屏（Esc）' : '全屏查看雷达图'}
            >
              {radarFull ? '⤡ 退出全屏（Esc）' : '⤢ 全屏'}
            </button>
            {loading && <div className="absolute inset-0 z-20 flex items-center justify-center bg-white/60 text-sm text-slate-500">加载中…</div>}
            {error ? (
              <div className={`${radarFull ? 'flex-1' : 'h-[520px]'} flex flex-col items-center justify-center gap-2 text-sm text-red-600`}>
                <div>加载失败：{error}</div>
                <button className="btn btn-xs" onClick={() => setPeriod((p: string) => p)}>重试</button>
              </div>
            ) : (
              <RadarChart
                items={items}
                metric={metricMeta}
                signMode={signMode}
                scaleMode={scaleMode}
                colorUp={colorUp}
                colorDown={colorDown}
                selectedId={selectedId}
                onSelect={(it) => setSelectedId(it ? it.id : null)}
                onDoubleClick={handleDoubleClick}
                zoom={zoom}
                rotation={rotation}
                onZoomChange={setZoom}
                onRotationChange={setRotation}
                svgRef={svgRef}
                watermark={simulated}
                caption={caption}
                showEnvelope={showEnvelope}
                labelFocusIds={focusIds}
                fillHeight={radarFull}
                className={radarFull ? 'min-h-0 flex-1' : ''}
              />
            )}
            <div className="mt-1 flex shrink-0 flex-wrap items-center justify-between gap-1 px-1 text-[11px] text-slate-500">
              <span>共 {allItems.length} 个{levelLabel}、{validCount} 有效、{allItems.length - validCount} 缺失/过期{level === 'theme' ? `（已隐藏 ${allItems.length - items.length}）` : ''} · 形状+文字双通道：▲涨 ▼跌 ●近零 ◆异常 ○缺失</span>
              <span>缩放 {zoom.toFixed(2)}x · 旋转 {rotation}° · {asOf ? `回放 ${asOf}` : '最新一期'}</span>
            </div>
            <div className="mt-1 shrink-0 px-1 text-[10.5px] text-slate-400">
              提示：悬停射线查看详情 · 点击选中（标签优先显示选中/前后5名，其余弱化并可悬停查看）· 双击主题/产品进入详情页 · 滚轮缩放 · 拖动旋转
              {level === 'theme' && ' · 点击主题后可在右侧“展开二级分类”'}
            </div>
          </div>
        </main>

        {/* 右侧四区块 */}
        <aside className={`${rightOpen ? 'block' : 'hidden'} card w-full shrink-0 self-start p-4 xl:block xl:w-80`}>
          <div className="mb-2 flex items-center justify-between">
            <span className="text-xs font-bold uppercase tracking-wide text-slate-400">观察详情</span>
            <button className="text-[10px] text-slate-400 hover:text-slate-700 xl:hidden" onClick={() => setRightOpen(false)}>收起</button>
          </div>

          {/* 1. 表现前列 / 靠后 */}
          <div className="mb-3">
            <div className="mb-1 text-xs font-bold text-slate-600">① 表现前列 / 靠后（{period} · {metricMeta.label}）</div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <div className="mb-0.5 text-[10.5px] font-semibold text-slate-400">前列 Top5（点击选中）</div>
                {topList.top.map((it) => (
                  <button
                    key={it.id}
                    onClick={() => selectFromList(it.id)}
                    className={`flex w-full items-center justify-between rounded-md px-1.5 py-1 text-left text-[11px] hover:bg-slate-50 ${selectedId === it.id ? 'bg-slate-100 font-semibold' : ''}`}
                  >
                    <span className="truncate text-slate-700">{it.name}</span>
                    <span className="ml-1 shrink-0 font-semibold" style={{ color: Number(it.value) > 0 ? colorUp : Number(it.value) < 0 ? colorDown : '#64748B' }}>
                      {formatValue(it.value, metricMeta.unit)}
                    </span>
                  </button>
                ))}
              </div>
              <div>
                <div className="mb-0.5 text-[10.5px] font-semibold text-slate-400">靠后 Bottom5（点击选中）</div>
                {topList.bottom.map((it) => (
                  <button
                    key={it.id}
                    onClick={() => selectFromList(it.id)}
                    className={`flex w-full items-center justify-between rounded-md px-1.5 py-1 text-left text-[11px] hover:bg-slate-50 ${selectedId === it.id ? 'bg-slate-100 font-semibold' : ''}`}
                  >
                    <span className="truncate text-slate-700">{it.name}</span>
                    <span className="ml-1 shrink-0 font-semibold" style={{ color: Number(it.value) > 0 ? colorUp : Number(it.value) < 0 ? colorDown : '#64748B' }}>
                      {formatValue(it.value, metricMeta.unit)}
                    </span>
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* 2. 选中对象详情 */}
          <div className="mb-3 border-t border-slate-100 pt-2">
            <div className="mb-1 text-xs font-bold text-slate-600">② {level === 'theme' ? '选中主题' : level === 'sub' ? '选中二级分类' : '选中核心产品'}</div>
            {selectedItem ? (
              <div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-lg font-extrabold text-slate-900">{selectedItem.name}</span>
                  {selectedItem.ticker && <span className="text-xs text-slate-400">{selectedItem.ticker}</span>}
                  {selectedItem.is_proxy && <span className="badge badge-proxy">代理观察</span>}
                  {selectedItem.benchmark_flag && <span className="badge border border-blue-200 bg-blue-50 text-blue-600">基准</span>}
                </div>
                <div className="mt-1.5 flex items-baseline gap-2">
                  <span className="text-3xl font-extrabold" style={{ color: (selectedItem.value ?? 0) > 0 ? colorUp : (selectedItem.value ?? 0) < 0 ? colorDown : '#64748B' }}>
                    {formatValue(selectedItem.value, metricMeta.unit)}
                  </span>
                  <span className="text-xs text-slate-500">{metricMeta.label}（{period}）</span>
                </div>
                <div className="mt-2 space-y-1 text-xs text-slate-600">
                  <div className="flex items-center gap-2">
                    <span>状态：</span><StatusBadge status={selectedItem.status} />
                    {selectedItem.trend_label && selectedItem.trend_label !== selectedItem.status && <span className="text-slate-500">趋势：{selectedItem.trend_label}</span>}
                  </div>
                  {selectedItem.trend_score !== null && selectedItem.trend_score !== undefined && <div>趋势评分：<b>{Number(selectedItem.trend_score).toFixed(2)}</b></div>}
                  {selectedItem.coverage !== undefined && <div>覆盖率：<b>{Math.round((selectedItem.coverage || 0) * 100)}%</b></div>}
                  {selectedItem.product_count !== undefined && (
                    <div>核心产品数：<b>{selectedItem.product_count}</b>{selectedItem.extended_count ? <span className="text-slate-400">（扩展 {selectedItem.extended_count}）</span> : null}</div>
                  )}
                  {selectedItem.status_reason && <div className="text-[11px] text-slate-500">{selectedItem.status_reason}</div>}
                  {(selectedItem.notes || selectedItem.note) && <div className="rounded-md bg-slate-50 p-2 text-[11px] text-slate-500">{selectedItem.notes || selectedItem.note}</div>}
                </div>
                <div className="mt-2 flex flex-col gap-1.5">
                  {level === 'theme' && (
                    <>
                      <button className="btn btn-primary btn-xs" onClick={expandSelected}>展开二级分类 →</button>
                      <div className="flex gap-1.5">
                        <button className="btn btn-xs flex-1" onClick={() => navigate(`/themes/${selectedItem.id}`)}>进入主题详情页</button>
                        <button className="btn btn-xs flex-1" onClick={() => navigate(`/network?center=theme:${selectedItem.id}`)}>关联观察 →</button>
                      </div>
                    </>
                  )}
                  {level === 'sub' && (
                    <>
                      <button className="btn btn-primary btn-xs" onClick={expandSelected}>展开核心产品 →</button>
                      <button className="btn btn-xs" onClick={() => { setLevel('theme'); setThemeId(null); setSubFilter(null); setSelectedId(null) }}>← 返回主题视图</button>
                    </>
                  )}
                  {level === 'product' && (
                    <div className="flex gap-1.5">
                      <button className="btn btn-primary btn-xs flex-1" onClick={() => navigate(`/products/${selectedItem.id}`)}>进入产品详情页 →</button>
                      {themeId && <button className="btn btn-xs flex-1" onClick={() => navigate(`/network?center=theme:${themeId}`)}>关联观察 →</button>}
                    </div>
                  )}
                </div>
              </div>
            ) : (
              <p className="text-[11px] leading-relaxed text-slate-500">点击雷达射线或左侧主题列表选中对象；双击一级主题进入主题详情、双击产品进入产品详情。</p>
            )}
          </div>

          {/* 3. 代表产品 */}
          <div className="mb-3 border-t border-slate-100 pt-2">
            <div className="mb-1 text-xs font-bold text-slate-600">③ 代表产品</div>
            {level === 'theme' && selectedItem ? (
              themeDetail ? (
                <div className="space-y-1">
                  {reps.map((p: any) => (
                    <Link key={p.product_id} to={`/products/${p.product_id}`} className="block rounded-md border border-slate-100 px-2 py-1.5 text-[11px] hover:bg-slate-50">
                      <div className="flex items-center justify-between gap-1">
                        <span className="truncate font-semibold text-slate-800">{p.product_name} <span className="font-normal text-slate-400">{p.ticker}</span></span>
                        <span className="shrink-0 font-semibold" style={{ color: Number(p.value) > 0 ? colorUp : Number(p.value) < 0 ? colorDown : '#64748B' }}>
                          {p.value === null || p.value === undefined ? '—' : `${Number(p.value) >= 0 ? '+' : ''}${Number(p.value).toFixed(2)}%`}
                        </span>
                      </div>
                      <div className="mt-0.5 flex flex-wrap items-center gap-x-2 text-[10px] text-slate-500">
                        <span>权重 {p.weight ?? '—'}%</span>
                        {p.sub_theme_name && <span>{p.sub_theme_name}</span>}
                        <span>数据至 {p.latest_date || '—'}</span>
                        {p.is_proxy && <span className="text-orange-600">代理观察</span>}
                      </div>
                    </Link>
                  ))}
                  {!reps.length && <div className="text-[11px] text-slate-400">暂无核心产品</div>}
                  <div className="text-[10px] leading-relaxed text-slate-400">代表产品按权重取前 3；产品=可观察标的，区间涨跌为价格表现，不等同于产业景气改善。</div>
                  {asOf && <div className="rounded bg-blue-50/60 px-2 py-1 text-[10px] leading-relaxed text-blue-700">回放口径：代表产品与主题走势已按回放日 {asOf} 截断重算（按当前库历史重算，非冻结快照）。</div>}
                </div>
              ) : <div className="text-[11px] text-slate-400">加载代表产品中…</div>
            ) : level === 'product' && selectedItem ? (
              <div className="rounded-md border border-slate-100 px-2 py-1.5 text-[11px] text-slate-600">
                <div className="font-semibold text-slate-800">{selectedItem.name} <span className="font-normal text-slate-400">{selectedItem.ticker}</span></div>
                <div className="mt-0.5">所属主题：{themeName || selectedItem.theme_id} · 类型：{selectedItem.is_proxy ? '代理观察' : '核心产品'}{selectedItem.benchmark_flag ? ' · 基准' : ''}</div>
                <div className="mt-0.5">{selectedItem.notes || '暂无产品备注'}</div>
              </div>
            ) : (
              <div className="text-[11px] text-slate-400">选择一级主题后展示代表产品（名称/代码/权重/区间涨跌/数据时间）。</div>
            )}
          </div>

          {/* 4. 关联观察 */}
          <div className="mb-3 border-t border-slate-100 pt-2">
            <div className="mb-1 flex items-center justify-between">
              <span className="text-xs font-bold text-slate-600">④ 关联观察</span>
              <Link to={currentThemeLink ? `/network?center=theme:${currentThemeLink}` : '/network'} className="text-[11px] text-blue-600 hover:underline">在关联观察中查看 →</Link>
            </div>
            {level === 'theme' && selectedItem && relGraph ? (
              <div className="space-y-2 text-[11px]">
                <div>
                  <div className="mb-0.5 text-[10.5px] font-semibold text-slate-400">结构性关联（人工维护：上下游/成本/宏观敏感度）</div>
                  {structEdges.length ? structEdges.map((e: any) => {
                    const otherKey = e.source === `theme:${selectedItem.id}` ? e.target : e.source
                    const other = nodeByKey[otherKey]
                    return (
                      <Link key={e.id} to={`/network?center=theme:${selectedItem.id}`} className="flex items-center justify-between gap-1 rounded px-1.5 py-1 hover:bg-slate-50">
                        <span className="min-w-0 truncate text-slate-700">
                          <span className="badge mr-1 border border-blue-200 bg-blue-50 text-[10px] text-blue-700">{REL_LABEL[e.relation_type] || e.relation_type}</span>
                          {other?.name || otherKey}
                        </span>
                        <span className="shrink-0 text-[10px] text-slate-500">{e.label}</span>
                      </Link>
                    )
                  }) : <div className="text-slate-400">暂无维护的结构性关联</div>}
                </div>
                <div>
                  <div className="mb-0.5 text-[10.5px] font-semibold text-slate-400">统计相关（Pearson r · 近 {relGraph.window || 120} 交易日）</div>
                  {statEdges.length ? statEdges.map((e: any) => {
                    const otherKey = e.source === `theme:${selectedItem.id}` ? e.target : e.source
                    const other = nodeByKey[otherKey]
                    return (
                      <Link key={e.id} to={`/network?center=theme:${selectedItem.id}`} className="flex items-center justify-between gap-1 rounded px-1.5 py-1 hover:bg-slate-50">
                        <span className="min-w-0 truncate text-slate-700">
                          <span className="badge mr-1 border border-amber-200 bg-amber-50 text-[10px] text-amber-700">r={Number(e.pearson_r).toFixed(2)}</span>
                          {other?.name || otherKey}
                        </span>
                        <span className="shrink-0 text-[10px] text-slate-500">样本 {e.sample_size} · 至 {e.updated_at}</span>
                      </Link>
                    )
                  }) : <div className="text-slate-400">暂无显著统计相关（|r|≥0.25）</div>}
                </div>
                <div className="rounded bg-amber-50/60 px-2 py-1 text-[10px] leading-relaxed text-amber-800">
                  统计相关基于历史日收益计算，不代表因果关系；结构性关系为人工维护知识。相关资产/上下游/宏观敏感度完整网络见“关联网络”。
                </div>
              </div>
            ) : (
              <div className="text-[11px] leading-relaxed text-slate-400">
                {themeId ? <Link className="text-blue-600 hover:underline" to={`/network?center=theme:${themeId}`}>查看「{themeName}」的关联资产 / 上下游 / 宏观敏感度 / 历史统计相关 →</Link>
                  : '选择一级主题后展示关联资产、上下游、宏观敏感度与统计相关，并可跳转关联网络。'}
              </div>
            )}
          </div>

          <div className="border-t border-slate-100 pt-2 text-[10px] leading-relaxed text-slate-400">
            <div><b>术语：</b>主题=产业集合（非可交易标的）；产品=可观察/可交易标的；区间涨跌幅=价格表现，不代表经济景气度改善。</div>
            <div className="mt-1">指标口径：{metricMeta.label}{metricMeta.unit ? `（${metricMeta.unit}）` : ''} · 数据状态：{simulated ? '模拟数据' : '公开延迟源'} · 指标定义见“展示指标”提示。</div>
            <div className="mt-1">数据来源：新浪财经 / 东方财富（公开延迟源），仅供观察，不构成投资建议。</div>
          </div>
        </aside>
      </div>
    </div>
  )
}
