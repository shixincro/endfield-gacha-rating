'use strict';

// One pool, in raw main pulls. The independent ten-pull, token and cap
// can end a chase at nonzero pity. Keep the whole exit vector at those
// fixed times. Other completions are ordinary/forced golds and reset to 0.
// Conditional on j off-target sixes the identity draws are independent of
// all stopping decisions, so ONE kernel serves all three cost comparisons.
const {sixWait} = require('../gacha_rating_app/character_result_math');
const {ModelLimit} = require('./special_dp');
const H = Float64Array.from({length: 80}, (_, w) => sixWait(w)[0].p);
const vec = n => new Float64Array(n);
const ONE = Float64Array.of(1);
const EPS = 1e-19;
function sum(a) {
  let x = 0;
  for (let i = 0; i < a.length; i++) x += a[i];
  return x;
}
function waterAt(w, mass = 1) {
  const out = vec(80);
  out[w] = mass;
  return out;
}
function accumulate(dst, src, scale = 1, shift = 0) {
  for (let i = 0; i < src.length; i++) dst[i + shift] += src[i] * scale;
}
function budget() {
  let left = 3_600_000_000;
  return n => {
    left -= n;
    if (left < 0) throw new ModelLimit('本次联合参照超出本地计算上限');
  };
}

// Joint law of numbers of UP and other sixes in a whole batch. The final
// roll still contributes even if an earlier roll already met the target.
const batch = [];
for (let u = 0; u <= 10; u++) for (let j = 0; u + j <= 10; j++) {
  let p = .004 ** (u + j) * .992 ** (10 - u - j);
  for (let n = 0; n < u; n++) p *= (10 - n) / (n + 1);
  for (let n = 0; n < j; n++) p *= (10 - u - n) / (n + 1);
  batch.push({u, j, p});
}

// A row is [UP count, MAIN has won, off-target count] x 80. A token or
// a rush UP contributes to the target but cannot flip the main-won bit.
function kernel(plan, incoming, spend = budget()) {
  const {goal = 1, progress = 0, rush = [], gift120 = false,
    trackOff = true, chaseSix = false} = plan;
  if (!Number.isInteger(goal) || goal < 1 || goal > 200 ||
      !Number.isInteger(progress) || progress < 0 || progress >= 120)
    throw new ModelLimit('目标份数或补完进度超出本地计算范围');
  const end = Math.max(120, (goal - 1) * 240);
  const horizon = Math.min(plan.cap ?? end, end) - progress;
  if (horizon < 1 || horizon > 12000) throw new ModelLimit('单池目标跨度超出本地计算范围');
  const reset = [], fixed = [], any = [];
  const key = (u, seen, j) => ((trackOff ? j : 0) * goal + u) * 2 + Number(seen);
  const row = (rows, i) => rows[i] ??= vec(80);
  const finish = (j, t, p) => {
    if (p) (reset[j] ??= vec(horizon + 1))[t] += p;
  };
  const gold = (n, t, p) => {
    if (chaseSix && p) (any[n] ??= vec(horizon + 1))[t] += p;
  };
  let rows = [incoming], spare = [];
  // Already unlocked and unspent batches of a pending rerun can be used
  // before drawing again. Zero extra main cost, unchanged shared pity.
  if (plan.available) {
    if (trackOff || goal !== 1 || plan.available > 3 || plan.available < 0)
      throw new ModelLimit('未用加急余额无效');
    const miss = .996 ** (10 * plan.available);
    fixed.push({t: 0, vectors: [incoming.map(p => p * (1 - miss))], miss: false});
    rows = [incoming.map(p => p * miss)];
  }
  for (let t = 1; t <= horizon; t++) {
    const pos = progress + t;
    const gift = Number((gift120 && pos === 120) || pos % 240 === 0);
    const held = [];
    let active = 0;
    for (let i = 0; i < rows.length; i++) {
      const a = rows[i];
      if (!a) continue;
      const mass = sum(a);
      if (mass < EPS) continue;
      const j = Math.floor(i / (2 * goal));
      const u = (i >> 1) % goal, seen = i & 1;
      const force = !gift120 && pos === 120 && !seen;
      const out = u + gift;
      let hit = 0;
      if (force) {
        hit = mass;
      } else {
        const b = out >= goal ? row(held, j) : row(spare, key(out, seen, j));
        for (let w = 0; w < 79; w++) {
          const g = a[w] * H[w];
          hit += g;
          b[w + 1] += a[w] - g;
        }
        hit += a[79];
        const off = trackOff ? j + 1 : 0;
        if (out >= goal) finish(off, t, .5 * hit);
        else row(spare, key(out, seen, off))[0] += .5 * hit;
      }
      gold(j + 1, t, hit);
      const up = force ? hit : .5 * hit;
      if (out + 1 >= goal) finish(j, t, up);
      else row(spare, key(out + 1, 1, j))[0] += up;
      active++;
    }
    spend(80 * active);
    // Do not mutate the caller's input when recycling scratch vectors.
    if (t === 1) rows = [];
    for (const a of rows) a?.fill(0);
    [rows, spare] = [spare, rows];
    if (rush.includes(pos)) {
      for (let i = 0; i < rows.length; i++) {
        const a = rows[i];
        if (!a) continue;
        const mass = sum(a);
        if (mass < EPS) continue;
        const j = Math.floor(i / (2 * goal));
        const u = (i >> 1) % goal, seen = i & 1;
        for (const r of batch) {
          if (mass * r.p < EPS) continue;
          const off = trackOff ? j + r.j : 0;
          const done = u + r.u >= goal;
          // For a six-star chase, j counts golds before the first UP.
          // If a batch finishes the pool, its whole output travels together.
          const index = chaseSix && done ? off + r.u - 1 : off;
          const b = done ? row(held, index) : row(spare, key(u + r.u, seen, off));
          accumulate(b, a, r.p);
          if (chaseSix) for (let k = 1; k <= r.u + r.j; k++) gold(j + k, t, mass * r.p);
        }
        spend(80 * batch.length);
      }
      for (const a of rows) a?.fill(0);
      [rows, spare] = [spare, rows];
    }
    if (held.length) fixed.push({t, vectors: held, miss: false});
  }
  if (progress + horizon < end) {
    const miss = [];
    if (goal !== 1) throw new ModelLimit('同上限分支只适用于首份 UP');
    for (let j = 0; 2 * j < rows.length; j++) {
      const a = rows[2 * j];
      if (a && sum(a)) miss[j] = a;
    }
    if (miss.length) fixed.push({t: horizon, vectors: miss, miss: true});
  }
  return {horizon, reset, fixed, any};
}

// Conditional credit law after j off-targets. Each companion occupies one
// of seven slots until exhausted. New caps are 0/1, copy caps are 0..6.
// No cap on the number of duplicate hits or total rewards in the batch.
function credits(caps, length) {
  const [a = 0, b = 0] = caps;
  const size = (a + 1) * (b + 1);
  let state = vec(size);
  state[0] = 1;
  const result = [];
  for (let n = 0; n < length; n++) {
    const out = vec(Math.min(n, a + b) + 1), next = vec(size);
    for (let x = 0; x <= a; x++) for (let y = 0; y <= b; y++) {
      const at = x * (b + 1) + y, p = state[at];
      if (!p) continue;
      out[x + y] += p;
      next[at] += p * (7 - (x < a) - (y < b)) / 7;
      if (x < a) next[at + b + 1] += p / 7;
      if (y < b) next[at + 1] += p / 7;
    }
    result.push(out);
    state = next;
  }
  return result;
}

function credited(raw, caps) {
  const laws = credits(caps, Math.max(raw.reset.length, ...raw.fixed.map(x => x.vectors.length)));
  function transform(rows) {
    const out = [];
    rows.forEach((a, j) => laws[j].forEach((p, e) => {
      if (p) accumulate(out[e] ??= vec(a.length), a, p);
    }));
    return out;
  }
  return {horizon: raw.horizon, reset: transform(raw.reset),
    fixed: raw.fixed.map(x => ({...x, vectors: transform(x.vectors)}))};
}

module.exports = {kernel, credited, credits, accumulate, sum, vec, waterAt, budget, ONE, EPS, H, batch};
