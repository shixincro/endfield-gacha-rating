'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const dp = require('./special_dp');
const {kernel, sum, waterAt, credits} = require('./four_kernel');
const {reference, rank, conditional, completions, context, mass, VALUE} = require('./four_dp');
const {sixLaw} = require('./four_six');
const near = (a, b, tol = 1e-8) => assert.ok(Math.abs(a - b) <= tol, a + ' != ' + b);
const release = (k, extra = {}) => ({goal: 1, rush: [30], newCaps: [+(k > 0), +(k > 1)],
  limCaps: [6, 6], ...extra});
const rerun = {goal: 1, rush: [30, 60, 90]};
const cases = [
  // openings fixed at 0 in the supplied prototype, not in the live ledger
  [[2,1,0,0,0,0],210,0,0,[98.31,97.20,88.59],[98.05,96.83,87.78]],
  [[2,0],160,1,1,[28.73,69.59,58.93],[28.73,69.49,58.78]],
  [[0,0,0],310,0,2,[1.76,1.76,33.12],[1.76,1.76,33.01]],
  [[1,1,1],310,0,0,[1.76,.92,.44],[1.76,.92,.44]],
  [[1,1,1],310,2,2,[1.76,44.50,33.12],[1.76,44.37,33.01]],
  [[2],20,0,0,[87.11,83.30,82.62],[87.11,83.30,82.62]],
  [[2],55,0,0,[74.19,57.55,57.55],[74.19,57.55,57.55]],
  [[2],110,1,1,[36.20,72.86,72.72],[34.78,72.41,72.26],80],
];
const points = x => Number(x.toFixed(2));

test('06 八组联合分布基线与继承水位、重构三批加急的生产规则分别验收', () => {
  for (const live of [false, true]) {
    const ctx = context();
    for (const [ks, cost, n, l, prototype, current, cap] of cases) {
      const plan = {debut: ks.map((k,i) => release(k, {free: i ? null : 10, opening: live && i ? null : 0,
        cap, cross: cap ? 0 : null})), reprint: cap ? [live ? rerun : {goal:1}] : []};
      const scores = ['up','catalog','limited'].map((mode, i) => {
        const law = reference(plan, mode, ctx);
        near(mass(law), 1, 2e-10);
        if (i) near(rank(law, cost, 0, undefined, 0), rank(reference(plan, 'up', ctx), cost));
        return points(rank(law, cost, [0,n,l][i]));
      });
      assert.deepEqual(scores, live ? current : prototype);
    }
  }
});

test('歪限定两条件分按逐次机会变化，歪常驻也消耗一次样本', () => {
  const event = (kNew, limited = false, isNew = false) => ({kNonMax:2,kNew,limited,new:isNew});
  for (const [events, expected] of [
    [[event(2,true,true)],[85.71,85.71]],
    [[event(0,true),event(0,true),event(0)],[88.92,null]],
    [[event(1),event(1),event(1)],[18.22,31.49]],
    [[event(1,true,true),event(1,true,true),event(1)],[88.92,97.08]],
  ]) {
    const both = ['limited','new'].map(metric => conditional(events, metric).score);
    assert.deepEqual(both.map(n => n == null ? null : points(n)), expected);
  }
  assert.match(conditional([], 'limited').reason, /无歪六星/);
  assert.equal(conditional([event(0)], 'new').reason, '无 New 空间');
  near(conditional([event(2,true,true),event(1)], 'new').score, 100*(30+17/2)/49);
});

test('用各自联合分布对打，含离散同分、负成本与未出补完的同策略基准均为 50', () => {
  const plan = {debut: [release(2, {free:10}),release(1,{cap:60,cross:0})], reprint:[rerun]};
  for (const mode of ['up','catalog','limited']) {
    const law = reference(plan, mode);
    const atoms = [];
    law.forEach((row, e) => row.forEach((p,c) => {
      if (p) atoms.push([1000*c - VALUE*e,p]);
    }));
    atoms.sort((a,b)=>a[0]-b[0]);
    let tail = 1, avg = 0;
    for (const [, p] of atoms) { avg += p*(tail - p/2); tail -= p; }
    near(100*avg, 50);
  }
  const r = reference({reprint: [rerun,rerun]}, 'up');
  const residual = completions([{...rerun,id:'a',progress:0},{...rerun,id:'b',progress:0}],0)[0].law;
  near(rank(r, 0, 0, residual),50);
  near(rank([Float64Array.of(.25),Float64Array.of(.75)],0,1),62.5);
  near(rank([Float64Array.of(1)],0,0),50);
});

test('折算常数、精确券档转移与 30 抽毕业后非零水位均受保护', () => {
  const draw = free => reference({debut:[release(0,{free})]},'up')[0];
  near(dp.mean(draw(0)),79.291,.0005);
  near(dp.mean(draw(10)),69.469,.0005);
  near(dp.mean(draw(20)),60.033,.0005);
  const high=sum(draw(0).slice(60));
  near(high,.7584,.00005);
  near(dp.mean(draw(10))*(1-high)+dp.mean(draw(20))*high,62.313,.0005);
  assert.equal(VALUE,62313);
  const a=kernel({goal:1,rush:[30]},waterAt(0));
  near(a.fixed[0].vectors[0][30],.992**30*(.996**10-.992**10)); // zero other sixes
  near(a.fixed[0].vectors.reduce((s,v)=>s+v[30],0),.992**30*(1-.996**10));
  const p=reference({debut:[release(0,{free:10}),release(0)]},'up')[0];
  const b=reference({debut:[release(0,{free:10}),release(0,{opening:0})]},'up')[0];
  assert(dp.mean(p)<dp.mean(b));
});

test('双份目标保留加急后 120 的主池标志，240 信物保留水位', () => {
  const law = kernel({goal:2,rush:[30],trackOff:false},waterAt(0));
  assert.ok(law.reset[0][120] > .01);
  assert.ok(law.fixed.some(x => x.t === 240 && sum(x.vectors[0].slice(1)) > 0));
  const pure = reference({reprint:[{goal:2},{goal:1}]}, 'up')[0];
  const old = dp.orderedUp([2,1]);
  near(dp.mean(pure),248.36113902266);
  pure.forEach((x,i)=>near(x,old[i]));
  const two = reference({debut:[release(2,{goal:2,free:0})]},'catalog');
  near(mass(two),1);
  near(rank(two,140,0,undefined,0),rank(reference({debut:[release(0,{goal:2,free:0})]},'up'),140));
});

test('限定的最后一份潜能只抵扣一次，另一位仍然可以继续抵扣', () => {
  const x=credits([1,2],10);
  near(x[2][2],3/49);
  near(x[2][0],25/49);
  assert.equal(x[9].length,4);
  for(const row of x) near(sum(row),1);
  assert.deepEqual([...credits([0,0],6)[5]],[1]);
});

test('纯复刻 20+120 与 70+70、真实三批、共享 79 水位的补完上下界', () => {
  const pure=reference({reprint:[{goal:1},{goal:1}]},'up');
  near(rank(pure,140),66.9343647742595);
  const r=reference({reprint:[rerun,rerun]},'up');
  near(rank(r,140),61.06593443445967);
  const unfinished=[{...rerun,id:'a',progress:119,available:3},{...rerun,id:'b',progress:6}];
  const order=completions(unfinished,79);
  assert.equal(order.length,2);
  const scores=order.map(o=>rank(r,125,0,o.law));
  assert.deepEqual(scores.map(points).sort((a,b)=>a-b),[24.91,46.98]);
  for(const o of order)near(sum(o.law),1);
  near(completions([unfinished[0]],79)[0].law[0],1-.996**30);
  const pureOrders=completions(unfinished.map(p=>({...p,rush:[],available:0})),79);
  near(rank(pure,125,0,pureOrders[0].law),23.02997437564);
  near(rank(pure,125,0,pureOrders[1].law),50.1622254276);
});

test('六星只计主池和加急，不计信物。无加急时与独立的旧等待时间递推逐点相等', () => {
  for(const [k,n,w]of [[1,1,79],[2,2,0],[3,2,0],[7,2,37],[9,4,0]]){
    const plans=Array.from({length:n},(_,i)=>({free:0,opening:i?null:w,rush:[]}));
    const a=sixLaw(k,plans), b=dp.orderedSix(k,n,w);
    near(sum(a),1);
    a.forEach((p,i)=>near(p,b[i]??0,1e-11));
    near(dp.rank(a,0,a),50);
  }
  for (const k of [1,2,3,8]) {
    const a=sixLaw(k,[{opening:0,free:0,rush:[],gift120:true}]);
    const b=dp.ordinarySix(k);
    a.forEach((p,i)=>near(p,b[i]??0));
  }
});

test('长记录的频域卷积在强制断开水位和免费额度处，与两段逐格合成一致', () => {
  const first = [release(2, {opening:33, free:10}), release(1), release(0,{goal:2})];
  const second = [release(1, {opening:9, free:20}), release(2), release(1, {limCaps:[1,0]})];
  const {combine} = require('./four_dp');
  for (const mode of ['catalog','limited']) {
    const long = reference({debut:[...first,...second]}, mode);
    const split = combine(reference({debut:first},mode), reference({debut:second},mode), context());
    let error = 0;
    for (let i=0;i<Math.max(long.length,split.length);i++) {
      const x = long[i] ?? [], y = split[i] ?? [];
      for (let j=0;j<Math.max(x.length,y.length);j++) error += Math.abs((x[j]??0)-(y[j]??0));
    }
    near(error, 0, 1e-10);
    near(rank(long, 340, 2), rank(split, 340, 2), 1e-8);
  }
});

test('中间首发达到上限转重构时，10 和 20 抽额度的差值受已抽数量约束', () => {
  // Baselines from advancing both voucher branches separately.
  for (const [cap, score] of [[12,67.04670399935333],[20,64.38577833857192],[30,63.15731253161816]]) {
    const plan = {debut:[release(0,{free:10}),release(0,{cap,cross:0}),release(0)], reprint:[rerun]};
    near(rank(reference(plan,'up'), 180), score, 1e-10);
  }
});
