import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'

export interface CabinetSpec {
  deviceId: string
  index: number
}

/**
 * 微模块程序化建模（方案 9.2）：
 * 机柜箱体 BoxGeometry + 网孔门 CanvasTexture + 顶部桁架 + 底座踢脚，不使用任何厂商模型或 Logo。
 * 数据绑定靠 userData.deviceId；遥测更新只改材质与标签，不重建场景。
 */
export class ModelManager {
  private scene = new THREE.Scene()
  private camera: THREE.PerspectiveCamera
  private renderer: THREE.WebGLRenderer
  private controls: OrbitControls
  private cabinets = new Map<string, THREE.Group>()
  private raycaster = new THREE.Raycaster()
  private frameId = 0

  constructor(
    private readonly container: HTMLElement,
    private readonly onPick?: (deviceId: string) => void
  ) {
    const { clientWidth: w, clientHeight: h } = container
    this.camera = new THREE.PerspectiveCamera(45, w / h, 0.1, 200)
    this.camera.position.set(9, 7, 11)

    this.renderer = new THREE.WebGLRenderer({ antialias: true })
    this.renderer.setSize(w, h)
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    container.appendChild(this.renderer.domElement)

    this.controls = new OrbitControls(this.camera, this.renderer.domElement)
    this.controls.enableDamping = true

    this.scene.background = new THREE.Color('#f5f8fb')
    this.scene.add(new THREE.AmbientLight(0xffffff, 0.75))
    const key = new THREE.DirectionalLight(0xffffff, 1.1)
    key.position.set(10, 16, 8)
    this.scene.add(key)

    this.renderer.domElement.addEventListener('pointerdown', this.handlePick)
    this.animate()
  }

  /** 按设备清单生成一联机柜；deviceId 与后端设备模型一致。可重复调用（幂等重建）。 */
  buildModule(specs: CabinetSpec[]): void {
    this.cabinets.forEach((group) => this.scene.remove(group))
    this.cabinets.clear()
    const pitch = 1.15
    specs.forEach((spec) => {
      const group = new THREE.Group()
      group.position.set((spec.index - (specs.length - 1) / 2) * pitch, 0, 0)
      group.userData.deviceId = spec.deviceId

      const body = new THREE.Mesh(
        new THREE.BoxGeometry(1, 2.1, 1.1),
        new THREE.MeshStandardMaterial({ color: '#3a4048', metalness: 0.6, roughness: 0.45 })
      )
      body.position.y = 1.05
      body.userData.deviceId = spec.deviceId
      group.add(body)

      // 网孔门：纹理模拟孔洞，避免真实打孔带来的面数爆炸
      const door = new THREE.Mesh(
        new THREE.PlaneGeometry(0.92, 1.9),
        new THREE.MeshStandardMaterial({
          map: this.meshTexture(),
          transparent: true,
          metalness: 0.4,
          roughness: 0.6
        })
      )
      door.position.set(0, 1.1, 0.56)
      door.userData.deviceId = spec.deviceId
      group.add(door)

      // 告警发光条：默认隐藏，告警时仅改材质
      const strip = new THREE.Mesh(
        new THREE.BoxGeometry(1.02, 0.06, 1.12),
        new THREE.MeshStandardMaterial({ color: '#12a594', emissive: '#000000' })
      )
      strip.position.y = 2.14
      strip.name = 'alarm-strip'
      group.add(strip)

      this.cabinets.set(spec.deviceId, group)
      this.scene.add(group)
    })
  }

  /** 告警高亮：只改发光条材质，不重建几何体。 */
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
    const hit = this.raycaster.intersectObjects(this.scene.children, true)[0]
    const deviceId = hit?.object.userData.deviceId as string | undefined
    if (deviceId) this.onPick?.(deviceId)
  }

  private meshTexture(): THREE.CanvasTexture {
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
    return texture
  }

  private animate = (): void => {
    this.frameId = requestAnimationFrame(this.animate)
    this.controls.update()
    this.renderer.render(this.scene, this.camera)
  }

  /** 组件卸载时必须释放 WebGL 资源，避免内存泄漏。 */
  dispose(): void {
    cancelAnimationFrame(this.frameId)
    this.renderer.domElement.removeEventListener('pointerdown', this.handlePick)
    this.scene.traverse((obj) => {
      if (obj instanceof THREE.Mesh) {
        obj.geometry.dispose()
        const materials = Array.isArray(obj.material) ? obj.material : [obj.material]
        materials.forEach((m) => m.dispose())
      }
    })
    this.controls.dispose()
    this.renderer.dispose()
    this.renderer.domElement.remove()
  }
}
