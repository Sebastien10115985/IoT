import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { createRouter, createWebHashHistory } from 'vue-router'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'

import App from './App.vue'
import DashboardView from './views/DashboardView.vue'
import FlatView from './views/FlatView.vue'
import AlarmCenterView from './views/AlarmCenterView.vue'

const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    { path: '/', redirect: '/dashboard' },
    { path: '/dashboard', component: DashboardView, meta: { title: '3D 视图' } },
    { path: '/flat', component: FlatView, meta: { title: '2D 视图（无 WebGL 降级）' } },
    { path: '/alarms', component: AlarmCenterView, meta: { title: '告警中心' } }
  ]
})

createApp(App).use(createPinia()).use(router).use(ElementPlus).mount('#app')
