import test from 'node:test'
import assert from 'node:assert/strict'
import {inflateSync,crc32} from 'node:zlib'
import {png,inspect,bounds} from '../codec.mjs'

const frames=[20,147,5000].map((ms,i)=>({ms,image:{
  width:2,height:1,data:Uint8Array.of(i,7,19,255,0,0,0,i*100)
}}))
test('bounds and static input',async()=>{
  for(const args of [[0,1,1],[2049,1,1],[1000,1000,13],[1,1,61]]) assert.throws(()=>bounds(...args))
  bounds(400,500,60)
  for(const ms of [1,20.5,5001]) await assert.rejects(png([{...frames[0],ms}]))
  const data=new Uint8Array(await (await png(frames.slice(0,1))).arrayBuffer())
  assert.deepEqual(inspect(data,1),[2,1])
  data[41]^=1
  assert.throws(()=>inspect(data,1))
})
for(const loop of [true,false]) test('APNG chunks, timing and RGBA, loop='+loop,async()=>{
  const b=Buffer.from(await (await png(frames,loop)).arrayBuffer())
  assert.throws(()=>inspect(b,1))
  assert.equal(b.subarray(0,8).toString('hex'),'89504e470d0a1a0a')
  let seq=0,frame=0,pos=8
  const names=[]
  while(pos<b.length){
    const len=b.readUInt32BE(pos)
    const name=b.toString('ascii',pos+4,pos+8)
    names.push(name)
    const d=b.subarray(pos+8,pos+8+len)
    assert.equal(crc32(b.subarray(pos+4,pos+8+len)),b.readUInt32BE(pos+8+len))
    if(name==='acTL'){
      assert.equal(d.readUInt32BE(),3)
      assert.equal(d.readUInt32BE(4),loop?0:1)
    }
    if(['fcTL','fdAT'].includes(name)) assert.equal(d.readUInt32BE(),seq++)
    if(name==='fcTL'){
      assert.equal(d.readUInt16BE(20),frames[frame].ms)
      assert.equal(d.readUInt16BE(22),1000)
      assert.equal(d.readUInt16BE(24),0)
    }
    if(['IDAT','fdAT'].includes(name)){
      assert.deepEqual([...inflateSync(d.subarray(frame?4:0))],[0,...frames[frame++].image.data])
    }
    pos+=len+12
  }
  assert.deepEqual(names,'IHDR acTL fcTL IDAT fcTL fdAT fcTL fdAT IEND'.split(' '))
  assert.equal(pos,b.length)
})

import {coverage,maskedPixels} from '../circle.mjs'
for(const [w,h] of [[17,17],[26,17],[17,26]]) test('circle '+w+'x'+h,()=>{
  const original=new Uint8ClampedArray(w*h*4).fill(128)
  const mask=coverage(w,h)
  const result=maskedPixels(original,mask)
  assert.ok(original.every(x=>x===128))
  assert.equal(result[3],0)
  assert.equal(result[(Math.floor(h/2)*w+Math.floor(w/2))*4+3],128)
  assert.ok(mask.some(x=>x>0&&x<64))
  for(let i=0;i<mask.length;i++){
    assert.equal(mask[i],mask[mask.length-i-1])
    assert.equal(result[4*i+3],mask[i]*2)
  }
})

import {setDefault,setFrame} from '../timing.mjs'
test('custom timing follows reorder, survives matching defaults and resets',async()=>{
  const list=frames.map(f=>({...f}))
  setDefault(list,100)
  setFrame(list[1],320,100)
  setDefault(list,320)
  list.unshift(list.splice(1,1)[0])
  setDefault(list,70)
  assert.deepEqual(list.map(f=>f.ms),[320,70,70])
  setFrame(list[0],null,70)
  setDefault(list,112)
  assert.deepEqual(list.map(f=>f.ms),[112,112,112])
})
