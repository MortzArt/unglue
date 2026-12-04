<!-- Made by BUSY Bar Emulator from catalog.json. Edit it freely: once you change it, it is yours and is not made again. -->

# Unglue

Unglue yourself from the chair. While you sit, the front shows the time and a bar that fills up from green to red; every 30 minutes the bar chimes and asks you to stand up and move. Once a day it offers a 5-minute routine of 10 gentle desk stretches, with a little figure doing each move.

Like every BUSY Bar app, Unglue can only remind you while it is open. It doubles as a desk clock so that you can leave it on all day; for reminders while another app is open, run the [helper on your computer](#reminders-while-another-app-is-open).

<img src="screenshots/front-6@8x.png" width="576" alt="Unglue, the front display">
<img src="screenshots/front-7@8x.png" width="576" alt="Unglue, the front display">
<img src="screenshots/front-8@8x.png" width="576" alt="Unglue, the front display">
<img src="screenshots/front-9@8x.png" width="576" alt="Unglue, the front display">
<img src="screenshots/front-5@8x.png" width="576" alt="Unglue, the front display">
<img src="screenshots/back-1@8x.png" width="480" alt="Unglue, the back display">
<img src="screenshots/back-2@8x.png" width="480" alt="Unglue, the back display">
<img src="screenshots/back-3@8x.png" width="480" alt="Unglue, the back display">

## How to use

- **Start**: Starts the break when it asks, or the stretch routine now
- **Wheel turn**: Skips forward or back a move in the routine
- **Wheel press**: I just moved: starts the sitting time again; in the routine, pauses and goes on
- **Back**: Snoozes 5 min, then skips the break; stops the routine; or quits

Every move, with how to do it safely, is on the info page: https://mortzart.github.io/unglue/ (its source is docs/). The routine starts with a 5-second get-ready, then shows each move with its countdown, LEFT or RIGHT for two-sided moves, and the next move in the last 3 seconds. The first break after 14:00 offers the daily stretch. Active hours (09:00 to 18:00 on weekdays), the interval, the break length and the sounds are in the settings. The 30-minute default follows NHS advice and a Columbia University study on breaking up sitting. The figure is drawn by tools/make_art.py and packed with the BUSY Bar firmware's seq2anim encoder; the sounds are made by tools/make_sounds.py.

## Settings

Change them in the BUSY Bar's local web interface.

- **Break every (min)**: Minutes of sitting before it asks you to move. Research points to about every 30 minutes. Unglue reminds you while it is open, so leave it on the bar as your desk clock. Default: 30.
- **Break length (min)**: How long to walk or move. 2 minutes is a good start; 5 is even better. Default: 2.
- **Daily stretch**: Once a day, offer a 5-minute routine of 10 easy desk moves instead of a plain break. Default: on.
- **Daily stretch from**: Offered at the first break after this time. Default: 14:00.
- **Active from**: Default: 09:00.
- **Active until**: Default: 18:00.
- **Weekends too**: Default: off.
- **Sounds**: Default: on.
- **24-hour clock**: The clock on the front. Default: on.

## Reminders while another app is open

An app on the BUSY Bar only runs while it is open, so Unglue can't remind you while you use another app. The helper in `helper/` fixes that: it runs on your computer, and when a break is overdue and Unglue isn't open to show it, it opens Unglue on the bar, straight on the "Stand up" screen. It follows Unglue's settings (the interval, the active hours, weekends) and its timer: a break you take in Unglue starts the count again.

It does interrupt the app that is on the bar, so it is up to you to run it. It never interrupts a BUSY session (the focus timer you start on the bar or in the BUSY app): while one runs, no app can open, so the helper waits and reminds you as soon as the session ends if you sat through it. The rest phase of an interval session counts as a break.

1. Install [Node.js](https://nodejs.org) 18 or newer. Nothing else is needed.
2. Download this repository: on GitHub, press **Code**, then **Download ZIP**, and unzip it. Only the `helper` folder is used.
3. Open a terminal in the unzipped folder and start the helper, for the way your bar is connected:

   ```sh
   node helper/nudge.mjs                                       # a BUSY Bar on USB
   node helper/nudge.mjs --bar 192.168.1.42 --key <password>   # a BUSY Bar on Wi-Fi
   node helper/nudge.mjs --bar 127.0.0.1:8640                  # BUSY Bar Emulator
   ```

   On Wi-Fi, put your bar's own IP address in place of `192.168.1.42`: it is on the **Network** page of the bar's web interface. `--key` is the HTTP API password, if you set one there; leave it out if not.

Leave the terminal open while you work; Ctrl+C stops the helper. It only reminds you while your computer is awake. It talks to the bar only: it reads Unglue's settings and timer, leaves Unglue a note that the break is overdue, and opens it.

When it opens Unglue at the first break after your stretch time, and you haven't stretched yet that day, Unglue opens on the daily stretch instead of a plain break.

### On your phone too

The helper can also send each reminder to your phone, so you get it even away from your desk. It uses [ntfy](https://ntfy.sh), a free notification service that needs no account:

1. Install the free **ntfy** app on your phone (App Store or Google Play).
2. In the app, tap **+** and subscribe to a topic with a name nobody would guess, like `unglue-desk-7q2x9`: anyone who knows the name can read it.
3. Start the helper with the same name: `node helper/nudge.mjs --ntfy unglue-desk-7q2x9` (add `--bar` and `--key` as above if your bar is on Wi-Fi).

You then get "Time to move" for a break and "Daily stretch" for the stretch, at the moment the helper opens Unglue on the bar. The helper sends only that title and one line, to your topic on ntfy.sh.

## Build and install

```sh
npm ci
npm run build         # dist/dev.mortzart.unglue.tgz
npm run app:install   # on a BUSY Bar connected over USB
```

Or open the folder in BUSY Bar Emulator and press Refresh.

## License

MIT: see [LICENSE](LICENSE).

Made for [BUSY Bar](https://busy.app).
