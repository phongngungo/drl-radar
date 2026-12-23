import { FormEvent, useState } from 'react'
import { Lock, Radar } from 'lucide-react'
import { api, IS_PAGES_MODE } from '../lib/api'

interface PinGateProps {
  onSuccess: () => void
}

export default function PinGate({ onSuccess }: PinGateProps) {
  const [pin, setPin] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    if (!pin.trim()) return
    setLoading(true)
    setError('')
    try {
      await api.login(pin.trim())
      onSuccess()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Mã PIN không đúng.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center px-4 bg-canvas-light dark:bg-canvas-dark">
      <div className="w-full max-w-sm bg-surface-light dark:bg-surface-dark border border-line-light dark:border-line-dark p-6 sm:p-8">
        <div className="flex items-center gap-3 mb-6">
          <div className="w-9 h-9 bg-hust text-white flex items-center justify-center shrink-0">
            <Radar className="w-5 h-5" />
          </div>
          <div>
            <h1 className="text-base font-bold tracking-tight">HUST ĐRL Radar</h1>
            <p className="text-xs text-[#71717A] dark:text-[#A1A1AA]">
              Theo dõi tiêu chí thiếu &amp; săn vé /dat-ve
            </p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="pin-input" className="block text-xs font-medium text-[#52525B] dark:text-[#A1A1AA] mb-1.5">
              {IS_PAGES_MODE ? 'Khóa giải mã (STATE_ENCRYPTION_KEY)' : 'Mã PIN truy cập'}
            </label>
            <div className="relative">
              <Lock className="w-4 h-4 text-[#71717A] absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                id="pin-input"
                type="password"
                inputMode={IS_PAGES_MODE ? 'text' : 'numeric'}
                autoComplete="current-password"
                autoFocus
                value={pin}
                onChange={(e) => setPin(e.target.value)}
                placeholder={IS_PAGES_MODE ? 'Nhập khóa giải mã (chỉ 1 lần)' : 'Nhập mã PIN'}
                className="w-full h-11 pl-10 pr-3 tabular text-sm bg-canvas-light dark:bg-canvas-dark border border-line-light dark:border-line-dark focus:outline-none focus:border-hust"
              />
            </div>
          </div>

          {error && (
            <p className="text-xs text-[#DC2626] bg-[#FEF2F2] dark:bg-hust-darkTint border border-[#FECACA] dark:border-[#7F1D1D] px-3 py-2">
              {error}
            </p>
          )}

          <button
            type="submit"
            disabled={loading || !pin.trim()}
            className="w-full h-11 bg-hust hover:bg-hust-hover disabled:opacity-50 text-white text-sm font-semibold transition-colors"
          >
            {loading ? 'Đang xác thực...' : 'Mở Radar'}
          </button>
        </form>

        <p className="mt-5 text-[11px] text-[#71717A] dark:text-[#A1A1AA] leading-relaxed">
          {IS_PAGES_MODE ? (
            <>
              Dữ liệu trên GitHub Pages được mã hóa đầu-cuối bằng <code className="tabular">AES-256-GCM</code>. Khóa chỉ lưu cục bộ trên điện thoại của bạn để giải mã trực tiếp.
            </>
          ) : (
            <>
              Mã PIN được cấu hình qua biến <code className="tabular">APP_ACCESS_PIN</code> trong tệp <code className="tabular">.env</code> trên máy chủ của bạn.
            </>
          )}
        </p>
      </div>
    </div>
  )
}
