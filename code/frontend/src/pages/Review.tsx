import { useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { apiGet, apiPost } from '../api/client'
import { useDataRefresh } from '../store/refresh'
import { useSettings } from '../store/settings'

const STATUS_STYLE: Record<string, string> = {
  complete: 'border-emerald-300 bg-emerald-50 text-emerald-700',
  partial: 'border-amber-300 bg-amber-50 text-amber-800',
  no_data: 'border-red-300 bg-red-50 text-red-700',
}

function signMeta(v: number | null | undefined, redUp: boolean) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return { text: '—', color: '#64748B', glyph: '' }
  const n = Number(v)
  if (Math.abs(n) < 1e-9) return { text: '0.00%', color: '#64748B', glyph: '●' }
  const up = n > 0
  // 用颜色 + 形状/箭头双通道，不单独依赖颜色
  return { text: `${up ? '+' : ''}${n.toFixed(2)}%`, color: up === redUp ? '#E5484D' : '#12A594', glyph: up ? '▲' : '▼' }
}

function ptsText(v: number | null | undefined) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '—'
  const n = Number(v)
  return `${n >= 0 ? '+' : ''}${n.toFixed(2)}`
}

export default function Review() {
  const [sp, setSp] = useSearchParams()
  const dateParam = sp.get('date') || ''
  const { settings } = useSettings()
  const redUp = settings.color_scheme !== 'green_up'
  const dataVersion = useDataRefresh((s) => s.version)
  const [data, setData] = useState<any>(null)
  const [calendar, setCalendar] = useState<any>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [msg, setMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null)
  const [busy, setBusy] = useState('')
  const abortRef = useRef<AbortController | null>(null)

  const load = (date: string) => {
    abortRef.current?.abort()
    const ctrl = new AbortController()
    abortRef.current = ctrl
    setLoading(true)
    setError(null)
    const url = date ? `/api/review/daily?trade_date=${encodeURIComponent(date)}` : '/api/review/daily'
    apiGet<any>(url, { signal: ctrl.signal })
      .then((d) => { if (!ctrl.signal.aborted) setData(d) })
      .catch((e: any) => {
        if (ctrl.signal.aborted || e?.name === 'AbortError') return
        setError(e?.message || '加载复盘数据失败')
      })
      .finally(() => { if (!ctrl.signal.aborted) setLoading(false) })
  }

  const loadCalendar = () => apiGet<any>('/api/review/calendar?limit=120').then(setCalendar).catch(() => {})

  useEffect(() => {
    loadCalendar()
    return () => abortRef.current?.abort()
  }, [dataVersion])
  useEffect(() => {
    load(dateParam)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dateParam, dataVersion])

  const goDate = (d: string | null) => {
    setMsg(null)
    if (d) setSp({ date: d }); else setSp({})
  }
  const datesDesc: string[] = calendar?.dates_desc || []
  const currentDate: string = data?.trade_date || dateParam || ''
  const idx = datesDesc.indexOf(currentDate)
  const prevDate = idx >= 0 && idx + 1 < datesDesc.length ? datesDesc[idx + 1] : null
  const nextDate = idx > 0 ? datesDesc[idx - 1] : null
  const weekAgo = idx >= 0 && idx + 5 < datesDesc.length ? datesDesc[idx + 5] : null
  const monthAgo = idx >= 0 && idx + 20 < datesDesc.length ? datesDesc[idx + 20] : null
  const latestDate = calendar?.latest || null

  const doSync = async () => {
    setBusy('sync')
    setMsg(null)
    try {
      const r: any = await apiPost('/api/review/sync')
      setMsg({ type: r.failed ? 'err' : 'ok', text: `复盘指数同步：成功 ${r.ok}，失败 ${r.failed}，最新交易日 ${r.latest_trade_date || '—'}` })
      loadCalendar()
      load(dateParam)
    } catch (e: any) {
      setMsg({ type: 'err', text: e?.message || '同步失败' })
    } finally {
      setBusy('')
    }
  }

  const doFreeze = async () => {
    if (!currentDate) return
    if (!window.confirm(`确认冻结 ${currentDate} 为不可变复盘快照？冻结后该交易日结果不会因后续行情修订或规则升级而改写。`)) return
    setBusy('freeze')
    setMsg(null)
    try {
      const r: any = await apiPost('/api/review/snapshot/freeze', { trade_date: currentDate })
      setMsg({ type: r.ok ? 'ok' : 'err', text: r.ok ? (r.already_frozen ? '该交易日已有冻结快照，保持不变。' : `已冻结快照：v${r.version} · ${String(r.payload_hash || '').slice(0, 12)}`) : (r.message || '冻结失败') })
      load(dateParam)
    } catch (e: any) {
      setMsg({ type: 'err', text: e?.message || '冻结失败' })
    } finally {
      setBusy('')
    }
  }

  const q = data?.quality || {}
  const snap = data?.snapshot || {}
  const hl = data?.headline
  const hlSign = useMemo(() => signMeta(hl?.pct_chg, redUp), [hl, redUp])
  const isNonTrading = data?.status === 'non_trading_day'
  const isEmpty = data?.status === 'empty'

  return (
    <div className="mx-auto max-w-[1480px] px-3 py-3">
      {/* 标题与日期条 */}
      <div className="card mb-3 p-3">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-base font-extrabold text-slate-900">上证指数每日复盘</h1>
          <span className="badge border border-slate-200 bg-slate-50 text-slate-600">A股复盘 · MVP（指数总览与质量骨架）</span>
          <span className="badge border border-amber-200 bg-amber-50 text-amber-800">公开延迟源 · 仅供观察</span>
          <span className="text-[11px] text-slate-500">当前仅接入上证与 8 只对照指数；全市场广度/成交额/消息板块/情绪/推演未接入，不以旧产业样本代替。</span>
          <div className="ml-auto flex flex-wrap items-center gap-2 text-xs">
            <button className="btn btn-xs" disabled={busy === 'sync' || loading} onClick={doSync}>{busy === 'sync' ? '同步中…' : '同步复盘指数'}</button>
          </div>
        </div>

        <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
          <span className="whitespace-nowrap text-slate-500">交易日期（全页唯一）</span>
          <input type="date" className="input w-36 py-1 text-xs" value={currentDate || ''} onChange={(e) => goDate(e.target.value || null)} />
          <button className="btn btn-xs" disabled={!prevDate} onClick={() => goDate(prevDate)} title={prevDate || ''}>◀ 上一交易日</button>
          <button className="btn btn-xs" disabled={!nextDate} onClick={() => goDate(nextDate)} title={nextDate || ''}>下一交易日 ▶</button>
          <button className="btn btn-xs" disabled={!latestDate} onClick={() => goDate(null)}>最近交易日{latestDate ? `（${latestDate}）` : ''}</button>
          <span className="mx-1 text-slate-300">|</span>
          <button className="btn btn-xs" disabled={!weekAgo} onClick={() => goDate(weekAgo)} title={weekAgo || ''}>近一周</button>
          <button className="btn btn-xs" disabled={!monthAgo} onClick={() => goDate(monthAgo)} title={monthAgo || ''}>近一月</button>
          {loading && <span className="text-blue-500">加载中…</span>}
        </div>
      </div>

      {msg && (
        <div className={`mb-3 rounded-lg border px-3 py-2 text-xs ${msg.type === 'ok' ? 'border-emerald-200 bg-emerald-50 text-emerald-700' : 'border-red-200 bg-red-50 text-red-700'}`}>
          {msg.text} <button className="float-right text-xs opacity-60" onClick={() => setMsg(null)}>关闭</button>
        </div>
      )}
      {error && <div className="card mb-3 p-4 text-sm text-red-600">加载失败：{error} <button className="btn btn-xs ml-2" onClick={() => load(dateParam)}>重试</button></div>}

      {data && isEmpty && (
        <div className="card mb-3 p-6 text-center text-sm text-slate-600">
          {data.message}
          <div className="mt-3"><button className="btn btn-xs btn-primary" disabled={busy === 'sync'} onClick={doSync}>{busy === 'sync' ? '同步中…' : '立即同步复盘指数'}</button></div>
        </div>
      )}

      {data && isNonTrading && (
        <div className="card mb-3 border-amber-200 bg-amber-50/70 p-4">
          <div className="text-sm font-bold text-amber-900">非交易日：{data.trade_date}</div>
          <div className="mt-1 text-xs text-amber-800">{data.message}</div>
          <div className="mt-3 flex flex-wrap gap-2 text-xs">
            {data.nearest_previous && <button className="btn btn-xs" onClick={() => goDate(data.nearest_previous)}>上一交易日 {data.nearest_previous}</button>}
            {data.nearest_next && <button className="btn btn-xs" onClick={() => goDate(data.nearest_next)}>下一交易日 {data.nearest_next}</button>}
            <button className="btn btn-xs btn-primary" onClick={() => goDate(data.nearest_trade_date)}>跳转最近交易日 {data.nearest_trade_date}</button>
          </div>
          <div className="mt-2 text-[11px] text-amber-700">非交易日不生成复盘结论、不填充 0；请在交易日查看。</div>
        </div>
      )}

      {data && data.status === 'ok' && (
        <>
          {/* 质量与快照状态条 */}
          <div className="card mb-3 p-3 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-bold text-slate-700">数据状态</span>
              <span className={`badge border ${STATUS_STYLE[q.status] || 'border-slate-200 bg-slate-50 text-slate-600'}`}>
                {q.status_label || q.status}（{q.valid_indices}/{q.total_indices} 指数）
              </span>
              {q.missing_indices?.length > 0 && <span className="badge border border-red-200 bg-red-50 text-red-700">缺失：{q.missing_indices.join('、')}</span>}
              <span className="text-slate-500">来源：{(q.sources || []).join(' / ') || '—'} · 采集时间：{q.collected_at || '—'}</span>
              <span className={`badge border ${snap.frozen ? 'border-blue-300 bg-blue-50 text-blue-700' : 'border-slate-200 bg-slate-50 text-slate-600'}`}>
                {snap.frozen ? `已冻结快照 v${snap.version} · ${String(snap.payload_hash || '').slice(0, 12)}` : '未冻结（即时计算口径）'}
              </span>
              {!snap.frozen && (
                <button className="btn btn-xs btn-primary ml-auto" disabled={busy === 'freeze'} onClick={doFreeze}>
                  {busy === 'freeze' ? '冻结中…' : '冻结当日快照'}
                </button>
              )}
            </div>
            <div className="mt-1 text-[11px] text-slate-500">
              {snap.note} {q.source_note}
            </div>
          </div>

          {/* 上证指数总览 + 对照指数 */}
          <div className="mb-3 grid gap-3 xl:grid-cols-3">
            <div className="card p-4 xl:col-span-1">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-bold text-slate-800">{hl?.name || '上证指数'} <span className="font-mono text-[11px] text-slate-400">{hl?.code}</span></h2>
                <span className="text-[11px] text-slate-500">{data.trade_date}</span>
              </div>
              {hl?.has_data ? (
                <>
                  <div className="mt-2 flex flex-wrap items-baseline gap-2">
                    <span className="text-3xl font-extrabold" style={{ color: hlSign.color }}>{Number(hl.close).toFixed(2)}</span>
                    <span className="text-base font-bold" style={{ color: hlSign.color }}>{hlSign.glyph} {ptsText(hl.change_points)}</span>
                    <span className="text-base font-bold" style={{ color: hlSign.color }}>{hlSign.text}</span>
                  </div>
                  <div className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1 text-xs text-slate-600 sm:grid-cols-3">
                    <div>今开：<b>{hl.open ?? '—'}</b></div>
                    <div>最高：<b>{hl.high ?? '—'}</b></div>
                    <div>最低：<b>{hl.low ?? '—'}</b></div>
                    <div>昨收：<b>{hl.prev_close ?? '—'}</b></div>
                    <div>振幅：<b>{hl.amplitude === null || hl.amplitude === undefined ? '—' : `${hl.amplitude}%`}</b></div>
                    <div>方向：<b>{hl.direction === 'up' ? '▲ 上涨' : hl.direction === 'down' ? '▼ 下跌' : '● 平'}</b></div>
                  </div>
                  <div className="mt-2 text-[11px] text-slate-500">
                    成交量：{hl.volume ?? '—'} · 成交额：{hl.amount !== null && hl.amount !== undefined ? hl.amount : '数据源未提供（不按 0 处理）'}
                  </div>
                  <div className="mt-1 text-[10.5px] text-slate-400">来源 {hl.source_id} · 采集 {hl.collected_at || '—'} · 状态 {hl.data_status}</div>
                </>
              ) : (
                <div className="mt-4 rounded-lg border border-dashed border-slate-300 bg-slate-50 p-4 text-center text-xs text-slate-500">上证指数当日数据缺失（不显示为 0）</div>
              )}
            </div>

            <div className="card overflow-x-auto p-4 xl:col-span-2">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-bold text-slate-800">对照指数表现（{data.trade_date}）</h2>
                <span className="text-[11px] text-slate-500">涨跌点/幅/振幅均按前一交易日收盘计算；不含全市场个股广度</span>
              </div>
              <table className="table-base w-full">
                <thead><tr><th>指数</th><th>收盘</th><th>涨跌点</th><th>涨跌幅</th><th>振幅</th><th>状态</th></tr></thead>
                <tbody>
                  {(data.compare_indices || []).map((x: any) => {
                    const s = signMeta(x.pct_chg, redUp)
                    return (
                      <tr key={x.code}>
                        <td><span className="font-semibold text-slate-800">{x.name}</span> <span className="font-mono text-[10px] text-slate-400">{x.code}</span></td>
                        <td>{x.has_data ? Number(x.close).toFixed(2) : '—'}</td>
                        <td style={{ color: s.color }}>{x.has_data ? `${s.glyph} ${ptsText(x.change_points)}` : '—'}</td>
                        <td style={{ color: s.color }} className="font-semibold">{x.has_data ? s.text : '—'}</td>
                        <td>{x.amplitude === null || x.amplitude === undefined ? '—' : `${x.amplitude}%`}</td>
                        <td className="text-xs text-slate-500">{x.has_data ? (x.data_status === 'delayed' ? '延迟源' : x.data_status) : '缺失'}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* 待接入模块 */}
          <div className="card mb-3 p-3">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-bold text-slate-800">复盘模块（当前未接入，明确占位不编造）</h2>
              <span className="text-[11px] text-slate-500">以下模块需独立数据源/口径确认后建设；不会用现有产业主题、ETF 样本广度或流动性代理冒充。</span>
            </div>
            <div className="mt-2 grid gap-2 md:grid-cols-2 xl:grid-cols-4">
              {(data.pending_modules || []).map((m: any) => (
                <div key={m.id} className="rounded-lg border border-dashed border-slate-300 bg-slate-50/60 p-2.5 text-xs">
                  <div className="flex items-center justify-between gap-1">
                    <span className="font-bold text-slate-700">{m.name}</span>
                    <span className="badge border border-slate-200 bg-white text-slate-500">{m.status === 'disabled' ? '未启用' : '待接入'}</span>
                  </div>
                  <div className="mt-1 text-[11px] leading-relaxed text-slate-500">{m.reason}</div>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-[11px] leading-relaxed text-slate-500">
            {(data.notes || []).map((n: string, i: number) => <div key={i}>· {n}</div>)}
            <div className="mt-1 font-semibold text-slate-600">{data.disclaimer} 规则版本：{data.rule_version}</div>
          </div>
        </>
      )}
    </div>
  )
}
