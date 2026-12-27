import {RecordStore} from './storage.js';
const newId=()=>crypto.randomUUID().replaceAll('-','');
const clone=value=>structuredClone(value);

export class BrowserRatingAPI {
  constructor({onProgress=()=>{}}={}){
    this.store=new RecordStore();this.jobs=new Map();this.pending=new Map();this.urls=new Map();this.sequence=0;
    this.scoreQueues=new Map();this.scoreChains=new Map();
    this.onProgress=onProgress;
    this.worker=new Worker(new URL('./worker.js',import.meta.url),{type:'module'});
    this.worker.onmessage=({data})=>{
      const task=this.pending.get(data.id);if(!task)return;
      if(data.type==='progress'){this.onProgress(data.message);task.onProgress?.(data.message);return;}
      this.pending.delete(data.id);
      this.onProgress('');
      if(data.type==='error'){const error=new Error(data.error);error.code=data.code;task.reject(error);}
      else task.resolve(data.value);
    };
    this.worker.onerror=event=>{
      const error=new Error('浏览器计算环境未能运行，请重新加载页面。'+(event.message||''));
      this.fatalError=error;
      for(const task of this.pending.values())task.reject(error);this.pending.clear();this.onProgress(error.message);
    };
    window.addEventListener('pagehide',event=>{
      // A back/forward-cache page will resume with its existing image DOM.
      if(event.persisted)return;
      if(this.imageReview)this.clearImageReview(this.imageReview.id);
      for(const url of this.urls.values())URL.revokeObjectURL(url);this.urls.clear();
    });
  }
  call(op,data,onProgress){
    if(this.fatalError)return Promise.reject(this.fatalError);
    const id=++this.sequence;
    return new Promise((resolve,reject)=>{this.pending.set(id,{resolve,reject,onProgress});this.worker.postMessage({id,op,data});});
  }
  evidenceURL(path){return this.urls.get(path)||null;}
  async hydrate(session){
    for(const {path,blob} of await this.store.evidence(session))if(!this.urls.has(path))this.urls.set(path,URL.createObjectURL(blob));
    return session;
  }
  async original(id){const record=await this.store.get(id);if(!record)throw new Error('记录已删除或不存在，请重新导入。');return record;}
  async score(data){
    const id=data?.session?.id;
    // Capture the submitted draft before waiting. All local writes for this
    // record run in order; another tab still has an independent writer chain.
    const previous=this.scoreQueues.get(id)||Promise.resolve();
    const task=previous.catch(()=>{}).then(async()=>{
      const original=await this.original(id),candidate=data.session;
      const baseline=candidate.browserStorageVersion,chain=this.scoreChains.get(id);
      if(baseline!=null&&baseline!==original.browserStorageVersion){
        const localAdvance=chain&&chain.head===original.browserStorageVersion&&chain.ancestors.has(baseline);
        if(!localAdvance)throw new Error('记录已在其他页面修改或删除，请重新打开后再修改。');
        // An older local calculation must not overwrite a later draft. Equal
        // revisions can only be retried when their editable facts are equal.
        const facts=s=>JSON.stringify([s.ledger,s.reviewed,s.scoringScenario]);
        if(candidate.revision===original.revision&&facts(candidate)===facts(original))return this.hydrate(original);
        if(!(candidate.revision>original.revision))throw new Error('旧版本计算已丢弃，请使用最新记录。');
      }
      data.original=original;
      const value=await this.call('score',data);
      await this.store.save(value,{original});
      const ancestors=chain&&chain.head===original.browserStorageVersion?chain.ancestors:new Set();
      if(original.browserStorageVersion!=null)ancestors.add(original.browserStorageVersion);
      this.scoreChains.set(id,{head:value.browserStorageVersion,ancestors});
      return this.hydrate(value);
    });
    this.scoreQueues.set(id,task);
    try{return await task;}finally{if(this.scoreQueues.get(id)===task)this.scoreQueues.delete(id);}
  }
  async confirmed(text){
    const bare=text.replace(/^\uFEFF+/,''),digests=new Set();
    for(const source of [text,bare,'\uFEFF'+bare]){
      const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(source));
      digests.add(Array.from(new Uint8Array(bytes),v=>v.toString(16).padStart(2,'0')).join(''));
    }
    const values=new Set();
    for(const session of await this.store.sessions())for(const document of session.documents||[]){
      if(digests.has(document.source_sha256))for(const value of document.userConfirmations?.fullPoolHistories||[])if(typeof value==='string')values.add(value);
    }
    return [...values];
  }
  clearImageReview(id){
    if(this.imageReview?.id!==id)return;
    clearTimeout(this.imageReview.timer);
    this.imageReview=null;
    const job=this.jobs.get(id);
    delete job.preview;
    job.status='cancelled';
  }
  async finishImages(job,group,accepted){
    if(!accepted){job.status='cancelled';return {status:job.status};}
    job.status='running';
    try{
      const session=group.session||await this.call('from_documents',{...group.input,accepted:true});
      await this.store.save(session,{files:group.files});
      await this.hydrate(session);
      Object.assign(job,{status:'done',session,sessions:[session],succeeded:1,message:'已保存 1 条记录。'});
      return {status:'done',session};
    }catch(error){
      job.status='error';job.message=error.message;throw error;
    }
  }
  async importImages(data){
    if(!Array.isArray(data?.files)||!data.files.length||data.files.length>5)throw new Error('请选择限定池截图，每个窗口只放一张图。');
    const slots=data.files.map(f=>f?.slot);
    if(slots.length===1&&slots[0]==null)slots[0]='debut';
    if(slots[0]!=='debut'||new Set(slots).size!==slots.length||
       slots.some(s=>!['debut','reprint','celebration','standard','beginner'].includes(s)))
      throw new Error('请先选择限定池截图，每个窗口只放一张图。');
    if(this.imageReview)throw new Error('请先确认或取消上一组截图。');
    if([...this.jobs.values()].some(job=>job.status==='running'))throw new Error('已有识图任务正在运行，请等待完成。');
    const finished=[...this.jobs.values()].filter(row=>row.status!=='running');
    finished.slice(0,-2).forEach(row=>this.jobs.delete(row.id));
    const file=data.files[0],id=newId();
    const job={id,status:'running',message:'正在准备本地识图…',completed:0,total:slots.length,items:[],sessions:[],succeeded:0,failed:0};
    this.jobs.set(id,job);
    // Complete outside the API call so existing progress UI remains responsive.
    (async()=>{
      const item={index:0,name:file?.name},recordId=newId();
      try{
        const input={id:recordId,slots,documents:[]},files=[];
        for(const [index,source] of data.files.entries()){
          item.index=index;item.name=source?.name;
          if(typeof source?.data!=='string')throw new Error('无法读取图片，请检查文件后重试。');
          if(source.data.length>36*1024*1024)throw new Error('单张截图不能超过25 MB。');
          const bytes=Uint8Array.from(atob(source.data),char=>char.charCodeAt(0));
          if(bytes.length>25*1024*1024)throw new Error('单张截图不能超过25 MB。');
          const value=await this.call('recognize',{name:source.name,bytes,id:recordId,slot:slots[index]},
            message=>{job.message='（'+(index+1)+'/'+slots.length+'）'+message;});
          input.documents.push(value.document);files.push(...value.files);job.completed=index+1;
        }
        delete item.name;
        const value=await this.call('from_documents',input);
        if(value.preview){
          const ttl=10*60*1000;
          this.imageReview={id,input,files,expires:Date.now()+ttl,timer:setTimeout(()=>this.clearImageReview(id),ttl)};
          job.status='review';job.preview=value.preview;return;
        }
        await this.finishImages(job,{session:value,files},true);
        Object.assign(item,{status:'done',sessionId:recordId});
      }catch(error){
        job.failed=1;job.status='error';job.message='未能识别这张截图。';
        Object.assign(item,{status:'error',error:error.message});
        if(error.code)item.code=error.code;
      }
      job.items.push(item);
    })();
    return {id};
  }
  async api(path,body){
    if(path==='/api/config'){
      const config=await this.call('init');await this.store.ready;
      this.onProgress('');return config;
    }
    if(path==='/api/sessions')return (await this.store.sessions()).map(s=>({id:s.id,updatedAt:s.updatedAt,reviewed:s.reviewed||false,
      name:(s.documents||[]).map(d=>d.file||'记录').join('、')})).sort((a,b)=>b.updatedAt-a.updatedAt);
    if(path==='/api/sessions/delete'){
      const result=await this.store.remove(body?.ids);
      for(const id of [...result.deleted,...result.missing])this.scoreChains.delete(id);
      const removedEvidence=new Set(result.deletedEvidence);
      for(const [path,url] of this.urls)if(removedEvidence.has(path)){URL.revokeObjectURL(url);this.urls.delete(path);}
      return result;
    }
    if(path.startsWith('/api/sessions/'))return this.hydrate(await this.original(path.slice('/api/sessions/'.length)));
    if(path.startsWith('/api/jobs/')){const job=this.jobs.get(path.slice('/api/jobs/'.length));if(!job)throw new Error('识图任务不存在。');return clone(job);}
    if(path==='/api/import')return this.importImages(body);
    if(path==='/api/import/confirm'){
      const group=this.imageReview,job=this.jobs.get(body?.id);
      if(!group||group.id!==body?.id||job?.status!=='review')throw new Error('截图预览已失效，请重新导入。');
      this.clearImageReview(group.id);
      if(group.expires<=Date.now())throw new Error('截图预览已失效，请重新导入。');
      return this.finishImages(job,group,body.accepted===true);
    }
    if(path==='/api/records/import'){
      const data={...clone(body),confirmedCompletePools:await this.confirmed(body?.text||'')};
      const session=await this.call('import_record',data);await this.store.save(session);return session;
    }
    if(path==='/api/restore'){
      const session=await this.call('restore',body);await this.store.save(session);return this.hydrate(session);
    }
    const op={'/api/score':'score','/api/validate':'validate','/api/hypothesis/plan':'hypothesis_plan','/api/hypothesis/preview':'hypothesis_preview'}[path];
    if(op){
      const data=clone(body);
      if(op==='score')return this.score(data);
      const original=await this.original(data?.session?.id);data.original=original;
      const value=await this.call(op,data);
      return value;
    }
    throw new Error('不支持的浏览器操作：'+path);
  }
}
