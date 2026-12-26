<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { storeToRefs } from 'pinia'
import { ModelManager } from '../three/ModelManager'
import { useTelemetryStore } from '../stores/telemetry'

const canvasHost = ref<HTMLElement>()
const store = useTelemetryStore()
const { devices } = storeToRefs(store)
const selectedId = ref<string>('')

let model: ModelManager | null = null

onMounted(() => {
  if (!canvasHost.value) return
  model = new ModelManager(canvasHost.value, (id) => { selectedId.value = id })
  // 机柜清单后续由后端设备模型驱动；骨架阶段按已知设备渲染
  model.buildModule(Object.keys(devices.value).map((deviceId, index) => ({ deviceId, index })))
})

// 新设备上线时补建机柜
watch(() => Object.keys(devices.value).length, () => {
  model?.buildModule(Object.keys(devices.value).map((deviceId, index) => ({ deviceId, index })))
})

onBeforeUnmount(() => model?.dispose())
</script>

<template>
  <div class="dashboard">
    <div ref="canvasHost" class="canvas" />
    <aside class="panel">
      <h3>实时参数</h3>
      <el-empty v-if="!selectedId" description="点击机柜查看测点" />
      <template v-else>
        <p class="device-id">{{ selectedId }}</p>
        <el-descriptions :column="1" border size="small">
          <el-descriptions-item
            v-for="(value, key) in devices[selectedId]?.values"
            :key="key"
            :label="String(key)"
          >
            {{ value.toFixed(2) }}
          </el-descriptions-item>
        </el-descriptions>
      </template>
    </aside>
  </div>
</template>

<style scoped>
.dashboard { display: flex; height: calc(100vh - 60px); }
.canvas { flex: 1; min-width: 0; }
.panel { width: 300px; padding: 16px; border-left: 1px solid #e4e7ed; overflow: auto; }
.device-id { font-family: monospace; color: #175fa8; }
</style>
