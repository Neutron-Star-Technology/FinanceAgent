import { create } from 'zustand'

interface RefreshState {
  version: number
  bump: () => void
}

export const useDataRefresh = create<RefreshState>((set) => ({
  version: 0,
  bump: () => set((s) => ({ version: s.version + 1 })),
}))
