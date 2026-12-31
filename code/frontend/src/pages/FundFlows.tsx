import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { apiGet } from '../api/client'
import FlowMap, { MapCell } from '../components/FlowMap'
import FlowTabs from '../components/FlowTabs'
import ReplayBar from '../components/ReplayBar'
import { useDataRefresh } from '../store/refresh'

const PERIODS = ['1D', '1W', '1M', '3M', '6M', '1Y']
const ASSETS = ['股票', '债券', '商品', '货币']
const MAP_MODES = [
  { key: 'region', label: '区域之间' },
  { key: 'asset', label: '资产之间' },
  { key: 'industry', label: '产业之间' },
]

function numColor(v: number | null | undefined) {
  if (v === null || v === undefined) return 'text-slate-400'
  if (v > 0) return 'text-red-600'
  if (v < 0) return 'text-teal-600'
  return 'text-slate-600'
}

function GradeBadge({ grade }: { grade?: string | null }) {
  if (!grade) return null
  const map: Record<string, { label: string; cls: string }> = {
    A: { label: '甲级·真实流量', cls: 'border-green-300 bg-green-50 text-green-700' },
    B: { label: '乙级·流量估算', cls: 'border-blue-300 bg-blue-50 text-blue-700' },
    C: { label: '丙级·配置代理', cls: 'border-orange-300 bg-orange-50 text-orange-700' },
    D: { label: '丁级·活跃度代理', cls: 'border-slate-300 bg-slate-100 text-slate-600' },
  }
  const m = map[grade] || map.D
  return <span className={`badge border ${m.cls}`}>{m.label}</span>
}

export default function FundFlows() {
  const [period, setPeriod] = useState('1W')
  const [asOf, setAsOf] = useState<string | null>(null)
  const [ov, setOv] = useState<any>(null)
  const [rk, setRk] = useState<any>(null)
  const [ind, setInd] = useState<any>(null)
  const [mx, setMx] = useState<any>(null)
  const [q, setQ] = useState<any>(null)
  const [error, setError] = useState<string | null>(null)
  const [mapMode, setMapMode] = useState('region')
  const [assetSel, setAssetSel] = useState('股票')
  const [themeSel, setThemeSel] = useState('')
  const [themeDetail, setThemeDetail] = useState<any>(null)
  const version = useDataRefresh((s) => s.version)

  useEffect(() => {
    setError(null)
    const ao = asOf ? `&as_of=${encodeURIComponent(asOf)}` : ''
    Promise.all([
      apiGet(`/api/v2/fund-flows/overview?period=${period}${ao}`),
      apiGet(`/api/v2/fund-flows/rankings?period=${period}&kind=entity${ao}`),
      apiGet(`/api/v2/industry-fund-flows/overview?period=${period}${ao}`),
      apiGet(`/api/v2/fund-allocation/matrix?period=${period}&mode=flow${ao}`),
      apiGet('/api/v2/fund-data-quality'),
    ])
      .then(([a, b, c, m, d]) => { setOv(a); setRk(b); setInd(c); setMx(m); setQ(d) })
      .catch((e: any) => setError(e?.message || '加载资金流向失败'))
  }, [period, asOf, version])

  // 默认产业主题：第一个有资金数据的映射主题
  useEffect(() => {
    if (!ind || themeSel) return
    const first = ((ind.rows || []) as any[]).find((r) => r.has_data) || ((ind.rows || []) as any[]).find((r) => r.mapped_count)
    if (first) setThemeSel(first.theme_id)
  }, [ind, themeSel])

  useEffect(() => {
    if (!themeSel) { setThemeDetail(null); return }
    apiGet(`/api/v2/industry-fund-flows/${themeSel}?period=${period}${asOf ? `&as_of=${encodeURIComponent(asOf)}` : ''}`)
      .then(setThemeDetail)
      .catch(() => setThemeDetail(null))
  }, [themeSel, period, asOf])

  const rows = useMemo(() => ((rk?.rows || []) as any[]), [rk])
  const topIn = useMemo(() => rows.filter((r) => r.net_flow_yi > 0).slice(0, 5), [rows])
  const topOut = useMemo(() => {
    const neg = rows.filter((r) => r.net_flow_yi < 0)
    return neg.slice(Math.max(0, neg.length - 5)).reverse()
  }, [rows])

  const totalCard = useMemo(() => ((ov?.cards || []) as any[]).find((c) => c.key === 'total') || {}, [ov])
  const assetCards = useMemo(() => ((ov?.cards || []) as any[]).filter((c) => c.key !== 'total'), [ov])
  const coveredAssets = useMemo(() => assetCards.filter((c) => c.value_yi !== null && c.value_yi !== undefined), [assetCards])

  const configTiles = useMemo(() => {
    const stock = assetCards.find((c) => c.key === '股票') || {}
    const bond = assetCards.find((c) => c.key === '债券') || {}
    const goldRow = rows.find((r) => r.name.includes('黄金'))
    const crossRows = rows.filter((r) => r.region === '中国香港')
    const crossVal = crossRows.length ? crossRows.reduce((s, r) => s + (r.net_flow_yi || 0), 0) : null
    const tile = (name: string, v: number | null | undefined, count: number | undefined) => ({
      name, value: v ?? null,
      display: v === null || v === undefined ? '数据不足' : `${v >= 0 ? '+' : ''}${Number(v).toFixed(2)} 亿元`,
      sub: v === null || v === undefined ? '份额数据累积中' : (v > 0 ? 'ETF净申购' : v < 0 ? 'ETF净赎回' : '净申赎持平'),
      count: count ?? 0,
    })
    return [
      tile('股票基金', stock.value_yi, stock.entity_count),
      tile('债券基金', bond.value_yi, bond.entity_count),
      tile('黄金基金', goldRow?.net_flow_yi, goldRow ? 1 : 0),
      tile('跨境基金（中国香港）', crossVal, crossRows.length),
    ]
  }, [assetCards, rows])

  const indBars = useMemo(() => {
    const list = ((ind?.rows || []) as any[]).filter((r) => r.has_data)
    const sorted = [...list].sort((a, b) => Math.abs(b.net_flow_yi) - Math.abs(a.net_flow_yi)).slice(0, 8)
    const max = Math.max(1e-9, ...sorted.map((r) => Math.abs(r.net_flow_yi)))
    return { list: sorted, max }
  }, [ind])

  const themeOptions = useMemo(
    () => ((ind?.rows || []) as any[]).filter((r) => r.mapped_count > 0),
    [ind],
  )

  // ---- 地图单元格 ----
  const mapData = useMemo(() => {
    if (!ov) return { cells: {} as Record<string, MapCell>, maxAbs: 0, footnote: '' }
    const cells: Record<string, MapCell> = {}
    let maxAbs = 0
    if (mapMode === 'region') {
      for (const r of (ov.regions || []) as any[]) {
        if (r.status === 'available') {
          cells[r.region] = { value: r.net_flow_yi, display: r.display, status: 'available' }
          maxAbs = Math.max(maxAbs, Math.abs(r.net_flow_yi || 0))
        } else {
          cells[r.region] = { value: null, status: r.status === 'accumulating' ? 'accumulating' : 'not_supported', note: r.reason }
        }
      }
      return {
        cells, maxAbs,
        footnote: '示意地图（非精确地理边界）；全部资产合计的估算净申购，按资金去向市场着色；无双边资金流数据，不绘制方向箭头。',
      }
    }
    if (mapMode === 'asset') {
      for (const row of ((mx?.rows || []) as any[])) {
        const c = (row.cells || []).find((x: any) => x.asset_type === assetSel)
        if (!c) continue
        if (c.has_data) {
          cells[row.region] = { value: c.value, display: c.display, status: 'available' }
          maxAbs = Math.max(maxAbs, Math.abs(c.value || 0))
        } else {
          cells[row.region] = {
            value: null,
            status: row.region === '中国内地' || row.region === '中国香港' ? 'unavailable' : 'not_supported',
            note: c.reason,
          }
        }
      }
      return {
        cells, maxAbs,
        footnote: `示意地图（非精确地理边界）；当前资产类别：${assetSel}（乙级·估算净申购）；仅对有数据依据的市场着色，不绘制方向箭头。`,
      }
    }
    // industry 模式：按所选主题的明细汇总到资金去向市场
    const members: Record<string, any[]> = {}
    for (const r of ((themeDetail?.rows || []) as any[])) {
      (members[r.region] = members[r.region] || []).push(r)
    }
    for (const reg of Object.keys(members)) {
      const vals = members[reg].filter((x) => x.net_flow_yi !== null && x.net_flow_yi !== undefined)
      if (vals.length) {
        const v = vals.reduce((s, x) => s + x.net_flow_yi, 0)
        cells[reg] = { value: v, display: `${v >= 0 ? '+' : ''}${v.toFixed(2)} 亿元`, status: 'available' }
        maxAbs = Math.max(maxAbs, Math.abs(v))
      } else {
        cells[reg] = { value: null, status: 'accumulating', note: '代表ETF份额自接入日起累积' }
      }
    }
    for (const r of ((ov.regions || []) as any[])) {
      if (!cells[r.region]) {
        cells[r.region] = r.status === 'available'
          ? { value: null, status: 'unavailable', note: '该主题在此市场暂无代表ETF' }
          : { value: null, status: 'not_supported', note: '该主题在此市场暂无代表ETF（待接入）' }
      }
    }
    const tn = themeDetail?.theme_name || themeOptions.find((t: any) => t.theme_id === themeSel)?.theme_name || ''
    return {
      cells, maxAbs,
      footnote: `示意地图（非精确地理边界）；当前产业主题：${tn}（代表ETF估算净申购，乙级）；未覆盖市场显示待接入，不以其他区域数据替代。`,
    }
  }, [ov, mx, assetSel, mapMode, themeDetail, themeSel, themeOptions])

  if (error) return <div className="mx-auto max-w-[1400px] px-4 py-6"><div className="card p-6 text-sm text-red-600">加载失败：{error}</div></div>
  if (!ov || !rk || !ind) return <div className="mx-auto max-w-[1400px] px-4 py-6 text-sm text-slate-500">加载中…</div>

  const win = ov.window || {}
  const coverage = ov.coverage || {}
  const tv = totalCard.value_yi

  return (
    <div className="mx-auto max-w-[1400px] px-4 py-4">
      <FlowTabs />
      <ReplayBar asOf={asOf} onChange={setAsOf} />

      <div className="card mb-3 p-4">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-lg font-extrabold text-slate-900">全球资金流向中心</h1>
          <span className="badge border border-blue-300 bg-blue-50 text-blue-700">资金从哪里来 · 流向哪里 · 流动了多少</span>
          <span className="text-[11px] text-slate-500">统计窗口 {win.start || '—'} 至 {win.end || '—'}（{win.days || 0} 个交易日）</span>
          <div className="ml-auto seg text-xs">
            {PERIODS.map((p) => <button key={p} className={period === p ? 'active' : ''} onClick={() => setPeriod(p)}>{p}</button>)}
          </div>
        </div>
        <p className="mt-2 text-xs leading-relaxed text-slate-600">
          本页只汇总“口径一致”的流量：当前可确认口径为中国沪深ETF的申赎估算（乙级）。
          美国、欧洲、日本等海外市场暂无公开份额数据源，一律标注“待接入”，不用成交额或涨跌推断资金流向。
        </p>
      </div>

      {/* 顶部两个大数字 */}
      <div className="mb-3 grid gap-3 lg:grid-cols-12">
        <div className="card p-4 lg:col-span-8">
          <div className="flex items-center justify-between gap-2">
            <div className="text-xs font-semibold text-slate-500">可确认净申购（中国ETF口径 · 按指定统计范围）</div>
            <GradeBadge grade="B" />
          </div>
          <div className={`mt-1 text-3xl font-extrabold ${numColor(tv)}`}>{totalCard.display || '数据不足'}</div>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-slate-500">
            <span>环比上一窗口 {totalCard.change_yi === null || totalCard.change_yi === undefined ? '—' : `${totalCard.change_yi >= 0 ? '+' : ''}${Number(totalCard.change_yi).toFixed(2)} 亿元`}</span>
            <span>纳入 {totalCard.entity_count ?? 0} 只ETF</span>
            <span>沪市最新 {coverage.sse_latest || '—'} · 深市最新 {coverage.szse_latest || '—'}</span>
            <span>观察池 {coverage.pool_size ?? 0} 只 · 有份额 {coverage.with_share ?? 0} 只</span>
          </div>
        </div>
        <div className="card p-4 lg:col-span-4">
          <div className="text-xs font-semibold text-slate-500">覆盖资产类别（有可用流量数据）</div>
          <div className="mt-1 text-3xl font-extrabold text-slate-800">{coveredAssets.length} 类</div>
          <div className="mt-2 text-[11px] text-slate-500">
            已覆盖：{coveredAssets.map((c) => c.key).join('、') || '—'}
            {coveredAssets.length < 4 && <>；未覆盖：{ASSETS.filter((a) => !coveredAssets.some((c) => c.key === a)).join('、')}（份额数据累积中）</>}
          </div>
        </div>
      </div>

      {/* 资金流向（来源 | 去向，不连线） */}
      <div className="card mb-3 p-4">
        <div className="mb-2 flex items-center justify-between">
          <h2 className="text-sm font-bold text-slate-800">资金流向</h2>
          <span className="text-[11px] text-slate-400">尚未取得经查证的双边资金流数据，左右两侧不建立一一对应关系</span>
        </div>
        <div className="grid gap-3 md:grid-cols-[1fr_56px_1fr]">
          <div>
            <div className="mb-1 flex items-center justify-between text-xs font-bold text-teal-700">
              <span>资金来源（净赎回前列）</span><span className="font-normal text-slate-400">流出方</span>
            </div>
            {topOut.length === 0 && <div className="rounded-lg bg-slate-50 py-4 text-center text-xs text-slate-400">当前窗口暂无可确认净流出</div>}
            {topOut.map((r) => (
              <div key={r.entity_id} className="mb-1 flex items-center justify-between gap-2 rounded-lg border border-slate-100 bg-slate-50 px-2 py-1.5 text-xs">
                <div className="min-w-0">
                  <div className="truncate font-semibold text-slate-800">{r.name}</div>
                  <div className="truncate text-[10px] text-slate-400">{r.code} · {r.region}{r.theme_name ? ` · ${r.theme_name}` : ''}</div>
                </div>
                <div className="shrink-0 font-bold text-teal-600">{r.display}</div>
              </div>
            ))}
          </div>
          <div className="flex flex-col items-center justify-center text-slate-400">
            <div className="text-xl">⇄</div>
            <div className="mt-1 text-center text-[10px] leading-tight">待双边<br />数据</div>
          </div>
          <div>
            <div className="mb-1 flex items-center justify-between text-xs font-bold text-red-700">
              <span>资金去向（净申购前列）</span><span className="font-normal text-slate-400">流入方</span>
            </div>
            {topIn.length === 0 && <div className="rounded-lg bg-slate-50 py-4 text-center text-xs text-slate-400">当前窗口暂无可确认净流入</div>}
            {topIn.map((r) => (
              <div key={r.entity_id} className="mb-1 flex items-center justify-between gap-2 rounded-lg border border-slate-100 bg-slate-50 px-2 py-1.5 text-xs">
                <div className="min-w-0">
                  <div className="truncate font-semibold text-slate-800">{r.name}</div>
                  <div className="truncate text-[10px] text-slate-400">{r.code} · {r.region}{r.theme_name ? ` · ${r.theme_name}` : ''}</div>
                </div>
                <div className="shrink-0 font-bold text-red-600">{r.display}</div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* 资金配置变化（四宫格） */}
      <div className="card mb-3 p-4">
        <div className="mb-2 flex items-center justify-between">
          <h2 className="text-sm font-bold text-slate-800">资金配置变化</h2>
          <Link to="/fund-allocation" className="text-xs text-blue-600 hover:underline">打开配置矩阵 →</Link>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {configTiles.map((t) => (
            <div key={t.name} className="rounded-xl border border-slate-200 p-3">
              <div className="text-xs font-semibold text-slate-500">{t.name}</div>
              <div className={`mt-1 text-2xl font-extrabold ${numColor(t.value)}`}>{t.display}</div>
              <div className="mt-1 text-[11px] text-slate-500">{t.sub}{t.count ? ` · 纳入 ${t.count} 只ETF` : ''}</div>
            </div>
          ))}
        </div>
        <p className="mt-2 text-[11px] text-slate-500">红=净申购，绿=净赎回；均为乙级估算（份额变化×收盘价近似净值），不与丙级季度规模变化混算；货币类份额数据累积中。</p>
      </div>

      {/* 示意世界地图 + 模式切换 */}
      <div className="card mb-3 p-4">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-sm font-bold text-slate-800">全球资金流向地图</h2>
          <span className="badge border border-orange-200 bg-orange-50 text-orange-700">示意地图 · 仅着色不画箭头</span>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            {mapMode === 'asset' && (
              <div className="seg text-xs">
                {ASSETS.map((a) => <button key={a} className={assetSel === a ? 'active' : ''} onClick={() => setAssetSel(a)}>{a}</button>)}
              </div>
            )}
            {mapMode === 'industry' && (
              <select className="rounded border border-slate-300 px-2 py-1 text-xs" value={themeSel} onChange={(e) => setThemeSel(e.target.value)}>
                {themeOptions.map((r: any) => (
                  <option key={r.theme_id} value={r.theme_id}>{r.theme_name}{r.has_data ? '' : '（累积中）'}</option>
                ))}
              </select>
            )}
            <div className="seg text-xs">
              {MAP_MODES.map((m) => <button key={m.key} className={mapMode === m.key ? 'active' : ''} onClick={() => setMapMode(m.key)}>{m.label}</button>)}
            </div>
          </div>
        </div>
        <FlowMap cells={mapData.cells} maxAbs={mapData.maxAbs} footnote={mapData.footnote} />
      </div>

      {/* 产业资金轮动（条形榜） */}
      <div className="card mb-3 p-4">
        <div className="mb-2 flex items-center justify-between">
          <h2 className="text-sm font-bold text-slate-800">产业资金轮动（31个一级产业主题）</h2>
          <Link to="/fund-allocation" className="text-xs text-blue-600 hover:underline">查看完整轮动表与周度热力榜 →</Link>
        </div>
        <div className="mb-2 flex flex-wrap gap-2 text-[11px] text-slate-500">
          <span>已映射代表ETF {ind.summary?.mapped ?? 0}/31 个主题</span>
          <span>· 有资金数据 {ind.summary?.with_flow ?? 0} 个</span>
          <span>· 净流入 {ind.summary?.inflow_themes ?? 0} 个 / 净流出 {ind.summary?.outflow_themes ?? 0} 个</span>
          <span>· 未映射主题显示“待接入”，不以其他数据顶替</span>
        </div>
        {indBars.list.length === 0 && <div className="py-4 text-center text-xs text-slate-400">产业资金数据累积中</div>}
        {indBars.list.map((r: any) => {
          const w = Math.min(100, (Math.abs(r.net_flow_yi) / indBars.max) * 100)
          return (
            <div key={r.theme_id} className="mb-2">
              <div className="flex items-center gap-2 text-xs">
                <span className="w-32 shrink-0 truncate font-semibold text-slate-700">{r.theme_name}</span>
                <div className="h-2.5 flex-1 rounded bg-slate-100">
                  <div className={`h-2.5 rounded ${r.net_flow_yi >= 0 ? 'bg-red-500' : 'bg-teal-500'}`} style={{ width: `${Math.max(w, 1.5)}%` }} />
                </div>
                <span className={`w-24 shrink-0 text-right font-bold ${numColor(r.net_flow_yi)}`}>{r.display}</span>
                <span className="hidden w-40 shrink-0 truncate text-[10px] text-slate-400 md:inline">{r.status}</span>
              </div>
            </div>
          )
        })}
      </div>

      {/* 数据质量 */}
      <div className="card p-4">
        <h2 className="mb-2 text-sm font-bold text-slate-800">数据来源、可信度与覆盖</h2>
        <div className="mb-2 grid gap-2 md:grid-cols-2">
          {((q?.sources || []) as any[]).map((s) => (
            <div key={s.source_id} className="rounded-lg border border-slate-200 p-2 text-[11px] text-slate-600">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-slate-700">{s.name}</span>
                <GradeBadge grade={s.grade} />
              </div>
              <div className="mt-1">{s.frequency} · 最新 {s.latest || '—'} · 记录 {s.rows} 条</div>
              <div className="mt-0.5 text-slate-400">{s.note}</div>
            </div>
          ))}
        </div>
        <div className="mb-2 flex flex-wrap gap-3 text-[11px] text-slate-500">
          <span>观察池 {coverage.pool_size ?? 0} 只ETF</span>
          <span>有份额数据 {coverage.with_share ?? 0} 只</span>
          <span>有申赎估算 {coverage.with_flow ?? 0} 只</span>
          <span>沪市最新 {coverage.sse_latest || '—'}</span>
          <span>深市最新 {coverage.szse_latest || '—'}</span>
          <span>季度规模最新期 {coverage.aum_latest || '—'}</span>
          <span>待接入市场 {((q?.pending_regions || []) as any[]).map((r) => r.region).join('、')}</span>
        </div>
        <div className="flex flex-wrap gap-2">
          {Object.entries(ov.grade_meta || {}).map(([k, v]: any) => (
            <span key={k} className="text-[11px] text-slate-500"><GradeBadge grade={k} /> {v.name}：{v.desc}</span>
          ))}
        </div>
        <p className="mt-2 text-[11px] text-slate-500">口径：{ov.method_note}</p>
        <p className="mt-1 text-[11px] text-slate-500">{ov.disclaimer}</p>
      </div>
    </div>
  )
}
