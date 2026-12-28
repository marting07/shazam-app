'use strict';
// Only the input is read. The output remains silent.
class LabMic extends AudioWorkletProcessor {
 constructor(){
  super();
  this.block=new Int16Array(sampleRate/2);
  this.used=0;
  this.remaining=10;
 }
 process(inputs){
  const mono=inputs[0]?.[0];
  if(!mono)return true;
  for(const value of mono){
   this.block[this.used++]=Math.max(-1,Math.min(1,value))*32767;
   if(this.used===this.block.length){
    this.port.postMessage(this.block);
    this.used=0;
    if(--this.remaining===0)return false;
   }
  }
  return true;
 }
}
registerProcessor('lab-mic',LabMic);
