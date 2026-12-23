/* Downmix and average samples over each 16 kHz output interval. Using the actual
 * worklet sampleRate also handles phones which insist on a native 48 kHz clock.
 * Transfer only little-endian mono PCM, never a device-specific container. */
class OxygenWhisperPCM extends AudioWorkletProcessor {
  constructor() {
    super();
    this.closed = false;
    this.bytesProduced = 0;
    this.ratio = sampleRate / 16000;
    this.left = this.ratio;
    this.sum = 0;
    this.buffer = new ArrayBuffer(10240);
    this.view = new DataView(this.buffer);
    this.used = 0;
    this.port.onmessage = ({data}) => {
      if (this.closed) return;
      if (data?.type === 'draft-boundary' && Number.isSafeInteger(data.epoch)) {
        // This ordered marker includes the partial buffer not yet delivered to the UI.
        // Exclude the next output sample too if its averaging interval already began.
        const offset = this.bytesProduced + (this.left < this.ratio - 1e-8 ? 2 : 0);
        this.port.postMessage({type:'draft-boundary', epoch:data.epoch, offset});
        return;
      }
      if (data !== 'flush') return;
      this.closed = true;
      // Send only whole captured PCM samples. No zero padding counts as recorded time.
      if (this.used) this.emit();
      this.port.postMessage('flushed');
    };
  }
  emit() {
    const ready = this.used === this.buffer.byteLength ? this.buffer : this.buffer.slice(0, this.used);
    this.buffer = new ArrayBuffer(10240);
    this.view = new DataView(this.buffer);
    this.used = 0;
    this.port.postMessage(ready, [ready]);
  }
  put(x) {
    const v = Math.max(-1, Math.min(1, x));
    this.view.setInt16(this.used, Math.round(v * (v < 0 ? 32768 : 32767)), true);
    this.used += 2;
    this.bytesProduced += 2;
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
registerProcessor('oxygen-whisper-pcm-v2', OxygenWhisperPCM);
