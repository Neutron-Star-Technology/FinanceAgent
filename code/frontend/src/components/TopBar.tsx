import { useEffect, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { apiGet, apiPost } from '../api/client'
import { useSettings } from '../store/settings'
import { useDataRefresh } from '../store/refresh'

const subTabs = [
  { to: '/', label: '市场结论', match: (p: string) => p === '/' },
  { to: '/dashboard', label: '市场态势驾驶舱', match: (p: string) => p.startsWith('/dashboard') },
  { to: '/fund-flows', label: '资金流动性', match: (p: string) => p.startsWith('/fund-flows') || p.startsWith('/fund-allocation') || p.startsWith('/liquidity') || p.startsWith('/asset-radar') },
  { to: '/industry', label: '产业雷达', match: (p: string) => p === '/industry' || p.startsWith('/themes/') || p.startsWith('/products/') },
  { to: '/network', label: '关联观察', match: (p: string) => p.startsWith('/network') },
  { to: '/review', label: '上证复盘', match: (p: string) => p.startsWith('/review') },
  { to: '/history', label: '历史趋势', match: (p: string) => p.startsWith('/history') },
]

const topNavs = [
  { to: '/', label: '全球市场雷达', match: (p: string) => subTabs.some((t) => t.match(p)) },
  { to: '/themes', label: '管理中心', match: (p: string) => p === '/themes' },
  { to: '/settings', label: '系统设置', match: (p: string) => p.startsWith('/settings') },
]

export default function TopBar() {
  const { settings, update } = useSettings()
  const simulated = settings.simulated_mode === 'true'
  const loc = useLocation()
  const bump = useDataRefresh((s) => s.bump)
  const [sync, setSync] = useState<any>({ running: false, processed: 0, total: 0, ok: 0, failed: 0 })
  const [lastDate, setLastDate] = useState('')
  const [dates, setDates] = useState<any>({})
  const [doneMsg, setDoneMsg] = useState('')
  const [doneErr, setDoneErr] = useState(false)
  const wasRunning = useRef(false)

  const loadLatest = () => {
    apiGet('/api/system/data-status')
      .then((d: any) => {
        setLastDate(d.latest_data_date || '')
        setDates({ industry: d.latest_industry_date || '', asset: d.latest_asset_date || '', markets: d.industry_market_dates || {}, macro: d.latest_macro_report_date || '' })
      })
      .catch(() => {})
  }
  const pollState = () => {
    apiGet('/api/system/sync-state')
      .then((st: any) => {
        setSync(st)
        if (st.running) {
          wasRunning.current = true
        } else if (wasRunning.current) {
          wasRunning.current = false
          bump()
          loadLatest()
          const ok = st.ok || 0
          const failed = st.failed || 0
          setDoneErr(failed > 0)
          setDoneMsg(failed > 0 ? `同步完成：成功 ${ok}，失败 ${failed}` : `数据已刷新（成功 ${ok}）`)
          setTimeout(() => setDoneMsg(''), 5000)
        }
      })
      .catch(() => {})
  }
  useEffect(() => {
    pollState()
    loadLatest()
    const t = setInterval(pollState, 1500)
    return () => clearInterval(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const onRefresh = async () => {
    try {
      const r: any = await apiPost('/api/system/sync')
      if (r && r.state) setSync(r.state)
      if (r && r.started) wasRunning.current = true
      setDoneMsg('')
    } catch (e: any) {
      setDoneErr(true)
      setDoneMsg(e?.message || '触发同步失败')
    }
  }

  const toggleSim = async () => {
    try {
      await update({ simulated_mode: simulated ? 'false' : 'true' })
    } catch (e: any) {
      alert(e?.message || '切换模拟模式失败')
    }
  }

  const path = loc.pathname
  const inRadarGroup = subTabs.some((t) => t.match(path))
  const activeSub = subTabs.find((t) => t.match(path))

  return (
    <header className="sticky top-0 z-40 border-b border-slate-200 bg-white/95 backdrop-blur">
      {/* 顶层页签 */}
      <div className="mx-auto flex max-w-[1680px] flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2 xl:h-14 xl:flex-nowrap xl:py-0">
        <Link to="/" className="flex shrink-0 items-center gap-2">
          <span className="inline-block h-7 w-7 rounded-full border-[5px] border-slate-900 border-t-red-500 border-r-transparent" />
          <div className="leading-tight">
            <div className="text-[13px] font-extrabold tracking-[0.14em] text-slate-900">GLOBAL MARKET RADAR</div>
            <div className="hidden text-[10px] text-slate-500 xl:block">全球金融市场波动与产业关联观察系统</div>
          </div>
        </Link>
        <nav className="flex items-center gap-1 text-[13px]">
          {topNavs.map((n) => {
            const active = n.match(path)
            return (
              <Link
                key={n.to}
                to={n.to}
                className={`whitespace-nowrap rounded-lg px-3 py-1.5 transition-colors ${
                  active ? 'bg-slate-900 font-semibold text-white' : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
                }`}
              >
                {n.label}
              </Link>
            )
          })}
        </nav>
        <div className="ml-auto flex flex-wrap items-center gap-2 text-xs xl:gap-3">
          {!simulated && (
            <button
              className="btn btn-xs"
              disabled={!!sync.running}
              onClick={onRefresh}
              title="立即从数据源同步最新行情/资产/宏观指标；完成后自动刷新当前页面数据"
            >
              {sync.running ? `同步中 ${sync.processed || 0}/${sync.total || 0}` : '↻ 刷新数据'}
            </button>
          )}
          {doneMsg && <span className={doneErr ? 'text-red-500' : 'text-emerald-600'}>{doneMsg}</span>}
          {simulated ? (
            <span className="badge badge-sim">模拟数据模式</span>
          ) : (
            <span
              className="badge badge-delay"
              title={`公开延迟数据源；各市场最新日期分别展示，不用单一最大日期掩盖 A 股。\n产业：A股 ${dates.markets?.cn || '—'} · 美股 ${dates.markets?.us || '—'} · 港股 ${dates.markets?.hk || '—'} · 全球品种 ${dates.markets?.global || '—'}\n资产观测至 ${dates.asset || '—'} · 宏观最近报告日 ${dates.macro || '—'} · 全站最大 ${lastDate || '—'}`}
            >
              真实数据 · 延迟源{dates.industry || lastDate ? ` · 产业至 ${dates.industry || lastDate}（A股 ${dates.markets?.cn || '—'}）` : ''}{dates.asset ? ` · 资产至 ${dates.asset}` : ''}
            </span>
          )}
          <button
            onClick={toggleSim}
            className={`relative inline-flex h-6 w-11 items-center rounded-full transition-colors ${simulated ? 'bg-amber-500' : 'bg-slate-300'}`}
            title={simulated ? '关闭模拟数据模式' : '开启模拟数据模式（演示/断网可用，仅作用于产业雷达与产品行情）'}
          >
            <span
              className={`inline-block h-4 w-4 transform rounded-full bg-white shadow transition-transform ${simulated ? 'translate-x-6' : 'translate-x-1'}`}
            />
          </button>
          <span className="text-slate-400">模拟开关</span>
        </div>
      </div>
      {/* 子页签：仅在全球市场雷达分组内显示 */}
      {inRadarGroup && (
        <div className="border-t border-slate-100 bg-slate-50/60">
          <div className="mx-auto flex max-w-[1680px] items-center gap-1 overflow-x-auto px-4 py-1.5 text-[13px]">
            <span className="mr-1 shrink-0 select-none text-[11px] font-semibold text-slate-400">全球市场雷达</span>
            <span className="mr-1 shrink-0 text-slate-300">/</span>
            {subTabs.map((t) => {
              const active = t === activeSub
              return (
                <Link
                  key={t.to}
                  to={t.to}
                  className={`whitespace-nowrap rounded-md px-2.5 py-1 transition-colors ${
                    active ? 'bg-slate-900 font-semibold text-white' : 'text-slate-600 hover:bg-slate-200/70 hover:text-slate-900'
                  }`}
                >
                  {t.label}
                </Link>
              )
            })}
          </div>
        </div>
      )}
    </header>
  )
}
