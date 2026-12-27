'use strict';

// Compare the cost of the K-th real six on one line. A reference visits
// first-copy slots in order, then stays on the last banner. Gifts do not
// advance K. Rush sixes do, without resetting the main pool's 80-clock.
const dp = require('./special_dp');
const {settlement} = require('./four_ledger');
const {context, products, checked, ensure, rank, cachedLaw} = require('./four_dp');
const {kernel, vec, sum, waterAt, accumulate, H, batch, EPS, ONE} = require('./four_kernel');

const gap = dp.goldGap();
const batchCount = vec(11);
for (const {u, j, p} of batch) batchCount[u + j] += p;

// On the final banner the 120 flag is all that depends on identity. After
// 120, finish with ordinary six waiting laws, starting at the actual exit
// water. Keeping all arrivals allows every possible earlier gold count.
function terminal(k, incoming, rush, gift120, ctx) {
  const limit = Math.min(120, 80 * k), any = [null];
  const row = (rows, i) => rows[i] ??= vec(80);
  for (let i = 1; i <= k; i++) any[i] = vec(80 * i + 1);
  let rows = [incoming];
  for (let t = 1; t <= limit; t++) {
    let next = [];
    for (let i = 0; i < rows.length; i++) {
      const a = rows[i];
      if (!a) continue;
      const m = sum(a);
      if (m < EPS) continue;
      const j = i >> 1, seen = i & 1;
      const force = !gift120 && t === 120 && !seen;
      let hit = m;
      if (!force) {
        const b = row(next, i);
        hit = a[79];
        for (let w = 0; w < 79; w++) {
          const g = a[w] * H[w];
          b[w + 1] += a[w] - g;
          hit += g;
        }
        if (j + 1 < k) row(next, i + 2)[0] += .5 * hit;
      }
      any[j + 1][t] += hit;
      if (j + 1 < k) row(next, 2 * j + 3)[0] += force ? hit : .5 * hit;
    }
    ctx.spend(80 * rows.length);
    if (rush.includes(t)) {
      const out = [];
      next.forEach((v, i) => {
        const j = i >> 1, m = sum(v);
        batchCount.forEach((p, n) => {
          for (let z = 1; z <= n && j + z <= k; z++) any[j + z][t] += p * m;
          if (j + n < k) accumulate(row(out, i + 2 * n), v, p);
        });
      });
      next = out;
    }
    rows = next;
  }
  let post = vec(1);
  for (let n = 1; n <= k; n++) {
    const extra = vec(Math.max(1, 80 * n - limit + 1));
    for (let i = 1; i < post.length; i++) {
      if (post[i] < EPS) continue;
      for (let t = 1; t <= 80; t++) extra[i + t] += post[i] * gap[t];
    }
    ctx.spend(80 * post.length);
    for (let seen = 0; seen < 2; seen++) {
      const a = rows[2 * (n - 1) + seen];
      if (!a) continue;
      for (let w = 0; w < 80; w++) {
        let p = a[w];
        if (!p) continue;
        for (let t = 1; t <= 80 - w && t < extra.length; t++) {
          const hit = p * H[w + t - 1];
          extra[t] += hit;
          p -= hit;
        }
      }
    }
    for (let t = 1; t < extra.length; t++) any[n][t + limit] += extra[t];
    post = extra;
  }
  return {any};
}

function sixLaw(k, plans, ctx = context()) {
  if (!Number.isSafeInteger(k) || k < 1 || k > 300) throw new dp.ModelLimit('六星目标份数超出本地计算上限');
  const start = [ONE];
  let live = new Map([[start, [{shift: 0, n: 0, free: 0, water: waterAt(plans[0].opening)}]]]);
  const stopped = vec(80 * (k + plans.slice(1).filter(p => p.opening != null).length) + 1);
  const cache = new Map();
  for (const [idx, pool] of plans.entries()) {
    const next = plans[idx + 1], merged = new Map(), following = new Map();
    for (const [prefix, inputs] of live) {
      const arrivals = [], exits = new Map(), carry = new Map();
      const nextFree = t => next.free ?? (t >= 60 ? 20 : 10);
      function exit(f) {
        if (!exits.has(f)) exits.set(f, []);
        return exits.get(f);
      }
      for (const {shift, n, free, water} of inputs) {
        const allowance = pool.free ?? free;
        const key = [!!next, pool.cap, pool.rush, pool.gift120, water].join('/');
        let out = cache.get(key);
        if (!out) {
          out = next ? kernel({chaseSix: true, cap: pool.cap, rush: pool.rush}, water, ctx.spend) :
            terminal(k - n, water, pool.rush, pool.gift120, ctx);
          if (next && cache.size < 150) cache.set(key, out);
        }
        out.any.forEach((row, j) => {
          if (!j || n + j > k || !prefix[k - n - j]) return;
          const target = ensure(arrivals, n + j, shift + row.length);
          for (let t = 1; t < row.length; t++) target[shift + Math.max(0, t - allowance)] += row[t];
        });
        if (!next) continue;
        out.reset.forEach((row, j) => {
          const count = n + j + 1;
          if (count >= k) return;
          const low = ensure(exit(nextFree(1)), count, shift + row.length);
          const high = ensure(exit(nextFree(60)), count, shift + row.length);
          for (let t = 1; t < row.length; t++)
            (t < 60 ? low : high)[shift + Math.max(0, t - allowance)] += row[t];
        });
        for (const {t, vectors, miss} of out.fixed) {
          const paid = shift + Math.max(0, t - allowance), f = nextFree(t);
          vectors.forEach((v, j) => {
            const count = n + j + Number(!miss);
            if (count >= k || sum(v) < EPS) return;
            if (next.opening != null) {
              ensure(exit(f), count, paid + 1)[paid] += sum(v);
            } else {
              const id = [count, paid, f].join(':');
              if (!carry.has(id)) carry.set(id, {n: count, shift: paid, free: f, water: vec(80)});
              accumulate(carry.get(id).water, v);
            }
          });
        }
      }
      arrivals.forEach((a, j) => {
        const b = prefix[k - j];
        ctx.spend(a.length * b.length);
        for (let x = 0; x < a.length; x++) {
          if (a[x] < EPS) continue;
          const right = Math.min(b.length, stopped.length - x);
          for (let y = 0; y < right; y++) stopped[x + y] += a[x] * b[y];
        }
      });
      for (const [f, delta] of exits) {
        if (!merged.has(f)) merged.set(f, []);
        merged.get(f).push([prefix, delta]);
      }
      if (carry.size) following.set(prefix, [...carry.values()]);
    }
    for (const [free, terms] of merged) {
      const law = products(terms, ctx).slice(0, k);
      if (law.some(a => a && sum(a) > EPS))
        following.set(law, [{shift: 0, n: 0, free, water: waterAt(next.opening ?? 0)}]);
    }
    live = following;
    if (!live.size) break;
  }
  return checked([stopped])[0];
}

// No real six yet: ignore no spent pulls and average ranks over every
// possible time of the next gold, including an available unspent batch.
function remainingGold(line) {
  const p = line.items.at(-1);
  const remainingFree = line.kind === 'debut' ? Math.max(0, p.allowance - p.total) : 0;
  const out = vec(81);
  let live = .992 ** (10 * (p.available ?? 0));
  out[0] = 1 - live;
  for (let t = 1; t <= 80 - line.water; t++) {
    const pos = p.total + t;
    const miss = (1 - H[line.water + t - 1]) * (p.rush.includes(pos) ? batchCount[0] : 1);
    out[Math.max(0, t - remainingFree)] += live * (1 - miss);
    live *= miss;
  }
  return out;
}
function sixPart(line, weight) {
  const info = settlement(line, 'six');
  const plans = line.items.map((p, i) => ({
    rush: p.rush, free: line.kind === 'debut' ? p.free : 0,
    opening: i === 0 || p.reset ? p.opening : null,
    cap: line.kind === 'debut' && !p.copies ? p.total : null,
    gift120: line.kind === 'celebration',
  }));
  const target = line.six || 1;
  const key = JSON.stringify(['six', target, plans]);
  const [law] = cachedLaw(key, () => [sixLaw(target, plans)]);
  const residual = line.six ? ONE : remainingGold(line);
  return {score: rank([law], info.cost, 0, residual), weight,
    details: {method: 'm4-six-main-and-rush', ...info, projected: !line.six}};
}
module.exports = {sixPart, sixLaw, remainingGold};
