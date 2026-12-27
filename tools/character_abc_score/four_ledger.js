'use strict';

const celebrationModel = require('./celebration_joint');
const {LIMITED, BANNERS} = require('../gacha_rating_app/character_ledger');
const {RULES, InputError, NAMES} = require('./special_pools');

function start(kind, opening) {
  return {kind, opening, water: opening, total: 0, paid: 0, six: 0, up: 0, gifts: 0, rushDraws: 0,
    lastSix: 0, lastUp: 0, lastSwitch: 0, items: [], off: []};
}
function item(id, name, up, opening, off, rule) {
  return {id, name, up, opening, off, rush: rule.rush, total: 0, paid: 0, six: 0, copies: 0,
    first: null, mainFirst: null, gifts: 0, rushSix: 0, rushUp: 0, newCaps: [], limCaps: []};
}
function openingEvent(flow, p, seq, supplement) {
  p.start = seq;
  flow.push({p, seq, type: 'open', supplement});
}
function record(flow, line, p, at, name, type, seq) {
  const token = type === 'token', rush = type === 'rush';
  const isUp = token || (line.kind === 'celebration' ? NAMES.includes(name) : name === p.up);
  const pos = line.total + at;
  const n = p.total + at;
  if (p.hits) p.hits.push({n,name,type,seq});
  if (!token) {
    line.six++;
    p.six++;
    p.rushSix += Number(rush);
    line.lastSix = Math.max(line.lastSix, pos);
  } else {
    line.gifts++;
    p.gifts++;
  }
  if (isUp) {
    line.up++;
    p.copies++;
    p.rushUp += Number(rush);
    p.lastUp = Math.max(p.lastUp ?? 0, n);
    p.first = Math.min(p.first ?? Infinity, n);
    if (type === 'main') p.mainFirst ??= n;
    line.lastUp = Math.max(line.lastUp, pos);
  }
  flow.push({seq, type, p, line, name, isUp, n, pos});
}
function poolClock(input, index, ordered) {
  return (t, rushIndex = null) => {
    if (ordered) return rushIndex == null ? input.mainSeq[t - 1] :
      input.rushSeq?.[rushIndex] ?? input.mainSeq[t - 1] + (rushIndex + 1) / 100;
    return (input.order ?? index) * 100000 + t + (rushIndex == null ? 0 : (rushIndex + 1) / 100);
  };
}

function debutLine(recordData, prepared, flow, ordered) {
  if (!prepared) return null;
  const line = start('debut', prepared.initialPity);
  let previous;
  for (const [i, raw] of prepared.pools.entries()) {
    const input = recordData.pools[i];
    if (!raw.carry) line.water = raw.openingPity;
    if (!raw.total) continue;
    const p = item(raw.id, BANNERS[raw.index], LIMITED[raw.index], line.water,
      raw.off.map(id => LIMITED[id]), RULES.debut);
    const clock = poolClock(input, i, ordered);
    p.reset = !raw.carry || !previous;
    const adjacent = !p.reset && previous.index + 1 === raw.index;
    const standard = adjacent && previous.total >= 60 ? 20 : 10;
    // A recorded normal allowance is evidence of what the player used.
    // The reference must still earn the next voucher on its own path.
    const transferred = !p.reset && input.freeAllowance === 20 && previous.total >= 60;
    const inherit = transferred || adjacent && (input.freeAllowance == null || input.freeAllowance === standard);
    p.free = inherit ? null : input.freeAllowance ?? (input.freeDrawPositions != null &&
      input.freeDrawPositions.length < input.total ? input.freeDrawPositions.length : standard);
    p.allowance = input.freeAllowance ?? p.free ?? standard;
    p.paidPrefix = raw.paidPrefix;
    line.lastSwitch = line.total;
    line.items.push(p);
    openingEvent(flow, p, clock(1), input.interruptionCatalog?.ownedSixStars);
    for (const [j, hit] of raw.events.entries()) {
      record(flow, line, p, hit.at, LIMITED[hit.id] ?? input.events[j].character,
        'main', clock(hit.at));
    }
    if (raw.rushAt != null) {
      line.rushDraws += 10;
      raw.rush.forEach((id, j) => record(flow, line, p, raw.rushAt,
        LIMITED[id] ?? input.rush[j].character, 'rush', clock(raw.rushAt, j)));
    }
    // Each fixed token supplies a copy, including on a simultaneous gold.
    // Its contribution to potential is applied once at the node.
    for (let at = 240; at <= raw.total; at += 240) record(flow, line, p, at, p.up, 'token', clock(at));
    p.total = raw.total;
    p.paid = raw.paidPrefix[p.total];
    line.total += p.total;
    line.paid += p.paid;
    line.water = raw.events.length ? p.total - raw.events.at(-1).at : line.water + p.total;
    previous = raw;
  }
  return line.total ? line : null;
}

function extraLine(data, source, flow, ordered) {
  if (!data) return null;
  const rule = RULES[data.rule], reprint = data.rule === 'reprint';
  const line = start(data.rule, data.opening);
  const map = new Map();
  for (const s of data.series) {
    const p = item(s.id, s.id, s.up, s.opening, reprint ? rule.offLimited : [], rule);
    if (!reprint) p.hits = [];
    p.available = s.availableBatches ?? 0;
    p.inherited120 = s.inherited120;
    map.set(s.id, p);
    line.items.push(p);
  }
  let previous;
  for (const [i, v] of source.visits.entries()) {
    const p = map.get(reprint ? v.seriesId : data.rule);
    if (!p || !v.total && !v.rushBatches?.length) continue;
    const clock = poolClock(v, (reprint ? 100 : 1200) + i, ordered);
    if (!p.total) openingEvent(flow, p, clock(1));
    if (v.total && p !== previous) line.lastSwitch = line.total;
    if (v.total) previous = p;
    for (const hit of v.events) record(flow, line, p, hit.at, hit.character, 'main', clock(hit.at));
    for (const batch of v.rushBatches ?? []) {
      line.rushDraws += 10;
      batch.events.forEach((h, j) => record(flow, line, p, batch.at, h.character, 'rush',
        ordered ? h.seq ?? batch.seq + j / 100 : clock(batch.at, j)));
    }
    for (let at = 1; at <= v.total; at++) {
      if ((p.total + at) % 240 === 0 || rule.gift120 && p.total + at === 120)
        record(flow, line, p, at, p.up, 'token', clock(at));
    }
    line.total += v.total;
    line.paid += v.total;
    p.total += v.total;
    p.paid += v.total;
  }
  if (!reprint) {
    const p = line.items[0];
    p.freeDrawPositions = data.freeDrawPositions;
    const free = new Set(p.freeDrawPositions);
    p.paidPrefix = [0];
    for (let t=1; t<=p.total; t++) p.paidPrefix[t] = p.paidPrefix[t-1] + Number(!free.has(t));
    p.paid = line.paid = p.paidPrefix[p.total];
  }
  line.water = data.water;
  return line;
}

// Ownership is shared; pity and vouchers never cross between families.
// Freeze the candidates for the reference at opening. Re-read capacities
// before each actual off-target gold, including the second gold in a batch.
function collection(recordData, flow) {
  const copies = new Map();
  const own = name => copies.set(name, Math.max(1, copies.get(name) ?? 0));
  for (const name of recordData.initialOwned ?? []) own(name);
  for (const [name, value] of Object.entries(recordData.initialCopies ?? {})) {
    if (!LIMITED.includes(name) || !Number.isSafeInteger(value) || value < 0 ||
        (value === 0 && copies.has(name))) throw new InputError('期初限定持有份数有冲突');
    copies.set(name, value);
  }
  const left = name => Math.max(0, 6 - (copies.get(name) ?? 0));
  const priority = {open: 0, main: 1, token: 2, rush: 3};
  flow.sort((a, b) => a.seq - b.seq || priority[a.type] - priority[b.type]);
  for (const [order, {type, p, supplement, line, name, isUp, pos, n}] of flow.entries()) {
    if (type === 'open') {
      for (const x of supplement ?? []) own(x);
      if (p.hits) celebrationModel.prepare(p, NAMES.map(name => copies.get(name) ?? 0));
      p.newCaps = p.off.map(x => Number(!copies.get(x)));
      p.limCaps = p.off.map(left);
      p.kNew = p.newCaps.reduce((a, b) => a + b, 0);
      p.kNonMax = p.limCaps.filter(Boolean).length;
      continue;
    }
    if (p.hits && type === 'token') {
      const i = n === 120 ? p.allocation.selector : p.allocation.tokens[n/240-1];
      if (NAMES[i]) copies.set(NAMES[i], (copies.get(NAMES[i]) ?? 0) + 1);
      continue;
    }
    if (!isUp) {
      const limited = p.off.includes(name);
      line.off.push({id: p.id, pool: p.name, at: n, pos, source: type, name, order,
        kNonMax: p.off.filter(left).length, kNew: p.off.filter(x => !copies.get(x)).length,
        limited: limited && left(name) > 0, new: limited && !copies.get(name),
        overflow: limited && left(name) === 0});
    }
    if (LIMITED.includes(name)) copies.set(name, (copies.get(name) ?? 0) + 1);
  }
}

function account(recordData, prepared, special) {
  const flow = [], visits = recordData.specialPools?.reprint?.visits ?? [];
  const festival = recordData.specialPools?.celebration?.visits ?? [];
  const both = [prepared?.pools?.length, special.reprint?.actual, special.celebration?.actual].filter(Boolean).length>1;
  const inputs = [...(recordData.pools ?? []), ...(special.reprint?.actual ? visits : []),
    ...(special.celebration?.actual ? festival : [])].filter(v => v.total);
  const ordered = both && inputs.every(v => Array.isArray(v.mainSeq) && v.mainSeq.length === v.total &&
    v.mainSeq.every((n, i) => Number.isSafeInteger(n) && n > (v.mainSeq[i - 1] ?? 0)));
  const debut = debutLine(recordData, prepared, flow, ordered);
  const reprint = extraLine(special.reprint?.actual, recordData.specialPools?.reprint, flow, ordered);
  const celebration = extraLine(special.celebration?.actual, recordData.specialPools?.celebration, flow, ordered);
  collection(recordData, flow);
  const assumedOrder = both && !ordered && !inputs.every(v => Number.isFinite(v.order));
  const uncounted = (recordData.initialOwned ?? []).some(name => LIMITED.includes(name) &&
    recordData.initialCopies?.[name] == null);
  const partial = Boolean(debut && (!prepared.includeNew || recordData.completeHistory !== true || uncounted) ||
    assumedOrder || special.reprint?.reason || special.celebration?.reason || (celebration && uncounted));
  return {debut, reprint, celebration, assumedOrder, partial};
}

// The final unspent tail belongs to its own line. Strip main and paid
// separately, since a short tail can consist partly of free draws.
function settlement(line, axis, pending = false) {
  const six = axis === 'six';
  const n = six ? line.lastSix : line.lastUp;
  const end = !n || pending ? line.total : Math.max(n, six ? 0 : line.lastSwitch);
  let left = end, paid = 0;
  for (const p of line.items) {
    const used = Math.min(p.total, left);
    paid += p.paidPrefix ? p.paidPrefix[used] : used;
    left -= used;
  }
  return {kind: line.kind, main: line.total, paid: line.paid, rush: line.rushDraws,
    observed: six ? line.six : line.up, settled: end, cost: paid,
    excludedDraws: line.total - end, excludedPaid: line.paid - paid, water: line.water};
}

function planFor(accountData, scope) {
  const debut = scope === 'reprint' ? null : accountData.debut;
  const reprint = scope === 'debut' ? null : accountData.reprint;
  const plan = {debut: [], reprint: [], opening: reprint?.opening ?? 0};
  const pending = [], routes = [], lines = [], events = [];
  const reruns = reprint?.items ?? [];
  for (const p of reruns) {
    plan.reprint.push({goal: Math.max(1, p.copies), rush: p.rush, newCaps: p.newCaps, limCaps: p.limCaps});
    if (!p.copies) pending.push({id: p.id, goal: 1, progress: p.total, available: p.available, rush: p.rush});
  }
  for (const p of debut?.items ?? []) {
    const d = {goal: Math.max(1, p.copies), rush: p.rush, opening: p.reset ? p.opening : null,
      free: p.free, newCaps: p.newCaps, limCaps: p.limCaps};
    if (!p.copies) {
      d.cap = p.total;
      let index = reruns.findIndex(q => q.up === p.up && q.start > p.start);
      if (index < 0) {
        index = plan.reprint.length;
        plan.reprint.push({goal: 1, rush: RULES.reprint.rush});
        pending.push({id: '待重构·' + p.up, goal: 1, progress: 0, rush: RULES.reprint.rush});
      }
      d.cross = index;
      routes.push({up: p.up, cap: p.total, reprint: reruns[index]?.id ?? null,
        progress: reruns[index]?.total ?? 0, projected: !reruns[index]?.copies});
    }
    plan.debut.push(d);
  }
  for (const line of [debut, reprint]) {
    if (!line) continue;
    const open = line === reprint ? pending.length > 0 : routes.some(r => r.projected);
    const s = settlement(line, 'up', open);
    // A final capped debut without an UP is itself a spent budget.
    if (line === debut && !line.items.at(-1).copies) {
      s.settled = line.total;
      s.cost = line.paid;
      s.excludedDraws = s.excludedPaid = 0;
    }
    lines.push(s);
    for (const e of line.off) events.push({...e, family: line.kind, settled: e.pos <= s.settled});
  }
  events.sort((a,b) => a.order - b.order);
  const settled = events.filter(e => e.settled);
  return {plan, pending, routes, lines, events, water: reprint?.water ?? 0,
    newCount: settled.filter(e => e.new).length, limCount: settled.filter(e => e.limited).length,
    cost: lines.reduce((x, s) => x + s.cost, 0), observed: lines.reduce((x, s) => x + s.observed, 0)};
}

function poolRows(line) {
  return line.items.map(p => ({id: p.id, name: p.name, up: p.up, family: line.kind, opening: p.opening,
    main: p.total, paid: p.paid, six: p.six, copies: p.effective ?? p.copies, gifts: p.gifts,
    rushSix: p.rushSix, rushUp: p.rushUp, kNew: p.kNew, kNonMax: p.kNonMax,
    aDraws: p.mainFirst ?? p.total, bDraws: p.total - (p.mainFirst ?? p.total),
    off: p.off, newCaps: p.newCaps, limCaps: p.limCaps, inherited120: !!p.inherited120}));
}

module.exports = {account, settlement, planFor, poolRows};
