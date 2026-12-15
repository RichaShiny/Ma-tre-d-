/* Stateful linear resampling for the local demonstration. */
class PCMWorklet extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.rate = options.processorOptions.rate;
    this.step = sampleRate / this.rate;
    this.position = 0;
    this.samples = [];
    this.frame = [];
  }
  process(inputs) {
    const channel = inputs[0]?.[0];
    if (!channel) return true;
    for (const x of channel) this.samples.push(x);
    while (this.position + 1 < this.samples.length) {
      const i = Math.floor(this.position), f = this.position - i;
      const x = Math.max(-1, Math.min(1, this.samples[i]*(1-f)+this.samples[i+1]*f));
      this.frame.push(x < 0 ? Math.round(x*32768) : Math.round(x*32767));
      this.position += this.step;
      if (this.frame.length >= this.rate/50) {
        const buffer = new ArrayBuffer(this.frame.length*2);
        const view = new DataView(buffer);
        this.frame.forEach((v,i)=>view.setInt16(i*2,v,true));
        this.port.postMessage(buffer,[buffer]);
        this.frame = [];
      }
    }
    const remove = Math.min(Math.floor(this.position), Math.max(0,this.samples.length-1));
    this.samples.splice(0,remove);
    this.position -= remove;
    return true;
  }
}
registerProcessor("pcm-capture", PCMWorklet);
