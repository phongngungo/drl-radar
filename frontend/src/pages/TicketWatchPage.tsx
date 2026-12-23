import { useCallback, useEffect, useState } from 'react'
import { ExternalLink, MapPin, RefreshCw, Ticket, Clock, CheckCircle2, AlertTriangle } from 'lucide-react'
import { api, formatRelativeTime } from '../lib/api'
import type { TicketEvent, TicketsResponse } from '../types'

export default function TicketWatchPage() {
  const [data, setData] = useState<TicketsResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [scanning, setScanning] = useState(false)
  const [tab, setTab] = useState<'upcoming' | 'past'>('upcoming')
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setError('')
    try {
      const res = await api.getTickets()
      setData(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không tải được dữ liệu /dat-ve.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
    const timer = window.setInterval(load, 30000)
    return () => window.clearInterval(timer)
  }, [load])

  const handleScanNow = async () => {
    setScanning(true)
    try {
      await api.scanTicketsNow()
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Lỗi quét /dat-ve.')
    } finally {
      setScanning(false)
    }
  }

  const renderEventCard = (ev: TicketEvent) => {
    const isOpen = ev.status.toLowerCase().includes('đang mở')
    const hasSlots = ev.remaining_slots !== null && ev.total_slots !== null && ev.total_slots > 0
    const pctLeft = hasSlots ? Math.max(0, Math.min(100, (ev.remaining_slots! / ev.total_slots!) * 100)) : 0
    const isUrgent = hasSlots && ev.remaining_slots! <= 20 && isOpen

    return (
      <article
        key={ev.event_id}
        className="bg-surface-light dark:bg-surface-dark border border-line-light dark:border-line-dark p-4"
      >
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2 mb-1.5">
              <span
                className={`text-[11px] font-semibold px-2 py-0.5 border ${
                  isOpen
                    ? 'bg-hust-tint dark:bg-hust-darkTint border-[#FECACA] dark:border-[#7F1D1D] text-hust'
                    : ev.category === 'past'
                      ? 'bg-subtle-light dark:bg-subtle-dark border-line-light dark:border-line-dark text-[#71717A]'
                      : 'bg-[#FFFBEB] dark:bg-[#2A200D] border-[#FDE68A] dark:border-[#78350F] text-[#B45309]'
                }`}
              >
                {ev.status || (ev.category === 'past' ? 'Đã diễn ra' : 'Sắp mở')}
              </span>
              {ev.is_demo && (
                <span className="text-[10px] font-semibold uppercase tracking-wide px-1.5 py-0.5 border border-line-light dark:border-line-dark text-[#71717A]">
                  Mẫu
                </span>
              )}
            </div>
            <h3 className="text-sm font-semibold leading-snug">{ev.title}</h3>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-[#52525B] dark:text-[#A1A1AA] mt-1.5">
              {ev.time_text && (
                <span className="inline-flex items-center gap-1 tabular">
                  <Clock className="w-3 h-3" />
                  {ev.time_text}
                </span>
              )}
              {ev.location && (
                <span className="inline-flex items-center gap-1">
                  <MapPin className="w-3 h-3" />
                  {ev.location}
                </span>
              )}
            </div>
          </div>
          <Ticket className={`w-4 h-4 shrink-0 ${isOpen ? 'text-hust' : 'text-[#A1A1AA]'}`} />
        </div>

        {hasSlots && (
          <div className="mt-3">
            <div className="flex items-center justify-between text-[11px] mb-1">
              <span className="text-[#52525B] dark:text-[#A1A1AA]">Số chỗ còn lại</span>
              <span className={`tabular font-semibold ${isUrgent ? 'text-[#DC2626]' : ''}`}>
                {ev.remaining_slots}/{ev.total_slots}
              </span>
            </div>
            <div className="h-1.5 bg-subtle-light dark:bg-subtle-dark overflow-hidden">
              <div
                className={isUrgent ? 'bg-[#DC2626]' : isOpen ? 'bg-hust' : 'bg-[#A1A1AA]'}
                style={{ width: `${pctLeft}%` }}
              />
            </div>
          </div>
        )}

        <div className="mt-3 pt-3 border-t border-line-light dark:border-line-dark flex items-center justify-between gap-2">
          <a
            href={ev.url || 'https://ctsv.hust.edu.vn/dat-ve'}
            target="_blank"
            rel="noreferrer"
            className={`h-8 px-3 text-xs font-semibold inline-flex items-center gap-1.5 transition-colors ${
              isOpen
                ? 'bg-hust hover:bg-hust-hover text-white'
                : 'border border-line-light dark:border-line-dark text-[#52525B] dark:text-[#A1A1AA] hover:bg-subtle-light dark:hover:bg-subtle-dark'
            }`}
          >
            <span>{isOpen ? 'Đặt vé ngay' : 'Mở /dat-ve'}</span>
            <ExternalLink className="w-3 h-3" />
          </a>
          <span className="text-[11px] text-[#71717A] dark:text-[#A1A1AA] tabular">
            Cập nhật {formatRelativeTime(ev.last_seen_at)}
          </span>
        </div>
      </article>
    )
  }

  if (loading && !data) {
    return <div className="h-40 bg-surface-light dark:bg-surface-dark border border-line-light dark:border-line-dark animate-pulse" />
  }

  const list = tab === 'upcoming' ? data?.upcoming || [] : data?.past || []
  const intervalMin = data ? Math.max(1, Math.round(data.interval_sec / 60)) : 3
  const modeUsed = data?.sync_status?.mode_used || ''

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold tracking-tight">Săn vé /dat-ve</h2>
          <p className="text-xs text-[#71717A] dark:text-[#A1A1AA] mt-0.5">
            Theo dõi trực tiếp trang đăng ký sự kiện CTSV và cảnh báo ưu tiên cao (Priority 5).
          </p>
        </div>
        <button
          onClick={handleScanNow}
          disabled={scanning}
          className="h-9 px-3 bg-hust hover:bg-hust-hover disabled:opacity-50 text-white text-xs font-semibold flex items-center gap-1.5 shrink-0 transition-colors"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${scanning ? 'animate-spin' : ''}`} />
          <span>{scanning ? 'Đang quét' : 'Quét ngay'}</span>
        </button>
      </div>

      {/* Live status strip */}
      <div className="bg-surface-light dark:bg-surface-dark border border-line-light dark:border-line-dark px-4 py-3 flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex items-center gap-2">
          <span className="w-2 h-2 rounded-full bg-hust radar-dot shrink-0" />
          <span className="font-medium">
            Đang quét <span className="tabular">{intervalMin} phút/lần</span>
          </span>
          <span className="text-[#71717A] dark:text-[#A1A1AA]">
            · Lần cuối: <span className="tabular">{formatRelativeTime(data?.sync_status?.last_run_at)}</span>
          </span>
        </div>
        {modeUsed && (
          <span className="text-[11px] tabular text-[#71717A] dark:text-[#A1A1AA] px-2 py-0.5 bg-subtle-light dark:bg-subtle-dark border border-line-light dark:border-line-dark">
            Nguồn: {modeUsed}
          </span>
        )}
      </div>

      {modeUsed === 'requires_office365_token' && (
        <div className="text-xs bg-[#FFFBEB] dark:bg-[#2A200D] border border-[#FDE68A] dark:border-[#78350F] text-[#92400E] dark:text-[#FCD34D] px-3.5 py-2.5 flex items-start gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
          <p>
            API thật <code className="tabular">bknexus/Event/GetEvents</code> của HUST yêu cầu phiên Office 365 (<code className="tabular">@sis.hust.edu.vn</code>) để xem danh sách vé trực tuyến. Hãy chạy <code className="tabular">inspect_endpoints.py --with-login</code> một lần để lưu phiên <code className="tabular">browser_profile</code> hoặc bật dữ liệu mẫu trong Cài đặt.
          </p>
        </div>
      )}

      {error && (
        <div className="text-xs text-[#DC2626] bg-[#FEF2F2] dark:bg-hust-darkTint border border-[#FECACA] dark:border-[#7F1D1D] px-3 py-2">
          {error}
        </div>
      )}

      {/* Tabs */}
      <div className="flex border-b border-line-light dark:border-line-dark">
        <button
          onClick={() => setTab('upcoming')}
          className={`px-4 py-2 text-xs font-semibold border-b-2 transition-colors ${
            tab === 'upcoming'
              ? 'border-hust text-hust'
              : 'border-transparent text-[#71717A] hover:text-[#18181B] dark:hover:text-[#F4F4F5]'
          }`}
        >
          Sự kiện sắp tới (<span className="tabular">{data?.upcoming.length || 0}</span>)
        </button>
        <button
          onClick={() => setTab('past')}
          className={`px-4 py-2 text-xs font-semibold border-b-2 transition-colors ${
            tab === 'past'
              ? 'border-hust text-hust'
              : 'border-transparent text-[#71717A] hover:text-[#18181B] dark:hover:text-[#F4F4F5]'
          }`}
        >
          Đã diễn ra (<span className="tabular">{data?.past.length || 0}</span>)
        </button>
      </div>

      {list.length === 0 ? (
        <div className="bg-surface-light dark:bg-surface-dark border border-line-light dark:border-line-dark p-8 text-center text-xs text-[#71717A] dark:text-[#A1A1AA]">
          {tab === 'upcoming'
            ? 'Hiện chưa có sự kiện sắp tới nào được ghi nhận.'
            : 'Chưa có sự kiện nào đã diễn ra.'}
        </div>
      ) : (
        <div className="space-y-3">{list.map(renderEventCard)}</div>
      )}

      {/* Alert Delivery Log */}
      <section className="bg-surface-light dark:bg-surface-dark border border-line-light dark:border-line-dark">
        <div className="px-4 py-3 border-b border-line-light dark:border-line-dark flex items-center justify-between">
          <h3 className="text-xs font-bold uppercase tracking-wider text-[#52525B] dark:text-[#A1A1AA]">
            Nhật ký cảnh báo săn vé
          </h3>
          <span className="text-[11px] tabular text-[#71717A]">{data?.alert_logs.length || 0} bản ghi</span>
        </div>
        {!data?.alert_logs.length ? (
          <p className="p-4 text-xs text-[#71717A]">Chưa có cảnh báo vé nào được gửi đi.</p>
        ) : (
          <div className="divide-y divide-line-light dark:divide-line-dark">
            {data.alert_logs.map((log) => (
              <div key={log.id} className="px-4 py-3 flex items-start justify-between gap-3 text-xs">
                <div className="min-w-0">
                  <div className="font-medium flex items-center gap-1.5">
                    {log.status === 'sent' ? (
                      <CheckCircle2 className="w-3.5 h-3.5 text-[#15803D] shrink-0" />
                    ) : (
                      <AlertTriangle className="w-3.5 h-3.5 text-[#B45309] shrink-0" />
                    )}
                    <span className="truncate">{log.title}</span>
                  </div>
                  <p className="text-[11px] text-[#71717A] dark:text-[#A1A1AA] mt-0.5 whitespace-pre-line line-clamp-2">
                    {log.body}
                  </p>
                </div>
                <div className="text-right shrink-0">
                  <div className="tabular text-[11px] text-[#71717A]">
                    {formatRelativeTime(log.created_at)}
                  </div>
                  <div className="text-[10px] uppercase text-[#52525B] dark:text-[#A1A1AA] mt-0.5">
                    {log.status}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}
