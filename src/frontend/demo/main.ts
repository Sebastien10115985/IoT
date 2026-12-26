import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import DemoApp from './App.vue'

createApp(DemoApp).use(createPinia()).use(ElementPlus).mount('#app')
