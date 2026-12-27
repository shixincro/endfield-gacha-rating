'use strict';

// State rows are numbers of real sixes, columns are either the ending
// main-pool water or the permanent draw cost. Gifts only advance the UP quota.
const {H, batch, sum, vec, waterAt, accumulate, EPS} = require('./four_kernel');
const {ModelLimit} = require('./special_dp');

const row = (a, k) => a[k] ??= vec(80);
const add = (rows, k, i, m, n) => {
  let a = rows[k];
  if (!a || a.length < n) {
    const b = vec(n);
    if (a) b.set(a);
    a = rows[k] = b;
  }
  a[i] += m;
};
const batchGold = vec(11);
for (const b of batch) batchGold[b.u + b.j] += b.p;

// A fixed number of additional main draws. If the preceding UP came from
// a rush, the first main UP is still due at 120 unless obtained naturally.
// Rush batches are independent of the water and never clear that deadline.
function fixedBlock(incoming, draws, batches, due, spend) {
  if (!Number.isInteger(draws) || draws < 0 || draws > 10000)
    throw new ModelLimit('固定抽数超出本地计算范围');
  let live = [incoming];
  for (let t = 1; t <= draws; t++) {
    const next = [];
    let work = 0;
    live.forEach((v, i) => {
      const m = sum(v);
      if (m < EPS) return;
      work += 80;
      const k = i >> 1, won = i & 1;
      if (t === due && !won) {
        row(next, 2 * k + 3)[0] += m;
        return;
      }
      const b = row(next, i);
      let hit = v[79];
      for (let w = 0; w < 79; w++) {
        const g = v[w] * H[w];
        b[w + 1] += v[w] - g;
        hit += g;
      }
      if (due > t && !won) {
        row(next, i + 2)[0] += .5 * hit;
        row(next, i + 3)[0] += .5 * hit;
      } else row(next, i + 2)[0] += hit;
    });
    live = next;
    spend(work);
  }
  let out = [];
  live.forEach((a,i) => accumulate(row(out,i >> 1),a));
  for (let r = 0; r < batches; r++) {
    const next = [];
    out.forEach((v,k) => {
      const p = sum(v);
      batchGold.forEach((q,j) => {
        if (q * p > EPS) accumulate(row(next,k+j),v,q);
      });
    });
    out = next;
  }
  return out;
}

// Group equal incoming costs before advancing the main-pool clock. Exits
// through a rush, a cap, or a token carry a joint (gold count, water) law.
function transitions(inputs, p, ctx, resetAfter) {
  const exits = new Map(), retained = new Map(), starts = new Map();
  const goal = p.goal, rush = p.rush || [], tail = p.tail ?? 0;
  const horizon = p.fixed ?? p.cap ?? Math.max(120,(goal-1)*240);
  if (!Number.isSafeInteger(goal) || goal < 1 || horizon < 1 || horizon + tail > 12000)
    throw new ModelLimit('六星参照超出本地计算范围');
  ctx.sixBlocks ??= new Map();
  for (const {water,shift,bonus,mask,free} of inputs) {
    const key = [shift,mask,free].join('/');
    if (!starts.has(key)) starts.set(key,{shift,mask,free,rows:[]});
    accumulate(row(starts.get(key).rows,bonus),water);
  }
  for (const {shift,mask,free,rows} of starts.values()) {
    // The outgoing water rows are a sub-probability. Discard only
    // negligible whole branches; the final law must still pass checked().
    const startMass=rows.reduce((n,v)=>n+sum(v),0);
    if (startMass<1e-15) continue;
    const won = mask + (p.link ?? 0);
    const costAt = t => shift + Math.max(0,t-free);
    const limit = costAt(horizon+tail)+1;
    const freeAt = t => p.nextFree ?? (t>=60 ? 20 : 10);
    function keep(k,t,a,branch,scale=1) {
      const cost=costAt(t), f=freeAt(t);
      const key=[branch,f,cost,k].join('/');
      if (!retained.has(key)) retained.set(key,{mask:branch,shift:cost,free:f,bonus:k,water:vec(80)});
      accumulate(retained.get(key).water,a,scale);
    }
    if (p.fixed != null) {
      const batches = rush.filter(t=>t<=p.fixed).length;
      rows.forEach((a,n)=>{
        const v = fixedBlock(a,p.fixed,batches,0,ctx.spend);
        v.forEach((b,k)=>keep(n+k,p.fixed,b,mask));
      });
      continue;
    }
    function exit(f,batches) {
      const code = [won,f,batches].join('/');
      if (exits.has(code)) return exits.get(code);
      const obj={mask:won,free:f,delta:[]};
      if (tail) {
        const key=[tail,batches,f].join('/');
        if (!ctx.sixBlocks.has(key)) {
          const law=fixedBlock(waterAt(0),tail,batches,0,ctx.spend);
          const block=[];
          law.forEach((water,bonus)=>{
            const prob=sum(water);
            if (prob>EPS) block.push({shift:0,mask:0,free:f,bonus,water,prob});
          });
          ctx.sixBlocks.set(key,block);
        }
        const block=ctx.sixBlocks.get(key);
        if (resetAfter) obj.final=block;
        else {obj.nextInputs=block;obj.nextKey=key;}
      }
      exits.set(code,obj);
      return obj;
    }
    // A main hit always starts its fixed tail from water 0. Factor that
    // tail once for each distinct combination of vouchers and rush nodes.
    function finish(k,t,prob) {
      if (prob<EPS) return;
      const end=t+tail, batches=tail ? rush.filter(pos=>pos>=t && pos<=end).length : 0;
      const x=exit(freeAt(end),batches);
      if (!x.final) add(x.delta,k,costAt(end),prob,limit);
      else for(const b of x.final) add(x.delta,k+b.bonus,costAt(end),prob*b.prob,limit);
    }
    const fixedExits=new Map();
    function finishFixed(k,t,a,scale=1,seen=1) {
      if (!tail) return keep(k,t,a,won,scale);
      const key=[t,k,seen].join('/');
      if (!fixedExits.has(key)) fixedExits.set(key,{k,t,seen,water:vec(80)});
      accumulate(fixedExits.get(key).water,a,scale);
    }
    const key=(k,u,h)=>2*(k*goal+u)+h;
    let live=[],spare=[];
    rows.forEach((v,n)=>{live[key(n,0,0)]=v;});
    for(let t=1;t<=horizon && live.length;t++){
      let next=spare,work=0;
      live.forEach((a,i)=>{
        const m=sum(a);
        if (m<EPS) return;
        work+=80;
        const k=Math.floor(i/(2*goal)),u=((i>>1)%goal)+Number(t%240===0),seen=i&1;
        if (t===120 && !seen) {
          if (u+1>=goal) finish(k+1,t,m);
          else row(next,key(k+1,u+1,1))[0]+=m;
          return;
        }
        const b = u>=goal ? vec(80) : row(next,key(k,u,seen));
        let g=a[79];
        for(let w=0;w<79;w++){
          const hit=a[w]*H[w];
          g+=hit;b[w+1]+=a[w]-hit;
        }
        if (u>=goal) {
          finishFixed(k,t,b);
          finish(k+1,t,g);
          return;
        }
        if (!g) return;
        row(next,key(k+1,u,seen))[0]+=.5*g;
        if (u+1>=goal) finish(k+1,t,.5*g);
        else row(next,key(k+1,u+1,1))[0]+=.5*g;
      });
      ctx.spend(work);
      // rows are local copies here. Recycling the previous buffer avoids
      // allocating an 80-element vector for every path on every draw.
      for(const v of live) if(v)v.fill(0);
      spare=live;
      if (rush.includes(t)) {
        const after=[];
        next.forEach((a,i)=>{
          const m=sum(a),k=Math.floor(i/(2*goal)),u=(i>>1)%goal,h=i&1;
          for(const r of batch){
            if (m*r.p<EPS) continue;
            if (u+r.u>=goal) finishFixed(k+r.u+r.j,t,a,r.p,h);
            else accumulate(row(after,key(k+r.u+r.j,u+r.u,h)),a,r.p);
          }
          ctx.spend(80*batch.length);
        });
        next=after;
      }
      live=next;
    }
    for(const {k,t,water,seen} of fixedExits.values()){
      // Rush UPs never clear a pending main-pool guarantee.
      const due=!seen && t<120 && t+tail>=120 ? 120-t : 0;
      const draws=rush.filter(pos=>pos>t && pos<=t+tail).length;
      fixedBlock(water,tail,draws,due,ctx.spend).forEach((v,n)=>keep(k+n,t+tail,v,won));
    }
    if (p.cap!=null){
      if (goal!==1 || tail) throw new ModelLimit('同上限只适用于首份 UP');
      live.forEach((a,i)=>keep(i>>1,horizon,a,mask));
    }
  }
  return {exits:[...exits.values()],retained:[...retained.values()].filter(a=>sum(a.water)>1e-16)};
}

// Count successes in a fixed budget. The first beginner six has its own
// 40-draw deadline. All other gaps use the ordinary 80-draw clock.
function fixedCounts(total,beginner,spend) {
  if (!Number.isSafeInteger(total) || total<0 || total>(beginner?40:10000))
    throw new ModelLimit('常驻或新手抽数超出范围');
  let cur = [waterAt(0)];
  for (let i=1;i<=total;i++) {
    const next=[];
    let work=0;
    cur.forEach((v,k)=>{
      if(sum(v)<EPS) return;
      work+=80;
      const b=row(next,k);
      let hit=v[79];
      for(let w=0;w<79;w++){
        const h=v[w]*(beginner&&i===40&&!k?1:H[w]);
        hit+=h;b[w+1]+=v[w]-h;
      }
      row(next,k+1)[0]+=hit;
    });
    cur=next;
    spend(work);
  }
  return Float64Array.from(cur,v=>v?sum(v):0);
}

function appendCounts(law,counts,spend) {
  const out=[];
  let work=0;
  law.forEach((a,k)=>{
    counts.forEach((p,n)=>{
      if(p<EPS)return;
      let b=out[k+n];
      if(!b||b.length<a.length){
        const larger=vec(a.length);
        if(b)larger.set(b);
        b=out[k+n]=larger;
      }
      accumulate(b,a,p);
      work+=a.length;
    });
    spend(work);work=0;
  });
  return out;
}

function planForSix(data,scope) {
  const d=scope==='reprint'?null:data.debut;
  const r=scope==='debut'?null:data.reprint;
  function slot(p){
    return {goal:p.copies||1, rush:p.rush, fixed:p.copies?null:p.total,
      tail:p.copies?p.total-p.lastUp:0};
  }
  const reprint=(r?.items||[]).map(slot);
  const debut=(d?.items||[]).map(p=>{
    const q={...slot(p),free:p.free,opening:p.reset?p.opening:null};
    if(!p.copies&&r){
      const at=r.items.findIndex(z=>z.up===p.up&&z.start>p.start&&z.copies);
      if(at>=0){q.cross=at;q.cap=p.total;q.fixed=null;}
    }
    return q;
  });
  return {debut,reprint,opening:r?.opening??0};
}
module.exports={transitions,fixedCounts,appendCounts,planForSix,fixedBlock};
