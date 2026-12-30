export default function BreadthBars({ data, loading, error, redUp, colorUp, colorDown, onRetry }: {
  data: any; loading?: boolean; error?: string | null; redUp: boolean; colorUp: string; colorDown: string; onRetry?: () => void
}) {
  const groups = data?.groups || []
  return (
    <div className="card p-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-bold text-slate-800">市场广度与上涨 / 下跌结构</h2>
        <span className="text-[11px] text-slate-500">堆叠条：上涨 / 持平 / 下跌 成员数量；同时展示等权平均涨跌幅与上涨广度；缺失成员单独计数、不计入分母</span>
        <span className="ml-auto inline-flex items-center gap-2 text-[10.5px] text-slate-500">
          <span><span className="mr-1 inline-block h-2 w-3 rounded-sm align-middle" style={{ background: colorUp }} />上涨</span>
          <span><span className="mr-1 inline-block h-2 w-3 rounded-sm bg-slate-300 align-middle" />持平</span>
          <span><span className="mr-1 inline-block h-2 w-3 rounded-sm align-middle" style={{ background: colorDown }} />下跌</span>
          <span><span className="mr-1 inline-block h-2 w-3 rounded-sm bg-slate-100 align-middle border border-dashed border-slate-300" />缺失</span>
          <button className="btn btn-xs" onClick={onRetry} title="重新加载本模块">重置本模块</button>
        </span>
      </div>
      {error ? (
        <div className="py-6 text-center text-xs text-red-600">广度数据加载失败：{error} <button className="btn btn-xs" onClick={onRetry}>重试</button></div>
      ) : !data ? (
        <div className="py-6 text-center text-xs text-slate-400">加载广度数据中…</div>
      ) : (
        <div className="mt-2 space-y-2.5">
          {loading && <div className="text-[11px] text-blue-500">更新中…</div>}
          {groups.map((g: any) => {
            const total = Math.max(g.valid + g.missing, 1)
            const w = (n: number) => `${(n / total) * 100}%`
            return (
              <div key={g.id} className="rounded-lg border border-slate-200 p-2.5">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
                  <span className="font-bold text-slate-800">{g.name}</span>
                  <span className="text-slate-600">等权均值：<b style={{ color: (g.avg_return ?? 0) >= 0 ? colorUp : colorDown }}>{g.avg_text}</b></span>
                  <span className="text-slate-600">上涨广度：<b>{g.breadth_text}</b></span>
                  <span className="text-slate-500">有效 {g.valid} · 缺失 {g.missing} · 数据至 {g.observationDate || '—'}</span>
                  {g.flag && <span className={`badge border ${g.flag.includes('集中') || g.flag.includes('拖累') ? 'border-amber-300 bg-amber-50 text-amber-800' : 'border-slate-200 bg-slate-50 text-slate-600'}`}>{g.flag}</span>}
                </div>
                <div className="mt-1.5 flex h-5 w-full overflow-hidden rounded-md border border-slate-200 bg-white" role="img" aria-label={`${g.name}：上涨 ${g.up}，持平 ${g.flat}，下跌 ${g.down}，缺失 ${g.missing}`}>
                  {g.up > 0 && <div style={{ width: w(g.up), background: colorUp }} className="flex items-center justify-center text-[9px] font-bold text-white" title={`上涨 ${g.up}/${g.valid}（${w(g.up)}）`}>{g.up > 2 ? `涨 ${g.up}` : ''}</div>}
                  {g.flat > 0 && <div style={{ width: w(g.flat) }} className="flex items-center justify-center bg-slate-300 text-[9px] text-slate-700" title={`持平 ${g.flat}`}>{g.flat > 1 ? `平 ${g.flat}` : ''}</div>}
                  {g.down > 0 && <div style={{ width: w(g.down), background: colorDown }} className="flex items-center justify-center text-[9px] font-bold text-white" title={`下跌 ${g.down}/${g.valid}（${w(g.down)}）`}>{g.down > 2 ? `跌 ${g.down}` : ''}</div>}
                  {g.missing > 0 && <div style={{ width: w(g.missing) }} className="flex items-center justify-center border-l border-dashed border-slate-400 bg-slate-100 text-[9px] text-slate-500" title={`缺失/数据不足 ${g.missing}（不计入分母）`}>缺 {g.missing}</div>}
                </div>
                <div className="mt-1 text-[10.5px] leading-relaxed text-slate-500">
                  分母：{g.denominator_note}。{g.flag?.includes('集中') || g.flag?.includes('拖累') ? ' 提示：平均涨跌幅与上涨广度不一致，需查看成员分布，不能仅凭均值判断普涨/普跌。' : ''}
                </div>
                <details className="mt-1 text-[10.5px] text-slate-500">
                  <summary className="cursor-pointer hover:text-slate-700">成员清单（{g.valid} 有效 / {g.missing} 缺失；分母与缺失处理可核对）</summary>
                  <div className="mt-1 flex max-h-28 flex-wrap gap-1 overflow-y-auto">
                    {g.members.map((m: any, i: number) => (
                      <span key={`${m.id || m.name}-${i}`} className={`rounded border px-1.5 py-0.5 ${m.value === null || m.value === undefined ? 'border-dashed border-slate-300 bg-slate-50 text-slate-400' : 'border-slate-200 bg-white text-slate-600'}`}>
                        {m.name}：{m.value_text || '缺失'}
                      </span>
                    ))}
                  </div>
                </details>
              </div>
            )
          })}
        </div>
      )}
      <div className="mt-2 text-[10.5px] text-slate-500">{data?.note} 口径版本：{data?.method_version || 'score_v1'}；红涨绿跌配色跟随系统设置（当前 {redUp ? '红涨绿跌' : '绿涨红跌'}）。</div>
    </div>
  )
}
