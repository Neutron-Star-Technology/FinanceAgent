import { Link, useLocation } from 'react-router-dom'

const tabs = [
  { to: '/fund-flows', label: '全球资金流向', match: (p: string) => p.startsWith('/fund-flows') },
  { to: '/fund-allocation', label: '全球资金配置', match: (p: string) => p.startsWith('/fund-allocation') },
  { to: '/liquidity', label: '全球流动性环境', match: (p: string) => p.startsWith('/liquidity') || p.startsWith('/asset-radar') },
]

export default function FlowTabs() {
  const loc = useLocation()
  return (
    <div className="mb-3 flex flex-wrap items-center gap-2">
      {tabs.map((t) => (
        <Link
          key={t.to}
          to={t.to}
          className={`rounded-full border px-3 py-1 text-xs font-semibold transition ${
            t.match(loc.pathname)
              ? 'border-slate-900 bg-slate-900 text-white'
              : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
          }`}
        >
          {t.label}
        </Link>
      ))}
      <span className="ml-2 text-[11px] text-slate-400">资金流动性 · 三个观察口径：流向 / 配置 / 环境</span>
    </div>
  )
}
