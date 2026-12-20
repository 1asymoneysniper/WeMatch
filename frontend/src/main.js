import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import router from './router'

// 设计系统 - CSS 变数
import './assets/styles/tokens.css'

const app = createApp(App)

app.use(createPinia())
app.use(router)

app.mount('#app')
