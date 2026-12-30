import { useEffect, useState } from 'react'
import { apiDelete, apiGet, apiPost, apiPut } from '../api/client'
import { useSettings } from '../store/settings'
import HarnessStatusPanel from '../components/HarnessStatusPanel'

const FORMATS = ['html', 'png', 'both']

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

export default function Settings() {
  const { settings, update } = useSettings()
  const [msg, setMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null)

  // 数据状态
  const [status, setStatus] = useState<any>(null)
  const loadStatus = () => apiGet('/api/system/data-status').then(setStatus).catch(() => {})
  useEffect(() => {
    loadStatus()
    const t = setInterval(() => {
      apiGet('/api/system/sync-state')
        .then((st: any) => {
          if (st.running) loadStatus()
        })
        .catch(() => {})
    }, 2000)
    return () => clearInterval(t)
  }, [])

  // 快照配置
  const [configs, setConfigs] = useState<any[]>([])
  const [modal, setModal] = useState<{ cfg?: any } | null>(null)
  const [saving, setSaving] = useState(false)
  const refreshConfigs = () => apiGet('/api/screenshot-configs').then((d) => setConfigs(d.configs || [])).catch(() => {})
  useEffect(() => {
    refreshConfigs()
  }, [])

  // 脚本
  const [script, setScript] = useState<any>(null)
  const [outDir, setOutDir] = useState('')
  const [captureResult, setCaptureResult] = useState<any>(null)
  const [busy, setBusy] = useState('')

  const setSetting = async (patch: any) => {
    try {
      await update(patch)
      setMsg({ type: 'ok', text: '设置已保存' })
      loadStatus()
    } catch (e: any) {
      setMsg({ type: 'err', text: e?.message || '保存设置失败' })
    }
  }

  const generateScript = async () => {
    setBusy('script')
    try {
      const r = await apiPost('/api/system/script/generate')
      setScript(r)
      setMsg({ type: 'ok', text: `脚本已生成：${r.path}` })
    } catch (e: any) {
      setMsg({ type: 'err', text: e?.message || '生成脚本失败' })
    } finally {
      setBusy('')
    }
  }

  const runCapture = async (configsList: string[] = ['all'], singleOut?: string) => {
    setBusy('capture')
    setCaptureResult(null)
    try {
      const payload: any = { configs: configsList }
      const od = (singleOut !== undefined ? singleOut : outDir).trim()
      if (od) payload.out_dir = od
      const r = await apiPost('/api/system/capture', payload)
      setCaptureResult(r)
      setMsg({ type: 'ok', text: `快照完成：成功 ${r.ok}，失败 ${r.failed}；输出目录 ${r.out_dir}` })
      loadStatus()
    } catch (e: any) {
      setMsg({ type: 'err', text: e?.message || '执行快照失败' })
    } finally {
      setBusy('')
    }
  }

  const triggerSync = async () => {
    try {
      const r = await apiPost('/api/system/sync')
      setMsg({ type: 'ok', text: r.started ? '已开始后台同步行情…' : '同步任务已在运行中' })
      loadStatus()
    } catch (e: any) {
      setMsg({ type: 'err', text: e?.message || '触发同步失败' })
    }
  }

  const sim = settings.simulated_mode === 'true'
  const [deepseekKey, setDeepseekKey] = useState('')
  const [apiToken, setApiToken] = useState(() => { try { return localStorage.getItem('gmr_api_token') || '' } catch { return '' } })
  const saveDeepseekKey = async () => {
    try {
      await update({ deepseek_api_key: deepseekKey })
      setDeepseekKey('')
      setMsg({ type: 'ok', text: deepseekKey.trim() ? 'DeepSeek API Key 已保存' : '已清除本地 DeepSeek API Key' })
    } catch (e: any) {
      setMsg({ type: 'err', text: e?.message || '保存 DeepSeek API Key 失败' })
    }
  }

  return (
    <div className="mx-auto max-w-[1400px] px-4 py-4">
      <h1 className="mb-3 text-xl font-extrabold text-slate-900">系统设置</h1>
      {msg && (
        <div className={`mb-3 rounded-lg border px-3 py-2 text-sm ${msg.type === 'ok' ? 'border-emerald-200 bg-emerald-50 text-emerald-700' : 'border-red-200 bg-red-50 text-red-700'}`}>
          {msg.text}
          <button className="float-right text-xs opacity-60" onClick={() => setMsg(null)}>关闭</button>
        </div>
      )}

      <HarnessStatusPanel />

      <div className="card mb-3 p-4">
        <h2 className="mb-2 text-sm font-bold text-slate-700">API 访问令牌（可选）</h2>
        <p className="mb-2 text-xs text-slate-500">
          仅当后端设置了环境变量 GMR_API_TOKEN 时需要：令牌只保存在当前浏览器 localStorage（不写入后端设置），所有 /api 请求自动携带 X-GMR-Token。
        </p>
        <div className="flex max-w-xl gap-2">
          <input className="input flex-1 py-1 text-xs" type="password" placeholder="粘贴 GMR_API_TOKEN（留空表示不使用令牌）" value={apiToken} onChange={(e) => setApiToken(e.target.value)} />
          <button className="btn btn-xs btn-primary" onClick={() => {
            try {
              const v = apiToken.trim()
              if (v) localStorage.setItem('gmr_api_token', v); else localStorage.removeItem('gmr_api_token')
              setMsg({ type: 'ok', text: v ? 'API 访问令牌已保存到当前浏览器' : '已清除浏览器中的 API 访问令牌' })
            } catch (e: any) { setMsg({ type: 'err', text: e?.message || '保存失败' }) }
          }}>保存到浏览器</button>
        </div>
      </div>

      <div className="card mb-3 p-4">
        <h2 className="mb-2 text-sm font-bold text-slate-700">DeepSeek API Key</h2>
        <p className="mb-2 text-xs text-slate-500">
          用于「市场结论」页的 AI 归纳（可替代方案：启动 DeepSeek Harness Desktop 并启用 dsh-gmr 插件，经本机桥接生成结论，无需在此填写 Key）。也可设置环境变量 GMR_DEEPSEEK_API_KEY。未配置时只显示规则结论。密钥不会回显。这不是 DeepSeek Harness 的登录入口。
        </p>
        <div className="mb-2 text-xs text-slate-600">{settings.deepseek_configured ? '当前已配置 DeepSeek Key' : '当前未配置 DeepSeek Key'}</div>
        <div className="flex max-w-xl gap-2">
          <input
            className="input flex-1 py-1 text-xs"
            type="password"
            placeholder="粘贴 DeepSeek API Key"
            value={deepseekKey}
            onChange={(e) => setDeepseekKey(e.target.value)}
          />
          <button className="btn btn-xs btn-primary" onClick={saveDeepseekKey}>保存</button>
        </div>
      </div>

      <div className="grid gap-3 lg:grid-cols-2">
        <div className="card p-4">
          <h2 className="mb-3 text-sm font-bold text-slate-700">显示与数据设置</h2>
          <div className="space-y-3 text-sm">
            <div className="flex items-center justify-between gap-3">
              <div><div className="font-medium">正负波动显示方式</div><div className="text-xs text-slate-500">雷达图默认表达正负波动的方式</div></div>
              <div className="seg">
                <button className={settings.sign_mode === 'center_out' ? 'active' : ''} onClick={() => setSetting({ sign_mode: 'center_out' })}>圆心向外</button>
                <button className={settings.sign_mode === 'bidirectional' ? 'active' : ''} onClick={() => setSetting({ sign_mode: 'bidirectional' })}>双向极坐标</button>
              </div>
            </div>
            <div className="flex items-center justify-between gap-3">
              <div><div className="font-medium">涨跌颜色</div><div className="text-xs text-slate-500">按地区市场习惯自定义</div></div>
              <div className="seg">
                <button className={settings.color_scheme === 'red_up' ? 'active' : ''} onClick={() => setSetting({ color_scheme: 'red_up' })}>红涨绿跌</button>
                <button className={settings.color_scheme === 'green_up' ? 'active' : ''} onClick={() => setSetting({ color_scheme: 'green_up' })}>绿涨红跌</button>
              </div>
            </div>
            <div className="flex items-center justify-between gap-3">
              <div><div className="font-medium">雷达刻度模式</div><div className="text-xs text-slate-500">自适应按当前数据自动收紧量程（默认）；固定刻度便于跨周期比较</div></div>
              <div className="seg">
                <button className={settings.scale_mode === 'fixed' ? 'active' : ''} onClick={() => setSetting({ scale_mode: 'fixed' })}>固定</button>
                <button className={settings.scale_mode === 'auto' ? 'active' : ''} onClick={() => setSetting({ scale_mode: 'auto' })}>自适应</button>
              </div>
            </div>
            <div className="flex items-center justify-between gap-3">
              <div><div className="font-medium">模拟数据模式</div><div className="text-xs text-slate-500">演示/断网时用确定性模拟行情，界面与快照均醒目标注“模拟数据”</div></div>
              <button
                className={`btn btn-xs ${sim ? 'border-amber-300 bg-amber-50 text-amber-700' : ''}`}
                onClick={() => setSetting({ simulated_mode: sim ? 'false' : 'true' })}
              >
                {sim ? '已开启（点击关闭）' : '已关闭（点击开启）'}
              </button>
            </div>
          </div>
        </div>

        <div className="card p-4">
          <div className="mb-2 flex items-center justify-between">
            <h2 className="text-sm font-bold text-slate-700">数据状态与同步</h2>
            <div className="flex gap-2">
              <button className="btn btn-xs" onClick={loadStatus}>刷新状态</button>
              <button className="btn btn-xs btn-primary" onClick={triggerSync} disabled={status?.sync?.running}>
                {status?.sync?.running ? `同步中 ${status.sync.processed}/${status.sync.total}` : '立即同步行情'}
              </button>
            </div>
          </div>
          {status ? (
            <div className="space-y-2 text-xs text-slate-600">
              <div className="flex flex-wrap gap-2">
                <span className={`badge ${status.mode === 'simulated' ? 'badge-sim' : 'badge-delay'}`}>{status.mode === 'simulated' ? '当前：模拟数据模式' : '当前：真实数据（公开延迟源）'}</span>
                <span className="badge border border-slate-200 bg-slate-50 text-slate-600">产品 {status.products_with_data}/{status.products_total} 有数据</span>
                <span className="badge border border-slate-200 bg-slate-50 text-slate-600">最近计算：{status.last_calc_time || '—'}</span>
                {status.products_missing_count > 0 && <span className="badge border border-red-200 bg-red-50 text-red-600">缺失 {status.products_missing_count}</span>}
                {status.products_stale_count > 0 && <span className="badge border border-amber-200 bg-amber-50 text-amber-700">陈旧 {status.products_stale_count}</span>}
              </div>
              {status.sync?.running && (
                <div className="text-blue-600">后台同步中：{status.sync.processed}/{status.sync.total}（当前 {status.sync.current || '—'}）</div>
              )}
              {status.last_sync_log && (
                <div className="text-slate-500">
                  最近同步：{status.last_sync_log.finished_at} · {status.last_sync_log.status} · 成功 {status.last_sync_log.rows_ok} / 失败 {status.last_sync_log.rows_failed}
                </div>
              )}
              {status.products_missing_count > 0 && (
                <div className="text-red-500">缺失产品：{(status.products_missing || []).join('、')}</div>
              )}
              <div className="max-h-28 overflow-y-auto rounded border border-slate-100">
                <table className="w-full text-[11px]">
                  <thead><tr className="bg-slate-50 text-slate-500"><th className="px-2 py-1 text-left">数据源</th><th className="px-2 py-1 text-left">名称</th><th className="px-2 py-1 text-left">状态</th></tr></thead>
                  <tbody>
                    {(status.sources || []).map((s: any) => (
                      <tr key={s.source_id} className="border-t border-slate-100">
                        <td className="px-2 py-1">{s.source_id}</td>
                        <td className="px-2 py-1">{s.name}</td>
                        <td className="px-2 py-1">{status.circuit?.[s.source_id]?.open ? <span className="text-amber-600">熔断中({status.circuit[s.source_id].open_until_seconds}s)</span> : '正常'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="text-[11px] text-slate-400">{status.sources?.map((s: any) => `${s.source_id}: ${s.note}`).join('；')}</div>
            </div>
          ) : <div className="text-xs text-slate-400">加载中…</div>}
        </div>
      </div>

      <div className="card mt-3 p-4">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-slate-700">界面快照配置（存图配置）</h2>
            <p className="mt-0.5 text-xs text-slate-500">每个启用的界面配置会生成脚本中的一条存图命令；产物默认为离线可交互单文件 HTML，format=png/both 时另出 PNG（本机 Edge/Chrome 无头）。</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button className="btn btn-xs" onClick={() => setModal({})}>+ 新增配置</button>
            <button className="btn btn-xs btn-primary" onClick={generateScript} disabled={busy === 'script'}>
              {busy === 'script' ? '生成中…' : '生成启动脚本（桌面版/网页版）'}
            </button>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="table-base w-full">
            <thead>
              <tr>
                <th>配置ID</th><th>界面</th><th>路由 / 参数</th><th>格式</th><th>视口</th><th>输出目录</th><th>启用</th><th>操作</th>
              </tr>
            </thead>
            <tbody>
              {configs.map((c) => (
                <tr key={c.config_id}>
                  <td className="font-mono text-xs">{c.config_id}</td>
                  <td>{c.name}</td>
                  <td className="max-w-[260px]">
                    <div className="truncate font-mono text-xs" title={c.route}>{c.route}</div>
                    <div className="truncate text-[11px] text-slate-400" title={JSON.stringify(c.params)}>{JSON.stringify(c.params)}</div>
                  </td>
                  <td><span className="badge border border-slate-200 bg-slate-50 text-slate-600">{c.format}</span></td>
                  <td className="text-xs text-slate-500">{c.viewport}</td>
                  <td className="text-xs text-slate-500">{c.output_dir}</td>
                  <td>{c.enabled ? <span className="text-emerald-600">是</span> : <span className="text-slate-400">否</span>}</td>
                  <td>
                    <div className="flex flex-wrap gap-1">
                      <button className="btn btn-xs" onClick={() => setModal({ cfg: c })}>编辑</button>
                      <button className="btn btn-xs" onClick={() => runCapture([c.config_id])} disabled={busy === 'capture'}>执行</button>
                      <button
                        className="btn btn-xs btn-danger"
                        onClick={async () => {
                          if (!confirm(`确认删除快照配置 ${c.config_id}？`)) return
                          try {
                            await apiDelete(`/api/screenshot-configs/${c.config_id}`)
                            refreshConfigs()
                          } catch (e: any) {
                            setMsg({ type: 'err', text: e?.message || '删除失败' })
                          }
                        }}
                      >删除</button>
                    </div>
                  </td>
                </tr>
              ))}
              {configs.length === 0 && <tr><td colSpan={8} className="py-5 text-center text-xs text-slate-400">暂无配置</td></tr>}
            </tbody>
          </table>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">
          <span className="text-xs text-slate-500">输出目录（留空用各配置默认值，可填绝对路径或相对 code/ 的路径）：</span>
          <input className="input w-72 py-1 text-xs" placeholder="如 runtime/exports 或 D:/gmr_exports" value={outDir} onChange={(e) => setOutDir(e.target.value)} />
          <button className="btn btn-xs btn-primary" onClick={() => runCapture(['all'])} disabled={busy === 'capture'}>
            {busy === 'capture' ? '执行中…' : '执行全部快照'}
          </button>
        </div>

        {captureResult && (
          <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
            <div className="mb-1 font-bold text-slate-700">快照结果（成功 {captureResult.ok} / 失败 {captureResult.failed} · {captureResult.out_dir}）</div>
            <ul className="space-y-1">
              {(captureResult.items || []).map((it: any) => (
                <li key={it.config_id} className={it.status === 'ok' ? 'text-slate-600' : 'text-red-600'}>
                  <span className="font-mono">{it.config_id}</span>：
                  {it.status === 'ok' ? (it.files || []).map((f: any) => f.path).join('；') : `失败：${it.error}`}
                </li>
              ))}
            </ul>
          </div>
        )}

        {script && (script.scripts || []).map((sc: any) => (
          <div key={sc.kind} className="mt-3">
            <div className="mb-1 text-xs text-slate-500">
              {sc.kind === 'desktop' ? '桌面版启动脚本' : '网页版启动脚本'}：
              <span className="font-mono">{sc.path}</span>
              （CAPTURE_ALL = [{(script.configs || []).join(', ')}]）
            </div>
            <pre className="max-h-72 overflow-auto rounded-lg bg-slate-900 p-3 text-[11px] leading-relaxed text-slate-100">{sc.content}</pre>
          </div>
        ))}
      </div>

      {modal && (
        <SnapshotConfigModal
          cfg={modal.cfg}
          saving={saving}
          onClose={() => setModal(null)}
          onSubmit={async (body: any) => {
            setSaving(true)
            try {
              if (modal.cfg) await apiPut(`/api/screenshot-configs/${modal.cfg.config_id}`, body)
              else await apiPost('/api/screenshot-configs', body)
              setModal(null)
              setMsg({ type: 'ok', text: '快照配置已保存；点击“生成脚本”后脚本中的存图命令随之更新' })
              refreshConfigs()
            } catch (e: any) {
              setMsg({ type: 'err', text: e?.message || '保存失败' })
            } finally {
              setSaving(false)
            }
          }}
        />
      )}
    </div>
  )
}

function SnapshotConfigModal({ cfg, saving, onClose, onSubmit }: any) {
  const [form, setForm] = useState<any>({
    config_id: cfg?.config_id || '',
    name: cfg?.name || '',
    route: cfg?.route || '/',
    paramsText: JSON.stringify(cfg?.params || {}, null, 2),
    viewport: cfg?.viewport || '1600x1000',
    full_page: cfg?.full_page ?? true,
    selector: cfg?.selector || '',
    format: cfg?.format || 'html',
    file_template: cfg?.file_template || '{config_id}_{datetime}',
    output_dir: cfg?.output_dir || 'runtime/exports',
    enabled: cfg?.enabled ?? true,
  })
  const set = (k: string, v: any) => setForm((f: any) => ({ ...f, [k]: v }))
  const submit = () => {
    let params: any = {}
    try {
      params = form.paramsText.trim() ? JSON.parse(form.paramsText) : {}
    } catch {
      return alert('params 不是合法的 JSON')
    }
    if (!form.name.trim() || !form.route.trim()) return alert('界面名称与路由必填')
    const body: any = { ...form, params }
    delete body.paramsText
    if (!cfg && !/^[A-Za-z0-9_-]{1,64}$/.test(form.config_id)) return alert('配置 ID 只能包含字母/数字/下划线/连字符')
    onSubmit(body)
  }
  return (
    <Modal title={cfg ? `编辑快照配置 · ${cfg.config_id}` : '新增界面快照配置'} onClose={onClose}>
      <div className="grid grid-cols-2 gap-3">
        <div><label className="label">配置 ID *</label><input className="input" value={form.config_id} disabled={!!cfg} onChange={(e) => set('config_id', e.target.value)} placeholder="如 radar_overview" /></div>
        <div><label className="label">界面名称 *</label><input className="input" value={form.name} onChange={(e) => set('name', e.target.value)} /></div>
        <div className="col-span-2"><label className="label">路由模板 *</label><input className="input font-mono text-xs" value={form.route} onChange={(e) => set('route', e.target.value)} placeholder="/?period={period}&metric={metric}" /></div>
        <div className="col-span-2"><label className="label">参数 params（JSON 对象）</label><textarea className="input font-mono text-xs" rows={5} value={form.paramsText} onChange={(e) => set('paramsText', e.target.value)} /></div>
        <div>
          <label className="label">产物格式</label>
          <select className="input" value={form.format} onChange={(e) => set('format', e.target.value)}>
            {FORMATS.map((f) => <option key={f} value={f}>{f === 'html' ? 'html（离线单文件，默认）' : f === 'png' ? 'png（无头截图）' : 'both（HTML + PNG）'}</option>)}
          </select>
        </div>
        <div><label className="label">视口（PNG 用）</label><input className="input" value={form.viewport} onChange={(e) => set('viewport', e.target.value)} placeholder="1600x1000" /></div>
        <div><label className="label">文件名模板</label><input className="input" value={form.file_template} onChange={(e) => set('file_template', e.target.value)} /></div>
        <div><label className="label">默认输出目录</label><input className="input" value={form.output_dir} onChange={(e) => set('output_dir', e.target.value)} /></div>
        <div><label className="label">截取区域选择器（空=整页）</label><input className="input" value={form.selector} onChange={(e) => set('selector', e.target.value)} /></div>
        <div className="flex items-end gap-4 pb-1">
          <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={form.full_page} onChange={(e) => set('full_page', e.target.checked)} /> 整页</label>
          <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={form.enabled} onChange={(e) => set('enabled', e.target.checked)} /> 启用</label>
        </div>
      </div>
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>取消</button>
        <button className="btn btn-primary" disabled={saving} onClick={submit}>{saving ? '保存中…' : '保存'}</button>
      </div>
    </Modal>
  )
}
