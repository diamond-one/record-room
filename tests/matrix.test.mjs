import test from 'node:test';
import assert from 'node:assert/strict';
import {drawMatrix} from '../matrix.js';

test('display skips unchanged pixels but repaints time, needle, speed, state and new grooves',()=>{
 let paints=0;
 const context={fillRect(){paints++;},beginPath(){},arc(){},fill(){}};
 const attributes=new Map();
 const canvas={width:192,height:288,getContext:()=>context,getAttribute:k=>attributes.get(k),setAttribute:(k,v)=>attributes.set(k,v)};
 const state={time:1,duration:100,rate:1};
 drawMatrix(canvas,state);
 for(let i=0;i<100;i++)drawMatrix(canvas,state);
 assert.equal(paints,1);
 for(const update of [{time:2},{time:8},{rate:1.25},{state:'Playing'},{local:true,grooves:new Float32Array([.2,.8])}]){
  Object.assign(state,update);drawMatrix(canvas,state);
 }
 assert.equal(paints,6);
 assert.match(attributes.get('aria-label'),/Vinyl.*Playing/);
 canvas.width=384;drawMatrix(canvas,state);assert.equal(paints,7);
});
