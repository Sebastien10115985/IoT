<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { storeToRefs } from 'pinia'
import { useAlarmStore } from '../stores/alarms'
import MetricCards from '../components/MetricCards.vue'
import type { AlarmRecord } from '../api/http'

const store = useAlarmStore()
const { list, error } = storeToRefs(store)
const stateFilter = ref('')
const levelFilter = ref('')
const noteText = ref('')
const busy = ref('')

const filtered = computed(() => list.value.filter((a) =>
  (!stateFilter.value || a.state === stateFilter.value) &&
  (!levelFilter.value || a.level === levelFilter.value)
))

const levelType = (level: string): 'info' | 'warning' | 'danger' =>
  level === 'critical' ? 'danger' : level === 'warning' ? 'warning' : 'info'

const stateLabel = (state: string): string => ({
  active: '未确认', acked: '已确认', silenced: '已静默', cleared: '已恢复'
}[state] ?? state)

function timeText(ts: number | null): string {
  return ts ? new Date(ts).toLocaleString() : '--'
}

async function run(action: 'ack' | 'silence' | 'note', alarm: AlarmRecord) {
  busy.value = alarm.alarm_id
  try {
    if (action === 'ack') await store.ack(alarm.alarm_id)
    else if (action === 'silence') await store.silence(alarm.alarm_id)
    else if (noteText.value.trim()) await store.note(alarm.alarm_id, noteText.value.trim())
  } finally {
    busy.value = ''
  }
}

onMounted(() => void store.loadHistory())
</script>

<template>
  <div class="center">
    <MetricCards />
    <el-card shadow="never">
      <template #header>
        <div class="head">
          <strong>告警中心</strong>
          <el-select v-model="stateFilter" size="small" clearable placeholder="状态" style="width: 120px">
            <el-option label="未确认" value="active" />
            <el-option label="已确认" value="acked" />
            <el-option label="已静默" value="silenced" />
            <el-option label="已恢复" value="cleared" />
          </el-select>
          <el-select v-model="levelFilter" size="small" clearable placeholder="级别" style="width: 120px">
            <el-option label="提示" value="info" />
            <el-option label="一般" value="warning" />
            <el-option label="严重/危急" value="critical" />
          </el-select>
          <el-button size="small" @click="store.loadHistory()">加载历史</el-button>
        </div>
      </template>
      <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon />
      <el-table :data="filtered" size="small" stripe>
        <el-table-column prop="device_id" label="设备" width="160" />
        <el-table-column prop="key" label="测点" width="120" />
        <el-table-column label="级别" width="90">
          <template #default="{ row }"><el-tag :type="levelType(row.level)" size="small">{{ row.level }}</el-tag></template>
        </el-table-column>
        <el-table-column label="状态" width="90">
          <template #default="{ row }">{{ stateLabel(row.state) }}</template>
        </el-table-column>
        <el-table-column prop="message" label="描述" min-width="220" />
        <el-table-column label="发生时间" width="160">
          <template #default="{ row }">{{ timeText(row.raised_at) }}</template>
        </el-table-column>
        <el-table-column label="恢复时间" width="160">
          <template #default="{ row }">{{ timeText(row.cleared_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="280">
          <template #default="{ row }">
            <template v-if="row.state !== 'cleared'">
              <el-button v-if="row.state === 'active'" size="small" :loading="busy === row.alarm_id"
                         @click="run('ack', row)">确认</el-button>
              <el-button size="small" @click="run('silence', row)">静默</el-button>
              <el-input v-model="noteText" size="small" placeholder="备注" style="width: 100px" />
              <el-button size="small" @click="run('note', row)">备注</el-button>
            </template>
            <span v-else>{{ row.note || '—' }}</span>
          </template>
        </el-table-column>
      </el-table>
      <el-empty v-if="!filtered.length" description="暂无告警记录" />
    </el-card>
  </div>
</template>

<style scoped>
.center { padding: 12px; }
.head { display: flex; gap: 12px; align-items: center; }
</style>
