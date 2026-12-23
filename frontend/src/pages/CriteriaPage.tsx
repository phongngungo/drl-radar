import { useCallback, useEffect, useState } from 'react'
import { CheckCircle2, ChevronDown, ChevronRight, ExternalLink, Eye, EyeOff, Route, X } from 'lucide-react'
import { api } from '../lib/api'
import type { CriteriaResponse, CriterionItem, CriterionStatus, PlanResponse } from '../types'

interface CriteriaPageProps {
  onSelectCriterion: (criterionId: string) => void
  onScoreChanged?: (score: number, maxPoints: number, demoMode: boolean) => void
}

const NEXT_STATUS: Record<CriterionStatus, CriterionStatus> = {
  MISSING: 'PENDING',
  PENDING: 'EARNED',
  EARNED: 'MISSING',
}

const STATUS_META: Record<CriterionStatus, { label: string; cls: string }> = {
  MISSING: {
    label: 'Chưa có',
    cls: 'bg-subtle-light dark:bg-subtle-dark border-line-light dark:border-line-dark text-[#52525B] dark:text-[#A1A1AA]',
  },
  PENDING: {
    label: 'Chờ duyệt',
    cls: 'bg-[#FFFBEB] dark:bg-[#2A200D] border-[#FDE68A] dark:border-[#78350F] text-[#B45309] dark:text-[#FCD34D]',
  },
  EARNED: {
    label: 'Đã có',
    cls: 'bg-[#F0FDF4] dark:bg-[#0D2818] border-[#BBF7D0] dark:border-[#14532D] text-[#15803D] dark:text-[#86EFAC]',
  },
}

export default function CriteriaPage({ onSelectCriterion, onScoreChanged }: CriteriaPageProps) {
  const [data, setData] = useState<CriteriaResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [hideFull, setHideFull] = useState(true) // ON by default per spec
  const [expanded, setExpanded] = useState<Record<string, boolean>>({
    TC1: true,
    TC2: true,
    TC3: true,
    TC4: true,
    TC5: true,
  })
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [planTarget, setPlanTarget] = useState(90)
  const [plan, setPlan] = useState<PlanResponse | null>(null)
  const [planLoading, setPlanLoading] = useState(false)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setError('')
    try {
      const res = await api.getCriteria()
      setData(res)
      onScoreChanged?.(res.totals.current_score, res.totals.max_points, res.demo_mode)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không tải được ma trận tiêu chí.')
    } finally {
      setLoading(false)
    }
  }, [onScoreChanged])

  useEffect(() => {
    load()
  }, [load])

  const handleCycle = async (crit: CriterionItem) => {
    const next = NEXT_STATUS[crit.status]
    try {
      await api.updateCriterionStatus(crit.id, next)
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Lỗi cập nhật tiêu chí.')
    }
  }

  const runPlanner = async (target: number) => {
    setPlanTarget(target)
    setDrawerOpen(true)
    setPlanLoading(true)
    try {
      const res = await api.computePlan(target)
      setPlan(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không tính được lộ trình tối ưu.')
    } finally {
      setPlanLoading(false)
    }
  }

  if (loading && !data) {
    return <div className="h-48 bg-surface-light dark:bg-surface-dark border border-line-light dark:border-line-dark animate-pulse" />
  }

  if (!data) {
    return <div className="text-sm text-[#DC2626] p-4">{error || 'Chưa có dữ liệu.'}</div>
  }

  const byGroup: Record<string, CriterionItem[]> = {}
  for (const c of data.criteria) {
    if (hideFull && c.is_criterion_full) continue
    byGroup[c.group_id] = byGroup[c.group_id] || []
    byGroup[c.group_id].push(c)
  }

  const visibleGroups = data.groups.filter((g) => {
    if (hideFull && (g.is_group_full ?? g.is_maxed)) return false
    return true
  })

  const summary = data.completed_summary
  const hiddenGroupsCount = summary?.full_groups_count ?? data.groups.filter((g) => g.is_maxed).length
  const hiddenGroupsLabels = summary?.full_groups_labels ?? []
  const hiddenCriteriaCount = summary?.full_criteria_count ?? data.criteria.filter((c) => c.status === 'EARNED').length
  const allFull = summary?.all_groups_full ?? visibleGroups.length === 0

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold tracking-tight">Ma trận tiêu chí ĐRL</h2>
          <p className="text-xs text-[#71717A] dark:text-[#A1A1AA] mt-0.5">
            Mặc định ẩn nhóm chạm trần và tiêu chí đã đạt để bạn tập trung vào phần còn thiếu.
          </p>
        </div>

        <button
          onClick={() => runPlanner(planTarget)}
          className="h-9 px-3 bg-hust hover:bg-hust-hover text-white text-xs font-semibold flex items-center gap-1.5 transition-colors"
        >
          <Route className="w-3.5 h-3.5" />
          <span>Lộ trình tối ưu</span>
        </button>
      </div>

      {error && (
        <div className="text-xs text-[#DC2626] bg-[#FEF2F2] dark:bg-hust-darkTint border border-[#FECACA] dark:border-[#7F1D1D] px-3 py-2">
          {error}
        </div>
      )}

      {/* Totals strip */}
      <div className="bg-surface-light dark:bg-surface-dark border border-line-light dark:border-line-dark p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-baseline gap-2">
          <span className="tabular text-2xl font-bold">{data.totals.current_score}</span>
          <span className="tabular text-sm text-[#71717A]">/ {data.totals.max_points}</span>
          <span className="text-xs text-[#52525B] dark:text-[#A1A1AA] ml-1">
            ({data.totals.classification})
          </span>
        </div>
        <div className="flex items-center gap-1.5 text-xs">
          <span className="text-[#71717A] mr-1">Tính nhanh lộ trình:</span>
          {[80, 90, 100].map((t) => (
            <button
              key={t}
              onClick={() => runPlanner(t)}
              className="h-7 px-2.5 tabular font-semibold border border-line-light dark:border-line-dark hover:border-hust hover:text-hust transition-colors"
            >
              {t}đ
            </button>
          ))}
        </div>
      </div>

      {/* Compact 1-line summary bar + toggle */}
      <div className="bg-subtle-light dark:bg-subtle-dark border border-line-light dark:border-line-dark px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
        <span className="text-[#52525B] dark:text-[#D4D4D8] tabular">
          {hideFull ? (
            <>
              Đã ẩn <strong>{hiddenGroupsCount}</strong> nhóm full
              {hiddenGroupsLabels.length > 0 && ` (${hiddenGroupsLabels.join(', ')})`} và{' '}
              <strong>{hiddenCriteriaCount}</strong> tiêu chí đã đạt.
            </>
          ) : (
            <>Đang hiện toàn bộ {data.groups.length} nhóm và {data.criteria.length} tiêu chí.</>
          )}
        </span>

        <button
          onClick={() => setHideFull((v) => !v)}
          className={`h-7 px-2.5 text-[11px] font-semibold border inline-flex items-center gap-1.5 transition-colors ${
            !hideFull
              ? 'border-[#18181B] bg-[#18181B] text-white dark:bg-[#F4F4F5] dark:text-[#18181B]'
              : 'border-line-light dark:border-line-dark bg-surface-light dark:bg-surface-dark hover:border-hust hover:text-hust'
          }`}
        >
          {hideFull ? <Eye className="w-3.5 h-3.5" /> : <EyeOff className="w-3.5 h-3.5" />}
          <span>{hideFull ? 'Hiện tiêu chí đã full' : 'Ẩn tiêu chí đã full'}</span>
        </button>
      </div>

      {/* 5-Group Accordion */}
      {hideFull && allFull ? (
        <div className="bg-[#F0FDF4] dark:bg-[#0D2818] border border-[#BBF7D0] dark:border-[#14532D] p-8 text-center">
          <CheckCircle2 className="w-6 h-6 text-[#15803D] mx-auto mb-2" />
          <p className="text-sm font-semibold text-[#15803D]">
            Bạn đã đủ tối đa {data.totals.max_points}/{data.totals.max_points} điểm rèn luyện
          </p>
          <p className="text-xs text-[#52525B] dark:text-[#A1A1AA] mt-1">
            Bật &ldquo;Hiện tiêu chí đã full&rdquo; để xem lại hoặc chỉnh sửa thủ công.
          </p>
        </div>
      ) : (
        <div className="space-y-2.5">
          {visibleGroups.map((g) => {
            const isOpen = !!expanded[g.id]
            const items = byGroup[g.id] || []
            return (
              <section
                key={g.id}
                className="bg-surface-light dark:bg-surface-dark border border-line-light dark:border-line-dark"
              >
                <button
                  onClick={() => setExpanded((prev) => ({ ...prev, [g.id]: !isOpen }))}
                  className="w-full px-4 py-3 flex items-center justify-between gap-3 hover:bg-subtle-light dark:hover:bg-subtle-dark transition-colors text-left"
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    {isOpen ? (
                      <ChevronDown className="w-4 h-4 text-[#71717A] shrink-0" />
                    ) : (
                      <ChevronRight className="w-4 h-4 text-[#71717A] shrink-0" />
                    )}
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="tabular text-xs font-bold text-hust">{g.code}</span>
                        <span className="text-sm font-semibold truncate">{g.short_name}</span>
                        {g.is_maxed && (
                          <span className="text-[10px] font-semibold px-1.5 py-0.5 bg-[#F0FDF4] dark:bg-[#0D2818] border border-[#BBF7D0] dark:border-[#14532D] text-[#15803D]">
                            Chạm trần
                          </span>
                        )}
                      </div>
                      <p className="text-[11px] text-[#71717A] dark:text-[#A1A1AA] truncate mt-0.5">
                        {g.name}
                      </p>
                    </div>
                  </div>
                  <div className="text-right shrink-0">
                    <div className="tabular text-sm font-bold">
                      {g.effective_current}/{g.max_points}
                    </div>
                    <div className="text-[10px] text-[#71717A] tabular">
                      Còn {g.remaining_cap}đ
                    </div>
                  </div>
                </button>

                {isOpen && (
                  <div className="divide-y divide-line-light dark:divide-line-dark border-t border-line-light dark:border-line-dark">
                    {items.length === 0 ? (
                      <div className="px-4 py-3 text-xs text-[#71717A]">
                        Không còn tiêu chí thiếu trong nhóm này.
                      </div>
                    ) : (
                      items.map((c) => {
                        const meta = STATUS_META[c.status]
                        const openCount = c.open_activities_count || 0
                        return (
                          <div
                            key={c.id}
                            className="px-4 py-3 flex items-center justify-between gap-3 hover:bg-canvas-light dark:hover:bg-[#1E1E22] transition-colors"
                          >
                            <div className="min-w-0 flex-1">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="tabular text-[11px] font-semibold text-[#52525B] dark:text-[#A1A1AA]">
                                  {c.code}
                                </span>
                                <span className="tabular text-[11px] font-semibold text-hust">
                                  +{c.points}đ
                                </span>
                                {c.status !== 'EARNED' && openCount > 0 && (
                                  <button
                                    onClick={() => onSelectCriterion(c.id)}
                                    className="text-[10px] font-medium px-1.5 py-0.5 border border-line-light dark:border-line-dark bg-subtle-light dark:bg-subtle-dark hover:border-hust hover:text-hust transition-colors tabular"
                                  >
                                    {openCount} hoạt động mở →
                                  </button>
                                )}
                              </div>
                              <p className="text-xs sm:text-[13px] mt-1 leading-snug">{c.name}</p>
                            </div>

                            <button
                              onClick={() => handleCycle(c)}
                              title="Bấm để đổi trạng thái"
                              className={`h-8 min-w-[84px] px-2.5 text-[11px] font-semibold border transition-colors shrink-0 ${meta.cls}`}
                            >
                              {meta.label}
                            </button>
                          </div>
                        )
                      })
                    )}
                  </div>
                )}
              </section>
            )
          })}
        </div>
      )}

      {/* Optimal Target Planner Drawer */}
      {drawerOpen && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/40">
          <div className="w-full max-w-lg bg-surface-light dark:bg-surface-dark border-l border-line-light dark:border-line-dark h-full flex flex-col">
            <div className="px-5 py-4 border-b border-line-light dark:border-line-dark flex items-center justify-between">
              <div>
                <h3 className="text-base font-bold">Lộ trình ít việc nhất</h3>
                <p className="text-[11px] text-[#71717A] dark:text-[#A1A1AA]">
                  Chọn số lượng hoạt động tối thiểu để đạt mục tiêu ĐRL.
                </p>
              </div>
              <button
                onClick={() => setDrawerOpen(false)}
                className="w-8 h-8 flex items-center justify-center border border-line-light dark:border-line-dark hover:bg-subtle-light dark:hover:bg-subtle-dark"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="px-5 py-3 border-b border-line-light dark:border-line-dark flex gap-2">
              {[
                { val: 80, label: '80 Tốt' },
                { val: 90, label: '90 Xuất sắc' },
                { val: 100, label: '100 Tối đa' },
              ].map((opt) => (
                <button
                  key={opt.val}
                  onClick={() => runPlanner(opt.val)}
                  className={`flex-1 h-9 text-xs font-semibold border transition-colors tabular ${
                    planTarget === opt.val
                      ? 'bg-hust text-white border-hust'
                      : 'border-line-light dark:border-line-dark hover:bg-subtle-light dark:hover:bg-subtle-dark'
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>

            <div className="flex-1 overflow-y-auto p-5 space-y-4">
              {planLoading || !plan ? (
                <div className="space-y-3">
                  <div className="h-20 bg-subtle-light dark:bg-subtle-dark animate-pulse" />
                  <div className="h-24 bg-subtle-light dark:bg-subtle-dark animate-pulse" />
                </div>
              ) : (
                <>
                  <div className="border border-line-light dark:border-line-dark p-4 bg-canvas-light dark:bg-canvas-dark">
                    <div className="flex items-baseline justify-between">
                      <span className="text-xs text-[#52525B] dark:text-[#A1A1AA]">Điểm dự kiến</span>
                      <span className="tabular text-lg font-bold">
                        {plan.current_score} →{' '}
                        <span className={plan.reached ? 'text-[#15803D]' : 'text-[#B45309]'}>
                          {plan.projected_score}
                        </span>
                        /{plan.target_score}
                      </span>
                    </div>
                    <p className="text-[11px] text-[#71717A] mt-1">
                      {plan.reached
                        ? `Cần tối thiểu ${plan.selected_activities.length} hoạt động (+${plan.projected_gain}đ thực nhận).`
                        : `Hiện chưa đủ hoạt động mở để chạm ${plan.target_score}đ; tối đa thêm được +${plan.projected_gain}đ với ${plan.selected_activities.length} hoạt động.`}
                    </p>

                    <div className="grid grid-cols-5 gap-2 mt-3 pt-3 border-t border-line-light dark:border-line-dark text-center">
                      {plan.group_projections.map((gp) => (
                        <div key={gp.id}>
                          <div className="text-[10px] font-semibold text-[#71717A]">{gp.code}</div>
                          <div className="tabular text-[11px] font-semibold mt-0.5">
                            {gp.before}→{gp.after}
                          </div>
                          {gp.added > 0 && (
                            <div className="tabular text-[10px] text-[#15803D]">+{gp.added}</div>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>

                  <div className="space-y-2.5">
                    {plan.selected_activities.map((act, idx) => (
                      <div
                        key={act.id}
                        className="border border-line-light dark:border-line-dark p-3.5"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <div className="text-[10px] font-semibold text-[#71717A] uppercase">
                              Bước {idx + 1}
                            </div>
                            <div className="text-xs font-semibold mt-0.5">{act.title}</div>
                          </div>
                          <span className="tabular text-xs font-bold text-hust shrink-0">
                            +{act.effective_gain}đ
                          </span>
                        </div>
                        <div className="mt-2 flex flex-wrap gap-1">
                          {act.missing_criteria.map((c) => (
                            <span
                              key={c.id}
                              className="tabular text-[10px] px-1.5 py-0.5 bg-subtle-light dark:bg-subtle-dark border border-line-light dark:border-line-dark"
                            >
                              {c.code} (+{c.points}đ)
                            </span>
                          ))}
                        </div>
                        <a
                          href={act.url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 text-[11px] font-medium text-hust mt-2 hover:underline"
                        >
                          Mở CTSV <ExternalLink className="w-3 h-3" />
                        </a>
                      </div>
                    ))}
                  </div>
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
