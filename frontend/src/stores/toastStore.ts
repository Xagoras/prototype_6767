/**
 * 全局提示（toast）：成功/失败/提示三类，3.5 秒后自动消失。
 * 此前成功操作只有静默刷新，用户无法确认是否生效。
 */
import { create } from 'zustand'

export type ToastKind = 'success' | 'error' | 'info'

export interface ToastItem {
  id: number
  kind: ToastKind
  text: string
}

interface ToastState {
  items: ToastItem[]
  push: (kind: ToastKind, text: string) => void
  remove: (id: number) => void
}

let seq = 0

export const useToastStore = create<ToastState>((set, get) => ({
  items: [],
  push: (kind, text) => {
    const id = ++seq
    set((s) => ({ items: [...s.items, { id, kind, text }] }))
    setTimeout(() => get().remove(id), 3500)
  },
  remove: (id) => set((s) => ({ items: s.items.filter((t) => t.id !== id) })),
}))

/** 页面内提示出口：const toast = useToast() ; toast.success('已保存') */
export function useToast() {
  const push = useToastStore((s) => s.push)
  return {
    success: (text: string) => push('success', text),
    error: (text: string) => push('error', text),
    info: (text: string) => push('info', text),
  }
}
