import type {
  CriteriaResponse,
  CriterionStatus,
  LogsResponse,
  PlanResponse,
  RadarResponse,
  RegisteredActivitiesResponse,
  RegistrationStatus,
  ScheduledTest,
  SettingsConfig,
  SettingsResponse,
  TicketsResponse,
} from '../types'
import {
  clearPagesKey,
  getCachedSnapshot,
  getStoredPagesKey,
  loadSnapshotIfSaved,
  unlockAndLoadSnapshot,
} from './staticSnapshot'

export const IS_PAGES_MODE = import.meta.env.VITE_PAGES_MODE === 'true'

async function req<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers || {}),
    },
    ...init,
  })
  if (!res.ok) {
    let msg = `HTTP ${res.status}`
    try {
      const data = await res.json()
      if (data?.detail) msg = String(data.detail)
    } catch {
      // ignore
    }
    const err = new Error(msg) as Error & { status?: number }
    err.status = res.status
    throw err
  }
  return res.json() as Promise<T>
}

function getSnapOrThrow() {
  const s = getCachedSnapshot()
  if (!s) throw new Error('Chưa giải mã dữ liệu.')
  return s
}

export const api = {
  getSnapshotTime: (): string | null => getCachedSnapshot()?.exported_at || null,

  authStatus: async () => {
    if (IS_PAGES_MODE) {
      return { authenticated: await loadSnapshotIfSaved() }
    }
    return req<{ authenticated: boolean }>('/api/auth/status')
  },
  login: async (pin: string) => {
    if (IS_PAGES_MODE) {
      await unlockAndLoadSnapshot(pin, true)
      return { authenticated: true }
    }
    return req<{ authenticated: boolean }>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ pin }),
    })
  },
  logout: async () => {
    if (IS_PAGES_MODE) {
      clearPagesKey()
      return { authenticated: false }
    }
    return req<{ authenticated: boolean }>('/api/auth/logout', { method: 'POST' })
  },

  getRadar: async (params: {
    include_zero_gain?: boolean
    group?: string | null
    criterion?: string | null
    combo_only?: boolean
    urgent_only?: boolean
  }) => {
    if (IS_PAGES_MODE) {
      const snap = getSnapOrThrow()
      const base = snap.radar
      let acts = [...base.activities]
      if (!params.include_zero_gain) {
        acts = acts.filter((a) => !a.is_hidden_by_default)
      }
      if (params.group) {
        acts = acts.filter((a) => a.missing_criteria.some((c) => c.group_id === params.group))
      }
      if (params.criterion) {
        acts = acts.filter((a) => a.criteria_ids.includes(params.criterion!))
      }
      if (params.combo_only) {
        acts = acts.filter((a) => a.missing_count >= 2)
      }
      if (params.urgent_only) {
        const now = Date.now()
        acts = acts.filter((a) => {
          if (!a.deadline) return false
          const dt = new Date(a.deadline).getTime()
          return !Number.isNaN(dt) && dt - now <= 3 * 86400 * 1000
        })
      }
      return { ...base, activities: acts } as RadarResponse
    }
    const qs = new URLSearchParams()
    if (params.include_zero_gain) qs.set('include_zero_gain', 'true')
    if (params.group) qs.set('group', params.group)
    if (params.criterion) qs.set('criterion', params.criterion)
    if (params.combo_only) qs.set('combo_only', 'true')
    if (params.urgent_only) qs.set('urgent_only', 'true')
    const suffix = qs.toString() ? `?${qs.toString()}` : ''
    return req<RadarResponse>(`/api/radar${suffix}`)
  },

  getCriteria: async () => {
    if (IS_PAGES_MODE) return getSnapOrThrow().criteria
    return req<CriteriaResponse>('/api/criteria')
  },
  getRegisteredActivities: async (status?: string) => {
    if (IS_PAGES_MODE) {
      const reg = getSnapOrThrow().registered
      if (!status || status === 'ALL') return reg
      return { ...reg, items: reg.items.filter((i) => i.reg_status === status) }
    }
    return req<RegisteredActivitiesResponse>(
      `/api/activities/registered${status && status !== 'ALL' ? `?status=${encodeURIComponent(status)}` : ''}`
    )
  },
  updateRegisteredStatus: async (
    activityId: string,
    payload: { reg_status?: RegistrationStatus; reminder_muted?: boolean }
  ) => {
    if (IS_PAGES_MODE) {
      throw new Error('Bản GitHub Pages là chế độ xem 24/7 — hãy chỉnh sửa trực tiếp trên server laptop/VPS.')
    }
    return req<{ ok: boolean; item: unknown }>(
      `/api/activities/${encodeURIComponent(activityId)}/register-status`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    )
  },
  testReminderNow: async () => {
    if (IS_PAGES_MODE) {
      throw new Error('Chỉ gửi thử trực tiếp từ server laptop/VPS.')
    }
    return req<{ status: string; delivered_count: number; channels: { channel: string; ok: boolean }[] }>(
      '/api/notifications/test-reminder',
      { method: 'POST' }
    )
  },
  updateCriterionStatus: async (criterionId: string, status: CriterionStatus) => {
    if (IS_PAGES_MODE) {
      throw new Error('Bản GitHub Pages là chế độ xem 24/7 — hãy đổi trạng thái trên server laptop/VPS.')
    }
    return req<{ criterion: unknown; groups: unknown; totals: unknown }>(
      `/api/criteria/${encodeURIComponent(criterionId)}`,
      {
        method: 'PATCH',
        body: JSON.stringify({ status }),
      }
    )
  },
  computePlan: async (targetScore: number) => {
    if (IS_PAGES_MODE) {
      const snap = getSnapOrThrow()
      const plan = snap.plans[String(targetScore)] || snap.plans['90']
      if (!plan) throw new Error('Không tìm thấy lộ trình mẫu.')
      return plan
    }
    return req<PlanResponse>('/api/plan', {
      method: 'POST',
      body: JSON.stringify({ target_score: targetScore }),
    })
  },

  getTickets: async () => {
    if (IS_PAGES_MODE) return getSnapOrThrow().tickets
    return req<TicketsResponse>('/api/tickets')
  },
  scanTicketsNow: async () => {
    if (IS_PAGES_MODE) {
      const key = getStoredPagesKey()
      if (key) await unlockAndLoadSnapshot(key, true)
      return { ok: true }
    }
    return req<Record<string, unknown>>('/api/tickets/scan-now', { method: 'POST' })
  },
  scanActivitiesNow: async () => {
    if (IS_PAGES_MODE) {
      const key = getStoredPagesKey()
      if (key) await unlockAndLoadSnapshot(key, true)
      return { ok: true }
    }
    return req<Record<string, unknown>>('/api/activities/scan-now', { method: 'POST' })
  },

  getSettings: async () => {
    if (IS_PAGES_MODE) return getSnapOrThrow().settings
    return req<SettingsResponse>('/api/settings')
  },
  updateSettings: async (patch: Partial<SettingsConfig>) => {
    if (IS_PAGES_MODE) {
      throw new Error('Cài đặt chỉ lưu trên server laptop/VPS hoặc GitHub Secrets.')
    }
    return req<SettingsResponse>('/api/settings', {
      method: 'PATCH',
      body: JSON.stringify(patch),
    })
  },
  resetAuthPause: async () => {
    if (IS_PAGES_MODE) return { ok: true }
    return req<{ ok: boolean }>('/api/settings/reset-auth-pause', { method: 'POST' })
  },

  getLogs: async () => {
    if (IS_PAGES_MODE) return getSnapOrThrow().logs
    return req<LogsResponse>('/api/logs')
  },
  testNotifyNow: async () => {
    if (IS_PAGES_MODE) throw new Error('Chỉ gửi thử trực tiếp từ server laptop/VPS.')
    return req<{ status: string; delivered_count: number; channels: { channel: string; ok: boolean; error?: string; latency_ms?: number }[] }>(
      '/api/notifications/test-now',
      { method: 'POST' }
    )
  },
  testNotifyDelayed: async (delayMinutes: number) => {
    if (IS_PAGES_MODE) throw new Error('Chỉ đặt lịch gửi thử trên server laptop/VPS.')
    return req<ScheduledTest>('/api/notifications/test-delayed', {
      method: 'POST',
      body: JSON.stringify({ delay_minutes: delayMinutes }),
    })
  },
  flushDigest: async () => {
    if (IS_PAGES_MODE) throw new Error('Bản tin sáng tự gửi từ GitHub Actions lúc 06:30.')
    return req<{ flushed: number; status: string }>('/api/notifications/flush-digest', { method: 'POST' })
  },

  importJson: async (payload: Record<string, unknown>) => {
    if (IS_PAGES_MODE) throw new Error('Hãy nhập JSON trên server laptop/VPS.')
    return req<{ ok: boolean; imported_activities: number; imported_criteria: number; imported_groups: number }>(
      '/api/sync/import',
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    )
  },
}

export function formatDeadline(iso: string): string {
  if (!iso) return 'Chưa có hạn ĐK'
  const dt = new Date(iso)
  if (Number.isNaN(dt.getTime())) return iso
  const now = Date.now()
  const diffHours = Math.round((dt.getTime() - now) / 36e5)
  const day = String(dt.getDate()).padStart(2, '0')
  const mon = String(dt.getMonth() + 1).padStart(2, '0')
  const hh = String(dt.getHours()).padStart(2, '0')
  const mm = String(dt.getMinutes()).padStart(2, '0')
  if (diffHours > 0 && diffHours <= 48) {
    return `${hh}:${mm} ${day}/${mon} (còn ${diffHours}g)`
  }
  if (diffHours > 48 && diffHours <= 240) {
    return `${hh}:${mm} ${day}/${mon} (còn ${Math.round(diffHours / 24)} ngày)`
  }
  return `${hh}:${mm} ${day}/${mon}`
}

export function formatRelativeTime(iso?: string | null): string {
  if (!iso) return 'Chưa quét'
  const dt = new Date(iso)
  if (Number.isNaN(dt.getTime())) return '—'
  const sec = Math.max(0, Math.round((Date.now() - dt.getTime()) / 1000))
  if (sec < 60) return `${sec} giây trước`
  if (sec < 3600) return `${Math.floor(sec / 60)} phút trước`
  if (sec < 86400) return `${Math.floor(sec / 3600)} giờ trước`
  return `${Math.floor(sec / 86400)} ngày trước`
}
