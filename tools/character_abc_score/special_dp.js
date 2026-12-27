'use strict';

// Integer cost laws. Index t is the number of MAIN draws. Truncated laws
// retain their original mass: above the comparison horizon all paths win
// the same comparison and must never be renormalized back into the prefix.
const {sixWait} = require('../gacha_rating_app/character_result_math');
const H = Float64Array.from({length: 80}, (_, w) => sixWait(w)[0].p);
const ONE = Float64Array.of(1);
const zeros = n => new Float64Array(n);
const sum = p => p.reduce((acc, x) => acc + x, 0);
const mean = p => p.reduce((acc, x, i) => acc + i * x, 0);
class ModelLimit extends Error {}

// Per evaluation, including all possible completion orders. Fail explicitly
// on pathological input instead of blocking the other independent axes.
function workBudget() {
  let remaining = 1_600_000_000;
  return n => {
    remaining -= n;
    if (remaining < 0) throw new ModelLimit('参照分布超过本地计算上限');
  };
}
function checkMass(p) {
  if (Math.abs(sum(p) - 1) > 2e-9) throw new Error('目标分布总概率异常');
  return p;
}
function addProduct(out, a, b, spend) {
  spend?.(a.length * b.length);
  for (let i = 0; i < a.length && i < out.length; i++) {
    if (!a[i]) continue;
    const end = Math.min(b.length, out.length - i);
    for (let j = 0; j < end; j++) out[i + j] += a[i] * b[j];
  }
}
function product(a, b, spend, cap = Infinity) {
  const out = zeros(Math.min(cap + 1, a.length + b.length - 1));
  addProduct(out, a, b, spend);
  return out;
}
function rank(reference, cost, residual = ONE) {
  // P(reference costs more) + half the ties, averaged over EACH possible
  // completion time. Using the mean remaining time as a point changes ranks.
  let lower = 0, points = 0;
  for (let t = 0; t < cost + residual.length; t++) {
    const p = reference[t] || 0;
    if (t >= cost) points += residual[t - cost] * (1 - lower - .5 * p);
    lower += p;
  }
  return Math.min(100, Math.max(0, 100 * points));
}

function firstUp(progress, opening) {
  // Conditional on no main UP in this series yet. Its 120-clock is local,
  // whereas the next six starts at the account's single shared water level.
  const size = 120 - progress;
  const out = zeros(size + 1);
  let a = zeros(80), b = zeros(80);
  a[opening] = 1;
  for (let t = 1; t < size; t++) {
    b.fill(0);
    let gold = 0;
    for (let w = 0; w < 80; w++) {
      gold += a[w] * H[w];
      if (w < 79) b[w + 1] = a[w] * (1 - H[w]);
    }
    out[t] = b[0] = .5 * gold;
    [a, b] = [b, a];
  }
  out[size] = sum(a);
  return checkMass(out);
}

// A single ordered target: stop time jointly with nonzero exit water.
// Only a gift can complete the target without the underlying draw being gold.
function upKernel(goal, incoming, cap, spend, giftAt120 = false) {
  const horizon = Math.max(120, 240 * (goal - 1));
  const size = Math.min(cap, horizon);
  spend(80 * goal * size);
  const reset = zeros(size + 1);
  const carry = [];
  let a = zeros(goal * 80), b = zeros(goal * 80);
  a.set(incoming);
  for (let t = 1; t <= size; t++) {
    const reward = t % 240 === 0 || (giftAt120 && t === 120) ? 1 : 0;
    const retained = reward ? zeros(80) : null;
    b.fill(0);
    for (let k = 0; k < goal; k++) {
      const force = !giftAt120 && t === 120 && k === 0;
      const next = k + reward;
      let up = 0, off = 0;
      for (let w = 0; w < 80; w++) {
        const mass = a[80 * k + w];
        if (!mass) continue;
        if (force) { up += mass; continue; }
        const half = .5 * H[w] * mass;
        up += half;
        off += half;
        if (w < 79) {
          const miss = (1 - H[w]) * mass;
          if (next >= goal) retained[w + 1] += miss;
          else b[80 * next + w + 1] += miss;
        }
      }
      if (next >= goal) reset[t] += off;
      else b[80 * next] += off;
      if (next + 1 >= goal) reset[t] += up;
      else b[80 * (next + 1)] += up;
    }
    if (retained) carry.push({at: t, water: retained});
    [a, b] = [b, a];
  }
  return {reset, carry};
}

// Nonzero water is possible ONLY at token stops. Consecutive token stops
// shift an earlier reset-time distribution by fixed multiples of 240.
// Retain that distribution by reference and combine its incoming water
// vectors linearly BEFORE running the next kernel. No independence assumption.
function orderedUp(goals, opening = 0, cap = Infinity, giftAt120 = false) {
  const spend = workBudget();
  const start = zeros(80);
  start[opening] = 1;
  let states = new Map([[ONE, new Map([[0, start]])]]);
  let reset = ONE;
  for (const [index, goal] of goals.entries()) {
    const last = index === goals.length - 1;
    const span = Math.max(120, 240 * (goal - 1));
    const next = new Map();
    reset = zeros(Math.min(cap + 1, reset.length + span));
    for (const [prefix, shifts] of states) {
      const exits = new Map();
      for (const [shift, incoming] of shifts) {
        const unit = upKernel(goal, incoming, cap - shift, spend, giftAt120);
        for (const {at, water} of unit.carry) {
          if (last) {
            unit.reset[at] += sum(water);
          } else if (sum(water) && shift + at < cap) {
            const key = shift + at;
            if (!exits.has(key)) exits.set(key, zeros(80));
            const target = exits.get(key);
            for (let w = 1; w < 80; w++) target[w] += water[w];
          }
        }
        addProduct(reset.subarray(shift), prefix, unit.reset, spend);
      }
      if (exits.size) next.set(prefix, exits);
    }
    const zero = zeros(80);
    zero[0] = 1;
    next.set(reset, new Map([[0, zero]]));
    states = next;
  }
  return cap === Infinity ? checkMass(reset) : reset;
}

function completionOrders(goals, cost, pending, water, opening, nextId) {
  const spend = workBudget();
  const maxExtra = pending.reduce((acc, p) => acc + 120 - p.total, 0);
  const reference = orderedUp(goals, opening, cost + maxExtra);
  if (!pending.length) return [{first: null, expectedRemaining: 0, score: rank(reference, cost)}];
  const zero = pending.map(p => firstUp(p.total, 0));
  // Every chase ends in a real six, so only the FIRST replacement differs.
  // Reuse one comparison when equal progress gives the same residual law.
  const byProgress = new Map(), results = [];
  for (const [index, item] of pending.entries()) {
    if (nextId != null && item.id !== nextId) continue;
    const key = water ? item.total : 0;
    if (!byProgress.has(key)) {
      let law = ONE;
      for (let j = 0; j < pending.length; j++) {
        const unit = index === j && water ? firstUp(item.total, water) : zero[j];
        law = product(law, unit, spend);
      }
      checkMass(law);
      byProgress.set(key, {expectedRemaining: mean(law), score: rank(reference, cost, law)});
    }
    results.push({first: item.id, ...byProgress.get(key)});
  }
  return results;
}

function goldGap(opening = 0, deadline = null) {
  const entries = sixWait(opening, [{at: 0, deadline}]);
  return Float64Array.from([0, ...entries.map(e => e.p)]);
}

// For each j, track the j-th six *inside a single series* when all preceding
// sixes were off-target. 'any' stops on that six, 'up' switches to the next
// series only if it was UP. Crossing local draw 120 collapses onto 120.
function firstSeries(k, opening) {
  const any = [null], up = [null];
  let pending = ONE;
  const gap = goldGap();
  for (let j = 1; j <= Math.min(120, k); j++) {
    const current = product(pending, j === 1 && opening ? goldGap(opening) : gap);
    const stopped = zeros(121);
    for (let t = 1; t < current.length; t++) stopped[Math.min(t, 120)] += current[t];
    const success = stopped.map(p => .5 * p);
    pending = success.slice(0, 120);
    success[120] = stopped[120];
    any.push(stopped);
    up.push(success);
  }
  return {any, up};
}

function ordinarySix(k, opening = 0, cap = Infinity, firstDeadline = null) {
  const spend = workBudget(), gap = goldGap();
  let p = ONE;
  for (let i = 0; i < k; i++) {
    p = product(p, i === 0 ? goldGap(opening, firstDeadline) : gap, spend, cap);
  }
  return p;
}

// Six-star comparison from 03: chase one first UP per distinct series,
// then stay on the last series. Stop exactly on the k-th real six. Tokens
// do not count, and a forced main UP resets water exactly like a natural six.
function orderedSix(k, count, opening = 0, cap = Infinity) {
  if (!count || !k) return ordinarySix(k, opening, cap);
  const spend = workBudget();
  const first = firstSeries(k, 0);
  const limit = Math.min(cap, 80 * k);
  const stopped = zeros(limit + 1);
  // prefix[j] is the cost law after the previous first-UP chases consumed
  // j golds. Its support grows by at most 120 per series, not 80 per gold.
  let prefix = [ONE];
  for (let i = 0; i < Math.min(k, count); i++) {
    const unit = i === 0 && opening ? firstSeries(k, opening) : first;
    const next = [];
    for (let prior = i; prior < prefix.length; prior++) {
      const p = prefix[prior];
      if (!p) continue;
      const need = k - prior;
      if (need < unit.any.length) addProduct(stopped, unit.any[need], p, spend);
      for (let j = 1; j < Math.min(need, unit.up.length); j++) {
        const n = prior + j;
        next[n] ??= zeros(Math.min(limit, 120 * (i + 1), 80 * n) + 1);
        addProduct(next[n], unit.up[j], p, spend);
      }
    }
    prefix = next;
  }
  // If all first-UP slots are gone, finish in the ordinary pool. Horner's
  // rule shares the powers of the ordinary six waiting distribution.
  const gap = goldGap();
  let tail;
  for (let n = count; n < k; n++) {
    const p = prefix[n];
    const size = Math.max(tail?.length ?? 0, p?.length ?? 0);
    if (!size) continue;
    const joint = zeros(size);
    if (tail) joint.set(tail);
    if (p) for (let i = 0; i < p.length; i++) joint[i] += p[i];
    tail = product(gap, joint, spend, limit);
  }
  if (tail) for (let i = 0; i < tail.length; i++) stopped[i] += tail[i];
  return cap === Infinity ? checkMass(stopped) : stopped;
}

// E[output] at the observed exposure is ONLY for weights and diagnostics.
// This law does not include prospective draws. Keep a "won" bit only for
// series whose 120 milestone is actually in the window. Water is global.
function exposure(visits, opening, rule) {
  const spend = workBudget();
  const flags = new Map();
  if (rule === 'reprint') {
    for (const visit of visits) {
      if (visit.prior < 120 && visit.prior + visit.total >= 120) {
        flags.set(visit.id, 1n << BigInt(flags.size));
      }
    }
  }
  let states = new Map([[0n, zeros(80)]]);
  states.get(0n)[opening] = 1;
  let six = 0, up = 0;
  for (const {id, prior, total} of visits) {
    for (let n = prior + 1; n <= prior + total; n++) {
      const bit = n <= 120 ? flags.get(id) ?? 0n : 0n;
      const next = new Map();
      const row = mask => {
        if (!next.has(mask)) next.set(mask, zeros(80));
        return next.get(mask);
      };
      spend(80 * states.size);
      if (states.size > 4096) throw new ModelLimit('同时在途的重构 120 进度过多');
      for (const [mask, a] of states) {
        const force = n === 120 && bit !== 0n && !(mask & bit);
        const active = n === 120 ? mask & ~bit : mask;
        if (force) {
          const p = sum(a);
          six += p;
          up += p;
          row(active)[0] += p;
          continue;
        }
        const b = row(active);
        let hit = 0;
        for (let w = 0; w < 80; w++) {
          if (!a[w]) continue;
          const rate = rule === 'beginner' && n === 40 && w === 39 ? 1 : H[w];
          hit += a[w] * rate;
          if (w < 79) b[w + 1] += a[w] * (1 - rate);
        }
        six += hit;
        if (rule === 'reprint' || rule === 'celebration') up += .5 * hit;
        if (bit && n < 120 && hit > 0) {
          b[0] += .5 * hit;
          row(mask | bit)[0] += .5 * hit;
        } else b[0] += hit;
      }
      if (rule === 'celebration' && n === 120 ||
          (rule === 'reprint' || rule === 'celebration') && n % 240 === 0) up++;
      states = next;
    }
  }
  return {six, up};
}

module.exports = {ModelLimit, firstUp, orderedUp, completionOrders, goldGap, orderedSix,
  ordinarySix, exposure, rank, mean};
