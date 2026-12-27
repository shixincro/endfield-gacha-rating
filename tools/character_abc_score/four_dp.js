'use strict';

const {ModelLimit, mean, orderedUp} = require('./special_dp');
const sixJoint = require('./six_joint');
const {fft} = require('../gacha_rating_app/character_result_math');
const {kernel, credited, accumulate, sum, vec, waterAt, budget, ONE, EPS} = require('./four_kernel');

// All cost comparisons use integer thousandths, including negative costs.
const VALUE = 62313;
const START = [ONE];
function context() {
  return {spend: budget(), kernels: new Map(), reruns: new Map(), bounds: new WeakMap(),
    spectra: new WeakMap(), lines: new Map(), operators: new Map(), uses: new Map()};
}
function mass(joint) { return joint.reduce((n, a) => n + sum(a), 0); }
function checked(joint) {
  const error = Math.abs(1 - mass(joint));
  if (!(error < 2e-10)) throw new ModelLimit('联合参照累计概率误差超限');
  return joint;
}
function ensure(rows, i, size) {
  let a = rows[i];
  if (!a || a.length < size) {
    const b = vec(size);
    if (a) b.set(a);
    rows[i] = a = b;
  }
  return a;
}
function add(rows, src, dc = 0, de = 0, factor = 1) {
  src.forEach((a, e) => accumulate(ensure(rows, e + de, a.length + dc), a, factor, dc));
}

// Avoid multiplying the leading and trailing zeros of long laws. No normal
// approximation or rounding of the score grid. Check total mass on exit.
function support(a, ctx) {
  if (ctx.bounds.has(a)) return ctx.bounds.get(a);
  let lo = 0, hi = a.length, norm = 0;
  while (lo < hi && a[lo] < EPS) lo++;
  while (hi > lo && a[hi - 1] < EPS) hi--;
  for (let i = lo; i < hi; i++) norm += a[i];
  const value = {lo, hi, norm};
  ctx.bounds.set(a, value);
  return value;
}
function multiply(dst, x, y, ctx) {
  if (x === START) return add(dst, y);
  if (y === START) return add(dst, x);
  x.forEach((a, e) => {
    const u = support(a, ctx);
    y.forEach((b, f) => {
      const v = support(b, ctx);
      if (u.norm * v.norm < 1e-16) return;
      const out = ensure(dst, e + f, u.hi + v.hi - 1);
      ctx.spend((u.hi - u.lo) * (v.hi - v.lo));
      for (let j = v.lo; j < v.hi; j++) {
        const p = b[j];
        if (p) for (let i = u.lo; i < u.hi; i++) out[i + j] += a[i] * p;
      }
    });
  });
}
// Many exits can share a destination. Transform each cost row once,
// multiply the small credit polynomials at each frequency and invert
// once per output row. These are the same integer-grid products.
function products(terms, ctx) {
  const law = [];
  let width = 0, work = 0;
  for (const [x, y] of terms) {
    let nx = 0, ny = 0, sx = 0, sy = 0;
    for (const a of x) if (a) {
      const u = support(a, ctx);
      nx = Math.max(nx, u.hi);
      sx += u.hi - u.lo;
    }
    for (const b of y) if (b) {
      const v = support(b, ctx);
      ny = Math.max(ny, v.hi);
      sy += v.hi - v.lo;
    }
    width = Math.max(width, nx + ny - 1);
    work += sx * sy;
  }
  if (work < 2_000_000 || width < 256) {
    for (const [x, y] of terms) multiply(law, x, y, ctx);
    return law;
  }
  const length = 2 ** Math.ceil(Math.log2(width));
  if (length > 131072) throw new ModelLimit('参照跨度过长');
  const cache = ctx.spectra, results = [];
  function transform(a) {
    const pair = cache.get(a);
    if (pair?.r.length === length) return pair;
    const r = vec(length), im = vec(length);
    r.set(a.subarray(0, support(a, ctx).hi));
    fft(r, im, false);
    ctx.spend(length * Math.log2(length));
    const value = {r, im};
    cache.set(a, value);
    return value;
  }
  for (const [x, y] of terms) x.forEach((a, i) => {
    const u = support(a, ctx);
    y.forEach((b, j) => {
      const v = support(b, ctx);
      if (u.norm * v.norm < 1e-16) return;
      const X = transform(a), Y = transform(b);
      const Z = results[i + j] ??= {r: vec(length), im: vec(length), n: 0};
      Z.n = Math.max(Z.n, u.hi + v.hi - 1);
      for (let k = 0; k <= length / 2; k++) {
        Z.r[k] += X.r[k] * Y.r[k] - X.im[k] * Y.im[k];
        Z.im[k] += X.im[k] * Y.r[k] + X.r[k] * Y.im[k];
      }
      ctx.spend(length * 2);
    });
  });
  results.forEach(({r, im, n}, e) => {
    for (let k = 1; k < length / 2; k++) {
      r[length - k] = r[k];
      im[length - k] = -im[k];
    }
    fft(r, im, true);
    const row = law[e] = vec(n);
    for (let i = 0; i < n; i++) {
      if (r[i] < -1e-11) throw new ModelLimit('联合分布 FFT 误差超限');
      row[i] = Math.max(0, r[i]);
    }
  });
  return law;
}
function combine(x, y, ctx) {
  const out = [];
  multiply(out, x, y, ctx);
  return out;
}

// A unit is linear in the incoming water distribution. For repeated
// multi-copy chases, materialise columns only for water levels actually
// used. Reuse all that work for subsequent carry vectors with the same
// target, nodes and per-identity caps. The output is still a joint law.
function columnMix(p, incoming, caps, ctx, signature) {
  const tracked = caps.some(Boolean);
  let matrix = ctx.operators.get(signature);
  if (!matrix) {
    matrix = [];
    ctx.operators.set(signature, matrix);
  }
  const result = {horizon: (p.goal - 1) * 240, reset: [], fixed: []};
  for (let w = 0; w < incoming.length; w++) {
    const factor = incoming[w];
    if (factor < EPS) continue;
    if (!matrix[w]) {
      const raw = kernel(p, waterAt(w), ctx.spend);
      const dist = tracked ? credited(raw, caps) : raw;
      const cols = [];
      function capture(rows, at) {
        rows.forEach((a, e) => {
          const supportInfo = support(a, ctx);
          if (supportInfo.norm > EPS) cols.push({a, e, at, ...supportInfo});
        });
      }
      capture(dist.reset, 0);
      for (const x of dist.fixed) capture(x.vectors, x.t);
      matrix[w] = cols;
    }
    let cost = 0;
    for (const {a, e, at, lo, hi, norm} of matrix[w]) {
      if (norm * factor < EPS) continue;
      let rows = result.reset;
      if (at) {
        const index = at === 30 ? 0 : at / 240;
        rows = (result.fixed[index] ??= {t: at, miss: false, vectors: []}).vectors;
      }
      const b = rows[e] ??= vec(a.length);
      for (let n = lo; n < hi; n++) b[n] += factor * a[n];
      cost += hi - lo;
    }
    ctx.spend(cost);
  }
  result.fixed = result.fixed.filter(Boolean);
  return result;
}
function unit(plan, incoming, caps, ctx) {
  // Most inputs are a point mass after a main-pool completion.
  const tracked = caps.some(n => n);
  const settings = {goal: plan.goal, progress: plan.progress, cap: plan.cap, available: plan.available,
    rush: plan.rush, gift120: plan.gift120, trackOff: tracked};
  const zero = incoming[0] === 1 && sum(incoming) === 1;
  const shape = JSON.stringify(settings);
  if (!zero && tracked && (plan.goal === 2 || plan.goal === 3) && plan.cap == null &&
      !plan.progress && !plan.gift120 && !plan.available && plan.rush?.length === 1 && plan.rush[0] === 30) {
    const sig = shape + '|' + caps;
    const count = (ctx.uses.get(sig) ?? 0) + 1;
    ctx.uses.set(sig, count);
    if (count > 100) return columnMix(settings, incoming, caps, ctx, sig);
  }
  const k = shape + (zero ? '' : '/' + incoming.join(','));
  const ck = tracked ? k + '|' + caps.join(',') : k;
  if (ctx.kernels.has(ck)) return ctx.kernels.get(ck);
  const raw = ctx.kernels.get(k) ?? kernel(settings, incoming, ctx.spend);
  if (zero) ctx.kernels.set(k, raw);
  const result = tracked ? credited(raw, caps) : raw;
  if (zero || (ctx.kernels.size < 768 && raw.horizon <= 480)) ctx.kernels.set(ck, result);
  return result;
}

// A reference alternates between a reset at a random cost and a run
// of fixed-time carry exits (batch, token, capped miss). The distribution
// of that run is independent of the cost and cross-line mask BEFORE the
// last reset. Reuse it exactly across prefixes and identical later windows.
function transitions(inputs, p, mode, ctx) {
  const exits = new Map(), retained = new Map();
  const nextFree = t => p.nextFree ?? (t >= 60 ? 20 : 10);
  function exit(mask, free) {
    const key = mask * 32 + free;
    if (!exits.has(key)) exits.set(key, {mask, free, delta: []});
    return exits.get(key).delta;
  }
  for (const {water, shift, bonus, mask, free} of inputs) {
    const output = unit(p, water, p.caps, ctx);
    const won = mask + (p.link ?? 0);
    const size = shift + Math.max(0, output.horizon - free) + 1;
    const a = exit(won, nextFree(1)), b = exit(won, nextFree(60));
    output.reset.forEach((row, e) => {
      const low = ensure(a, e + bonus, size);
      const high = b === a ? low : ensure(b, e + bonus, size);
      for (let t = 1; t < row.length; t++)
        (t >= 60 ? high : low)[shift + Math.max(0, t - free)] += row[t];
    });
    for (const {t, vectors, miss} of output.fixed) {
      const branch = miss ? mask : won, f = nextFree(t);
      const c = shift + Math.max(0, t - free);
      vectors.forEach((v, e) => {
        const prob = sum(v);
        if (prob < 1e-16) return;
        const count = bonus + e;
        const key = [branch, f, c, count].join(':');
        if (!retained.has(key)) retained.set(key, {shift: c, bonus: count,
          mask: branch, free: f, water: vec(80)});
        accumulate(retained.get(key).water, v);
      });
    }
  }
  return {exits: [...exits.values()].filter(x => mass(x.delta) > EPS), retained: [...retained.values()]};
}

// A long run of comparable banners can use one transform length for
// the entire line. Keep reset cost rows in the frequency domain until
// the last banner. Coefficients in the other dimension remain explicit.
function frequencyLine(plans, ctx) {
  const width = 1 + plans.reduce((n,p,i) => n + Math.max(0,
    (p.cap ?? Math.max(120, 240*(p.goal-1))) - (p.progress ?? 0) -
    (p.free ?? (i ? 10 : 0))),0);
  if (width < 512 || width > 4096) return null;
  const size = 2 ** Math.ceil(Math.log2(width)), count = 1+size/2;
  const cache = new WeakMap();
  function read(a) {
    const cached = cache.get(a);
    if (cached) return cached;
    const r = vec(size), im = vec(size);
    r.set(a.subarray(0,width));
    fft(r,im,false);
    ctx.spend(size*Math.log2(size));
    const value = {r:r.slice(0,count),im:im.slice(0,count),prob:r[0]};
    cache.set(a,value);
    return value;
  }
  function advance(terms) {
    const out = [];
    let cost = 0;
    for (const [x,y] of terms) x.forEach((a,i)=>{
      const X = x === START ? read(ONE) : a;
      y.forEach((b,j)=>{
        const scale = X.prob * support(b,ctx).norm;
        if (scale < 1e-16) return;
        const Y = read(b), Z = out[i+j] ??= {r:vec(count),im:vec(count),prob:0};
        Z.prob += scale;
        const ar=X.r,ai=X.im,br=Y.r,bi=Y.im,cr=Z.r,ci=Z.im;
        for(let k=0;k<count;k++){
          cr[k] += ar[k]*br[k]-ai[k]*bi[k];
          ci[k] += ar[k]*bi[k]+ai[k]*br[k];
        }
        cost+=count;
      });
    });
    ctx.spend(cost);
    return out;
  }
  function finish(law) {
    return law.map(s=>{
      const r=vec(size),im=vec(size);
      r.set(s.r); im.set(s.im);
      for(let i=1;i<size/2;i++){
        r[size-i]=r[i];
        im[size-i]=-im[i];
      }
      fft(r,im,true);
      const out=vec(width);
      for(let i=0;i<width;i++){
        if (r[i]<-1e-11) throw new ModelLimit('跨期联合分布频域误差超限');
        out[i]=Math.max(0,r[i]);
      }
      return out;
    });
  }
  return {advance,finish};
}

function line(plans, mode, ctx) {
  const spectral = plans.length >= 5 && mode !== 'up' && mode !== 'six' ? frequencyLine(plans,ctx) : null;
  const roots = new Map(), cache = new WeakMap();
  function root(free, opening) {
    const key = opening * 32 + free;
    if (!roots.has(key)) roots.set(key, [{water: waterAt(opening), shift: 0, bonus: 0, mask: 0, free}]);
    return roots.get(key);
  }
  const shiftTen = vec(11);
  shiftTen[10] = 1;
  let live = [{prefix: START, inputs: root(plans[0]?.free ?? 0, plans[0]?.opening ?? 0), base: 0}];
  for (const [idx, p] of plans.entries()) {
    const next = plans[idx + 1], merged = new Map(), carry = [];
    const caps = (mode === 'catalog' ? p.newCaps : mode === 'limited' ? p.limCaps : null) ?? [];
    const settings = {goal: p.goal, tail: p.tail, fixed: p.fixed, cap: p.cap, link: p.link, progress: p.progress, available: p.available,
      rush: p.rush, gift120: p.gift120, nextFree: next ? next.free : null, caps};
    const resetAfter = !next || next.opening != null;
    const signature = JSON.stringify([settings, mode === 'six' && !!p.tail && resetAfter]);
    // At a fixed exit (batch, token, capped miss) on or after pull 20,
    // a 10-voucher start costs exactly ten more than a 20-voucher start.
    // Combine just these carry paths. Random-time UPs can cost less than
    // either allowance, so their two reset laws must remain separate.
    const shared = !resetAfter && !p.progress && !p.available && (p.fixed ?? p.cap ?? 120) >= 20 &&
      (p.rush ?? []).every(t => t >= 20) && live.length > 1;
    const ten = root(10, p.opening ?? 0), twenty = root(20, p.opening ?? 0);
    const shifted = new Map();
    if (shared) for (const {prefix, inputs, base} of live) {
      if (inputs === ten || inputs === twenty) {
        const pair = shifted.get(base) ?? {};
        pair[inputs === ten ? 'ten' : 'twenty'] = prefix;
        shifted.set(base, pair);
      }
    }
    for (const {prefix, inputs, base} of live) {
      if (!cache.has(inputs)) cache.set(inputs, new Map());
      const memo = cache.get(inputs);
      if (!memo.has(signature)) memo.set(signature, mode === 'six' ?
        sixJoint.transitions(inputs, settings, ctx, resetAfter) : transitions(inputs, settings, mode, ctx));
      const {exits, retained} = memo.get(signature);
      function term(mask, free, delta, nextInputs, nextKey = '') {
        const f = next ? free : 0;
        const key = [base + mask, f, nextKey].join('/');
        if (!merged.has(key)) merged.set(key, {mask: base + mask, free: f, nextInputs, terms: []});
        merged.get(key).terms.push([prefix, delta]);
      }
      for (const x of exits) term(x.mask, x.free, x.delta, x.nextInputs, x.nextKey);
      if (!retained.length) continue;
      if (resetAfter) {
        const fixed = new Map();
        for (const {mask, free, shift, bonus, water} of retained) {
          const key = mask * 32 + free;
          if (!fixed.has(key)) fixed.set(key, {mask, free, delta: []});
          ensure(fixed.get(key).delta, bonus, shift + 1)[shift] += sum(water);
        }
        for (const {mask, free, delta} of fixed.values()) term(mask, free, delta);
      } else {
        const pair = shifted.get(base);
        if (pair?.ten && pair.twenty && (inputs === ten || inputs === twenty)) {
          if (inputs === ten) continue;
          const terms = [[pair.ten, [shiftTen]], [pair.twenty, START]];
          const joined = spectral ? spectral.advance(terms) : products(terms, ctx);
          carry.push({prefix: joined, inputs: retained, base});
        } else carry.push({prefix, inputs: retained, base});
      }
    }
    // Only transforms of the same processing window need to coexist.
    ctx.spectra = new WeakMap();
    for (const {mask, free, terms, nextInputs} of merged.values()) {
      const law = spectral ? spectral.advance(terms) : products(terms, ctx);
      if (spectral ? law.length : mass(law) > EPS)
        carry.push({prefix: law, inputs: nextInputs ?? root(free, next?.opening ?? 0), base: mask});
    }
    live = carry;
  }
  const result = new Map();
  for (const {prefix, base} of live) {
    if (!result.has(base)) result.set(base, []);
    add(result.get(base), spectral ? spectral.finish(prefix) : prefix);
  }
  return result;
}

function rerunLaw(plans, opening, ctx) {
  if (!plans.length) return START;
  const key = JSON.stringify([opening, plans.map(p => [p.goal, p.progress, p.rush, p.gift120, p.available])]);
  if (ctx.reruns.has(key)) return ctx.reruns.get(key);
  let result;
  if (plans.every(p => !p.rush?.length && !p.progress && !p.gift120)) {
    result = [orderedUp(plans.map(p => p.goal), opening)];
  } else {
    const steps = plans.map((p, i) => ({goal: p.goal, rush: p.rush, gift120: p.gift120,
      progress: p.progress, available: p.available, opening: i ? null : opening, free: 0}));
    result = checked(line(steps, 'up', ctx).get(0));
  }
  ctx.reruns.set(key, result);
  return result;
}

// A capped release may remove one copy from the corresponding rerun goal.
// Branches keep their identity until the rerun order is fixed. Identical
// first-copy reruns are exchangeable: only their remaining count matters.
function reference(plan, mode, ctx = context()) {
  const {debut = [], reprint = [], opening = 0} = plan;
  ctx.spend = budget();
  const withCredit = reprint.some(p => (mode === 'catalog' ? p.newCaps :
    mode === 'limited' ? p.limCaps : null)?.some(Boolean));
  const alike = !withCredit && reprint.every(p => p.goal === 1 && !p.fixed && !p.tail &&
    String(p.rush ?? []) === String(reprint[0].rush ?? []));
  const links = debut.filter(d => d.cross != null).map(d => d.cross);
  const steps = debut.map(d => ({...d, link: d.cross == null ? 0 : alike ? 1 : 2 ** links.indexOf(d.cross)}));
  const key = JSON.stringify([mode, steps.map(p => ({...p,
    newCaps: mode === 'catalog' ? p.newCaps : null, limCaps: mode === 'limited' ? p.limCaps : null}))]);
  if (!ctx.lines.has(key)) ctx.lines.set(key, line(steps, mode, ctx));
  const end = ctx.lines.get(key), terms = [];
  for (const [mask, law] of end) {
    const remaining = alike ? reprint.slice(mask) : reprint.map((p, i) =>
      ({...p, goal: p.goal - (links.includes(i) ? Math.floor(mask / 2 ** links.indexOf(i)) % 2 : 0)}))
      .map(p => !p.goal && p.tail && mode === 'six' ? {...p, goal: 1, fixed: p.tail, tail: 0} : p)
      .filter(p => p.goal);
    const extra = (withCredit || mode === 'six') && remaining.length ? line(remaining.map((p, i) =>
      ({...p, opening: i ? null : opening, free: 0})), mode, ctx).get(0) : rerunLaw(remaining, opening, ctx);
    terms.push([law, extra]);
  }
  return checked(products(terms, ctx));
}

// The residual account water belongs to exactly one pending series. If a
// future rush can leave water for a second series we retain its order too.
function completions(pending, water, nextId, ctx = context()) {
  ctx.spend = budget();
  if (!pending.length) return [{first: null, order: [], law: ONE, expectedRemaining: 0}];
  const orders = [], byShape = new Set();
  const choice = nextId != null ? pending.filter(p => p.id === nextId) : pending;
  if (!choice.length) throw new ModelLimit('指定的首个补完系列不在未完成列表内');
  function append(head, tail) {
    if (orders.length >= 720) throw new ModelLimit('待补系列顺序组合过多，请指定首个补完系列');
    const last = head.at(-1);
    const canCarry = p => p.available || p.rush?.some(t => t > p.progress);
    if (tail.length > 1 && (canCarry(last) || tail.some(canCarry))) {
      const seen = new Set();
      for (const p of tail) {
        const shape = [p.progress, p.available ?? 0, p.rush].join('/');
        if (!seen.has(shape)) append([...head, p], tail.filter(q => q !== p));
        seen.add(shape);
      }
      return;
    }
    const order = [...head, ...tail];
    const key = JSON.stringify([head[0].id, order.map(p => [p.progress, p.rush, p.available])]);
    if (byShape.has(key)) return;
    byShape.add(key);
    const law = rerunLaw(order, water, ctx)[0];
    orders.push({first: head[0].id, order: order.map(p => p.id), law, expectedRemaining: mean(law)});
  }
  const starts = new Set();
  for (const first of choice) {
    const shape = [first.progress, first.available ?? 0, first.rush].join('/');
    if (!starts.has(shape)) append([first], pending.filter(q => q !== first));
    starts.add(shape);
  }
  return orders;
}

function rank(joint, cost, count = 0, residual = ONE, value = VALUE) {
  const cdf = vec(residual.length + 1);
  residual.forEach((p, i) => { cdf[i + 1] = cdf[i] + p; });
  let score = 0;
  joint.forEach((row, e) => {
    const offset = value * (e - count);
    for (let i = 0; i < row.length; i++) {
      if (!row[i]) continue;
      const diff = (i - cost) * 1000 - offset;
      if (diff < 0) continue;
      const n = Math.floor(diff / 1000);
      if (n >= residual.length) score += row[i];
      else score += row[i] * (cdf[n] + (diff % 1000 ? 1 : .5) * residual[n]);
    }
  });
  return Math.min(100, Math.max(0, score * 100));
}

// Poisson-binomial, conditional on the observed off-target opportunities.
// O(observations * hits) with no factorials and no constant-k shortcut.
function conditional(events, which) {
  const key = which === 'new' ? 'kNew' : 'kNonMax';
  const hits = events.reduce((s, e) => s + Number(e[which]), 0);
  const opportunities = events.reduce((s, e) => s + e[key], 0);
  const details = {observed: hits, total: events.length, expected: opportunities / 7};
  if (!events.length || !opportunities) return {status: 'unscored', score: null, details,
    reason: !events.length ? '无歪六星样本' : which === 'new' ? '无 New 空间' : '无未满潜陪跑限定'};
  const law = vec(hits + 1);
  law[0] = 1;
  for (const event of events) {
    const p = event[key] / 7;
    if (!p) continue;
    for (let i = hits; i >= 1; i--) law[i] = law[i] * (1 - p) + law[i - 1] * p;
    law[0] *= 1 - p;
  }
  return {status: 'scored', score: Math.min(100, 100 * (sum(law) - .5 * law[hits])), details};
}

// The browser worker is long-lived. Only cache numerical distributions,
// never a result, a player id, a roster, a record or an observed score.
// Re-editing a quota/nickname or reopening an unchanged comparison should
// not require another long DP. The budget also limits many tiny entries.
const laws = new Map();
let bytes = 0;
const CACHE_LIMIT = 12 * 1024 * 1024;
function cachedLaw(key, calculate) {
  const previous = laws.get(key);
  if (previous) {
    laws.delete(key);
    laws.set(key, previous);
    return previous.law;
  }
  const law = calculate();
  const size = law.reduce((n,p) => n + p.byteLength, 2 * key.length);
  if (size <= CACHE_LIMIT) {
    while (bytes + size > CACHE_LIMIT || laws.size >= 64) {
      const first = laws.keys().next().value;
      bytes -= laws.get(first).size;
      laws.delete(first);
    }
    laws.set(key, {size, law});
    bytes += size;
  }
  return law;
}

function scoreReference(plan, mode, ctx) {
  function profile(p) {
    return [p.goal, p.opening, p.free, p.rush, p.tail, p.fixed, p.cap, p.cross, p.progress, p.available, p.gift120,
      mode === 'catalog' ? p.newCaps : mode === 'limited' ? p.limCaps : null];
  }
  const key = JSON.stringify(['cost', mode, plan.opening ?? 0,
    (plan.debut ?? []).map(profile), (plan.reprint ?? []).map(profile)]);
  return cachedLaw(key, () => {
    try {
      return reference(plan, mode, ctx);
    } finally {
      ctx.spectra = new WeakMap();
      ctx.operators.clear();
      ctx.uses.clear();
      if (ctx.kernels.size > 256) ctx.kernels.clear();
    }
  });
}

module.exports = {VALUE, reference, rank, conditional, completions, context, combine, checked, mass, line,
  products, ensure, scoreReference, cachedLaw};
