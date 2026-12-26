import type { AlarmPayload, ServerMessage } from '../src/stores/telemetry'

/**
 * 官网独立 Demo 的本地模拟数据源：
 * 不连接 FastAPI / MQTT / 真实设备，也不发起任何跨域请求；
 * 输出与真实后端一致的 ServerMessage 契约，驱动同一套 2D/3D 组件与告警列表。
 */
export class DemoSimulator {
  private timer = 0
  private tickCount = 0
  private readonly devices = ['MM01-TH-01', 'MM01-METER-01']
  private readonly alarms = new Map<string, AlarmPayload>()

  constructor(private readonly emit: (msg: ServerMessage) => void) {}

  start() {
    this.timer = window.setInterval(() => this.step(), 1000)
    this.step()
  }

  stop() {
    window.clearInterval(this.timer)
  }

  private step() {
    const t = this.tickCount++
    const ts = Date.now()
    const temperature = 23.5 + 2.0 * Math.sin(t / 12) + (Math.random() - 0.5) * 0.2
    const humidity = 48.0 + 0.3 * (t % 40) + (Math.random() - 0.5) * 0.4
    const voltage = 220 + 3 * Math.sin(t / 8) + (Math.random() - 0.5) * 0.5
    const power = 28.5 + (Math.random() - 0.5) * 0.4

    // 每 24 秒注入一次越限并自动恢复，演示告警联动（纯本地模拟）
    const alarmActive = t % 24 >= 10 && t % 24 < 16
    const demoTemp = alarmActive ? 33.5 : temperature

    this.emit({
      type: 'telemetry_batch',
      ts,
      items: [
        {
          device_id: this.devices[0], template_id: 'ID1', ts, seq: t + 1,
          quality: 'good', online: true,
          values: { temperature: demoTemp, humidity }
        },
        {
          device_id: this.devices[1], template_id: 'ID2', ts, seq: t + 1,
          quality: 'good', online: true,
          values: { voltage_a: voltage, power_total: power }
        }
      ]
    })

    const alarmId = 'MM01-TH-01:temperature:high'
    const existing = this.alarms.get(alarmId)
    if (alarmActive && !existing) {
      const alarm: AlarmPayload = {
        alarm_id: alarmId, device_id: this.devices[0], key: 'temperature',
        rule_kind: 'threshold', level: 'warning', state: 'active',
        trigger_value: demoTemp, threshold: 30,
        message: `temperature ${demoTemp.toFixed(2)} 超过上限 30`,
        raised_at: ts, cleared_at: null, last_seen_at: ts,
        ack_at: null, ack_by: null, silenced_until: null, note: null
      }
      this.alarms.set(alarmId, alarm)
      this.emit({ type: 'alarm:new', ...alarm })
    } else if (!alarmActive && existing) {
      const resolved: AlarmPayload = {
        ...existing, state: 'cleared', cleared_at: ts, last_seen_at: ts
      }
      this.alarms.delete(alarmId)
      this.emit({ type: 'alarm:resolved', ...resolved })
    }
  }
}
