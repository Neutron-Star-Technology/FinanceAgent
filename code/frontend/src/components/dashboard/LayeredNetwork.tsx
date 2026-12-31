import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { apiGet } from '../../api/client'
import { useDataRefresh } from '../../store/refresh'
import EChart from '../EChart'

const W = 940
const H = 640
const COL_X: Record<string, number> = { A: 120, B: 470, C: 815 }
const GROUP_COLOR: Record<string, string> = { structural: '#2563EB', statistical: '#D97706' }

export default function LayeredNetwork({ period, theme, classId, region, colorUp, colorDown, redUp, asOf }: {
  period: string; theme: string; classId: string; region: string; colorUp: string; colorDown: string; redUp: boolean; asOf?: string
}) {
  const dataVersion = useDataRefresh((s) => s.version)
  const [relationType, setRelationType] = useState('all')
  const [minStrength, setMinStrength] = useState(0)
  const [tick, setTick] = useState(0)
  const [data, setData] = useState<any>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [selNode, setSelNode] = useState<string | null>(null)
  const [selEdge, setSelEdge] = useState<string | null>(null)
  const [hoverEdge, setHoverEdge] = useState<string | null>(null)

  useEffect(() => {
    let alive = true
    setLoading(true)
    setError(null)
    const q = new URLSearchParams({ period, relation_type: relationType, min_strength: String(minStrength) })
    if (theme) q.set('theme', theme)
    if (classId) q.set('class_id', classId)
    if (region) q.set('region', region)
    if (asOf) q.set('as_of', asOf)
    apiGet(`/api/dashboard/network?${q.toString()}`)
      .then((d: any) => { if (alive) setData(d) })
      .catch((e: any) => { if (alive) setError(e?.message || '加载分层关联网络失败') })
      .finally(() => alive && setLoading(false))
    return () => { alive = false }
  }, [period, theme, classId, region, relationType, minStrength, dataVersion, tick, asOf])

  useEffect(() => { setSelNode(null); setSelEdge(null) }, [period, theme, classId, region, relationType])

  const layout = useMemo(() => {
    const pos: Record<string, { x: number; y: number }> = {}
    const layers = ['A', 'B', 'C']
    layers.forEach((ly) => {
      const arr = (data?.nodes || []).filter((n: any) => n.layer === ly)
      arr.forEach((n: any, i: number) => {
        const y = arr.length <= 1 ? H / 2 : 62 + (i * (H - 124)) / (arr.length - 1)
        pos[n.key] = { x: COL_X[ly], y }
      })
    })
    return pos
  }, [data])

  const nodeByKey = useMemo(() => Object.fromEntries((data?.nodes || []).map((n: any) => [n.key, n])), [data])
  const activeEdge = useMemo(() => (data?.edges || []).find((e: any) => e.id === selEdge) || null, [data, selEdge])
  const activeNode = selNode ? nodeByKey[selNode] : null
  const hovered = hoverEdge ? (data?.edges || []).find((e: any) => e.id === hoverEdge) : null
  const nodeEdges = useMemo(
    () => (selNode ? (data?.edges || []).filter((e: any) => e.source === selNode || e.target === selNode) : []),
    [data, selNode],
  )

  const nodeColor = (n: any) => {
    if (n.color_key === 'up') return colorUp
    if (n.color_key === 'down') return colorDown
    if (n.color_key === 'warn') return '#D97706'
    if (n.color_key === 'neutral') return '#3B82F6'
    return '#94A3B8'
  }
  const glyph = (n: any) => (n.entity_type === 'macro' ? '宏' : n.entity_type === 'instrument' ? '资' : '产')

  const sparkOption = useMemo(() => {
    const pts = activeNode?.sparkline || []
    if (!pts.length) return null
    const col = nodeColor(activeNode)
    return {
      animation: false,
      grid: { left: 34, right: 8, top: 8, bottom: 20 },
      tooltip: { trigger: 'axis' },
      xAxis: { type: 'category', data: pts.map((p: any) => p.date), axisLabel: { fontSize: 8, interval: Math.max(0, Math.floor(pts.length / 5)) } },
      yAxis: { type: 'value', scale: true, axisLabel: { fontSize: 8 } },
      series: [{ type: 'line', showSymbol: false, data: pts.map((p: any) => p.value), lineStyle: { width: 1.6, color: col }, itemStyle: { color: col }, areaStyle: { color: col, opacity: 0.08 } }],
    }
  }, [activeNode])

  return (
    <div className="card p-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-bold text-slate-800">资产—产业—宏观分层关联网络</h2>
        <span className="badge border border-blue-200 bg-blue-50 text-blue-700">蓝色实线=结构性关系假设（人工维护）</span>
        <span className="badge border border-amber-200 bg-amber-50 text-amber-700">橙色虚线=统计相关（|r|≥0.6，非因果）</span>
        <span className="text-[11px] text-slate-500">点击节点/连线查看解释、类型、实证检验与当前同步/分化状态；结构性关系 ≠ 统计相关 ≠ 因果</span>
        <div className="ml-auto flex flex-wrap items-center gap-2 text-xs">
          <label className="flex items-center gap-1 text-slate-500">关系类型
            <select className="input w-36 py-0.5 text-xs" value={relationType} onChange={(e) => setRelationType(e.target.value)}>
              <option value="all">全部类型</option>
              <option value="statistical">仅统计相关</option>
              <option value="structural">仅结构性关系</option>
              {(data?.relation_types || []).filter((t: any) => t.id !== 'statistical').map((t: any) => (
                <option key={t.id} value={t.id}>{t.name}</option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-1 text-slate-500">最小强度
            <input type="range" min={0} max={0.8} step={0.05} value={minStrength} onChange={(e) => setMinStrength(Number(e.target.value))} className="w-20 accent-slate-900" />
            <span className="w-8 font-mono text-[11px]">{minStrength.toFixed(2)}</span>
          </label>
          <button className="btn btn-xs" onClick={() => { setRelationType('all'); setMinStrength(0); setSelNode(null); setSelEdge(null); setTick((x) => x + 1) }} title="仅重置本模块（关系类型、强度、选中）">重置本模块</button>
        </div>
      </div>

      {data?.focus?.active && (
        <div className="mt-2 rounded-md border border-violet-200 bg-violet-50 px-2.5 py-1 text-[11px] text-violet-800">
          顶部筛选聚焦：{data.focus.reasons.join('；')} · 高亮/保留相关节点及直接关联边（清除顶部筛选恢复全局网络）。
        </div>
      )}

      <div className="mt-2 grid gap-3 xl:grid-cols-4">
        <div className="relative xl:col-span-3">
          {error ? (
            <div className="flex h-[420px] flex-col items-center justify-center gap-2 text-xs text-red-600">
              <div>分层网络加载失败：{error}</div>
              <button className="btn btn-xs" onClick={() => setTick((x) => x + 1)}>重试</button>
            </div>
          ) : !data ? (
            <div className="flex h-[420px] items-center justify-center text-xs text-slate-400">加载分层关联网络中…</div>
          ) : (
            <div className="relative overflow-hidden rounded-xl border border-slate-200 bg-slate-50/70">
              {loading && <div className="absolute inset-0 z-20 flex items-center justify-center bg-white/50 text-xs text-slate-500">更新中…</div>}
              <div className="absolute right-2 top-2 z-10 rounded border border-slate-200 bg-white/90 px-2 py-0.5 text-[10.5px] text-slate-600">
                节点 {data.counts?.nodes} · 结构性 {data.counts?.structural} · 统计相关 {data.counts?.statistical} · 待核查 {data.counts?.divergence_candidates}
              </div>
              <svg viewBox={`0 0 ${W} ${H}`} className="h-[560px] w-full select-none xl:h-[640px]" fontFamily='"Microsoft YaHei", "PingFang SC", sans-serif' onClick={() => { setSelNode(null); setSelEdge(null) }}>
                <rect x="0" y="0" width={W} height={H} fill="#F8FAFC" />
                {(data.layer_defs || []).map((ly: any) => (
                  <g key={ly.id}>
                    <rect x={COL_X[ly.id] - 105} y={8} width={ly.id === 'B' ? 250 : 200} height={H - 20} rx={10} fill="#FFFFFF" opacity={0.55} stroke="#E2E8F0" />
                    <text x={COL_X[ly.id]} y={28} textAnchor="middle" fontSize={12} fontWeight={800} fill="#334155">{ly.name}</text>
                    <text x={COL_X[ly.id]} y={42} textAnchor="middle" fontSize={9} fill="#94A3B8">
                      {ly.id === 'A' ? '6 个核心宏观/风险节点' : ly.id === 'B' ? '12 个主要资产标的' : '12 个重点产业主题'}
                    </text>
                  </g>
                ))}
                {(data.edges || []).map((e: any) => {
                  const a = layout[e.source], b = layout[e.target]
                  if (!a || !b) return null
                  const isSel = selEdge === e.id
                  const isHov = hoverEdge === e.id
                  const isStat = e.relation_group === 'statistical'
                  const col = isStat ? GROUP_COLOR.statistical : GROUP_COLOR.structural
                  const w = 1.0 + (Number(e.strength) || 0) * 2.4
                  const mx = (a.x + b.x) / 2
                  const my = (a.y + b.y) / 2
                  const dx = (b.x - a.x) * 0.45
                  return (
                    <g key={e.id} className="cursor-pointer"
                       onMouseEnter={() => setHoverEdge(e.id)} onMouseLeave={() => setHoverEdge(null)}
                       onClick={(ev) => { ev.stopPropagation(); setSelEdge(e.id); setSelNode(e.source) }}
                    >
                      <path d={`M ${a.x} ${a.y} C ${a.x + dx} ${a.y}, ${b.x - dx} ${b.y}, ${b.x} ${b.y}`} fill="none" stroke="transparent" strokeWidth={12} />
                      <path
                        d={`M ${a.x} ${a.y} C ${a.x + dx} ${a.y}, ${b.x - dx} ${b.y}, ${b.x} ${b.y}`} fill="none"
                        stroke={e.state_key === 'check' ? '#D97706' : col}
                        strokeWidth={isSel ? w + 1.6 : isHov ? w + 0.8 : w}
                        strokeDasharray={isStat ? '7 4' : undefined}
                        opacity={isSel ? 1 : isHov ? 0.95 : 0.55}
                        strokeLinecap="round"
                      />
                      {e.state_key === 'check' && (
                        <g>
                          <circle cx={mx} cy={my} r={5} fill="#FDE68A" stroke="#D97706" strokeWidth={1.2} />
                          <text x={mx} y={my + 3} textAnchor="middle" fontSize={8} fontWeight={800} fill="#92400E">!</text>
                        </g>
                      )}
                      {(isSel || isHov) && (
                        <g pointerEvents="none">
                          <rect x={mx - 56} y={my - 10} width={112} height={20} rx={6} fill="#fff" stroke={col} strokeWidth={1} />
                          <text x={mx} y={my + 3} textAnchor="middle" fontSize={9.5} fill="#334155">
                            {e.relation_type_label} · {e.state_label}
                          </text>
                        </g>
                      )}
                    </g>
                  )
                })}
                {(data.nodes || []).map((n: any) => {
                  const p = layout[n.key]
                  if (!p) return null
                  const isSel = selNode === n.key
                  const isEdgeNode = activeEdge && (activeEdge.source === n.key || activeEdge.target === n.key)
                  const isHov = hovered && (hovered.source === n.key || hovered.target === n.key)
                  const r = isSel || isEdgeNode ? 17 : 14
                  const col = nodeColor(n)
                  const anchor = n.layer === 'C' ? 'end' : 'start'
                  const lx = n.layer === 'C' ? p.x - r - 5 : p.x + r + 5
                  return (
                    <g key={n.key} className="cursor-pointer" opacity={n.dimmed && !isSel && !isEdgeNode && !isHov ? 0.28 : 1}
                       onClick={(ev) => { ev.stopPropagation(); setSelNode(n.key); setSelEdge(null) }}>
                      {n.focus_hit && <circle cx={p.x} cy={p.y} r={r + 5} fill="none" stroke="#7C3AED" strokeWidth={2} strokeDasharray="3 2" />}
                      {(isSel || isEdgeNode) && <circle cx={p.x} cy={p.y} r={r + 4} fill="none" stroke="#1D4ED8" strokeWidth={2} />}
                      <circle cx={p.x} cy={p.y} r={r} fill="#fff" stroke={col} strokeWidth={2.4} />
                      <circle cx={p.x} cy={p.y} r={r - 4} fill={col} opacity={0.18} />
                      <text x={p.x} y={p.y + 3.5} textAnchor="middle" fontSize={9.5} fontWeight={800} fill={col}>{glyph(n)}</text>
                      <text x={lx} y={p.y - 1} textAnchor={anchor} fontSize={10} fontWeight={isSel || isHov ? 800 : 600} fill={n.dimmed ? '#94A3B8' : '#0F172A'}>
                        {n.name.length > 11 ? n.name.slice(0, 10) + '…' : n.name}
                      </text>
                      <text x={lx} y={p.y + 10} textAnchor={anchor} fontSize={8.5} fill="#64748B">
                        {n.value_text}{n.relation_count ? ` · ${n.relation_count}关联` : ''}
                      </text>
                    </g>
                  )
                })}
              </svg>
              <div className="flex flex-wrap items-center justify-between gap-1 px-2 pb-1 text-[10px] text-slate-400">
                <span>分层：宏观驱动层（A）→ 资产表现层（B）→ 产业主题层（C）；节点颜色：红=价格偏强/绿=偏弱（限价格类），橙=风险升温，蓝=利率/宏观中性，灰=数据不足；虚线紫圈=顶部筛选聚焦节点；！=方向背离待核查</span>
                <span>线宽=关系强度或 |r|；悬停/点击连线看解释；点击节点看当前指标、走势与关联对象</span>
              </div>
            </div>
          )}
          {hovered && (
            <div className="pointer-events-none absolute left-3 top-3 z-10 max-w-md rounded-lg border border-slate-200 bg-white/95 p-2 text-[10.5px] text-slate-600 shadow">
              <b className="text-slate-800">{nodeByKey[hovered.source]?.name} → {nodeByKey[hovered.target]?.name}</b>
              <div>{hovered.relation_type_label} · {hovered.state_label} · {hovered.relation_label}</div>
              <div>{hovered.empirical?.support}</div>
            </div>
          )}
        </div>

        {/* 右侧详情面板 */}
        <aside className="min-w-0">
          {activeEdge ? (
            <div className="rounded-lg border border-slate-200 bg-white p-3 text-xs">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className={`badge border ${activeEdge.relation_group === 'statistical' ? 'border-amber-200 bg-amber-50 text-amber-700' : 'border-blue-200 bg-blue-50 text-blue-700'}`}>{activeEdge.relation_group === 'statistical' ? '统计相关' : '结构性关系假设'}</span>
                <span className="badge border border-slate-200 bg-slate-50 text-slate-600">{activeEdge.relation_type_label}</span>
                <span className={`badge border ${activeEdge.state_key === 'check' ? 'border-amber-300 bg-amber-50 text-amber-800' : activeEdge.state_key === 'sync' ? 'border-blue-200 bg-blue-50 text-blue-700' : 'border-slate-200 bg-slate-50 text-slate-600'}`}>{activeEdge.state_label}</span>
                <button className="ml-auto text-[10.5px] text-slate-400 hover:text-slate-700" onClick={() => setSelEdge(null)}>清除</button>
              </div>
              <div className="mt-1.5 text-sm font-extrabold text-slate-900">{
                activeEdge.relation_group === 'statistical' ? activeEdge.relation_label : (activeEdge.relation_label || activeEdge.definition)
              }</div>
              <div className="mt-1 text-slate-600">{nodeByKey[activeEdge.source]?.name} → {nodeByKey[activeEdge.target]?.name}</div>
              <div className="mt-2 space-y-1 text-[11px] leading-relaxed text-slate-600">
                <div><b>关系来源/依据：</b>{activeEdge.relation_basis}</div>
                <div><b>定义：</b>{activeEdge.definition}</div>
                <div><b>方向：</b>{activeEdge.direction_expected}</div>
                <div><b>当前观察（{activeEdge.period}）：</b>{activeEdge.observation}</div>
                <div><b>同步状态：</b>{activeEdge.state_label}{activeEdge.is_divergence_candidate ? '（方向背离，建议核查）' : ''}</div>
                <div className="rounded-md bg-slate-50 p-2">
                  <b>实证检验：</b>
                  {activeEdge.empirical_support ? (
                    <span>
                      {activeEdge.empirical.support}
                      {activeEdge.empirical.pearson_r !== null && (
                        <span>（r={activeEdge.empirical.pearson_r}，样本 {activeEdge.empirical.sample_size}，区间 {activeEdge.empirical.common_start}~{activeEdge.empirical.common_end}，窗口 {activeEdge.empirical.window} 日）</span>
                      )}
                    </span>
                  ) : (
                    <span className="text-slate-500">{activeEdge.empirical?.note}</span>
                  )}
                </div>
                <div className="text-[10.5px] text-slate-400">更新时间：{activeEdge.updated_at || '—'} · 线宽={activeEdge.strength} · 关系假设与统计相关均不代表因果，亦不构成投资建议。</div>
              </div>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {(activeEdge.detail_links || []).map((l: any, i: number) => (
                  <Link key={i} to={l.url || '/'} className="btn btn-xs">{l.name} 详情 →</Link>
                ))}
                {activeEdge.is_divergence_candidate && <Link to="/network" className="btn btn-xs">在关联网络深入 →</Link>}
              </div>
            </div>
          ) : activeNode ? (
            <div className="rounded-lg border border-slate-200 bg-white p-3 text-xs">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-base font-extrabold text-slate-900">{activeNode.name}</span>
                <span className="badge border border-slate-200 bg-slate-50 text-slate-600">{activeNode.layer_label}</span>
                {activeNode.is_proxy && <span className="badge border border-orange-200 bg-orange-50 text-orange-600">代理</span>}
                <button className="ml-auto text-[10.5px] text-slate-400 hover:text-slate-700" onClick={() => setSelNode(null)}>清除</button>
              </div>
              <div className="mt-1 flex items-baseline gap-2">
                <span className="text-2xl font-extrabold" style={{ color: nodeColor(activeNode) }}>{activeNode.value_text}</span>
                <span className="text-[11px] text-slate-500">{activeNode.period} · {activeNode.status}{activeNode.score !== null && activeNode.score !== undefined ? ` · 评分 ${activeNode.score}` : ''}</span>
              </div>
              <div className="mt-1.5 space-y-1 text-[11px] leading-relaxed text-slate-600">
                <div><b>语义方向：</b>{activeNode.semantic_dir_label}（强度 {activeNode.semantic_strength}）· {activeNode.direction_label}</div>
                <div><b>数据状态：</b>{activeNode.data_status} · 观察日 {activeNode.observation_date || '—'}
                  {activeNode.reference_period ? ` · 统计期 ${activeNode.reference_period}` : ''}
                  {activeNode.reported_date ? ` · 报告日 ${activeNode.reported_date}` : ''}
                </div>
                {activeNode.is_proxy && activeNode.proxy_description && <div className="text-orange-700"><b>代理说明：</b>{activeNode.proxy_description}</div>}
                {activeNode.notes && <div className="text-slate-500">{activeNode.notes}</div>}
                {activeNode.sparkline?.length > 0 && sparkOption && (
                  <div className="rounded-md border border-slate-100 bg-slate-50/60 p-1">
                    <div className="px-1 text-[10px] text-slate-500">历史趋势：{activeNode.spark_kind}</div>
                    <EChart option={sparkOption} height={130} />
                  </div>
                )}
                {activeNode.sparkline?.length === 0 && <div className="text-[10.5px] text-slate-400">暂无历史趋势序列（数据不足/待接入，不绘制虚假曲线）</div>}
              </div>
              <div className="mt-2 text-[11px] font-bold text-slate-500">关联对象（点击查看关系解释）</div>
              <div className="mt-1 max-h-44 space-y-1 overflow-y-auto pr-1">
                {nodeEdges.map((e: any) => {
                  const otherKey = e.source === activeNode.key ? e.target : e.source
                  return (
                    <button key={e.id} onClick={() => { setSelEdge(e.id); setSelNode(otherKey) }}
                            className={`flex w-full items-center justify-between gap-1 rounded border px-1.5 py-1 text-left text-[11px] hover:bg-slate-50 ${e.relation_group === 'statistical' ? 'border-amber-100' : 'border-blue-100'}`}>
                      <span className="min-w-0 truncate">
                        <span className="mr-1 font-semibold text-slate-700">{nodeByKey[otherKey]?.name || otherKey}</span>
                        <span className="text-slate-400">{e.relation_type_label}</span>
                      </span>
                      <span className={`shrink-0 text-[10px] ${e.state_key === 'check' ? 'font-bold text-amber-700' : 'text-slate-500'}`}>{e.state_label}</span>
                    </button>
                  )
                })}
                {!nodeEdges.length && <div className="text-[10.5px] text-slate-400">当前筛选下无直接关联</div>}
              </div>
              <div className="mt-2 flex flex-wrap gap-1.5">
                <Link to={activeNode.detail_url || '/'} className="btn btn-xs btn-primary">查看详情 →</Link>
              </div>
            </div>
          ) : (
            <div className="rounded-lg border border-slate-200 bg-white p-3 text-xs">
              <div className="font-bold text-slate-700">分层说明与默认视图</div>
              <div className="mt-1.5 space-y-1.5 text-[11px] leading-relaxed text-slate-600">
                {(data?.layer_defs || []).map((ly: any) => (
                  <div key={ly.id}><b>{ly.name}：</b>{ly.desc}</div>
                ))}
                <div className="rounded bg-slate-50 p-2 text-[10.5px]">
                  <div>{data?.notes?.default_scope}</div>
                  <div className="mt-1">{data?.notes?.semantic_conversion}</div>
                  <div className="mt-1">{data?.notes?.empirical_note}</div>
                  <div className="mt-1">{data?.notes?.state_rules}</div>
                </div>
                <div className="text-[10.5px] text-slate-400">{data?.notes?.structural_vs_statistical}</div>
              </div>
              <div className="mt-2 text-[11px] font-bold text-slate-500">待核查 / 分化关系（点击查看）</div>
              <div className="mt-1 max-h-48 space-y-1 overflow-y-auto pr-1">
                {(data?.edges || []).filter((e: any) => e.state_key === 'check' || e.is_divergence_candidate).map((e: any) => (
                  <button key={e.id} onClick={() => { setSelEdge(e.id); setSelNode(e.source) }} className="flex w-full items-center justify-between gap-1 rounded border border-amber-200 bg-amber-50/60 px-1.5 py-1 text-left text-[11px] hover:bg-amber-50">
                    <span className="truncate text-slate-700">{nodeByKey[e.source]?.name} → {nodeByKey[e.target]?.name}</span>
                    <span className="shrink-0 text-[10px] font-bold text-amber-800">{e.state_label}</span>
                  </button>
                ))}
                {!(data?.edges || []).some((e: any) => e.is_divergence_candidate) && <div className="text-[10.5px] text-slate-400">当前无“待核查”关系（仍需结合观察中心）</div>}
              </div>
            </div>
          )}
        </aside>
      </div>

      {data && (
        <details className="mt-2 rounded-lg border border-slate-200 bg-slate-50/50 p-2 text-[10.5px] text-slate-600">
          <summary className="cursor-pointer font-semibold text-slate-700">可访问性关系列表（{data.edges?.length || 0} 条；悬停/点击图的替代信息）</summary>
          <div className="mt-1 max-h-56 overflow-auto">
            <table className="table-base w-full">
              <thead><tr><th>起点</th><th>终点</th><th>类型</th><th>分组</th><th>当前状态</th><th>强度</th><th>实证检验</th><th>依据</th></tr></thead>
              <tbody>
                {(data.edges || []).map((e: any) => (
                  <tr key={e.id}>
                    <td>{nodeByKey[e.source]?.name}</td>
                    <td>{nodeByKey[e.target]?.name}</td>
                    <td>{e.relation_type_label}</td>
                    <td>{e.relation_group === 'statistical' ? '统计相关' : '结构性假设'}</td>
                    <td>{e.state_label}</td>
                    <td>{e.strength}</td>
                    <td>{e.empirical?.support || '未验证'}</td>
                    <td>{e.relation_label}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
      <div className="mt-2 text-[10.5px] leading-relaxed text-slate-500">
        图例：{data?.legend?.edge_style} · {data?.legend?.node_color} · {data?.legend?.edge_width} · {data?.legend?.node_size}。关系与统计均不构成因果关系或投资建议；颜色跟随系统配色（当前 {redUp ? '红涨绿跌' : '绿涨红跌'}）。
      </div>
    </div>
  )
}
