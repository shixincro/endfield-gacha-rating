// For an isolated loopback test instance with an empty history and synthetic PNGs only.
'use strict';
const assert=require('node:assert/strict');
const path=require('node:path');
const root=path.resolve(__dirname,'../..');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE_PATH||require.resolve('playwright',{paths:[root,path.resolve(root,'../../tools/gacha_rating_app')]}));
const [url,folder]=process.argv.slice(2);
assert(/^http:\/\/127\.0\.0\.1:\d+\/$/.test(url)&&folder,'Pass a loopback URL and a synthetic fixture directory.');
const names=['debut','reprint','celebration','standard','beginner'];
const file=k=>path.resolve(folder,k+'.png');
(async()=>{
 const browser=await chromium.launch({headless:true,channel:process.env.BROWSER_CHANNEL||'msedge'});
 const ctx=await browser.newContext({viewport:{width:390,height:844}});
 const page=await ctx.newPage(),errors=[];
 page.on('pageerror',e=>{errors.push(e.message);console.error(e.message);});
 page.setDefaultTimeout(120000);
 try{
  await page.goto(url);
  await page.waitForFunction(()=>typeof characterVersion==='string'&&characterVersion.includes('v8'));
  const history=()=>page.evaluate(()=>api('/api/sessions'));
  assert.equal((await history()).length,0,'Use an isolated synthetic history.');
  const select=async(slot,name=slot)=>page.locator(slot==='debut'?'#images':'#image-'+slot).setInputFiles(file(name));
  const slots=page.locator('#poolSlots .pool-slot'),submit=page.locator('#import');
  const layout=()=>slots.evaluateAll(nodes=>nodes.map(el=>{
    const {x,y,width,height}=el.getBoundingClientRect();return {x,y,width,height,slot:el.dataset.slot};
  }));
  const mobile=await layout();
  assert.deepEqual(mobile.map(s=>s.slot),names);
  assert(mobile[0].width>=mobile[1].width*2 && mobile[0].y<mobile[1].y);
  assert(mobile[1].y===mobile[2].y && mobile[3].y===mobile[4].y && mobile[3].y>mobile[1].y);
  assert(await submit.isDisabled());
  await page.setViewportSize({width:1440,height:900});
  const wide=await layout();
  assert(wide.every(s=>s.y===wide[0].y&&s.height===wide[0].height&&Math.abs(s.width-wide[0].width)<1));
  await slots.nth(3).evaluate(el=>{
    const dt=new DataTransfer();
    dt.items.add(new File(['synthetic'],'a'.repeat(160)+'.png',{type:'image/png'}));
    el.dispatchEvent(new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer:dt}));
  });
  assert(await submit.isDisabled());assert.match(await page.locator('#poolHint').innerText(),/还需选择限定池/);
  assert.equal(await page.locator('#image-standard').evaluate(el=>el.files.length),1);
  await select('debut');assert(await submit.isEnabled());
  await page.locator('#useRecord').click();assert(await submit.isDisabled());
  assert(await page.locator('#screenshotPanel').isHidden());
  await page.locator('#useScreenshots').click();assert(await submit.isEnabled());
  assert.equal(await page.locator('#fileCount').innerText(),'已选 2 张');
  await slots.nth(0).getByRole('button',{name:'移除限定池截图'}).click();
  assert(await submit.isDisabled());
  await page.setViewportSize({width:320,height:760});
  assert(await slots.evaluateAll(nodes=>nodes.every(n=>n.scrollWidth<=n.clientWidth+1)));
  await select('debut');await select('standard','debut');
  await submit.click();await page.waitForFunction(()=>!busy);
  assert.match(await page.locator('#error').innerText(),/限定池和常驻池选了同一张截图/);
  assert.equal((await history()).length,0);
  await page.setViewportSize({width:390,height:844});
  for(const slot of [...names].reverse())await select(slot);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await page.locator('#import').click();
  await page.waitForFunction(()=>document.getElementById('imageReviewDialog').open||!busy);
  if(!(await page.locator('#imageReviewDialog').isVisible()))throw Error(await page.locator('#error').textContent());
  const text=await page.locator('#imageReviewBody').innerText();
  console.log(text);
  for(const t of [20,30,132,209,40])assert(text.includes(t+' 抽'));
  assert.equal((await history()).length,0);
  await page.locator('#imageReviewAccept').click();
  await page.waitForFunction(()=>!busy);
  const facts=async()=>page.evaluate(()=>({
    id:session?.id,files:session?.documents.map(d=>d.screenshotFamily||'debut'),
    regular:session?.ledger.character.pools.length,
    total:session?.result.axes.characterSix.details?.comparison,
    cards:Object.fromEntries(Object.entries(session?.result.character?.specialPools||{}).map(([k,v])=>[k,v.reason||v.actual.total])),
    views:Object.keys(session?.result.character?.fourScores?.views||{}),
    comparison:session?.result.axes.up.details?.comparison,
    warnings:session?.result.warnings,rank:session?.result.axes.characterSix.score,
    opening:session?.result.character?.specialPools?.celebration?.actual?.owned,
    error:document.getElementById('error').innerText,issues:session?.ledger.issues,review:document.getElementById('resultsDialog').open
  }));
  const original=await facts(); console.log(JSON.stringify(original));
  assert.deepEqual(original.files,names);
  assert.equal(original.regular,1);assert.equal(original.total.fixed,249);
  assert.equal(original.total.six,10);
  assert.deepEqual(original.cards,{reprint:30,celebration:132,standard:209,beginner:40});
  assert.equal((await history()).length,1);
  assert.equal(original.review,false);
  const details=page.locator('.four-details');
  await details.locator(':scope > summary').click();
  assert.equal(await details.locator('.score-comparison').count(),3);
  const table=details.locator('.six-breakdown');
  assert.deepEqual(await table.locator('tbody th').allTextContents(),['限定池','复刻池','辉光庆典池','常驻池','新手池']);
  assert.deepEqual(await table.locator('tfoot td').allTextContents(),['431','20','421','10']);
  assert.match(await details.locator('.six-equation').innerText(),/421 抽 ÷ 10 个六星 = 42\.10 抽／六星/);
  await page.locator('.special-score-details > summary').click();
  assert.equal(await page.locator('.pool-score').count(),4);
  assert.match(await page.locator('.special-score-details').innerText(),/第 120 抽赠自选/);
  await page.setViewportSize({width:320,height:760});
  assert(await page.locator('#radar').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
  await page.setViewportSize({width:390,height:844});
  for(const scope of ['debut','reprint','celebration','mixed']){
    await page.locator('.score-scope [data-scope="'+scope+'"]').click();
    assert(await details.evaluate(d=>d.open));
    assert.equal(await details.locator('.score-comparison').count(),3);
    assert.doesNotMatch(await details.innerText(),/undefined|NaN|雷达另含庆典|分组权重/);
    const summary=page.locator('.special-score-details');
    assert.equal(await summary.count(),scope==='debut'?0:1);
    if(scope==='celebration'){
      assert.match(await summary.textContent(),/有效 UP/);
      assert.doesNotMatch(await summary.textContent(),/重构|常驻/);
    }
    assert(await page.locator('#radar').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    const expected=await page.evaluate(k=>session.result.character.fourScores.views[k],scope);
    const rows=expected.characterSix.details.lines;
    assert.equal(await table.locator('tbody tr').count(),scope==='mixed'?5:1);
    assert.deepEqual(await table.locator('tbody td').allTextContents(),rows.flatMap(s=>[s.main,s.rush,s.cost,s.observed].map(String)));
    for(const [axis,key] of [['up','up'],['characterSix','characterSix'],['limited','catalog']]){
      const c=expected[key].details.comparison;
      const text=await details.locator('[data-axis="'+axis+'"]').innerText();
      assert(text.includes(c.expected.toFixed(2))&&text.includes(Math.abs(c.delta).toFixed(2)),text);
    }
  }
  await page.locator('#openResults').click();
  assert.equal(await page.locator('#specialReview .pool-source-lines').count(),4);
  const festival=page.locator('#specialReview .pool-source-lines').nth(1);
  await festival.locator('summary').first().click();
  assert.match(await festival.innerText(),/辉光庆典池/);
  assert.match(await festival.innerText(),/加急第 1 批/);
  const pos=page.locator('#specialReview input[type=text]');
  await pos.fill('1,2,30');
  await page.locator('#resultsApply').click();
  await page.waitForFunction(()=>!document.getElementById('resultsDialog').open&&document.getElementById('calculating').hidden);
  const edited=await facts(); console.log('after tickets',JSON.stringify(edited));
  assert.equal(edited.total.observed,original.total.observed-3);
  if(!(await details.evaluate(el=>el.open)))await details.locator(':scope > summary').click();
  assert.deepEqual(await table.locator('tfoot td').allTextContents(),['431','20','418','10']);
  assert.equal(edited.comparison.observed,original.comparison.observed-3);
  const saved=await page.evaluate(()=>JSON.parse(JSON.stringify(session)));
  assert.deepEqual(saved.ledger.character.specialPools.celebration.freeDrawPositions,[1,2,30]);
  await page.reload();
  await page.waitForFunction(()=>typeof characterVersion==='string'&&characterVersion.includes('v8'));
  await page.evaluate(id=>openSavedSession(id),original.id);
  const reopened=await facts();
  assert.equal(reopened.rank,edited.rank);assert.deepEqual(reopened.total,edited.total);
  assert.deepEqual(reopened.files,names);
  assert(await page.evaluate(()=>session.documents.every(d=>window.BrowserRating?!!window.BrowserRating.evidenceURL(d.sourceImage):d.sourceImage.startsWith('/data/'+session.id+'/'))));
  const restored=await page.evaluate(s=>api('/api/restore',s),saved);
  assert.deepEqual(restored.result.axes.characterSix.details.comparison,edited.total);
  assert.notEqual(restored.id,original.id);
  await select('debut');await select('standard','beginner');
  await page.locator('#import').click();
  await page.waitForFunction(()=>document.getElementById('imageReviewDialog').open||!busy);
  assert.match(await page.locator('#imageReviewBody').innerText(),/可能是新手池/);
  await page.locator('#imageReviewCancel').click();await page.waitForFunction(()=>!busy);
  assert.equal((await history()).length,2);
  await page.locator('#poolSlots button[aria-label="移除常驻池截图"]').click();
  await select('debut','beginner');await page.locator('#import').click();
  await page.waitForFunction(()=>document.getElementById('imageReviewDialog').open||!busy);
  assert.match(await page.locator('#imageReviewBody').innerText(),/可能是新手池/);
  assert(await page.locator('#imageReviewAccept').isHidden());
  await page.locator('#imageReviewCancel').click();await page.waitForFunction(()=>!busy);
  assert.equal((await history()).length,2);
  await select('debut','reprint');await page.locator('#import').click();await page.waitForFunction(()=>!busy);
  assert.match(await page.locator('#error').innerText(),/复刻/);
  assert.equal((await history()).length,2);
  await select('debut');await page.locator('#import').click();await page.waitForFunction(()=>!busy);
  assert.equal((await history()).length,3);
  assert.deepEqual((await facts()).files,['debut']);
  assert.deepEqual(errors,[]);
  console.log('PASS five-pool UI, scope switches, free draws, reopen/restore and 40-draw cancellation');
 }finally{await browser.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
