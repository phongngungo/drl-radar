/**
 * Client-side AES-256-GCM + PBKDF2-SHA256 snapshot loader for GitHub Pages.
 * Passphrase stays strictly on the user's device (localStorage).
 */
import type {
  CriteriaResponse,
  LogsResponse,
  PlanResponse,
  RadarResponse,
  RegisteredActivitiesResponse,
  SettingsResponse,
  TicketsResponse,
} from '../types'

const KEY_STORAGE = 'radar_pages_key'

export interface EncryptedEnvelope {
  v: number
  iter: number
  salt: string
  iv: string
  ct: string
}

export interface DecryptedSnapshot {
  exported_at: string
  radar: RadarResponse
  criteria: CriteriaResponse
  registered: RegisteredActivitiesResponse
  tickets: TicketsResponse
  logs: LogsResponse
  plans: Record<string, PlanResponse>
  settings: SettingsResponse
}

let cachedSnapshot: DecryptedSnapshot | null = null

function b64ToBytes(b64: string): Uint8Array {
  const bin = atob(b64)
  const out = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i)
  return out
}

async function decryptEnvelope(env: EncryptedEnvelope, passphrase: string): Promise<DecryptedSnapshot> {
  const enc = new TextEncoder()
  const keyMaterial = await crypto.subtle.importKey(
    'raw',
    enc.encode(passphrase),
    'PBKDF2',
    false,
    ['deriveKey']
  )
  const saltBytes = b64ToBytes(env.salt)
  const ivBytes = b64ToBytes(env.iv)
  const ctBytes = b64ToBytes(env.ct)
  const key = await crypto.subtle.deriveKey(
    {
      name: 'PBKDF2',
      salt: saltBytes.buffer as ArrayBuffer,
      iterations: env.iter || 100000,
      hash: 'SHA-256',
    },
    keyMaterial,
    { name: 'AES-GCM', length: 256 },
    false,
    ['decrypt']
  )
  const plainBuf = await crypto.subtle.decrypt(
    { name: 'AES-GCM', iv: ivBytes.buffer as ArrayBuffer },
    key,
    ctBytes.buffer as ArrayBuffer
  )
  return JSON.parse(new TextDecoder().decode(plainBuf)) as DecryptedSnapshot
}

export function getStoredPagesKey(): string {
  return localStorage.getItem(KEY_STORAGE) || ''
}

export function clearPagesKey(): void {
  localStorage.removeItem(KEY_STORAGE)
  cachedSnapshot = null
}

export function getCachedSnapshot(): DecryptedSnapshot | null {
  return cachedSnapshot
}

export async function unlockAndLoadSnapshot(passphrase: string, forceReload = false): Promise<DecryptedSnapshot> {
  if (cachedSnapshot && !forceReload) return cachedSnapshot
  const res = await fetch(`./snapshot.enc.json?t=${Date.now()}`, { cache: 'no-store' })
  if (!res.ok) {
    throw new Error('Không tải được bản chụp dữ liệu (snapshot.enc.json).')
  }
  const env = (await res.json()) as EncryptedEnvelope
  try {
    const snap = await decryptEnvelope(env, passphrase)
    localStorage.setItem(KEY_STORAGE, passphrase)
    cachedSnapshot = snap
    return snap
  } catch {
    throw new Error('Khóa giải mã không đúng.')
  }
}

export async function loadSnapshotIfSaved(): Promise<boolean> {
  const saved = getStoredPagesKey()
  if (!saved) return false
  try {
    await unlockAndLoadSnapshot(saved, false)
    return true
  } catch {
    clearPagesKey()
    return false
  }
}
