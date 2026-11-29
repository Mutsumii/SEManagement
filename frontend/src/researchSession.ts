import { computed, ref } from 'vue'
import type { HistoryMessage, ResearchResponse } from './types/contracts'

export const researchTurns = ref<ResearchResponse[]>([])
export const latestResearch = computed(() => researchTurns.value.at(-1))
export const researchQuery = ref('')
export const researchFocus = ref('')
export const deploymentContext = ref('')
export const showConstraints = ref(false)
export const researchBusy = ref(false)
export const researchError = ref<unknown>(null)
export const recommendationMode = ref(false)
const storedSessionId = sessionStorage.getItem('g02-recommendation-session')
export const recommendationSessionId = ref(
  storedSessionId || `session-${crypto.randomUUID()}`,
)
if (!storedSessionId) {
  sessionStorage.setItem('g02-recommendation-session', recommendationSessionId.value)
}

export function recentConversation(): HistoryMessage[] {
  return researchTurns.value
    .filter((turn) => turn.status !== 'failed')
    .slice(-10)
    .flatMap((turn): HistoryMessage[] => {
      const report = [
        turn.summary,
        ...turn.sections.map((section) => `${section.title}\n${section.content}`),
        ...turn.missing_information.map((item) => `信息缺口：${item.field} · ${item.reason}`),
        ...turn.warnings.map((warning) => `警告：${warning}`),
      ].filter((part) => part.trim()).join('\n\n')
      const user: HistoryMessage = { role: 'user', content: turn.query.slice(0, 10_000) }
      return report ? [user, { role: 'assistant', content: report.slice(0, 10_000) }] : [user]
    })
}

export function resetResearch() {
  researchTurns.value = []
  researchQuery.value = ''
  researchFocus.value = ''
  deploymentContext.value = ''
  showConstraints.value = false
  recommendationMode.value = false
  researchError.value = null
}
