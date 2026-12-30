import { voiceApi } from './api';

/** Records from the microphone. All speech in the app goes through here, then to our own server. */
export interface Recording {
  /** Ends the recording and returns the audio, or null if nothing was captured. */
  stop: () => Promise<Blob | null>;
  /** Discards the recording and releases the microphone. */
  cancel: () => void;
}

const EXTENSIONS: Record<string, string> = { 'audio/webm': 'webm', 'audio/mp4': 'm4a', 'audio/ogg': 'ogg' };

export function isVoiceSupported(): boolean {
  // mediaDevices is missing on pages not served over HTTPS (localhost is exempt).
  return typeof window !== 'undefined' && !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== 'undefined';
}

export async function startRecording(): Promise<Recording> {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 } });
  const release = () => stream.getTracks().forEach((track) => track.stop());
  try {
    const mimeType = Object.keys(EXTENSIONS).find((type) => MediaRecorder.isTypeSupported(type));
    const recorder = new MediaRecorder(stream, { mimeType, audioBitsPerSecond: 32000 });
    const chunks: Blob[] = [];
    recorder.ondataavailable = (e) => { if (e.data.size > 0) chunks.push(e.data); };
    // Registered now, so it also settles if the recorder ends by itself (e.g. the mic is unplugged).
    const stopped = new Promise<void>((resolve) => { recorder.onstop = () => { release(); resolve(); }; });
    recorder.start();
    const end = () => { if (recorder.state !== 'inactive') recorder.stop(); };
    return {
      stop: async () => {
        end();
        await stopped;
        return chunks.length ? new Blob(chunks, { type: recorder.mimeType }) : null;
      },
      cancel: () => { end(); release(); },
    };
  } catch (err) {
    release();
    throw err;
  }
}

export async function transcribe(audio: Blob): Promise<string> {
  const ext = EXTENSIONS[audio.type.split(';')[0]] || 'webm';
  const { data } = await voiceApi.transcribe(new File([audio], `voice.${ext}`, { type: audio.type }));
  return data.text;
}
