# Huion Kamvas 13 Gen 3 Linux — kamvas-bridge

Linux setup, diagnostics and configurable userspace remapping for the Huion Kamvas 13 Gen 3
(GS1333, `256c:2008`). The complete dial path has been confirmed on physical
hardware running Arch/CachyOS with Hyprland and niri on Wayland.

> Status: Experimental, tested on real hardware.

<p align="center">
  <img src="img/print.png" alt="kamvas-bridge desktop configuration panel" width="760" />
  <br />
  <em>Optional PySide6 desktop panel (<code>kamvas-bridge gui</code>) for buttons, dial modes, display mapping, and live diagnostics.</em>
</p>

## Project note

This project was created to solve a real compatibility issue I encountered while
using the Huion Kamvas 13 Gen 3 on Linux.

AI-assisted development was used extensively during research, implementation,
debugging, testing and documentation. The resulting software has been tested on
real hardware, but this repository is not intended to represent the code as
entirely hand-written by me or as a traditional portfolio project.

I am publishing it because the work may be useful to other Huion users facing
similar Linux compatibility issues.

Bug reports, testing on other systems, improvements and contributions are
welcome.

## Features

- Huion Kamvas 13 Gen 3 / GS1333 support
- Linux Wayland support (tested on Hyprland and niri)
- Hyprland and niri display mapping
- Configurable tablet buttons
- Dual dial support
- Automatic systemd user service
- Hotplug support
- HID-BPF integration
- evdev → uinput remapping
- Diagnostic and recovery tools
- No X11/xinput dependency

## Architecture

```text
GS1333 -> huion-switcher -> HID-BPF -> evdev/libinput tablet-pad
       -> kamvas-bridge user service
       -> uinput virtual pointer + virtual keyboard -> applications

HID-BPF stylus -> compositor device mapping (Hyprland / niri) -> configured Kamvas output
```

Physical testing confirmed:

- the top dial scrolls vertically in real applications;
- the bottom dial's normalized `REL_HWHEEL` events worked through the original
  horizontal-scroll mapping;
- the HID-BPF stylus can be mapped exclusively to the Kamvas display;
- the uinput remapper runs without root after its targeted udev permissions are
  installed.

The normal path reads only the normalized `REL_WHEEL` and `REL_HWHEEL` events
and `BTN_0` through `BTN_6` events created by upstream HID-BPF. It does not
parse hidraw, duplicate the upstream decoder, or apply arbitrary debounce.
Hidraw remains a compatibility fallback for unsupported kernels/distributions.

The configurable button shortcuts and bottom-dial zoom mapping are also
confirmed on real hardware (CachyOS + Wayland) in addition to being covered by
hardware-independent tests.

## Installation from a checkout

On an installed, updated CachyOS/Arch system, clone as the regular desktop user:

```bash
sudo pacman -S --needed git python
git clone https://github.com/dev-knz/huion-kamvas-13-gen3-linux.git
cd huion-kamvas-13-gen3-linux
```

Only on a fresh Live ISO whose package databases do not exist yet, bootstrap
with `sudo pacman -Sy --needed git python` instead.

Do not run the Python command itself with `sudo`. The setup requests `sudo` only
for its audited package and system-file operations.

## Setup

Preview every operation without changing the system:

```bash
PYTHONPATH=src python -m kamvas_bridge setup --dry-run
```

Apply upstream support, permissions and the automatic remapper service:

```bash
PYTHONPATH=src python -m kamvas_bridge setup --apply
```

For Hyprland, first list the actual outputs:

```bash
hyprctl -j monitors
```

Then pass the connector used by the Kamvas explicitly. `HDMI-A-1` is only an
example and is never assumed automatically:

```bash
PYTHONPATH=src python -m kamvas_bridge setup --apply \
  --hyprland-output HDMI-A-1
```

The Hyprland mapping targets only the confirmed HID-BPF device
`huion-huion-tablet_gs1333-stylus`. It does not configure the older
`huion-huion-tablet_gs1333-pen` interface.

The setup is idempotent. Re-running it refreshes the managed runtime copy,
reloads the systemd user unit and restarts the remapper with the current code.
It creates the default remapper configuration only when none exists and never
overwrites a customized file.
It does not overwrite the user's Hyprland configuration: it installs a separate
managed fragment and adds one marked, removable include block.

### Live ISO and kernel safety

On an installed CachyOS/Arch system, setup uses a full `pacman -Syu` transaction.
On an ArchISO/CachyOS Live environment it avoids a full upgrade and installs only
the selected packages with `pacman -Sy --needed`.

Before and after the package transaction, setup compares `uname -r` with the
available `/usr/lib/modules`/`/lib/modules` directories. If they do not match,
setup stops before `modprobe` and service activation. Reboot into the matching
installed kernel and run setup again. Do not keep updating a broken Live session
just to force the hardware test through.

## Automatic daily use

Setup installs and enables `kamvas-bridge.service` in the current user's systemd
manager. It starts at login, restarts after failures, keeps waiting when the
tablet is disconnected, and follows changing `/dev/input/event*` numbers after
hotplug. No terminal needs to remain open.

Useful controls:

```bash
PYTHONPATH=src python -m kamvas_bridge service status
PYTHONPATH=src python -m kamvas_bridge service restart
PYTHONPATH=src python -m kamvas_bridge service disable
PYTHONPATH=src python -m kamvas_bridge service enable
```

Logs:

```bash
journalctl --user -u kamvas-bridge.service -b --no-pager
```

The service executes a managed copy below
`$XDG_DATA_HOME/kamvas-bridge/runtime` (normally
`~/.local/share/kamvas-bridge/runtime`), so daily operation does not depend on
the clone remaining in the same directory.

## Configurable buttons and dials

Setup creates the XDG-aware configuration at:

```text
$XDG_CONFIG_HOME/kamvas-bridge/config.toml
```

The normal location is `~/.config/kamvas-bridge/config.toml`. Find or validate
it with:

```bash
PYTHONPATH=src python -m kamvas_bridge config path
PYTHONPATH=src python -m kamvas_bridge config validate
```

The physical controls confirmed on the GS1333 (all on the same
`HUION Huion Tablet_GS1333 Keypad` evdev node) are:

| Physical control | evdev event | Code | `MSC_SCAN` / direction |
| --- | --- | ---: | --- |
| Top side button | `BTN_0` | 256 | `90001` |
| Second side button | `BTN_1` | 257 | `90002` |
| Third side button | `BTN_2` | 258 | `90003` |
| Fourth side button | `BTN_3` | 259 | `90004` |
| Bottom side button | `BTN_4` | 260 | `90005` |
| Top dial center button | `BTN_5` | 261 | `90006` |
| Bottom dial center button | `BTN_6` | 262 | `90007` |
| Top dial rotation | `REL_WHEEL` | 8 | `+1` clockwise / `-1` counterclockwise |
| Bottom dial rotation | `REL_HWHEEL` | 6 | `+1` clockwise / `-1` counterclockwise |

`BTN_STYLUS` is intentionally not remapped. The generated defaults are:

```toml
[notifications]
enabled = true

[buttons]
BTN_0 = "ctrl+z"
BTN_1 = "disabled"
BTN_2 = "disabled"
BTN_3 = "disabled"
BTN_4 = "disabled"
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

[[bottom_dial.modes]]
name = "Zoom"
clockwise = "zoom_in"
counterclockwise = "zoom_out"
step = 1

[[bottom_dial.modes]]
name = "Brush Size"
clockwise = "]"
counterclockwise = "["
step = 1
```

Simple single-mode `[top_dial]` / `[bottom_dial]` tables remain supported for
backward compatibility. Pressing `BTN_5` or `BTN_6` cycles through the
configured modes of the top or bottom dial (a silent no-op when a dial has only
one mode) and shows a lightweight desktop notification via `notify-send` when
`[notifications] enabled = true`.

To inspect live evdev events and see what each button or dial triggers:

```bash
PYTHONPATH=src python -m kamvas_bridge identify
```

Edit the config file directly, validate it, and reload via `SIGHUP` or service
restart (reinstalling is unnecessary):

```bash
PYTHONPATH=src python -m kamvas_bridge config validate
kill -HUP "$(systemctl --user show -p MainPID --value kamvas-bridge.service)"
# or: PYTHONPATH=src python -m kamvas_bridge service restart
```

Shortcut parsing is case-insensitive and accepts zero or more of `ctrl`,
`shift`, `alt`, and `super`, followed by one normal key (e.g. `ctrl+c`,
`ctrl+shift+z`, `alt+tab`, `[`, `]`, `space`, `escape`, `enter`, `delete`,
`f5`). Additional actions:

- Scroll and modifier+scroll: `scroll_up`, `scroll_down`, `scroll_left`,
  `scroll_right`, `ctrl+scroll_up`, `ctrl+scroll_down` (also `shift+`/`alt+`).
- Mouse clicks: `middle_click`, `right_click`.
- Zoom shortcuts: `zoom_in` (`Ctrl+Shift+=`), `zoom_out` (`Ctrl+-`).
- Hold actions (buttons only): `hold:space`, `hold:alt`, `hold:shift`,
  `hold:ctrl`, `hold:middle_click`, `hold:right_click` (safely released on
  disconnect, `SIGTERM`, `SIGHUP`, and shutdown).
- Dial mode cycling (buttons only): `cycle_top_dial`, `cycle_bottom_dial`.
- `disabled`: consume the control without emitting an event.

Configuration cannot execute shell commands, scripts, timed macros, or
arbitrary programs. While running, the daemon publishes a user-private (`0600`)
read-only status snapshot at `$XDG_RUNTIME_DIR/kamvas-bridge/state.json`.

## Optional desktop GUI (`PySide6`)

An optional graphical panel is available without adding any Qt dependency to the
background daemon or CLI commands.

On Arch Linux / CachyOS, prefer the system package so Qt is not duplicated
inside a Python virtual environment:

```bash
sudo pacman -S python-pyside6
```

On other distributions (or inside an isolated environment when not using system
Qt), install the optional `gui` extra from `pyproject.toml`:

```bash
pip install '.[gui]'
```

Launch the panel directly from a checkout (or start minimized to the system tray):

```bash
PYTHONPATH=src python -m kamvas_bridge gui
PYTHONPATH=src python -m kamvas_bridge gui --minimized
```

Or install it as a regular desktop application in one command (creates
`~/.local/bin/kamvas-bridge-gui`, installs the SVG icon, and adds **Kamvas
Bridge** to your application launcher):

```bash
PYTHONPATH=src python -m kamvas_bridge desktop install
# Optional: also start minimized in the tray at login
PYTHONPATH=src python -m kamvas_bridge desktop install --autostart
```

On `niri` sessions (which do not always run `~/.config/autostart/*.desktop`
automatically), add `spawn-at-startup "kamvas-bridge-gui" "--minimized"` to
`~/.config/niri/config.kdl`.

Remove the desktop launcher, icon, and autostart entry without affecting the
background daemon:

```bash
PYTHONPATH=src python -m kamvas_bridge desktop uninstall
```

The GUI provides:

- an interactive Kamvas 13 Gen 3 layout and clickable control overview to edit
  `BTN_0`–`BTN_6`, `top_dial`, and `bottom_dial` modes, `step` divisors, and
  desktop notifications;
- a `Record` button to capture keyboard shortcuts directly alongside curated
  presets (`hold:*`, mouse clicks, `ctrl+scroll_*`, dial cycling);
- explicit opaque **Light** (default) and **Dark** themes persisted separately
  in `$XDG_CONFIG_HOME/kamvas-bridge/gui.json` without touching `config.toml`;
- atomic `config.toml` saving with live `SIGHUP` reload (note: saving through
  the GUI rewrites `config.toml` cleanly and may remove manual comments);
- display output discovery for Hyprland (`hyprctl -j monitors`) and niri
  (`niri msg outputs`);
- live `doctor` diagnostics and a read-only `ABS_PRESSURE` pen meter (strictly
  without `evdev` `grab()`, active only while the Diagnostics tab is open);
- a system tray icon and live active dial mode indicator reading `state.json`,
  where quitting closes only the GUI and keeps `kamvas-bridge.service` running.

## Manual development mode

The manual command remains available. Disable the automatic instance first so
the instance lock does not reject the second process:

```bash
PYTHONPATH=src python -m kamvas_bridge service disable
PYTHONPATH=src python -m kamvas_bridge remap
```

After testing, stop the foreground command with `Ctrl+C` and restore automatic
operation:

```bash
PYTHONPATH=src python -m kamvas_bridge service enable
```

## Hyprland output mapping

Configure or change the output without rerunning the system setup:

```bash
PYTHONPATH=src python -m kamvas_bridge hyprland configure \
  --output HDMI-A-1
PYTHONPATH=src python -m kamvas_bridge hyprland status
```

Current Hyprland Lua configurations receive `kamvas_bridge.lua` and a guarded
`pcall(require, "kamvas_bridge")` include. Legacy `hyprland.conf` configurations
receive a separate `kamvas-bridge.conf` fragment and marked `source` block.

To choose another monitor, rerun `configure` with a name from
`hyprctl -j monitors`. To remove only the project-managed mapping:

```bash
PYTHONPATH=src python -m kamvas_bridge hyprland remove
```

## niri output mapping

On [niri](https://github.com/YaLTeR/niri), list your connected outputs:

```bash
niri msg outputs
```

Then configure the tablet mapping in `~/.config/niri/config.kdl`:

```kdl
input {
    tablet {
        map-to-output "HDMI-A-1"
    }
}
```

Replace `"HDMI-A-1"` with the output name reported by `niri msg outputs` for the
Kamvas display.

## Diagnosis and recovery

Run diagnostics as the regular user:

```bash
PYTHONPATH=src python -m kamvas_bridge doctor
```

Doctor distinguishes:

- missing/incomplete HID-BPF installation;
- installed but unloaded HID-BPF;
- missing GS1333 Keypad;
- evdev permission failure;
- missing or unwritable `/dev/uinput`;
- inactive, failed or active remapper service;
- invalid remapper configuration;
- missing virtual pointer or virtual keyboard;
- missing Hyprland mapping, output or HID-BPF stylus;
- Live ISO/running-kernel module mismatch.

It never runs recovery commands automatically. For an installed-but-unloaded
HID-BPF path, the documented recovery is:

```bash
sudo systemd-hwdb update
sudo udevadm control --reload
sudo udevadm trigger --subsystem-match=hid
```

Then physically unplug the Kamvas, wait two seconds, reconnect it, and rerun
doctor. A fully operating configured system reports:

```text
upstream HID path: READY
remapper config: READY (.../kamvas-bridge/config.toml)
remapper service: ACTIVE (running)
remapper: READY
Hyprland mapping: READY
```

### Troubleshooting: tablet disconnected (`[Errno 19] No such device`)

If buttons or dials stop responding while `kamvas-bridge.service` remains
`active (running)`, `$XDG_RUNTIME_DIR/kamvas-bridge/state.json` reports
`"connected": false` / `"devices": []`, or the service logs show
`waiting for HUION Huion Tablet_GS1333 Keypad` right after
`[Errno 19] No such device`, the system lost the USB/HID device rather than the
daemon crashing.

Quick checklist:

```bash
systemctl --user status kamvas-bridge.service
journalctl --user -u kamvas-bridge.service -n 25 --no-pager
cat "$XDG_RUNTIME_DIR/kamvas-bridge/state.json"
PYTHONPATH=src python -m kamvas_bridge doctor
lsusb | grep -i 256c   # expected VID:PID 256c:2008
```

- Power-cycle the tablet or unplug and reconnect the USB cable. The daemon
  monitors hotplug and automatically reattaches as soon as the
  `/dev/input/event*` node returns.
- Seeing a single `[Errno 13] Permission denied` line immediately followed by
  `GS1333 Keypad connected` during hotplug is harmless — it is a brief timing
  race while udev finishes applying `uaccess` permissions.
- For intermittent disconnects, connect the tablet directly to a rear
  motherboard USB port (avoiding USB hubs or front-panel ports) and check
  whether kernel USB autosuspend is putting the device to sleep.

## Uninstalling/reverting project changes

Remove the automatic user service and managed runtime copy:

```bash
PYTHONPATH=src python -m kamvas_bridge service uninstall
```

Remove the managed Hyprland fragment/include:

```bash
PYTHONPATH=src python -m kamvas_bridge hyprland remove
```

The two system files owned by this project can be removed explicitly:

```bash
sudo rm -f /etc/udev/rules.d/70-kamvas-bridge.rules
sudo rm -f /etc/modules-load.d/kamvas-bridge.conf
sudo udevadm control --reload
```

This intentionally does not remove `udev-hid-bpf`, `huion-switcher` or their
upstream rules because they may be useful independently. It also does not unload
`uinput`, which other applications may be using.

## Development tests

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

The tests do not require a physical tablet, Hyprland session, systemd user bus,
or Linux input device.

## Documentation

- [Architecture and hotplug](docs/architecture.md)
- [Installer and service lifecycle](docs/setup.md)
- [Hyprland stylus mapping](docs/hyprland.md)
- [Normalized dial remapping](docs/remapping.md)
- [Testing and recovery](docs/testing.md)
- [Observed fallback protocol](docs/protocol.md)

## Scope

Only the Huion Kamvas 13 Gen 3 / GS1333 (`256c:2008`) is supported. Per-app
profiles, arbitrary shell macros/commands, and global stylus pressure curves via
`uinput` interception are intentionally not implemented. The desktop GUI is
optional and decoupled from the headless daemon.

## License

MIT License.
Copyright (c) 2026
