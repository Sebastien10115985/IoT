<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { storeToRefs } from 'pinia'
import { ModelManager } from '../src/three/ModelManager'
import { useTelemetryStore } from '../src/stores/telemetry'
import { useAlarmStore } from '../src/stores/alarms'
import MetricCards from '../src/components/MetricCards.vue'
import AlarmList from '../src/components/AlarmList.vue'
import DeviceDetail from '../src/components/DeviceDetail.vue'
import { DemoSimulator } from './simulator'

const telemetry = useTelemetryStore()
const alarms = useAlarmStore()
const { deviceIds, deviceList } = storeToRefs(telemetry)
const { activeDeviceIds } = storeToRefs(alarms)

const mode = ref<'3d' | '2d'>('3d')
const selectedId = ref('')
const canvasHost = ref<HTMLElement>()
let model: ModelManager | null = null
const simulator = new DemoSimulator((msg) => {
  telemetry.applyMessage(msg)
  alarms.applyMessage(msg)
})

const alarmSet = computed(() => new Set(activeDeviceIds.value))
const specs = computed(() => deviceIds.value.map((deviceId, index) => ({
  deviceId, index, row: index % 2 === 1 ? 1 : 0
})))

function syncAlarms() {
  if (!model) return
  for (const id of deviceIds.value) model.setAlarm(id, alarmSet.value.has(id))
}

function syncValues() {
  if (!model) return
  for (const device of deviceList.value) {
    model.setValues(device.deviceId, device.values, device.online, device.quality)
  }
}

function init3d() {
  if (!canvasHost.value) return
  model?.dispose()
  model = new ModelManager(canvasHost.value, (id) => { selectedId.value = id })
  model.buildModule(specs.value)
  syncAlarms()
  syncValues()
}

watch(mode, async (value) => {
  if (value === '3d') {
    // 等待 canvasHost 挂载
    await Promise.resolve()
    init3d()
  } else {
    model?.dispose()
    model = null
  }
})
watch(deviceIds, () => { if (mode.value === '3d') init3d() })
watch(activeDeviceIds, () => syncAlarms())
watch(deviceList, () => syncValues(), { deep: true })

onMounted(() => {
  telemetry.setConnected(true)
  simulator.start()
  init3d()
})
onBeforeUnmount(() => {
  simulator.stop()
  model?.dispose()
})
</script>

<template>
  <div class="demo">
    <header class="demo-header">
      <strong>微模块物联网监控 · 静态模拟演示</strong>
      <span class="hint">本地模拟数据，不连接真实设备或后端</span>
      <el-radio-group v-model="mode" size="small">
        <el-radio-button value="3d">3D 视图</el-radio-button>
        <el-radio-button value="2d">2D 视图</el-radio-button>
      </el-radio-group>
    </header>
    <MetricCards />
    <div class="body">
      <div v-show="mode === '3d'" ref="canvasHost" class="canvas" />
      <div v-show="mode === '2d'" class="flat">
        <el-card v-for="device in deviceList" :key="device.deviceId" shadow="hover"
                 class="flat-card" :class="{ alarm: alarmSet.has(device.deviceId) }"
                 @click="selectedId = device.deviceId">
          <template #header>
            <span class="id">{{ device.deviceId }}</span>
            <el-tag :type="alarmSet.has(device.deviceId) ? 'danger' : 'success'" size="small">
              {{ alarmSet.has(device.deviceId) ? '告警' : '在线' }}
            </el-tag>
          </template>
          <div v-for="(value, key) in device.values" :key="key" class="metric">
            <span>{{ key }}</span><strong>{{ value.toFixed(2) }}</strong>
          </div>
        </el-card>
      </div>
      <aside class="panel">
        <AlarmList demo @select="selectedId = $event" />
        <DeviceDetail :device-id="selectedId" demo />
      </aside>
    </div>
  </div>
</template>

<style scoped>
.demo { padding: 12px; font-family: system-ui, -apple-system, sans-serif; }
.demo-header { display: flex; align-items: center; gap: 12px; margin-bottom: 10px; flex-wrap: wrap; }
.hint { font-size: 12px; color: #909399; flex: 1; }
.body { display: flex; gap: 12px; height: 440px; }
.canvas { flex: 1; min-width: 0; border: 1px solid #e4e7ed; border-radius: 6px; }
.flat { flex: 1; min-width: 0; display: flex; gap: 12px; flex-wrap: wrap; align-content: flex-start; overflow: auto; }
.flat-card { width: 220px; cursor: pointer; }
.flat-card.alarm { border-color: #d03050; }
.id { font-family: monospace; margin-right: 8px; }
.metric { display: flex; justify-content: space-between; line-height: 26px; font-size: 13px; }
.panel { width: 320px; border-left: 1px solid #e4e7ed; padding-left: 12px; overflow: auto; }
</style>
