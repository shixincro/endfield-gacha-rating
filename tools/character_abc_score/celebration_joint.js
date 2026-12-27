'use strict';

const {H, sum, vec, ONE, EPS, batch, waterAt, accumulate} = require('./four_kernel');
const {checked, cachedLaw, ensure} = require('./four_dp');
const {fixedBlock} = require('./six_joint');
const {ModelLimit, mean} = require('./special_dp');
const {NAMES} = require('./special_pools');

// Spend the 120 selector and any 240 tokens only after observing natural
// drops. Among equally productive choices prefer unlocking a new character.
function allocate(owned, pulled, chooser, tokens) {
  const base = owned.map((n,i) => Math.min(6, n+pulled[i]));
  const random = sum(base) - sum(owned);
  const choices = base[0] > base[1] ? [1,0,-1] : [0,1,-1];
  let best;
  for (const j of choices) {
    if (j >= 0 && (!chooser || base[j] === 6)) continue;
    const slots = [...base], assignments = [];
    if (j >= 0) slots[j]++;
    for (let i=0; i<2; i++) {
      while (slots[i] && slots[i]<6 && assignments.length<tokens) {
        slots[i]++;
        assignments.push(i);
      }
    }
    const useful = random + Number(j>=0) + assignments.length;
    if (!best || best.useful < useful) best = {useful, random, selector: j, tokens: assignments};
  }
  return best;
}

function prepare(p, owned) {
  p.owned = owned.map(n => Math.min(6,n));
  const pulled = [0,0];
  let last = 0, useful = 0;
  for (const h of p.hits.sort((a,b)=>a.n-b.n || a.seq-b.seq)) {
    const i = NAMES.indexOf(h.name);
    if (h.type !== 'token' && i >= 0) pulled[i]++;
    const now = allocate(p.owned,pulled,h.n>=120, Math.floor(h.n/240)).useful;
    if (now > useful) last = h.n;
    useful = now;
  }
  p.allocation = allocate(p.owned, pulled, p.total>=120, Math.floor(p.total/240));
  p.lastEffective = last;
  p.effective = p.allocation.useful;
  p.active = p.owned.some(n=>n<6);
  p.overflow = p.copies - p.effective;
}
function paidAt(p, n) {
  if (n <= p.total) return p.paidPrefix[n];
  return n - p.freeDrawPositions.filter(t=>t<=n).length;
}
const golds = vec(11);
for (const r of batch) golds[r.u+r.j] += r.p;

// At a fixed count of real sixes, identities are independent of water,
// timing and which of them came from a rush. F(k,t) is the probability
// that k such draws and the gifts up to t suffice for the target.
// Reaching it is monotone, so a transition only contributes F(after)-
// F(before). This also handles a gold and a gift at the same draw.
function thresholds(owned, goal) {
  const byCount = [Float64Array.of(1)], memo = new Map();
  return (k,t) => {
    const node = t<120 ? 0 : 1+Math.min(12,Math.floor(t/240));
    const key = k*16+node;
    if (memo.has(key)) return memo.get(key);
    while (byCount.length<=k) {
      const next = vec(49);
      byCount.at(-1).forEach((q,i) => {
        next[i] += q*.5;
        next[i%7<6 ? i+1 : i] += q*.25;
        next[i<42 ? i+7 : i] += q*.25;
      });
      byCount.push(next);
    }
    let p = 0;
    byCount[k].forEach((q,i) => {
      if (q && allocate(owned,[i%7,Math.floor(i/7)],node>0,Math.max(0,node-1)).useful>=goal) p+=q;
    });
    memo.set(key, Math.min(1,p));
    return memo.get(key);
  };
}
const row = (a,k) => a[k] ??= vec(80);
function chase(p, goal, tail, ctx) {
  const F=thresholds(p.owned,goal), joint=[], tails=new Map();
  const bound = 10000;
  let live=[waterAt(0)], done=0;
  const zero=waterAt(0);
  function finish(k,t,water,prob,rushed=false) {
    const total=sum(water)*prob;
    if (total<EPS) return;
    const c=paidAt(p,t+tail);
    done+=total;
    const record = (j,q) => {
      // Grow geometrically, then shrink to support at the end.
      if (!joint[j] || joint[j].length<=c) ensure(joint,j,Math.max(128,2*(c+1)));
      joint[j][c]+=q;
    };
    if (!tail) return record(k,total);
    const batches=Number(!rushed && t<=30 && t+tail>=30);
    const cacheable=water===zero;
    let law=cacheable && tails.get(batches);
    if (!law) {
      law=fixedBlock(water,tail,batches,0,ctx.spend);
      if (cacheable) tails.set(batches,law);
    }
    law.forEach((v,n)=>record(k+n,sum(v)*prob));
  }
  for(let t=1;t<=bound && done<1-1e-12;t++) {
    let next=[],work=0;
    live.forEach((v,k)=>{
      const before=F(k,t-1);
      if (before>=1 || sum(v)<EPS) return;
      const miss=row(next,k), b=vec(80);
      let hit=v[79];
      work+=80;
      for(let w=0;w<79;w++){
        const h=v[w]*H[w];
        b[w+1]=v[w]-h;
        miss[w+1]+=b[w+1];
        hit+=h;
      }
      row(next,k+1)[0]+=hit;
      finish(k,t,b,Math.max(0,F(k,t)-before));
      finish(k+1,t,zero,hit*Math.max(0,F(k+1,t)-before));
    });
    if (t===30) {
      const after=[];
      next.forEach((v,k)=>{
        const m=sum(v),before=F(k,t);
        if (before>=1) return;
        golds.forEach((q,j)=>{
          if (m*q<EPS) return;
          work+=80;
          finish(k+j,t,v,q*Math.max(0,F(k+j,t)-before),true);
          accumulate(row(after,k+j),v,q);
        });
      });
      next=after;
    }
    live=next;
    ctx.spend(work);
  }
  joint.forEach((a,k)=>{
    let end=a.length;
    while(end>1&&!a[end-1]) end--;
    joint[k]=a.slice(0,end);
  });
  return checked(joint);
}

// The only unfinished celebration target is copy one. In that state
// the usable UP share is constant and the 120 selector ends every path.
function residual(p, water) {
  if (!p.active || p.effective) return ONE;
  if (p.total>=120) throw new ModelLimit('庆典自选节点与进度不一致');
  const share=p.owned.filter(x=>x<6).length*.25;
  const out=vec(121-p.total), miss=(1-.008*share)**10;
  out[0]=1-miss**p.available;
  let live=waterAt(water,1-out[0]);
  for(let t=p.total+1;t<=120;t++) {
    const cost=paidAt(p,t)-p.paid;
    if (t===120) {out[cost]+=sum(live);break;}
    const next=vec(80);
    let hit=live[79];
    for(let w=0;w<79;w++){
      const h=live[w]*H[w];
      hit+=h;
      next[w+1]+=live[w]-h;
    }
    out[cost]+=share*hit;
    next[0]=(1-share)*hit;
    if (t===30) {
      out[cost]+=sum(next)*(1-miss);
      for (let w=0;w<80;w++) next[w]*=miss;
    }
    live=next;
  }
  checked([out]);
  return out;
}

function model(line,ctx) {
  const p=line.items[0], goal=p.effective, end=p.lastEffective||p.total;
  const meta={kind:line.kind, main:p.total, paid:p.paid, rush:line.rushDraws, observed:goal,
    settled:end, cost:paidAt(p,end), excludedDraws:p.total-end, excludedPaid:p.paid-paidAt(p,end),
    water:line.water, owned:p.owned, overflow:p.overflow, allocation:p.allocation, gifts:p.gifts};
  function chaseLaw(tail) {
    const key=JSON.stringify(['celebration',p.owned,Math.max(1,goal),tail,p.freeDrawPositions]);
    return cachedLaw(key,()=>chase(p,Math.max(1,goal),tail,ctx));
  }
  const up=p.active ? [] : null;
  if (up) chaseLaw(0).forEach(v=>accumulate(ensure(up,0,v.length),v));
  const remaining=residual(p,line.water);
  function six() {
    if (goal) return chaseLaw(p.total-end);
    return cachedLaw(JSON.stringify(['celebration-budget',p.total,p.paid]),()=>{
      const fixed=fixedBlock(waterAt(0),p.total,Number(p.total>=30),0,ctx.spend);
      const out=[];
      fixed.forEach((v,k)=>{ensure(out,k,p.paid+1)[p.paid]=sum(v);});
      return checked(out);
    });
  }
  return {up, six, line:meta, pending:p.active&&!goal, remaining, expectedRemaining:mean(remaining)};
}

module.exports={allocate,prepare,model};
