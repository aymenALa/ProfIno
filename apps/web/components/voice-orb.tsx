"use client";

import type { AssistantGraphState } from "../lib/knowledge-graph";

export type VoiceOrbState =
  | "idle"
  | "listening"
  | "user_speaking"
  | "thinking"
  | "ai_speaking"
  | "success"
  | "error";

type VoiceOrbProps = {
  state?: VoiceOrbState;
  amplitude?: number;
  size?: "sm" | "md" | "lg";
  label?: string;
  onClick?: () => void;
};

const SIZE_PX: Record<NonNullable<VoiceOrbProps["size"]>, number> = {
  sm: 52,
  md: 96,
  lg: 156,
};

const STATE_COPY: Record<VoiceOrbState, string> = {
  idle: "Studio ready",
  listening: "Listening…",
  user_speaking: "Hearing you…",
  thinking: "Thinking…",
  ai_speaking: "Speaking…",
  success: "Done",
  error: "Voice unavailable",
};

export function mapAssistantStateToOrb(state: AssistantGraphState): VoiceOrbState {
  if (state === "listening") return "listening";
  if (state === "thinking" || state === "focusing") return "thinking";
  if (state === "answering") return "ai_speaking";
  if (state === "error") return "error";
  return "idle";
}

export function VoiceOrb({
  state = "idle",
  amplitude = 0,
  size = "md",
  label,
  onClick,
}: VoiceOrbProps) {
  const px = SIZE_PX[size];
  const clampedAmplitude = Math.max(0, Math.min(1, amplitude));
  const reactiveScale =
    state === "user_speaking"
      ? 1.04 + clampedAmplitude * 0.18
      : state === "ai_speaking"
        ? 1.02 + clampedAmplitude * 0.22
        : 1;
  const classState =
    state === "user_speaking"
      ? "listening"
      : state === "ai_speaking"
        ? "answering"
        : state;
  const ariaLabel = label ?? STATE_COPY[state];

  const orb = (
    <span
      className={`voice-orb-shell voice-orb-${classState}`}
      style={{ width: px, height: px }}
      aria-hidden="true"
    >
      <span
        className="voice-orb-halo"
        style={reactiveScale !== 1 ? { transform: `scale(${reactiveScale + 0.08})` } : undefined}
      />
      <span
        className="voice-orb-core"
        style={{
          width: px,
          height: px,
          ...(reactiveScale !== 1 ? { transform: `scale(${reactiveScale})` } : undefined),
        }}
      >
        <span className="voice-orb-swirl" />
      </span>
    </span>
  );

  if (onClick) {
    return (
      <button
        type="button"
        onClick={onClick}
        aria-label={ariaLabel}
        className="group inline-flex flex-col items-center gap-2 rounded-full focus-visible:outline-2"
      >
        {orb}
        {size !== "sm" && (
          <span className="text-xs font-medium text-[var(--text-secondary)] transition-colors group-hover:text-[var(--text-primary)]" aria-live="polite">
            {ariaLabel}
          </span>
        )}
      </button>
    );
  }

  return (
    <div className="inline-flex flex-col items-center gap-2" role="status" aria-live="polite" aria-label={ariaLabel}>
      {orb}
      {size !== "sm" && (
        <span className="text-xs font-medium text-[var(--text-secondary)]">{ariaLabel}</span>
      )}
    </div>
  );
}
