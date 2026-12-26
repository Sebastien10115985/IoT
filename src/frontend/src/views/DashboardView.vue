<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { storeToRefs } from 'pinia'
import { ModelManager } from '../three/ModelManager'
import { useTelemetryStore } from '../stores/telemetry'
import { useAlarmStore } from '../stores/alarms'
import MetricCards from '../components/MetricCards.vue'
import AlarmList from '../components/AlarmList.vue'
import DeviceDetail from '../components/DeviceDetail.vue'

const canvasHost = ref<HTMLElement>()
const telemetry = useTelemetryStore()
const alarms = useAlarmStore()
const { deviceIds } = storeToRefs(telemetry)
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

onMounted(() => {
  if (!canvasHost.value) return
  model = new ModelManager(canvasHost.value, (id) => { selectedId.value = id })
  model.buildModule(specs.value)
  syncAlarms()
})

// 仅当设备集合变化才重建场景；遥测与告警更新只改材质与发光条
watch(deviceIds, (ids) => {
  model?.buildModule(specs.value)
  syncAlarms()
  if (selectedId.value && !ids.includes(selectedId.value)) selectedId.value = ids[0] ?? ''
})
watch(activeDeviceIds, () => syncAlarms())

onBeforeUnmount(() => model?.dispose())
</script>

<template>
  <div class="dashboard">
    <MetricCards />
    <div class="body">
      <div ref="canvasHost" class="canvas" />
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
.panel { width: 360px; padding: 0 0 0 12px; border-left: 1px solid #e4e7ed; overflow: auto; }
</style>
