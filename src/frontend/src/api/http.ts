/** 后端 HTTP API 客户端：历史趋势、告警处理与配置查询。 */

export interface AlarmRecord {
  alarm_id: string
  device_id: string
  key: string
  rule_kind: string
  level: 'info' | 'warning' | 'critical'
  state: 'active' | 'acked' | 'silenced' | 'cleared'
  trigger_value: number | null
  threshold: number | null
  message: string
  raised_at: number
  cleared_at: number | null
  last_seen_at: number
  ack_at: number | null
  ack_by: string | null
  silenced_until: number | null
  note: string | null
}

export interface HistoryPoint {
  ts: number
  value?: number
  key?: string
  quality?: string
  avg?: number
  min?: number
  max?: number
  count?: number
}

export interface HistoryResponse {
  device_id: string
  key: string | null
  bucket_ms: number | null
  points: HistoryPoint[]
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`/api${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) }
  })
  if (!resp.ok) {
    const text = await resp.text().catch(() => resp.statusText)
    throw new Error(`HTTP ${resp.status}: ${text}`)
  }
  return (await resp.json()) as T
}

export function getHistory(params: {
  device_id: string
  key?: string
  start?: number
  end?: number
  limit?: number
  bucket_ms?: number
}): Promise<HistoryResponse> {
  const query = new URLSearchParams()
  query.set('device_id', params.device_id)
  if (params.key) query.set('key', params.key)
  if (params.start !== undefined) query.set('start', String(params.start))
  if (params.end !== undefined) query.set('end', String(params.end))
  if (params.limit !== undefined) query.set('limit', String(params.limit))
  if (params.bucket_ms !== undefined) query.set('bucket_ms', String(params.bucket_ms))
  return request<HistoryResponse>(`/history?${query.toString()}`)
}

export function getAlarms(state?: string): Promise<AlarmRecord[]> {
  const query = state ? `?state=${encodeURIComponent(state)}` : ''
  return request<AlarmRecord[]>(`/alarms${query}`)
}

export function ackAlarm(alarmId: string, by = 'operator', note?: string): Promise<AlarmRecord> {
  return request<AlarmRecord>(`/alarms/${encodeURIComponent(alarmId)}/ack`, {
    method: 'POST',
    body: JSON.stringify({ by, note })
  })
}

export function silenceAlarm(alarmId: string, durationS = 300, note?: string): Promise<AlarmRecord> {
  return request<AlarmRecord>(`/alarms/${encodeURIComponent(alarmId)}/silence`, {
    method: 'POST',
    body: JSON.stringify({ duration_s: durationS, note })
  })
}

export function noteAlarm(alarmId: string, note: string): Promise<AlarmRecord> {
  return request<AlarmRecord>(`/alarms/${encodeURIComponent(alarmId)}/note`, {
    method: 'POST',
    body: JSON.stringify({ note })
  })
}
