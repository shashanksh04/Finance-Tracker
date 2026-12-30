let muted = false;

export function setTtsMuted(value: boolean) {
  muted = value;
}

export function isTtsSupported(): boolean {
  return typeof window !== 'undefined' && 'speechSynthesis' in window;
}

// Browsers load voices in the background; asking early makes them ready for the first reply.
if (isTtsSupported()) window.speechSynthesis.getVoices();

function stripMarkdown(text: string): string {
  return text
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/`([^`]*)`/g, '$1')
    .replace(/^[ \t:|-]*-{3,}[ \t:|-]*$/gm, '') // table separators and rules
    .replace(/^#+\s*/gm, '')
    .replace(/^[ \t]*[-*+][ \t]+/gm, '')
    .replace(/^>\s*/gm, '')
    .replace(/\*\*([^*]+)\*\*/g, '$1')
    .replace(/\*([^*]+)\*/g, '$1')
    .replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/^[ \t]*\|[ \t]*|[ \t]*\|[ \t]*$/gm, '')
    .replace(/[ \t]*\|[ \t]*/g, ', ')
    .trim();
}

/** Sentences of speakable length: some browsers cut one long utterance off part-way. */
export function speechChunks(text: string, max = 200): string[] {
  const chunks: string[] = [];
  for (const sentence of stripMarkdown(text).split(/(?<=[.!?])\s+|\n+/)) {
    let current = '';
    for (const word of sentence.split(/\s+/).filter(Boolean)) {
      if (current && current.length + word.length + 1 > max) {
        chunks.push(current);
        current = '';
      }
      current = current ? `${current} ${word}` : word;
    }
    if (current) chunks.push(current);
  }
  return chunks;
}

export function speak(text: string) {
  if (muted || !isTtsSupported()) return;
  window.speechSynthesis.cancel();
  const voices = window.speechSynthesis.getVoices();
  const voice =
    voices.find((v) => /en[-_](US|GB)/i.test(v.lang) && v.localService) ||
    voices.find((v) => v.lang?.startsWith('en'));
  for (const chunk of speechChunks(text)) {
    const utterance = new SpeechSynthesisUtterance(chunk);
    utterance.lang = voice?.lang || 'en-US';
    if (voice) utterance.voice = voice;
    utterance.rate = 1.05;
    window.speechSynthesis.speak(utterance);
  }
}

export function cancelSpeech() {
  if (isTtsSupported()) window.speechSynthesis.cancel();
}
