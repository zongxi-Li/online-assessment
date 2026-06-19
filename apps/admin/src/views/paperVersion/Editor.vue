<template>
  <div class="editor-page" v-loading="loading">
    <header class="editor-header">
      <div><el-button :icon="ArrowLeft" circle @click="$router.push('/paper-versions')" /><span class="paper-name">{{ paper.name }}</span><el-tag>{{ paper.status }}</el-tag></div>
      <div class="header-actions"><el-button :icon="Refresh" :disabled="!editable" @click="regenerateType">重生本题型</el-button><el-button :icon="RefreshRight" :disabled="!editable" @click="regenerateAll">整卷重生</el-button><el-button type="primary" :icon="Check" :disabled="!editable || !selected" :loading="saving" @click="save">保存</el-button></div>
    </header>
    <main class="editor-grid" v-if="selected">
      <aside class="question-list">
        <div class="panel-title">题目列表 <span>{{ paper.questions.length }} 题</span></div>
        <button v-for="(item,index) in paper.questions" :key="item.id" class="question-row" :class="{active:item.id===selected.id}" @click="selectItem(item)">
          <span class="question-index">{{index+1}}</span><span class="question-summary"><strong>{{typeLabel(item.snapshot.question_type)}}</strong><small>{{item.snapshot.stem}}</small></span><i v-if="item.manually_modified">已改</i>
        </button>
      </aside>
      <section class="question-editor">
        <div class="panel-title">题目编辑 <span>{{ selected.score }} 分</span></div>
        <el-form label-position="top" :disabled="!editable">
          <el-form-item label="题干"><el-input v-model="editor.stem" type="textarea" :rows="4" /></el-form-item>
          <el-form-item v-if="editor.options.length" label="选项">
            <div class="option-editor" v-for="(option,index) in editor.options" :key="index"><el-input v-model="option.key" class="option-key-input" /><el-input v-model="option.text" /><el-button :icon="Delete" circle text type="danger" @click="editor.options.splice(index,1)" /></div>
            <el-button :icon="Plus" @click="addOption">添加选项</el-button>
          </el-form-item>
          <el-form-item label="标准答案（JSON）"><el-input v-model="editor.answerText" type="textarea" :rows="3" /></el-form-item>
          <el-form-item label="可接受答案"><el-select v-model="editor.accepted_answers" multiple filterable allow-create default-first-option /></el-form-item>
          <el-form-item label="答案解析"><el-input v-model="editor.analysis" type="textarea" :rows="4" /></el-form-item>
          <div class="score-row"><el-form-item label="分值"><el-input-number v-model="editor.score" :min="0.5" :step="0.5" /></el-form-item><el-form-item label="顺序"><el-input-number v-model="editor.sort_order" :min="0" /></el-form-item></div>
        </el-form>
        <div class="danger-actions" v-if="editable"><el-button type="danger" plain :icon="Delete" @click="remove">从试卷删除</el-button><el-button :icon="Refresh" @click="regenerateOne">重新生成本题</el-button></div>
      </section>
      <aside class="source-panel">
        <div class="panel-title">来源与答案设置</div>
        <dl><dt>来源资料</dt><dd>{{ selected.snapshot.source_document_id || '手工题目' }}</dd><dt>资料页码</dt><dd>第 {{ selected.snapshot.source_page || '-' }} 页</dd><dt>生成方式</dt><dd>{{ selected.snapshot.source_document_id ? 'AI 生成' : '手工创建' }}</dd></dl>
        <div class="quote"><span>原文依据</span><p>{{ selected.snapshot.source_quote || '该题没有关联资料原文。' }}</p></div>
        <el-alert v-if="selected.manually_modified" title="此题有手工修改，默认重新生成时会跳过" type="warning" :closable="false" show-icon />
      </aside>
    </main>
    <el-empty v-else description="试卷暂无题目" />
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ArrowLeft, Check, Delete, Plus, Refresh, RefreshRight } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRoute } from 'vue-router'
import { deletePaperQuestion, getPaperVersion, regeneratePaper, regeneratePaperQuestion, regeneratePaperType, updatePaperQuestion } from '@/api'
const route=useRoute(),paper=reactive({name:'',status:'',questions:[]}),selected=ref(null),loading=ref(false),saving=ref(false)
const editor=reactive({stem:'',options:[],answerText:'{}',accepted_answers:[],analysis:'',score:1,sort_order:0})
const editable=computed(()=>paper.status==='DRAFT'); const labels={single_choice:'单选',multiple_choice:'多选',true_false:'判断',fill_blank:'填空',ordering:'排序',scenario_choice:'情境选择'}; const typeLabel=t=>labels[t]||t
function selectItem(item){selected.value=item;const s=item.snapshot;Object.assign(editor,{stem:s.stem||'',options:JSON.parse(JSON.stringify(s.options||[])),answerText:JSON.stringify(s.answer||{},null,2),accepted_answers:s.accepted_answers||[],analysis:s.analysis||'',score:item.score,sort_order:item.sort_order})}
async function load(preferred){loading.value=true;try{Object.assign(paper,(await getPaperVersion(route.params.id)).data);const item=paper.questions.find(x=>x.id===(preferred||selected.value?.id))||paper.questions[0];if(item)selectItem(item);else selected.value=null}finally{loading.value=false}}
function addOption(){editor.options.push({key:String.fromCharCode(65+editor.options.length),text:''})}
async function save(){let answer;try{answer=JSON.parse(editor.answerText)}catch{return ElMessage.error('标准答案必须是合法 JSON')}saving.value=true;try{await updatePaperQuestion(paper.id,selected.value.id,{stem:editor.stem,options:editor.options,answer,accepted_answers:editor.accepted_answers,analysis:editor.analysis,score:editor.score,sort_order:editor.sort_order});ElMessage.success('题目已保存');await load(selected.value.id)}finally{saving.value=false}}
async function remove(){await ElMessageBox.confirm('确定从当前草稿删除这道题吗？','删除题目',{type:'warning'});await deletePaperQuestion(paper.id,selected.value.id);ElMessage.success('已删除');await load()}
async function regenerateOne(){const overwrite=selected.value.manually_modified?await ElMessageBox.confirm('此题有手工修改，重新生成将覆盖当前内容。','覆盖确认',{type:'warning'}).then(()=>true):false;await regeneratePaperQuestion(paper.id,selected.value.id,{preserve_manual_changes:!overwrite});ElMessage.success('单题已重新生成');await load(selected.value.id)}
async function regenerateType(){await regeneratePaperType(paper.id,selected.value.snapshot.question_type,{preserve_manual_changes:true});ElMessage.success('该题型已重新生成，手工修改题已跳过');await load(selected.value.id)}
async function regenerateAll(){await ElMessageBox.confirm('整卷重新生成将跳过手工修改题，是否继续？','整卷重生',{type:'warning'});await regeneratePaper(paper.id,{preserve_manual_changes:true});ElMessage.success('整卷重新生成完成');await load(selected.value.id)}
onMounted(()=>load())
</script>

<style scoped>
.editor-page{height:calc(100vh - 100px);background:#fff}.editor-header{min-height:60px;padding:10px 16px;border-bottom:1px solid #dcdfe6;display:flex;align-items:center;justify-content:space-between;gap:12px}.editor-header>div{display:flex;align-items:center;gap:10px}.paper-name{font-size:18px;font-weight:600}.editor-grid{display:grid;grid-template-columns:260px minmax(420px,1fr) 300px;height:calc(100% - 60px)}.question-list,.question-editor,.source-panel{overflow:auto}.question-list{border-right:1px solid #dcdfe6}.source-panel{border-left:1px solid #dcdfe6;padding:0 16px}.question-editor{padding:0 24px 24px}.panel-title{height:52px;display:flex;align-items:center;justify-content:space-between;font-weight:600;border-bottom:1px solid #ebeef5}.panel-title span{font-size:13px;color:#909399}.question-row{width:100%;border:0;border-bottom:1px solid #ebeef5;background:#fff;padding:12px;display:flex;gap:10px;text-align:left;cursor:pointer}.question-row.active{background:#ecf5ff}.question-index{width:26px;height:26px;display:grid;place-items:center;border:1px solid #c0c4cc;border-radius:50%;flex:none}.question-summary{min-width:0;display:flex;flex-direction:column;gap:4px}.question-summary small{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:#606266}.question-row i{font-size:11px;color:#e6a23c;font-style:normal}.option-editor{display:flex;gap:8px;margin-bottom:8px;width:100%}.option-key-input{width:64px}.score-row{display:flex;gap:28px}.danger-actions{display:flex;justify-content:space-between;border-top:1px solid #ebeef5;padding-top:16px}.source-panel dl{display:grid;grid-template-columns:80px 1fr;gap:12px 8px;margin:18px 0}.source-panel dt{color:#909399}.source-panel dd{margin:0;word-break:break-all}.quote{border-left:3px solid #409eff;background:#f5f7fa;padding:12px;margin-bottom:16px}.quote span{font-weight:600}.quote p{line-height:1.7;margin:8px 0 0;color:#606266}.question-editor :deep(.el-select){width:100%}@media(max-width:1100px){.editor-page{height:auto}.editor-header{align-items:flex-start;flex-direction:column}.header-actions{overflow-x:auto;max-width:100%;padding-bottom:4px}.editor-grid{grid-template-columns:190px minmax(360px,1fr);height:auto}.source-panel{grid-column:1/-1;border-left:0;border-top:1px solid #dcdfe6}.question-list,.question-editor{max-height:none}.question-editor{padding:0 14px 20px}}@media(max-width:700px){.editor-grid{display:block}.question-list{max-height:220px;border-right:0}.score-row{display:block}}
</style>
