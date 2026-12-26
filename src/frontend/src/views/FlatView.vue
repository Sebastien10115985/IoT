<script setup lang="ts">
import { computed, ref } from 'vue'
import { storeToRefs } from 'pinia'
import { useTelemetryStore } from '../stores/telemetry'
import { useAlarmStore } from '../stores/alarms'
import MetricCards from '../components/MetricCards.vue'
import AlarmList from '../components/AlarmList.vue'
import DeviceDetail from '../components/DeviceDetail.vue'

const telemetry = useTelemetryStore()
const alarms = useAlarmStore()
const { deviceList } = storeToRefs(telemetry)
const { activeDeviceIds } = storeToRefs(alarms)
const selectedId = ref<string>('')

const alarmSet = computed(() => new Set(activeDeviceIds.value))
const topRow = computed(() => deviceList.value.filter((_, i) => i % 2 === 0))
const bottomRow = computed(() => deviceList.value.filter((_, i) => i % 2 === 1))

function cardType(deviceId: string, online: boolean, quality: string): 'success' | 'warning' | 'danger' {
  if (alarmSet.value.has(deviceId) || !online) return 'danger'
  return quality === 'good' ? 'success' : 'warning'
}
</script>

<template>
  <!-- 2D 降级视图：与 3D 共用同一份 store 状态，适用于无 WebGL 或移动端 -->
  <div class="flat">
    <MetricCards />
    <div class="body">
      <div class="layout">
        <div class="row-title">A 列机柜</div>
        <div class="row">
          <el-card v-for="device in topRow" :key="device.deviceId" shadow="hover"
                   class="device-card" :class="{ alarm: alarmSet.has(device.deviceId), selected: selectedId === device.deviceId }"
                   @click="selectedId = device.deviceId">
            <template #header>
              <span class="id">{{ device.deviceId }}</span>
              <el-tag :type="cardType(device.deviceId, device.online, device.quality)" size="small">
                {{ alarmSet.has(device.deviceId) ? '告警' : device.online ? '在线' : '离线' }}
              </el-tag>
            </template>
            <div v-for="(value, key) in device.values" :key="key" class="metric">
              <span>{{ key }}</span>
              <strong>{{ value.toFixed(2) }}</strong>
            </div>
            <el-empty v-if="!Object.keys(device.values).length" description="等待数据" :image-size="50" />
          </el-card>
        </div>
        <div class="aisle">冷通道</div>
        <div class="row-title">B 列机柜</div>
        <div class="row">
          <el-card v-for="device in bottomRow" :key="device.deviceId" shadow="hover"
                   class="device-card" :class="{ alarm: alarmSet.has(device.deviceId), selected: selectedId === device.deviceId }"
                   @click="selectedId = device.deviceId">
            <template #header>
              <span class="id">{{ device.deviceId }}</span>
              <el-tag :type="cardType(device.deviceId, device.online, device.quality)" size="small">
                {{ alarmSet.has(device.deviceId) ? '告警' : device.online ? '在线' : '离线' }}
              </el-tag>
            </template>
            <div v-for="(value, key) in device.values" :key="key" class="metric">
              <span>{{ key }}</span>
              <strong>{{ value.toFixed(2) }}</strong>
            </div>
            <el-empty v-if="!Object.keys(device.values).length" description="等待数据" :image-size="50" />
          </el-card>
        </div>
        <el-empty v-if="!deviceList.length" description="暂无设备数据，请确认采集服务与后端已启动" />
      </div>
      <aside class="panel">
        <AlarmList @select="selectedId = $event" />
        <DeviceDetail :device-id="selectedId" />
      </aside>
    </div>
  </div>
</template>

<style scoped>
.flat { padding: 12px; }
.body { display: flex; gap: 12px; }
.layout { flex: 1; min-width: 0; }
.row-title { font-size: 12px; color: #909399; margin: 6px 0; }
.row { display: flex; gap: 12px; flex-wrap: wrap; }
.aisle { height: 28px; margin: 10px 0; display: flex; align-items: center; justify-content: center;
         background: #edf4fb; color: #409eff; border-radius: 4px; font-size: 12px; }
.device-card { width: 220px; cursor: pointer; }
.device-card.alarm { border-color: #d03050; }
.device-card.selected { box-shadow: 0 0 0 2px #409eff; }
.id { font-family: monospace; margin-right: 8px; }
.metric { display: flex; justify-content: space-between; line-height: 26px; font-size: 13px; }
.panel { width: 360px; border-left: 1px solid #e4e7ed; padding-left: 12px; overflow: auto; }
</style>
