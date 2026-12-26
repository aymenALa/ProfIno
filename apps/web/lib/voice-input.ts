export type VoiceInputState =
  | "unavailable"
  | "idle"
  | "requesting-permission"
  | "listening"
  | "transcribing"
  | "ready"
  | "error";

export type VoiceInputErrorCode = "unsupported" | "permission-denied" | "no-speech" | "recognition-error" | "timeout" | "cancelled";

export type VoiceInputCallbacks = {
  onStateChange: (state: VoiceInputState) => void;
  onTranscript: (transcript: string) => void;
  onError: (error: { code: VoiceInputErrorCode }) => void;
};

type SpeechRecognitionResultLike = {
  isFinal: boolean;
  0: { transcript: string };
};

type SpeechRecognitionEventLike = {
  resultIndex: number;
  results: { length: number; [index: number]: SpeechRecognitionResultLike };
};

type SpeechRecognitionErrorEventLike = { error: string };

type SpeechRecognitionLike = {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onstart: (() => void) | null;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
};

type SpeechRecognitionConstructor = new () => SpeechRecognitionLike;

type VoiceWindow = Window & {
  SpeechRecognition?: SpeechRecognitionConstructor;
  webkitSpeechRecognition?: SpeechRecognitionConstructor;
};

export type VoiceInputAdapter = {
  supported: boolean;
  start: (callbacks: VoiceInputCallbacks) => void;
  stop: () => void;
  cancel: () => void;
};

export function createBrowserVoiceInputAdapter(timeoutMs = 15000, browserReady = true): VoiceInputAdapter {
  const browserWindow = !browserReady || typeof window === "undefined" ? null : window as VoiceWindow;
  const Recognition = browserWindow?.SpeechRecognition ?? browserWindow?.webkitSpeechRecognition;
  if (!Recognition) {
    return {
      supported: false,
      start: (callbacks) => {
        callbacks.onStateChange("unavailable");
        callbacks.onError({ code: "unsupported" });
      },
      stop: () => undefined,
      cancel: () => undefined,
    };
  }

  let recognition: SpeechRecognitionLike | null = null;
  let timeout: ReturnType<typeof setTimeout> | null = null;
  let cancelled = false;
  let completed = false;
  let receivedTranscript = false;

  const clearTimeoutHandle = () => {
    if (timeout) clearTimeout(timeout);
    timeout = null;
  };

  const reportError = (callbacks: VoiceInputCallbacks, code: VoiceInputErrorCode) => {
    clearTimeoutHandle();
    callbacks.onStateChange(code === "cancelled" ? "idle" : "error");
    if (code !== "cancelled") callbacks.onError({ code });
  };

  return {
    supported: true,
    start: (callbacks) => {
      clearTimeoutHandle();
      cancelled = false;
      completed = false;
      receivedTranscript = false;
      callbacks.onStateChange("requesting-permission");
      const instance = new Recognition();
      recognition = instance;
      instance.continuous = false;
      instance.interimResults = true;
      instance.lang = "en-US";
      instance.onstart = () => callbacks.onStateChange("listening");
      instance.onresult = (event) => {
        callbacks.onStateChange("transcribing");
        const transcript = Array.from({ length: event.results.length - event.resultIndex }, (_, offset) => event.results[event.resultIndex + offset]?.[0]?.transcript ?? "").join(" ").trim();
        if (!transcript) return;
        receivedTranscript = true;
        callbacks.onTranscript(transcript);
        if (event.results[event.results.length - 1]?.isFinal) {
          completed = true;
          clearTimeoutHandle();
          callbacks.onStateChange("ready");
          instance.stop();
        }
      };
      instance.onerror = (event) => {
        if (cancelled) return;
        const code: VoiceInputErrorCode = event.error === "not-allowed" || event.error === "service-not-allowed"
          ? "permission-denied"
          : event.error === "no-speech" ? "no-speech" : "recognition-error";
        reportError(callbacks, code);
      };
      instance.onend = () => {
        clearTimeoutHandle();
        if (cancelled || completed) return;
        reportError(callbacks, receivedTranscript ? "recognition-error" : "no-speech");
      };
      timeout = setTimeout(() => {
        if (cancelled || completed) return;
        completed = true;
        instance.abort();
        reportError(callbacks, "timeout");
      }, timeoutMs);
      try {
        instance.start();
      } catch {
        reportError(callbacks, "recognition-error");
      }
    },
    stop: () => {
      if (!recognition) return;
      try { recognition.stop(); } catch { /* Browser may already have ended recognition. */ }
    },
    cancel: () => {
      cancelled = true;
      completed = true;
      clearTimeoutHandle();
      if (recognition) {
        try { recognition.abort(); } catch { /* Browser may already have ended recognition. */ }
      }
      recognition = null;
    },
  };
}
