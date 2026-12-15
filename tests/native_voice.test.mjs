import test from "node:test";
import assert from "node:assert/strict";
import {Playback} from "../app/native_voice.mjs";
test("interrupt stops scheduled audio and clears playback clock",()=>{
  const sources=[];
  const context={currentTime:1,destination:{},createBuffer:(_c,n)=>({getChannelData:()=>new Float32Array(n)}),
    createBufferSource:()=>{const source={connect(){},start(t){this.time=t},stop(){this.stopped=true}};sources.push(source);return source}};
  const p=new Playback(context);
  assert.equal(p.push(new ArrayBuffer(480),24000),true);
  assert.equal(sources[0].time,1);
  p.clear();
  assert.equal(sources[0].stopped,true);
  assert.equal(p.next,1);
  assert.equal(p.sources.size,0);
});
