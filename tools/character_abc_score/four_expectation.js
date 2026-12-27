'use strict';

// The three details use the very same laws as their percentiles. A positive
// delta always denotes fewer draws. No values are rounded before subtraction.
const {VALUE} = require('./four_dp');
const V = VALUE / 1000;
const moments = new WeakMap();
function costMoments(law) {
  if (moments.has(law)) return moments.get(law);
  let prob = 0, paid = 0, credit = 0;
  law.forEach((row, n) => {
    let mass = 0;
    for (let c = 0; c < row.length; c++) {
      mass += row[c];
      paid += c * row[c];
    }
    prob += mass;
    credit += n * mass;
  });
  if (!(prob > 0)) throw new RangeError('参照没有可比较的概率');
  const result = {paid: paid / prob, credit: credit / prob};
  moments.set(law, result);
  return result;
}

function costComparison(metric, law, cost, actualNew = 0, remaining = [0], projected = false) {
  if (metric !== 'up' && metric !== 'catalog') return null;
  const m = costMoments(law);
  const catalog = metric === 'catalog';
  // Express the same catalog comparison in gross draws on the player's
  // side. This is an equivalent cost, never a forecast for a named off-UP.
  const adjustment = catalog ? (actualNew - m.credit) * V : 0;
  const expected = m.paid + adjustment;
  const min = Math.min(...remaining), max = Math.max(...remaining);
  const ranged = max - min > 1e-8;
  const actual = ranged ? null : cost + min;
  const data = {metric, unit: 'draws', observed: cost, actual, expected,
    delta: ranged ? null : expected - actual, projected, referencePaid: m.paid,
    rawDelta: ranged ? null : m.paid - actual};
  if (ranged) {
    data.actualRange = [cost + min, cost + max];
    data.deltaRange = [expected - cost - max, expected - cost - min];
    data.rawDeltaRange = [m.paid - cost - max, m.paid - cost - min];
  }
  if (catalog) Object.assign(data, {actualNew, expectedNew: m.credit, adjustment, value: V,
    adjustedActual: ranged ? null : actual - actualNew * V, adjustedExpected: m.paid - m.credit * V});
  return data;
}

// Distribution rows index the number of *real* sixes. The numerator can
// include a fixed number of standard/beginner draws on both sides.
function sixComparison(law, cost, k, fixed = 0) {
  let noSix = 0, positive = 0, expectedCost = 0, expectedSix = 0, avg = 0, points = 0;
  law.forEach((row, j) => {
    let p = 0, m = 0;
    for (let c = 0; c < row.length; c++) {
      const q = row[c];
      if (!q) continue;
      const charge = c + fixed;
      const diff = charge * k - cost * j;
      p += q;
      m += q * charge;
      // Zero output is worse than every positive output, tied with zero.
      points += q * (!j ? (k ? 1 : .5) : !k ? 0 : diff > 0 ? 1 : diff === 0 ? .5 : 0);
    }
    expectedCost += m;
    expectedSix += j * p;
    if (j) { positive += p; avg += m / j; }
    else noSix += p;
  });
  const total = noSix + positive;
  if (!(total > 0)) throw new RangeError('六星参照为空');
  const expected = positive ? avg / positive : null;
  const actual = k ? cost / k : null;
  return {score: Math.min(100, Math.max(0, 100 * points / total)),
    comparison: {metric: 'six', unit: 'drawsPerSix', observed: cost, six: k, fixed,
      actual, expected, delta: actual == null || expected == null ? null : expected - actual,
      expectedCost: expectedCost / total, expectedSix: expectedSix / total,
      noSixProbability: noSix / total, conditional: noSix / total > 1e-12, projected: false}};
}

module.exports = {costComparison, sixComparison, costMoments};
