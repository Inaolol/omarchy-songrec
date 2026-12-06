# omarchy-songrec

An Omarchy shell plugin for identifying playing music with [SongRec](https://github.com/marin-m/SongRec).

Opening the SongRec window every time a song catches your ear gets old fast. This plugin puts a small icon in your Omarchy bar and lets you trigger recognition from a keybinding. While it listens, a pulsing accent glow wraps the edges of your screen so you know it is running without getting in the way of your clicks. When SongRec matches a track, a popup opens with the cover art, title, artist, and a Play button that searches the song directly in your YouTube Music webapp.

## What it does

- Listens to your current system audio output by reading the default PipeWire or PulseAudio sink monitor via `pactl`, so switching to headphones or Bluetooth still works.
- Includes a microphone button inside the popup for songs playing in the room.
- Draws a click-through screen-edge glow and bottom pill in your active Omarchy theme accent color while listening.
- Opens a popup card with album art, a Play button (`omarchy-launch-webapp` targeting YouTube Music), and a Copy button (`wl-copy`).
- Saves your last 10 matches in `~/.local/state/omarchy/songrec-history.json`.
- Stops on its own after 18 seconds if nothing matches, or immediately when you trigger it again.

## Requirements

- [SongRec](https://github.com/marin-m/SongRec): `sudo pacman -S songrec`
- `python3`, `pactl`, and `wl-copy` (all present on a standard Omarchy install)

## Install

```bash
omarchy plugin add https://github.com/<your-username>/omarchy-songrec.git --enable
```

If you cloned it locally first:

```bash
omarchy plugin add ~/Projects/omarchy-songrec --enable
```

Put it on the bar if it is not already placed:

```bash
omarchy bar put olol.songrec --section right
```

## Keybinding

Add a binding in `~/.config/hypr/bindings.lua` and run `hyprctl reload`:

```lua
o.bind("ALT + M", "Identify music (SongRec)", "omarchy-shell olol.songrec listen")
```

Press `Alt + M` once to start listening on your speakers, and press it again to cancel.

## Usage

- **Left-click the bar icon.** Open or close the popup card. Inside the popup, click **Speakers** to listen to system audio or the **Microphone** icon to listen to your mic.
- **Right-click the bar icon.** Start or cancel listening on system audio without opening the popup first.
- **Play.** Launches `https://music.youtube.com/search?q=<artist>+<title>` through `omarchy-launch-webapp`.
- **Copy.** Copies `Artist - Title` to the Wayland clipboard.

## IPC commands

You can drive the plugin from scripts or extra bindings through `omarchy-shell`:

```bash
omarchy-shell olol.songrec listen      # toggle speaker recognition
omarchy-shell olol.songrec listenMic   # toggle microphone recognition
omarchy-shell olol.songrec toggle      # toggle the popup card
omarchy-shell olol.songrec state       # prints idle, listening:speakers, or listening:mic
```

## License

MIT. See [LICENSE](LICENSE).
