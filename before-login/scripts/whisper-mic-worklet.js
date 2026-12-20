/* Downmix and average samples over each 16 kHz output interval. Using the actual
 * worklet sampleRate also handles phones which insist on a native 48 kHz clock.
 * Transfer only little-endian mono PCM, never a device-specific container. */
class OxygenWhisperPCM extends AudioWorkletProcessor {
  constructor() {
    super();
    this.closed = false;
    this.ratio = sampleRate / 16000;
    this.left = this.ratio;
    this.sum = 0;
    this.buffer = new ArrayBuffer(10240);
    this.view = new DataView(this.buffer);
    this.used = 0;
    this.port.onmessage = ({data}) => {
      if (data !== 'flush' || this.closed) return;
      this.closed = true;
      // Complete the last protocol frame with silence; at most 319.94 ms.
      if (this.left < this.ratio - 1e-8) this.put(this.sum / this.ratio);
      if (this.used) this.emit();
      this.port.postMessage('flushed');
    };
  }
  emit() {
    const ready = this.buffer;
    this.buffer = new ArrayBuffer(10240);
    this.view = new DataView(this.buffer);
    this.used = 0;
    this.port.postMessage(ready, [ready]);
  }
  put(x) {
    const v = Math.max(-1, Math.min(1, x));
    this.view.setInt16(this.used, Math.round(v * (v < 0 ? 32768 : 32767)), true);
    this.used += 2;
    if (this.used === 10240) this.emit();
  }
  process(inputs) {
    if (this.closed || !Number.isFinite(this.ratio) || this.ratio < 1) return false;
    const channels = inputs[0];
    if (!channels || !channels.length) return true;
    for (let i = 0; i < channels[0].length; i++) {
      let x = 0;
      for (const c of channels) x += c[i];
      x /= channels.length;
      let remaining = 1;
      while (remaining > 1e-8) {
        const take = Math.min(this.left, remaining);
        this.sum += x * take;
        this.left -= take;
        remaining -= take;
        if (this.left < 1e-8) {
          this.put(this.sum / this.ratio);
          this.left = this.ratio;
          this.sum = 0;
        }
      }
    }
    return true;
  }
}
registerProcessor('oxygen-whisper-pcm', OxygenWhisperPCM);
