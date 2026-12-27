'use strict';

// Keep this literal: server.py exposes it so opened history is recalculated.
const VERSION = 'character-four-v8-joint-six-mean-v1';
const ledger = require('./character_ledger');
const {scoreResults, LIMITS} = require('./character_result_score');
const {prepare, FlatInputError} = require('../character_abc_score/ledger');
const {InputError} = require('../character_abc_score/special_pools');
const {scoreFour} = require('../character_abc_score/four_score');

function scoreCharacter(record) {
  const checked = ledger.scoreCharacter(record);
  if (!checked.counts || !record?.pools || !record.pools.length && !record.specialPools)
    return {...checked, version: VERSION};
  let fallback;
  try {
    if (checked.counts.main > LIMITS.mainDraws || checked.counts.six > LIMITS.sixEvents)
      throw new FlatInputError('记录超过本地合成分布的安全计算上限');
    const first = record.pools[0];
    const knownSkip = record.completeHistory === true && first?.index > 0 &&
      first.interruptionBefore !== true && first.freeAllowance == null && first.freeDrawPositions == null;
    const source = knownSkip ? {...record, pools: [{...first, freeAllowance: 10}, ...record.pools.slice(1)]} : record;
    // An importer may record a gap without invalidating a documented
    // opening, draw position or allowance. Match the ledger's scoped gate.
    const projection = source.completeHistory !== true && Array.isArray(source.issues) ?
      {...source, issues: source.issues.filter(i => i?.code !== 'incomplete_history')} : source;
    const prepared = record.pools.length ? prepare(projection) : null;
    for (const p of record.pools) {
      const tokens = p.tokens ?? [];
      if (!Array.isArray(tokens) || tokens.length !== Math.floor(p.total / 240) ||
          tokens.map(x => x?.at ?? x).sort((a, b) => a - b).some((n, i) => n !== (i + 1) * 240))
        throw new FlatInputError('240 信物明细未确认');
    }
    return scoreFour(record, prepared, checked, VERSION);
  } catch (e) {
    if (!(e instanceof FlatInputError || e instanceof InputError)) throw e;
    fallback = e.message;
  }
  // Unknown origins, incomplete evidence or scoped identity conflicts must
  // not be turned into a seemingly complete joint percentile.
  const old = scoreResults(record, checked, ledger, {fallback});
  return {...old, version: VERSION, compatibilityReason: fallback,
    warnings: [...old.warnings, '四分暂不可用，保留可核对的区间评分。' + fallback]};
}

module.exports = {...ledger, VERSION, scoreCharacter};
