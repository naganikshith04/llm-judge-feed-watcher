export type MotionMode = "static" | "animated";

/** Reduced motion means a fully drawn, static render: no draw-in, no pulse, no slide. */
export function motionMode(prefersReducedMotion: boolean): MotionMode {
  return prefersReducedMotion ? "static" : "animated";
}
