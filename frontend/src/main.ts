import { createApp } from 'vue'
import { createRouter, createWebHashHistory } from 'vue-router'
import App from './App.vue'
import ResearchView from './views/ResearchView.vue'
import ComparisonView from './views/ComparisonView.vue'
import KnowledgeView from './views/KnowledgeView.vue'
import './style.css'

const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    { path: '/', name: 'research', component: ResearchView, meta: { title: '研究工作台' } },
    { path: '/comparison', name: 'comparison', component: ComparisonView, meta: { title: '对比与证据' } },
    { path: '/knowledge', name: 'knowledge', component: KnowledgeView, meta: { title: '知识管理' } },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior: () => ({ top: 0 }),
})

createApp(App).use(router).mount('#app')
