import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'

function retTint(v: number | null | undefined, colorUp: string, colorDown: string): string {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '#E2E8F0'
  const n = Number(v)
  const base = n >= 0 ? colorUp : colorDown
  const h = base.replace('#', '')
  const rgb = [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)]
  const f = 0.1 + 0.62 * Math.min(1, Math.abs(n) / 4.5)
  const mix = rgb.map((c) => Math.round(255 + (c - 255) * f))
  return `rgb(${mix[0]},${mix[1]},${mix[2]})`
}

export default function IndustryHeatmap({ data, loading, error, colorUp, colorDown, redUp, onRetry }: {
  data: any; loading?: boolean; error?: string | null; colorUp: string; colorDown: string; redUp: boolean; onRetry?: () => void
}) {
  const [q, setQ] = useState('')
  const [onlyFlag, setOnlyFlag] = useState(false)
  const themes = data?.themes || []
  const list = useMemo(() => {
    let arr = themes
    if (q.trim()) {
      const s = q.trim().toLowerCase()
      arr = arr.filter((t: any) => t.theme_name.toLowerCase().includes(s) || t.theme_id.toLowerCase().includes(s))
    }
    if (onlyFlag) arr = arr.filter((t: any) => t.breadth_flag)
    return arr
  }, [themes, q, onlyFlag])

  return (
    <div className="card p-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-bold text-slate-800">中国产业强弱地图（31 个一级主题热力矩阵）</h2>
        <span className="badge border border-slate-200 bg-slate-50 text-slate-600">颜色=主题加权涨跌幅</span>
        <span className="text-[11px] text-slate-500">每格展示：主题 / 涨跌幅 / 核心产品涨跌数 / 内部广度 / 数据完整度；面积统一，不暗示产业规模</span>
        <div className="ml-auto flex flex-wrap items-center gap-2 text-xs">
          <input className="input w-36 py-0.5 text-xs" placeholder="筛选主题…" value={q} onChange={(e) => setQ(e.target.value)} />
          <label className="flex items-center gap-1 text-slate-600">
            <input type="checkbox" checked={onlyFlag} onChange={(e) => setOnlyFlag(e.target.checked)} className="accent-slate-900" /> 仅广度背离标记
          </label>
          <button className="btn btn-xs" onClick={() => { setQ(''); setOnlyFlag(false); onRetry?.() }} title="仅重置本模块（主题搜索/广度标记）">重置本模块</button>
        </div>
      </div>

      <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
        <span className="inline-flex items-center gap-1">
          <span className="inline-block h-2.5 w-8 rounded" style={{ background: `linear-gradient(90deg, ${colorDown} 0%, #F1F5F9 50%, ${colorUp} 100%)` }} />
          <span>{redUp ? '绿=下跌' : '红=下跌'} · 灰=近零 · {redUp ? '红=上涨' : '绿=上涨'}</span>
        </span>
        <span>◆ = 内部广度偏弱/下跌集中或权重拖累（主题加权方向与核心产品广度不一致）</span>
        {data?.summary && <span>共 {data.summary.total} 个主题 · 有效 {data.summary.valid} · 上涨 {data.summary.up} / 下跌 {data.summary.down} · 广度标记 {data.summary.flags}</span>}
        {data?.focus_theme && <span className="rounded border border-violet-300 bg-violet-50 px-1.5 py-0.5 font-semibold text-violet-700">顶部筛选聚焦主题：{data.focus_theme}（紫色边框）</span>}
        {loading && <span className="text-blue-500">更新中…</span>}
      </div>

      {error ? (
        <div className="flex h-[240px] flex-col items-center justify-center gap-2 text-xs text-red-600">
          <div>产业热力加载失败：{error}</div>
          <button className="btn btn-xs" onClick={onRetry}>重试</button>
        </div>
      ) : !data ? (
        <div className="flex h-[240px] items-center justify-center text-xs text-slate-400">加载产业热力中…</div>
      ) : (
        <div className="relative mt-2 grid grid-cols-2 gap-1.5 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 2xl:grid-cols-8">
          {loading && <div className="absolute inset-0 z-10 flex items-center justify-center bg-white/50 text-xs text-slate-500">更新中…</div>}
          {list.map((t: any) => {
            const bg = t.has_data ? retTint(t.value, colorUp, colorDown) : '#E2E8F0'
            const isSel = t.is_focus
            return (
              <Link
                key={t.theme_id}
                to={t.detail_url}
                className="group relative flex min-h-[108px] flex-col justify-between rounded-lg border p-2 text-slate-900 transition-shadow hover:shadow-md"
                style={{ backgroundColor: bg, borderColor: isSel ? '#7C3AED' : t.breadth_flag ? '#D97706' : '#E2E8F0', borderWidth: isSel || t.breadth_flag ? 2 : 1 }}
                title={`${t.theme_name}（${t.theme_id}）｜加权涨跌 ${t.value_text}｜状态 ${t.status}｜核心产品 涨${t.up_count}/跌${t.down_count}/平${t.flat_count}（有效 ${t.valid_count}）｜上涨广度 ${t.breadth_text}｜数据完整度 ${Math.round((t.coverage || 0) * 100)}%｜${t.breadth_flag || '无广度背离'}｜点击进入主题详情`}
              >
                <div className="flex items-start justify-between gap-1">
                  <span className="text-[12px] font-bold leading-snug">{t.theme_name}</span>
                  <span className="shrink-0 text-[10px] text-slate-500">{t.theme_id}</span>
                </div>
                <div className="mt-1 flex items-baseline gap-1.5">
                  <span className="text-lg font-extrabold">{t.value_text}</span>
                  <span className="truncate text-[10px] text-slate-600">{t.status}</span>
                </div>
                <div className="mt-1 space-y-0.5 text-[10px] leading-tight text-slate-700">
                  <div>核心：涨 {t.up_count} / 跌 {t.down_count}{t.flat_count ? ` / 平 ${t.flat_count}` : ''} · 广度 {t.breadth_text}</div>
                  <div>完整度 {Math.round((t.coverage || 0) * 100)}% · 产品 {t.product_count}</div>
                </div>
                {isSel && (
                  <span className="absolute left-1.5 top-1.5 rounded border border-violet-300 bg-violet-50 px-1 py-0.5 text-[9px] font-bold text-violet-700">聚焦</span>
                )}
                {t.breadth_flag && (
                  <span className="absolute right-1.5 top-1.5 rounded border border-amber-300 bg-amber-50 px-1 py-0.5 text-[9px] font-bold text-amber-800" title={t.breadth_flag}>◆ {t.breadth_flag}</span>
                )}
              </Link>
            )
          })}
          {!list.length && <div className="col-span-full py-8 text-center text-xs text-slate-400">无匹配主题（不绘制虚假数值）</div>}
        </div>
      )}
      <div className="mt-2 text-[10.5px] leading-relaxed text-slate-500">
        {data?.legend?.color} {data?.legend?.breadth} 数据完整度=主题加权覆盖率（{`core_default`} 产品）；加权涨跌幅与产业雷达完全同口径复用。
      </div>
    </div>
  )
}
