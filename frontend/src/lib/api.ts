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

export const api = {
  authStatus: () => req<{ authenticated: boolean }>('/api/auth/status'),
  login: (pin: string) =>
    req<{ authenticated: boolean }>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ pin }),
    }),
  logout: () => req<{ authenticated: boolean }>('/api/auth/logout', { method: 'POST' }),

  getRadar: (params: {
    include_zero_gain?: boolean
    group?: string | null
    criterion?: string | null
    combo_only?: boolean
    urgent_only?: boolean
  }) => {
    const qs = new URLSearchParams()
    if (params.include_zero_gain) qs.set('include_zero_gain', 'true')
    if (params.group) qs.set('group', params.group)
    if (params.criterion) qs.set('criterion', params.criterion)
    if (params.combo_only) qs.set('combo_only', 'true')
    if (params.urgent_only) qs.set('urgent_only', 'true')
    const suffix = qs.toString() ? `?${qs.toString()}` : ''
    return req<RadarResponse>(`/api/radar${suffix}`)
  },

  getCriteria: () => req<CriteriaResponse>('/api/criteria'),
  getRegisteredActivities: (status?: string) =>
    req<RegisteredActivitiesResponse>(
      `/api/activities/registered${status && status !== 'ALL' ? `?status=${encodeURIComponent(status)}` : ''}`
    ),
  updateRegisteredStatus: (
    activityId: string,
    payload: { reg_status?: RegistrationStatus; reminder_muted?: boolean }
  ) =>
    req<{ ok: boolean; item: unknown }>(
      `/api/activities/${encodeURIComponent(activityId)}/register-status`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    ),
  testReminderNow: () =>
    req<{ status: string; delivered_count: number; channels: { channel: string; ok: boolean }[] }>(
      '/api/notifications/test-reminder',
      { method: 'POST' }
    ),
  updateCriterionStatus: (criterionId: string, status: CriterionStatus) =>
    req<{ criterion: unknown; groups: unknown; totals: unknown }>(
      `/api/criteria/${encodeURIComponent(criterionId)}`,
      {
        method: 'PATCH',
        body: JSON.stringify({ status }),
      }
    ),
  computePlan: (targetScore: number) =>
    req<PlanResponse>('/api/plan', {
      method: 'POST',
      body: JSON.stringify({ target_score: targetScore }),
    }),

  getTickets: () => req<TicketsResponse>('/api/tickets'),
  scanTicketsNow: () => req<Record<string, unknown>>('/api/tickets/scan-now', { method: 'POST' }),
  scanActivitiesNow: () => req<Record<string, unknown>>('/api/activities/scan-now', { method: 'POST' }),

  getSettings: () => req<SettingsResponse>('/api/settings'),
  updateSettings: (patch: Partial<SettingsConfig>) =>
    req<SettingsResponse>('/api/settings', {
      method: 'PATCH',
      body: JSON.stringify(patch),
    }),
  resetAuthPause: () => req<{ ok: boolean }>('/api/settings/reset-auth-pause', { method: 'POST' }),

  getLogs: () => req<LogsResponse>('/api/logs'),
  testNotifyNow: () =>
    req<{ status: string; delivered_count: number; channels: { channel: string; ok: boolean; error?: string; latency_ms?: number }[] }>(
      '/api/notifications/test-now',
      { method: 'POST' }
    ),
  testNotifyDelayed: (delayMinutes: number) =>
    req<ScheduledTest>('/api/notifications/test-delayed', {
      method: 'POST',
      body: JSON.stringify({ delay_minutes: delayMinutes }),
    }),
  flushDigest: () => req<{ flushed: number; status: string }>('/api/notifications/flush-digest', { method: 'POST' }),

  importJson: (payload: Record<string, unknown>) =>
    req<{ ok: boolean; imported_activities: number; imported_criteria: number; imported_groups: number }>(
      '/api/sync/import',
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    ),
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
