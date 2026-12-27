'use strict';

const {test} = require('node:test');
const assert = require('node:assert/strict');
const {scoreCharacter, LIMITED, BANNERS} = require('../gacha_rating_app/character_score');
const dp = require('./special_dp');
const {evaluate} = require('./special_pools');

function near(a, b, tol = 1e-8) {
  assert.ok(Number.isFinite(a) && Math.abs(a - b) < tol, String(a) + ' != ' + b);
}
const hit = (at, character = '余烬') => ({at, character});
const one = (i, total, events = [hit(total, LIMITED[i])], extra = {}) =>
  ({seriesId: 'pool' + i, up: LIMITED[i], total, events, ...extra});
const family = (visits, extra = {}) => ({initialPity: 0, completeHistory: true, visits, ...extra});
const run = (visits, extra) => evaluate('reprint', family(visits, extra));
const score = (specialPools, pools = []) => scoreCharacter({initialPity: 0, initialOwned: [],
  completeHistory: true, issues: [], pools, specialPools});
const empty = at => ({at, events: []});
const standard = (i, total, events, rushUsed = false) => ({id: 'normal-' + i, index: i,
  banner: BANNERS[i], up: LIMITED[i], total, events: events.map(e => ({source: 'main', forced: false, ...e})), rushUsed, rushAt: rushUsed ? 30 : null, rush: [], tokens: []});
const split = [one(2, 119, [hit(70)]), one(3, 20), one(2, 1)];
const normal = [one(2, 70), one(3, 70)];

test('预设目标 S1/S6 与独立计算逐点相符，长记录不降级', () => {
  for (const goals of [[1,1,1,1,1,1],[1,1,1,2,2,2]]) {
    const reference = dp.orderedUp(goals);
    near(dp.rank(reference, 0, reference), 50);
    if (goals[5] === 2) {
      near(dp.mean(reference), 750.9054396686311);
      near(dp.rank(reference, 750), 51.23934947849007);
      near(dp.rank(reference, 900), 8.90812740063455);
    }
  }
  const cost = 1440;
  near(dp.rank(dp.orderedUp([3,3,3,3,3,3], 0, cost), cost), 36.4935310383118);
  near(dp.rank(dp.orderedSix(30, 6, 0, cost), cost), 84.47858755236);
});

test('同目标同成本，甲乙 UP 合算相同，六星不同，单系列按真实入场水位', () => {
  const a = run(split), b = run(normal);
  const c = run([one(2, 20), one(3, 120, [hit(70), hit(120, '汤汤')])]);
  for (const r of [a, b, c]) near(r.parts.up.score, 66.9343647742595);
  near(a.parts.characterSix.score, 62.45917276595);
  near(b.parts.characterSix.score, 8.98879441665);
  assert.deepEqual([a.actual.six, a.actual.up, a.actual.forced, a.actual.water], [3, 2, 1, 0]);
  assert.deepEqual(a.actual.visits.map(v => v.opening), [0, 49, 0]);
  assert.deepEqual(a.actual.series.map(s => s.inherited120), [true, false]);
  near(a.actual.series[0].firstUpScore, 17.04814303619);
  near(a.actual.series[1].firstUpScore, 77.54664594703);
  near(run([one(2, 60)]).parts.up.score, 78.78281748472);
  near(run(Array.from({length: 10}, (_, i) => one(i, 60))).parts.up.score, 96.86926882938);
});

test('同池 A 和 B 合并实耗重排。相同均抽不同追潜目标使用各自参照', () => {
  const x = run([one(2, 140, [hit(20, '伊冯'), hit(90), hit(140, '伊冯')])]);
  const y = run([one(2, 140, [hit(70), hit(120, '伊冯'), hit(140, '伊冯')])]);
  near(x.parts.up.score, 69.2917577307);
  near(y.parts.up.score, x.parts.up.score);
  assert.deepEqual([x.actual.series[0].aDraws, y.actual.series[0].bDraws], [20, 20]);
  near(dp.rank(dp.orderedUp([5,5]), 600), 86.75286436654);
});

test('只扣全完成时最后未流转的尾抽，末次 UP 之后的歪六星有自己的结算点', () => {
  const a = run([one(2, 80, [hit(20, '伊冯'), hit(50)])]);
  const u = a.parts.up.details, s = a.parts.characterSix.details;
  assert.deepEqual([u.cost, u.excludedDraws, u.water, s.cost, s.excludedDraws], [20, 60, 30, 50, 30]);
  near(a.parts.up.score, run([one(2, 20)]).parts.up.score);
  const b = run([one(2, 40, [hit(20, '伊冯')]), one(3, 60)]);
  assert.equal(b.parts.up.details.cost, 100);
  assert.equal(b.actual.series[1].opening, 20);
  const c = run([one(2, 40, [hit(20, '伊冯')]), one(3, 60, [hit(60)]), one(2, 10, [hit(1)])]);
  assert.equal(c.parts.up.details.projected, true);
  assert.deepEqual([c.parts.up.details.cost, c.parts.up.details.excludedDraws], [110, 0]);
});

test('多空池不任意选择顺序，只有一个 79 水位，条件分布不能替换成平均成本', () => {
  const visits = [one(2, 119, [hit(46)]), one(3, 6, [])];
  const r = score({reprint: family(visits)});
  const a = r.axes.up;
  assert.equal(a.status, 'range');
  assert.equal(a.score, null);
  const [low, high] = a.details.scoreRange;
  near(low, 24.90922871347);
  near(high, 46.97772140013);
  const f = r.specialPools.reprint.parts.up.details;
  assert.equal(f.water, 79);
  near(f.scenarios[0].expectedRemaining, 72.19870069764);
  assert.equal(f.observed, 0);
  assert.equal(f.excludedDraws, 0);
  near(score({reprint: family(visits, {nextSeriesId:'pool2'})}).axes.up.score, low);
  near(score({reprint: family(visits, {nextSeriesId:'pool3'})}).axes.up.score, high);
  const same = run([one(2, 20, []), one(3, 20, [])]);
  assert.equal(same.parts.up.scoreRange, undefined);
  assert.equal(same.parts.up.details.scenarios.length, 2);
  const orders = dp.completionOrders([1,1], 179, [{id: 'Y', total: 119}, {id: 'T', total: 60}], 49, 0);
  near(orders[0].score, 9.0197537904);
  near(orders[1].score, 13.948720723);
});

test('零 UP 或零六星不虚增产出。零样本不造 50，未解锁或多余批次拒绝', () => {
  const x = score({reprint: family([one(2, 60, [])])});
  for (const key of ['up','characterSix']) {
    const a = x.axes[key];
    assert.equal(a.status, 'scored');
    assert.equal(x.specialPools.reprint.parts[key].details.observed,0);
    assert.equal(x.specialPools.reprint.parts[key].details.projected,key==='up');
  }
  assert.equal(x.axes.characterSix.details.comparison.delta,null);
  near(x.axes.characterSix.details.comparison.noSixProbability,.992**80);
  assert.equal(x.specialPools.reprint.actual.series[0].availableBatches,2);
  near(x.axes.characterSix.score,50*.992**80);
  const z = score({reprint: family([])});
  assert.equal(z.axes.up.score, null);
  assert.match(z.specialPools.reprint.reason, /未提供/);
  assert.throws(() => run([one(2, 30, [], {rushBatches: [empty(29)]})]), /加急/);
  assert.throws(() => run([one(2, 30, [], {rushBatches: [empty(30), empty(30)]})]), /加急/);
});

test('跨期 30、60、90 各解锁一次，同批多六星和加急 UP 不影响强制 120', () => {
  const r = run([one(2, 29, []),
    one(2, 91, [hit(41), hit(91, '伊冯')], {rushBatches: [
      {at: 1, events: [hit(5, '伊冯'), hit(8)]}, empty(31), empty(61)]})]);
  assert.equal(r.actual.series[0].availableBatches, 0);
  assert.deepEqual(r.actual.rush, {draws: 30, up: 1, six: 2});
  assert.deepEqual([r.actual.forced, r.actual.up, r.actual.six, r.actual.total], [1, 1, 2, 120]);
  assert.throws(() => run([one(2, 120, [hit(70), hit(120)])]), /120/);
  assert.throws(() => run([one(2, 80, [])]), /80/);
  assert.throws(() => run([one(2, 70), one(2, 20, [], {progressBefore: 0})]), /进度/);
});

test('240 赠礼只给 UP，非零水位进入下一池，主抽同出 UP 也保留两份', () => {
  const previous = one(2, 200, [hit(80, '伊冯'), hit(150)]);
  const token = one(2, 40, [hit(20)], {gifts: [40]});
  const x = run([previous, token, one(3, 60)]);
  assert.deepEqual([x.actual.gifts, x.actual.six, x.actual.up, x.actual.visits[2].opening], [1, 4, 3, 20]);
  assert.equal(x.parts.up.details.cost, 300);
  near(x.parts.up.score, dp.rank(dp.orderedUp([2,1]), 300));
  near(dp.mean(dp.orderedUp([2,1])), 248.3611390226635);
  near(dp.mean(dp.orderedUp([2])) + dp.mean(dp.orderedUp([1])), 252.65083199730597);
  const stop = run([previous, token]);
  assert.equal(stop.parts.up.details.excludedDraws, 0);
  assert.equal(stop.parts.characterSix.details.excludedDraws, 20);
  const simultaneous = run([previous, {...token, events: [hit(20), hit(40, '伊冯')]}]);
  assert.deepEqual([simultaneous.actual.six, simultaneous.actual.up, simultaneous.actual.water], [4, 3, 0]);
  assert.throws(() => run([previous, {...token, gifts: [39]}]), /赠礼/);
});

test('混算直接比较总目标的成本分布，未完成系列在残余中占位', () => {
  const pools = [standard(0, 30, [hit(30, '莱万汀')])];
  const x = score({reprint: family([one(2,119,[hit(46)]),one(3,6,[])])}, pools);
  const {debut, reprint, mixed} = x.fourScores.views;
  assert.equal(debut.up.status,'scored');
  assert.equal(reprint.up.status,'range');
  assert.equal(mixed.up.status,'range');
  assert.equal(mixed.up.details.cost,145);
  assert.equal(mixed.up.details.observed,1);
  assert.equal(mixed.up.details.projected,true);
  assert.deepEqual(mixed.up.details.pending,['pool2','pool3']);
  assert.notDeepEqual(mixed.up.details.scoreRange,reprint.up.details.scoreRange);
  assert.equal(mixed.up.details.groupWeights,undefined);
  assert.deepEqual(x.axes.characterSix.details.groupOutputs,{debut:1,reprint:1});
  assert.equal(x.axes.characterSix.details.comparison.actual,145/2);
  assert.equal(mixed.up.details.comparison.delta,null);
  assert.ok(mixed.up.details.comparison.deltaRange[1]>mixed.up.details.comparison.deltaRange[0]);
});

test('首发和重构同角色不串保底或免费券，加急全部并入实际池型', () => {
  const regular = Array.from({length: 10}, (_, i) => standard(i, 30, [hit(30, LIMITED[i])], true));
  const base = score({}, regular);
  const visits = [one(2, 90, [hit(70), hit(90, '伊冯')], {rushBatches: [empty(30), empty(60), empty(90)]})];
  const x = score({reprint: family(visits)}, regular);
  assert.deepEqual(x.fourScores.views.debut.catalog,base.axes.limited);
  assert.deepEqual(x.axes.five, base.axes.five);
  assert.deepEqual(x.actual, base.actual);
  assert.equal(x.specialPools.reprint.parts.up.details.cost, 90);
  assert.equal(x.axes.up.details.observed,11);
  const d = x.axes.characterSix.details;
  assert.equal(d.groupWeights,undefined);
  near(d.comparison.actual,(10*20+90)/12);
  assert.deepEqual(d.groupOutputs, {debut:10,reprint:2});
  assert.equal(d.groups.debut[0].details.rush+d.groups.reprint[0].details.rush,130);
  near(d.comparison.expectedCost,x.axes.up.details.comparison.expected);
  assert.equal(d.method,'joint-six-mean');
  const a = score({reprint: family([one(0, 40)])}, [standard(0, 80, [hit(70)])]);
  assert.equal(a.actual.endPity,10);
  assert.equal(a.actual.paid,70);
  assert.equal(a.specialPools.reprint.actual.opening,0);
  assert.equal(a.specialPools.reprint.actual.forced,0);
  assert.equal(a.specialPools.reprint.parts.up.details.cost,40);
  assert.equal(a.axes.up.details.cost,110);
  near(a.axes.up.score,34.78148512169);
});

test('庆典 120、240 固定赠礼独立于同抽随机六星，常驻和新手仅进六星', () => {
  const celebration = family([{total: 240, events: [hit(70,'骏卫'), hit(140,'艾尔黛拉'), hit(220,'骏卫')], gifts: [120, 240],
    rushBatches: [{at: 30, events: [hit(10, '洁尔佩塔')]}]}]);
  const x = score({celebration});
  const a = x.specialPools.celebration.actual;
  assert.deepEqual([a.six, a.naturalUp, a.forced, a.gifts, a.up, a.water], [3,0,0,2,2,20]);
  assert.equal(x.axes.up.details.observed,3);
  assert.deepEqual(x.axes.characterSix.details.groupOutputs, {celebration:4});
  assert.equal(x.specialPools.celebration.parts.characterSix.details.observed,4);
  assert.equal(x.specialPools.celebration.parts.characterSix.details.cost,240);
  const y = score({celebration, standard: family([{total: 209, events: [hit(65),hit(135),hit(206)]}]),
    beginner: family([{total: 40, events: [hit(40)]}])});
  assert.deepEqual(x.axes.up, y.axes.up);
  assert.deepEqual(y.axes.characterSix.details.groupOutputs,
    {celebration:4, standard:3, beginner:1});
  assert.equal(y.specialPools.standard.parts.characterSix.details.excludedDraws, 0);
  // One beginner gold can be the 40th guarantee or one ordinary hit before that.
  near(y.specialPools.beginner.parts.characterSix.score, 50 * .992 ** 39 * (1+39*.008));
  near(y.axes.characterSix.details.comparison.actual,(240+209+40)/8);
  const z = evaluate('celebration', family([{total: 120, events: [hit(70,'骏卫'),hit(120,'莱万汀')]}]));
  assert.deepEqual([z.actual.six,z.actual.up,z.actual.gifts,z.actual.forced], [2,2,1,0]);
  const base = score({standard: family([{total: 80, events: [hit(80)]}])});
  assert.equal(base.axes.up.score, null);
  assert.equal(base.axes.five.score, null);
  assert.equal(base.axes.limited.score, null);
});

test('冲突仅隔离对应新池，不覆盖旧轴错误，不改原数据', () => {
  const invalid = family([one(2, 120, [hit(70)])]);
  const good = family([{total: 40, events: [hit(40)]}]);
  const original = {reprint: invalid, beginner: good};
  const copy = structuredClone(original);
  const x = score(original);
  assert.deepEqual(copy, original);
  assert.match(x.specialPools.reprint.reason, /120/);
  assert.equal(x.axes.up.score, null);
  assert.equal(x.axes.characterSix.details.groupOutputs.beginner, 1);
  const bad = scoreCharacter({pools: [], issues: [{severity:'error', axes:['up'], message:'身份冲突'}],
    specialPools: {reprint: family(normal)}});
  assert.equal(bad.axes.up.score, null);
  assert.equal(bad.axes.characterSix.status, 'scored');
});
