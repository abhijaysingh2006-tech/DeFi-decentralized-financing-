/** Web Audio API tone generator for Warning chimes and Critical looping alarms (zero external audio files). */

let sharedCtx: AudioContext | null = null;
let loopTimer: ReturnType<typeof setInterval> | null = null;

function getAudioContext(): AudioContext | null {
  if (typeof window === "undefined") return null;
  const Ctor = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!Ctor) return null;
  if (!sharedCtx) {
    sharedCtx = new Ctor();
  }
  return sharedCtx;
}

export async function unlockAudioContext(): Promise<boolean> {
  const ctx = getAudioContext();
  if (!ctx) return false;
  try {
    if (ctx.state === "suspended") {
      await ctx.resume();
    }
    return ctx.state === "running";
  } catch {
    return false;
  }
}

function playTone(freq: number, durationSec: number, volume: number, type: OscillatorType = "sine"): boolean {
  const ctx = getAudioContext();
  if (!ctx || ctx.state !== "running") return false;
  try {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, ctx.currentTime);
    const v = Math.max(0.01, Math.min(1, volume)) * 0.25;
    gain.gain.setValueAtTime(v, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + durationSec);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + durationSec);
    return true;
  } catch {
    return false;
  }
}

export function playWarningChime(volume = 0.7): boolean {
  const ok = playTone(587.33, 0.18, volume, "triangle");
  if (ok) {
    setTimeout(() => playTone(880, 0.22, volume, "triangle"), 160);
  }
  return ok;
}

export function startCriticalAlarmLoop(volume = 0.8): boolean {
  stopCriticalAlarmLoop();
  const played = playTone(880, 0.28, volume, "sawtooth");
  if (!played) return false;
  setTimeout(() => playTone(660, 0.28, volume, "sawtooth"), 320);
  loopTimer = setInterval(() => {
    playTone(880, 0.28, volume, "sawtooth");
    setTimeout(() => playTone(660, 0.28, volume, "sawtooth"), 320);
  }, 1600);
  return true;
}

export function stopCriticalAlarmLoop(): void {
  if (loopTimer !== null) {
    clearInterval(loopTimer);
    loopTimer = null;
  }
}
