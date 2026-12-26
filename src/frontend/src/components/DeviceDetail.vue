<script setup lang="ts">
import { computed, ref } from 'vue'
import { storeToRefs } from 'pinia'
import { useTelemetryStore } from '../stores/telemetry'
import { useAlarmStore } from '../stores/alarms'
import HistoryChart from './HistoryChart.vue'

const props = withDefaults(defineProps<{ deviceId: string; demo?: boolean }>(), { demo: false })
const telemetry = useTelemetryStore()
const alarms = useAlarmStore()
const { devices } = storeToRefs(telemetry)
const noteText = ref('')
const noteMsg = ref('')

const device = computed(() => devices.value[props.deviceId])
const deviceAlarms = computed(() => alarms.byDevice(props.deviceId))

async function submitNote(alarmId: string) {
  if (!noteText.value.trim()) return
  try {
    await alarms.note(alarmId, noteText.value.trim())
    noteText.value = ''
    noteMsg.value = '备注已保存'
  } catch (e) {
    noteMsg.value = String(e)
  }
}
</script>

<template>
  <div class="detail">
    <template v-if="device">
      <div class="head">
        <strong>{{ device.deviceId }}</strong>
        <el-tag :type="device.online ? 'success' : 'danger'" size="small">
          {{ device.online ? '在线' : '离线' }}
        </el-tag>
        <el-tag size="small" :type="device.quality === 'good' ? 'success' : 'warning'">
          {{ device.quality }}
        </el-tag>
      </div>
      <el-descriptions :column="2" border size="small" class="values">
        <el-descriptions-item v-for="(value, key) in device.values" :key="key" :label="String(key)">
          {{ value.toFixed(2) }}
        </el-descriptions-item>
      </el-descriptions>
      <el-empty v-if="!Object.keys(device.values).length" description="等待遥测数据" :image-size="50" />
    </template>
    <el-empty v-else description="请选择设备" :image-size="60" />

    <div v-if="deviceAlarms.length" class="notes">
      <h4>当前告警与备注</h4>
      <div v-for="a in deviceAlarms" :key="a.alarm_id" class="note-item">
        <div>{{ a.message }} <el-tag size="small" :type="a.level === 'critical' ? 'danger' : 'warning'">{{ a.state }}</el-tag></div>
        <div v-if="a.note" class="note-text">备注：{{ a.note }}</div>
        <el-input v-model="noteText" size="small" placeholder="填写运维备注" @keyup.enter="submitNote(a.alarm_id)" />
        <el-button size="small" @click="submitNote(a.alarm_id)">保存备注</el-button>
      </div>
      <span v-if="noteMsg" class="note-msg">{{ noteMsg }}</span>
    </div>

    <template v-if="!demo">
      <h4>历史趋势（真实历史 API）</h4>
      <HistoryChart v-if="deviceId" :device-id="deviceId" />
    </template>
  </div>
</template>

<style scoped>
.detail { padding: 12px; }
.head { display: flex; align-items: center; gap: 8px; margin-bottom: 10px; }
.values { margin-bottom: 12px; }
.notes h4, .detail h4 { font-size: 13px; margin: 12px 0 6px; }
.note-item { border: 1px solid #ebeef5; border-radius: 6px; padding: 8px; margin-bottom: 8px; font-size: 12px; }
.note-text { color: #909399; margin: 4px 0; }
.note-msg { font-size: 12px; color: #18a058; }
</style>
