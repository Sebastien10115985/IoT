<script setup lang="ts">
import { computed } from 'vue'
import { storeToRefs } from 'pinia'
import { useTelemetryStore } from '../stores/telemetry'
import { useAlarmStore } from '../stores/alarms'

const telemetry = useTelemetryStore()
const alarms = useAlarmStore()
const { deviceList, connected } = storeToRefs(telemetry)
const { active } = storeToRefs(alarms)

const onlineCount = computed(() => deviceList.value.filter((d) => d.online).length)
const criticalCount = computed(() => active.value.filter((a) => a.level === 'critical').length)

const averages = computed(() => {
  const keys = ['temperature', 'humidity']
  const result: Record<string, string> = {}
  for (const key of keys) {
    const values = deviceList.value
      .filter((d) => d.online && d.quality === 'good' && typeof d.values[key] === 'number')
      .map((d) => d.values[key])
    result[key] = values.length
      ? (values.reduce((s, v) => s + v, 0) / values.length).toFixed(1)
      : '--'
  }
  return result
})
</script>

<template>
  <el-row :gutter="12" class="metrics">
    <el-col :span="4">
      <el-card shadow="never" class="metric-card">
        <div class="label">实时通道</div>
        <div class="value" :class="connected ? 'ok' : 'bad'">{{ connected ? '在线' : '断开' }}</div>
      </el-card>
    </el-col>
    <el-col :span="4">
      <el-card shadow="never" class="metric-card">
        <div class="label">在线设备</div>
        <div class="value">{{ onlineCount }} / {{ deviceList.length }}</div>
      </el-card>
    </el-col>
    <el-col :span="4">
      <el-card shadow="never" class="metric-card">
        <div class="label">平均温度</div>
        <div class="value">{{ averages.temperature }} <small>°C</small></div>
      </el-card>
    </el-col>
    <el-col :span="4">
      <el-card shadow="never" class="metric-card">
        <div class="label">平均湿度</div>
        <div class="value">{{ averages.humidity }} <small>%RH</small></div>
      </el-card>
    </el-col>
    <el-col :span="4">
      <el-card shadow="never" class="metric-card">
        <div class="label">当前告警</div>
        <div class="value" :class="active.length ? 'bad' : 'ok'">{{ active.length }}</div>
      </el-card>
    </el-col>
    <el-col :span="4">
      <el-card shadow="never" class="metric-card">
        <div class="label">严重/危急</div>
        <div class="value" :class="criticalCount ? 'bad' : 'ok'">{{ criticalCount }}</div>
      </el-card>
    </el-col>
  </el-row>
</template>

<style scoped>
.metrics { margin-bottom: 12px; }
.metric-card :deep(.el-card__body) { padding: 10px 14px; }
.label { font-size: 12px; color: #909399; }
.value { font-size: 22px; font-weight: 600; line-height: 30px; }
.value small { font-size: 12px; font-weight: 400; color: #909399; }
.ok { color: #18a058; }
.bad { color: #d03050; }
</style>
