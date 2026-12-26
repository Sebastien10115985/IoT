import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'

export interface CabinetSpec {
  deviceId: string
  index: number
  row?: number
}

/**
 * 微模块程序化建模（方案 9.2）：
 * 两排机柜 + 玻璃通道门 + 顶部走线桁架/天窗 + 底座踢脚；网孔门用 CanvasTexture 复用。
 * 不使用任何厂商模型或 Logo。数据绑定靠 userData.deviceId；
 * 遥测与告警只改材质与发光条，不重建场景，避免高频更新导致 WebGL 抖动。
 */
export class ModelManager {
  private scene = new THREE.Scene()
  private camera: THREE.PerspectiveCamera
  private renderer: THREE.WebGLRenderer
  private controls: OrbitControls
  private cabinets = new Map<string, THREE.Group>()
  private moduleGroup = new THREE.Group()
  private raycaster = new THREE.Raycaster()
  private frameId = 0
  private sharedMeshTexture: THREE.CanvasTexture | null = null

  constructor(
    private readonly container: HTMLElement,
    private readonly onPick?: (deviceId: string) => void
  ) {
    const { clientWidth: w, clientHeight: h } = container
    this.camera = new THREE.PerspectiveCamera(45, Math.max(1, w) / Math.max(1, h), 0.1, 200)
    this.camera.position.set(9, 7, 11)

    this.renderer = new THREE.WebGLRenderer({ antialias: true })
    this.renderer.setSize(Math.max(1, w), Math.max(1, h))
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    container.appendChild(this.renderer.domElement)

    this.controls = new OrbitControls(this.camera, this.renderer.domElement)
    this.controls.enableDamping = true

    this.scene.background = new THREE.Color('#f5f8fb')
    this.scene.add(new THREE.AmbientLight(0xffffff, 0.75))
    const key = new THREE.DirectionalLight(0xffffff, 1.1)
    key.position.set(10, 16, 8)
    this.scene.add(key)
    this.scene.add(this.moduleGroup)

    this.renderer.domElement.addEventListener('pointerdown', this.handlePick)
    this.animate()
  }

  /** 按设备清单生成微模块；仅设备集合变化时调用，重复调用会先释放旧资源。 */
  buildModule(specs: CabinetSpec[]): void {
    this.disposeModule()
    const pitch = 1.15
    const rowCount = Math.max(1, ...specs.map((s) => (s.row ?? 0) + 1))
    const perRow = Math.ceil(specs.length / rowCount)
    const sharedMap = this.getMeshTexture()

    specs.forEach((spec) => {
      const row = spec.row ?? (spec.index >= perRow ? 1 : 0)
      const col = row === 0 ? spec.index : spec.index - perRow
      const group = new THREE.Group()
      group.position.set((col - (perRow - 1) / 2) * pitch, 0, row === 0 ? -0.95 : 0.95)
      group.userData.deviceId = spec.deviceId

      const body = new THREE.Mesh(
        new THREE.BoxGeometry(1, 2.1, 1.1),
        new THREE.MeshStandardMaterial({ color: '#3a4048', metalness: 0.6, roughness: 0.45 })
      )
      body.position.y = 1.13
      body.userData.deviceId = spec.deviceId
      group.add(body)

      const door = new THREE.Mesh(
        new THREE.PlaneGeometry(0.92, 1.9),
        new THREE.MeshStandardMaterial({
          map: sharedMap,
          transparent: true,
          metalness: 0.4,
          roughness: 0.6
        })
      )
      door.position.set(0, 1.18, row === 0 ? 0.56 : -0.56)
      if (row === 1) door.rotation.y = Math.PI
      door.userData.deviceId = spec.deviceId
      group.add(door)

      const strip = new THREE.Mesh(
        new THREE.BoxGeometry(1.02, 0.06, 1.12),
        new THREE.MeshStandardMaterial({ color: '#12a594', emissive: '#000000' })
      )
      strip.position.y = 2.2
      strip.name = 'alarm-strip'
      group.add(strip)

      this.cabinets.set(spec.deviceId, group)
      this.moduleGroup.add(group)
    })

    this.buildAisle(specs.length, rowCount, pitch)
  }

  private buildAisle(count: number, rowCount: number, pitch: number) {
    const width = Math.max(2, Math.ceil(count / rowCount)) * pitch + 0.6
    const plinth = new THREE.Mesh(
      new THREE.BoxGeometry(width, 0.08, rowCount > 1 ? 3.1 : 1.4),
      new THREE.MeshStandardMaterial({ color: '#2c333b', metalness: 0.5, roughness: 0.7 })
    )
    plinth.position.y = 0.04
    this.moduleGroup.add(plinth)

    // 顶部走线桁架与天窗
    for (let i = 0; i < 3; ++i) {
      const beam = new THREE.Mesh(
        new THREE.BoxGeometry(width, 0.06, 0.12),
        new THREE.MeshStandardMaterial({ color: '#8b95a1', metalness: 0.7, roughness: 0.4 })
      )
      beam.position.set(0, 2.55, (i - 1) * 0.9)
      this.moduleGroup.add(beam)
    }
    const roof = new THREE.Mesh(
      new THREE.BoxGeometry(width, 0.04, 1.6),
      new THREE.MeshPhysicalMaterial({ color: '#dbe6f2', transparent: true, opacity: 0.45 })
    )
    roof.position.set(0, 2.6, 0)
    this.moduleGroup.add(roof)

    if (rowCount > 1) {
      // 通道端玻璃门
      const glass = new THREE.Mesh(
        new THREE.PlaneGeometry(1.2, 2.2),
        new THREE.MeshPhysicalMaterial({ color: '#bcd7f0', transparent: true, opacity: 0.35, side: THREE.DoubleSide })
      )
      glass.position.set(width / 2, 1.2, 0)
      glass.rotation.y = Math.PI / 2
      this.moduleGroup.add(glass)
    }
  }

  /** 告警高亮：只改发光条材质，不重建几何体或场景。 */
  setAlarm(deviceId: string, active: boolean): void {
    const strip = this.cabinets.get(deviceId)?.getObjectByName('alarm-strip') as THREE.Mesh | undefined
    if (!strip) return
    const material = strip.material as THREE.MeshStandardMaterial
    material.color.set(active ? '#d03050' : '#12a594')
    material.emissive.set(active ? '#d03050' : '#000000')
    material.emissiveIntensity = active ? 0.9 : 0
  }

  private handlePick = (event: PointerEvent): void => {
    const rect = this.renderer.domElement.getBoundingClientRect()
    const pointer = new THREE.Vector2(
      ((event.clientX - rect.left) / rect.width) * 2 - 1,
      -((event.clientY - rect.top) / rect.height) * 2 + 1
    )
    this.raycaster.setFromCamera(pointer, this.camera)
    const hit = this.raycaster.intersectObjects(this.moduleGroup.children, true)[0]
    const deviceId = hit?.object.userData.deviceId as string | undefined
    if (deviceId) this.onPick?.(deviceId)
  }

  private getMeshTexture(): THREE.CanvasTexture {
    if (this.sharedMeshTexture) return this.sharedMeshTexture
    const canvas = document.createElement('canvas')
    canvas.width = canvas.height = 64
    const ctx = canvas.getContext('2d')!
    ctx.fillStyle = '#2b3138'
    ctx.fillRect(0, 0, 64, 64)
    ctx.strokeStyle = '#59626d'
    for (let i = 0; i <= 64; i += 8) {
      ctx.beginPath(); ctx.moveTo(i, 0); ctx.lineTo(i, 64); ctx.stroke()
      ctx.beginPath(); ctx.moveTo(0, i); ctx.lineTo(64, i); ctx.stroke()
    }
    const texture = new THREE.CanvasTexture(canvas)
    texture.wrapS = texture.wrapT = THREE.RepeatWrapping
    texture.repeat.set(4, 8)
    this.sharedMeshTexture = texture
    return texture
  }

  private animate = (): void => {
    this.frameId = requestAnimationFrame(this.animate)
    this.controls.update()
    this.renderer.render(this.scene, this.camera)
  }

  private disposeModule(): void {
    const geometries = new Set<THREE.BufferGeometry>()
    const materials = new Set<THREE.Material>()
    this.moduleGroup.traverse((obj) => {
      if (obj instanceof THREE.Mesh) {
        geometries.add(obj.geometry)
        const list = Array.isArray(obj.material) ? obj.material : [obj.material]
        list.forEach((m) => materials.add(m))
      }
    })
    geometries.forEach((g) => g.dispose())
    materials.forEach((m) => m.dispose())
    this.moduleGroup.clear()
    this.cabinets.clear()
    // 共享纹理随整个 ModelManager 生命周期复用，不在单次 buildModule 中重复释放
  }

  /** 组件卸载时必须释放 WebGL 资源，避免内存泄漏。 */
  dispose(): void {
    cancelAnimationFrame(this.frameId)
    this.renderer.domElement.removeEventListener('pointerdown', this.handlePick)
    this.disposeModule()
    this.sharedMeshTexture?.dispose()
    this.sharedMeshTexture = null
    this.controls.dispose()
    this.renderer.dispose()
    this.renderer.domElement.remove()
  }
}
