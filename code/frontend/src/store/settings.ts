import { create } from 'zustand'
import { apiGet, apiPut } from '../api/client'
import type { Settings } from '../api/types'

interface SettingsState {
  settings: Settings
  loaded: boolean
  load: () => Promise<void>
  update: (patch: Partial<Settings>) => Promise<void>
}

export const useSettings = create<SettingsState>((set, get) => ({
  settings: {
    sign_mode: 'center_out',
    color_scheme: 'red_up',
    scale_mode: 'auto',
    simulated_mode: 'false',
  },
  loaded: false,
  load: async () => {
    if (get().loaded) return
    try {
      const s = await apiGet<Settings>('/api/settings')
      set({ settings: { ...get().settings, ...s }, loaded: true })
    } catch {
      /* 后端暂不可用时保留默认值 */
    }
  },
  update: async (patch) => {
    const s = await apiPut<Settings>('/api/settings', patch)
    set({ settings: { ...get().settings, ...s }, loaded: true })
  },
}))
