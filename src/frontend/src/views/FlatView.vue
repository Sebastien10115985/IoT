<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { useTelemetryStore } from '../stores/telemetry'

const store = useTelemetryStore()
const { deviceList } = storeToRefs(store)

function statusType(online: boolean, quality: string): 'success' | 'warning' | 'danger' {
  if (!online) return 'danger'
  return quality === 'good' ? 'success' : 'warning'
}
</script>

<template>
  <!-- 2D 降级视图：与 3D 共用同一份 store 状态，适用于无 WebGL 或移动端 -->
  <div class="flat">
    <el-row :gutter="16">
      <el-col v-for="device in deviceList" :key="device.deviceId" :span="6">
        <el-card class="device-card" shadow="hover">
          <template #header>
            <span class="id">{{ device.deviceId }}</span>
            <el-tag :type="statusType(device.online, device.quality)" size="small">
              {{ device.online ? '在线' : '离线' }}
            </el-tag>
          </template>
          <div v-for="(value, key) in device.values" :key="key" class="metric">
            <span>{{ key }}</span>
            <strong>{{ value.toFixed(2) }}</strong>
          </div>
          <el-empty v-if="!Object.keys(device.values).length" description="等待数据" :image-size="60" />
        </el-card>
      </el-col>
    </el-row>
    <el-empty v-if="!deviceList.length" description="暂无设备数据，请确认采集服务与后端已启动" />
  </div>
</template>

<style scoped>
.flat { padding: 16px; }
.device-card { margin-bottom: 16px; }
.id { font-family: monospace; margin-right: 8px; }
.metric { display: flex; justify-content: space-between; line-height: 28px; }
</style>
