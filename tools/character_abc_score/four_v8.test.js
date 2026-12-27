'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const {scoreCharacter, LIMITED, BANNERS} = require('./../gacha_rating_app/character_score');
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


const reg=[70,70,80,90,90,90].map((t,i)=>banner(i,t,[...(i>=2?[hit(45)]:[]),hit(t,LIMITED[i])]));
const celebration=family([{total:120,events:[hit(70,'骏卫'),hit(101,'艾尔黛拉')],rushBatches:[{at:30,events:[]}]}]);
const standard=family([{total:209,events:[hit(55),hit(103),hit(155),hit(206)]}]);
const beginner=family([{total:40,events:[hit(40)]}]);
const normal=(a,b={})=>scoreCharacter(data(a,[],{specialPools:b}));
const {costComparison,sixComparison}=require('./four_expectation');
const {allocate}=require('./celebration_joint');
const {fixedCounts}=require('./six_joint');
const {context,scoreReference}=require('./four_dp');

test('三项差值的正、负、相等、并列与单位，不把两种期望混用',()=>{
  const point = new Float64Array(601);
  point[600]=1;
  for (const c of [500,600,620]) {
    const u=costComparison('up',[point],c);
    assert.equal(u.delta,600-c);
    assert.equal(u.actual,c);
    assert.equal(u.unit,'draws');
  }
  assert.equal(costComparison('limited',[point],500),null);
  const cols=[,[0,0,.5], [0,0,0,0,0,0,.5]];
  const c=sixComparison(cols,4,2);
  near(c.score,75);
  near(c.comparison.expected,2.5);
  near(c.comparison.delta,.5);
  assert.notEqual(c.comparison.expected,c.comparison.expectedCost/c.comparison.expectedSix);
  assert.equal(c.comparison.unit,'drawsPerSix');
  const n=sixComparison([[.4],[0,.6]],0,0);
  near(n.score,20);
  near(n.comparison.expected,1);
  assert.equal(n.comparison.delta,null);
  assert.equal(n.comparison.conditional,true);
});

test('常规六池联合均抽与三项明细，五星和明细限定没有新增差值',()=>{
  const x=normal(reg), g=x.axes.limited.details.comparison;
  const v=x.fourScores.views;
  for(const key of ['mixed','debut']){
    const d=v[key];
    near(d.characterSix.score,50.34549139690);
    near(d.up.score,49.94814445414);
    near(d.catalog.score,41.58282218388);
    assert.equal(d.characterSix.details.comparison.actual,38);
    near(d.characterSix.details.comparison.expected,37.950511495199);
    near(d.up.details.comparison.delta,379.35803950283-380);
    assert.equal(d.limited.details.comparison,undefined);
    assert.equal(d.catalog.details.comparison.metric,'catalog');
  }
  near(g.expected,362.1081631553);
  near(g.delta,g.adjustedExpected-g.adjustedActual);
  near(g.rawDelta,x.axes.up.details.comparison.delta);
  assert.equal(g.actual,380);
  assert.equal(x.axes.five.details?.comparison,undefined);
  assert.deepEqual(x.axes.five,require('../gacha_rating_app/character_ledger').scoreCharacter(data(reg)).axes.five);
});

test('同样的抽数、金数和目标，歪 New 只改变图鉴折算差额',()=>{
  const make = name=>run([banner(0,70,[hit(20,name),hit(70,LIMITED[0])])]);
  const a=make('余烬'),b=make(LIMITED[2]);
  for (const key of ['up','characterSix']) near(a.axes[key].score,b.axes[key].score);
  const f=r=>r.axes.limited.details.comparison;
  near(f(b).delta-f(a).delta,62.313);
  near(f(b).rawDelta,f(a).rawDelta);
  assert.equal(f(b).actualNew,1);
  assert.equal(f(b).observed,60);
});

test('未完成首发 80 抽不虚构未来六星，UP 与图鉴才含补完预测',()=>{
  for(const [k,score] of [[1,36.12],[2,83.72],[3,97.27]]){
    const x=run([banner(0,80,Array.from({length:k},(_,i)=>hit(70-i*20)).reverse())]);
    near(x.axes.characterSix.score,score,.006);
    const c=x.axes.characterSix.details.comparison;
    near(c.actual,70/k);
    near(c.expectedCost,70);
    assert.equal(c.projected,false);
    for(const key of ['up','limited']){
      const g=x.axes[key].details.comparison;
      assert.equal(g.projected,true);
      assert.equal(g.observed,70);
      assert.ok(g.actual>70);
      near(g.delta,g.expected-g.actual);
    }
  }
});

test('跨线补完后替换首发固定段、同名 120 与独立 80，期望成本边际一致',()=>{
  const x=run([banner(2,80,[hit(70)])],[visit(2,40)]);
  const m=dex(x),g=m.characterSix.details.comparison;
  near(m.up.score,34.78148512169);
  near(m.characterSix.score,47.3472512004);
  near(g.actual,55);
  near(g.expectedCost,m.up.details.comparison.expected);
  near(g.expectedCost,87.51344432593);
  assert.equal(m.up.details.comparison.projected,false);
  assert.equal(x.fourScores.views.debut.up.details.comparison.projected,true);
  assert.equal(x.fourScores.views.reprint.up.details.comparison.actual,40);
});

test('同样的未完成系列只分配一次实际水位，区间按每种补完期望取端点',()=>{
  const x=run([],[visit(2,119,[hit(46)]),visit(3,6,[])]);
  const u=x.axes.up.details, c=u.comparison;
  assert.equal(c.actual,null);
  assert.equal(c.delta,null);
  assert.ok(c.projected);
  const costs=u.scenarios.map(s=>s.expectedRemaining+u.cost);
  near(c.actualRange[0],Math.min(...costs));
  near(c.deltaRange[0],c.expected-Math.max(...costs));
  near(c.deltaRange[1],c.expected-Math.min(...costs));
  const single=structuredClone(data([],[visit(2,119,[hit(46)]),visit(3,6,[])]));
  single.specialPools.reprint.nextSeriesId='r2';
  const one=scoreCharacter(single).axes.up.details.comparison;
  near(one.actual,costs[0]);
  near(one.delta,c.expected-costs[0]);
});

test('常驻 209 与新手 40 纳入分子和分母，不改变 UP、图鉴和五星',()=>{
  const x=normal(reg),y=normal(reg,{standard,beginner});
  assert.deepEqual(x.axes.up,y.axes.up);
  assert.deepEqual(x.axes.limited,y.axes.limited);
  assert.deepEqual(x.axes.five,y.axes.five);
  const c=y.axes.characterSix.details.comparison;
  assert.equal(c.fixed,249);
  near(c.actual,629/15);
  near(y.axes.characterSix.score,61.76725227,1e-6);
  assert.equal(y.specialPools.standard.parts.characterSix.details.cost,209);
  const std=normal([],{standard,beginner});
  near(std.axes.characterSix.details.comparison.actual,249/5);
  assert.equal(std.axes.up.score,null);
  assert.equal(std.axes.limited.score,null);
  const n=fixedCounts(40,true,()=>{});
  near(n[0],0);near(n[1],.992**39*(1+39*.008));
});

test('庆典并入同一个分位，规则有一名满潜或两名满潜时分别处理',()=>{
  for(const [copies,avg,score,mixed] of [[0,79.2913726765,42.21090518466,55.0315259],
    [5,97.67660453881,47.73712164603,58.95]]){
    const make=specialPools=>run(reg,[],{initialCopies:{[LIMITED[0]]:copies},specialPools});
    const x=make({celebration}),y=make({celebration,standard,beginner});
    near(x.fourScores.views.celebration.up.details.comparison.expected,avg);
    near(x.axes.characterSix.score,score);
    near(y.axes.characterSix.score,mixed,.006);
    assert.equal(y.axes.up.details.comparison.actual,500);
    assert.equal(y.axes.up.details.observed,7);
    assert.equal(y.axes.characterSix.details.observed,17);
    near(y.axes.characterSix.details.comparison.actual,749/17);
    near(x.axes.up.details.comparison.expected,379.35803950283+avg);
    assert.equal(x.fourScores.views.mixed.radarUp,undefined);
    assert.deepEqual(x.axes.up,y.axes.up);
    assert.deepEqual(x.axes.limited,y.axes.limited);
    assert.equal(y.fourScores.views.mixed.limited.details.comparison,undefined);
  }
  const z=run([],[],{specialPools:{celebration},initialCopies:{[LIMITED[0]]:6,[LIMITED[1]]:6}});
  assert.equal(z.axes.up.score,null);
  assert.equal(z.axes.limited.score,null);
  near(z.axes.characterSix.details.comparison.actual,60);
  near(z.axes.characterSix.details.comparison.expectedCost,120);
  assert.equal(z.specialPools.celebration.actual.overflow,1);
});

test('庆典先计随机出货再最优分配本体和信物，溢出仍是真实六星',()=>{
  assert.deepEqual(allocate([5,0],[1,0],true,1),{useful:3,random:1,selector:1,tokens:[1]});
  assert.equal(allocate([6,0],[1,0],false,1).useful,0);
  assert.equal(allocate([6,6],[1,1],true,1).useful,0);
  const cel=family([{total:240,events:[hit(70,LIMITED[0]),hit(120,LIMITED[0]),hit(190,'骏卫')],gifts:[120,240]}]);
  const r=run([],[],{specialPools:{celebration:cel},initialCopies:{[LIMITED[0]]:5}});
  const a=r.specialPools.celebration.actual;
  assert.deepEqual([a.gifts,a.effectiveUp,a.six,a.overflow],[2,3,3,1]);
  assert.equal(r.axes.characterSix.details.observed,3);
  assert.equal(r.axes.up.details.observed,3);
  near(r.axes.characterSix.details.comparison.expectedCost,r.axes.up.details.comparison.expected);
  const pending=normal([],{celebration:family([{total:30,events:[]}])});
  assert.ok(pending.axes.up.details.comparison.projected);
  assert.equal(pending.axes.characterSix.details.comparison.actual,null);
  near(pending.axes.characterSix.score,50*.992**40);
});

test('庆典免费主抽既改变实耗也改变参照消耗，重复字段不叠加，冲突独立隔离',()=>{
  function score(extra){
    const v={...celebration.visits[0],...extra};
    return normal([],{celebration:family([v])});
  }
  const a=score({freeAllowance:10}),b=score({freeDrawPositions:Array.from({length:10},(_,i)=>i+1),freeAllowance:10});
  const late=score({freeDrawPositions:[111,112,113,114,115,116,117,118,119,120]});
  const get=r=>r.axes.up.details.comparison;
  assert.deepEqual(get(a),get(b));
  assert.equal(get(a).actual,110);
  assert.equal(get(late).actual,110);
  assert.ok(get(a).expected<get(late).expected);
  near(a.axes.characterSix.details.comparison.actual,55);
  assert.equal(a.specialPools.celebration.actual.water,19);
  assert.match(score({freeDrawPositions:[1,1]}).specialPools.celebration.reason,/免费主抽/);
  assert.match(score({freeAllowance:8,freeDrawPositions:[1]}).specialPools.celebration.reason,/不符/);
});

test('开池前持有与赠送本体按时间继承，庆典水位独立',()=>{
  const d=banner(2,70,[hit(40,LIMITED[0]),hit(70,LIMITED[2])],{order:2});
  const make=order=>normal([d],{celebration:family([{...celebration.visits[0],order}])});
  const a=make(1),b=make(3);
  assert.equal(a.actual.pools[0].kNew,1);
  assert.equal(b.actual.pools[0].kNew,2);
  assert.deepEqual(a.specialPools.celebration.actual.owned,[0,0]);
  assert.deepEqual(b.specialPools.celebration.actual.owned,[1,0]);
  assert.equal(a.actual.pools[0].opening,0);
  assert.equal(a.fourScores.partial,false);
});

test('已知最后一份之后的尾抽进入六星，不进入 UP，参照缓存不串固定段',()=>{
  const make=n=>run([banner(0,20+n,[hit(20,LIMITED[0])])]);
  const a=make(0),b=make(50),c=make(0);
  near(a.axes.characterSix.score,c.axes.characterSix.score);
  near(a.axes.up.score,b.axes.up.score);
  assert.equal(b.axes.characterSix.details.cost,60);
  assert.ok(b.axes.characterSix.details.comparison.expectedCost>a.axes.characterSix.details.comparison.expectedCost);
  const x=scoreReference({debut:[{goal:1,free:10,rush:[30],fixed:80}]},'six',context());
  near(sixComparison(x,70,1).comparison.expectedCost,70);
  const y=scoreReference({debut:[{goal:1,free:10,rush:[30],fixed:70}]},'six',context());
  near(sixComparison(y,60,1).comparison.expectedCost,60);
});
