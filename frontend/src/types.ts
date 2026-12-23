export type CriterionStatus = 'MISSING' | 'PENDING' | 'EARNED'
export type RegistrationStatus = 'REGISTERED_UPCOMING' | 'PENDING_PROOF' | 'APPROVED' | 'REJECTED'

export interface RegisteredActivityItem {
  activity_id: string
  title: string
  organizer: string
  location: string
  start_at_iso: string
  end_at_iso: string
  url: string
  criteria_ids: string[]
  criteria_details: {
    id: string
    code: string
    name: string
    group_id: string
    points: number
  }[]
  points_hint: number
  effective_points: number
  reg_status: RegistrationStatus
  reminder_muted: boolean
  is_manual: boolean
  is_demo: boolean
  source: string
  updated_at: string
}

export interface RegisteredActivitiesResponse {
  items: RegisteredActivityItem[]
  sync_status?: SyncStatusItem
  summary: {
    total: number
    upcoming_count: number
    pending_proof_count: number
    approved_count: number
    pending_points: number
  }
}

export interface CompletedSummary {
  full_groups_count: number
  full_groups_labels: string[]
  full_criteria_count: number
  all_groups_full: boolean
}

export interface GroupSummary {
  id: string
  code: string
  name: string
  short_name: string
  max_points: number
  earned_points: number
  pending_points: number
  effective_current: number
  remaining_cap: number
  is_maxed: boolean
  is_group_full?: boolean
  sort_order: number
}

export interface DrlTotals {
  max_points: number
  earned_points: number
  pending_points: number
  current_score: number
  remaining_headroom: number
  classification: string
}

export interface CriterionItem {
  id: string
  group_id: string
  code: string
  name: string
  description?: string
  points: number
  status: CriterionStatus
  manual_override?: boolean
  open_activities_count?: number
  is_criterion_full?: boolean
  is_parent_group_full?: boolean
  is_demo?: boolean
}

export interface GroupBreakdown {
  group_id: string
  group_code: string
  group_short_name: string
  raw_points: number
  remaining_cap: number
  effective_gain: number
  capped: boolean
}

export interface EvaluatedActivity {
  id: string
  title: string
  organizer: string
  location: string
  deadline: string
  start_time: string
  end_time: string
  url: string
  status: string
  slots_remaining: number | null
  slots_total: number | null
  criteria_ids: string[]
  source: string
  is_demo: boolean
  effective_gain: number
  projected_total: number
  missing_criteria: CriterionItem[]
  missing_count: number
  group_breakdown: GroupBreakdown[]
  owned_criteria: CriterionItem[]
  capped_criteria: CriterionItem[]
  gain_status: 'recommended' | 'no_gain' | 'closed'
  is_hidden_by_default: boolean
  filter_reason: string
}

export interface RadarResponse {
  groups: GroupSummary[]
  totals: DrlTotals
  activities: EvaluatedActivity[]
  hidden_count: number
  total_activities: number
  registered_count?: number
  open_count_by_criterion: Record<string, number>
  demo_mode: boolean
  count_pending_as_owned: boolean
  target_score: number
  quiet_hours_active: boolean
  sync_statuses: Record<string, SyncStatusItem>
  next_runs: Record<string, string | null>
}

export interface SyncStatusItem {
  source?: string
  last_run_at?: string | null
  last_success_at?: string | null
  last_error?: string | null
  auth_fail_count?: number
  auth_alert_sent?: number
  items_count?: number
  mode_used?: string
}

export interface TicketEvent {
  event_id: string
  title: string
  time_text: string
  location: string
  status: string
  remaining_slots: number | null
  total_slots: number | null
  url: string
  category: 'upcoming' | 'past'
  is_demo: boolean
  first_seen_at: string
  last_seen_at: string
}

export interface ChannelReport {
  channel: string
  ok: boolean
  status_code?: number
  latency_ms?: number | null
  error?: string | null
}

export interface NotificationLog {
  id: number
  event_type: string
  ref_id: string
  title: string
  body: string
  url: string
  channels: ChannelReport[]
  status: string
  created_at: string
}

export interface TicketsResponse {
  events: TicketEvent[]
  upcoming: TicketEvent[]
  past: TicketEvent[]
  alert_logs: NotificationLog[]
  interval_sec: number
  sync_status: SyncStatusItem
  next_run: string | null
  demo_mode: boolean
}

export interface CriteriaResponse {
  groups: GroupSummary[]
  totals: DrlTotals
  criteria: CriterionItem[]
  completed_summary?: CompletedSummary
  count_pending_as_owned: boolean
  demo_mode: boolean
}

export interface PlanResponse {
  target_score: number
  current_score: number
  needed_points: number
  reached: boolean
  projected_score: number
  projected_gain: number
  algorithm: string
  selected_activities: EvaluatedActivity[]
  group_projections: {
    id: string
    code: string
    short_name: string
    max_points: number
    before: number
    added: number
    after: number
  }[]
}

export interface ScheduledTest {
  job_id: string
  delay_minutes: number
  scheduled_at: string
  fire_at: string
  status: string
}

export interface SettingsConfig {
  demo_mode: boolean
  count_pending_as_owned: boolean
  min_notify_points: number
  auto_notify_hoatdong: boolean
  slot_alert_threshold: number
  quiet_hours_enabled: boolean
  quiet_hours_start: string
  quiet_hours_end: string
  bypass_quiet_for_datve: boolean
  reminders_enabled: boolean
  reminder_tiers: string[]
  bypass_quiet_for_urgent_reminders: boolean
  hoatdong_interval_min: number
  datve_interval_sec: number
  criteria_interval_min: number
  target_score: number
  ntfy_enabled: boolean
  ntfy_server: string
  ntfy_topic: string
  pushplus_enabled: boolean
  pushplus_token: string
  pushplus_token_configured?: boolean
  wxpusher_enabled: boolean
  wxpusher_app_token: string
  wxpusher_app_token_configured?: boolean
  wxpusher_uid: string
  telegram_enabled: boolean
  telegram_bot_token: string
  telegram_bot_token_configured?: boolean
  telegram_chat_id: string
}

export interface SettingsResponse {
  config: SettingsConfig
  enabled_channels: string[]
  auth_summary: {
    mode_a_configured: boolean
    mode_b_profile_present: boolean
    mode_c_enabled: boolean
    discovered_ictsv_exists: boolean
    auth_fail_count: number
    auth_alert_sent: boolean
    paused: boolean
    last_error?: string | null
  }
  sync_statuses: Record<string, SyncStatusItem>
  pending_queue_count: number
  scheduled_tests: ScheduledTest[]
  bookmarklet: string
  tampermonkey_url: string
  app_base_url: string
  next_runs: Record<string, string | null>
}

export interface SeenActivityLog {
  activity_id: string
  title: string
  first_seen_at: string
  status: string
  effective_gain: number
  reason: string
  notified_at: string | null
}

export interface LogsResponse {
  notifications: NotificationLog[]
  seen_activities: SeenActivityLog[]
  queued: { id: number; title: string; effective_gain: number; created_at: string }[]
}
