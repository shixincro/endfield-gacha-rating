'use strict';

// Independent families use real outputs as weights. A zero-output
// family gets one vote only if its expected output strictly exceeds one.
// Keep original expected weights for an all-zero comparison.
function combine(groups, {emptyReason = '没有可比较的抽卡投入', outputs, keepReferenceWeight = false} = {}) {
  const expected = {};
  const floorGroups = [];
  const weights = {};
  for (const [zone, parts] of Object.entries(groups)) {
    const count = outputs?.[zone];
    const mean = parts.reduce((n, part) => n + part.weight, 0);
    if (outputs && (!Number.isSafeInteger(count) || count < 0)) throw new Error('实际出货数无效');
    expected[zone] = mean;
    if (count === 0 && mean > 1) floorGroups.push(zone);
    weights[zone] = count === 0 && mean > 1 ? 1 : count;
  }
  // Preserve the v6 fallback only when every weight is zero AFTER the floor.
  const groupWeights = outputs && Object.values(weights).some(n => n > 0) ? weights : undefined;
  let weight = 0;
  let lower = 0;
  let upper = 0;
  let referenceWeight = 0;
  for (const [zone, parts] of Object.entries(groups)) {
    const scale = groupWeights && expected[zone] > 0 ? groupWeights[zone] / expected[zone] : 1;
    for (const part of parts) {
      const [lo, hi] = part.scoreRange ?? [part.score, part.score];
      if (!Number.isFinite(lo) || !Number.isFinite(hi) || lo < 0 || hi > 100 || hi < lo ||
          !Number.isFinite(part.weight) || part.weight < 0) throw new Error('候选分数或权重无效');
      const partWeight = part.weight * scale;
      weight += partWeight;
      lower += partWeight * lo;
      upper += partWeight * hi;
      referenceWeight += part.weight;
    }
  }
  if (!(weight > 0)) return {status: 'unscored', score: null, reason: emptyReason};
  const details = {groups, weight: keepReferenceWeight ? referenceWeight : weight,
    ...(outputs ? {groupOutputs: outputs, groupExpected: expected, floorGroups,
      weightSource: groupWeights ? 'effective-output-with-floor' : 'all-zero-reference'} : {}),
    ...(groupWeights ? {groupWeights} : {})};
  const clamp = n => Math.max(0, Math.min(100, n / weight));
  if (upper > lower + 1e-10 * weight) {
    const scoreRange = [clamp(lower), clamp(upper)];
    return {status: 'range', score: null, details: {...details, scoreRange},
      reason: '待补完顺序未定，合分范围 ' + scoreRange.map(x => x.toFixed(2)).join('–') + ' 分'};
  }
  return {status: 'scored', score: clamp(lower), details};
}

module.exports = {combine};
