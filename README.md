# mpris-now-playing

A zero-dependency Python 3 **"Now Playing"** (`/np`) plugin for **[NUchat](https://github.com/lord3nd3r/NUchat)** and **[HexChat](https://github.com/hexchat/hexchat)** on Linux.

It reads what your media player is playing from the standard **MPRIS2** D-Bus interface (`org.mpris.MediaPlayer2.*`) that almost every Linux audio and video player exposes, and posts a tidy, mIRC-colored line with a progress bar to the channel or query you are in:

```text
♫ [Winamp-Linux] lord3nd3r - Eve [███░░░░░░░ 01:09/03:31]
```

One script, one file, no pip packages, and it works with Winamp for Linux, Spotify, VLC, mpv, browsers and any other MPRIS2 player.

---

## About NUchat and HexChat

### [NUchat](https://github.com/lord3nd3r/NUchat)

[NUchat](https://github.com/lord3nd3r/NUchat) is an actively maintained, modern, cross-platform IRC client built with **Qt 6 and QML**. It is inspired by HexChat and supports **HexChat-compatible Python 3 and Lua scripting**, so scripts written for HexChat's Python plugin load and run in NUchat unchanged. This plugin was developed and tested in NUchat and is the recommended client to use it with.

### [HexChat](https://github.com/hexchat/hexchat) (discontinued)

[HexChat](https://github.com/hexchat/hexchat) ([hexchat.github.io](https://hexchat.github.io/)) is the GTK IRC client this plugin's scripting API comes from. **HexChat is a discontinued project.** Development officially ended in **February 2024** with the final **2.16.2** release ([release notes: "2.16.2, The Final Release"](https://github.com/hexchat/hexchat/releases/tag/v2.16.2)), and the repository was **archived by its owner on February 10, 2024**. It is read-only and no longer receives bug fixes, security patches or new features.

This script remains **100% compatible with HexChat's Python 3 plugin API** (the `hexchat` module) for anyone still running HexChat, but **[NUchat](https://github.com/lord3nd3r/NUchat)** is recommended as the active, modern replacement.

### [Winamp for Linux](https://github.com/lord3nd3r/winamp-linux)

[Winamp for Linux](https://github.com/lord3nd3r/winamp-linux) is a native Linux port of Winamp built with Qt. The plugin recognizes it as a first-class player: it is always shown as **`[Winamp-Linux]`**, it is preferred over other players in the same playback state, and it has its own **`/winamp`** shortcut.

---

## Features

- **Automatic MPRIS2 discovery**: finds every `org.mpris.MediaPlayer2.*` player on your session bus, so you never configure player names.
- **Works with all major Linux audio and media players**, including desktop players, terminal players, MPRIS bridges for MPD and web browsers.
- **Smart player selection**: a playing player beats a paused one; within the same state Winamp for Linux comes first, then dedicated audio/media players, then web browsers.
- **Pick a player by name**: `/np vlc`, `/np spotify`, `/np firefox`, and so on.
- **Pretty mIRC-colored output**: orange music note and bold `[Player]` label, bold artist, a 10-block progress bar (green filled, grey empty) and teal timestamps, chosen to stay readable on both dark and light themes.
- **Plain-text mode** (`/np plain`) without colors or bold, for channels that block colors (`+c`).
- **Local preview** (`/np preview`) shows the line only to you, without sending it.
- **Player list** (`/np list`) shows every detected player with its status and current track.
- **Paused tracks** get a `(paused)` suffix; stopped players and players with nothing loaded are reported locally and nothing is sent.
- **Falls back to the file name** when a track has no title tag.
- **Safe metadata**: control characters, line breaks, embedded IRC formatting codes and em/double dashes are stripped from titles and artists, so track metadata cannot inject IRC commands or formatting.
- **Zero external pip dependencies**: automatically uses `dbus-python`, PyGObject/Gio, `busctl` or `gdbus`, whichever is available.
- **HexChat compatible**: uses only standard HexChat Python 3 calls (`hook_command`, `prnt`, `command`, `EAT_ALL`, `PRI_HIGHEST`).

---

## Output Examples

The colored output uses mIRC color codes, which plain text cannot show. Below, each example is shown as it looks without the color codes (the same as `/np plain`), followed by a description of the colors.

**Winamp for Linux** (`/np` or `/winamp`):

```text
♫ [Winamp-Linux] lord3nd3r - Eve [███░░░░░░░ 01:09/03:31]
```

**Spotify** (`/np spotify`):

```text
♫ [Spotify] Less Than Jake - All My Best Friends Are Metalheads [█████░░░░░ 01:42/03:31]
```

**VLC, paused** (`/np vlc`):

```text
♫ [VLC] Big Buck Bunny [███░░░░░░░ 02:30/09:56] (paused)
```

**Firefox, stream without a known length** (`/np firefox`):

```text
♫ [Firefox] Some Channel - Some Video [00:45]
```

**Plain text** (`/np plain`):

```text
♫ [Winamp-Linux] lord3nd3r - Eve [███░░░░░░░ 01:09/03:31]
```

Coloring in the colored (`/np`) version:

| Part | Style |
| --- | --- |
| `♫` | Orange |
| `[Winamp-Linux]` (player label) | Bold, orange |
| Artist | Bold |
| Title | Normal |
| Filled bar blocks `█` | Green |
| Empty bar blocks `░` and the `[ ]` brackets | Grey |
| `01:09/03:31` timestamps | Teal |
| `(paused)` | Orange |

If a track has no artist, only the title is shown. If the length is unknown (for example a radio stream), only the current position is shown, without a bar. If there is no position either, the brackets are left out.

---

## Supported Players and Selection Priority

Any player that implements MPRIS2 works. Known players include:

| Type | Players |
| --- | --- |
| First-class | [Winamp for Linux](https://github.com/lord3nd3r/winamp-linux) |
| Desktop / media players | Spotify, VLC, Audacious, Rhythmbox, Strawberry, Clementine, DeaDBeeF, mpv, Elisa, Amberol, Lollypop, Tauon, QMMP, Sayonara, Pragha, Quod Libet, Amarok, Celluloid, SMPlayer, Harmonoid |
| Streaming clients | TIDAL Hi-Fi, Cider, Feishin, Supersonic, Shortwave |
| Terminal players / MPRIS bridges | cmus, musikcube, ncspot, MOC, MPD (via mpdris2), spotifyd |
| Web browsers | Firefox, Chromium, Google Chrome, Brave, Vivaldi, Microsoft Edge, Opera, LibreWolf, Waterfox, Zen, Epiphany, Falkon, KDE Plasma Browser Integration |
| Other | KDE Connect (media from your phone), and any other MPRIS2 source |

### How the active player is chosen

When you run `/np` without a player name, the plugin looks at every detected player and ranks them:

1. **By playback state:** `Playing` > `Paused` > `Stopped`. A player that is playing always wins over one that is paused.
2. **Within the same state, by kind:** **Winamp-Linux** > **dedicated audio/media players** > **web browsers**.
3. **Ties** are broken alphabetically by player name, so the choice is stable.

Stopped players are only used if nothing is playing or paused, and a stopped player produces a local "is stopped" message instead of a line.

When you name a player (`/np vlc`), the name is matched case-insensitively as a substring of the player's bus name, MPRIS identity or display label, and the same ranking picks between multiple matches.

Run `/np list` to see what is detected and how it is ranked.

---

## Installation

Download the script (same file for both clients):

```bash
curl -fsSLO https://raw.githubusercontent.com/lord3nd3r/mpris-now-playing/main/now_playing.py
```

Or clone the repository:

```bash
git clone https://github.com/lord3nd3r/mpris-now-playing.git
cd mpris-now-playing
```

### NUchat

Copy `now_playing.py` into NUchat's scripts folder:

```bash
mkdir -p ~/.config/NUchat/scripts
cp now_playing.py ~/.config/NUchat/scripts/
```

Scripts in that folder are loaded automatically when NUchat starts. You can also load it from **Scripts > Load Script**, or reload all scripts from **Scripts > Reload All** after updating.

One-liner:

```bash
mkdir -p ~/.config/NUchat/scripts && curl -fsSL -o ~/.config/NUchat/scripts/now_playing.py https://raw.githubusercontent.com/lord3nd3r/mpris-now-playing/main/now_playing.py
```

### HexChat

Copy `now_playing.py` into HexChat's addons folder (requires HexChat's Python 3 plugin):

```bash
mkdir -p ~/.config/hexchat/addons
cp now_playing.py ~/.config/hexchat/addons/
```

Addons in that folder are loaded automatically when HexChat starts. You can also load it with `/py load now_playing.py`, or from **Window > Plugins and Scripts**.

One-liner:

```bash
mkdir -p ~/.config/hexchat/addons && curl -fsSL -o ~/.config/hexchat/addons/now_playing.py https://raw.githubusercontent.com/lord3nd3r/mpris-now-playing/main/now_playing.py
```

When the script loads you will see:

```text
now_playing loaded: /np shares what your media player is playing
```

> **Note:** `/np` and `/winamp` are registered at the highest priority, so if another script (for example a VLC now-playing script) also uses `/np`, this one handles the command while it is loaded.

---

## Requirements

- **Linux** with a running **D-Bus session bus** (any normal desktop session).
- **Python 3**, as provided by NUchat's or HexChat's Python plugin.
- **Any one** of the following D-Bus clients (the plugin tries them in this order):
  1. `dbus-python` (the `python3-dbus` package)
  2. PyGObject / Gio (the `python3-gi` package)
  3. `busctl` (part of systemd)
  4. `gdbus` (part of GLib)
- A media player that exposes MPRIS2 (nearly all Linux players do).

**No `pip install` is needed.**

---

## Commands

| Command | What it does |
| --- | --- |
| `/np` | Sends the colored now-playing line from the automatically chosen player to the current channel or query. |
| `/np <player>` | Same, but uses a specific player, e.g. `/np vlc`, `/np spotify`, `/np firefox`, `/np winamp`. |
| `/np plain [player]` | Sends the line without mIRC colors or bold (for channels that block colors). |
| `/np preview [plain] [player]` | Shows the line locally only, without sending it. `/np status` is an alias. |
| `/np list` | Lists all detected players with their status and current track, locally. `/np players` is an alias. |
| `/np help` | Shows the command help locally. |
| `/winamp [plain] [preview\|status]` | Same as `/np winamp [...]`: always uses Winamp for Linux. `/winamp help` shows help. |

Keywords can be combined and are not case-sensitive, for example `/np preview plain vlc`.

If nothing can be shared, the reason is printed locally and nothing is sent to the channel, for example:

```text
No supported media player is running.
Winamp-Linux is stopped.
VLC is not running.
```

---

## Running Tests

The test suite uses only the Python standard library (`unittest`) and does not need a D-Bus session or a media player:

```bash
python3 -m unittest discover -s tests -v
```

It covers output formatting (colored and plain), the progress bar, time formatting, metadata sanitizing, player labels, selection priority, player matching, D-Bus output parsing, and the `/np` and `/winamp` commands through a fake `hexchat` module. It also checks that the script only uses standard HexChat API calls. The same tests run on GitHub Actions for every push and pull request.

---

## License

Copyright (C) 2026 3nd3r

Licensed under the [GNU General Public License v3.0](LICENSE), the same license as [NUchat](https://github.com/lord3nd3r/NUchat).
