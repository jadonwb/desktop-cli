---
name: Desktop
description: Observe and drive native desktop apps on Hyprland via the `desktop` CLI (screenshots, AT-SPI tree, Wayland clicks/typing/keys, and optional headless sandbox). Triggers: desktop, UI test, click, screenshot, computer use, Hyprland, native app.
---

# Desktop

Drive native Hyprland desktop apps with the `desktop` CLI (JSON output). For web
apps, prefer browser tools instead.

## Workflow

1. **Orient:** run `desktop windows` and `desktop shot [SELECTOR]` (then read
   the returned PNG path). For GTK/Qt apps, `desktop tree [SELECTOR]` gives
   control names, states, and exact screen `center: [x, y]` coordinates.
2. **Coordinates:** `desktop shot` defaults to scale `1`, so PNG pixel
   `(px, py)` maps directly to logical screen `(region.x + px, region.y + py)`
   (or `(px, py)` when `region.x == 0, region.y == 0`).
3. **Act:** use `click`, `move`, `drag`, `scroll`, `type`, `key`, `focus`,
   `launch`, `close`, `wait`.
4. **Verify:** take another `desktop shot` (or `desktop tree`) after acting;
   don't assume an action succeeded blindly.

## Commands

```sh
desktop windows                                   # list windows + active
desktop monitors                                  # list monitors
desktop shot [SELECTOR] [-r X,Y,W,H] [-s SCALE]   # PNG at 1:1 logical pixels
desktop tree [SELECTOR] [--apps]                  # AT-SPI nodes + click centers
desktop click [X Y] [-b left|right|middle] [--double]
desktop move X Y
desktop drag X1 Y1 X2 Y2 [--ms 250]
desktop scroll up|down|left|right [AMOUNT] [--at X Y]
desktop type "exact text"
desktop key ctrl+s Return                         # one or more combos
desktop focus SELECTOR
desktop close SELECTOR
desktop launch -- CMD [ARGS...]                   # detached, no shell
desktop wait SELECTOR [--state exists|focused|gone] [--timeout 5]
```

## Headless sandbox

When testing an app you can launch yourself, prefer an isolated headless
Hyprland session (private D-Bus, AT-SPI, and empty `HOME`) so you never steal
focus or touch user files:

```sh
desktop sandbox start
desktop -i launch -- my-app
desktop -i wait my-app
desktop -i shot
desktop -i click 420 180
desktop sandbox stop
```

Always stop sandboxes when done. On the live desktop, ask before touching
logins, 2FA, payments, or destructive confirmations.
