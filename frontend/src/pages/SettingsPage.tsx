import { ChangeEvent, useCallback, useEffect, useState } from 'react'
import {
  Bell,
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  RefreshCw,
  Send,
  ShieldCheck,
  Smartphone,
  Timer,
  Upload,
} from 'lucide-react'
import { api, formatRelativeTime } from '../lib/api'
import type { LogsResponse, SettingsConfig, SettingsResponse } from '../types'

interface SettingsPageProps {
  onConfigChanged?: () => void
}

export default function SettingsPage({ onConfigChanged }: SettingsPageProps) {
  const [settings, setSettings] = useState<SettingsResponse | null>(null)
  const [logs, setLogs] = useState<LogsResponse | null>(null)
  const [form, setForm] = useState<SettingsConfig | null>(null)
  const [saving, setSaving] = useState(false)
  const [msg, setMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null)
  const [copiedKey, setCopiedKey] = useState<string | null>(null)
  const [romOpen, setRomOpen] = useState(false)
  const [countdown, setCountdown] = useState<number | null>(null)
  const [testingNow, setTestingNow] = useState(false)
  const [testingDelay, setTestingDelay] = useState(false)

  const load = useCallback(async () => {
    try {
      const [s, l] = await Promise.all([api.getSettings(), api.getLogs()])
      setSettings(s)
      setForm(s.config)
      setLogs(l)
      const activeTest = s.scheduled_tests.find(
        (t) => t.status === 'scheduled' && new Date(t.fire_at).getTime() > Date.now()
      )
      if (activeTest) {
        setCountdown(Math.max(0, Math.round((new Date(activeTest.fire_at).getTime() - Date.now()) / 1000)))
      }
    } catch (err) {
      setMsg({ type: 'err', text: err instanceof Error ? err.message : 'Không tải được cài đặt.' })
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  useEffect(() => {
    if (countdown === null || countdown <= 0) return
    const timer = window.setInterval(() => {
      setCountdown((prev) => (prev !== null && prev > 0 ? prev - 1 : 0))
    }, 1000)
    return () => window.clearInterval(timer)
  }, [countdown])

  const flash = (type: 'ok' | 'err', text: string) => {
    setMsg({ type, text })
    window.setTimeout(() => setMsg(null), 5000)
  }

  const handleSave = async (patch?: Partial<SettingsConfig>) => {
    const payload = patch || form
    if (!payload) return
    setSaving(true)
    try {
      const updated = await api.updateSettings(payload)
      setSettings(updated)
      setForm(updated.config)
      onConfigChanged?.()
      flash('ok', 'Đã lưu cài đặt.')
    } catch (err) {
      flash('err', err instanceof Error ? err.message : 'Lỗi lưu cài đặt.')
    } finally {
      setSaving(false)
    }
  }

  const handleCopy = (label: string, text: string) => {
    navigator.clipboard?.writeText(text).then(() => {
      setCopiedKey(label)
      window.setTimeout(() => setCopiedKey(null), 2000)
    })
  }

  const handleTestNow = async () => {
    setTestingNow(true)
    try {
      const res = await api.testNotifyNow()
      if (res.status === 'no_channel_configured') {
        flash('err', 'Chưa bật hoặc chưa nhập thông tin kênh thông báo nào (ntfy / PushPlus / Telegram).')
      } else {
        flash('ok', `Kết quả: ${res.status} (${res.delivered_count}/${res.channels.length} kênh).`)
      }
      await load()
    } catch (err) {
      flash('err', err instanceof Error ? err.message : 'Lỗi gửi thử thông báo.')
    } finally {
      setTestingNow(false)
    }
  }

  const handleTestDelayed = async (minutes: number) => {
    setTestingDelay(true)
    try {
      const res = await api.testNotifyDelayed(minutes)
      setCountdown(minutes * 60)
      flash('ok', `Đã hẹn gửi thử sau ${res.delay_minutes} phút. Hãy khóa màn hình điện thoại ngay!`)
      await load()
    } catch (err) {
      flash('err', err instanceof Error ? err.message : 'Lỗi đặt lịch gửi thử.')
    } finally {
      setTestingDelay(false)
    }
  }

  const handleUploadJson = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    try {
      const text = await file.text()
      const parsed = JSON.parse(text)
      const res = await api.importJson(parsed)
      flash(
        'ok',
        `Đã nhập ${res.imported_activities} hoạt động & ${res.imported_criteria} tiêu chí.`
      )
      await load()
      onConfigChanged?.()
    } catch (err) {
      flash('err', err instanceof Error ? err.message : 'Tệp JSON không hợp lệ.')
    } finally {
      e.target.value = ''
    }
  }

  const formatCountdown = (sec: number) => {
    const m = Math.floor(sec / 60)
    const s = sec % 60
    return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
  }

  if (!settings || !form) {
    return <div className="h-48 bg-surface-light dark:bg-surface-dark border border-line-light dark:border-line-dark animate-pulse" />
  }

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold tracking-tight">Cài đặt &amp; Thông báo</h2>
          <p className="text-xs text-[#71717A] dark:text-[#A1A1AA] mt-0.5">
            Đồng bộ dữ liệu iCTSV, cấu hình đa kênh chống trễ và quy tắc lọc thông báo.
          </p>
        </div>
        <button
          onClick={() => handleSave()}
          disabled={saving}
          className="h-9 px-4 bg-hust hover:bg-hust-hover disabled:opacity-50 text-white text-xs font-semibold transition-colors"
        >
          {saving ? 'Đang lưu...' : 'Lưu thay đổi'}
        </button>
      </div>

      {msg && (
        <div
          className={`text-xs px-3 py-2 border ${
            msg.type === 'ok'
              ? 'bg-[#F0FDF4] dark:bg-[#0D2818] border-[#BBF7D0] dark:border-[#14532D] text-[#15803D]'
              : 'bg-[#FEF2F2] dark:bg-hust-darkTint border-[#FECACA] dark:border-[#7F1D1D] text-[#DC2626]'
          }`}
        >
          {msg.text}
        </div>
      )}

      {/* 1. Sync & Demo Mode */}
      <section className="bg-surface-light dark:bg-surface-dark border border-line-light dark:border-line-dark p-4 space-y-4">
        <div className="flex items-center justify-between gap-3 pb-3 border-b border-line-light dark:border-line-dark">
          <div>
            <h3 className="text-sm font-bold flex items-center gap-1.5">
              <RefreshCw className="w-4 h-4 text-hust" />
              Nguồn dữ liệu &amp; Đồng bộ iCTSV
            </h3>
            <p className="text-[11px] text-[#71717A] mt-0.5">
              Tự động chuyển sang chế độ Dữ liệu thật khi có dữ liệu từ iCTSV hoặc Tampermonkey.
            </p>
          </div>
          <button
            onClick={() => handleSave({ demo_mode: !form.demo_mode })}
            className={`h-8 px-3 text-xs font-semibold border transition-colors ${
              form.demo_mode
                ? 'bg-[#FFFBEB] dark:bg-[#2A200D] border-[#FDE68A] dark:border-[#78350F] text-[#B45309]'
                : 'bg-[#F0FDF4] dark:bg-[#0D2818] border-[#BBF7D0] dark:border-[#14532D] text-[#15803D]'
            }`}
          >
            {form.demo_mode ? 'Đang dùng dữ liệu mẫu' : 'Chế độ dữ liệu thật'}
          </button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs">
          <div className="p-3 border border-line-light dark:border-line-dark bg-canvas-light dark:bg-canvas-dark">
            <div className="font-semibold">Mode A · Auto-Login</div>
            <div className="text-[11px] text-[#71717A] mt-0.5">
              {settings.auth_summary.mode_a_configured
                ? 'Đã cấu hình trong .env'
                : 'Chưa điền ICTSV_USERNAME/PASSWORD'}
            </div>
          </div>
          <div className="p-3 border border-line-light dark:border-line-dark bg-canvas-light dark:bg-canvas-dark">
            <div className="font-semibold">Mode B · Browser Profile</div>
            <div className="text-[11px] text-[#71717A] mt-0.5">
              {settings.auth_summary.mode_b_profile_present
                ? 'Đã có ./data/browser_profile'
                : 'Chạy inspect_endpoints.py --with-login'}
            </div>
          </div>
          <div className="p-3 border border-line-light dark:border-line-dark bg-canvas-light dark:bg-canvas-dark">
            <div className="font-semibold">Mode C · Userscript / JSON</div>
            <div className="text-[11px] text-[#15803D] mt-0.5">Sẵn sàng (không cần mật khẩu)</div>
          </div>
        </div>

        {settings.auth_summary.paused && (
          <div className="text-xs bg-[#FEF2F2] dark:bg-hust-darkTint border border-[#FECACA] dark:border-[#7F1D1D] p-3 flex items-center justify-between gap-2">
            <span>
              Tạm dừng đồng bộ cá nhân sau 2 lần lỗi xác thực ({settings.auth_summary.last_error}).
            </span>
            <button
              onClick={async () => {
                await api.resetAuthPause()
                await load()
              }}
              className="h-7 px-2.5 bg-hust text-white text-[11px] font-semibold shrink-0"
            >
              Thử lại
            </button>
          </div>
        )}

        <div className="flex flex-wrap gap-2">
          <button
            onClick={() => handleCopy('tm', settings.tampermonkey_url)}
            className="h-8 px-3 border border-line-light dark:border-line-dark text-xs font-medium inline-flex items-center gap-1.5 hover:bg-subtle-light dark:hover:bg-subtle-dark"
          >
            {copiedKey === 'tm' ? <Check className="w-3.5 h-3.5 text-[#15803D]" /> : <Copy className="w-3.5 h-3.5" />}
            <span>Sao chép link Tampermonkey</span>
          </button>
          <button
            onClick={() => handleCopy('bm', settings.bookmarklet)}
            className="h-8 px-3 border border-line-light dark:border-line-dark text-xs font-medium inline-flex items-center gap-1.5 hover:bg-subtle-light dark:hover:bg-subtle-dark"
          >
            {copiedKey === 'bm' ? <Check className="w-3.5 h-3.5 text-[#15803D]" /> : <Copy className="w-3.5 h-3.5" />}
            <span>Sao chép Bookmarklet 1 chạm</span>
          </button>
          <label className="h-8 px-3 border border-line-light dark:border-line-dark text-xs font-medium inline-flex items-center gap-1.5 hover:bg-subtle-light dark:hover:bg-subtle-dark cursor-pointer">
            <Upload className="w-3.5 h-3.5" />
            <span>Tải lên JSON thủ công</span>
            <input type="file" accept="application/json" onChange={handleUploadJson} className="hidden" />
          </label>
        </div>
      </section>

      {/* 2. Multi-channel Anti-delay Notifier */}
      <section className="bg-surface-light dark:bg-surface-dark border border-line-light dark:border-line-dark p-4 space-y-4">
        <div className="pb-3 border-b border-line-light dark:border-line-dark flex items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-bold flex items-center gap-1.5">
              <Bell className="w-4 h-4 text-hust" />
              Đa kênh thông báo chống trễ (Android ROM Trung Quốc)
            </h3>
            <p className="text-[11px] text-[#71717A] mt-0.5">
              Gửi song song nhiều kênh — một kênh lỗi vẫn giao thành công qua các kênh còn lại.
            </p>
          </div>
          <span className="tabular text-[11px] font-semibold px-2 py-0.5 border border-line-light dark:border-line-dark bg-subtle-light dark:bg-subtle-dark">
            {settings.enabled_channels.length} kênh bật
          </span>
        </div>

        {/* ntfy */}
        <div className="space-y-2 pb-3 border-b border-line-light dark:border-line-dark">
          <label className="flex items-center justify-between text-xs font-semibold cursor-pointer">
            <span>Kênh 1 · ntfy.sh (Khuyên dùng — WebSocket trực tiếp, bỏ qua Google FCM)</span>
            <input
              type="checkbox"
              checked={form.ntfy_enabled}
              onChange={(e) => setForm({ ...form, ntfy_enabled: e.target.checked })}
              className="accent-[#B91C1C] w-4 h-4"
            />
          </label>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <input
              type="text"
              value={form.ntfy_server}
              onChange={(e) => setForm({ ...form, ntfy_server: e.target.value })}
              placeholder="https://ntfy.sh"
              className="h-9 px-3 text-xs tabular bg-canvas-light dark:bg-canvas-dark border border-line-light dark:border-line-dark focus:outline-none focus:border-hust"
            />
            <input
              type="text"
              value={form.ntfy_topic}
              onChange={(e) => setForm({ ...form, ntfy_topic: e.target.value })}
              placeholder="Tên topic bí mật (VD: hust-drl-abc123)"
              className="h-9 px-3 text-xs tabular bg-canvas-light dark:bg-canvas-dark border border-line-light dark:border-line-dark focus:outline-none focus:border-hust"
            />
          </div>
        </div>

        {/* PushPlus / WxPusher */}
        <div className="space-y-2 pb-3 border-b border-line-light dark:border-line-dark">
          <label className="flex items-center justify-between text-xs font-semibold cursor-pointer">
            <span>Kênh 2A · PushPlus (WeChat native push nội địa TQ)</span>
            <input
              type="checkbox"
              checked={form.pushplus_enabled}
              onChange={(e) => setForm({ ...form, pushplus_enabled: e.target.checked })}
              className="accent-[#B91C1C] w-4 h-4"
            />
          </label>
          <input
            type="text"
            value={form.pushplus_token}
            onChange={(e) => setForm({ ...form, pushplus_token: e.target.value })}
            placeholder="PUSHPLUS_TOKEN"
            className="w-full h-9 px-3 text-xs tabular bg-canvas-light dark:bg-canvas-dark border border-line-light dark:border-line-dark focus:outline-none focus:border-hust"
          />

          <label className="flex items-center justify-between text-xs font-semibold cursor-pointer pt-2">
            <span>Kênh 2B · WxPusher (WeChat native push dự phòng)</span>
            <input
              type="checkbox"
              checked={form.wxpusher_enabled}
              onChange={(e) => setForm({ ...form, wxpusher_enabled: e.target.checked })}
              className="accent-[#B91C1C] w-4 h-4"
            />
          </label>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <input
              type="text"
              value={form.wxpusher_app_token}
              onChange={(e) => setForm({ ...form, wxpusher_app_token: e.target.value })}
              placeholder="WXPUSHER_APP_TOKEN"
              className="h-9 px-3 text-xs tabular bg-canvas-light dark:bg-canvas-dark border border-line-light dark:border-line-dark focus:outline-none focus:border-hust"
            />
            <input
              type="text"
              value={form.wxpusher_uid}
              onChange={(e) => setForm({ ...form, wxpusher_uid: e.target.value })}
              placeholder="WXPUSHER_UID"
              className="h-9 px-3 text-xs tabular bg-canvas-light dark:bg-canvas-dark border border-line-light dark:border-line-dark focus:outline-none focus:border-hust"
            />
          </div>
        </div>

        {/* Telegram */}
        <div className="space-y-2 pb-3 border-b border-line-light dark:border-line-dark">
          <label className="flex items-center justify-between text-xs font-semibold cursor-pointer">
            <span>Kênh 3 · Telegram Bot API (Telegram Direct APK)</span>
            <input
              type="checkbox"
              checked={form.telegram_enabled}
              onChange={(e) => setForm({ ...form, telegram_enabled: e.target.checked })}
              className="accent-[#B91C1C] w-4 h-4"
            />
          </label>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <input
              type="text"
              value={form.telegram_bot_token}
              onChange={(e) => setForm({ ...form, telegram_bot_token: e.target.value })}
              placeholder="TELEGRAM_BOT_TOKEN"
              className="h-9 px-3 text-xs tabular bg-canvas-light dark:bg-canvas-dark border border-line-light dark:border-line-dark focus:outline-none focus:border-hust"
            />
            <input
              type="text"
              value={form.telegram_chat_id}
              onChange={(e) => setForm({ ...form, telegram_chat_id: e.target.value })}
              placeholder="TELEGRAM_CHAT_ID"
              className="h-9 px-3 text-xs tabular bg-canvas-light dark:bg-canvas-dark border border-line-light dark:border-line-dark focus:outline-none focus:border-hust"
            />
          </div>
        </div>

        {/* Test buttons */}
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={handleTestNow}
            disabled={testingNow}
            className="h-9 px-3 bg-[#18181B] dark:bg-[#F4F4F5] text-white dark:text-[#18181B] text-xs font-semibold inline-flex items-center gap-1.5 disabled:opacity-50"
          >
            <Send className="w-3.5 h-3.5" />
            <span>{testingNow ? 'Đang gửi...' : 'Gửi thử ngay'}</span>
          </button>

          <button
            onClick={() => handleTestDelayed(15)}
            disabled={testingDelay}
            className="h-9 px-3 border border-hust text-hust hover:bg-hust-tint dark:hover:bg-hust-darkTint text-xs font-semibold inline-flex items-center gap-1.5 disabled:opacity-50"
          >
            <Timer className="w-3.5 h-3.5" />
            <span>
              {countdown !== null && countdown > 0
                ? `Đang đếm ngược ${formatCountdown(countdown)}`
                : 'Gửi thử sau 15 phút (Test khóa màn hình)'}
            </span>
          </button>
        </div>

        {/* Collapsible Chinese-ROM checklist */}
        <div className="border border-line-light dark:border-line-dark bg-canvas-light dark:bg-canvas-dark">
          <button
            onClick={() => setRomOpen((v) => !v)}
            className="w-full px-3.5 py-2.5 flex items-center justify-between text-xs font-semibold"
          >
            <span className="flex items-center gap-1.5">
              <Smartphone className="w-3.5 h-3.5 text-hust" />
              Checklist 4 bước chống tắt thông báo trên máy ROM Trung Quốc (HyperOS / ColorOS / OriginOS)
            </span>
            {romOpen ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
          </button>
          {romOpen && (
            <ol className="px-4 pb-3.5 space-y-2 text-xs text-[#52525B] dark:text-[#D4D4D8] list-decimal list-inside border-t border-line-light dark:border-line-dark pt-3">
              <li>
                <strong className="text-[#18181B] dark:text-[#F4F4F5]">Tự khởi chạy (Autostart):</strong> Bật cho ứng dụng <code className="tabular">ntfy</code> / <code className="tabular">Telegram</code> / <code className="tabular">WeChat</code> trong Quản lý ứng dụng.
              </li>
              <li>
                <strong className="text-[#18181B] dark:text-[#F4F4F5]">Không hạn chế pin (No restrictions):</strong> Chọn chế độ pin cao nhất, tắt tiết kiệm pin nền / ngủ sâu ứng dụng.
              </li>
              <li>
                <strong className="text-[#18181B] dark:text-[#F4F4F5]">Khóa đa nhiệm (Lock in Recents):</strong> Mở màn hình đa nhiệm, kéo xuống hoặc nhấn giữ ứng dụng rồi bấm biểu tượng ổ khóa.
              </li>
              <li>
                <strong className="text-[#18181B] dark:text-[#F4F4F5]">Bật Instant delivery / Keep-Alive:</strong> Trong <code className="tabular">ntfy</code> bật <em>Instant delivery</em>; trong <em>Telegram Direct APK</em> bật <em>Keep-Alive Service</em> và <em>Background Connection</em>.
              </li>
            </ol>
          )}
        </div>
      </section>

      {/* 3. Upcoming Activity Reminders */}
      <section className="bg-surface-light dark:bg-surface-dark border border-line-light dark:border-line-dark p-4 space-y-3">
        <div className="flex items-center justify-between pb-2 border-b border-line-light dark:border-line-dark">
          <h3 className="text-sm font-bold flex items-center gap-1.5">
            <Timer className="w-4 h-4 text-hust" />
            Nhắc lịch hoạt động sắp diễn ra
          </h3>
          <input
            type="checkbox"
            checked={form.reminders_enabled ?? true}
            onChange={(e) => setForm({ ...form, reminders_enabled: e.target.checked })}
            className="accent-[#B91C1C] w-4 h-4 cursor-pointer"
          />
        </div>

        <div className="space-y-2 text-xs">
          <div className="text-[11px] text-[#71717A]">Các mốc nhắc trước giờ bắt đầu:</div>
          <div className="flex flex-wrap gap-1.5">
            {(
              [
                ['3d', '3 ngày'],
                ['24h', '1 ngày (24h)'],
                ['2h', '2 giờ'],
                ['30m', '30 phút'],
              ] as const
            ).map(([tier, label]) => {
              const list = form.reminder_tiers || ['24h', '2h', '30m']
              const active = list.includes(tier)
              return (
                <button
                  key={tier}
                  type="button"
                  onClick={() => {
                    const next = active ? list.filter((t) => t !== tier) : [...list, tier]
                    setForm({ ...form, reminder_tiers: next })
                  }}
                  className={`h-8 px-3 text-xs font-semibold border transition-colors ${
                    active
                      ? 'bg-hust text-white border-hust'
                      : 'bg-canvas-light dark:bg-canvas-dark border-line-light dark:border-line-dark hover:bg-subtle-light dark:hover:bg-subtle-dark'
                  }`}
                >
                  {label}
                </button>
              )
            })}
          </div>
        </div>

        <label className="flex items-center justify-between gap-2 p-2.5 border border-line-light dark:border-line-dark text-xs cursor-pointer">
          <span>Cho phép mốc sát giờ (2 giờ / 30 phút) vượt giờ im lặng</span>
          <input
            type="checkbox"
            checked={form.bypass_quiet_for_urgent_reminders ?? true}
            onChange={(e) =>
              setForm({ ...form, bypass_quiet_for_urgent_reminders: e.target.checked })
            }
            className="accent-[#B91C1C] w-4 h-4"
          />
        </label>

        <div>
          <button
            type="button"
            onClick={async () => {
              try {
                const res = await api.testReminderNow()
                flash('ok', `Đã gửi thử nhắc lịch mẫu (${res.delivered_count}/${res.channels.length} kênh).`)
                await load()
              } catch (err) {
                flash('err', err instanceof Error ? err.message : 'Lỗi gửi thử nhắc lịch.')
              }
            }}
            className="h-8 px-3 border border-hust text-hust hover:bg-hust-tint dark:hover:bg-hust-darkTint text-xs font-semibold inline-flex items-center gap-1.5"
          >
            <Bell className="w-3.5 h-3.5" />
            <span>Gửi thử thông báo nhắc lịch mẫu</span>
          </button>
        </div>
      </section>

      {/* 4. Filter & Quiet Hours Controls */}
      <section className="bg-surface-light dark:bg-surface-dark border border-line-light dark:border-line-dark p-4 space-y-3">
        <h3 className="text-sm font-bold flex items-center gap-1.5 pb-2 border-b border-line-light dark:border-line-dark">
          <ShieldCheck className="w-4 h-4 text-hust" />
          Bộ lọc cảnh báo &amp; Giờ im lặng
        </h3>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
          <label className="flex items-center justify-between gap-2 p-2.5 border border-line-light dark:border-line-dark cursor-pointer">
            <span>Tự động báo hoạt động mới</span>
            <input
              type="checkbox"
              checked={form.auto_notify_hoatdong}
              onChange={(e) => setForm({ ...form, auto_notify_hoatdong: e.target.checked })}
              className="accent-[#B91C1C] w-4 h-4"
            />
          </label>
          <label className="flex items-center justify-between gap-2 p-2.5 border border-line-light dark:border-line-dark cursor-pointer">
            <span>Không báo tiêu chí đang chờ duyệt</span>
            <input
              type="checkbox"
              checked={form.count_pending_as_owned}
              onChange={(e) => setForm({ ...form, count_pending_as_owned: e.target.checked })}
              className="accent-[#B91C1C] w-4 h-4"
            />
          </label>
          <label className="flex items-center justify-between gap-2 p-2.5 border border-line-light dark:border-line-dark cursor-pointer">
            <span>Bật giờ im lặng</span>
            <input
              type="checkbox"
              checked={form.quiet_hours_enabled}
              onChange={(e) => setForm({ ...form, quiet_hours_enabled: e.target.checked })}
              className="accent-[#B91C1C] w-4 h-4"
            />
          </label>
          <label className="flex items-center justify-between gap-2 p-2.5 border border-line-light dark:border-line-dark cursor-pointer">
            <span>Bỏ qua giờ im lặng cho sự kiện /dat-ve</span>
            <input
              type="checkbox"
              checked={form.bypass_quiet_for_datve}
              onChange={(e) => setForm({ ...form, bypass_quiet_for_datve: e.target.checked })}
              className="accent-[#B91C1C] w-4 h-4"
            />
          </label>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs pt-1">
          <div>
            <label className="block text-[11px] text-[#71717A] mb-1">Điểm tối thiểu (đ)</label>
            <input
              type="number"
              min={0}
              max={30}
              value={form.min_notify_points}
              onChange={(e) => setForm({ ...form, min_notify_points: Number(e.target.value) })}
              className="w-full h-9 px-2.5 tabular bg-canvas-light dark:bg-canvas-dark border border-line-light dark:border-line-dark"
            />
          </div>
          <div>
            <label className="block text-[11px] text-[#71717A] mb-1">Cảnh báo khi còn &lt;= (chỗ)</label>
            <input
              type="number"
              min={1}
              max={500}
              value={form.slot_alert_threshold}
              onChange={(e) => setForm({ ...form, slot_alert_threshold: Number(e.target.value) })}
              className="w-full h-9 px-2.5 tabular bg-canvas-light dark:bg-canvas-dark border border-line-light dark:border-line-dark"
            />
          </div>
          <div>
            <label className="block text-[11px] text-[#71717A] mb-1">Bắt đầu im lặng</label>
            <input
              type="text"
              value={form.quiet_hours_start}
              onChange={(e) => setForm({ ...form, quiet_hours_start: e.target.value })}
              className="w-full h-9 px-2.5 tabular bg-canvas-light dark:bg-canvas-dark border border-line-light dark:border-line-dark"
            />
          </div>
          <div>
            <label className="block text-[11px] text-[#71717A] mb-1">Kết thúc im lặng</label>
            <input
              type="text"
              value={form.quiet_hours_end}
              onChange={(e) => setForm({ ...form, quiet_hours_end: e.target.value })}
              className="w-full h-9 px-2.5 tabular bg-canvas-light dark:bg-canvas-dark border border-line-light dark:border-line-dark"
            />
          </div>
        </div>
      </section>

      {/* 4. Compact Scan & Filter History Table */}
      <section className="bg-surface-light dark:bg-surface-dark border border-line-light dark:border-line-dark">
        <div className="px-4 py-3 border-b border-line-light dark:border-line-dark flex items-center justify-between">
          <h3 className="text-xs font-bold uppercase tracking-wider text-[#52525B] dark:text-[#A1A1AA]">
            Lịch sử quét &amp; lọc hoạt động
          </h3>
          <span className="tabular text-[11px] text-[#71717A]">
            {logs?.seen_activities.length || 0} hoạt động · Hàng đợi sáng: {settings.pending_queue_count}
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="bg-subtle-light dark:bg-subtle-dark text-[11px] text-[#52525B] dark:text-[#A1A1AA]">
                <th className="py-2 px-3 font-semibold">Hoạt động</th>
                <th className="py-2 px-3 font-semibold">Điểm</th>
                <th className="py-2 px-3 font-semibold">Quyết định</th>
                <th className="py-2 px-3 font-semibold text-right">Thời điểm</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line-light dark:divide-line-dark">
              {!logs?.seen_activities.length ? (
                <tr>
                  <td colSpan={4} className="py-4 px-3 text-[#71717A]">
                    Chưa có lịch sử quét.
                  </td>
                </tr>
              ) : (
                logs.seen_activities.slice(0, 20).map((row) => (
                  <tr key={row.activity_id}>
                    <td className="py-2 px-3 max-w-[260px] truncate font-medium">
                      {row.title || row.activity_id}
                    </td>
                    <td className="py-2 px-3 tabular whitespace-nowrap">
                      {row.effective_gain > 0 ? `+${row.effective_gain}đ` : '0đ'}
                    </td>
                    <td className="py-2 px-3 text-[11px]">
                      <span
                        className={
                          row.status === 'notified'
                            ? 'text-[#15803D] font-semibold'
                            : row.status === 'queued'
                              ? 'text-[#B45309] font-semibold'
                              : 'text-[#71717A]'
                        }
                      >
                        {row.reason || row.status}
                      </span>
                    </td>
                    <td className="py-2 px-3 tabular text-right text-[#71717A] whitespace-nowrap">
                      {formatRelativeTime(row.first_seen_at)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}
