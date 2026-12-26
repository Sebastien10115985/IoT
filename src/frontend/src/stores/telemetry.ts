import { defineStore } from 'pinia'

export interface PointMeta {
  label: string
  unit: string
  decimals: number
}

/** 测点展示元数据：指标卡、3D 数字牌、详情列表共用中文名与单位。 */
export const POINT_META: Record<string, PointMeta> = {
  temperature: { label: '温度', unit: '°C', decimals: 1 },
  humidity: { label: '湿度', unit: '%RH', decimals: 1 },
  voltage_a: { label: '电压', unit: 'V', decimals: 1 },
  power_total: { label: '功率', unit: 'kW', decimals: 2 }
}

export function pointMeta(key: string): PointMeta {
  return POINT_META[key] ?? { label: key, unit: '', decimals: 2 }
}

export type Quality = 'good' | 'bad' | 'stale'

export interface DeviceState {
  deviceId: string
  templateId: string
  online: boolean
  ts: number
  seq: number
  quality: Quality
  values: Record<string, number>
}

export interface AlarmPayload {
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

export type ServerMessage =
  | { type: 'snapshot'; device_id: string; template_id?: string; ts?: number; seq?: number; quality?: Quality; values: Record<string, number>; online: boolean }
  | { type: 'alarm:snapshot'; items: AlarmPayload[] }
  | ({ type: 'alarm:new' } & AlarmPayload)
  | ({ type: 'alarm:resolved' } & AlarmPayload)
  | { type: 'device:status'; device_id: string; online: boolean; ts: number }
  | {
      type: 'telemetry_batch'
      ts: number
      items: Array<{
        device_id: string
        template_id?: string
        ts: number
        seq?: number
        quality: Quality
        online: boolean
        values: Record<string, number>
      }>
    }

/**
 * 实时状态中心：3D 场景、2D 平面图、趋势图都从这里取同一份数据。
 * 只更新字段值，不触发场景重建。
 */
export const useTelemetryStore = defineStore('telemetry', {
  state: () => ({
    connected: false,
    lastSeqTs: 0,
    devices: {} as Record<string, DeviceState>
  }),
  getters: {
    deviceList: (state) => Object.values(state.devices),
    deviceIds: (state) => Object.keys(state.devices).sort(),
    // 供 ModelManager 按 deviceId 反查，用于告警高亮与点击拾取
    byId: (state) => (id: string) => state.devices[id]
  },
  actions: {
    setConnected(value: boolean) {
      this.connected = value
    },
    applyMessage(msg: ServerMessage) {
      if (msg.type === 'snapshot') {
        this.upsert({
          device_id: msg.device_id,
          template_id: msg.template_id ?? '',
          ts: msg.ts ?? 0,
          seq: msg.seq ?? 0,
          quality: msg.quality ?? 'good',
          online: msg.online,
          values: msg.values
        })
        return
      }
      if (msg.type === 'device:status') {
        const existing = this.devices[msg.device_id]
        if (existing) {
          existing.online = msg.online
          if (!msg.online) existing.quality = 'stale'
        }
        return
      }
      if (msg.type === 'telemetry_batch') {
        // 断线重连后服务端会重发快照；按时间戳丢弃乱序帧
        if (msg.ts < this.lastSeqTs) return
        this.lastSeqTs = msg.ts
        msg.items.forEach((item) => this.upsert(item))
      }
    },
    upsert(item: {
      device_id: string
      template_id?: string
      ts: number
      seq?: number
      quality: Quality
      online: boolean
      values: Record<string, number>
    }) {
      const existing = this.devices[item.device_id] ?? {
        deviceId: item.device_id,
        templateId: '',
        online: false,
        ts: 0,
        seq: 0,
        quality: 'stale' as Quality,
        values: {}
      }
      if (item.ts && item.ts < existing.ts) return
      existing.ts = item.ts || existing.ts
      existing.seq = item.seq ?? existing.seq
      existing.templateId = item.template_id || existing.templateId
      existing.quality = item.quality
      existing.online = item.online
      Object.assign(existing.values, item.values)
      this.devices[item.device_id] = existing
    }
  }
})
