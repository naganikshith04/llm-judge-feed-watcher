"use client";

import { useEffect, useState } from "react";
import { motionMode, type MotionMode } from "./motion.ts";

/** Starts static (server render and first paint) and switches to animated only when allowed. */
export function useMotionMode(): MotionMode {
  const [mode, setMode] = useState<MotionMode>("static");
  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setMode(motionMode(mq.matches));
    update();
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, []);
  return mode;
}
