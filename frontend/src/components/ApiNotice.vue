<script setup lang="ts">
import { TriangleAlert } from '@lucide/vue'
import { ApiError } from '../api/client'

defineProps<{ error: unknown }>()
</script>

<template>
  <div v-if="error" class="notice danger" role="alert">
    <TriangleAlert :size="18" />
    <div>
      <strong>{{ error instanceof Error ? error.message : '操作失败，请重试。' }}</strong>
      <p v-if="error instanceof ApiError && (error.code || error.requestId)" class="diagnostic">
        {{ [error.code, error.requestId].filter(Boolean).join(' · ') }}
      </p>
      <ul v-if="error instanceof ApiError && error.details.length">
        <li v-for="(detail, index) in error.details" :key="index">{{ JSON.stringify(detail) }}</li>
      </ul>
    </div>
  </div>
</template>
