import { useEffect, useMemo, useState } from 'react'
import type { CSSProperties } from 'react'
import { Link } from 'react-router-dom'
import { apiGet } from '../api/client'
import FlowTabs from '../components/FlowTabs'
import ReplayBar from '../components/ReplayBar'
import { useDataRefresh } from '../store/refresh'

function heatStyle(v: number | null | undefined, maxAbs: number): CSSProperties {
  if (v === null || v === undefined) return { background: '#F8FAFC', color: '#94A3B8', cursor: 'pointer' }
  const ratio = maxAbs > 0 ? Math.min(1, Math.abs(v) / maxAbs) : 0
  const alpha = 0.12 + 0.68 * ratio
  const dark = alpha > 0.45
  if (v > 0) return { background: `rgba(220,38,38,${alpha.toFixed(2)})`, color: dark ? '#fff' : '#7F1D1D', cursor: 'pointer' }
  if (v < 0) return { background: `rgba(13,148,136,${alpha.toFixed(2)})`, color: dark ? '#fff' : '#134E4A', cursor: 'pointer' }
  return { background: '#F1F5F9', color: '#475569', cursor: 'pointer' }
}

const PERIODS = ['1D', '1W', '1M', '3M', '6M', '1Y']
const MODES = [
  { key: 'flow', label: '估算净申购（乙级）' },
  { key: 'share', label: '份额变化（乙级）' },
  { key: 'aum', label: '季度规模变化（丙级）' },
]

function numColor(v: number | null | undefined) {
  if (v === null || v === undefined) return 'text-slate-400'
  if (v > 0) return 'text-red-600'
  if (v < 0) return 'text-teal-600'
  return 'text-slate-600'
}

function cellBg(v: number | null | undefined, hasData: boolean, maxAbs: number) {
  if (!hasData || v === null || v === undefined) return 'bg-slate-50 text-slate-400 border-slate-200'
  const ratio = maxAbs > 0 ? Math.min(1, Math.abs(v) / maxAbs) : 0
  if (v > 0) {
    if (ratio > 0.66) return 'bg-red-500 text-white border-red-600'
    if (ratio > 0.33) return 'bg-red-200 text-red-900 border-red-300'
    return 'bg-red-50 text-red-700 border-red-200'
  }
  if (v < 0) {
    if (ratio > 0.66) return 'bg-teal-600 text-white border-teal-700'
    if (ratio > 0.33) return 'bg-teal-200 text-teal-900 border-teal-300'
    return 'bg-teal-50 text-teal-700 border-teal-200'
  }
  return 'bg-white text-slate-600 border-slate-200'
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

export default function FundAllocation() {
  const [period, setPeriod] = useState('1W')
  const [asOf, setAsOf] = useState<string | null>(null)
  const [mode, setMode] = useState('flow')
  const [mx, setMx] = useState<any>(null)
  const [cellSel, setCellSel] = useState<{ region: string; asset: string } | null>(null)
  const [cell, setCell] = useState<any>(null)
  const [cellLoading, setCellLoading] = useState(false)
  const [ind, setInd] = useState<any>(null)
  const [heat, setHeat] = useState<any>(null)
  const [themeOpen, setThemeOpen] = useState<string | null>(null)
  const [themeDetail, setThemeDetail] = useState<any>(null)
  const [error, setError] = useState<string | null>(null)
  const version = useDataRefresh((s) => s.version)

  useEffect(() => {
    setError(null)
    setCellSel(null)
    setCell(null)
    const ao = asOf ? `&as_of=${encodeURIComponent(asOf)}` : ''
    Promise.all([
      apiGet(`/api/v2/fund-allocation/matrix?period=${period}&mode=${mode}${ao}`),
      apiGet(`/api/v2/industry-fund-flows/overview?period=${period}${ao}`),
      apiGet(`/api/v2/industry-fund-flows/heatmap?weeks=12${ao}`),
    ])
      .then(([a, b, h]) => { setMx(a); setInd(b); setHeat(h) })
      .catch((e: any) => setError(e?.message || '加载资金配置失败'))
  }, [period, mode, asOf, version])

  useEffect(() => {
    if (!cellSel) return
    setCellLoading(true)
    apiGet(`/api/v2/fund-allocation/cells?region=${encodeURIComponent(cellSel.region)}&asset_type=${encodeURIComponent(cellSel.asset)}&period=${period}${asOf ? `&as_of=${encodeURIComponent(asOf)}` : ''}`)
      .then(setCell)
      .catch(() => setCell(null))
      .finally(() => setCellLoading(false))
  }, [cellSel, period, asOf])

  useEffect(() => {
    if (!themeOpen) { setThemeDetail(null); return }
    apiGet(`/api/v2/industry-fund-flows/${themeOpen}?period=${period}${asOf ? `&as_of=${encodeURIComponent(asOf)}` : ''}`)
      .then(setThemeDetail)
      .catch(() => setThemeDetail(null))
  }, [themeOpen, period, asOf])

  const maxAbs = useMemo(() => {
    let m = 0
    for (const row of (mx?.rows || []) as any[]) {
      for (const c of row.cells || []) {
        if (c.has_data && typeof c.value === 'number') m = Math.max(m, Math.abs(c.value))
      }
    }
    return m
  }, [mx])

  const modeMeta = useMemo(() => ((mx?.modes || []) as any[]).find((m) => m.key === mode) || {}, [mx, mode])

  if (error) return <div className="mx-auto max-w-[1400px] px-4 py-6"><div className="card p-6 text-sm text-red-600">加载失败：{error}</div></div>
  if (!mx || !ind) return <div className="mx-auto max-w-[1400px] px-4 py-6 text-sm text-slate-500">加载中…</div>

  return (
    <div className="mx-auto max-w-[1400px] px-4 py-4">
      <FlowTabs />
      <ReplayBar asOf={asOf} onChange={setAsOf} />

      <div className="card mb-3 p-4">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-lg font-extrabold text-slate-900">全球资金配置</h1>
          <span className="badge border border-amber-300 bg-amber-50 text-amber-800">配置观察，不是真实托管数据</span>
          <span className="text-[11px] text-slate-500">窗口 {mx.window?.start || '—'} 至 {mx.window?.end || '—'}</span>
          <div className="ml-auto seg text-xs">
            {MODES.map((m) => <button key={m.key} className={mode === m.key ? 'active' : ''} onClick={() => setMode(m.key)}>{m.label}</button>)}
          </div>
          <div className="seg text-xs">
            {PERIODS.map((p) => <button key={p} className={period === p ? 'active' : ''} onClick={() => setPeriod(p)}>{p}</button>)}
          </div>
        </div>
        <p className="mt-2 text-xs leading-relaxed text-slate-600">
          {modeMeta.desc || ''}。颜色越深代表数值越大；缺失单元格显示“暂无可靠数据”，海外市场统一标注“待接入”。
          不同层级（乙级估算 / 丙级规模代理）不合并计算。
        </p>
      </div>

      {/* 热力矩阵 */}
      <div className="card mb-3 p-4">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-bold text-slate-800">地区 × 资产类别 配置矩阵</h2>
          <div className="flex items-center gap-2 text-[11px] text-slate-500">
            <span className="inline-block h-3 w-3 rounded-sm bg-red-500" /> 净流入
            <span className="inline-block h-3 w-3 rounded-sm bg-teal-500" /> 净流出
            <span className="inline-block h-3 w-3 rounded-sm border border-slate-200 bg-slate-50" /> 暂无可靠数据
            {mode === 'aum' && <span>· 最近披露期 {mx.aum_period_end || '—'}</span>}
          </div>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[760px] border-separate border-spacing-1 text-xs">
            <thead>
              <tr>
                <th className="w-28 text-left text-[11px] font-semibold text-slate-500">地区 \\ 资产</th>
                {(mx.cols || []).map((c: string) => (
                  <th key={c} className="text-center text-[11px] font-semibold text-slate-500">{c}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {((mx.rows || []) as any[]).map((row) => (
                <tr key={row.region}>
                  <td className="whitespace-nowrap pr-1 text-[12px] font-semibold text-slate-700">{row.region}</td>
                  {row.cells.map((c: any) => (
                    <td key={`${row.region}-${c.asset_type}`}>
                      <button
                        className={`h-14 w-full rounded-md border text-[12px] font-bold transition hover:opacity-80 ${cellBg(c.value, c.has_data, maxAbs)} ${
                          cellSel && cellSel.region === row.region && cellSel.asset === c.asset_type ? 'ring-2 ring-slate-900' : ''
                        }`}
                        title={c.has_data
                          ? `${row.region} · ${c.asset_type}｜${c.display}｜${c.entities} 只ETF｜${c.grade === 'C' ? '丙级·规模代理' : '乙级·估算'}`
                          : `${row.region} · ${c.asset_type}｜${c.reason}`}
                        onClick={() => setCellSel({ region: row.region, asset: c.asset_type })}
                      >
                        {c.has_data ? c.display : (c.reason || '暂无可靠数据')}
                        {c.has_data && <div className="text-[10px] font-normal opacity-80">{c.entities} 只ETF</div>}
                      </button>
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-[11px] text-slate-500">{mx.missing_note}</p>
      </div>

      {/* 单元格明细 */}
      {cellSel && (
        <div className="card mb-3 p-4">
          <div className="mb-2 flex items-center justify-between">
            <h2 className="text-sm font-bold text-slate-800">
              {cellSel.region} · {cellSel.asset} · 基金明细
              <span className="ml-2 text-[11px] font-normal text-slate-500">点击单位：{modeMeta.name}</span>
            </h2>
            <button className="btn btn-xs" onClick={() => { setCellSel(null); setCell(null) }}>收起</button>
          </div>
          {cellLoading && <div className="text-xs text-slate-400">加载中…</div>}
          {!cellLoading && cell && (
            cell.rows?.length ? (
              <div className="overflow-x-auto">
                <table className="table-base w-full text-xs">
                  <thead>
                    <tr>
                      <th>基金</th><th>代码</th><th>主题</th><th>估算净申购</th><th>份额变化（万份）</th><th>最新份额（万份）</th>
                      <th>规模（亿元）</th><th>季环比（亿元）</th><th>净值（收盘近似）</th><th>等级 / 方法</th><th>状态</th>
                    </tr>
                  </thead>
                  <tbody>
                    {cell.rows.map((r: any) => (
                      <tr key={r.entity_id}>
                        <td className="font-semibold text-slate-800">{r.name}</td>
                        <td>{r.code}</td>
                        <td>{r.theme_name || '—'}</td>
                        <td className={`font-bold ${numColor(r.net_flow_yi)}`}>{r.display || '—'}</td>
                        <td>{r.share_change_wan ?? '—'}</td>
                        <td>{r.shares_wan ?? '—'}<span className="text-slate-400">（{r.share_date || '—'}）</span></td>
                        <td>{r.aum_yi ?? '—'}</td>
                        <td className={numColor(r.aum_change_yi)}>{r.aum_change_yi ?? '—'}</td>
                        <td>{r.nav ?? '—'}<span className="text-slate-400">（{r.nav_date || '—'}）</span></td>
                        <td className="text-[11px] text-slate-500">{r.grade ? <><GradeBadge grade={r.grade} /> {r.method}</> : '—'}</td>
                        <td className="text-[11px]">{r.status === 'available' ? '正常可用' : '自接入日起累积'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p className="mt-1 text-[11px] text-slate-500">{cell.method_note}</p>
              </div>
            ) : (
              <div className="py-3 text-center text-xs text-slate-400">{cell.reason || '暂无可靠数据'}</div>
            )
          )}
        </div>
      )}

      {/* 产业资金轮动 */}
      <div className="card mb-3 p-4">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-bold text-slate-800">全球产业资金轮动（31个一级主题）</h2>
          <div className="flex flex-wrap gap-2 text-[11px] text-slate-500">
            <span>已映射 {ind.summary?.mapped ?? 0}/31</span>
            <span>· 有资金数据 {ind.summary?.with_flow ?? 0}</span>
            <span>· 观察状态：流入上涨=同步 / 流入下跌=背离 / 流出上涨=价格先行 / 流出下跌=同步走弱</span>
          </div>
        </div>
        <div className="overflow-x-auto">
          <table className="table-base w-full text-xs">
            <thead>
              <tr>
                <th>主题</th><th>估算净申购</th><th>份额变化（万份）</th><th>季度规模变化（亿元）</th>
                <th>价格表现</th><th>内部广度</th><th>观察状态</th><th>代表ETF</th>
              </tr>
            </thead>
            <tbody>
              {((ind.rows || []) as any[]).map((r) => (
                <tr key={r.theme_id}
                    className={`cursor-pointer hover:bg-slate-50 ${themeOpen === r.theme_id ? 'bg-slate-50' : ''}`}
                    onClick={() => setThemeOpen(themeOpen === r.theme_id ? null : r.theme_id)}>
                  <td className="font-semibold text-slate-800">{r.theme_name}<span className="ml-1 text-slate-400">{r.theme_id}</span></td>
                  <td className={`font-bold ${numColor(r.net_flow_yi)}`}>{r.display || '待接入'}</td>
                  <td>{r.share_change_wan ?? '—'}</td>
                  <td className={numColor(r.aum_change_yi)}>{r.aum_change_yi ?? '—'}</td>
                  <td>{r.price_text ?? '—'}</td>
                  <td className="text-slate-500">{r.breadth_text ?? '—'}</td>
                  <td>
                    <span className={`rounded px-1.5 py-0.5 text-[11px] ${
                      r.has_data ? 'bg-blue-50 text-blue-700' : 'bg-slate-100 text-slate-500'
                    }`}>{r.status}</span>
                    {r.status_note && <div className="text-[10px] text-slate-400">{r.status_note}</div>}
                  </td>
                  <td className="text-[11px] text-slate-500">{r.mapped_entities?.map((e: any) => e.name).join('、') || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-[11px] text-slate-500">{ind.region_note}</p>
      </div>

      {/* 产业资金流向热力榜（主题 × 周） */}
      {heat && (
        <div className="card mb-3 p-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-bold text-slate-800">产业资金流向热力榜（近 {heat.weeks?.length || 0} 周 · 周度估算净申购）</h2>
            <div className="flex items-center gap-2 text-[11px] text-slate-500">
              <span className="inline-block h-3 w-3 rounded-sm bg-red-500" /> 净申购
              <span className="inline-block h-3 w-3 rounded-sm bg-teal-500" /> 净赎回
              <span className="inline-block h-3 w-3 rounded-sm border border-slate-200 bg-slate-50" /> 该周无数据
              <GradeBadge grade={heat.grade} />
              <span>单位：亿元 · 点击色块看代表ETF明细</span>
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[960px] border-separate border-spacing-0.5 text-xs">
              <thead>
                <tr>
                  <th className="text-left text-[11px] font-semibold text-slate-500">主题 ＼ 周截止日</th>
                  {(heat.weeks || []).map((w: any) => (
                    <th key={w.key} className="text-center text-[10px] font-semibold text-slate-500" title={`${w.start} 至 ${w.end}`}>{w.label}</th>
                  ))}
                  <th className="text-center text-[10px] font-semibold text-slate-500">区间合计</th>
                </tr>
              </thead>
              <tbody>
                {((heat.rows || []) as any[]).map((r) => (
                  <tr key={r.theme_id} className={themeOpen === r.theme_id ? 'bg-slate-50' : ''}>
                    <td className="whitespace-nowrap pr-1 text-[12px] font-semibold text-slate-700">{r.theme_name}<span className="ml-1 text-slate-400">{r.theme_id}</span></td>
                    {(r.cells || []).map((v: number | null, i: number) => (
                      <td key={i} className="p-0">
                        <button
                          className="h-7 w-full rounded-sm px-1 text-center text-[11px] font-semibold"
                          style={heatStyle(v, heat.max_abs)}
                          title={`${r.theme_name}｜${heat.weeks[i].start} 至 ${heat.weeks[i].end}｜${v === null ? '该周无数据' : `${v >= 0 ? '+' : ''}${Number(v).toFixed(2)} 亿元`}｜点击查看代表ETF明细`}
                          onClick={() => setThemeOpen(themeOpen === r.theme_id ? null : r.theme_id)}
                        >
                          {v === null ? '—' : `${v >= 0 ? '+' : ''}${Number(v).toFixed(1)}`}
                        </button>
                      </td>
                    ))}
                    <td className={`whitespace-nowrap text-center text-[11px] font-bold ${numColor(r.total)}`}>
                      {r.total === null ? '—' : `${r.total >= 0 ? '+' : ''}${Number(r.total).toFixed(2)}`}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-2 text-[11px] text-slate-500">{heat.note}</p>
          {!!heat.unmapped_themes?.length && (
            <p className="mt-1 text-[11px] text-slate-400">未映射代表ETF（不进入热力榜）：{heat.unmapped_themes.map((t: any) => t.theme_name).join('、')}</p>
          )}
        </div>
      )}

      {/* 产业明细 */}
      {themeOpen && (
        <div className="card mb-3 p-4">
          <div className="mb-2 flex items-center justify-between">
            <h2 className="text-sm font-bold text-slate-800">
              {themeDetail?.theme_name || themeOpen} · 资金明细
            </h2>
            <div className="flex items-center gap-2">
              <Link to={`/themes/${themeOpen}`} className="text-xs text-blue-600 hover:underline">进入主题详情 →</Link>
              <button className="btn btn-xs" onClick={() => setThemeOpen(null)}>收起</button>
            </div>
          </div>
          {themeDetail?.price?.value_text && (
            <div className="mb-2 text-[11px] text-slate-500">
              主题价格表现 {themeDetail.price.value_text} · 内部广度 {themeDetail.price.breadth_text || '—'}
            </div>
          )}
          {themeDetail?.rows?.length ? (
            <div className="overflow-x-auto">
              <table className="table-base w-full text-xs">
                <thead>
                  <tr>
                    <th>代表ETF</th><th>代码</th><th>区域</th><th>估算净申购</th><th>份额变化（万份）</th>
                    <th>最新份额（万份）</th><th>规模（亿元）</th><th>净值（收盘近似）</th><th>状态</th>
                  </tr>
                </thead>
                <tbody>
                  {themeDetail.rows.map((r: any) => (
                    <tr key={r.entity_id}>
                      <td className="font-semibold text-slate-800">{r.name}</td>
                      <td>{r.code}</td>
                      <td>{r.region}</td>
                      <td className={`font-bold ${numColor(r.net_flow_yi)}`}>{r.display || '—'}</td>
                      <td>{r.share_change_wan ?? '—'}</td>
                      <td>{r.shares_wan ?? '—'}</td>
                      <td>{r.aum_yi ?? '—'}</td>
                      <td>{r.nav ?? '—'}</td>
                      <td className="text-[11px]">{r.status === 'available' ? '正常可用' : '自接入日起累积'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="py-3 text-center text-xs text-slate-400">该主题暂无代表ETF映射（待接入）</div>
          )}
          <p className="mt-1 text-[11px] text-slate-500">{themeDetail?.region_note}</p>
        </div>
      )}

      <div className="card p-4 text-[11px] leading-relaxed text-slate-500">
        <div className="mb-1 font-semibold text-slate-600">口径与限制</div>
        <div>· 乙级（估算净申购）= 份额变化 × 收盘价近似净值；丙级（季度规模变化）含净值涨跌影响，二者不合并。</div>
        <div>· 深市ETF份额自接入日起逐日累积，历史窗口不完整时以实际覆盖天数为准。</div>
        <div>· 海外市场暂无公开份额数据源，缺失单元格不填零、不显示为中性。</div>
        <div>· {ind.disclaimer}</div>
      </div>
    </div>
  )
}
