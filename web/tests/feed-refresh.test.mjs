import assert from 'node:assert/strict';
import test from 'node:test';
import {feedBatches, refreshFeeds} from '../src/feed-refresh.ts';

test('all verified feeds run in supported batches without duplicates', async () => {
  const feeds = Array.from({length: 12}, (_, index)=>`Feed ${index+1}`);
  assert.deepEqual(feedBatches([...feeds,'Feed 1']).map(batch=>batch.length), [3,3,3,3]);
  const requests=[], progress=[];
  const result = await refreshFeeds(feeds, async ({feeds})=>{
    requests.push(...feeds);
    return {added:feeds.length,existing:0,reports:feeds.map(company=>({company,selected:1}))};
  }, (checked,total)=>progress.push([checked,total]));
  assert.deepEqual(requests, feeds);
  assert.deepEqual(progress, [[3,12],[6,12],[9,12],[12,12]]);
  assert.equal(result.added, 12);
  assert.equal(result.failures, 0);
});

test('a failed batch and a failed provider do not stop later checks', async () => {
  const calls=[];
  const result = await refreshFeeds(['A','B','C','D','E','F','G'], async ({feeds})=>{
    calls.push(feeds);
    if (feeds.includes('D')) throw new Error('Request timed out');
    return {added:0,existing:1,reports:feeds.map(company=>({company,selected:1,error:company==='B'?'HTTP 429':undefined}))};
  }, ()=>{});
  assert.deepEqual(calls, [['A','B','C'],['D','E','F'],['G']]);
  assert.equal(result.failures, 4);
  assert.equal(result.existing, 2);
  assert.ok(result.notes.includes('D: Request timed out'));
  assert.ok(result.notes.includes('G: 1 matching vacancies'));
});

test('an expired owner session stops remaining requests', async () => {
  let calls = 0;
  await assert.rejects(refreshFeeds(['A','B','C','D'], async ()=>{
    calls++;
    throw Object.assign(new Error('Sign in again.'),{status:401});
  }, ()=>{}), /Sign in again/);
  assert.equal(calls, 1);
});
