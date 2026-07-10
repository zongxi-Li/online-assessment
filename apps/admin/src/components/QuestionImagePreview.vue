<template>
  <div v-if="imageUrl" class="question-image-preview" :class="{ compact }">
    <el-image
      :src="imageUrl"
      :preview-src-list="[imageUrl]"
      fit="contain"
      lazy
      preview-teleported
    >
      <template #error>
        <div class="image-error">图片加载失败</div>
      </template>
    </el-image>
  </div>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  question: { type: Object, default: () => ({}) },
  compact: { type: Boolean, default: false },
})

const imageUrl = computed(() => {
  const q = props.question || {}
  return q.image_preview?.image_url
    || q.imagePreview?.imageUrl
    || q.imagePreview?.image_url
    || q.image_preview?.imageUrl
    || q.source_image_url
    || q.sourceImageUrl
    || q.source_context_image_url
    || q.sourceContextImageUrl
    || ''
})
</script>

<style scoped>
.question-image-preview{margin:0 0 12px}
.question-image-preview :deep(.el-image){max-width:360px;max-height:240px;padding:6px;border:1px solid #e5e7eb;border-radius:6px;background:#f5f7fa}
.question-image-preview :deep(img){max-width:360px;max-height:240px;object-fit:contain}
.question-image-preview.compact{margin-bottom:8px}
.question-image-preview.compact :deep(.el-image){max-width:160px;max-height:96px;padding:4px}
.question-image-preview.compact :deep(img){max-width:160px;max-height:96px}
.image-error{width:180px;height:80px;display:grid;place-items:center;color:#909399;font-size:13px}
</style>
