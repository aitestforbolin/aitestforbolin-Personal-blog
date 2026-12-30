// Offline DOM checks for audit rendering and switching back to legacy episodes.
import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
class Element {
  constructor(tag='div') { this.tag=tag; this.children=[]; this.textContent=''; this.hidden=false; }
  appendChild(el) { this.children.push(el); }
  replaceChildren() { this.children=[]; }
  get text() { return this.textContent + this.children.map(c=>c.text).join(''); }
  all() { return [this,...this.children.flatMap(c=>c.all())]; }
}
const nodes=Object.fromEntries(['extractionAudit','auditVideos','auditSummary'].map(id=>[id,new Element()]));
const document={getElementById:id=>nodes[id],createElement:tag=>new Element(tag)};
const source=fs.readFileSync(new URL('../site/roundtable/roundtable.js',import.meta.url),'utf8');
const fn=source.slice(source.indexOf('  function renderExtractionAudit'),source.indexOf('  function jumpTo'));
const ctx=vm.createContext({document,URL,fmtTime:s=>`${Math.floor(s/60)}:${String(s%60).padStart(2,'0')}`});
vm.runInContext(fn,ctx);
const audit={totalVideoSeconds:13464,compressionRatio:8.4,totals:{totalTokens:78641,retryApiCalls:4,
 currentRunTotalTokens:3321,unknownUsageCalls:2},videos:[{title:'<script>alert(1)</script>',channelName:'王剑每日观察',
 url:'https://www.youtube.com/watch?v=eb_vZP4KruI',durationSeconds:4362,modeUsed:'audio',
 serviceTier:'standard',requestedTier:'flex',retryCount:2,cacheHit:true,
 tokens:{total:37306,prompt:14988,output:700,thoughts:21237}}]};
ctx.renderExtractionAudit(audit,1600);
assert.equal(nodes.extractionAudit.hidden,false);
assert.equal(nodes.auditVideos.children.length,1);
assert.match(nodes.auditVideos.text,/Flex → Standard · 重试2次/);
assert.match(nodes.auditVideos.text,/缓存 · 本次零调用/);
assert.match(nodes.auditSummary.text,/2次调用未返回用量/);
const warnings=nodes.auditVideos.all().filter(e=>e.className?.includes('is-warning'));
assert.equal(warnings.length,4); // media, tier, output, thoughts
assert.equal(nodes.auditVideos.all().filter(e=>e.tag==='script').length,0);
audit.videos[0].topicNavigation = [
 {seconds:1652,topic:"百元命案与代际剥夺"},
 {seconds:30,topic:"芯片出口"},
 {seconds:99999,topic:"越界定位"},
 {seconds:-1,topic:"负数定位"}
];
ctx.renderExtractionAudit(audit,1600);
const links=nodes.auditVideos.all().filter(e=>e.className==="rt-audit-topic");
assert.equal(links.length,2);
assert.equal(new URL(links[0].href).searchParams.get("t"),"1652s");
assert.equal(links[0].target,"_blank");
assert.match(links[0].text,/27:32百元命案/);
audit.costPricing={usdToHkd:7.8};
audit.totals.estimatedHkd=2.15724;
audit.totals.currentRunEstimatedHkd=0;
audit.totals.unpricedCalls=4;
audit.videos[0].costEstimate={estimatedHkd:1.480963,currentRunEstimatedHkd:0};
ctx.renderExtractionAudit(audit,1600);
assert.match(nodes.auditSummary.text,/约 HK\$2.16/);
assert.match(nodes.auditSummary.text,/本次新增 约 HK\$0.00/);
assert.match(nodes.auditVideos.text,/约 HK\$1.48/);
assert.match(nodes.auditVideos.text,/4次调用缺少用量或价格/);
ctx.renderExtractionAudit(undefined,1600);
assert.equal(nodes.extractionAudit.hidden,true);
assert.equal(nodes.auditVideos.children.length,0);
console.log('FRONTEND_OK: fallback badges, token alerts, cache, unreported usage, safe title, legacy hide');
