import { useCallback, useEffect, useState } from 'react'
import {
  CheckSquare,
  LogOut,
  Moon,
  Radar,
  Settings,
  Sun,
  Ticket,
} from 'lucide-react'
import { api, formatRelativeTime, IS_PAGES_MODE } from './lib/api'
import CriteriaPage from './pages/CriteriaPage'
import PinGate from './pages/PinGate'
import RadarPage from './pages/RadarPage'
import SettingsPage from './pages/SettingsPage'
import TicketWatchPage from './pages/TicketWatchPage'

type ViewKey = 'radar' | 'tickets' | 'criteria' | 'settings'

const NAV_ITEMS: { key: ViewKey; label: string; icon: typeof Radar }[] = [
  { key: 'radar', label: 'Đề xuất', icon: Radar },
  { key: 'tickets', label: 'Săn vé', icon: Ticket },
  { key: 'criteria', label: 'Tiêu chí', icon: CheckSquare },
  { key: 'settings', label: 'Cài đặt', icon: Settings },
]

export default function App() {
  const [authChecked, setAuthChecked] = useState(false)
  const [authenticated, setAuthenticated] = useState(false)
  const [view, setView] = useState<ViewKey>('radar')
  const [dark, setDark] = useState<boolean>(() => localStorage.getItem('radar_theme') === 'dark')
  const [score, setScore] = useState<number | null>(null)
  const [maxPoints, setMaxPoints] = useState<number>(100)
  const [demoMode, setDemoMode] = useState<boolean>(false)
  const [criterionJump, setCriterionJump] = useState<string | null>(null)
  const [refreshTick, setRefreshTick] = useState(0)

  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark)
    localStorage.setItem('radar_theme', dark ? 'dark' : 'light')
  }, [dark])

  const checkAuth = useCallback(async () => {
    try {
      const res = await api.authStatus()
      setAuthenticated(res.authenticated)
      if (res.authenticated) {
        const h = await api.getRadar({})
        setScore(h.totals.current_score)
        setMaxPoints(h.totals.max_points)
        setDemoMode(h.demo_mode)
      }
    } catch {
      setAuthenticated(false)
    } finally {
      setAuthChecked(true)
    }
  }, [])

  useEffect(() => {
    checkAuth()
  }, [checkAuth])

  const handleScoreChanged = useCallback((s: number, max: number, demo: boolean) => {
    setScore(s)
    setMaxPoints(max)
    setDemoMode(demo)
  }, [])

  const handleLogout = async () => {
    await api.logout()
    setAuthenticated(false)
  }

  if (!authChecked) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-canvas-light dark:bg-canvas-dark text-xs text-[#71717A]">
        Đang khởi động HUST ĐRL Radar...
      </div>
    )
  }

  if (!authenticated) {
    return (
      <PinGate
        onSuccess={() => {
          setAuthenticated(true)
          checkAuth()
        }}
      />
    )
  }

  return (
    <div className="min-h-screen bg-canvas-light dark:bg-canvas-dark flex flex-col lg:flex-row">
      {/* Desktop Left Sidebar (240px) */}
      <aside className="hidden lg:flex lg:flex-col lg:w-60 lg:fixed lg:inset-y-0 lg:left-0 bg-surface-light dark:bg-surface-dark border-r border-line-light dark:border-line-dark">
        <div className="px-5 py-5 border-b border-line-light dark:border-line-dark flex items-center gap-3">
          <div className="w-8 h-8 bg-hust text-white flex items-center justify-center shrink-0">
            <Radar className="w-4 h-4" />
          </div>
          <div className="min-w-0">
            <div className="text-sm font-bold tracking-tight truncate">HUST ĐRL Radar</div>
            <div className="flex items-center gap-1.5 text-[10px] text-[#71717A] dark:text-[#A1A1AA]">
              <span className="w-1.5 h-1.5 rounded-full bg-hust radar-dot" />
              <span>Đang giám sát 24/7</span>
            </div>
          </div>
        </div>

        {/* Score readout */}
        {score !== null && (
          <div className="mx-4 mt-4 p-3 border border-line-light dark:border-line-dark bg-canvas-light dark:bg-canvas-dark">
            <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-[#71717A] font-semibold">
              <span>ĐRL hiện tại</span>
              {demoMode && (
                <span className="text-[#B45309] border border-[#FDE68A] dark:border-[#78350F] bg-[#FFFBEB] dark:bg-[#2A200D] px-1">
                  DỮ LIỆU MẪU
                </span>
              )}
            </div>
            <div className="tabular text-xl font-bold mt-1">
              {score}
              <span className="text-xs font-normal text-[#71717A]"> / {maxPoints}</span>
            </div>
          </div>
        )}

        <nav className="flex-1 p-3 space-y-1 mt-2">
          {NAV_ITEMS.map(({ key, label, icon: Icon }) => {
            const active = view === key
            return (
              <button
                key={key}
                onClick={() => setView(key)}
                className={`w-full h-10 px-3 flex items-center gap-2.5 text-sm font-medium transition-colors border-l-2 ${
                  active
                    ? 'border-hust bg-hust-tint dark:bg-hust-darkTint text-hust font-semibold'
                    : 'border-transparent text-[#52525B] dark:text-[#A1A1AA] hover:bg-subtle-light dark:hover:bg-subtle-dark'
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span>{label}</span>
              </button>
            )
          })}
        </nav>

        <div className="p-3 border-t border-line-light dark:border-line-dark flex items-center gap-2">
          <button
            onClick={() => setDark((v) => !v)}
            className="flex-1 h-9 px-3 border border-line-light dark:border-line-dark text-xs font-medium flex items-center justify-center gap-1.5 hover:bg-subtle-light dark:hover:bg-subtle-dark"
          >
            {dark ? <Sun className="w-3.5 h-3.5" /> : <Moon className="w-3.5 h-3.5" />}
            <span>{dark ? 'Sáng' : 'Tối'}</span>
          </button>
          <button
            onClick={handleLogout}
            title="Đăng xuất"
            className="h-9 w-9 border border-line-light dark:border-line-dark flex items-center justify-center text-[#71717A] hover:text-hust hover:border-hust"
          >
            <LogOut className="w-3.5 h-3.5" />
          </button>
        </div>
      </aside>

      {/* Mobile Sticky Top Bar */}
      <header className="lg:hidden sticky top-0 z-30 h-13 px-4 py-2.5 bg-surface-light dark:bg-surface-dark border-b border-line-light dark:border-line-dark flex items-center justify-between gap-2">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="w-7 h-7 bg-hust text-white flex items-center justify-center shrink-0">
            <Radar className="w-4 h-4" />
          </div>
          <div className="min-w-0">
            <div className="text-xs font-bold leading-none">HUST ĐRL Radar</div>
            <div className="flex items-center gap-1 text-[10px] text-[#71717A] mt-0.5">
              <span className="w-1.5 h-1.5 rounded-full bg-hust radar-dot" />
              <span>{demoMode ? 'DỮ LIỆU MẪU' : 'Trực tuyến'}</span>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {score !== null && (
            <span className="tabular text-xs font-bold px-2 py-1 border border-line-light dark:border-line-dark bg-canvas-light dark:bg-canvas-dark">
              {score}/{maxPoints}
            </span>
          )}
          <button
            onClick={() => setDark((v) => !v)}
            className="w-8 h-8 border border-line-light dark:border-line-dark flex items-center justify-center"
            aria-label="Đổi giao diện sáng tối"
          >
            {dark ? <Sun className="w-3.5 h-3.5" /> : <Moon className="w-3.5 h-3.5" />}
          </button>
        </div>
      </header>

      {/* Main Workspace */}
      <main className="flex-1 lg:pl-60 pb-20 lg:pb-10">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 py-4 sm:py-6">
          {IS_PAGES_MODE && (
            <div className="mb-4 px-3 py-2 text-[11px] bg-subtle-light dark:bg-subtle-dark border border-line-light dark:border-line-dark text-[#52525B] dark:text-[#D4D4D8] flex flex-wrap items-center justify-between gap-2">
              <span>
                <strong>Bản xem 24/7 (GitHub Pages):</strong> Dữ liệu mã hóa AES-256-GCM · Cập nhật{' '}
                <span className="tabular font-semibold">{formatRelativeTime(api.getSnapshotTime())}</span>
              </span>
              <span className="text-[10px] text-[#71717A]">Bấm Đồng bộ để tải bản chụp mới nhất</span>
            </div>
          )}
          {demoMode && (
            <div className="mb-4 px-3 py-2 text-[11px] bg-[#FFFBEB] dark:bg-[#2A200D] border border-[#FDE68A] dark:border-[#78350F] text-[#92400E] dark:text-[#FCD34D] flex items-center justify-between gap-2">
              <span>
                <strong>DỮ LIỆU MẪU:</strong> Đang hiển thị tiêu chí &amp; hoạt động HUST 2026 minh họa để bạn trải nghiệm ngay. Vào <strong>Cài đặt</strong> để kết nối iCTSV thật.
              </span>
              <button
                onClick={() => setView('settings')}
                className="font-semibold underline shrink-0"
              >
                Kết nối
              </button>
            </div>
          )}

          {view === 'radar' && (
            <RadarPage
              key={`radar-${refreshTick}`}
              initialCriterion={criterionJump}
              onClearCriterion={() => setCriterionJump(null)}
              onScoreChanged={handleScoreChanged}
            />
          )}
          {view === 'tickets' && <TicketWatchPage key={`tickets-${refreshTick}`} />}
          {view === 'criteria' && (
            <CriteriaPage
              key={`criteria-${refreshTick}`}
              onSelectCriterion={(cid) => {
                setCriterionJump(cid)
                setView('radar')
              }}
              onScoreChanged={handleScoreChanged}
            />
          )}
          {view === 'settings' && (
            <SettingsPage
              onConfigChanged={() => {
                setRefreshTick((t) => t + 1)
                checkAuth()
              }}
            />
          )}
        </div>
      </main>

      {/* Mobile Fixed 4-Tab Bottom Navigation Bar */}
      <nav className="lg:hidden fixed bottom-0 inset-x-0 z-30 bg-surface-light dark:bg-surface-dark border-t border-line-light dark:border-line-dark pb-safe">
        <div className="grid grid-cols-4">
          {NAV_ITEMS.map(({ key, label, icon: Icon }) => {
            const active = view === key
            return (
              <button
                key={key}
                onClick={() => setView(key)}
                className={`min-h-[52px] flex flex-col items-center justify-center gap-1 text-[10px] font-semibold transition-colors ${
                  active ? 'text-hust' : 'text-[#71717A] dark:text-[#A1A1AA]'
                }`}
              >
                <Icon className="w-4 h-4" />
                <span>{label}</span>
              </button>
            )
          })}
        </div>
      </nav>
    </div>
  )
}
