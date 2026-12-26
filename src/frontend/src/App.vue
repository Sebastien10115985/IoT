<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'
import { RouterLink, RouterView } from 'vue-router'
import { storeToRefs } from 'pinia'
import { useTelemetryStore } from './stores/telemetry'
import { useAlarmStore } from './stores/alarms'
import { TelemetrySocket } from './api/ws'

const telemetry = useTelemetryStore()
const alarms = useAlarmStore()
const { connected } = storeToRefs(telemetry)
const { active } = storeToRefs(alarms)

const socket = new TelemetrySocket(
  (msg) => {
    telemetry.applyMessage(msg)
    alarms.applyMessage(msg)
  },
  (state) => telemetry.setConnected(state)
)

onMounted(() => socket.connect())
onUnmounted(() => socket.close())
</script>

<template>
  <el-container class="layout">
    <el-header class="header">
      <span class="brand">微模块物联网监控</span>
      <nav class="nav">
        <RouterLink to="/dashboard">3D 视图</RouterLink>
        <RouterLink to="/flat">2D 视图</RouterLink>
        <RouterLink to="/alarms">告警中心</RouterLink>
      </nav>
      <el-badge v-if="active.length" :value="active.length" class="badge">
        <el-tag type="danger" size="small">活动告警</el-tag>
      </el-badge>
      <el-tag :type="connected ? 'success' : 'danger'" size="small">
        {{ connected ? '实时通道已连接' : '实时通道断开' }}
      </el-tag>
    </el-header>
    <el-main class="main">
      <RouterView />
    </el-main>
  </el-container>
</template>

<style scoped>
.layout { height: 100vh; }
.header { display: flex; align-items: center; gap: 24px; border-bottom: 1px solid #e4e7ed; }
.brand { font-weight: 600; }
.nav { display: flex; gap: 16px; flex: 1; }
.nav a { color: #606266; text-decoration: none; }
.nav a.router-link-active { color: #175fa8; }
.main { padding: 0; }
.badge { margin-right: 8px; }
</style>
