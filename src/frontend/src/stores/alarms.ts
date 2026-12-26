import { defineStore } from 'pinia'
import { ackAlarm, getAlarms, silenceAlarm, noteAlarm, type AlarmRecord } from '../api/http'
import type { ServerMessage } from './telemetry'

/** 告警状态：WebSocket 实时增量 + 重连时 alarm:snapshot 对齐，操作走 REST API。 */
export const useAlarmStore = defineStore('alarms', {
  state: () => ({
    items: {} as Record<string, AlarmRecord>,
    error: ''
  }),
  getters: {
    list: (state) => Object.values(state.items).sort((a, b) => b.raised_at - a.raised_at),
    active: (state) => Object.values(state.items)
      .filter((a) => a.state !== 'cleared')
      .sort((a, b) => b.raised_at - a.raised_at),
    activeDeviceIds: (state) => Array.from(
      new Set(Object.values(state.items).filter((a) => a.state !== 'cleared').map((a) => a.device_id))
    ),
    byDevice: (state) => (deviceId: string) => Object.values(state.items)
      .filter((a) => a.device_id === deviceId && a.state !== 'cleared')
  },
  actions: {
    applyMessage(msg: ServerMessage) {
      if (msg.type === 'alarm:snapshot') {
        // 重连对齐：用服务端活动告警覆盖本地
        this.items = {}
        msg.items.forEach((a) => { this.items[a.alarm_id] = a })
        return
      }
      if (msg.type === 'alarm:new' || msg.type === 'alarm:resolved') {
        const { type: _type, ...record } = msg
        this.items[record.alarm_id] = record
      }
    },
    async loadHistory(state?: string) {
      try {
        this.error = ''
        const records = await getAlarms(state)
        records.forEach((a) => { this.items[a.alarm_id] = a })
      } catch (e) {
        this.error = String(e)
      }
    },
    async ack(alarmId: string) {
      const updated = await ackAlarm(alarmId)
      this.items[updated.alarm_id] = updated
    },
    async silence(alarmId: string, durationS = 300) {
      const updated = await silenceAlarm(alarmId, durationS)
      this.items[updated.alarm_id] = updated
    },
    async note(alarmId: string, note: string) {
      const updated = await noteAlarm(alarmId, note)
      this.items[updated.alarm_id] = updated
    }
  }
})
