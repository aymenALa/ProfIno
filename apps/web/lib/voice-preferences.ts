export type VoicePreferences = {
  enabled: boolean;
  voiceName: string | null;
  rate: number;
  pitch: number;
  volume: number;
};

export const VOICE_PREFERENCES_KEY = "profino.voice_preferences";
export const DEFAULT_VOICE_PREFERENCES: VoicePreferences = {
  enabled: false,
  voiceName: null,
  rate: 1,
  pitch: 1,
  volume: 1,
};

function boundedNumber(value: unknown, fallback: number, min: number, max: number): number {
  if (typeof value !== "number" || !Number.isFinite(value)) return fallback;
  return Math.min(max, Math.max(min, value));
}

export function normalizeVoicePreferences(value: unknown): VoicePreferences {
  if (!value || typeof value !== "object") return { ...DEFAULT_VOICE_PREFERENCES };
  const candidate = value as Partial<VoicePreferences>;
  return {
    enabled: candidate.enabled === true,
    voiceName: typeof candidate.voiceName === "string" && candidate.voiceName.length <= 160 ? candidate.voiceName : null,
    rate: boundedNumber(candidate.rate, DEFAULT_VOICE_PREFERENCES.rate, 0.5, 2),
    pitch: boundedNumber(candidate.pitch, DEFAULT_VOICE_PREFERENCES.pitch, 0, 2),
    volume: boundedNumber(candidate.volume, DEFAULT_VOICE_PREFERENCES.volume, 0, 1),
  };
}

export function loadVoicePreferences(): VoicePreferences {
  if (typeof window === "undefined") return { ...DEFAULT_VOICE_PREFERENCES };
  try {
    const stored = window.localStorage.getItem(VOICE_PREFERENCES_KEY);
    return stored ? normalizeVoicePreferences(JSON.parse(stored)) : { ...DEFAULT_VOICE_PREFERENCES };
  } catch {
    return { ...DEFAULT_VOICE_PREFERENCES };
  }
}

export function saveVoicePreferences(preferences: VoicePreferences): void {
  try {
    window.localStorage.setItem(VOICE_PREFERENCES_KEY, JSON.stringify(normalizeVoicePreferences(preferences)));
  } catch {
    // Browser storage may be unavailable; the in-memory preference remains usable.
  }
}
