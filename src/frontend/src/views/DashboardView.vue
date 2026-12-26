<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { storeToRefs } from 'pinia'
import { ModelManager } from '../three/ModelManager'
import { useTelemetryStore, pointMeta } from '../stores/telemetry'
import { useAlarmStore } from '../stores/alarms'
import MetricCards from '../components/MetricCards.vue'
import AlarmList from '../components/AlarmList.vue'
import DeviceDetail from '../components/DeviceDetail.vue'

const canvasHost = ref<HTMLElement>()
const telemetry = useTelemetryStore()
const alarms = useAlarmStore()
const { deviceIds, devices } = storeToRefs(telemetry)
const { activeDeviceIds } = storeToRefs(alarms)
const selectedId = ref<string>('')

let model: ModelManager | null = null

const specs = computed(() => deviceIds.value.map((deviceId, index) => ({
  deviceId,
  index,
  row: index % 2 === 1 ? 1 : 0
})))

function syncAlarms() {
  if (!model) return
  const active = new Set(activeDeviceIds.value)
  for (const id of deviceIds.value) model.setAlarm(id, active.has(id))
}

function syncValues() {
  if (!model) return
  for (const device of Object.values(devices.value)) {
    model.setValues(device.deviceId, device.values, device.online, device.quality)
  }
}

onMounted(() => {
  if (!canvasHost.value) return
  model = new ModelManager(canvasHost.value, (id) => { selectedId.value = id })
  model.buildModule(specs.value)
  syncAlarms()
  syncValues()
})

// 仅当设备集合变化才重建场景；遥测与告警更新只改材质、发光条与数字看板
watch(deviceIds, (ids) => {
  model?.buildModule(specs.value)
  syncAlarms()
  syncValues()
  if (selectedId.value && !ids.includes(selectedId.value)) selectedId.value = ids[0] ?? ''
})
watch(activeDeviceIds, () => syncAlarms())
watch(devices, () => syncValues(), { deep: true })

onBeforeUnmount(() => model?.dispose())
</script>

<template>
  <div class="dashboard">
    <MetricCards />
    <div class="body">
      <div ref="canvasHost" class="canvas" />
      <div class="readout">
        <div v-for="d in telemetry.deviceList" :key="d.deviceId" class="readout-group">
          <div class="readout-title">{{ d.deviceId }}</div>
          <div v-for="(value, key) in d.values" :key="key" class="readout-line">
            <span>{{ pointMeta(String(key)).label }}</span>
            <strong>{{ value.toFixed(pointMeta(String(key)).decimals) }} {{ pointMeta(String(key)).unit }}</strong>
          </div>
          <div v-if="!Object.keys(d.values).length" class="readout-empty">等待遥测数据</div>
        </div>
      </div>
      <aside class="panel">
        <AlarmList @select="selectedId = $event" />
        <DeviceDetail :device-id="selectedId" />
      </aside>
    </div>
  </div>
</template>

<style scoped>
.dashboard { padding: 12px; }
.body { display: flex; height: calc(100vh - 180px); min-height: 420px; }
.canvas { flex: 1; min-width: 0; border: 1px solid #e4e7ed; border-radius: 6px; }
.readout { width: 190px; padding: 0 12px; overflow: auto; display: flex; flex-direction: column; gap: 12px; }
.readout-group { border: 1px solid #e4e7ed; border-radius: 6px; padding: 10px 12px; background: #fafcff; }
.readout-title { font-size: 12px; font-weight: 600; color: #303133; margin-bottom: 8px; font-family: monospace; }
.readout-line { display: flex; justify-content: space-between; align-items: baseline; line-height: 26px; font-size: 13px; color: #606266; }
.readout-line strong { color: #175fa8; font-size: 15px; }
.readout-empty { font-size: 12px; color: #909399; }
.panel { width: 340px; padding: 0 0 0 12px; border-left: 1px solid #e4e7ed; overflow: auto; }
</style>
