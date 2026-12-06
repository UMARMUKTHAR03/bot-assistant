"use strict";

class MicCapture extends AudioWorkletProcessor {
    process(inputs) {
        const samples = inputs[0][0];
        if (samples) {
            const copy = samples.slice();
            this.port.postMessage(copy, [copy.buffer]);
        }
        // The output stays silent so the microphone is never played to speakers.
        return true;
    }
}

registerProcessor("mic-capture", MicCapture);
