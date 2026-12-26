<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'
import { RouterLink, RouterView } from 'vue-router'
import { useTelemetryStore } from './stores/telemetry'
import { TelemetrySocket } from './api/ws'

const store = useTelemetryStore()
const socket = new TelemetrySocket(
  (msg) => store.applyMessage(msg),
  (connected) => store.setConnected(connected)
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
      </nav>
      <el-tag :type="store.connected ? 'success' : 'danger'" size="small">
        {{ store.connected ? '实时通道已连接' : '实时通道断开' }}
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
</style>
