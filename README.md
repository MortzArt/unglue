<!-- Made by BUSY Bar Emulator from catalog.json. Edit it freely: once you change it, it is yours and is not made again. -->

# Unglue

Unglue yourself from the chair. While you sit, a bar fills up from green to red; every 30 minutes the bar chimes and asks you to stand up and move. Once a day it offers a 5-minute routine of 10 gentle desk stretches, with a little figure doing each move.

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

- **Break every (min)**: Minutes of sitting before it asks you to move. Research points to about every 30 minutes. Default: 30.
- **Break length (min)**: How long to walk or move. 2 minutes is a good start; 5 is even better. Default: 2.
- **Daily stretch**: Once a day, offer a 5-minute routine of 10 easy desk moves instead of a plain break. Default: on.
- **Daily stretch from**: Offered at the first break after this time. Default: 14:00.
- **Active from**: Default: 09:00.
- **Active until**: Default: 18:00.
- **Weekends too**: Default: off.
- **Sounds**: Default: on.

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
