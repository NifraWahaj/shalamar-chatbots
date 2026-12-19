/**
 * The sound a new alert makes on the staff pages.
 *
 * One sound for everything is the worst arrangement in a hospital: if an emergency and a
 * system notice sound identical, staff learn to ignore both. So each level has its own short
 * sound, and they follow the convention medical alarm standards use - a FALLING interval
 * reads as urgent, a flat or rising one as ordinary attention.
 *
 *   emergency   two falling tones, the only insistent one
 *   clinical    one soft tone that fades
 *   system      a single quiet tick
 *
 * All of them are under half a second, because a long sound in a busy ward is a nuisance
 * rather than a warning. Silent where the browser blocks audio; the pop-up and the unread
 * count still show, so nothing depends on the sound being heard.
 *
 * The separate desktop notification, outside the browser, uses the operating system's own
 * sound. That one is not ours to set.
 */

export type AlertSound = 'bad' | 'warning' | 'info';

/** Each sound as its notes: frequency in Hz, when it starts, how long it lasts, how loud. */
const TUNES: Record<AlertSound, { hz: number; at: number; for: number; gain: number }[]> = {
  // Falling, B5 down to E5: the one meant to turn a head.
  bad: [
    { hz: 988, at: 0, for: 0.16, gain: 0.1 },
    { hz: 659, at: 0.18, for: 0.26, gain: 0.1 },
  ],
  // One soft E5: a clinical alert worth looking at, not worth startling anyone.
  warning: [{ hz: 660, at: 0, for: 0.22, gain: 0.07 }],
  // A quiet A4 tick: something happened, nobody has to move.
  info: [{ hz: 440, at: 0, for: 0.12, gain: 0.045 }],
};

export function beep(sound: AlertSound = 'warning'): void {
  try {
    // Older Safari has only the prefixed name.
    const w = window as unknown as {
      AudioContext?: typeof AudioContext;
      webkitAudioContext?: typeof AudioContext;
    };
    const Ctx = w.AudioContext ?? w.webkitAudioContext;
    if (!Ctx) return;
    const ctx = new Ctx();
    const start = ctx.currentTime;
    for (const note of TUNES[sound]) {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.frequency.value = note.hz;
      // A sine rather than the default square: the same loudness, far less harsh over a
      // long shift.
      osc.type = 'sine';
      // Eased in and out, because a tone that starts and stops square clicks.
      const from = start + note.at;
      const to = from + note.for;
      gain.gain.setValueAtTime(0, from);
      gain.gain.linearRampToValueAtTime(note.gain, from + 0.015);
      gain.gain.setValueAtTime(note.gain, to - 0.06);
      gain.gain.linearRampToValueAtTime(0, to);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(from);
      osc.stop(to);
    }
  } catch {
    /* no audio: the pop-up and the count still show */
  }
}
