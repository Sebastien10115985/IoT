<script setup lang="ts">
import { computed, ref } from 'vue'
import { storeToRefs } from 'pinia'
import { useAlarmStore } from '../stores/alarms'
import type { AlarmRecord } from '../api/http'

defineProps<{ demo?: boolean }>()
const emit = defineEmits<{ select: [deviceId: string] }>()
const store = useAlarmStore()
const { active } = storeToRefs(store)
const busy = ref('')
const error = ref('')

const levelType = (level: string): 'info' | 'warning' | 'danger' =>
  level === 'critical' ? 'danger' : level === 'warning' ? 'warning' : 'info'

const stateLabel = (state: string): string => ({
  active: '未确认', acked: '已确认', silenced: '已静默', cleared: '已恢复'
}[state] ?? state)

const timeText = (ts: number): string => ts ? new Date(ts).toLocaleTimeString() : '--'

const visible = computed(() => active.value.slice(0, 30))

async function run(action: 'ack' | 'silence', id: string) {
  busy.value = id
  error.value = ''
  try {
    if (action === 'ack') await store.ack(id)
    else await store.silence(id)
  } catch (e) {
    error.value = String(e)
  } finally {
    busy.value = ''
  }
}

function pick(alarm: AlarmRecord) {
  emit('select', alarm.device_id)
}
</script>

<template>
  <div class="alarm-list">
    <div class="title">实时告警 <el-tag size="small" type="danger">{{ active.length }}</el-tag></div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon />
    <el-empty v-if="!visible.length" description="当前无活动告警" :image-size="60" />
    <div v-for="alarm in visible" :key="alarm.alarm_id" class="alarm-item" @click="pick(alarm)">
      <div class="row">
        <el-tag :type="levelType(alarm.level)" size="small">{{ alarm.level }}</el-tag>
        <span class="device">{{ alarm.device_id }}</span>
        <span class="state">{{ stateLabel(alarm.state) }}</span>
      </div>
      <div class="message">{{ alarm.message }}</div>
      <div class="row foot">
        <span class="time">{{ timeText(alarm.raised_at) }}</span>
        <template v-if="!demo">
          <el-button v-if="alarm.state === 'active'" size="small" :loading="busy === alarm.alarm_id"
                     @click.stop="run('ack', alarm.alarm_id)">确认</el-button>
          <el-button v-if="alarm.state !== 'cleared'" size="small" text
                     @click.stop="run('silence', alarm.alarm_id)">静默</el-button>
        </template>
      </div>
    </div>
  </div>
</template>

<style scoped>
.alarm-list { padding: 12px; }
.title { font-weight: 600; margin-bottom: 10px; display: flex; align-items: center; gap: 8px; }
.alarm-item { border: 1px solid #ebeef5; border-radius: 6px; padding: 8px 10px; margin-bottom: 8px; cursor: pointer; }
.alarm-item:hover { border-color: #d03050; }
.row { display: flex; align-items: center; gap: 8px; }
.device { font-family: monospace; font-size: 13px; flex: 1; }
.state { font-size: 12px; color: #909399; }
.message { font-size: 12px; color: #606266; margin: 4px 0; }
.foot { justify-content: flex-end; }
.time { font-size: 11px; color: #909399; margin-right: auto; }
</style>
