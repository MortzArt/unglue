#!/usr/bin/env node
// Unglue's computer helper: reminds you to stand up even while another app is open on the BUSY Bar.
//
// An app on the BUSY Bar only runs while it is open. This helper runs on your computer, keeps an eye on Unglue's
// sitting timer on the bar, and when a break is overdue and Unglue is not open to show it, opens Unglue on the
// "Stand up" screen. It follows Unglue's own settings (break interval, active hours, weekends).
//
// A BUSY session (the focus timer started from the bar or the BUSY app) takes the whole bar: no app can open while it
// runs. So the helper waits until the session ends, then reminds you if you sat through it. A rest phase of an
// interval session counts as a break.
//
//   node helper/nudge.mjs                                       # a BUSY Bar on USB (10.0.4.20)
//   node helper/nudge.mjs --bar 192.168.1.42 --key <password>   # a BUSY Bar on Wi-Fi
//   node helper/nudge.mjs --bar 127.0.0.1:8640                  # BUSY Bar Emulator
//   node helper/nudge.mjs --ntfy <topic>                        # also tell your phone (the free ntfy app)
//
// Node.js 18 or newer, nothing else. It only talks to the bar, and with --ntfy to ntfy.sh: the reminder's title and
// one line, to the topic you chose, nothing else. Stop it with Ctrl+C.

import http from "node:http";

const APP_ID = "dev.mortzart.unglue";
const STORAGE_PATH = `/ext/apps_data/jsrunner/${APP_ID}.localstorage.json`;
const MINUTE = 60000;
/** A break is overdue this long before the helper steps in: Unglue, when it is open, shows it itself. */
const GRACE_MS = MINUTE;

function parseArgs(argv) {
  const opts = {
    bar: process.env.UNGLUE_BAR || "10.0.4.20",
    key: process.env.UNGLUE_KEY || "",
    every: 30,
    ntfy: process.env.UNGLUE_NTFY || "",
  };
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    const value = () => {
      const v = argv[++i];
      if (v === undefined) fail(`${arg} needs a value`);
      return v;
    };
    if (arg === "--bar") opts.bar = value();
    else if (arg === "--key") opts.key = value();
    else if (arg === "--every") opts.every = Number(value());
    else if (arg === "--ntfy") opts.ntfy = value();
    else if (arg === "--help" || arg === "-h") {
      console.log(`Opens Unglue on the BUSY Bar when a break is overdue and another app is open.

  node helper/nudge.mjs [--bar <address>] [--key <password>] [--every <seconds>]

  --bar    the BUSY Bar's address. Default 10.0.4.20 (on USB). Wi-Fi: its IP. Emulator: 127.0.0.1:8640
  --key    the bar's HTTP API password, if it has one (Wi-Fi). Or set UNGLUE_KEY
  --every  how often to look, in seconds. Default 30
  --ntfy   also send each reminder to your phone: the ntfy topic you subscribed to in the ntfy app. Or set UNGLUE_NTFY`);
      process.exit(0);
    } else fail(`unknown option ${arg} (--help lists them)`);
  }
  if (!(opts.every >= 5)) fail("--every is at least 5 seconds");
  if (opts.ntfy && !/^[A-Za-z0-9_-]{1,64}$/.test(opts.ntfy)) fail("--ntfy takes a topic name: letters, digits, - and _ only");
  opts.bar = opts.bar.replace(/^https?:\/\//, "").replace(/\/+$/, "");
  return opts;
}

function fail(message) {
  console.error(`unglue helper: ${message}`);
  process.exit(1);
}

const opts = parseArgs(process.argv.slice(2));
const headers = opts.key ? { "X-API-Token": opts.key } : {};

/** One request to the bar. node:http, not fetch: the bar's firmware pads Content-Length with spaces, which the
 *  fetch of newer Node versions (26) refuses. Gives { status, ok, text }. */
function request(path, { method = "GET", headers: extra = {}, body } = {}) {
  return new Promise((resolve, reject) => {
    const req = http.request(`http://${opts.bar}${path}`, { method, headers: { ...headers, ...extra, "Content-Length": Buffer.byteLength(body ?? "") }, timeout: 8000 }, (res) => {
      let text = "";
      res.setEncoding("utf8");
      res.on("data", (chunk) => (text += chunk));
      res.on("end", () => resolve({ status: res.statusCode, ok: res.statusCode >= 200 && res.statusCode < 300, text }));
      res.on("error", reject);
    });
    req.on("timeout", () => req.destroy(new Error("timed out")));
    req.on("error", reject);
    req.end(body);
  });
}

async function bar(path, init = {}) {
  let res;
  try {
    res = await request(path, init);
  } catch (err) {
    throw new Error(`the BUSY Bar at ${opts.bar} didn't answer (${err?.code ?? err?.message ?? err})`);
  }
  if (res.status === 401 || res.status === 403) throw new Error(`the BUSY Bar at ${opts.bar} wants its HTTP API password (--key)`);
  return res;
}

async function json(path) {
  const res = await bar(path);
  if (!res.ok) return { status: res.status, body: null };
  try {
    return { status: res.status, body: JSON.parse(res.text) };
  } catch {
    throw new Error(`the BUSY Bar sent something that isn't JSON for ${path.split("?")[0]}`);
  }
}

/** The bar's clock: its time in ms, and its local day of the week and minute of the day. */
async function barTime() {
  const { body } = await json("/api/time");
  const stamp = String(body?.timestamp ?? "");
  const m = stamp.match(/^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)/);
  if (!m) throw new Error(`the BUSY Bar's time came back as "${stamp}"`);
  const weekday = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])).getUTCDay();
  return { now: Date.parse(stamp), weekday, minute: +m[4] * 60 + +m[5], day: `${m[1]}${m[2]}${m[3]}` };
}

const minuteOf = (text, fallback) => {
  const m = String(text ?? fallback).match(/^(\d{1,2}):(\d{2})$/);
  return m ? +m[1] * 60 + +m[2] : minuteOf(fallback, "00:00");
};

/** Unglue's settings as the bar keeps them, with Unglue's own defaults. */
async function settings() {
  const { status, body } = await json(`/api/apps/settings?app_id=${APP_ID}`);
  if (!body) return { installed: status !== 404 && status !== 400 ? null : false };
  const v = body.values ?? {};
  const interval = Math.min(120, Math.max(10, Number(v.interval_min) || 30));
  return {
    installed: true,
    interval,
    from: minuteOf(v.active_from, "09:00"),
    to: minuteOf(v.active_to, "18:00"),
    weekends: v.weekends === true,
    break: Math.min(10, Math.max(1, Number(v.break_min) || 2)),
    routine: v.routine !== false,
    routineAt: minuteOf(v.routine_at, "14:00"),
  };
}

const active = (s, t) => {
  if (!s.weekends && (t.weekday === 0 || t.weekday === 6)) return false;
  return s.from <= s.to ? t.minute >= s.from && t.minute < s.to : t.minute >= s.from || t.minute < s.to;
};

/** Unglue's storage on the bar: { format_version, data: { key: "string" } }. */
async function readStore() {
  const { status, body } = await json(`/api/storage/read?path=${encodeURIComponent(STORAGE_PATH)}`);
  if (!body) {
    if (status === 404) return { format_version: 1, data: {} };
    throw new Error(`the BUSY Bar answered ${status} for Unglue's storage`);
  }
  return { format_version: body.format_version ?? 1, data: { ...(body.data ?? {}) } };
}

/** "sitStart:dueAt:dueShown", as Unglue writes it. */
function sitState(store) {
  const [a, b, c] = String(store.data.sit ?? "").split(":").map(Number);
  return a && b ? { sitStart: a, dueAt: b, dueShown: c || 0 } : null;
}

/** The BUSY timer: "work" while a session runs, "rest" in an interval session's rest phase, otherwise "none". */
async function busySession() {
  const { body } = await json("/api/busy/snapshot");
  const snap = body?.snapshot;
  if (!snap || !snap.type || snap.type === "NOT_STARTED") return "none";
  if (snap.type === "INTERVAL" && Number(snap.current_interval) % 2 === 1 && !snap.is_paused) return "rest";
  return "work";
}

/** Unglue offers its daily stretch at the first break after its time, until it is done that day. */
function stretchDue(s, t, store) {
  const [day, , stretched] = String(store.data.stats ?? "").split(":");
  return s.routine && t.minute >= s.routineAt && !(day === t.day && stretched === "1");
}

/** The reminder on the phone too, through ntfy.sh. A failure is only logged: the bar has the reminder anyway. */
async function notifyPhone(stretch, s) {
  if (!opts.ntfy) return;
  const [title, message, tags] = stretch
    ? ["Daily stretch", "10 easy desk moves, about 5 minutes. Unglue is open on your BUSY Bar.", "person_in_lotus_position"]
    : ["Time to move", `Stand up and walk for ${s.break} min. Refill water?`, "walking"];
  try {
    const res = await fetch(`https://ntfy.sh/${opts.ntfy}`, {
      method: "POST",
      headers: { Title: title, Tags: tags, Priority: "high" },
      body: message,
      signal: AbortSignal.timeout(8000),
    });
    if (!res.ok) throw new Error(`ntfy.sh answered ${res.status}`);
    say(`Sent "${title}" to your phone.`);
  } catch (err) {
    say(`Couldn't reach your phone through ntfy.sh (${err?.cause?.code ?? err?.message ?? err}).`);
  }
}

const startedAt = { bar: 0 };
let lastNudge = 0;
/** The last time the helper saw an interval session's rest phase: a break, as good as one Unglue counted. */
let lastRest = 0;
let waitingSaid = false;
let lastProblem = "";

const say = (message) => console.log(`${new Date().toLocaleTimeString()}  ${message}`);

async function tick() {
  const s = await settings();
  if (s.installed === false) throw new Error(`Unglue (${APP_ID}) is not installed on the BUSY Bar`);
  if (!s.installed) throw new Error("the BUSY Bar didn't give Unglue's settings");
  const t = await barTime();
  if (!startedAt.bar) startedAt.bar = t.now;
  const session = await busySession();
  if (session === "rest") lastRest = t.now;
  if (!active(s, t)) return;

  const store = await readStore();
  const state = sitState(store);
  // Unglue's own timer while it is counting; otherwise an interval after the latest of: sitting down, a reminder
  // Unglue showed, this helper starting, this helper's last nudge, a session's rest phase.
  const counting = state && !state.dueShown && state.sitStart >= Math.max(lastNudge, lastRest) && state.dueAt >= startedAt.bar;
  const next = counting
    ? state.dueAt
    : Math.max(state?.sitStart ?? 0, state?.dueShown ?? 0, startedAt.bar, lastNudge, lastRest) + s.interval * MINUTE;
  if (t.now < next + GRACE_MS) return;
  if (session !== "none") {
    // The session has the bar, and opening Unglue would be refused: remind once it ends.
    if (!waitingSaid) say("Break overdue, but a BUSY session is running: Unglue opens when it ends.");
    waitingSaid = true;
    return;
  }
  waitingSaid = false;

  // Overdue, and Unglue hasn't shown it: leave it a note to open on the reminder, then open it.
  store.data.nudge = String(t.now);
  const write = await bar(`/api/storage/write?path=${encodeURIComponent(STORAGE_PATH)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(store),
  });
  if (!write.ok) throw new Error(`the BUSY Bar refused the note to Unglue (${write.status})`);
  const launch = await bar(`/api/apps/launch?app_id=${APP_ID}`, { method: "POST" });
  if (launch.status === 409) return; // something with priority (a session that just started) has the bar: next time
  if (!launch.ok) throw new Error(`the BUSY Bar didn't open Unglue (${launch.status})`);
  lastNudge = t.now;
  const stretch = stretchDue(s, t, store);
  say(stretch ? "Stretch time: opened Unglue on the bar." : "Break overdue: opened Unglue on the bar.");
  await notifyPhone(stretch, s);
}

async function loop() {
  try {
    await tick();
    if (lastProblem) say("The BUSY Bar answers again.");
    lastProblem = "";
  } catch (err) {
    const message = String(err?.message ?? err);
    if (message !== lastProblem) say(`${message}. Trying again every ${opts.every} s.`);
    lastProblem = message;
  }
  setTimeout(loop, opts.every * 1000);
}

say(`Watching Unglue on the BUSY Bar at ${opts.bar}. Leave this running; Ctrl+C stops it.`);
void loop();
