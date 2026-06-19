const api = require('../../utils/api')
Page({
  data:{attemptId:'',result:null,loading:false},
  onLoad(options){if(!api.checkLogin())return;this.setData({attemptId:options.attemptId||''});this.loadResult()},
  async loadResult(){if(!this.data.attemptId)return;this.setData({loading:true});try{const res=await api.get(`/worker/attempts/${this.data.attemptId}/result`);this.setData({result:res.data})}catch(e){wx.showToast({title:'成绩暂不可查看',icon:'none'})}finally{this.setData({loading:false})}},
  backHome(){wx.switchTab({url:'/pages/home/home'})},
})
