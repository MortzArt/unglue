import { device } from "@shared/device";
import { loadValues, type SettingsValues } from "@shared/settings";
import manifest from "./appmeta/manifest.json";
import { countdown, createScreen, dayKey, errorText, minuteOf, rect, text, type Element } from "./screen";

/** The name the app draws under; the device clears elements by this id. */
const APP = manifest.id;

const WHITE = "#FFFFFFFF";
const GRAY = "#8A8F9CFF";
const DIM = "#3A3D45FF";
const COLOR = { calm: "#7CD992FF", warn: "#FFB000FF", alert: "#FF5A3CFF", move: "#5EC8FFFF", stretch: "#C792FFFF" };

const MINUTE = 60000;
const SNOOZE_MS = 5 * MINUTE;
/** A break nobody answers chimes once more after this, then waits quietly. */
const RECHIME_MS = 2 * MINUTE;
/** The routine's set pieces, in ms. */
const READY_MS = 5000;
const SWITCH_MS = 2000;
const STAND_MS = 5000;
/** The last seconds of a move show the next one. */
const PREVIEW_MS = 3000;
const DONE_MS = 1200;

const SOUND = {
  due: "sounds/standup.snd",
  go: "sounds/go.snd",
  tick: "sounds/tick.snd",
  switch: "sounds/switch.snd",
  done: "sounds/done.snd",
};

/**
 * The daily routine: ten gentle desk moves from NHS, SafeWork NSW and Mayo Clinic guidance (see docs/index.html),
 * six seated, then four standing. About five minutes.
 */
type Move = { id: string; name: string; seated: boolean; secs: number; sides: boolean; cue: [string, string] };
const MOVES: Move[] = [
  { id: "neck", name: "NECK TILT", seated: true, secs: 15, sides: true, cue: ["Ear toward shoulder,", "gently. Don't pull."] },
  { id: "shoulders", name: "SHLDR ROLL", seated: true, secs: 30, sides: false, cue: ["Up, back and down.", "Reverse halfway."] },
  { id: "chest", name: "CHEST OPEN", seated: true, secs: 30, sides: false, cue: ["Shoulders back,", "open arms, chest up."] },
  { id: "twist", name: "TWIST", seated: true, secs: 15, sides: true, cue: ["Arms crossed, turn", "from the upper back."] },
  { id: "wrists", name: "WRISTS", seated: true, secs: 15, sides: true, cue: ["Arm out, bend the", "wrist up, then down."] },
  { id: "march", name: "MARCH", seated: true, secs: 20, sides: false, cue: ["Sit tall, lift one", "knee, then the other."] },
  { id: "reach", name: "REACH UP", seated: false, secs: 30, sides: false, cue: ["Fingers laced, reach", "up, hold 2 s, lower."] },
  { id: "side", name: "SIDE BEND", seated: false, secs: 15, sides: true, cue: ["Hand on hip, reach", "over to the side."] },
  { id: "arch", name: "BACK ARCH", seated: false, secs: 20, sides: false, cue: ["Hands on lower back,", "lean back gently."] },
  { id: "heels", name: "HEEL RAISE", seated: false, secs: 20, sides: false, cue: ["Hold the desk, rise", "on toes, lower slow."] },
];

type Settings = {
  interval: number;
  breakMin: number;
  routine: boolean;
  routineAt: number;
  from: number;
  to: number;
  weekends: boolean;
  sound: boolean;
  clock24: boolean;
};

function readSettings(values: SettingsValues | null): Settings {
  const int = (v: unknown, fallback: number, min: number, max: number) => {
    const n = typeof v === "number" && Number.isFinite(v) ? Math.round(v) : fallback;
    return Math.min(max, Math.max(min, n));
  };
  const time = (v: unknown, fallback: string) => (minuteOf(v) >= 0 ? minuteOf(v) : minuteOf(fallback));
  return {
    interval: int(values?.interval_min, 30, 10, 120),
    breakMin: int(values?.break_min, 2, 1, 10),
    routine: values?.routine !== false,
    routineAt: time(values?.routine_at, "14:00"),
    from: time(values?.active_from, "09:00"),
    to: time(values?.active_to, "18:00"),
    weekends: values?.weekends === true,
    sound: values?.sound !== false,
    clock24: values?.clock24 !== false,
  };
}

/** Today's breaks, and the streak of days with the routine done. Stored as "YYYYMMDD:breaks:stretched:streak". */
type Stats = { day: string; breaks: number; stretched: boolean; streak: number };

function yesterday(): string {
  const d = new Date();
  d.setDate(d.getDate() - 1);
  return dayKey(d);
}

function loadStats(): Stats {
  const [day = "", breaks = "0", stretched = "0", streak = "0"] = (localStorage.getItem("stats") ?? "").split(":");
  return { day, breaks: Number(breaks) || 0, stretched: stretched === "1", streak: Number(streak) || 0 };
}

/** As of today: a new day starts with no breaks, and keeps the streak only if yesterday had the routine. */
function current(stats: Stats): Stats {
  const now = dayKey(new Date());
  if (stats.day === now) return stats;
  return { day: now, breaks: 0, stretched: false, streak: stats.day === yesterday() && stats.stretched ? stats.streak : 0 };
}

/**
 * The sitting timer, kept so that the computer helper (helper/nudge.mjs) can tell when a break is overdue while
 * another app is open, and so that Unglue goes on counting when it is opened again. "sitStart:dueAt:dueShown", ms.
 * Written once per sit-down and once per reminder: every write goes to flash.
 */
type SitState = { sitStart: number; dueAt: number; dueShown: number };

function loadSit(): SitState | null {
  const [a, b, c] = (localStorage.getItem("sit") ?? "").split(":").map(Number);
  return a && b ? { sitStart: a, dueAt: b, dueShown: c || 0 } : null;
}

function saveSit(state: SitState): void {
  localStorage.setItem("sit", `${state.sitStart}:${state.dueAt}:${state.dueShown}`);
}

/** The helper writes "nudge" (its time, ms) just before it opens Unglue: open on the reminder then. */
const NUDGE_FRESH_MS = 2 * MINUTE;

function takeNudge(): boolean {
  const at = Number(localStorage.getItem("nudge") ?? "");
  if (!at) return false;
  localStorage.removeItem("nudge");
  return Math.abs(Date.now() - at) < NUDGE_FRESH_MS;
}

const nowMinute = () => {
  const d = new Date();
  return d.getHours() * 60 + d.getMinutes();
};

function activeNow(s: Settings): boolean {
  const d = new Date();
  if (!s.weekends && (d.getDay() === 0 || d.getDay() === 6)) return false;
  const m = d.getHours() * 60 + d.getMinutes();
  return s.from <= s.to ? m >= s.from && m < s.to : m >= s.from || m < s.to;
}

const hhmm = (minute: number) => `${String(Math.floor(minute / 60)).padStart(2, "0")}:${String(minute % 60).padStart(2, "0")}`;

/** The time now, for the desk clock: 14:05, or 2:05 on a 12-hour clock. */
function clock(s: Settings): string {
  const d = new Date();
  const h = s.clock24 ? String(d.getHours()).padStart(2, "0") : String(d.getHours() % 12 || 12);
  return `${h}:${String(d.getMinutes()).padStart(2, "0")}`;
}

// ------------------------------------------------------------------------------------------------- the routine

/** One timed part of the routine. */
type Step =
  | { kind: "ready"; ms: number }
  | { kind: "stand"; ms: number }
  | { kind: "switch"; ms: number; move: Move; side: "l" | "r" }
  | { kind: "move"; ms: number; move: Move; side: "l" | "r" | null; index: number };

function plan(): Step[] {
  const steps: Step[] = [{ kind: "ready", ms: READY_MS }];
  MOVES.forEach((move, index) => {
    if (!move.seated && MOVES[index - 1]?.seated) steps.push({ kind: "stand", ms: STAND_MS });
    if (move.sides) {
      steps.push({ kind: "move", ms: move.secs * 1000, move, side: "l", index });
      steps.push({ kind: "switch", ms: SWITCH_MS, move, side: "r" });
      steps.push({ kind: "move", ms: move.secs * 1000, move, side: "r", index });
    } else {
      steps.push({ kind: "move", ms: move.secs * 1000, move, side: null, index });
    }
  });
  return steps;
}

/** The animation section of a move: per side, or one for both. */
const moveSection = (move: Move, side: "l" | "r" | null) => (side ? `${move.id}_${side}` : move.id);

// ------------------------------------------------------------------------------------------------- the screens

/** off: outside the active hours. sit: counting to the next break. due: time for a break (or the routine). */
type Mode = "off" | "sit" | "due" | "break" | "routine" | "paused" | "done";

type View = {
  mode: Mode;
  now: number;
  settings: Settings;
  stats: Stats;
  sitStart: number;
  dueAt: number;
  snoozed: boolean;
  /** The break being offered is the daily routine. */
  offerRoutine: boolean;
  breakEnd: number;
  step: Step | null;
  next: Step | null;
  stepEnd: number;
  left: number;
  section: string;
  loop: boolean;
  take: number;
};

const X = 19;

/** The sit bar: fills as the break nears, green, then amber, then red. */
function sitBar(v: View, id: string, x: number, y: number, w: number, h: number, extra: object = {}): Element[] {
  const span = v.dueAt - v.sitStart;
  const part = span > 0 ? Math.min(1, Math.max(0, (v.now - v.sitStart) / span)) : 1;
  const color = part < 0.6 ? COLOR.calm : part < 0.9 ? COLOR.warn : COLOR.alert;
  const filled = Math.round(w * part);
  // Side by side, never stacked: the firmware doesn't promise which of two overlapping elements ends up on top.
  const out: Element[] = [];
  if (filled > 0) out.push(rect(`${id}_fill`, x, y, filled, h, color, extra));
  if (filled < w) out.push(rect(`${id}_bg`, x + filled, y, w - filled, h, DIM, extra));
  return out;
}

function front(v: View): Element[] {
  // A drawn animation keeps playing what it started with: a new section, or the same one again, gets a new id.
  const figure: Element = { id: `fig_${v.section}_${v.take % 2}`, type: "animation", path: "animations/unglue.anim", section: v.section, loop: v.loop, x: 0, y: 0 };
  // Sitting and off hours: a desk clock, so that Unglue is worth leaving open all day.
  if (v.mode === "off") return [figure, text("word", clock(v.settings), "bold", GRAY, X, -2), text("hint", `FROM ${hhmm(v.settings.from)}`, "tiny", GRAY, X, 10)];
  if (v.mode === "sit") {
    const mins = Math.max(1, Math.ceil((v.dueAt - v.now) / MINUTE));
    return [figure, text("word", clock(v.settings), "bold", WHITE, X, -2), text("mins", `${mins}M`, "tiny", GRAY, 72, 1, { align: "top_right" }), ...sitBar(v, "bar", X, 11, 52, 3)];
  }
  if (v.mode === "due") {
    return v.offerRoutine
      ? [figure, text("word", "Stretch?", "bold", COLOR.stretch, X, -2), text("hint", "START: 5 MIN", "tiny", GRAY, X, 10)]
      : [figure, text("word", "Stand up", "bold", COLOR.alert, X, -2), text("hint", "START: GO", "tiny", GRAY, X, 10)];
  }
  if (v.mode === "break") return [figure, text("word", "Move!", "bold", COLOR.move, X, -2), countdown("left", v.breakEnd, WHITE, X, 9), text("hint", "LEFT", "tiny", GRAY, X + 25, 10)];
  if (v.mode === "done") return [figure, text("word", "Done!", "bold", COLOR.calm, X, -2), text("hint", v.stats.streak > 1 ? `${v.stats.streak} DAYS` : "SEE YOU", "tiny", GRAY, X, 10)];
  if (v.mode === "paused") return [figure, text("word", "Paused", "bold", WHITE, X, -2), text("hint", "OK: GO ON", "tiny", GRAY, X, 10)];

  // The routine: the move's name, its own countdown, the side or how far along; the next move in its last seconds.
  const step = v.step!;
  const timer = countdown(`left_${v.take}`, v.stepEnd, WHITE, X, 9);
  if (step.kind === "ready") return [figure, text("name", "GET READY", "small", WHITE, X, -1), timer, text("hint", "SEATED", "tiny", GRAY, X + 25, 10)];
  if (step.kind === "stand") return [figure, text("name", "STAND UP", "small", COLOR.warn, X, -1), timer, text("hint", "NEXT", "tiny", GRAY, X + 25, 10)];
  if (step.kind === "switch") return [figure, text("name", "SWITCH", "small", COLOR.warn, X, -1), text("hint", "OTHER SIDE", "tiny", GRAY, X, 10)];
  const nextMove = v.next && v.next.kind === "move" && v.next.move !== step.move ? v.next.move : null;
  if (nextMove && v.left <= PREVIEW_MS) return [figure, text("name", nextMove.name, "small", GRAY, X, -1), timer, text("hint", "NEXT", "tiny", COLOR.warn, X + 25, 10)];
  const tag = step.side === "l" ? "LEFT" : step.side === "r" ? "RIGHT" : `${step.index + 1}/${MOVES.length}`;
  return [figure, text("name", step.move.name, "small", WHITE, X, -1), timer, text("hint", tag, "tiny", GRAY, X + 25, 10)];
}

/** Back display, 160x80 in gray (the right 12 px are the firmware's status bar). */
function back(v: View): Element[] {
  const on = { display: "back" };
  const R = 64;
  const picture = (name: string): Element => ({ id: "b_pic", type: "image", path: `images/back_${name}.png`, x: 32, y: 40, align: "center", display: "back" });
  const out: Element[] = [];
  const title = (s: string) => out.push(text("b_title", s, "bold", WHITE, R, 3, on));
  const line = (i: number, s: string, color = GRAY) => out.push(text(`b_line${i}`, s, "tiny", color, R, 20 + i * 9, on));

  if (v.mode === "routine" || v.mode === "paused") {
    const step = v.step!;
    if (step.kind === "move" || step.kind === "switch") {
      out.push(picture(step.side === "l" ? `${step.move.id}_l` : step.move.id));
      title(step.move.name);
      line(0, step.move.cue[0], WHITE);
      line(1, step.move.cue[1], WHITE);
      line(2, step.kind === "switch" ? "Switch sides" : step.side ? (step.side === "l" ? "Left side" : "Right side") : step.move.seated ? "Seated" : "Standing");
      const i = step.kind === "move" ? step.index : MOVES.indexOf(step.move);
      // One dot per move: done, now, still to come.
      MOVES.forEach((_, k) => out.push(rect(`b_dot${k}`, R + k * 8, 70, 5, 5, k < i ? GRAY : k === i ? WHITE : DIM, on)));
      const after = v.next && v.next.kind === "move" && v.next.move !== step.move ? v.next.move.name : v.next?.kind === "stand" ? "STAND UP" : "";
      line(4, v.mode === "paused" ? "Paused. OK: go on" : after ? `Next: ${after}` : i === MOVES.length - 1 ? "Last one!" : "", GRAY);
    } else {
      out.push(picture(step.kind === "stand" ? "standup" : "sit"));
      title(step.kind === "stand" ? "Stand up" : "Get ready");
      line(0, step.kind === "stand" ? "Standing moves next." : "10 easy moves, 5 min.", WHITE);
      line(1, step.kind === "stand" ? "Hold on to the desk." : "Start seated, sit tall.", WHITE);
      line(3, "Gentle. Stop if it hurts.");
    }
    return out;
  }

  if (v.mode === "done") {
    out.push(picture("done"));
    title("All done!");
    line(0, "Daily stretch: done.", WHITE);
    line(1, v.stats.streak > 1 ? `${v.stats.streak} days in a row.` : "See you tomorrow.");
    return out;
  }
  if (v.mode === "due") {
    out.push(picture(v.offerRoutine ? "reach" : "standup"));
    title(v.offerRoutine ? "Daily stretch" : "Time to move");
    line(0, v.offerRoutine ? "10 easy desk moves," : `Stand up and walk`, WHITE);
    line(1, v.offerRoutine ? "about 5 minutes." : `for ${v.settings.breakMin} min. Refill water?`, WHITE);
    line(3, "START: go");
    line(4, v.snoozed ? "BACK: skip this one" : "BACK: in 5 min");
    return out;
  }
  if (v.mode === "break") {
    out.push(picture("walk"));
    title("Move!");
    out.push(countdown("b_left", v.breakEnd, WHITE, R, 20, on));
    line(1, "Walk, stretch, look", WHITE);
    line(2, "far away, drink water.", WHITE);
    line(4, "BACK: done early");
    return out;
  }

  out.push(picture("sit"));
  title(v.mode === "off" ? "Off hours" : "Unglue");
  if (v.mode === "sit") {
    out.push(...sitBar(v, "b_bar", R, 20, 80, 4, on));
    line(1, `Break in ${Math.max(1, Math.ceil((v.dueAt - v.now) / MINUTE))} min`, WHITE);
  } else {
    line(1, `Back at ${hhmm(v.settings.from)}`, WHITE);
  }
  line(2, `${v.stats.breaks} break${v.stats.breaks === 1 ? "" : "s"} today`);
  line(3, !v.settings.routine ? "" : v.stats.stretched ? `Stretched${v.stats.streak > 1 ? `, ${v.stats.streak} days` : " today"}` : `Stretch from ${hhmm(v.settings.routineAt)}`);
  line(4, v.mode === "sit" ? "OK: I moved START: go" : "START: stretch now");
  return out;
}

// ------------------------------------------------------------------------------------------------------- the app

function main(): void {
  const screen = createScreen(APP);
  let settings = readSettings(null);
  let stats = current(loadStats());
  let mode: Mode = "sit";
  let sitStart = Date.now();
  let dueAt = sitStart + 30 * MINUTE;
  let snoozed = false;
  let offerRoutine = false;
  let breakEnd = 0;
  let steps: Step[] = [];
  let index = 0;
  let stepEnd = 0;
  let pausedLeft = 0;
  let section = "sit";
  let loop = true;
  let take = 0;
  let ready = false;
  let stopped = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let minuteTimer: ReturnType<typeof setTimeout> | undefined;
  let motionTimer: ReturnType<typeof setTimeout> | undefined;
  let tickTimer: ReturnType<typeof setTimeout> | undefined;

  const report = (err: unknown) => console.error(`${APP}: ${errorText(err)}`);

  function play(path: string): void {
    if (settings.sound) void device.AudioPlay({ application_name: APP, path } as never).catch(report);
  }

  function saveStats(): void {
    localStorage.setItem("stats", `${stats.day}:${stats.breaks}:${stats.stretched ? 1 : 0}:${stats.streak}`);
  }

  function render(led?: string): void {
    if (stopped || !ready) return;
    stats = current(stats);
    const now = Date.now();
    const routine = mode === "routine" || mode === "paused";
    const view: View = {
      mode,
      now,
      settings,
      stats,
      sitStart,
      dueAt,
      snoozed,
      offerRoutine,
      breakEnd,
      step: routine ? (steps[index] ?? null) : null,
      next: routine ? (steps[index + 1] ?? null) : null,
      stepEnd,
      left: mode === "paused" ? pausedLeft : Math.max(0, stepEnd - now),
      section,
      loop,
      take,
    };
    void screen.show([...front(view), ...back(view)], led);
  }

  function motion(name: string, isLoop = true, then?: { name: string; after: number }): void {
    if (motionTimer !== undefined) clearTimeout(motionTimer);
    motionTimer = undefined;
    section = name;
    loop = isLoop;
    take++;
    if (then) {
      motionTimer = setTimeout(() => {
        motionTimer = undefined;
        section = then.name;
        loop = true;
        take++;
        render();
      }, then.after);
    }
  }

  function clearTimer(): void {
    if (timer !== undefined) clearTimeout(timer);
    if (tickTimer !== undefined) clearTimeout(tickTimer);
    timer = undefined;
    tickTimer = undefined;
  }

  /** The routine is offered at the first break after its time, once a day. */
  function routineDue(): boolean {
    return settings.routine && !current(stats).stretched && nowMinute() >= settings.routineAt;
  }

  /** Sits down: counts to the next break from now. */
  function sit(): void {
    clearTimer();
    if (!activeNow(settings)) {
      mode = "off";
      motion("sit");
      render();
      return;
    }
    mode = "sit";
    snoozed = false;
    sitStart = Date.now();
    dueAt = sitStart + settings.interval * MINUTE;
    saveSit({ sitStart, dueAt, dueShown: 0 });
    motion("sit");
    render();
    timer = setTimeout(due, dueAt - Date.now());
  }

  /** Goes on with a sitting time saved before Unglue was closed, if it is from today and not over yet. */
  function resumeSit(saved: SitState): boolean {
    const now = Date.now();
    if (!activeNow(settings) || saved.dueShown || saved.dueAt <= now || dayKey(new Date(saved.sitStart)) !== dayKey(new Date())) return false;
    clearTimer();
    mode = "sit";
    snoozed = false;
    sitStart = saved.sitStart;
    dueAt = Math.min(saved.dueAt, now + settings.interval * MINUTE);
    motion("sit");
    render();
    timer = setTimeout(due, dueAt - now);
    return true;
  }

  function due(): void {
    clearTimer();
    timer = undefined;
    if (!activeNow(settings)) return sit();
    mode = "due";
    offerRoutine = routineDue();
    saveSit({ sitStart, dueAt, dueShown: Date.now() });
    motion(offerRoutine ? "stretch" : "standup");
    console.log(`${APP}: ${offerRoutine ? "routine" : "break"} due`);
    play(SOUND.due);
    render(offerRoutine ? COLOR.stretch : COLOR.alert);
    // Once more if nobody answers, then quietly waits.
    timer = setTimeout(() => {
      timer = undefined;
      if (mode === "due") {
        play(SOUND.due);
        render(offerRoutine ? COLOR.stretch : COLOR.alert);
      }
    }, RECHIME_MS);
  }

  function snooze(): void {
    clearTimer();
    if (snoozed) {
      // The second Back skips this break.
      console.log(`${APP}: break skipped`);
      return sit();
    }
    mode = "sit";
    snoozed = true;
    dueAt = Date.now() + SNOOZE_MS;
    saveSit({ sitStart, dueAt, dueShown: 0 });
    motion("sit");
    render();
    timer = setTimeout(due, SNOOZE_MS);
  }

  function takeBreak(): void {
    clearTimer();
    mode = "break";
    breakEnd = Date.now() + settings.breakMin * MINUTE;
    motion("walk");
    play(SOUND.go);
    render();
    timer = setTimeout(endBreak, breakEnd - Date.now());
  }

  function endBreak(): void {
    clearTimer();
    countBreak();
    play(SOUND.done);
    sit();
  }

  function countBreak(): void {
    stats = current(stats);
    stats = { ...stats, breaks: stats.breaks + 1 };
    saveStats();
  }

  // --- the routine

  function startRoutine(): void {
    clearTimer();
    steps = plan();
    index = 0;
    mode = "routine";
    console.log(`${APP}: routine`);
    beginStep(Date.now());
  }

  /** Starts steps[index] at `at` and schedules the next from the same clock, so the routine doesn't drift. */
  function beginStep(at: number, remaining?: number): void {
    const step = steps[index]!;
    stepEnd = at + (remaining ?? step.ms);
    if (remaining === undefined) {
      if (step.kind === "ready") motion("ready");
      else if (step.kind === "stand") {
        motion("standup");
        play(SOUND.switch);
      } else if (step.kind === "switch") {
        motion(moveSection(step.move, step.side));
        play(SOUND.switch);
      } else {
        motion(moveSection(step.move, step.side));
        play(SOUND.go);
      }
    }
    render();
    scheduleTicks();
    timer = setTimeout(() => {
      timer = undefined;
      index++;
      if (index >= steps.length) finishRoutine();
      else beginStep(stepEnd);
    }, Math.max(0, stepEnd - Date.now()));
  }

  /** Ticks the last 3 seconds of the get-ready and of the stand-up, and redraws when a move's last seconds begin. */
  function scheduleTicks(): void {
    if (tickTimer !== undefined) clearTimeout(tickTimer);
    tickTimer = undefined;
    const step = steps[index]!;
    const left = stepEnd - Date.now();
    if (step.kind === "ready" || step.kind === "stand") {
      const nextTick = [3000, 2000, 1000].find((t) => t < left);
      if (nextTick === undefined) return;
      tickTimer = setTimeout(() => {
        tickTimer = undefined;
        play(SOUND.tick);
        scheduleTicks();
      }, left - nextTick);
    } else if (step.kind === "move" && left > PREVIEW_MS) {
      tickTimer = setTimeout(() => {
        tickTimer = undefined;
        render();
      }, left - PREVIEW_MS + 20);
    }
  }

  function finishRoutine(): void {
    clearTimer();
    stats = current(stats);
    if (!stats.stretched) stats = { ...stats, stretched: true, streak: stats.streak + 1 };
    stats = { ...stats, breaks: stats.breaks + 1 };
    saveStats();
    console.log(`${APP}: routine done, streak ${stats.streak}`);
    play(SOUND.done);
    mode = "done";
    motion("done", false, { name: "sit", after: DONE_MS });
    render(COLOR.calm);
    timer = setTimeout(() => {
      timer = undefined;
      if (mode === "done") sit();
    }, 8000);
  }

  function pause(): void {
    if (mode !== "routine") return;
    pausedLeft = Math.max(0, stepEnd - Date.now());
    clearTimer();
    mode = "paused";
    render();
  }

  function resume(): void {
    if (mode !== "paused") return;
    mode = "routine";
    beginStep(Date.now(), pausedLeft);
  }

  /** The wheel during the routine: to the next move, or back to the start of this one (or the one before). */
  function skip(delta: number): void {
    if (mode !== "routine" && mode !== "paused") return;
    clearTimer();
    const isMove = (s: Step | undefined) => s?.kind === "move" && (s.side === null || s.side === "l");
    let i = index;
    if (delta > 0) {
      do i++;
      while (i < steps.length && !isMove(steps[i]));
      if (i >= steps.length) return finishRoutine();
    } else {
      do i--;
      while (i > 0 && !isMove(steps[i]));
      i = Math.max(0, i);
    }
    index = i;
    mode = "routine";
    beginStep(Date.now());
  }

  /** Once a minute: the minutes on the display, the active hours, a new day. */
  function scheduleMinute(): void {
    minuteTimer = setTimeout(() => {
      minuteTimer = undefined;
      if (stopped) return;
      if (mode === "off" && activeNow(settings)) sit();
      else if (mode === "sit" && !activeNow(settings)) sit();
      else if (mode === "sit" || mode === "off") render();
      scheduleMinute();
    }, MINUTE - (Date.now() % MINUTE) + 50);
  }

  function quit(): void {
    stopped = true;
    clearTimer();
    for (const t of [minuteTimer, motionTimer]) if (t !== undefined) clearTimeout(t);
    // The handler calling quit() is the last handle: detach it once that callback has returned.
    setTimeout(unbind, 0);
  }

  const unbind = listen("input", (event) => {
    if (stopped || !ready) return;
    if (event.key === "encoder") {
      skip(event.delta);
      return;
    }
    if (event.action !== "short") return;
    if (event.key === "start") {
      if (mode === "due") {
        if (offerRoutine) startRoutine();
        else takeBreak();
      } else if (mode === "sit" || mode === "off" || mode === "done") startRoutine();
      else if (mode === "break") endBreak();
      else if (mode === "routine") pause();
      else if (mode === "paused") resume();
    } else if (event.key === "ok") {
      if (mode === "sit" || mode === "off") {
        // "I just moved": counts as a break and starts the sitting time again.
        countBreak();
        console.log(`${APP}: moved`);
        sit();
      } else if (mode === "due") {
        if (offerRoutine) startRoutine();
        else takeBreak();
      } else if (mode === "routine") pause();
      else if (mode === "paused") resume();
      else if (mode === "break") endBreak();
    } else if (event.key === "back") {
      // Firmware 1.3.1 clears the app's screen on a short Back.
      screen.reset();
      if (mode === "due") snooze();
      else if (mode === "break") endBreak();
      else if (mode === "routine" || mode === "paused" || mode === "done") sit();
      else quit();
    }
  });

  void loadValues()
    .then((values) => {
      settings = readSettings(values);
    })
    .catch(report)
    .finally(() => {
      if (stopped) return;
      ready = true;
      const saved = loadSit();
      if (takeNudge() && activeNow(settings)) {
        // Opened by the computer helper: the break is overdue.
        console.log(`${APP}: opened by the helper`);
        sitStart = saved?.sitStart ?? Date.now() - settings.interval * MINUTE;
        dueAt = Date.now();
        due();
      } else if (!saved || !resumeSit(saved)) sit();
      scheduleMinute();
    });
}

main();
