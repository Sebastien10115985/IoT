<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'
import { getHistory, type HistoryPoint } from '../api/http'
import { useTelemetryStore } from '../stores/telemetry'

const props = defineProps<{ deviceId: string; pointKey?: string }>()
const telemetry = useTelemetryStore()

const host = ref<HTMLElement>()
const selectedKey = ref('')
const rangeMinutes = ref(30)
const bucketSeconds = ref(0)
const loading = ref(false)
const error = ref('')
const points = ref<HistoryPoint[]>([])

let chart: echarts.ECharts | null = null

const keys = computed(() => {
  const dev = telemetry.byId(props.deviceId)
  return dev ? Object.keys(dev.values) : []
})

const activeKey = computed(() => {
  if (selectedKey.value && keys.value.includes(selectedKey.value)) return selectedKey.value
  if (props.pointKey && keys.value.includes(props.pointKey)) return props.pointKey
  return keys.value[0] ?? ''
})

function render() {
  if (!chart) return
  const downsampled = bucketSeconds.value > 0
  const series = points.value.map((p) => [
    p.ts,
    downsampled ? (p.avg ?? null) : (p.value ?? null)
  ])
  chart.setOption({
    tooltip: { trigger: 'axis' },
    grid: { left: 48, right: 20, top: 24, bottom: 36 },
    xAxis: { type: 'time', axisLabel: { formatter: '{HH}:{mm}' } },
    yAxis: { type: 'value', scale: true },
    series: [{ name: activeKey.value, type: 'line', showSymbol: false, data: series, smooth: true }]
  }, true)
}

async function load() {
  if (!props.deviceId || !activeKey.value) {
    points.value = []
    render()
    return
  }
  loading.value = true
  error.value = ''
  try {
    const end = Date.now()
    const start = end - rangeMinutes.value * 60 * 1000
    const resp = await getHistory({
      device_id: props.deviceId,
      key: activeKey.value,
      start,
      end,
      limit: 1000,
      bucket_ms: bucketSeconds.value > 0 ? bucketSeconds.value * 1000 : undefined
    })
    points.value = resp.points
    render()
  } catch (e) {
    error.value = String(e)
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  if (host.value) chart = echarts.init(host.value)
  void load()
})

onBeforeUnmount(() => {
  chart?.dispose()
  chart = null
})

watch(() => props.deviceId, () => { selectedKey.value = ''; void load() })
watch([activeKey, rangeMinutes, bucketSeconds], () => void load())
</script>

<template>
  <div class="history">
    <div class="toolbar">
      <el-select v-model="selectedKey" size="small" placeholder="测点" style="width: 140px">
        <el-option v-for="k in keys" :key="k" :label="k" :value="k" />
      </el-select>
      <el-select v-model="rangeMinutes" size="small" style="width: 110px">
        <el-option :value="10" label="近 10 分钟" />
        <el-option :value="30" label="近 30 分钟" />
        <el-option :value="120" label="近 2 小时" />
        <el-option :value="1440" label="近 24 小时" />
      </el-select>
      <el-select v-model="bucketSeconds" size="small" style="width: 120px">
        <el-option :value="0" label="原始点" />
        <el-option :value="10" label="10 秒降采样" />
        <el-option :value="60" label="1 分钟降采样" />
        <el-option :value="300" label="5 分钟降采样" />
      </el-select>
      <el-button size="small" :loading="loading" @click="load">刷新</el-button>
    </div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon />
    <div ref="host" class="chart" />
    <el-empty v-if="!points.length && !loading" description="该时间范围内暂无历史数据" :image-size="50" />
  </div>
</template>

<style scoped>
.history { padding: 8px 0; }
.toolbar { display: flex; gap: 8px; align-items: center; margin-bottom: 8px; flex-wrap: wrap; }
.chart { width: 100%; height: 220px; }
</style>
