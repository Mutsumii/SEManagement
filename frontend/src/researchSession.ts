import { computed, ref } from 'vue'
import { resetResearchSession } from './api/research'
import type { HistoryMessage, ResearchResponse } from './types/contracts'

export const researchTurns = ref<ResearchResponse[]>([])
export const latestResearch = computed(() => researchTurns.value.at(-1))
export const researchQuery = ref('')
export const researchFocus = ref('')
export const deploymentContext = ref('')
export const showConstraints = ref(false)
export const researchBusy = ref(false)
export const researchResetBusy = ref(false)
export const researchError = ref<unknown>(null)
export const researchElapsedSeconds = ref(0)
export const researchLastDurationSeconds = ref<number | null>(null)
export const latestResultRef = ref<string | null>(null)
export interface ResearchRequestToken {
  epoch: number
  requestId: number
  startedAt: number
}
let researchEpoch = 0
let activeResearchRequest = 0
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

export async function resetResearch(): Promise<void> {
  if (researchResetBusy.value) return
  researchResetBusy.value = true
  researchError.value = null
  try {
    await resetResearchSession()
    researchEpoch += 1
    activeResearchRequest += 1
    researchBusy.value = false
    researchElapsedSeconds.value = 0
    researchLastDurationSeconds.value = null
    researchTurns.value = []
    researchQuery.value = ''
    researchFocus.value = ''
    deploymentContext.value = ''
    showConstraints.value = false
    latestResultRef.value = null
  } catch (error) {
    researchError.value = error
  } finally {
    researchResetBusy.value = false
  }
}

export function startResearchRequest(): ResearchRequestToken {
  researchBusy.value = true
  researchElapsedSeconds.value = 0
  researchLastDurationSeconds.value = null
  activeResearchRequest += 1
  return {
    epoch: researchEpoch,
    requestId: activeResearchRequest,
    startedAt: Date.now(),
  }
}

export function isCurrentResearchRequest(token: ResearchRequestToken): boolean {
  return token.epoch === researchEpoch && token.requestId === activeResearchRequest
}

export function finishResearchRequest(token: ResearchRequestToken): void {
  if (token.epoch === researchEpoch && token.requestId === activeResearchRequest) {
    researchLastDurationSeconds.value =
      Math.max(0, Date.now() - token.startedAt) / 1000
    researchElapsedSeconds.value = researchLastDurationSeconds.value
    researchBusy.value = false
  }
}

export function updateResearchElapsed(token: ResearchRequestToken): void {
  if (researchBusy.value && isCurrentResearchRequest(token)) {
    researchElapsedSeconds.value =
      Math.max(0, Date.now() - token.startedAt) / 1000
  }
}

export function rememberResearchResult(result: ResearchResponse) {
  if (result.result_ref) latestResultRef.value = result.result_ref
}
