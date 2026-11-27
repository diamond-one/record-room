import test from 'node:test';
import assert from 'node:assert/strict';
import {nextQueueRecord} from '../interactions.js';

test('automatic playback advances in order, wraps, and skips failed uploads',()=>{
 const records=['a','b','c','d'].map(id=>({id}));
 assert.equal(nextQueueRecord(records,'a').id,'b');
 assert.equal(nextQueueRecord(records,'d').id,'a');
 assert.equal(nextQueueRecord(records,'a',new Set(['b','c'])).id,'d');
 assert.equal(nextQueueRecord(records,'removed').id,'a');
});

test('a run of unavailable records terminates instead of retrying forever',()=>{
 const records=['a','b','c'].map(id=>({id})),failed=new Set();
 let current=records[0],attempts=[];
 while(current){attempts.push(current.id);failed.add(current.id);current=nextQueueRecord(records,current.id,failed);}
 assert.deepEqual(attempts,['a','b','c']);
 assert.equal(nextQueueRecord([],'a'),null);
 assert.equal(nextQueueRecord([{id:'a'},{id:'a'}],'a'),null);
 assert.deepEqual(records.map(r=>r.id),['a','b','c']);
});
