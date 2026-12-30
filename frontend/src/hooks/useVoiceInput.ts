import { useCallback, useEffect, useRef, useState } from 'react';
import { isVoiceSupported, startRecording, transcribe, type Recording } from '../services/voice';
import { cancelSpeech } from '../utils/tts';
import { getErrorMessage } from '../utils/format';

export type VoiceState = 'idle' | 'starting' | 'recording' | 'transcribing';

interface Options {
  onText: (text: string) => void;
  onError: (message: string) => void;
  /** The recording ends and is transcribed by itself after this long. */
  maxSeconds?: number;
}

function micError(err: any): string {
  if (err?.name === 'NotAllowedError') return 'Microphone access denied. Allow it in your browser and try again.';
  if (err?.name === 'NotFoundError') return 'No microphone found.';
  return 'Could not start the microphone. Please try again.';
}

/** Push-to-talk: record, transcribe, hand over the text. Leaving the page releases the microphone. */
export function useVoiceInput({ onText, onError, maxSeconds = 60 }: Options) {
  const [state, setState] = useState<VoiceState>('idle');
  const stateRef = useRef<VoiceState>('idle');
  const recordingRef = useRef<Recording | null>(null);
  const timerRef = useRef<number>();
  // Goes up whenever the current attempt is dropped, so its late results are ignored.
  const attemptRef = useRef(0);
  const callbacks = useRef({ onText, onError });
  callbacks.current = { onText, onError };

  const change = useCallback((next: VoiceState) => { stateRef.current = next; setState(next); }, []);

  const cancel = useCallback(() => {
    attemptRef.current += 1;
    window.clearTimeout(timerRef.current);
    recordingRef.current?.cancel();
    recordingRef.current = null;
    change('idle');
  }, [change]);

  useEffect(() => cancel, [cancel]);

  const stop = useCallback(async () => {
    const recording = recordingRef.current;
    if (stateRef.current !== 'recording' || !recording) return;
    window.clearTimeout(timerRef.current);
    recordingRef.current = null;
    change('transcribing');
    const attempt = attemptRef.current;
    let text = '';
    let error = '';
    try {
      const audio = await recording.stop();
      if (audio && attempt === attemptRef.current) text = await transcribe(audio);
      if (!text) error = "Sorry, I didn't catch that. Please try again.";
    } catch (err) {
      error = getErrorMessage(err, 'Could not process your voice. Please try again.');
    }
    if (attempt !== attemptRef.current) return;
    change('idle');
    if (error) callbacks.current.onError(error);
    else callbacks.current.onText(text);
  }, [change]);

  const start = useCallback(async () => {
    if (stateRef.current !== 'idle') return;
    if (!isVoiceSupported()) {
      callbacks.current.onError('Voice input needs a secure (https) page and a browser that can record audio.');
      return;
    }
    cancelSpeech(); // otherwise the microphone hears the reply being read out
    change('starting');
    const attempt = ++attemptRef.current;
    try {
      const recording = await startRecording();
      if (attempt !== attemptRef.current) { recording.cancel(); return; }
      recordingRef.current = recording;
      change('recording');
      timerRef.current = window.setTimeout(stop, maxSeconds * 1000);
    } catch (err) {
      if (attempt !== attemptRef.current) return;
      change('idle');
      callbacks.current.onError(micError(err));
    }
  }, [change, stop, maxSeconds]);

  const toggle = useCallback(() => (stateRef.current === 'recording' ? stop() : start()), [start, stop]);

  return { state, toggle, cancel };
}
