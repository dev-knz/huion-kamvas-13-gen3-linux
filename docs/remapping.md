# Configurable normalized-event remapping

The supported path consumes the GS1333 Keypad events already normalized by
upstream HID-BPF. It never decodes the vendor hidraw reports in the normal
remapper.

```text
physical evdev event
  -> logical button/dial direction
  -> action selected from config.toml (+ mutable RuntimeState for holds/modes/step)
  -> separate uinput pointer or keyboard
  -> compositor/application
```

## Configuration lifecycle

The configuration is XDG-aware:

```text
$XDG_CONFIG_HOME/kamvas-bridge/config.toml
~/.config/kamvas-bridge/config.toml   # normal fallback
```

Setup creates a documented default with exclusive-create semantics. An
existing file is validated but never replaced. If the file is absent when the
remapper is run directly, the same internal defaults are used.

```bash
PYTHONPATH=src python -m kamvas_bridge config path
PYTHONPATH=src python -m kamvas_bridge config validate
```

### Live reload (`SIGHUP`)

After editing `config.toml`, you can reload the running daemon without
restarting it by sending `SIGHUP` (or restarting the systemd user service):

```bash
kill -HUP "$(systemctl --user show -p MainPID --value kamvas-bridge.service)"
```

On `SIGHUP`:
- the file is re-read and validated via `parse_config`;
- if invalid, an error is logged and the previous valid configuration stays active;
- if valid, all currently held virtual keys/buttons are released (`release_all()`),
  the new configuration is swapped in atomically, and out-of-range dial mode
  indices reset to `0`.

## Buttons (physically confirmed)

All side buttons, dial-center buttons, and dial rotation events arrive on the
same `HUION Huion Tablet_GS1333 Keypad` evdev interface.

| Control | evdev code | Scan code | Default |
| --- | ---: | --- | --- |
| Top side button (`BTN_0`) | 256 | `90001` | `ctrl+z` |
| Second side button (`BTN_1`) | 257 | `90002` | `disabled` |
| Third side button (`BTN_2`) | 258 | `90003` | `disabled` |
| Fourth side button (`BTN_3`) | 259 | `90004` | `disabled` |
| Bottom side button (`BTN_4`) | 260 | `90005` | `disabled` |
| Top dial center button (`BTN_5`) | 261 | `90006` | `cycle_top_dial` |
| Bottom dial center button (`BTN_6`) | 262 | `90007` | `cycle_bottom_dial` |

- Normal shortcuts, mouse clicks, and mode switches fire once on press (`value=1`).
  Release (`value=0`) and autorepeat (`value=2`) events are ignored.
- Hold actions (`hold:space`, `hold:alt`, `hold:shift`, `hold:ctrl`,
  `hold:middle_click`, `hold:right_click`) press on `value=1`, release on
  `value=0`, and ignore autorepeat (`value=2`). Active holds are tracked with
  reference counting in `RuntimeState` and released automatically on device
  disconnect, `SIGTERM`/`SIGINT`, `SIGHUP`, and shutdown.
- `BTN_STYLUS` is left untouched.

## Dials and modes (physically confirmed)

| Source event | Code | Logical control | Default modes |
| --- | ---: | --- | --- |
| `REL_WHEEL` `value=+1` | 8 | top dial clockwise | Mode 1 (`Scroll`): `scroll_up`; Mode 2 (`Zoom`): `ctrl+scroll_up` |
| `REL_WHEEL` `value=-1` | 8 | top dial counterclockwise | Mode 1 (`Scroll`): `scroll_down`; Mode 2 (`Zoom`): `ctrl+scroll_down` |
| `REL_HWHEEL` `value=+1` | 6 | bottom dial clockwise | Mode 1 (`Zoom`): `zoom_in`; Mode 2 (`Brush Size`): `]` |
| `REL_HWHEEL` `value=-1` | 6 | bottom dial counterclockwise | Mode 1 (`Zoom`): `zoom_out`; Mode 2 (`Brush Size`): `[` |
| `REL_WHEEL_HI_RES` | 11 | companion event | ignored |
| `REL_HWHEEL_HI_RES` | 12 | companion event | ignored |

Both simple `[top_dial]`/`[bottom_dial]` tables and multi-mode lists
`[[top_dial.modes]]`/`[[bottom_dial.modes]]` are supported:

```toml
[notifications]
enabled = true

[buttons]
BTN_0 = "ctrl+z"
BTN_1 = "hold:space"
BTN_5 = "cycle_top_dial"
BTN_6 = "cycle_bottom_dial"

[[top_dial.modes]]
name = "Scroll"
clockwise = "scroll_up"
counterclockwise = "scroll_down"
step = 1

[[top_dial.modes]]
name = "Zoom"
clockwise = "ctrl+scroll_up"
counterclockwise = "ctrl+scroll_down"
step = 1
```

- `step` (optional integer `>= 1`, default `1`) divides dial ticks so one action
  fires every `step` detents. The accumulator resets whenever rotation direction
  reverses, the mode cycles, or config reloads.
- If a dial defines only one mode (including simple `[top_dial]`/`[bottom_dial]`
  tables), `cycle_top_dial` / `cycle_bottom_dial` is a silent no-op.
- When `[notifications] enabled = true` and a multi-mode dial cycles, a
  lightweight desktop notification is sent via `notify-send` (with replace-id
  when supported). Missing `notify-send` or notification daemons fail silently.
- HI_RES companion events remain ignored so each physical detent fires only once.

## Live inspection (`identify`)

Inspect raw evdev codes, values, and mapped actions without grabbing the device:

```bash
PYTHONPATH=src python -m kamvas_bridge identify
```

## Actions and virtual devices

Special actions:

```text
disabled
scroll_up  scroll_down  scroll_left  scroll_right
ctrl+scroll_up  ctrl+scroll_down  shift+scroll_*  alt+scroll_*
middle_click  right_click
zoom_in  zoom_out
cycle_top_dial  cycle_bottom_dial
hold:<key|modifier|middle_click|right_click>
```

Other strings are parsed as a bounded keyboard chord: zero or more of `ctrl`,
`shift`, `alt`, and `super`, plus one supported normal key.

The virtual pointer exposes `BTN_LEFT`, `BTN_RIGHT`, `BTN_MIDDLE`, `REL_X`,
`REL_Y`, `REL_WHEEL`, and `REL_HWHEEL`. A separate `kamvas-bridge Virtual Keyboard`
exposes the bounded set of keyboard keys. For modifier+scroll actions, modifiers
are reference-counted with active `hold:` modifiers and flushed in order:
keyboard press + `syn` → pointer scroll + `syn` → keyboard release (in `finally`) + `syn`.

No configured string is passed to a shell.

## Runtime state file

While running, the remapper atomically writes a user-private (`0600`) read-only
JSON snapshot to `$XDG_RUNTIME_DIR/kamvas-bridge/state.json` containing the
daemon PID, connected keypad paths, and active dial modes. The file is removed
on clean shutdown.
