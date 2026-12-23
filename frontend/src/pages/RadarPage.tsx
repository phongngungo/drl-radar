import { useCallback, useEffect, useState } from 'react'
import {
  Bell,
  BellOff,
  CheckCircle2,
  Clock,
  ExternalLink,
  Eye,
  EyeOff,
  Filter,
  MapPin,
  RefreshCw,
  X,
} from 'lucide-react'
import { api, formatDeadline } from '../lib/api'
import type {
  EvaluatedActivity,
  RadarResponse,
  RegisteredActivitiesResponse,
  RegisteredActivityItem,
  RegistrationStatus,
} from '../types'

interface RadarPageProps {
  initialCriterion?: string | null
  onClearCriterion?: () => void
  onScoreChanged?: (score: number, maxPoints: number, demoMode: boolean) => void
}

const REG_STATUS_META: Record<RegistrationStatus, { label: string; cls: string }> = {
  REGISTERED_UPCOMING: {
    label: 'Sắp diễn ra',
    cls: 'bg-hust-tint dark:bg-hust-darkTint border-[#FECACA] dark:border-[#7F1D1D] text-hust',
  },
  PENDING_PROOF: {
    label: 'Chờ duyệt minh chứng',
    cls: 'bg-[#FFFBEB] dark:bg-[#2A200D] border-[#FDE68A] dark:border-[#78350F] text-[#B45309] dark:text-[#FCD34D]',
  },
  APPROVED: {
    label: 'Đã cộng điểm',
    cls: 'bg-[#F0FDF4] dark:bg-[#0D2818] border-[#BBF7D0] dark:border-[#14532D] text-[#15803D] dark:text-[#86EFAC]',
  },
  REJECTED: {
    label: 'Không đạt minh chứng',
    cls: 'bg-subtle-light dark:bg-subtle-dark border-line-light dark:border-line-dark text-[#71717A]',
  },
}

function getCountdownInfo(startIso: string, endIso: string): { text: string; urgent: boolean } | null {
  if (!startIso) return null
  const startMs = new Date(startIso).getTime()
  const endMs = endIso ? new Date(endIso).getTime() : startMs + 4 * 3600 * 1000
  if (Number.isNaN(startMs)) return null
  const nowMs = Date.now()
  if (nowMs >= startMs && nowMs <= endMs) {
    return { text: 'Đang diễn ra', urgent: true }
  }
  const diffMin = Math.round((startMs - nowMs) / 60000)
  if (diffMin <= 0) return null
  if (diffMin < 60) return { text: `Còn ${diffMin}p`, urgent: true }
  const diffHours = Math.floor(diffMin / 60)
  const remMin = diffMin % 60
  if (diffHours < 24) {
    return {
      text: remMin > 0 ? `Còn ${diffHours}g ${remMin}p` : `Còn ${diffHours}g`,
      urgent: diffHours < 3,
    }
  }
  const days = Math.floor(diffHours / 24)
  return { text: `Còn ${days} ngày`, urgent: false }
}

function formatRegTime(startIso: string, endIso: string): string {
  if (!startIso) return 'Chưa có lịch'
  const s = new Date(startIso)
  if (Number.isNaN(s.getTime())) return startIso
  const pad = (n: number) => String(n).padStart(2, '0')
  const dateS = `${pad(s.getDate())}/${pad(s.getMonth() + 1)}/${s.getFullYear()}`
  const timeS = `${pad(s.getHours())}:${pad(s.getMinutes())}`
  if (!endIso) return `${timeS} (${dateS})`
  const e = new Date(endIso)
  if (Number.isNaN(e.getTime())) return `${timeS} (${dateS})`
  const dateE = `${pad(e.getDate())}/${pad(e.getMonth() + 1)}/${e.getFullYear()}`
  const timeE = `${pad(e.getHours())}:${pad(e.getMinutes())}`
  return dateS === dateE ? `${timeS} - ${timeE} (${dateS})` : `${timeS} ${dateS} - ${timeE} ${dateE}`
}

export default function RadarPage({
  initialCriterion = null,
  onClearCriterion,
  onScoreChanged,
}: RadarPageProps) {
  const [activeTab, setActiveTab] = useState<'recommended' | 'registered'>('recommended')
  const [data, setData] = useState<RadarResponse | null>(null)
  const [regData, setRegData] = useState<RegisteredActivitiesResponse | null>(null)
  const [regFilter, setRegFilter] = useState<'ALL' | RegistrationStatus>('ALL')
  const [loading, setLoading] = useState(true)
  const [scanning, setScanning] = useState(false)
  const [error, setError] = useState('')
  const [includeZero, setIncludeZero] = useState(false)
  const [groupFilter, setGroupFilter] = useState<string | null>(null)
  const [comboOnly, setComboOnly] = useState(false)
  const [urgentOnly, setUrgentOnly] = useState(false)
  const [criterionFilter, setCriterionFilter] = useState<string | null>(initialCriterion)
  const [busyId, setBusyId] = useState<string | null>(null)

  useEffect(() => {
    setCriterionFilter(initialCriterion)
    if (initialCriterion) setActiveTab('recommended')
  }, [initialCriterion])

  const load = useCallback(async () => {
    setError('')
    try {
      const [res, reg] = await Promise.all([
        api.getRadar({
          include_zero_gain: includeZero,
          group: groupFilter,
          criterion: criterionFilter,
          combo_only: comboOnly,
          urgent_only: urgentOnly,
        }),
        api.getRegisteredActivities(regFilter),
      ])
      setData(res)
      setRegData(reg)
      onScoreChanged?.(res.totals.current_score, res.totals.max_points, res.demo_mode)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không tải được dữ liệu Radar.')
    } finally {
      setLoading(false)
    }
  }, [includeZero, groupFilter, criterionFilter, comboOnly, urgentOnly, regFilter, onScoreChanged])

  useEffect(() => {
    load()
  }, [load])

  const handleScanNow = async () => {
    setScanning(true)
    try {
      await api.scanActivitiesNow()
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Lỗi quét hoạt động.')
    } finally {
      setScanning(false)
    }
  }

  const handleMarkRegistered = async (act: EvaluatedActivity) => {
    setBusyId(act.id)
    try {
      await api.updateRegisteredStatus(act.id, { reg_status: 'REGISTERED_UPCOMING' })
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không thể đánh dấu đã đăng ký.')
    } finally {
      setBusyId(null)
    }
  }

  const handleToggleMute = async (item: RegisteredActivityItem) => {
    setBusyId(item.activity_id)
    try {
      await api.updateRegisteredStatus(item.activity_id, { reminder_muted: !item.reminder_muted })
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không thể cập nhật nhắc lịch.')
    } finally {
      setBusyId(null)
    }
  }

  const handleChangeRegStatus = async (item: RegisteredActivityItem, status: RegistrationStatus) => {
    setBusyId(item.activity_id)
    try {
      await api.updateRegisteredStatus(item.activity_id, { reg_status: status })
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không thể cập nhật trạng thái.')
    } finally {
      setBusyId(null)
    }
  }

  if (loading && !data) {
    return (
      <div className="space-y-4">
        <div className="h-36 bg-surface-light dark:bg-surface-dark border border-line-light dark:border-line-dark animate-pulse" />
        <div className="h-28 bg-surface-light dark:bg-surface-dark border border-line-light dark:border-line-dark animate-pulse" />
      </div>
    )
  }

  if (!data) {
    return (
      <div className="bg-surface-light dark:bg-surface-dark border border-line-light dark:border-line-dark p-6 text-sm text-[#DC2626]">
        {error || 'Chưa có dữ liệu.'}
      </div>
    )
  }

  const { totals, groups, activities, hidden_count, target_score } = data
  const gapToTarget = Math.max(0, Math.round((target_score - totals.current_score) * 100) / 100)
  const targetLabel = target_score >= 90 ? 'Xuất sắc' : target_score >= 80 ? 'Tốt' : 'Khá'
  const regCount = regData?.summary.total ?? data.registered_count ?? 0

  return (
    <div className="space-y-4">
      {/* Header row */}
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold tracking-tight">Radar ĐRL</h2>
          <p className="text-xs text-[#71717A] dark:text-[#A1A1AA] mt-0.5">
            Đề xuất hoạt động mở khóa tiêu chí thiếu và theo dõi lịch hoạt động đã đăng ký.
          </p>
        </div>
        <button
          onClick={handleScanNow}
          disabled={scanning}
          className="h-9 px-3 border border-line-light dark:border-line-dark bg-surface-light dark:bg-surface-dark hover:bg-subtle-light dark:hover:bg-subtle-dark text-xs font-medium flex items-center gap-1.5 shrink-0 transition-colors"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${scanning ? 'animate-spin' : ''}`} />
          <span>{scanning ? 'Đang quét' : 'Đồng bộ'}</span>
        </button>
      </div>

      {/* 2-Tab Segmented Switcher */}
      <div className="grid grid-cols-2 border border-line-light dark:border-line-dark bg-surface-light dark:bg-surface-dark p-0.5">
        <button
          onClick={() => setActiveTab('recommended')}
          className={`h-9 text-xs font-semibold transition-colors ${
            activeTab === 'recommended'
              ? 'bg-[#18181B] text-white dark:bg-[#F4F4F5] dark:text-[#18181B]'
              : 'text-[#52525B] dark:text-[#A1A1AA] hover:bg-subtle-light dark:hover:bg-subtle-dark'
          }`}
        >
          Đề xuất cần cày
        </button>
        <button
          onClick={() => setActiveTab('registered')}
          className={`h-9 text-xs font-semibold transition-colors tabular ${
            activeTab === 'registered'
              ? 'bg-hust text-white'
              : 'text-[#52525B] dark:text-[#A1A1AA] hover:bg-subtle-light dark:hover:bg-subtle-dark'
          }`}
        >
          Đã đăng ký ({regCount})
        </button>
      </div>

      {error && (
        <div className="text-xs text-[#DC2626] bg-[#FEF2F2] dark:bg-hust-darkTint border border-[#FECACA] dark:border-[#7F1D1D] px-3 py-2">
          {error}
        </div>
      )}

      {activeTab === 'recommended' ? (
        <>
          {/* Compact Summary Strip */}
          <section className="bg-surface-light dark:bg-surface-dark border border-line-light dark:border-line-dark p-4 sm:p-5">
            <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-3 pb-4 border-b border-line-light dark:border-line-dark">
              <div>
                <div className="text-[11px] uppercase tracking-wider font-semibold text-[#71717A] dark:text-[#A1A1AA]">
                  Điểm rèn luyện dự kiến
                </div>
                <div className="flex items-baseline gap-2 mt-1">
                  <span className="tabular text-3xl font-bold tracking-tight">
                    {totals.current_score}
                  </span>
                  <span className="tabular text-sm text-[#71717A] dark:text-[#A1A1AA]">
                    / {totals.max_points}
                  </span>
                  <span className="ml-1 text-[11px] font-semibold px-2 py-0.5 border border-line-light dark:border-line-dark bg-subtle-light dark:bg-subtle-dark">
                    {totals.classification}
                  </span>
                </div>
              </div>

              <div className="text-left sm:text-right">
                {gapToTarget > 0 ? (
                  <p className="text-xs text-[#52525B] dark:text-[#D4D4D8]">
                    Thiếu <strong className="tabular text-hust font-semibold">{gapToTarget}đ</strong> để đạt{' '}
                    <strong className="font-semibold">
                      {targetLabel} <span className="tabular">{target_score}đ</span>
                    </strong>
                  </p>
                ) : (
                  <p className="text-xs font-medium text-[#15803D] flex items-center sm:justify-end gap-1">
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    <span>Đã đạt mục tiêu {target_score}đ</span>
                  </p>
                )}
                <p className="text-[11px] text-[#71717A] dark:text-[#A1A1AA] mt-0.5 tabular">
                  Đã duyệt {totals.earned_points}đ · Chờ duyệt {totals.pending_points}đ
                  {data.count_pending_as_owned ? ' (đã tính)' : ' (chưa tính)'}
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-5 gap-3 pt-4">
              {groups.map((g) => {
                const pctEarned = Math.min(100, (g.earned_points / g.max_points) * 100)
                const pctTotal = Math.min(100, (g.effective_current / g.max_points) * 100)
                const pctPending = Math.max(0, pctTotal - pctEarned)
                return (
                  <button
                    key={g.id}
                    onClick={() => setGroupFilter((prev) => (prev === g.id ? null : g.id))}
                    className={`text-left p-2 -m-1 transition-colors border ${
                      groupFilter === g.id
                        ? 'border-hust bg-hust-tint dark:bg-hust-darkTint'
                        : 'border-transparent hover:bg-subtle-light dark:hover:bg-subtle-dark'
                    }`}
                  >
                    <div className="flex items-center justify-between text-[11px] mb-1">
                      <span className="font-semibold">{g.code}</span>
                      <span className="tabular text-[#52525B] dark:text-[#A1A1AA]">
                        {g.effective_current}/{g.max_points}
                      </span>
                    </div>
                    <div className="h-1.5 bg-subtle-light dark:bg-subtle-dark overflow-hidden flex">
                      <div
                        className={g.is_maxed ? 'bg-[#15803D]' : 'bg-[#18181B] dark:bg-[#E4E4E7]'}
                        style={{ width: `${pctEarned}%` }}
                      />
                      {pctPending > 0 && (
                        <div className="bg-[#B45309]" style={{ width: `${pctPending}%` }} />
                      )}
                    </div>
                    <div className="text-[10px] mt-1 text-[#71717A] dark:text-[#A1A1AA] truncate">
                      {g.is_maxed ? (
                        <span className="text-[#15803D] font-medium">Chạm trần</span>
                      ) : (
                        <span>Còn thiếu <span className="tabular">{g.remaining_cap}đ</span></span>
                      )}
                    </div>
                  </button>
                )
              })}
            </div>
          </section>

          {/* Filter Bar */}
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              onClick={() => {
                setGroupFilter(null)
                setComboOnly(false)
                setUrgentOnly(false)
                setCriterionFilter(null)
                onClearCriterion?.()
              }}
              className={`h-8 px-2.5 text-xs font-medium border transition-colors ${
                !groupFilter && !comboOnly && !urgentOnly && !criterionFilter
                  ? 'bg-[#18181B] text-white border-[#18181B] dark:bg-[#F4F4F5] dark:text-[#18181B]'
                  : 'bg-surface-light dark:bg-surface-dark border-line-light dark:border-line-dark hover:bg-subtle-light dark:hover:bg-subtle-dark'
              }`}
            >
              Tất cả cần cày
            </button>

            {groups.map((g) => (
              <button
                key={g.id}
                onClick={() => setGroupFilter((prev) => (prev === g.id ? null : g.id))}
                className={`h-8 px-2.5 text-xs font-medium border transition-colors ${
                  groupFilter === g.id
                    ? 'bg-hust text-white border-hust'
                    : 'bg-surface-light dark:bg-surface-dark border-line-light dark:border-line-dark hover:bg-subtle-light dark:hover:bg-subtle-dark'
                }`}
              >
                {g.code}
              </button>
            ))}

            <button
              onClick={() => setComboOnly((v) => !v)}
              className={`h-8 px-2.5 text-xs font-medium border transition-colors ${
                comboOnly
                  ? 'bg-hust text-white border-hust'
                  : 'bg-surface-light dark:bg-surface-dark border-line-light dark:border-line-dark hover:bg-subtle-light dark:hover:bg-subtle-dark'
              }`}
            >
              Combo nhiều điểm
            </button>

            <button
              onClick={() => setUrgentOnly((v) => !v)}
              className={`h-8 px-2.5 text-xs font-medium border transition-colors ${
                urgentOnly
                  ? 'bg-hust text-white border-hust'
                  : 'bg-surface-light dark:bg-surface-dark border-line-light dark:border-line-dark hover:bg-subtle-light dark:hover:bg-subtle-dark'
              }`}
            >
              Sắp hết hạn
            </button>

            <button
              onClick={() => setIncludeZero((v) => !v)}
              className={`h-8 px-2.5 text-xs font-medium border ml-auto flex items-center gap-1.5 transition-colors ${
                includeZero
                  ? 'border-[#B45309] text-[#B45309] bg-[#FFFBEB] dark:bg-[#2A200D]'
                  : 'bg-surface-light dark:bg-surface-dark border-line-light dark:border-line-dark text-[#52525B] dark:text-[#A1A1AA]'
              }`}
            >
              {includeZero ? <Eye className="w-3.5 h-3.5" /> : <EyeOff className="w-3.5 h-3.5" />}
              <span>
                Hiện dư / hết hạn (<span className="tabular">{hidden_count}</span>)
              </span>
            </button>
          </div>

          {criterionFilter && (
            <div className="flex items-center justify-between text-xs bg-hust-tint dark:bg-hust-darkTint border border-[#FECACA] dark:border-[#7F1D1D] px-3 py-2">
              <span className="flex items-center gap-1.5">
                <Filter className="w-3.5 h-3.5 text-hust" />
                Đang lọc theo tiêu chí <strong className="tabular">{criterionFilter}</strong>
              </span>
              <button
                onClick={() => {
                  setCriterionFilter(null)
                  onClearCriterion?.()
                }}
                className="text-hust font-medium flex items-center gap-1"
              >
                <X className="w-3.5 h-3.5" /> Bỏ lọc
              </button>
            </div>
          )}

          {/* Activity Feed */}
          {activities.length === 0 ? (
            <div className="bg-surface-light dark:bg-surface-dark border border-line-light dark:border-line-dark p-8 text-center">
              <p className="text-sm font-medium">Không có hoạt động khớp bộ lọc hiện tại.</p>
              <p className="text-xs text-[#71717A] dark:text-[#A1A1AA] mt-1">
                {hidden_count > 0
                  ? `Đang ẩn ${hidden_count} hoạt động đã đủ tiêu chí, chạm trần nhóm hoặc hết hạn.`
                  : 'Bấm "Đồng bộ" để quét hoạt động mới từ CTSV.'}
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              {activities.map((act) => {
                const isZero = act.effective_gain <= 0 || act.gain_status === 'closed'
                return (
                  <article
                    key={act.id}
                    className={`bg-surface-light dark:bg-surface-dark border p-4 transition-colors ${
                      isZero
                        ? 'border-line-light dark:border-line-dark opacity-70'
                        : 'border-line-light dark:border-line-dark hover:border-[#A1A1AA] dark:hover:border-[#52525B]'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0 flex-1">
                        <h3 className="text-sm font-semibold leading-snug">{act.title}</h3>
                        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-[#52525B] dark:text-[#A1A1AA] mt-1.5">
                          {act.organizer && <span>{act.organizer}</span>}
                          {act.deadline && (
                            <span className="inline-flex items-center gap-1 tabular">
                              <Clock className="w-3 h-3" />
                              {formatDeadline(act.deadline)}
                            </span>
                          )}
                          {act.location && (
                            <span className="inline-flex items-center gap-1">
                              <MapPin className="w-3 h-3" />
                              {act.location}
                            </span>
                          )}
                        </div>
                      </div>

                      <div className="shrink-0 text-right">
                        <div
                          className={`tabular text-sm font-bold px-2.5 py-1 border ${
                            isZero
                              ? 'bg-subtle-light dark:bg-subtle-dark border-line-light dark:border-line-dark text-[#71717A]'
                              : 'bg-hust-tint dark:bg-hust-darkTint border-[#FECACA] dark:border-[#7F1D1D] text-hust'
                          }`}
                        >
                          {act.effective_gain <= 0 ? '+0đ' : `+${act.effective_gain}đ`}
                        </div>
                        {!isZero && act.missing_count > 1 && (
                          <div className="text-[10px] text-[#71717A] dark:text-[#A1A1AA] mt-0.5 tabular">
                            {act.missing_count} tiêu chí
                          </div>
                        )}
                      </div>
                    </div>

                    {act.missing_criteria.length > 0 ? (
                      <div className="mt-3 flex flex-wrap gap-1.5">
                        {act.missing_criteria.map((c) => (
                          <span
                            key={c.id}
                            className="inline-flex items-center gap-1.5 text-[11px] bg-subtle-light dark:bg-subtle-dark border border-line-light dark:border-line-dark px-2 py-0.5"
                          >
                            <strong className="tabular font-semibold">{c.code}</strong>
                            <span className="truncate max-w-[260px]">{c.name}</span>
                            <span className="tabular text-[#15803D] font-medium">+{c.points}đ</span>
                          </span>
                        ))}
                      </div>
                    ) : (
                      <div className="mt-3 text-[11px] text-[#71717A] dark:text-[#A1A1AA]">
                        Đã lọc: {act.filter_reason}
                      </div>
                    )}

                    <div className="mt-3 pt-3 border-t border-line-light dark:border-line-dark flex flex-wrap items-center gap-2">
                      <a
                        href={act.url || 'https://ctsv.hust.edu.vn/hoat-dong'}
                        target="_blank"
                        rel="noreferrer"
                        className={`h-8 px-3 text-xs font-semibold inline-flex items-center gap-1.5 transition-colors ${
                          isZero
                            ? 'border border-line-light dark:border-line-dark text-[#52525B] dark:text-[#A1A1AA] hover:bg-subtle-light dark:hover:bg-subtle-dark'
                            : 'bg-hust hover:bg-hust-hover text-white'
                        }`}
                      >
                        <span>Mở CTSV</span>
                        <ExternalLink className="w-3 h-3" />
                      </a>

                      {!isZero && (
                        <button
                          onClick={() => handleMarkRegistered(act)}
                          disabled={busyId === act.id}
                          className="h-8 px-3 text-xs font-medium border border-line-light dark:border-line-dark bg-surface-light dark:bg-surface-dark hover:bg-subtle-light dark:hover:bg-subtle-dark transition-colors disabled:opacity-50"
                        >
                          {busyId === act.id ? 'Đang cập nhật...' : 'Đánh dấu đã đăng ký'}
                        </button>
                      )}

                      {!isZero && (
                        <span className="ml-auto text-[11px] text-[#71717A] dark:text-[#A1A1AA] tabular">
                          Dự kiến {totals.current_score} → {act.projected_total}/{totals.max_points}
                        </span>
                      )}
                    </div>
                  </article>
                )
              })}
            </div>
          )}
        </>
      ) : (
        /* ── Registered Activities Tab ── */
        <div className="space-y-4">
          {regData?.sync_status?.mode_used === 'auth_expired' && (
            <div className="text-xs bg-[#FFFBEB] dark:bg-[#2A200D] border border-[#FDE68A] dark:border-[#78350F] text-[#92400E] dark:text-[#FCD34D] px-3.5 py-2.5">
              <strong>Phiên iCTSV đã hết hạn.</strong> Hệ thống chưa thể kéo danh sách hoạt động đã đăng ký tự động. Chạy{' '}
              <code className="tabular font-semibold">backend\tools\inspect_endpoints.py --with-login</code> trên máy tính để gia hạn phiên, hoặc dùng Tampermonkey trong tab <strong>Cài đặt</strong>.
            </div>
          )}

          {regData && (
            <section className="bg-surface-light dark:bg-surface-dark border border-line-light dark:border-line-dark p-4 grid grid-cols-3 gap-3 text-center">
              <div>
                <div className="tabular text-xl font-bold text-hust">
                  {regData.summary.upcoming_count}
                </div>
                <div className="text-[11px] text-[#71717A]">Sắp diễn ra</div>
              </div>
              <div className="border-x border-line-light dark:border-line-dark">
                <div className="tabular text-xl font-bold text-[#B45309]">
                  {regData.summary.pending_proof_count}
                </div>
                <div className="text-[11px] text-[#71717A]">Chờ duyệt MC</div>
              </div>
              <div>
                <div className="tabular text-xl font-bold text-[#15803D]">
                  +{regData.summary.pending_points}đ
                </div>
                <div className="text-[11px] text-[#71717A]">Đang chờ cộng</div>
              </div>
            </section>
          )}

          {/* Sub-filter pills */}
          <div className="flex flex-wrap gap-1.5">
            {(
              [
                ['ALL', 'Tất cả'],
                ['REGISTERED_UPCOMING', 'Sắp diễn ra'],
                ['PENDING_PROOF', 'Chờ duyệt'],
                ['APPROVED', 'Đã duyệt'],
              ] as const
            ).map(([val, label]) => (
              <button
                key={val}
                onClick={() => setRegFilter(val)}
                className={`h-8 px-3 text-xs font-medium border transition-colors ${
                  regFilter === val
                    ? 'bg-[#18181B] text-white border-[#18181B] dark:bg-[#F4F4F5] dark:text-[#18181B]'
                    : 'bg-surface-light dark:bg-surface-dark border-line-light dark:border-line-dark hover:bg-subtle-light dark:hover:bg-subtle-dark'
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          {!regData?.items.length ? (
            <div className="bg-surface-light dark:bg-surface-dark border border-line-light dark:border-line-dark p-8 text-center">
              <p className="text-sm font-medium">Chưa có hoạt động nào trong danh sách này.</p>
              <p className="text-xs text-[#71717A] mt-1">
                Bấm &ldquo;Đồng bộ&rdquo; để kéo lịch sử từ iCTSV hoặc đánh dấu trực tiếp từ tab Đề xuất cần cày.
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              {regData.items.map((item) => {
                const meta = REG_STATUS_META[item.reg_status]
                const cd =
                  item.reg_status === 'REGISTERED_UPCOMING'
                    ? getCountdownInfo(item.start_at_iso, item.end_at_iso)
                    : null
                return (
                  <article
                    key={item.activity_id}
                    className="bg-surface-light dark:bg-surface-dark border border-line-light dark:border-line-dark p-4"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5 mb-1.5">
                          <span className={`text-[11px] font-semibold px-2 py-0.5 border ${meta.cls}`}>
                            {meta.label}
                          </span>
                          {cd && (
                            <span
                              className={`tabular text-[11px] font-semibold px-2 py-0.5 border ${
                                cd.urgent
                                  ? 'bg-[#FEF2F2] dark:bg-hust-darkTint border-[#FECACA] dark:border-[#7F1D1D] text-[#DC2626]'
                                  : 'bg-subtle-light dark:bg-subtle-dark border-line-light dark:border-line-dark text-[#18181B] dark:text-[#E4E4E7]'
                              }`}
                            >
                              {cd.text}
                            </span>
                          )}
                        </div>
                        <h3 className="text-sm font-semibold leading-snug">{item.title}</h3>
                        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-[#52525B] dark:text-[#A1A1AA] mt-1.5">
                          {item.start_at_iso && (
                            <span className="inline-flex items-center gap-1 tabular">
                              <Clock className="w-3 h-3" />
                              {formatRegTime(item.start_at_iso, item.end_at_iso)}
                            </span>
                          )}
                          {item.location && (
                            <span className="inline-flex items-center gap-1">
                              <MapPin className="w-3 h-3" />
                              {item.location}
                            </span>
                          )}
                        </div>
                      </div>

                      {item.reg_status === 'REGISTERED_UPCOMING' && (
                        <button
                          onClick={() => handleToggleMute(item)}
                          disabled={busyId === item.activity_id}
                          title={item.reminder_muted ? 'Bật lại nhắc lịch' : 'Tắt nhắc lịch hoạt động này'}
                          className={`h-8 w-8 border flex items-center justify-center shrink-0 transition-colors ${
                            item.reminder_muted
                              ? 'border-line-light dark:border-line-dark text-[#A1A1AA]'
                              : 'border-hust text-hust bg-hust-tint dark:bg-hust-darkTint'
                          }`}
                        >
                          {item.reminder_muted ? (
                            <BellOff className="w-3.5 h-3.5" />
                          ) : (
                            <Bell className="w-3.5 h-3.5" />
                          )}
                        </button>
                      )}
                    </div>

                    {item.criteria_details.length > 0 && (
                      <div className="mt-2.5 flex flex-wrap gap-1.5">
                        {item.criteria_details.map((c) => (
                          <span
                            key={c.id}
                            className="text-[11px] tabular px-2 py-0.5 bg-subtle-light dark:bg-subtle-dark border border-line-light dark:border-line-dark"
                          >
                            {c.code} (+{c.points}đ)
                          </span>
                        ))}
                      </div>
                    )}

                    <div className="mt-3 pt-3 border-t border-line-light dark:border-line-dark flex flex-wrap items-center gap-2">
                      <a
                        href={item.url || 'https://ctsv.hust.edu.vn/hoat-dong'}
                        target="_blank"
                        rel="noreferrer"
                        className="h-8 px-3 border border-line-light dark:border-line-dark hover:bg-subtle-light dark:hover:bg-subtle-dark text-xs font-medium inline-flex items-center gap-1.5"
                      >
                        <span>Mở trên CTSV</span>
                        <ExternalLink className="w-3 h-3" />
                      </a>

                      {item.reg_status === 'REGISTERED_UPCOMING' && (
                        <button
                          onClick={() => handleChangeRegStatus(item, 'PENDING_PROOF')}
                          disabled={busyId === item.activity_id}
                          className="h-8 px-3 text-xs font-medium border border-line-light dark:border-line-dark hover:bg-subtle-light dark:hover:bg-subtle-dark"
                        >
                          Đã tham gia (Chờ duyệt)
                        </button>
                      )}
                      {item.reg_status === 'PENDING_PROOF' && (
                        <button
                          onClick={() => handleChangeRegStatus(item, 'APPROVED')}
                          disabled={busyId === item.activity_id}
                          className="h-8 px-3 text-xs font-medium border border-[#BBF7D0] dark:border-[#14532D] text-[#15803D] hover:bg-[#F0FDF4] dark:hover:bg-[#0D2818]"
                        >
                          Đã cộng điểm
                        </button>
                      )}
                    </div>
                  </article>
                )
              })}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
