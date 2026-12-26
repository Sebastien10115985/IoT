import type { ServerMessage } from '../stores/telemetry'

/** 遥测 WebSocket：自动重连 + 重连后由服务端快照对齐。 */
export class TelemetrySocket {
  private ws: WebSocket | null = null
  private retry = 0
  private closedByUser = false

  constructor(
    private readonly onMessage: (msg: ServerMessage) => void,
    private readonly onState?: (connected: boolean) => void
  ) {}

  private get url(): string {
    const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
    return `${proto}://${window.location.host}/ws/telemetry`
  }

  connect(): void {
    this.closedByUser = false
    this.ws = new WebSocket(this.url)
    this.ws.onmessage = (event) => {
      try {
        this.onMessage(JSON.parse(event.data) as ServerMessage)
      } catch {
        // 非法帧直接丢弃，避免中断实时通道
      }
    }
    this.ws.onopen = () => { this.retry = 0; this.onState?.(true) }
    this.ws.onclose = () => {
      this.onState?.(false)
      if (this.closedByUser) return
      // 指数退避重连：1s → 2s → 4s … 上限 30s
        const delay = Math.min(30000, 1000 * 2 ** this.retry++)
      window.setTimeout(() => this.connect(), delay)
    }
  }

  close(): void {
    this.closedByUser = true
    this.ws?.close()
  }
}
