export class Playback {
  constructor(context, maxSeconds=2) {
    this.context=context; this.maxSeconds=maxSeconds; this.sources=new Set(); this.next=0;
  }
  clear() {
    for (const s of this.sources) { try { s.stop(); } catch {} }
    this.sources.clear(); this.next=this.context.currentTime;
  }
  push(bytes, rate) {
    if (!bytes.byteLength || bytes.byteLength%2) return false;
    const start=Math.max(this.context.currentTime,this.next);
    const duration=bytes.byteLength/2/rate;
    if(start+duration-this.context.currentTime>this.maxSeconds) {this.clear();return false;}
    const view=new DataView(bytes);
    const buffer=this.context.createBuffer(1,bytes.byteLength/2,rate);
    const samples=buffer.getChannelData(0);
    for(let i=0;i<samples.length;i++) samples[i]=view.getInt16(i*2,true)/32768;
    const source=this.context.createBufferSource();
    source.buffer=buffer; source.connect(this.context.destination);
    this.sources.add(source);source.onended=()=>this.sources.delete(source);
    source.start(start);this.next=start+duration;
    return true;
  }
}
if(typeof document!=="undefined") {
  const status=document.querySelector("#status"),start=document.querySelector("#start"),
        stop=document.querySelector("#stop"),provider=document.querySelector("#provider");
  let current=null;
  function finish(session,message) {
    if(current!==session)return;
    current=null;session.playback?.clear();session.stream?.getTracks().forEach(t=>t.stop());
    session.node?.disconnect();session.source?.disconnect();session.silent?.disconnect();
    session.socket?.close();session.context?.close().catch(()=>{});
    status.textContent=message;start.disabled=false;stop.disabled=true;
  }
  start.onclick=async()=>{
    if(current)return;
    const session={};current=session;start.disabled=true;stop.disabled=false;
    status.textContent="Requesting microphone permission…";
    try{
      session.context=new AudioContext();
      await session.context.resume();
      session.stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true}});
      if(current!==session){session.stream.getTracks().forEach(t=>t.stop());return;}
      session.playback=new Playback(session.context);
      const scheme=location.protocol==="https:"?"wss:":"ws:";
      const socket=new WebSocket(scheme+"//"+location.host+"/api/native-voice/"+provider.value);
      session.socket=socket;socket.binaryType="arraybuffer";
      status.textContent="Connecting to provider…";
      socket.onmessage=async event=>{
        if(current!==session)return;
        try{
          if(event.data instanceof ArrayBuffer){
            if(session.outputRate && !session.playback.push(event.data,session.outputRate))
              finish(session,"Playback buffer exceeded; session stopped.");
            return;
          }
          const msg=JSON.parse(event.data);
          if(msg.event==="ready" && !session.node && !session.initializing){
            session.initializing=true;
            session.outputRate=msg.output_rate;
            await session.context.audioWorklet.addModule("/assets/pcm-worklet.js");
            if(current!==session)return;
            session.source=session.context.createMediaStreamSource(session.stream);
            session.node=new AudioWorkletNode(session.context,"pcm-capture",{processorOptions:{rate:msg.input_rate}});
            session.silent=session.context.createGain();session.silent.gain.value=0;
            session.source.connect(session.node).connect(session.silent).connect(session.context.destination);
            session.node.port.onmessage=e=>{
              if(current!==session||socket.readyState!==WebSocket.OPEN)return;
              if(socket.bufferedAmount>65536){finish(session,"Network backpressure; session stopped.");return;}
              socket.send(e.data);
            };
            status.textContent="Connected. Speak about fictional restaurant policies.";
          }else if(msg.event==="interrupt"){session.playback.clear();}
          else if(msg.event==="error"){finish(session,msg.message);}
        }catch{finish(session,"Audio processing failed.");}
      };
      socket.onerror=()=>finish(session,"Connection failed. Check local configuration.");
      socket.onclose=()=>finish(session,"Session closed.");
    }catch{finish(session,"Microphone or audio setup failed.");}
  };
  stop.onclick=()=>{if(current)finish(current,"Stopped.");};
}
