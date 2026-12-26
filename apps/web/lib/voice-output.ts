import type { VoicePreferences } from "./voice-preferences";

export type VoiceOutputState =
  | "unavailable"
  | "idle"
  | "preparing"
  | "speaking"
  | "paused"
  | "stopped"
  | "error";

export type VoiceOutputCallbacks = {
  onStateChange: (state: VoiceOutputState) => void;
  onError?: () => void;
};

export type VoiceOutputAdapter = {
  supported: boolean;
  getVoices: () => SpeechSynthesisVoice[];
  speak: (text: string, callbacks: VoiceOutputCallbacks, preferences?: VoicePreferences) => boolean;
  pause: () => void;
  resume: () => void;
  stop: () => void;
};

export const MAX_SPOKEN_CHARS = 8_000;

export function normalizeSpokenText(text: string, maxLength = MAX_SPOKEN_CHARS): string {
  return text.replace(/\s+/g, " ").trim().slice(0, maxLength);
}
export function createBrowserVoiceOutputAdapter(browserReady = true): VoiceOutputAdapter {
  if (!browserReady || typeof window === "undefined" || !window.speechSynthesis || typeof SpeechSynthesisUtterance === "undefined") {
    return {
      supported: false,
      getVoices: () => [],
      speak: (_text, callbacks) => {
        callbacks.onStateChange("unavailable");
        callbacks.onError?.();
        return false;
      },
      pause: () => undefined,
      resume: () => undefined,
      stop: () => undefined,
    };
  }

  const synthesis = window.speechSynthesis;
  let callbacks: VoiceOutputCallbacks | null = null;
  let speaking = false;

  const setState = (state: VoiceOutputState) => callbacks?.onStateChange(state);

  return {
    supported: true,
    getVoices: () => synthesis.getVoices(),
    speak: (text, nextCallbacks, preferences) => {
      if (speaking || synthesis.speaking || synthesis.pending) return false;
      const normalized = normalizeSpokenText(text);
      if (!normalized) {
        nextCallbacks.onStateChange("error");
        nextCallbacks.onError?.();
        return false;
      }
      callbacks = nextCallbacks;
      speaking = true;
      setState("preparing");
      const utterance = new SpeechSynthesisUtterance(normalized);
      if (preferences) {
        utterance.rate = Math.min(2, Math.max(0.5, preferences.rate));
        utterance.pitch = Math.min(2, Math.max(0, preferences.pitch));
        utterance.volume = Math.min(1, Math.max(0, preferences.volume));
        if (preferences.voiceName) {
          const voice = synthesis.getVoices().find((candidate) => candidate.name === preferences.voiceName);
          if (voice) utterance.voice = voice;
        }
      }
      utterance.onstart = () => setState("speaking");
      utterance.onpause = () => setState("paused");
      utterance.onresume = () => setState("speaking");
      utterance.onerror = () => {
        speaking = false;
        setState("error");
        callbacks?.onError?.();
      };
      utterance.onend = () => {
        speaking = false;
        setState("idle");
      };
      synthesis.speak(utterance);
      return true;
    },
    pause: () => {
      if (!speaking || !synthesis.speaking) return;
      synthesis.pause();
      setState("paused");
    },
    resume: () => {
      if (!speaking || !synthesis.paused) return;
      synthesis.resume();
      setState("speaking");
    },
    stop: () => {
      if (!speaking && !synthesis.speaking && !synthesis.pending) return;
      synthesis.cancel();
      speaking = false;
      setState("stopped");
      callbacks = null;
    },
  };
}
