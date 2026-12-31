import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { apiGet } from '../api/client'
import AssetTreemap from '../components/dashboard/AssetTreemap'
import BreadthBars from '../components/dashboard/BreadthBars'
import CockpitGauge from '../components/dashboard/CockpitGauge'
import DivergenceCenter from '../components/dashboard/DivergenceCenter'
import IndustryHeatmap from '../components/dashboard/IndustryHeatmap'
import LayeredNetwork from '../components/dashboard/LayeredNetwork'
import RegionMap from '../components/dashboard/RegionMap'
import ReplayBar from '../components/ReplayBar'
import { useDataRefresh } from '../store/refresh'
import { useSettings } from '../store/settings'

const PERIODS = ['1D', '1W', '1M', '3M', '6M', '1Y']
const QUERY_KEY = 'gmr_cockpit_query'
const SCROLL_KEY = 'gmr_cockpit_scroll'
const LEVEL_COLOR: Record<string, { border: string; bg: string; text: string }> = {
  risk_on: { border: '#FCA5A5', bg: '#FEF2F2', text: '#B91C1C' },
  risk_off: { border: '#5EEAD4', bg: '#F0FDFA', text: '#0F766E' },
  cooling: { border: '#99F6E4', bg: '#F0FDFA', text: '#0F766E' },
  mixed: { border: '#C4B5FD', bg: '#F5F3FF', text: '#6D28D9' },
  flat: { border: '#CBD5E1', bg: '#F8FAFC', text: '#475569' },
  unknown: { border: '#CBD5E1', bg: '#F8FAFC', text: '#475569' },
}

function useModule<T = any>(url: string) {
  const dv = useDataRefresh((s) => s.version)
  const [tick, setTick] = useState(0)
  const [state, setState] = useState<{ data: T | null; loading: boolean; error: string | null }>({ data: null, loading: false, error: null })
  useEffect(() => {
    let alive = true
    setState((s) => ({ ...s, loading: true, error: null }))
    apiGet<T>(url)
      .then((d) => alive && setState({ data: d, loading: false, error: null }))
      .catch((e: any) => alive && setState((s) => ({ ...s, loading: false, error: e?.message || '加载失败' })))
    return () => { alive = false }
  }, [url, dv, tick])
  return { ...state, retry: () => setTick((x) => x + 1) }
}

function Deferred({ children, minHeight = 260 }: { children: React.ReactNode; minHeight?: number }) {
  const ref = useRef<HTMLDivElement>(null)
  const [show, setShow] = useState(false)
  useEffect(() => {
    if (show) return
    if (typeof IntersectionObserver === 'undefined') { setShow(true); return }
    const ob = new IntersectionObserver((entries) => {
      if (entries.some((en) => en.isIntersecting)) { setShow(true); ob.disconnect() }
    }, { rootMargin: '500px 0px' })
    if (ref.current) ob.observe(ref.current)
    return () => ob.disconnect()
  }, [show])
  return <div ref={ref} className="mb-3">{show ? children : <div className="card flex items-center justify-center text-xs text-slate-400" style={{ minHeight }}>向下滚动按需加载后续模块…</div>}</div>
}

export default function MarketDashboard() {
  const [sp, setSp] = useSearchParams()
  const { settings } = useSettings()
  const redUp = settings.color_scheme !== 'green_up'
  const colorUp = redUp ? '#E5484D' : '#12A594'
  const colorDown = redUp ? '#12A594' : '#E5484D'
  const dataVersion = useDataRefresh((s) => s.version)

  const period = sp.get('period') || '1W'
  const region = sp.get('region') || ''
  const classId = sp.get('class') || ''
  const theme = sp.get('theme') || ''
  const indicatorType = sp.get('itype') || ''
  const dataStatus = sp.get('dstatus') || 'all'
  const asOf = sp.get('as_of') || ''
  const asOfParam = asOf ? `&as_of=${encodeURIComponent(asOf)}` : ''
  const hasFilter = !!(region || classId || theme || indicatorType || dataStatus !== 'all')

  const setFilters = (patch: Record<string, string>) => {
    const cur: Record<string, string> = { period, region, class: classId, theme, itype: indicatorType, dstatus: dataStatus, as_of: asOf, ...patch }
    const q = new URLSearchParams()
    if (cur.period && cur.period !== '1W') q.set('period', cur.period)
    if (cur.as_of) q.set('as_of', cur.as_of)
    if (cur.region) q.set('region', cur.region)
    if (cur.class) q.set('class', cur.class)
    if (cur.theme) q.set('theme', cur.theme)
    if (cur.itype) q.set('itype', cur.itype)
    if (cur.dstatus && cur.dstatus !== 'all') q.set('dstatus', cur.dstatus)
    const qs = q.toString()
    try { sessionStorage.setItem(QUERY_KEY, qs) } catch { /* ignore */ }
    setSp(new URLSearchParams(qs), { replace: true })
  }
  const setAsOf = (v: string | null) => setFilters({ as_of: v || '' })
  const clearFilters = () => {
    const q = new URLSearchParams()
    if (period !== '1W') q.set('period', period)
    if (asOf) q.set('as_of', asOf)
    const qs = q.toString()
    try { sessionStorage.setItem(QUERY_KEY, qs) } catch { /* ignore */ }
    setSp(new URLSearchParams(qs), { replace: true })
  }
  const clearAll = () => {
    try { sessionStorage.removeItem(QUERY_KEY) } catch { /* ignore */ }
    setSp(new URLSearchParams(), { replace: true })
  }

  // 返回时恢复上次筛选/周期与滚动位置
  const restoredRef = useRef(false)
  useEffect(() => {
    if (restoredRef.current) return
    restoredRef.current = true
    if (!sp.toString()) {
      try {
        const saved = sessionStorage.getItem(QUERY_KEY)
        if (saved) setSp(new URLSearchParams(saved), { replace: true })
      } catch { /* ignore */ }
    }
  }, [sp, setSp])
  useEffect(() => () => {
    try { sessionStorage.setItem(SCROLL_KEY, String(window.scrollY)) } catch { /* ignore */ }
  }, [])

  const overview = useModule<any>(`/api/dashboard/overview?period=${period}${asOfParam}`)
  const meta = overview.data?.filters_meta || { periods: PERIODS, themes: [], asset_classes: [], regions: [], indicator_types: [], data_statuses: [] }

  const scrollRestored = useRef(false)
  useEffect(() => {
    if (!overview.data || scrollRestored.current) return
    scrollRestored.current = true
    const target = sp.get('scroll')
    if (target) {
      setTimeout(() => {
        const el = document.getElementById(`sec-${target}`)
        if (el) el.scrollIntoView({ block: 'start' })
      }, 500)
      return
    }
    try {
      const y = Number(sessionStorage.getItem(SCROLL_KEY) || '0')
      if (y > 0) setTimeout(() => window.scrollTo({ top: y }), 100)
    } catch { /* ignore */ }
  }, [overview.data, sp])

  const treemapQ = useMemo(() => {
    const q = new URLSearchParams({ period })
    if (region) q.set('region', region)
    if (classId) q.set('class_id', classId)
    if (indicatorType) q.set('indicator_type', indicatorType)
    if (dataStatus && dataStatus !== 'all') q.set('data_status', dataStatus)
    if (asOf) q.set('as_of', asOf)
    return q.toString()
  }, [period, region, classId, indicatorType, dataStatus, asOf])
  const treemap = useModule<any>(`/api/dashboard/treemap?${treemapQ}`)
  const regionQ = useMemo(() => {
    const q = new URLSearchParams({ period })
    if (region) q.set('region', region)
    if (asOf) q.set('as_of', asOf)
    return q.toString()
  }, [period, region, asOf])
  const regions = useModule<any>(`/api/dashboard/regions?${regionQ}`)
  const industryQ = useMemo(() => {
    const q = new URLSearchParams({ period })
    if (theme) q.set('theme', theme)
    if (asOf) q.set('as_of', asOf)
    return q.toString()
  }, [period, theme, asOf])
  const industry = useModule<any>(`/api/dashboard/industry-map?${industryQ}`)
  const divQ = useMemo(() => {
    const q = new URLSearchParams({ period })
    if (theme) q.set('theme', theme)
    if (region) q.set('region', region)
    if (asOf) q.set('as_of', asOf)
    return q.toString()
  }, [period, theme, region, asOf])
  const divergences = useModule<any>(`/api/dashboard/divergences?${divQ}`)
  const breadthQ = (region ? `period=${period}&region=${encodeURIComponent(region)}` : `period=${period}`) + asOfParam
  const breadth = useModule<any>(`/api/dashboard/breadth?${breadthQ}`)
  const liquidity = useModule<any>(`/api/liquidity/radar?period=${period === '6M' || period === '1Y' ? '3M' : period}${asOfParam}`)

  const summary = overview.data?.summary
  const overall = summary?.overall
  const style = overall ? (LEVEL_COLOR[overall.tone] || LEVEL_COLOR.unknown) : LEVEL_COLOR.unknown
  const activeFilterChips = useMemo(() => {
    const chips: Array<{ key: string; label: string; clear: () => void }> = []
    if (region) chips.push({ key: 'region', label: `地区：${region}`, clear: () => setFilters({ region: '' }) })
    if (classId) {
      const c = (meta.asset_classes || []).find((x: any) => x.id === classId)
      chips.push({ key: 'class', label: `资产大类：${c?.name || classId}`, clear: () => setFilters({ class: '' }) })
    }
    if (theme) {
      const t = (meta.themes || []).find((x: any) => x.id === theme)
      chips.push({ key: 'theme', label: `产业主题：${t?.name || theme}`, clear: () => setFilters({ theme: '' }) })
    }
    if (indicatorType) {
      const it = (meta.indicator_types || []).find((x: any) => x.id === indicatorType)
      chips.push({ key: 'itype', label: `指标类型：${it?.name || indicatorType}`, clear: () => setFilters({ itype: '' }) })
    }
    if (dataStatus !== 'all') {
      const ds = (meta.data_statuses || []).find((x: any) => x.id === dataStatus)
      chips.push({ key: 'dstatus', label: `数据状态：${ds?.name || dataStatus}`, clear: () => setFilters({ dstatus: 'all' }) })
    }
    return chips
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [region, classId, theme, indicatorType, dataStatus, meta])

  return (
    <div className="mx-auto max-w-[1680px] px-3 py-3">
      <ReplayBar asOf={asOf || null} onChange={setAsOf} />
      {/* 顶部标题与统一筛选 */}
      <div className="card mb-3 p-3">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-base font-extrabold text-slate-900">市场态势驾驶舱</h1>
          <span className="badge border border-slate-200 bg-slate-50 text-slate-600">独立可视化页面</span>
          <span className="text-[11px] text-slate-500">驾驶舱用于快速理解市场状态与强弱结构；文字结论见市场结论页。</span>
          <Link to="/" className="ml-auto text-xs text-blue-600 hover:underline">查看市场结论 →</Link>
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-2 text-xs">
          <div className="flex items-center gap-1.5">
            <span className="whitespace-nowrap text-slate-500">观察周期</span>
            <div className="seg">
              {PERIODS.map((p) => <button key={p} className={period === p ? 'active' : ''} onClick={() => setFilters({ period: p })}>{p}</button>)}
            </div>
          </div>
          <label className="flex items-center gap-1 whitespace-nowrap text-slate-500">市场区域
            <select className="input w-24 py-0.5 text-xs" value={region} onChange={(e) => setFilters({ region: e.target.value })}>
              <option value="">全部</option>
              {(meta.regions || []).map((r: string) => <option key={r} value={r}>{r}</option>)}
            </select>
          </label>
          <label className="flex items-center gap-1 whitespace-nowrap text-slate-500">资产大类
            <select className="input w-32 py-0.5 text-xs" value={classId} onChange={(e) => setFilters({ class: e.target.value })}>
              <option value="">全部</option>
              {(meta.asset_classes || []).map((c: any) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </label>
          <label className="flex items-center gap-1 whitespace-nowrap text-slate-500">产业主题
            <select className="input w-36 py-0.5 text-xs" value={theme} onChange={(e) => setFilters({ theme: e.target.value })}>
              <option value="">全部</option>
              {(meta.themes || []).map((t: any) => <option key={t.id} value={t.id}>{t.name}</option>)}
            </select>
          </label>
          <label className="flex items-center gap-1 whitespace-nowrap text-slate-500">指标类型
            <select className="input w-24 py-0.5 text-xs" value={indicatorType} onChange={(e) => setFilters({ itype: e.target.value })}>
              <option value="">全部</option>
              {(meta.indicator_types || []).map((t: any) => <option key={t.id} value={t.id}>{t.name}</option>)}
            </select>
          </label>
          <label className="flex items-center gap-1 whitespace-nowrap text-slate-500">数据状态
            <select className="input w-28 py-0.5 text-xs" value={dataStatus} onChange={(e) => setFilters({ dstatus: e.target.value })}>
              {(meta.data_statuses || [{ id: 'all', name: '全部' }]).map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </label>
          <button className="btn btn-xs" disabled={!hasFilter && period === '1W'} onClick={clearAll} title="清除全部筛选并恢复默认周期 1W">清除筛选</button>
        </div>
        {hasFilter && (
          <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[11px]">
            <span className="text-slate-500">当前筛选：</span>
            {activeFilterChips.map((c) => (
              <span key={c.key} className="inline-flex items-center gap-1 rounded-full border border-blue-200 bg-blue-50 px-2 py-0.5 text-blue-700">
                {c.label}
                <button className="hover:text-red-500" onClick={c.clear} title="移除该筛选">×</button>
              </span>
            ))}
            {period !== '1W' && <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-slate-600">周期：{period}</span>}
            <span className="text-slate-400">（筛选联动资产地图、区域地图、产业地图、关联网络与观察中心；整体状态按全球未筛选口径计算）</span>
          </div>
        )}
      </div>

      {/* 模块一：市场状态摘要 */}
      {overview.error ? (
        <div className="card mb-3 p-6 text-center text-sm text-red-600">
          市场状态摘要加载失败：{overview.error} <button className="btn btn-xs ml-2" onClick={overview.retry}>重试</button>
        </div>
      ) : !overview.data ? (
        <div className="card mb-3 animate-pulse p-6">
          <div className="h-4 w-40 rounded bg-slate-200" />
          <div className="mt-3 h-8 w-64 rounded bg-slate-200" />
          <div className="mt-3 h-3 w-full rounded bg-slate-100" />
        </div>
      ) : (
        <div className="card mb-3 overflow-hidden p-0">
          <div className="border-b p-4" style={{ borderColor: style.border, backgroundColor: style.bg }}>
            <div className="flex flex-wrap items-start gap-x-6 gap-y-3">
              <div className="min-w-[260px] flex-1">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">整体市场状态 · 观察周期 {period} · 规则化可解释（第1版规则）</div>
                <div className="mt-1 flex flex-wrap items-center gap-2">
                  <span className="text-2xl font-extrabold md:text-3xl" style={{ color: style.text }}>{overall.label}</span>
                  <span className="rounded-full border bg-white/80 px-2 py-0.5 text-[11px] font-mono text-slate-600">
                    规则得分 {overall.score >= 0 ? '+' : ''}{overall.score}（区间 {overall.score_range[0]}~{overall.score_range[1]}）
                  </span>
                  {overall.conflict && <span className="badge border border-violet-300 bg-white text-violet-700">方向信号冲突</span>}
                  {overview.loading && <span className="text-[11px] text-blue-600">更新中…</span>}
                </div>
                <div className="mt-1.5 max-w-2xl text-xs leading-relaxed text-slate-700">{overall.reason}</div>
                <div className="mt-1 text-[10.5px] text-slate-500">{overall.note}</div>
                <details className="mt-2 text-[11px] text-slate-600">
                  <summary className="cursor-pointer font-semibold text-slate-700">查看状态规则、信号权重与阈值（可复核）</summary>
                  <div className="mt-1 overflow-x-auto">
                    <table className="table-base w-full">
                      <thead><tr><th>维度</th><th>方向信号</th><th>权重</th><th>贡献</th><th>明细</th></tr></thead>
                      <tbody>
                        {overall.signals.map((s: any) => (
                          <tr key={s.dim_id}>
                            <td className="text-xs">{s.name}</td>
                            <td className="text-xs font-mono">{s.dir > 0 ? `+${s.dir}` : s.dir}</td>
                            <td className="text-xs">{s.weight}</td>
                            <td className="text-xs font-mono">{s.contribution >= 0 ? '+' : ''}{s.contribution}</td>
                            <td className="text-[11px] text-slate-500">{s.detail}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="mt-1 font-mono text-[10px] leading-relaxed text-slate-500">
                    阈值：{Object.entries(overall.thresholds).map(([k, v]) => `${k}=${v}`).join(' · ')}
                  </div>
                  <div className="mt-1 text-[10.5px] text-slate-500">判定：可用方向维度 &lt;3 → 信号混合/暂无法判断；正负信号权重均 ≥1.0 → 市场方向分化；score≥0.55 → 风险偏好改善；0.15≤score&lt;0.55 → 风险偏好改善（强度有限）；score≤-0.55 → 风险规避增强；-0.55&lt;score≤-0.15 → 风险偏好降温；|score|&lt;0.15 → 窄幅震荡。不同指标已先做语义方向转换，不做原始涨跌幅直接相加。</div>
                </details>
              </div>
              <div className="grid min-w-[280px] flex-1 grid-cols-1 gap-2 sm:grid-cols-3">
                {(overall.highlights || []).slice(0, 3).map((h: any, i: number) => (
                  <div key={i} className="rounded-lg border border-white/80 bg-white/80 p-2 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-slate-800">{h.name}</span>
                      <span className="font-mono text-[10px] text-slate-500">贡献 {h.contribution >= 0 ? '+' : ''}{h.contribution}</span>
                    </div>
                    <div className="mt-1 text-[11px] leading-relaxed text-slate-600">{h.detail}</div>
                  </div>
                ))}
                {!(overall.highlights || []).length && <div className="rounded-lg bg-white/80 p-2 text-xs text-slate-500 sm:col-span-3">方向性信号不足，暂无重点信号（不强行输出结论）。</div>}
              </div>
            </div>
            <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-slate-600">
              <span>数据截至：<b>{summary.observation_date || '—'}</b></span>
              <span>产业数据至：<b>{summary.industry_latest_date || '—'}</b></span>
              <span>资产观测至：<b>{summary.asset_latest_date || '—'}</b></span>
              <span>宏观最近报告日：<b>{summary.macro_latest_report_date || '—'}</b></span>
              <span>异常波动：<b>{summary.abnormal_count}</b> · 背离事件：<b>{summary.divergence_count}</b></span>
              {overall.strongest_dimension && <span>最强维度：<b>{overall.strongest_dimension.name}</b></span>}
              {overall.weakest_dimension && <span>最弱维度：<b>{overall.weakest_dimension.name}</b></span>}
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-slate-600">
              <span>数据完整度：</span>
              <div className="h-2 w-40 overflow-hidden rounded-full bg-white/80">
                <div className="h-full rounded-full bg-slate-700" style={{ width: `${Math.round((summary.data_completeness.pct || 0) * 100)}%` }} />
              </div>
              <span>
                资产标的 {summary.data_completeness.available}/{summary.data_completeness.total}（{Math.round((summary.data_completeness.pct || 0) * 100)}%）
                · 缺失 {summary.data_completeness.instruments_missing} · 代理指标 {summary.data_completeness.proxies_count} 个
                · 维度 {summary.data_completeness.dimensions_available}/{summary.data_completeness.dimensions_total}
              </span>
              <span className="text-slate-400">{summary.data_completeness.note}</span>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2 text-[10.5px] text-slate-500">
            <span>数据类型：{summary.data_type_note}</span>
            <span>页面定位：观察与关系分析界面，不自动给出投资结论、不预测、不给出买卖/仓位建议；缺失数据不编造。</span>
          </div>
        </div>
      )}

      {/* 模块二：六维市场状态仪表盘 */}
      <div id="sec-status" className="card mb-3 p-3">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-sm font-bold text-slate-800">全球市场状态总览（六维市场状态仪表盘）</h2>
          <span className="text-[11px] text-slate-500">六个维度围绕中心排列：全球股票 / 债券与利率 / 美元与外汇 / 大宗商品 / 全球流动性 / 市场波动与信用风险</span>
          <span className="badge border border-slate-200 bg-slate-50 text-slate-600">颜色语义：红=上涨/改善（仅价格类）· 绿=下跌/走弱（仅价格类）· 灰=窄幅/不足 · 橙=需核查 · 蓝=非价格中性</span>
        </div>
        {overview.data ? (
          <div className="mt-2">
            <CockpitGauge dims={overview.data.dimensions} period={period} colorUp={colorUp} colorDown={colorDown} />
          </div>
        ) : (
          <div className="py-10 text-center text-xs text-slate-400">等待整体状态数据…</div>
        )}
      </div>

      {/* 模块三：资产 Treemap */}
      <Deferred minHeight={460}>
        <div id="sec-assets" className="mb-3">
          <AssetTreemap data={treemap.data} loading={treemap.loading} error={treemap.error} redUp={redUp} colorUp={colorUp} colorDown={colorDown} onRetry={treemap.retry} />
        </div>
      </Deferred>

      {/* 模块四：区域分化 */}
      <Deferred minHeight={420}>
        <div id="sec-regions" className="mb-3">
          <RegionMap data={regions.data} loading={regions.loading} error={regions.error} redUp={redUp} colorUp={colorUp} colorDown={colorDown} onRetry={regions.retry} />
        </div>
      </Deferred>

      {/* 模块五：产业热力 */}
      <Deferred minHeight={320}>
        <div id="sec-industry" className="mb-3">
          <IndustryHeatmap data={industry.data} loading={industry.loading} error={industry.error} colorUp={colorUp} colorDown={colorDown} redUp={redUp} onRetry={industry.retry} />
        </div>
      </Deferred>

      {/* 模块九：广度 */}
      <Deferred minHeight={280}>
        <div id="sec-breadth" className="mb-3">
          <BreadthBars data={breadth.data} loading={breadth.loading} error={breadth.error} redUp={redUp} colorUp={colorUp} colorDown={colorDown} onRetry={breadth.retry} />
        </div>
      </Deferred>

      {/* 模块六：分层关联网络 */}
      <Deferred minHeight={420}>
        <div id="sec-network" className="mb-3">
          <LayeredNetwork period={period} theme={theme} classId={classId} region={region} colorUp={colorUp} colorDown={colorDown} redUp={redUp} asOf={asOf} />
        </div>
      </Deferred>

      {/* 模块七：异常与背离观察中心 */}
      <Deferred minHeight={300}>
        <div id="sec-divergence" className="mb-3">
          <DivergenceCenter data={divergences.data} loading={divergences.loading} error={divergences.error} colorUp={colorUp} colorDown={colorDown} redUp={redUp} onRetry={divergences.retry} />
        </div>
      </Deferred>

      {/* 模块八：流动性代理 */}
      <Deferred minHeight={180}>
        <div id="sec-liquidity" className="card mb-3 p-3">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-sm font-bold text-slate-800">资金流动性代理</h2>
            <span className="badge border border-amber-300 bg-amber-50 text-amber-800">不是真实资金净流入</span>
            <Link to="/liquidity" className="ml-auto text-xs text-blue-600 hover:underline">打开全球流动性环境 →</Link>
          </div>
          {liquidity.error ? (
            <div className="mt-2 text-xs text-red-600">流动性观察加载失败：{liquidity.error}</div>
          ) : !liquidity.data ? (
            <div className="mt-2 text-xs text-slate-400">加载流动性代理中…</div>
          ) : (
            <div className="mt-2 grid gap-2 md:grid-cols-3">
              {(liquidity.data.scopes || []).map((s: any) => (
                <div key={s.scope} className="rounded-lg border border-slate-200 p-3 text-xs">
                  <div className="text-slate-500">{s.name}</div>
                  <div className="mt-1 text-base font-bold text-slate-900">{s.state_label}</div>
                  <div className="mt-1 text-[11px] text-slate-500">有效指标 {s.valid_count} 个</div>
                </div>
              ))}
            </div>
          )}
          <p className="mt-2 text-[11px] text-slate-500">{liquidity.data?.disclaimer || '流动性代理，不是真实资金净流入。'}</p>
        </div>
      </Deferred>

      {/* 底部：数据质量与口径说明 */}
      <div className="mb-6 rounded-lg border border-slate-200 bg-white px-3 py-2 text-[11px] leading-relaxed text-slate-500">
        <div className="mb-1 flex flex-wrap items-center gap-x-4 gap-y-1 font-semibold text-slate-700">
          <span>数据质量、更新时间与口径说明</span>
          {overview.data && (
            <>
              <span>观测日：{summary.observation_date}</span>
              <span>产业：{summary.industry_latest_date}</span>
              <span>资产：{summary.asset_latest_date}</span>
              <span>宏观最近报告日：{summary.macro_latest_report_date}</span>
              <span>方法口径：市场状态规则与资产评分均为第1版</span>
            </>
          )}
        </div>
        <div><b>数据状态定义：</b>{Object.entries(overview.data?.status_defs || {}).map(([k, v]) => `${k}=${v}`).join(' · ')}。unavailable/pending/error 均不转换为 0。</div>
        <div><b>代理与口径：</b>{overview.data?.notes?.proxy_note} {overview.data?.notes?.macro_note}</div>
        <div><b>状态规则：</b>{overview.data?.notes?.global_filter_note} {overview.data?.notes?.divergence_note}</div>
        <div><b>资金流：</b>{overview.data?.notes?.flow_note} <b>关联关系：</b>结构性关系为人工维护假设，统计相关为历史日收益计算，二者均不代表因果。</div>
        <div className="mt-1 flex flex-wrap gap-3">
          <Link to="/" className="text-blue-600 hover:underline">市场结论</Link>
          <Link to="/fund-flows" className="text-blue-600 hover:underline">资金流动性</Link>
          <Link to="/industry" className="text-blue-600 hover:underline">产业雷达</Link>
          <Link to="/network" className="text-blue-600 hover:underline">关联观察</Link>
          <span>页面数据：市场态势驾驶舱各模块 · 资金流向与配置请见“资金流动性”页签</span>
        </div>
      </div>
      {dataVersion < 0 && <span />}
    </div>
  )
}
