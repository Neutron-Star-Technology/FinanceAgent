import { useEffect, useMemo, useState } from 'react'
import { apiGet } from '../api/client'
import { useDataRefresh } from '../store/refresh'

const GRADE_STYLE: Record<string, string> = {
  A: 'border-emerald-300 bg-emerald-50 text-emerald-700',
  B: 'border-blue-300 bg-blue-50 text-blue-700',
  C: 'border-amber-300 bg-amber-50 text-amber-800',
  D: 'border-red-300 bg-red-50 text-red-700',
}
const STATE_LABEL: Record<string, string> = {
  NOT_AUDITED: '未审计', AUDITED: '已审计', MAPPING_READY: '映射完成',
  DATA_READY: '数据就绪', CALC_READY: '计算通过', PUBLISHED: '已发布', BLOCKED: '阻断',
}
const REGIONS = ['CN', 'US', 'EU', 'JP', 'KR', 'TW', 'IN', 'HK', 'GLOBAL']

export default function GlobalCoverageAudit() {
  const dv = useDataRefresh((s) => s.version)
  const [tick, setTick] = useState(0)
  const [cov, setCov] = useState<any>(null)
  const [health, setHealth] = useState<any>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [sub, setSub] = useState<'coverage' | 'sources'>('coverage')
  const [q, setQ] = useState('')
  const [grade, setGrade] = useState('all')
  const [onlyFlag, setOnlyFlag] = useState(false)

  useEffect(() => {
    let alive = true
    setLoading(true)
    setError(null)
    Promise.all([
      apiGet<any>('/api/v2/coverage/themes'),
      apiGet<any>('/api/v2/data-sources/health').catch(() => null),
    ]).then(([c, h]) => {
      if (!alive) return
      setCov(c)
      setHealth(h)
    }).catch((e: any) => alive && setError(e?.message || '加载 V2 覆盖审计失败'))
      .finally(() => alive && setLoading(false))
    return () => { alive = false }
  }, [dv, tick])

  const themes = cov?.themes || []
  const list = useMemo(() => {
    let arr = themes
    if (q.trim()) {
      const s = q.trim().toLowerCase()
      arr = arr.filter((t: any) => t.theme_name.toLowerCase().includes(s) || t.theme_id.toLowerCase().includes(s))
    }
    if (grade !== 'all') arr = arr.filter((t: any) => t.coverage_grade_proposed === grade)
    if (onlyFlag) arr = arr.filter((t: any) => (t.flags || []).length > 0)
    return arr
  }, [themes, q, grade, onlyFlag])

  const sum = cov?.summary || {}
  const dec = cov?.decisions || {}
  const an = sum.anomaly_counts || {}

  return (
    <div>
      <div className="card mb-3 p-4">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-base font-extrabold text-slate-900">全球产业数据体系 V2 · Phase 1（数据模型与覆盖审计）</h2>
          <span className="badge border border-amber-300 bg-amber-50 text-amber-800">全球综合值暂不发布：等待外部客观区域权重</span>
          <span className="badge border border-slate-200 bg-slate-50 text-slate-600">旧版产业雷达保持 legacy_config_v1</span>
          <div className="ml-auto flex items-center gap-2 text-xs">
            <div className="seg">
              <button className={sub === 'coverage' ? 'active' : ''} onClick={() => setSub('coverage')}>覆盖审计矩阵</button>
              <button className={sub === 'sources' ? 'active' : ''} onClick={() => setSub('sources')}>数据源健康</button>
            </div>
            <button className="btn btn-xs" onClick={() => setTick((x) => x + 1)}>刷新</button>
          </div>
        </div>
        <div className="mt-2 grid gap-2 text-[11px] leading-relaxed text-slate-600 md:grid-cols-2">
          <div className="rounded-lg bg-slate-50 p-2">
            <b>已确认决策：</b>① 区域权重：{dec.region_weight_basis || '等待外部客观数据源'}；② 海外数据源：{dec.overseas_sources || '混合推进'}；③ 特殊主题：{dec.special_themes || 'T01/T31 单列为全球型主题'}；④ 试点：{dec.pilot || 'T13 试点+双轨覆盖等级'}。
          </div>
          <div className="rounded-lg bg-amber-50/70 p-2 text-amber-900">
            <b>当前状态：</b>{sum.global_publication_note || '等待外部客观区域权重数据源；缺失区域不按 0 处理；新版全球综合结果 blocked，不编造数值。'}
            旧版圆形产业雷达、产品管理、历史趋势继续使用原逻辑与原数据（标记旧版配置口径）。
          </div>
        </div>
        {error && <div className="mt-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">加载失败：{error}</div>}
      </div>

      {cov && (
        <div className="mb-3 grid grid-cols-2 gap-2 md:grid-cols-4 xl:grid-cols-7">
          <div className="card p-2.5"><div className="text-[11px] text-slate-500">主题总数</div><div className="text-xl font-extrabold">{sum.themes ?? themes.length}</div><div className="text-[10px] text-slate-400">行情截至 {cov.as_of} · {cov.rule_version}</div></div>
          <div className="card p-2.5"><div className="text-[11px] text-slate-500">文档初始等级 A/B/C/D</div><div className="text-lg font-extrabold">{(sum.coverage_grade_doc?.A ?? 0)}/{(sum.coverage_grade_doc?.B ?? 0)}/{(sum.coverage_grade_doc?.C ?? 0)}/{(sum.coverage_grade_doc?.D ?? 0)}</div><div className="text-[10px] text-slate-400">仅完整率与产品数</div></div>
          <div className="card p-2.5"><div className="text-[11px] text-slate-500">建议增强等级 A/B/C/D（含区域多样性）</div><div className="text-lg font-extrabold">{(sum.coverage_grade_proposed?.A ?? 0)}/{(sum.coverage_grade_proposed?.B ?? 0)}/{(sum.coverage_grade_proposed?.C ?? 0)}/{(sum.coverage_grade_proposed?.D ?? 0)}</div><div className="text-[10px] text-slate-400">A=≥3区域+≥3有效+≥95%</div></div>
          <div className="card p-2.5"><div className="text-[11px] text-slate-500">中国权重 &gt;70%（非全球型）</div><div className="text-xl font-extrabold">{an.cn_weight_over_70 ?? 0} <span className="text-sm font-semibold text-slate-500">/ 29</span></div><div className="text-[10px] text-slate-400">仅中国产品主题 {an.themes_only_cn ?? 0} 个；&gt;60% 见下表</div></div>
          <div className="card p-2.5"><div className="text-[11px] text-slate-500">全球与中国相同/相似</div><div className="text-xl font-extrabold">{an.global_cn_identical ?? 0} <span className="text-sm font-semibold text-slate-500">/ {an.global_cn_similar ?? 0}</span></div><div className="text-[10px] text-slate-400">3M 差值≥5pp 见审计报告</div></div>
          <div className="card p-2.5"><div className="text-[11px] text-slate-500">缺少美国 / 欧洲</div><div className="text-xl font-extrabold">{an.missing_us ?? 0} <span className="text-sm font-semibold text-slate-500">/ {an.missing_eu ?? 0}</span></div><div className="text-[10px] text-slate-400">非全球型主题（29）口径</div></div>
          <div className="card p-2.5"><div className="text-[11px] text-slate-500">试点主题</div><div className="text-sm font-extrabold">{sum.pilot?.theme_id} {sum.pilot?.theme_name}</div><div className="text-[10px] text-slate-400">状态：{STATE_LABEL[sum.pilot?.state] || sum.pilot?.state} · 等待客观区域权重</div></div>
        </div>
      )}

      {sub === 'coverage' && (
        <div className="card p-3">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <h3 className="text-sm font-bold text-slate-800">31 个一级主题全球覆盖审计矩阵（Phase 0 审计 + Phase 1 新字段）</h3>
            <span className="text-[11px] text-slate-500">区域按底层暴露初判（region_code）统计；T01/T31 为全球型主题不参与国家覆盖异常计数</span>
            <div className="ml-auto flex flex-wrap items-center gap-2">
              <input className="input w-36 py-0.5 text-xs" placeholder="搜索主题…" value={q} onChange={(e) => setQ(e.target.value)} />
              <select className="input w-32 py-0.5 text-xs" value={grade} onChange={(e) => setGrade(e.target.value)}>
                <option value="all">全部建议等级</option>
                <option value="A">A 覆盖充分</option>
                <option value="B">B 覆盖可用</option>
                <option value="C">C 覆盖较弱</option>
                <option value="D">D 未覆盖</option>
              </select>
              <label className="flex items-center gap-1 text-slate-600"><input type="checkbox" checked={onlyFlag} onChange={(e) => setOnlyFlag(e.target.checked)} className="accent-slate-900" /> 仅异常主题</label>
            </div>
          </div>
          {loading && <div className="mt-2 text-[11px] text-blue-500">加载中…</div>}
          <div className="mt-2 overflow-x-auto">
            <table className="table-base w-full">
              <thead>
                <tr>
                  <th>主题 / 迁移状态</th><th>核心 / 有效 / 3M就绪</th><th>完整率</th>
                  <th>区域产品数（CN/US/EU/JP/KR/TW/IN/HK/GLOBAL）</th>
                  <th>中国权重 / 最大区域</th><th>主数据源（最大占比）</th>
                  <th>文档等级 / 建议等级</th><th>全球vs中国（1W/1M/3M）</th><th>异常标记</th><th>客观区域权重</th>
                </tr>
              </thead>
              <tbody>
                {list.map((t: any) => (
                  <tr key={t.theme_id} className={t.pilot ? 'bg-violet-50/40' : ''}>
                    <td>
                      <span className="font-semibold text-slate-800">{t.theme_id} {t.theme_name}</span>
                      {t.pilot && <span className="badge ml-1 border border-violet-300 bg-violet-50 text-violet-700">试点</span>}
                      {t.is_global_type && <span className="badge ml-1 border border-slate-200 bg-slate-50 text-slate-600">全球型</span>}
                      <div className="text-[10px] text-slate-500">{STATE_LABEL[t.migration_state] || t.migration_state}</div>
                    </td>
                    <td className="text-xs">{t.core_total} / {t.valid_products} / {t.history_ready_3m}</td>
                    <td className="text-xs">{Math.round((t.data_completeness || 0) * 100)}%</td>
                    <td className="text-[11px] font-mono text-slate-600">{REGIONS.map((r) => `${r}:${t.region_counts?.[r] ?? 0}`).join(' ')}</td>
                    <td className="text-xs">
                      {t.is_global_type ? <span className="text-slate-400">全球型（不适用）</span> : (
                        <>
                          <b>{t.cn_weight_share !== null && t.cn_weight_share !== undefined ? `${(t.cn_weight_share * 100).toFixed(1)}%` : '—'}</b>
                          <div className="text-[10px] text-slate-500">最大 {t.max_region || '—'} {Math.round((t.max_region_share || 0) * 100)}%</div>
                        </>
                      )}
                    </td>
                    <td className="text-[11px] text-slate-600">
                      {Object.entries(t.primary_sources || {}).map(([k, v]) => `${k}:${v}`).join(' / ')}
                      <div className="text-[10px] text-slate-400">最大占比 {Math.round((t.max_source_share || 0) * 100)}%</div>
                    </td>
                    <td>
                      <div className="flex items-center gap-1">
                        <span className={`badge border ${GRADE_STYLE[t.coverage_grade_doc] || ''}`}>{t.coverage_grade_doc}</span>
                        <span className="text-slate-300">→</span>
                        <span className={`badge border ${GRADE_STYLE[t.coverage_grade_proposed] || ''}`}>{t.coverage_grade_proposed}</span>
                      </div>
                    </td>
                    <td className="text-[10.5px] text-slate-600">
                      <div className={t.global_cn_class === 'identical' ? 'font-semibold text-amber-700' : t.global_cn_class === 'similar' ? 'text-amber-700' : ''}>
                        {t.global_cn_class === 'identical' ? '完全相同' : t.global_cn_class === 'similar' ? '高度相似' : '不同'}
                      </div>
                      <div className="font-mono text-[10px] text-slate-500">
                        {[['1W', t.global_1w, t.cn_1w], ['1M', t.global_1m, t.cn_1m], ['3M', t.global_3m, t.cn_3m]].map(([pk, g, c]: any) => (
                          <span key={pk} className="mr-1">
                            {pk} {g !== null && g !== undefined && c !== null && c !== undefined ? `${Number(g).toFixed(2)} vs ${Number(c).toFixed(2)}` : '—'}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="max-w-[260px] text-[10.5px] leading-relaxed text-amber-800">
                      {(t.flags || []).length ? (t.flags || []).join('；') : <span className="text-slate-400">无</span>}
                    </td>
                    <td className="text-[10.5px] text-slate-500">
                      {(t.objective_weights || []).length ? (
                        <span className="font-semibold text-emerald-700">已配置 {t.objective_weights.map((w: any) => `${w.region_code}:${w.weight}`).join(' ')}</span>
                      ) : (
                        <span>等待外部客观数据源（{t.objective_weight_status}）</span>
                      )}
                      {t.migration_note && <div className="text-[10px] text-slate-400">{t.migration_note}</div>}
                    </td>
                  </tr>
                ))}
                {!list.length && <tr><td colSpan={10} className="py-6 text-center text-xs text-slate-400">无匹配主题</td></tr>}
              </tbody>
            </table>
          </div>
          <div className="mt-2 text-[10.5px] leading-relaxed text-slate-500">
            <b>说明：</b>{cov?.notes?.legacy} {cov?.notes?.t01_t31} {cov?.notes?.region_weights}
            覆盖率阈值保存在后端 `thresholds`：{cov ? Object.entries(cov.thresholds || {}).map(([k, v]) => `${k}=${typeof v === 'object' ? JSON.stringify(v) : v}`).join(' · ') : ''}；
            审计报告与 CSV 见 `code/audit/PHASE0_AUDIT_REPORT.md`。
          </div>
        </div>
      )}

      {sub === 'sources' && (
        <div className="card p-3">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-bold text-slate-800">数据源健康（Phase 1 基于产品主源与行情观测）</h3>
            <span className="text-[11px] text-slate-500">缺失/陈旧/无效按产品质量状态统计；逐源成功率将在 Phase 3 同步统计中补充</span>
          </div>
          {!health ? <div className="py-6 text-center text-xs text-slate-400">{loading ? '加载中…' : '暂无数据源健康数据'}</div> : (
            <>
              {health.summary?.last_sync && (
                <div className="mt-2 rounded-md bg-slate-50 px-3 py-2 text-[11px] text-slate-600">
                  最近同步：{health.summary.last_sync.finished_at || '—'} · 状态 {health.summary.last_sync.status} · 成功 {health.summary.last_sync.rows_ok} / 失败 {health.summary.last_sync.rows_failed}
                  <span className="ml-2 text-slate-400">{(health.summary.last_sync.message || '').slice(0, 180)}</span>
                </div>
              )}
              <div className="mt-2 overflow-x-auto">
                <table className="table-base w-full">
                  <thead><tr><th>数据源</th><th>类型/优先级</th><th>主源产品数</th><th>有数据产品/可用率</th><th>质量状态分布</th><th>行情行数 / 观测产品数</th><th>最新观测日 / 距全局最新天数</th><th>许可/使用状态</th><th>说明</th></tr></thead>
                  <tbody>
                    {(health.data_sources || []).map((s: any) => (
                      <tr key={s.source_id}>
                        <td><span className="font-semibold text-slate-800">{s.source_id}</span><div className="text-[10px] text-slate-400">{s.name}</div></td>
                        <td className="text-xs text-slate-500">{s.kind} / {s.priority}</td>
                        <td className="text-xs">{s.primary_products}</td>
                        <td className="text-xs">{s.valid_products} / {s.availability_ratio !== null && s.availability_ratio !== undefined ? `${(s.availability_ratio * 100).toFixed(0)}%` : '—'}</td>
                        <td className="text-[10.5px] text-slate-600">{Object.entries(s.quality_counts || {}).map(([k, v]) => `${k}:${v}`).join(' · ') || '—'}</td>
                        <td className="text-xs text-slate-500">{s.market_data_rows ?? '—'} / {s.market_data_products ?? '—'}</td>
                        <td className="text-xs text-slate-500">{s.last_observation_date || '—'} {s.freshness_days !== null && s.freshness_days !== undefined ? `（${s.freshness_days} 天）` : ''}</td>
                        <td className="max-w-[180px] text-[10.5px] leading-relaxed text-slate-500">{s.license_status}</td>
                        <td className="max-w-[220px] text-[10.5px] leading-relaxed text-slate-500">{s.note}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="mt-2 space-y-0.5 text-[10.5px] text-slate-500">
                {(health.notes || []).map((n: string, i: number) => <div key={i}>· {n}</div>)}
              </div>
            </>
          )}
        </div>
      )}
    </div>
  )
}
