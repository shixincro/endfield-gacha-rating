'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const {scoreCharacter, LIMITED, BANNERS} = require('../gacha_rating_app/character_score');
const {rank,reference,completions} = require('./four_dp');
const {RULES} = require('./special_pools');
const near = (a,b,tol = 1e-8) => assert.ok(Math.abs(a-b)<tol, a+' != '+b);
const hit = (at, character='余烬', forced=false) => ({at, character, forced, source:'main'});
function banner(i, total, events=[hit(total,LIMITED[i])], extra={}) {
  return {index:i, id:'d'+i, banner:BANNERS[i], up:LIMITED[i], total, events, tokens:[],
    rush:[], rushUsed:total>=30, rushAt:total>=30?30:null, ...extra};
}
function visit(i, total, events=[{at:total,character:LIMITED[i]}], extra={}) {
  return {seriesId:'r'+i, up:LIMITED[i], total, events, ...extra};
}
const family = visits => ({initialPity:0, completeHistory:true, visits});
const data = (pools, visits=[], extra={}) => ({completeHistory:true, initialPity:0, initialOwned:[],
  pools, specialPools:visits.length?{reprint:family(visits)}:{}, ...extra});
const run = (...args) => scoreCharacter(data(...args));
const dex = x => x.fourScores.views.mixed;

test('六池全不歪实际账面 270 主抽、210 永久抽，水位跨池继承', () => {
  const r=run(Array.from({length:6},(_,i)=>banner(i,45)));
  const m=dex(r);
  assert.deepEqual(r.actual.pools.map(p=>p.kNew),[2,1,0,0,0,0]);
  assert.deepEqual([m.lines[0].main,m.lines[0].paid,m.lines[0].rush],[270,210,60]);
  assert.deepEqual([m.up,m.catalog,m.limited].map(x=>x.score.toFixed(2)),['98.05','96.83','87.78']);
  assert.equal(m.offLimited.limCount.score,null);
  assert.equal(m.offLimited.newCount.score,null);
  assert.equal(r.axes.limited,m.catalog);
});

test('跳池后有明确的二十抽额度时按对应的赠券路径对齐，未记载时不擅自补券',()=>{
  const launch=banner(0,120,[hit(70,'洁尔佩塔'),hit(120,'莱万汀',true)]);
  const withVoucher=run([launch,banner(2,70,undefined,{freeAllowance:20})]);
  const ordinary=run([launch,banner(2,70)]);
  const m=dex(withVoucher);
  assert.equal(withVoucher.actual.paid,160);
  assert.equal(ordinary.actual.paid,170);
  assert.deepEqual([m.up,m.catalog,m.limited].map(x=>x.score.toFixed(2)),['28.73','69.49','58.78']);
  assert.deepEqual(withVoucher.actual.pools.map(p=>p.kNew),[2,0]);
});

test('常规和重构共享图鉴，切换评分范围也不倒放历史', () => {
  const x=banner(0,70,[hit(35,'伊冯'),hit(70,'莱万汀')],{order:3});
  const before=visit(2,20,undefined,{order:2}),after={...before,order:4};
  const a=run([x],[before]), b=run([x],[after]);
  assert.deepEqual([a.actual.pools[0].kNew,b.actual.pools[0].kNew],[1,2]);
  assert.deepEqual([dex(a).catalog.details.creditCount,dex(b).catalog.details.creditCount],[0,1]);
  assert.equal(a.fourScores.views.debut.catalog.details.creditCount,0);
  assert.equal(b.fourScores.views.debut.catalog.details.creditCount,1);
  assert.equal(a.axes.up.score,b.axes.up.score);
  assert.equal(a.axes.characterSix.score,b.axes.characterSix.score);
  assert.equal(a.fourScores.assumedOrder,false);
  const implied=run([banner(0,70)],[visit(2,20)]);
  assert.equal(implied.fourScores.assumedOrder,true);
  assert.match(implied.warnings.join(' '),/跨池逐抽顺序/);
});

test('开池快照和每歪一次前的状态分别确定，跨线中途出货可改变后者', () => {
  const seq = Array.from({length:40},(_,i)=>i<20?i+1:i+2);
  const a=run([banner(0,40,[hit(25,'伊冯'),hit(40,'莱万汀')],{mainSeq:seq})],
    [visit(2,1,undefined,{mainSeq:[21]})]);
  assert.equal(a.actual.pools[0].kNew,2);
  const e=dex(a).events[0];
  assert.deepEqual([e.kNew,e.new,e.limited],[1,false,true]);
  assert.equal(a.axes.limited.details.creditCount,0);
  assert.equal(dex(a).limited.details.creditCount,1);
});

test('同批多六星，第六份有效，第七份溢出，UP 与 240 信物更新后池潜能',()=>{
  const first=banner(0,240,[hit(20,'莱万汀'),hit(80),hit(150),hit(230)],{tokens:[{at:240}]});
  const next=banner(1,40,[hit(40,'洁尔佩塔')],{rush:[{character:'莱万汀'},{character:'莱万汀'}]});
  const r=run([first,next],[],{initialOwned:['莱万汀'],initialCopies:{莱万汀:3}});
  assert.deepEqual(r.actual.pools[1].limCaps,[1,6]);
  const hits=dex(r).events.filter(e=>e.id==='d1');
  assert.deepEqual(hits.map(e=>[e.limited,e.overflow,e.kNonMax]),[[true,false,2],[false,true,1]]);
  assert.equal(dex(r).limited.details.creditCount,1);
  assert.equal(dex(r).catalog.details.creditCount,0);
  assert.equal(r.actual.pools[1].opening,10);
  assert.deepEqual([r.actual.up,r.actual.six,r.actual.gifts],[3,7,1]);
});

test('六星、UP 尾抽独立，未计费尾段不白拿抵扣，跨池使用后恢复',()=>{
  const first=banner(0,70,[hit(20,'莱万汀'),hit(50,'伊冯')]);
  const a=run([first]),b=run([first,banner(1,30)]);
  assert.equal(a.axes.up.details.cost,10);
  assert.equal(a.axes.characterSix.details.groups.debut[0].details.cost,60);
  assert.equal(dex(a).catalog.details.creditCount,0);
  assert.equal(dex(a).offLimited.newCount.details.observed,1);
  assert.equal(dex(b).catalog.details.creditCount,1);
  assert.equal(b.actual.pools[1].opening,20);
  assert.equal(b.axes.up.details.cost,70);
  const explicit=run([first,banner(1,30,undefined,{freeAllowance:20})]);
  assert.equal(explicit.axes.up.score,b.axes.up.score);
  const short=run([banner(0,14,[hit(2,'莱万汀')])]);
  const line=dex(short).lines[0];
  assert.deepEqual([line.main,line.paid,line.excludedDraws,line.excludedPaid,line.cost],[14,4,12,4,0]);
});

test('同上限首发未出后重构补出，首发投影、重构、合算互相独立', () => {
  const x=banner(2,80,[hit(70,'洁尔佩塔')],{order:1});
  const input=data([x],[visit(2,40,undefined,{order:2})]);
  const original=structuredClone(input), r=scoreCharacter(input);
  assert.deepEqual(input,original);
  const {debut,reprint,mixed}=r.fourScores.views;
  assert.equal(debut.up.details.projected,true);
  assert.equal(debut.up.details.observed,0);
  assert.equal(reprint.up.details.observed,1);
  assert.equal(mixed.up.details.projected,false);
  assert.equal(mixed.up.details.observed,1);
  assert.equal(mixed.up.details.cost,110);
  assert.deepEqual(mixed.lines.map(s=>s.water),[10,0]);
  assert.deepEqual([mixed.up,mixed.catalog,mixed.limited].map(v=>v.score.toFixed(2)),['34.78','72.41','72.26']);
  near(reprint.up.score,82.0045829091);
  assert.equal(mixed.routes[0].cap,80);
  assert.equal(mixed.routes[0].reprint,'r2');
  assert.equal(reprint.offLimited.newCount.score,null);
  assert.equal(reprint.up.score,reprint.catalog.score);
  assert.equal(mixed.up.score,r.axes.up.score);
});

test('同一角色首发未出后重构两份。克隆首发出货也得在重构补第二份',()=>{
  const d=[banner(2,80,[hit(70)],{order:1})];
  const r=run(d,[visit(2,100,[hit(50,'伊冯'),hit(100,'伊冯')],{order:2})]);
  const plan={debut:[{goal:1,cap:80,free:10,rush:[30],cross:0}],reprint:[{goal:2,rush:RULES.reprint.rush}]};
  near(r.axes.up.score,rank(reference(plan,'up'),170));
  assert.equal(r.axes.up.details.observed,2);
  assert.equal(r.axes.up.details.projected,false);
});

test('实抽重构在途不新建同名空池，单池与六池固定 80 保留全分布',()=>{
  const a=run([banner(2,80,[hit(70)],{order:1})],[visit(2,50,[],{order:2})]);
  assert.equal(dex(a).pending.length,1);
  assert.deepEqual(dex(a).pending[0],{id:'r2',progress:50});
  assert.equal(a.axes.up.details.cost,120);
  const one=run([banner(0,80,[hit(70)])]);
  const six=run(Array.from({length:6},(_,i)=>banner(i,80,[hit(70)])));
  for(const [r,n] of [[one,1],[six,6]]) {
    const m=dex(r);
    assert.equal(m.pending.length,n);
    assert.equal(m.up.details.observed,0);
    assert.equal(m.up.details.cost,10+60*n);
    assert.equal(m.up.details.projected,true);
    assert(m.up.score>0&&m.up.score<50);
    assert.equal(m.up.details.scenarios.length,1);
  }
  near(one.axes.up.details.scenarios[0].expectedRemaining,77.827494799856);
  assert(six.axes.up.score<one.axes.up.score);
});

test('旧空池的未用批次可在零抽时补出，使用后不再重复发放',()=>{
  const a=run([],[visit(2,60,[])]);
  const b=run([],[visit(2,60,[],{rushBatches:[{at:30,events:[]},{at:60,events:[]}]})]);
  const law=completions([{id:'R',goal:1,progress:60,rush:RULES.reprint.rush,available:2}],60)[0];
  near(law.law[0],1-.996**20);
  near(a.axes.up.details.scenarios[0].expectedRemaining,law.expectedRemaining);
  assert(a.axes.up.score>b.axes.up.score);
  const c=run([],[visit(2,30,[]),visit(3,15),visit(2,0,[],{rushBatches:[{at:0,events:[{character:'伊冯'}]}]})]);
  assert.equal(c.axes.up.details.projected,false);
  assert.equal(c.axes.up.details.observed,2);
  assert.equal(c.specialPools.reprint.actual.series[0].availableBatches,0);
});

test('固定预算即使实出为零也进入六星分子，UP 与图鉴不受影响',()=>{
  const sample = total => run([banner(0,35)],[],{specialPools:{standard:family([{total,events:[]}])}});
  const early=sample(35), late=sample(79);
  assert.equal(early.axes.characterSix.details.comparison.actual,60);
  assert.equal(late.axes.characterSix.details.comparison.actual,104);
  assert.equal(late.axes.characterSix.details.groupWeights,undefined);
  assert.ok(early.axes.characterSix.score>late.axes.characterSix.score);
  assert.equal(late.axes.characterSix.details.groupOutputs.standard,0);
  assert.equal(early.axes.up.score,late.axes.up.score);
  assert.equal(early.axes.limited.score,late.axes.limited.score);
});

test('复算缓存只复用数值参照，实出、顺序、身份、起点改变必须重新排名',()=>{
  const a=run([banner(0,55)]);
  const b=run([banner(0,65)]);
  assert(a.axes.up.score>b.axes.up.score);
  const c=run([banner(0,65)],[],{initialPity:15});
  assert(c.axes.up.score<b.axes.up.score);
  const d=run([banner(0,65)],[],{initialOwned:['伊冯']});
  assert.equal(b.axes.up.score,d.axes.up.score);
  assert.notEqual(b.axes.limited.score,d.axes.limited.score);
  const score=a.axes.up.score;
  a.axes.up.score=-100;
  assert.equal(run([banner(0,55)]).axes.up.score,score);
});

test('同目标 140 抽，顺抽、跨期、不同分配同 UP，六星按实际数量区分',()=>{
  const a=run([],[visit(2,119,[hit(70)]),visit(3,20),visit(2,1)]);
  const b=run([],[visit(2,70),visit(3,70)]);
  const c=run([],[visit(2,20),visit(3,120,[hit(70),hit(120,'汤汤',true)])]);
  for(const x of [a,b,c])near(x.axes.up.score,61.06593443446);
  near(a.axes.characterSix.score,51.11554645679);
  near(b.axes.characterSix.score,3.25954249187);
  near(c.axes.characterSix.score,a.axes.characterSix.score);
  near(a.axes.characterSix.details.comparison.actual,140/3);
  near(b.axes.characterSix.details.comparison.actual,70);
  near(a.axes.characterSix.details.comparison.expectedCost,a.axes.up.details.comparison.expected);
  assert.deepEqual(a.specialPools.reprint.actual.visits.map(v=>v.opening),[0,49,0]);
  assert.equal(a.specialPools.reprint.actual.series[0].inherited120,true);
  assert.equal(a.specialPools.reprint.actual.water,0);
});
