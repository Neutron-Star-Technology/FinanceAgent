import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { apiDelete, apiGet, apiPost, apiPut } from '../api/client'
import { useDataRefresh } from '../store/refresh'
import GlobalCoverageAudit from '../components/GlobalCoverageAudit'
import type { ThemeNode } from '../api/types'

const SOURCES = ['eastmoney', 'eastmoney_dc', 'sina_inner', 'sina_hf', 'sina_us', 'sina_cn', 'sina_fx', 'sina_crypto', 'tencent', 'sim']
const MARKET_TYPES = ['futures', 'etf', 'stock', 'index', 'fx', 'bond_yield', 'crypto', 'spot']
const ASSET_TYPES = ['commodity', 'equity', 'rates', 'fx', 'crypto']
const ROLES = ['benchmark', 'core', 'proxy', 'macro']
const ROLE_LABEL: Record<string, string> = { benchmark: '基准观察', core: '核心产品', proxy: '代理观察', macro: '宏观指标' }

function Modal({ title, children, onClose }: { title: string; children: React.ReactNode; onClose: () => void }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4" onClick={onClose}>
      <div className="card max-h-[88vh] w-full max-w-xl overflow-y-auto p-5" onClick={(e) => e.stopPropagation()}>
        <div className="mb-3 flex items-center justify-between">
          <h3 className="text-base font-bold text-slate-900">{title}</h3>
          <button className="text-slate-400 hover:text-slate-700" onClick={onClose}>✕</button>
        </div>
        {children}
      </div>
    </div>
  )
}

type ModalState =
  | { type: 'theme'; parentId?: string; theme?: any }
  | { type: 'product'; themeId: string; product?: any }
  | { type: 'weights'; themeId: string }
  | null

export default function ThemesAdmin() {
  const [sp] = useSearchParams()
  const initTab = sp.get('tab')
  const [tab, setTab] = useState<'industry' | 'assets' | 'macro' | 'v2'>((initTab === 'assets' || initTab === 'macro' || initTab === 'v2') ? initTab : 'industry')
  const [tree, setTree] = useState<ThemeNode[]>([])
  const [products, setProducts] = useState<any[]>([])
  const [assetAdmin, setAssetAdmin] = useState<any>({ instruments: [] })
  const [macroAdmin, setMacroAdmin] = useState<any>({ indicators: [] })
  const [modal, setModal] = useState<ModalState>(null)
  const [msg, setMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null)
  const [saving, setSaving] = useState(false)
  const dataVersion = useDataRefresh((s) => s.version)

  const refresh = async () => {
    const [t, p, a, m] = await Promise.all([
      apiGet<ThemeNode[]>('/api/themes'), apiGet<any[]>('/api/products'),
      apiGet<any>('/api/assets/admin').catch(() => ({ instruments: [] })),
      apiGet<any>('/api/macro/admin').catch(() => ({ indicators: [] })),
    ])
    setTree(t)
    setProducts(p)
    setAssetAdmin(a || { instruments: [] })
    setMacroAdmin(m || { indicators: [] })
  }
  useEffect(() => {
    refresh().catch((e) => setMsg({ type: 'err', text: e?.message || '加载失败' }))
  }, [dataVersion])

  const doAction = async (fn: () => Promise<any>) => {
    setSaving(true)
    setMsg(null)
    try {
      await fn()
      setMsg({ type: 'ok', text: '操作成功' })
      await refresh()
      setModal(null)
    } catch (e: any) {
      setMsg({ type: 'err', text: e?.message || '操作失败' })
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="mx-auto max-w-[1500px] px-4 py-4">
      <div className="card mb-3 flex flex-wrap items-center justify-between gap-3 p-4">
        <div>
          <h1 className="text-xl font-extrabold text-slate-900">管理中心</h1>
          <p className="mt-1 text-xs text-slate-500">
            统一管理产业主题、资产类别/标的与宏观指标口径。产业主题保持可编辑（31 个一级主题不删除/不替换）；资产与宏观为统一观测库的种子配置与数据状态视图（只读）。
          </p>
          <div className="mt-2 seg">
            <button className={tab === 'industry' ? 'active' : ''} onClick={() => setTab('industry')}>产业主题管理（31）</button>
            <button className={tab === 'assets' ? 'active' : ''} onClick={() => setTab('assets')}>资产类别与标的（{assetAdmin?.instruments?.length ?? 0}）</button>
            <button className={tab === 'macro' ? 'active' : ''} onClick={() => setTab('macro')}>宏观指标（{macroAdmin?.indicators?.length ?? 0}）</button>
            <button className={tab === 'v2' ? 'active' : ''} onClick={() => setTab('v2')}>全球覆盖审计（V2）</button>
          </div>
        </div>
        <div className="flex gap-2">
          <button className="btn" onClick={() => refresh()}>刷新</button>
          {tab === 'industry' && <button className="btn btn-primary" onClick={() => setModal({ type: 'theme' })}>+ 新增一级主题</button>}
        </div>
      </div>

      {msg && (
        <div className={`mb-3 rounded-lg border px-3 py-2 text-sm ${msg.type === 'ok' ? 'border-emerald-200 bg-emerald-50 text-emerald-700' : 'border-red-200 bg-red-50 text-red-700'}`}>
          {msg.text}
          <button className="float-right text-xs opacity-60" onClick={() => setMsg(null)}>关闭</button>
        </div>
      )}

      {tab === 'industry' && (<>
        <div className="mb-2 text-xs text-slate-500">三级分类结构：一级主题 → 二级分类 → 核心产品；每个一级主题最多 5 个默认核心产品（核心权重合计 100%），每个二级分类最多 5 个扩展观察产品。</div>
      {tree.map((t) => {
        const prods = products.filter((p) => p.theme_id === t.theme_id)
        const cores = prods.filter((p) => p.product_tier === 'core_default')
        const exts = prods.filter((p) => p.product_tier === 'extended')
        return (
          <div key={t.theme_id} className="card mb-3 p-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="badge border border-slate-200 bg-slate-100 text-slate-600">{t.theme_id}</span>
                  <h2 className="text-lg font-extrabold text-slate-900">{t.theme_name}</h2>
                  {!t.enabled && <span className="badge border border-slate-200 bg-slate-100 text-slate-400">已停用</span>}
                  <span className="text-xs text-slate-400">默认核心 {cores.length}/5 · 扩展 {exts.length} · 二级 {t.sub_themes.length}</span>
                </div>
                <p className="mt-1 text-xs text-slate-500">{t.description}</p>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {t.sub_themes.map((s) => (
                    <span key={s.theme_id} className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] text-slate-600" title={s.theme_id}>
                      {s.theme_name}
                      <span className="ml-1 text-slate-400">({s.core_count}{s.extended_count ? `+${s.extended_count}扩展` : ''})</span>
                    </span>
                  ))}
                  {t.sub_themes.length === 0 && <span className="text-[11px] text-slate-400">暂无二级分类</span>}
                </div>
              </div>
              <div className="flex flex-wrap gap-1.5">
                <button className="btn btn-xs" onClick={() => setModal({ type: 'theme', theme: t })}>编辑主题</button>
                <button className="btn btn-xs" onClick={() => setModal({ type: 'theme', parentId: t.theme_id })}>+ 新增二级分类</button>
                <button className="btn btn-xs" onClick={() => setModal({ type: 'product', themeId: t.theme_id })}>+ 新增产品</button>
                <button className="btn btn-xs" onClick={() => setModal({ type: 'weights', themeId: t.theme_id })}>权重配置</button>
                <button
                  className="btn btn-xs btn-danger"
                  onClick={() => {
                    if (!confirm(`确认删除一级主题「${t.theme_name}」？（需先删除其二级分类与产品）`)) return
                    doAction(() => apiDelete(`/api/themes/${t.theme_id}`))
                  }}
                >删除主题</button>
              </div>
            </div>

            <div className="mt-3 overflow-x-auto">
              <table className="table-base w-full">
                <thead>
                  <tr>
                    <th>层级</th><th>产品</th><th>二级分类</th><th>交易所 / 类型</th><th>角色</th><th>权重</th><th>数据源</th><th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {prods.map((p) => (
                    <tr key={p.product_id}>
                      <td>
                        {p.product_tier === 'core_default'
                          ? <span className="badge border border-blue-200 bg-blue-50 text-blue-600">默认核心</span>
                          : <span className="badge border border-violet-200 bg-violet-50 text-violet-600">扩展观察</span>}
                      </td>
                      <td>
                        <span className="font-medium text-slate-800">{p.product_name}</span>
                        <span className="ml-1 text-xs text-slate-400">{p.ticker}</span>
                        {p.product_role === 'proxy' && <span className="badge badge-proxy ml-1">代理</span>}
                        {p.benchmark_flag ? <span className="badge ml-1 border border-blue-200 bg-blue-50 text-blue-600">基准</span> : null}
                        {p.notes && <div className="text-[11px] text-slate-400">{p.notes}</div>}
                      </td>
                      <td className="text-slate-500">{p.sub_theme_name}</td>
                      <td className="text-slate-500">{p.exchange} · {p.market_type}</td>
                      <td>{ROLE_LABEL[p.product_role] || p.product_role}</td>
                      <td>{p.weight !== null && p.weight !== undefined ? `${Number(p.weight).toFixed(2)}%` : '—'}</td>
                      <td className="text-xs text-slate-500">
                        {(p.sources || []).map((s: any) => `${s.source_id}:${s.source_symbol}`).join(' / ') || '—'}
                      </td>
                      <td>
                        <div className="flex gap-1">
                          <button className="btn btn-xs" onClick={() => setModal({ type: 'product', themeId: t.theme_id, product: p })}>编辑</button>
                          <button
                            className="btn btn-xs btn-danger"
                            onClick={() => {
                              if (!confirm(`确认删除产品「${p.product_name}」？`)) return
                              doAction(() => apiDelete(`/api/products/${p.product_id}`))
                            }}
                          >删除</button>
                        </div>
                      </td>
                    </tr>
                  ))}
                  {prods.length === 0 && <tr><td colSpan={8} className="py-5 text-center text-xs text-slate-400">暂无产品，点击右上角“新增产品”</td></tr>}
                </tbody>
              </table>
            </div>
          </div>
        )
      })}
      </>)}

      {tab === 'v2' && <GlobalCoverageAudit />}

      {tab === 'assets' && (
        <div className="card overflow-x-auto p-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-bold text-slate-700">资产类别与标的（统一资产观测库 · 只读）</h2>
            <span className="text-[11px] text-slate-400">
              共 {assetAdmin?.total ?? 0} 个标的，有数据 {assetAdmin?.with_data ?? 0} 个；评分口径：原始变化相对自身近 250 期波动 Z 分数映射 -100~+100；收益率上行按反向评分。缺失不按 0 处理。
            </span>
          </div>
          {assetAdmin?.special_note && Object.keys(assetAdmin.special_note).length > 0 && (
            <div className="mb-2 rounded bg-amber-50 px-2 py-1 text-[11px] text-amber-700">特殊标的：{Object.values(assetAdmin.special_note).join('；')}</div>
          )}
          <table className="table-base w-full">
            <thead>
              <tr><th>类别 / 子类</th><th>标的</th><th>代码</th><th>类型</th><th>地区 / 币种 / 市场</th><th>方向规则</th><th>数据源</th><th>最新日期 / 收盘</th><th>样本</th><th>状态 / 备注</th></tr>
            </thead>
            <tbody>
              {(assetAdmin?.instruments || []).map((x: any) => (
                <tr key={x.instrument_id}>
                  <td className="text-xs text-slate-500">{x.class_name}<div className="text-[10px] text-slate-400">{x.sub_name}</div></td>
                  <td>
                    <span className="font-medium text-slate-800">{x.name}</span>
                    {x.is_special && <span className="badge ml-1 border border-amber-200 bg-amber-50 text-amber-700">特殊</span>}
                    {x.notes && <div className="text-[10.5px] text-slate-400">{x.notes}</div>}
                  </td>
                  <td className="text-xs text-slate-500">{x.symbol}<div className="text-[10px] text-slate-400">{x.instrument_id}</div></td>
                  <td className="text-xs">{x.indicator_type_label}<div className="text-[10px] text-slate-400">单位 {x.unit || '—'}</div></td>
                  <td className="text-xs text-slate-500">{x.region} / {x.currency} / {x.market}</td>
                  <td className="max-w-[220px] text-[11px] leading-relaxed text-slate-500"><div>{x.interpretation_rule}</div></td>
                  <td className="text-[11px] text-slate-500">{x.source_id}<div className="text-[10px] text-slate-400">{x.source_symbol}</div></td>
                  <td className="text-xs">{x.last_date || '—'}<div className="text-[10px] text-slate-400">{x.last_close ?? '—'}</div></td>
                  <td className="text-xs text-slate-500">{x.bars_count}</td>
                  <td className="text-xs">{x.bars_count > 0 ? <span className="badge border border-slate-200 bg-slate-50 text-slate-600">已有数据（延迟源）</span> : <span className="badge border border-amber-200 bg-amber-50 text-amber-700">待接入/未同步</span>}</td>
                </tr>
              ))}
              {!assetAdmin?.instruments?.length && <tr><td colSpan={10} className="py-6 text-center text-xs text-slate-400">暂无资产标的配置</td></tr>}
            </tbody>
          </table>
        </div>
      )}

      {tab === 'macro' && (
        <div className="card overflow-x-auto p-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-bold text-slate-700">宏观指标配置与数据状态（低频 · 只读）</h2>
            <span className="text-[11px] text-slate-400">
              共 {macroAdmin?.total ?? 0} 个指标，有数据 {macroAdmin?.with_data ?? 0} 个。宏观数据仍保留给流动性观察与结论页使用，不再单独提供宏观页面。
            </span>
          </div>
          <table className="table-base w-full">
            <thead>
              <tr><th>领域</th><th>指标</th><th>地区</th><th>频率</th><th>类型 / 单位</th><th>方向语义</th><th>数据源</th><th>最新统计期 / 报告日</th><th>最新值 / 上期</th><th>发布日期 / 修订</th><th>样本</th></tr>
            </thead>
            <tbody>
              {(macroAdmin?.indicators || []).map((x: any) => (
                <tr key={x.indicator_id}>
                  <td className="text-xs text-slate-500">{x.domain_name}<div className="text-[10px] text-slate-400">{x.macro_domain_id}</div></td>
                  <td><span className="font-medium text-slate-800">{x.name}</span><div className="text-[10px] text-slate-400">{x.indicator_id}</div></td>
                  <td className="text-xs">{x.region}</td>
                  <td className="text-xs">{x.frequency_label}</td>
                  <td className="text-xs">{x.indicator_type_label}<div className="text-[10px] text-slate-400">单位 {x.unit || '—'}</div></td>
                  <td className="max-w-[220px] text-[11px] leading-relaxed text-slate-500">{x.interpretation_rule}</td>
                  <td className="text-[11px] text-slate-500">{x.source_id}<div className="text-[10px] text-slate-400">{x.source_symbol}</div></td>
                  <td className="text-xs">{x.reference_period || '—'}<div className="text-[10px] text-slate-400">{x.report_date || '—'}</div></td>
                  <td className="text-xs">{x.value_text || '—'}<div className="text-[10px] text-slate-400">上期 {x.prev_value_text || '—'}</div></td>
                  <td className="text-[11px] text-slate-500">{x.published_at || x.publish_date_note || '—'}<div className="text-[10px] text-slate-400">{x.revision_status}</div></td>
                  <td className="text-xs text-slate-500">{x.observations_count}<div className="text-[10px] text-slate-400">{x.first_report_date || '—'} ~ {x.last_report_date || '—'}</div></td>
                </tr>
              ))}
              {!macroAdmin?.indicators?.length && <tr><td colSpan={11} className="py-6 text-center text-xs text-slate-400">暂无宏观指标配置</td></tr>}
            </tbody>
          </table>
          <div className="mt-3 grid gap-2 md:grid-cols-2">
            {(macroAdmin?.domains || []).map((d: any) => (
              <div key={d.macro_domain_id} className="rounded-lg border border-slate-200 px-3 py-2 text-xs">
                <span className="font-semibold text-slate-700">{d.name}</span>
                <span className="ml-2 text-[11px] text-slate-400">{d.description}</span>
                <span className="ml-2 text-[11px] text-slate-500">指标数：{(macroAdmin.indicators || []).filter((i: any) => i.macro_domain_id === d.macro_domain_id).length}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {modal?.type === 'theme' && (
        <ThemeFormModal
          modal={modal}
          saving={saving}
          onClose={() => setModal(null)}
          onSubmit={(body: any) =>
            doAction(() =>
              modal.theme ? apiPut(`/api/themes/${modal.theme.theme_id}`, body) : apiPost('/api/themes', body),
            )
          }
        />
      )}
      {modal?.type === 'product' && (
        <ProductFormModal
          modal={modal}
          tree={tree}
          saving={saving}
          onClose={() => setModal(null)}
          onSubmit={(body: any) =>
            doAction(() =>
              modal.product ? apiPut(`/api/products/${modal.product.product_id}`, body) : apiPost('/api/products', body),
            )
          }
        />
      )}
      {modal?.type === 'weights' && (
        <WeightsModal
          themeId={modal.themeId}
          saving={saving}
          onClose={() => setModal(null)}
          onSubmit={(items: any) => doAction(() => apiPut(`/api/themes/${modal.themeId}/weights`, { items }))}
        />
      )}
    </div>
  )
}

function ThemeFormModal({ modal, saving, onClose, onSubmit }: any) {
  const theme = modal.theme
  const isSub = !!modal.parentId
  const [name, setName] = useState(theme?.theme_name || '')
  const [desc, setDesc] = useState(theme?.description || '')
  const [order, setOrder] = useState<string>(String(theme?.display_order ?? ''))
  const [enabled, setEnabled] = useState(theme?.enabled ?? true)
  const submit = () => {
    if (!name.trim()) return alert('主题名称必填')
    const body: any = { theme_name: name.trim(), description: desc, enabled }
    if (order !== '') body.display_order = Number(order)
    if (!theme && isSub) body.parent_theme_id = modal.parentId
    onSubmit(body)
  }
  return (
    <Modal title={theme ? `编辑主题 · ${theme.theme_id}` : isSub ? `新增二级分类（父级 ${modal.parentId}）` : '新增一级主题'} onClose={onClose}>
      <div className="space-y-3">
        <div><label className="label">名称</label><input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder={isSub ? '如：黄金' : '如：贵金属'} /></div>
        {!isSub && <div><label className="label">描述</label><textarea className="input" rows={2} value={desc} onChange={(e) => setDesc(e.target.value)} /></div>}
        <div><label className="label">排序（display_order，可空自动）</label><input className="input" value={order} onChange={(e) => setOrder(e.target.value)} /></div>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} /> 启用</label>
        <div className="flex justify-end gap-2 pt-2">
          <button className="btn" onClick={onClose}>取消</button>
          <button className="btn btn-primary" disabled={saving} onClick={submit}>{saving ? '保存中…' : '保存'}</button>
        </div>
      </div>
    </Modal>
  )
}

function ProductFormModal({ modal, tree, saving, onClose, onSubmit }: any) {
  const p = modal.product
  const theme = tree.find((t: ThemeNode) => t.theme_id === modal.themeId)
  const subs: any[] = theme?.sub_themes || []
  const primarySource = p?.sources?.find((s: any) => s.priority === 1) || p?.sources?.[0]
  const [form, setForm] = useState<any>({
    product_name: p?.product_name || '',
    ticker: p?.ticker || '',
    exchange: p?.exchange || '',
    market_type: p?.market_type || 'etf',
    asset_type: p?.asset_type || 'equity',
    currency: p?.currency || 'CNY',
    quote_unit: p?.quote_unit || '元',
    sub_theme_id: p?.sub_theme_id || subs[0]?.theme_id || '',
    product_role: p?.product_role || 'proxy',
    product_tier: p?.product_tier || 'core_default',
    benchmark_flag: p?.benchmark_flag ?? false,
    notes: p?.notes || '',
    source_id: primarySource?.source_id || '',
    source_symbol: primarySource?.source_symbol || '',
  })
  const set = (k: string, v: any) => setForm((f: any) => ({ ...f, [k]: v }))
  const submit = () => {
    if (!form.product_name.trim()) return alert('产品名称必填')
    if (!form.sub_theme_id) return alert('请选择二级分类')
    const body: any = {
      theme_id: modal.themeId,
      product_name: form.product_name.trim(),
      ticker: form.ticker, exchange: form.exchange, market_type: form.market_type, asset_type: form.asset_type,
      currency: form.currency, quote_unit: form.quote_unit, sub_theme_id: form.sub_theme_id,
      product_role: form.product_role, product_tier: form.product_tier, benchmark_flag: form.benchmark_flag,
      notes: form.notes,
    }
    if (form.source_id && form.source_symbol) {
      body.source_id = form.source_id
      body.source_symbol = form.source_symbol
    }
    onSubmit(body)
  }
  return (
    <Modal title={p ? `编辑产品 · ${p.product_name}` : `新增产品（${theme?.theme_name || modal.themeId}）`} onClose={onClose}>
      <div className="grid grid-cols-2 gap-3">
        <div className="col-span-2"><label className="label">产品名称 *</label><input className="input" value={form.product_name} onChange={(e) => set('product_name', e.target.value)} /></div>
        <div><label className="label">代码 ticker</label><input className="input" value={form.ticker} onChange={(e) => set('ticker', e.target.value)} /></div>
        <div><label className="label">交易所</label><input className="input" value={form.exchange} onChange={(e) => set('exchange', e.target.value)} placeholder="SSE / NASDAQ / SHFE …" /></div>
        <div>
          <label className="label">二级分类 *</label>
          <select className="input" value={form.sub_theme_id} onChange={(e) => set('sub_theme_id', e.target.value)}>
            {subs.map((s: any) => <option key={s.theme_id} value={s.theme_id}>{s.theme_name}（{s.theme_id}）</option>)}
          </select>
        </div>
        <div>
          <label className="label">层级 product_tier</label>
          <select className="input" value={form.product_tier} onChange={(e) => set('product_tier', e.target.value)}>
            <option value="core_default">默认核心（每主题≤5）</option>
            <option value="extended">扩展观察（每二级≤5）</option>
          </select>
        </div>
        <div>
          <label className="label">market_type</label>
          <select className="input" value={form.market_type} onChange={(e) => set('market_type', e.target.value)}>
            {MARKET_TYPES.map((m) => <option key={m} value={m}>{m}</option>)}
          </select>
        </div>
        <div>
          <label className="label">asset_type</label>
          <select className="input" value={form.asset_type} onChange={(e) => set('asset_type', e.target.value)}>
            {ASSET_TYPES.map((m) => <option key={m} value={m}>{m}</option>)}
          </select>
        </div>
        <div><label className="label">币种</label><input className="input" value={form.currency} onChange={(e) => set('currency', e.target.value)} /></div>
        <div><label className="label">报价单位</label><input className="input" value={form.quote_unit} onChange={(e) => set('quote_unit', e.target.value)} /></div>
        <div>
          <label className="label">角色 product_role</label>
          <select className="input" value={form.product_role} onChange={(e) => set('product_role', e.target.value)}>
            {ROLES.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}（{r}）</option>)}
          </select>
        </div>
        <div>
          <label className="label">数据源 source_id</label>
          <select className="input" value={form.source_id} onChange={(e) => set('source_id', e.target.value)}>
            <option value="">（不设置）</option>
            {SOURCES.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </div>
        <div><label className="label">数据源代码 source_symbol</label><input className="input" value={form.source_symbol} onChange={(e) => set('source_symbol', e.target.value)} placeholder="如 101.GC00Y / GC0 / SOXX / sz159516" /></div>
        <div className="col-span-2 flex items-center gap-4">
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.benchmark_flag} onChange={(e) => set('benchmark_flag', e.target.checked)} /> 基准标志 benchmark</label>
        </div>
        <div className="col-span-2"><label className="label">备注（代理属性说明等）</label><textarea className="input" rows={2} value={form.notes} onChange={(e) => set('notes', e.target.value)} /></div>
      </div>
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>取消</button>
        <button className="btn btn-primary" disabled={saving} onClick={submit}>{saving ? '保存中…' : '保存'}</button>
      </div>
    </Modal>
  )
}

function WeightsModal({ themeId, saving, onClose, onSubmit }: any) {
  const [items, setItems] = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  useEffect(() => {
    apiGet(`/api/themes/${themeId}/weights`).then((d) => setItems(d.items || [])).finally(() => setLoading(false))
  }, [themeId])
  const sum = useMemo(() => items.reduce((s, it) => s + (Number(it.weight) || 0), 0), [items])
  const setW = (i: number, v: string) => {
    setItems((arr) => arr.map((it, idx) => (idx === i ? { ...it, weight: v === '' ? 0 : Number(v) } : it)))
  }
  return (
    <Modal title={`权重配置 · ${themeId}（默认核心产品，合计需 = 100%）`} onClose={onClose}>
      {loading ? <div className="p-4 text-center text-sm text-slate-500">加载中…</div> : (
        <>
          <table className="table-base w-full">
            <thead><tr><th>产品</th><th>角色</th><th>权重（%）</th></tr></thead>
            <tbody>
              {items.map((it, i) => (
                <tr key={it.product_id}>
                  <td>{it.product_name} <span className="text-xs text-slate-400">{it.ticker}</span></td>
                  <td>{ROLE_LABEL[it.product_role] || it.product_role}</td>
                  <td><input type="number" step="0.01" className="input w-28" value={it.weight} onChange={(e) => setW(i, e.target.value)} /></td>
                </tr>
              ))}
              {items.length === 0 && <tr><td colSpan={3} className="py-4 text-center text-xs text-slate-400">该主题暂无默认核心产品</td></tr>}
            </tbody>
          </table>
          <div className={`mt-2 text-right text-sm font-bold ${Math.abs(sum - 100) < 0.05 ? 'text-emerald-600' : 'text-red-600'}`}>
            合计：{sum.toFixed(2)}%
          </div>
          <div className="mt-3 flex justify-end gap-2">
            <button className="btn" onClick={onClose}>取消</button>
            <button
              className="btn btn-primary"
              disabled={saving || Math.abs(sum - 100) >= 0.05}
              onClick={() => onSubmit(items.map((it) => ({ product_id: it.product_id, weight: Number(it.weight) || 0 })))}
            >
              {saving ? '保存中…' : '保存权重'}
            </button>
          </div>
        </>
      )}
    </Modal>
  )
}
