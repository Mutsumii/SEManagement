<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink, RouterView, useRoute } from 'vue-router'
import { ChevronRight, CircleHelp, Cpu, Database, FlaskConical, GitCompareArrows, PanelTop, Plus, Radar } from '@lucide/vue'
import { isMock } from './api/client'
import { getHealth } from './api/knowledge'
import EvidenceDrawer from './components/EvidenceDrawer.vue'
import { researchResetBusy, resetResearch } from './researchSession'

const route = useRoute()
const nav = [
  { name: 'research', label: '研究工作台', icon: PanelTop },
  { name: 'comparison', label: '对比与证据', icon: GitCompareArrows },
  { name: 'knowledge', label: '知识管理', icon: Database },
]

const service = ref<'loading' | 'online' | 'offline' | 'model' | 'database'>(isMock ? 'online' : 'loading')
const serviceLabel = computed(() => isMock ? 'Mock 演示模式' : {
  loading: '检查服务中',
  online: '研究服务在线',
  offline: '后端未连接',
  model: '模型未配置',
  database: '知识库不可用',
}[service.value])

async function checkService() {
  if (isMock) return
  service.value = 'loading'
  try {
    const health = await getHealth()
    service.value = health.database !== 'ok' ? 'database' : health.llm_configured ? 'online' : 'model'
  } catch {
    service.value = 'offline'
  }
}

function focusMain() {
  document.getElementById('main-content')?.focus()
}

onMounted(checkService)
</script>

<template>
  <a class="skip-link" href="#main-content" @click.prevent="focusMain">跳到主要内容</a>
  <div class="app-shell">
    <aside class="sidebar">
      <RouterLink class="brand" :to="{ name: 'research' }">
        <span class="brand-icon"><Cpu :size="22" :stroke-width="1.7" /></span>
        <span><strong>算力图谱</strong><small>COMPUTE ATLAS</small></span>
      </RouterLink>

      <RouterLink
        class="button new-task" :aria-disabled="researchResetBusy"
        :to="{ name: 'research' }"
        @click="!researchResetBusy && resetResearch()"
      >
        <Plus :size="18" /> <span>{{ researchResetBusy ? '正在重置' : '新建研究' }}</span>
      </RouterLink>
      <nav class="side-nav" aria-label="工作区">
        <span class="nav-caption">工作区</span>
        <RouterLink v-for="item in nav" :key="item.name" :to="{ name: item.name }" class="nav-item">
          <component :is="item.icon" :size="18" :stroke-width="1.75" />
          <span>{{ item.label }}</span>
        </RouterLink>
      </nav>
      <div class="side-footer">
        <span class="project-icon"><Radar :size="19" :stroke-width="1.7" /></span>
        <div><strong>G02 研究项目</strong><small>AI 算力与大模型产业</small></div>
      </div>
    </aside>

    <div class="app-body">
      <header class="topbar">
        <div class="breadcrumbs">
          <span>研究空间</span><ChevronRight :size="14" /><strong>{{ route.meta.title }}</strong>
        </div>
        <button
          type="button" class="connection" :class="{ mock: isMock, online: service === 'online', offline: service === 'offline' }"
          :disabled="isMock || service === 'loading'"
          :title="isMock ? '此模式使用合成数据' : '点击重新检查服务状态'"
          @click="checkService"
        >
          <FlaskConical v-if="isMock" :size="14" /><span v-else class="connection-dot"></span>
          {{ serviceLabel }}
        </button>
      </header>
      <main id="main-content" class="content" tabindex="-1">
        <div v-if="isMock" class="mode-banner">
          <CircleHelp :size="16" /> 当前使用合成数据，研究结果与知识操作仅用于演示。
        </div>
        <RouterView />
      </main>
    </div>
  </div>
  <EvidenceDrawer />
</template>
