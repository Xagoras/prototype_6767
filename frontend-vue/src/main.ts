import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import 'element-plus/dist/index.css'
import App from './App.vue'
import router from './router'
import { permissionDirective } from './directives/permission'
import './style.css'

const sendHeartbeat = () => { fetch('/api/heartbeat').catch(() => undefined) }
sendHeartbeat()
window.setInterval(sendHeartbeat, 3000)

const app = createApp(App)
app.use(createPinia())
app.use(router)
// 界面统一中文：表格空状态、确认框按钮等使用 Element Plus 中文语言包
app.use(ElementPlus, { locale: zhCn })
app.directive('permission', permissionDirective)
app.mount('#app')
