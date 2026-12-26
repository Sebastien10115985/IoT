import { defineStore } from 'pinia'

export type Quality = 'good' | 'bad' | 'stale'

export interface DeviceState {
  deviceId: string
  online: boolean
  ts: number
  quality: Quality
  values: Record<string, number>
}

export type ServerMessage =
  | { type: 'snapshot'; device_id: string; values: Record<string, number>; online: boolean }
  | {
      type: 'telemetry_batch'
      ts: number
      items: Array<{
        device_id: string
        ts: number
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
    // 供 ModelManager 按 deviceId 反查，用于告警高亮与点击拾取
    byId: (state) => (id: string) => state.devices[id]
  },
  actions: {
    setConnected(value: boolean) {
      this.connected = value
    },
    applyMessage(msg: ServerMessage) {
      if (msg.type === 'snapshot') {
        this.upsert({ device_id: msg.device_id, ts: 0, quality: 'good', online: msg.online, values: msg.values })
        return
      }
      if (msg.type === 'telemetry_batch') {
        // 断线重连后服务端会重发快照；按时间戳丢弃乱序帧
        if (msg.ts < this.lastSeqTs) return
        this.lastSeqTs = msg.ts
        msg.items.forEach((item) => this.upsert(item))
      }
    },
    upsert(item: { device_id: string; ts: number; quality: Quality; online: boolean; values: Record<string, number> }) {
      const existing = this.devices[item.device_id] ?? {
        deviceId: item.device_id,
        online: false,
        ts: 0,
        quality: 'stale' as Quality,
        values: {}
      }
      if (item.ts && item.ts < existing.ts) return
      existing.ts = item.ts || existing.ts
      existing.quality = item.quality
      existing.online = item.online
      Object.assign(existing.values, item.values)
      this.devices[item.device_id] = existing
    }
  }
})
