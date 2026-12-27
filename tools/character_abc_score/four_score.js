'use strict';

const dp = require('./special_dp');
const {InputError, replay, LABELS} = require('./special_pools');
const {costComparison, sixComparison} = require('./four_expectation');
const {planForSix, fixedCounts, appendCounts} = require('./six_joint');
const celebrationModel = require('./celebration_joint');
const {ONE, budget} = require('./four_kernel');
const {account, planFor, poolRows} = require('./four_ledger');
const {context, rank, scoreReference: reference, completions, conditional, VALUE,
  combine, products, checked: checkLaw, cachedLaw} = require('./four_dp');

const fail = reason => ({score: null, status: 'unscored', reason});
function guarded(fn, onError) {
  try { return fn(); }
  catch (error) {
    if (!(error instanceof InputError || error instanceof dp.ModelLimit)) throw error;
    return onError(error.message);
  }
}

function families(record, warnings) {
  const special = {};
  for (const [family, label] of Object.entries(LABELS)) {
    const source = record.specialPools?.[family];
    if (!source) continue;
    special[family] = guarded(() => {
      const actual = replay(family, source);
      const expected = dp.exposure(actual.visits, actual.opening, family);
      expected.up += actual.rush.draws * .004;
      expected.six += actual.rush.draws * .008;
      const parts = {};
      return {actual, expected, parts, errors: {}};
    }, reason => {
      warnings.add(label + '未合入，' + reason);
      return {reason};
    });
  }
  return special;
}

function exposure(line) {
  let six = .008 * line.rushDraws, up = .004 * line.rushDraws;
  for (const p of line.items) {
    const value = dp.exposure([{id: p.id, prior: 0, total: p.total}], p.opening, 'reprint');
    six += value.six;
    up += value.up;
  }
  return {six, up};
}

function costAxis(metric, law, info, count, residuals) {
  const scenarios = residuals.map(({first, order, law: remaining, expectedRemaining}) => ({
    first, order, expectedRemaining, score: rank(law, info.cost, count, remaining, metric === 'up' ? 0 : VALUE),
  }));
  const scores = scenarios.map(s => s.score);
  const lo = Math.min(...scores), hi = Math.max(...scores);
  const details = {method: 'joint-paid-copy-cost', metric, observed: info.observed, cost: info.cost,
    creditCount: count, projected: !!info.pending.length, scenarios, lines: info.lines,
    pending: info.pending.map(p => p.id), excludedDraws: info.lines.reduce((v, l) => v + l.excludedDraws, 0)};
  if (metric === 'up' || metric === 'catalog') {
    details.comparison = costComparison(metric,law,info.cost,count,
      scenarios.map(s => s.expectedRemaining ?? 0),details.projected);
  }
  if (hi - lo > 1e-9) return {score: null, status: 'range', reason: '待补完顺序未定',
    details: {...details, scoreRange: [lo, hi]}};
  return {score: lo, status: 'scored', details};
}

// A celebration contributes an independent paid-cost law to both primary
// cost views. Its gifts and random UPs have no off-limited credit column.
function costView(data, scope, nextId, ctx, festival = null) {
  const isolated = scope === 'celebration';
  const info = planFor(isolated ? {} : data, scope);
  const {plan, events, routes, lines, pending, water} = info;
  const include = !!festival?.up;
  if (!lines.length && !include) return {};
  const active = include ? {...info,
    lines: [...lines,festival.line],
    observed: info.observed+festival.line.observed, cost: info.cost+festival.line.cost,
    pending: festival.pending ? [...pending, {id:'庆典',progress:festival.line.main}] : pending} : info;
  const view = {lines:active.lines, routes, events,
    pending: active.pending.map(p => ({id:p.id, progress:p.progress})),
    offLimited:{limCount:conditional(events,'limited'), newCount:conditional(events,'new')}};
  const orders = guarded(() => completions(pending, water, scope==='debut'||isolated ? null : nextId, ctx), fail);
  if (!Array.isArray(orders)) return {...view,up:orders,catalog:orders,limited:orders};
  const actual = include && festival.pending ? orders.map(o=>({...o,
    order:[...o.order,'庆典'], law:combine([o.law],[festival.remaining],ctx)[0],
    expectedRemaining:o.expectedRemaining+festival.expectedRemaining})) : orders;
  const joint = law => include ? checkLaw(products([[law,festival.up]],ctx)) : law;
  const pools = [...plan.debut,...plan.reprint];
  const base = mode => pools.length ? reference(plan,mode,ctx) : [ONE];
  // Keep the UP marginal completely independent of changes in New credits.
  const up = guarded(()=>joint(base('up')),fail);
  view.up = Array.isArray(up) ? costAxis('up',up,active,0,actual) : up;
  const catalog = pools.some(p=>p.newCaps?.some(Boolean)) ?
    guarded(()=>joint(base('catalog')),fail) : up;
  view.catalog = Array.isArray(catalog) ? costAxis('catalog',catalog,active,info.newCount,actual) : catalog;
  if (pools.length) view.limited = guarded(()=>{
    const same=pools.every(p=>String(p.newCaps??[])===String(p.limCaps??[]));
    const law=!include && same && Array.isArray(catalog) ? catalog : base('limited');
    return costAxis('limited',law,info,info.limCount,orders);
  },fail);
  return view;
}

function asPart(axis, weight, extra = {}) {
  if (!axis?.details) return null;
  return {score: axis.score, weight, details: {...axis.details, ...extra},
    ...(axis.details.scoreRange ? {scoreRange: axis.details.scoreRange} : {})};
}

function sixView(data, special, scope, festival, ctx, groups = {}) {
  const mixed = scope === 'mixed';
  const use = name => mixed || scope === name;
  const regular = use('debut') && data.debut || use('reprint') && data.reprint;
  const lines = [];
  for (const kind of ['debut','reprint','celebration','standard','beginner']) {
    if (!use(kind)) continue;
    const line = data[kind] ?? special[kind]?.actual;
    if (!line) continue;
    lines.push({kind,main:line.total,paid:line.paid,observed:line.six,water:line.water,
      rush:line.rushDraws??0,settled:line.total,cost:line.paid,excludedDraws:0,excludedPaid:0});
  }
  if (!lines.length) return fail('没有可评分的角色抽卡样本');
  const cost = lines.reduce((n,e)=>n+e.cost,0);
  const observed = lines.reduce((n,e)=>n+e.observed,0);
  const groupOutputs = Object.fromEntries(lines.map(e=>[e.kind,e.observed]));
  const details = {method:'joint-six-mean', metric:'six', cost, observed, lines,
    excludedDraws:0, excludedOpeningSegments:[], projected:false, groupOutputs, groups,
    main:lines.reduce((n,e)=>n+e.main,0), rush:lines.reduce((n,e)=>n+e.rush,0)};
  ctx.spend = budget();
  let law = regular ? reference(planForSix(data,scope),'six',ctx) : [ONE];
  if (use('celebration') && data.celebration) {
    if (!festival) throw new dp.ModelLimit('庆典参照暂不可用');
    const extra=festival.six();
    law = regular ? checkLaw(products([[law,extra]],ctx)) : extra;
  }
  let fixed=0;
  for (const kind of ['standard','beginner']) {
    const n = use(kind) && special[kind]?.actual?.total;
    if (!n) continue;
    fixed+=n;
    const counts=cachedLaw(JSON.stringify(['fixed',kind,n]),()=>
      [fixedCounts(n,kind==='beginner',ctx.spend)])[0];
    law=appendCounts(law,counts,ctx.spend);
  }
  const {score,comparison} = sixComparison(checkLaw(law),cost,observed,fixed);
  details.comparison=comparison;
  return {score,status:'scored',details};
}

function annotateReruns(data, item, ctx) {
  for (const [i, p] of data.reprint.items.entries()) {
    const s = item.actual.series[i];
    s.aDraws = s.firstUp ?? s.total;
    s.bDraws = s.total - s.aDraws;
    s.firstCopy = p.first;
    s.rushUp = p.rushUp;
    s.rushSix = p.rushSix;
    if (p.first) {
      const law = reference({reprint: [{goal: 1, rush: p.rush}], opening: s.opening}, 'up', ctx);
      s.firstUpScore = rank(law, p.first);
    }
  }
}

function scoreFour(record, prepared, checked, version) {
  const warnings = new Set((checked.warnings ?? []).filter(w => !w.startsWith('期初持有限定未知')));
  const special = families(record, warnings);
  const data = account(record, prepared, special);
  if (data.partial) warnings.add('New 与溢出按当前已导入流水判定');
  if (data.assumedOrder) warnings.add('缺少跨池逐抽顺序，按常规、重构、庆典顺序判定持有');
  const ctx = context(), views = {}, lines = {}, groups = {};
  const festival = data.celebration && guarded(()=>celebrationModel.model(data.celebration,ctx),reason=>{
    special.celebration.errors.up=reason;
    warnings.add('庆典参照不可用，'+reason);
    return null;
  });
  const next = record.specialPools?.reprint?.nextSeriesId;
  for (const kind of ['debut','reprint','celebration','standard','beginner']) {
    const line = data[kind], entry = special[kind];
    if (!line && !entry?.actual) continue;
    const expected = entry?.expected ?? exposure(line);
    const hold = (axis, message) => {
      warnings.add((LABELS[kind] ?? '常规') + (axis === 'up' ? ' UP' : '六星') + '未合入，' + message);
      if (entry) entry.errors[axis] = message;
      return fail(message);
    };
    const own = guarded(()=>sixView(data,special,kind,festival,ctx),reason=>hold('characterSix',reason));
    const part = asPart(own,expected.six);
    if (part) {
      groups[kind] = [part];
      if (entry) entry.parts.characterSix=part;
    }
    if (!line) continue;
    lines[kind] = {expected, rows:poolRows(line)};
    const v = views[kind] = costView(data,kind,next,ctx,kind==='celebration'?festival:null);
    v.characterSix=own;
    if (kind==='celebration' && festival) {
      Object.assign(entry.actual,{effectiveUp:festival.line.observed,overflow:festival.line.overflow,
        owned:festival.line.owned,allocation:festival.line.allocation});
    }
    if (entry && v.up) {
      const u = asPart(v.up,expected.up,{...v.lines[0],gifts:line.gifts,forced:entry.actual.forced});
      if (u) entry.parts.up=u;
      else hold('up',v.up.reason);
    }
    if (kind==='reprint') annotateReruns(data,entry,ctx);
  }
  const mixed = (data.debut && data.reprint || festival?.up && (data.debut || data.reprint)) ?
    costView(data,'mixed',next,ctx,festival) :
    {...(views.debut ?? views.reprint ?? views.celebration)};
  const axes = {...checked.axes};
  const noData = fail('缺少可用的角色 UP 目标');
  mixed.characterSix = guarded(()=>sixView(data,special,'mixed',festival,ctx,groups),fail);
  views.mixed = mixed;
  const allowed = key => checked.axes[key]?.status === 'scored' ||
    ['没有有效评分方差', '没有可评分的角色抽卡样本'].includes(checked.axes[key]?.reason);
  for (const v of Object.values(views)) {
    if (!allowed('up')) {
      v.up = checked.axes.up;
    }
    if (!allowed('limited')) {
      v.catalog = v.limited = checked.axes.limited;
      delete v.offLimited;
      delete v.events;
    }
    if (!allowed('characterSix')) v.characterSix = checked.axes.characterSix;
  }
  axes.up = mixed.up ?? noData;
  axes.limited = mixed.catalog ?? noData; // Stable wire slot; the UI calls this 图鉴.
  axes.characterSix = mixed.characterSix;
  for (const key of ['up', 'catalog', 'limited', 'characterSix']) {
    if (mixed[key]?.status === 'unscored') warnings.add(mixed[key].reason);
  }
  const fourScores = {value: VALUE / 1000, partial: data.partial, assumedOrder: data.assumedOrder,
    lines, views, method: 'joint-paid-copy-cost'};
  const coverage = {...checked.coverage, ownershipMode: data.partial ? 'imported-history-only' : 'chronological'};
  const result = {...checked, coverage, version, warnings: [...warnings], axes, fourScores, specialPools: special};
  if (data.debut) {
    const line = data.debut;
    result.actual = {main: line.total, paid: line.paid, endPity: line.water, up: line.up,
      gifts: line.gifts, six: line.six, rushDraws: line.rushDraws, pools: lines.debut.rows};
  }
  return result;
}

module.exports = {scoreFour};
