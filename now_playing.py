"""Now playing for NUchat (and HexChat Python 3).

Adds /np to share what a Linux media player is playing, read from the MPRIS2
D-Bus interfaces (org.mpris.MediaPlayer2.*) of Winamp for Linux, VLC, Spotify,
mpv, browsers and other players. /winamp targets Winamp for Linux.

  /np                  send the colored line to the current channel/query:
                       note [Winamp-Linux] Artist - Title [bar pos/len]
  /np plain            send the same line without mIRC colors or bold
  /np preview [plain]  show the line locally only (same as /np status)
  /np help             show this help locally

Linux (MPRIS2 over D-Bus) and Windows 10/11 (GSMTC via built-in PowerShell).
No pip packages needed.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from urllib.parse import unquote, urlsplit

try:
    import hexchat
except ImportError:  # allows importing the module for unit tests
    hexchat = None

__module_name__ = "now_playing"
__module_version__ = "2.1"
__module_description__ = "Share what your media player is playing with /np"

MPRIS_PREFIX = "org.mpris.MediaPlayer2."
OBJECT_PATH = "/org/mpris/MediaPlayer2"
PLAYER_IFACE = "org.mpris.MediaPlayer2.Player"
ROOT_IFACE = "org.mpris.MediaPlayer2"
DBUS_IFACE = "org.freedesktop.DBus"
DBUS_PATH = "/org/freedesktop/DBus"
TIMEOUT_SEC = 2

HELP = [
    "Now playing:",
    "  /np                  send the colored now playing line from the active player",
    "  /np <player>         use a specific player, e.g. /np vlc, /np spotify, /np winamp",
    "  /np plain [player]   send it without colors (for channels that block colors)",
    "  /np preview [plain] [player]  show the line locally without sending (also /np status)",
    "  /np list             list detected players with their status and track (also /np players)",
    "  /np help             show this help",
    "  /winamp              same as /np winamp",
]


class NotRunning(Exception):
    pass


class ReadError(Exception):
    pass


# ---------------------------------------------------------------- D-Bus read

def _unwrap(value):
    """Turn dbus-python types into plain Python types."""
    if isinstance(value, dict):
        return {str(k): _unwrap(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_unwrap(v) for v in value]
    if isinstance(value, bool):
        return bool(value)
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        return float(value)
    if isinstance(value, str):
        return str(value)
    return value


def _run(args):
    try:
        p = subprocess.run(args, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=TIMEOUT_SEC + 1)
    except subprocess.TimeoutExpired:
        raise ReadError("%s timed out" % args[0])
    except OSError as e:
        raise ReadError(str(e))
    out = p.stdout.decode("utf-8", "replace")
    err = p.stderr.decode("utf-8", "replace").strip()
    return p.returncode, out, err


def _not_running_error(text):
    return ("ServiceUnknown" in text or "NameHasNoOwner" in text or
            "not provided by any" in text or "not activatable" in text)


def _busctl_variants(text):
    dec = json.JSONDecoder()
    vals = []
    i = 0
    while True:
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text):
            return vals
        obj, i = dec.raw_decode(text, i)
        vals.append(obj.get("data") if isinstance(obj, dict) else obj)


def _unwrap_busctl(v):
    """Older busctl --json wraps nested variants as {"type":..,"data":..}."""
    if isinstance(v, dict):
        if set(v.keys()) == {"type", "data"}:
            return _unwrap_busctl(v["data"])
        return {k: _unwrap_busctl(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_unwrap_busctl(x) for x in v]
    return v


def _gvariant_unescape(body):
    out, i = [], 0
    simple = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", "'": "'", '"': '"'}
    while i < len(body):
        ch = body[i]
        if ch != "\\" or i + 1 >= len(body):
            out.append(ch)
            i += 1
            continue
        nxt = body[i + 1]
        if nxt in simple:
            out.append(simple[nxt])
            i += 2
        elif nxt == "u" and i + 6 <= len(body):
            out.append(chr(int(body[i + 2:i + 6], 16)))
            i += 6
        elif nxt == "U" and i + 10 <= len(body):
            out.append(chr(int(body[i + 2:i + 10], 16)))
            i += 10
        else:
            out.append(nxt)
            i += 2
    return "".join(out)


class _GV:
    """Minimal parser for gdbus printed GVariant text."""

    def __init__(self, text):
        self.s = text
        self.i = 0

    def ws(self):
        while self.i < len(self.s) and self.s[self.i].isspace():
            self.i += 1

    def parse(self):
        self.ws()
        if self.i >= len(self.s):
            return None
        ch = self.s[self.i]
        if ch == "<":
            self.i += 1
            v = self.parse()
            self.ws()
            if self.i < len(self.s) and self.s[self.i] == ">":
                self.i += 1
            return v
        if ch in "'\"":
            q = ch
            self.i += 1
            buf = []
            while self.i < len(self.s) and self.s[self.i] != q:
                if self.s[self.i] == "\\" and self.i + 1 < len(self.s):
                    buf.append(self.s[self.i:self.i + 2])
                    self.i += 2
                else:
                    buf.append(self.s[self.i])
                    self.i += 1
            self.i += 1
            return _gvariant_unescape("".join(buf))
        if ch in "([":
            close = ")" if ch == "(" else "]"
            self.i += 1
            items = []
            while True:
                self.ws()
                if self.i >= len(self.s):
                    break
                if self.s[self.i] == close:
                    self.i += 1
                    break
                if self.s[self.i] == ",":
                    self.i += 1
                    continue
                items.append(self.parse())
            return items
        if ch == "{":
            self.i += 1
            d = {}
            while True:
                self.ws()
                if self.i >= len(self.s):
                    break
                if self.s[self.i] == "}":
                    self.i += 1
                    break
                if self.s[self.i] == ",":
                    self.i += 1
                    continue
                k = self.parse()
                self.ws()
                if self.i < len(self.s) and self.s[self.i] == ":":
                    self.i += 1
                d[str(k)] = self.parse()
            return d
        if ch == "@":  # type annotation like @as []
            while self.i < len(self.s) and not self.s[self.i].isspace():
                self.i += 1
            return self.parse()
        j = self.i
        while j < len(self.s) and self.s[j] not in ",)]}>":
            j += 1
        tok = self.s[self.i:j].strip()
        self.i = j
        m = re.match(r"^(?:u?int(?:16|32|64)|byte|handle)\s+(-?\d+)$", tok)
        if m:
            return int(m.group(1))
        if tok in ("true", "false"):
            return tok == "true"
        m = re.match(r"^(?:objectpath|bytestring)\s+(.*)$", tok)
        if m:
            t = m.group(1).strip()
            return _gvariant_unescape(t[1:-1]) if t[:1] in "'\"" else t
        try:
            return float(tok)
        except ValueError:
            return tok


def parse_gdbus(text):
    return _GV(text).parse()


def _not_running_error(text):
    return ("ServiceUnknown" in text or "NameHasNoOwner" in text or
            "not provided by any" in text or "not activatable" in text)


class Backend:
    """A D-Bus client. Subclasses implement list_names() and get_all()."""

    name = "backend"

    def list_names(self):
        raise NotImplementedError

    def get_all(self, bus_name, iface):
        raise NotImplementedError


def _mpris_names(names):
    out = []
    for n in names or []:
        n = str(n)
        if n.startswith(MPRIS_PREFIX) and len(n) > len(MPRIS_PREFIX) and n not in out:
            out.append(n)
    return sorted(out)


class DBusPythonBackend(Backend):
    name = "dbus-python"

    def __init__(self):
        import dbus
        self.dbus = dbus
        self.bus = dbus.SessionBus()

    def _call(self, dest, path, iface, method, sig, args):
        try:
            return self.bus.call_blocking(dest, path, iface, method, sig, args,
                                          timeout=TIMEOUT_SEC)
        except self.dbus.DBusException as e:
            n = e.get_dbus_name() or ""
            if "ServiceUnknown" in n or "NameHasNoOwner" in n:
                raise NotRunning()
            raise ReadError(str(e))

    def list_names(self):
        return _mpris_names(_unwrap(self._call(DBUS_IFACE, DBUS_PATH, DBUS_IFACE,
                                               "ListNames", "", ())))

    def get_all(self, bus_name, iface):
        return _unwrap(self._call(bus_name, OBJECT_PATH,
                                  "org.freedesktop.DBus.Properties", "GetAll",
                                  "s", (iface,)))


class GioBackend(Backend):
    name = "PyGObject"

    def __init__(self):
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib
        self.Gio, self.GLib = Gio, GLib
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)

    def _call(self, dest, path, iface, method, params, reply):
        GLib, Gio = self.GLib, self.Gio
        try:
            return self.bus.call_sync(dest, path, iface, method, params,
                                      GLib.VariantType(reply),
                                      Gio.DBusCallFlags.NONE,
                                      TIMEOUT_SEC * 1000, None).unpack()
        except GLib.Error as e:
            msg = str(e)
            if _not_running_error(msg):
                raise NotRunning()
            raise ReadError(msg)

    def list_names(self):
        res = self._call(DBUS_IFACE, DBUS_PATH, DBUS_IFACE, "ListNames", None,
                         "(as)")
        return _mpris_names(_unwrap(res[0]))

    def get_all(self, bus_name, iface):
        res = self._call(bus_name, OBJECT_PATH, "org.freedesktop.DBus.Properties",
                         "GetAll", self.GLib.Variant("(s)", (iface,)), "(a{sv})")
        return _unwrap(res[0])


class BusctlBackend(Backend):
    name = "busctl"

    def __init__(self):
        self.exe = shutil.which("busctl")
        if not self.exe:
            raise ImportError("busctl not found")

    def list_names(self):
        rc, out, err = _run([self.exe, "--user", "--json=short", "call",
                             DBUS_IFACE, DBUS_PATH, DBUS_IFACE, "ListNames"])
        if rc != 0:
            raise ReadError(err or "busctl failed")
        vals = _busctl_variants(out)
        names = vals[0] if vals else []
        if isinstance(names, list) and len(names) == 1 and isinstance(names[0], list):
            names = names[0]
        return _mpris_names(names if isinstance(names, list) else [])

    def get_all(self, bus_name, iface):
        rc, out, err = _run([self.exe, "--user", "--json=short", "call",
                             bus_name, OBJECT_PATH,
                             "org.freedesktop.DBus.Properties", "GetAll", "s",
                             iface])
        if rc != 0:
            if _not_running_error(err):
                raise NotRunning()
            raise ReadError(err or "busctl failed")
        vals = [_unwrap_busctl(v) for v in _busctl_variants(out)]
        d = vals[0] if vals else None
        if isinstance(d, list) and len(d) == 1:
            d = d[0]
        if not isinstance(d, dict):
            raise ReadError("unexpected busctl output")
        if len(d) == 1 and isinstance(d.get("data"), dict) and "type" in d:
            d = d["data"]
        return d


class GdbusBackend(Backend):
    name = "gdbus"

    def __init__(self):
        self.exe = shutil.which("gdbus")
        if not self.exe:
            raise ImportError("gdbus not found")

    def _call(self, dest, path, method, *args):
        rc, out, err = _run([self.exe, "call", "--session", "--dest", dest,
                             "--object-path", path, "--method", method] +
                            list(args))
        if rc != 0:
            if _not_running_error(err):
                raise NotRunning()
            raise ReadError(err or "gdbus failed")
        v = parse_gdbus(out.strip())
        if isinstance(v, list) and len(v) == 1:
            v = v[0]
        return v

    def list_names(self):
        v = self._call(DBUS_IFACE, DBUS_PATH, DBUS_IFACE + ".ListNames")
        return _mpris_names(v if isinstance(v, list) else [])

    def get_all(self, bus_name, iface):
        v = self._call(bus_name, OBJECT_PATH,
                       "org.freedesktop.DBus.Properties.GetAll", iface)
        return v if isinstance(v, dict) else {}


BACKENDS = (DBusPythonBackend, GioBackend, BusctlBackend, GdbusBackend)
_backend = None


def get_backend():
    """Return the first usable backend (remembered after the first call)."""
    global _backend
    if _backend is not None:
        return _backend
    for cls in BACKENDS:
        try:
            _backend = cls()
            return _backend
        except ImportError:
            continue
        except Exception:
            continue
    raise ReadError("no D-Bus client available (dbus-python, PyGObject, "
                    "busctl or gdbus)")


def list_players():
    return get_backend().list_names()


# ---------------------------------------------------------------- players

BROWSERS = ("firefox", "chromium", "chrome", "brave", "vivaldi", "edge", "msedge",
            "microsoft-edge", "opera", "zen", "librewolf", "epiphany",
            "plasma-browser-integration", "plasma_browser_integration",
            "falkon", "thorium", "waterfox")

PRETTY = {
    "vlc": "VLC", "spotify": "Spotify", "mpv": "mpv", "deadbeef": "DeaDBeeF",
    "audacious": "Audacious", "rhythmbox": "Rhythmbox",
    "strawberry": "Strawberry", "clementine": "Clementine", "elisa": "Elisa",
    "cmus": "cmus", "amarok": "Amarok", "lollypop": "Lollypop",
    "amberol": "Amberol", "cider": "Cider", "moc": "MOC", "mpd": "MPD",
    "mpdris2": "MPD", "gmusicbrowser": "gmusicbrowser",
    "quodlibet": "Quod Libet", "pragha": "Pragha", "sayonara": "Sayonara",
    "qmmp": "QMMP", "cantata": "Cantata", "shortwave": "Shortwave",
    "tidal-hifi": "TIDAL Hi-Fi", "tidal_hifi": "TIDAL Hi-Fi",
    "feishin": "Feishin", "supersonic": "Supersonic",
    "musikcube": "musikcube", "harmonoid": "Harmonoid", "ncspot": "ncspot",
    "spotifyd": "spotifyd", "audacity": "Audacity", "firefox": "Firefox",
    "chromium": "Chromium", "chrome": "Chrome", "brave": "Brave",
    "vivaldi": "Vivaldi", "kdeconnect": "KDE Connect", "plasma-browser-integration":
    "Browser", "tauon": "Tauon", "celluloid": "Celluloid", "smplayer": "SMPlayer",
}

_INSTANCE_RE = re.compile(r"^instance[_\-]?\d+([_\-]\d+)*$", re.I)


def bus_suffix(bus_name):
    return bus_name[len(MPRIS_PREFIX):] if bus_name.startswith(MPRIS_PREFIX) else bus_name


def base_name(bus_name):
    """Bus suffix without .instanceNNNN parts, lower case."""
    parts = [p for p in bus_suffix(bus_name).split(".")
             if p and not _INSTANCE_RE.match(p)]
    return ".".join(parts).lower() or bus_suffix(bus_name).lower()


def is_winamp(bus_name):
    b = base_name(bus_name)
    if b.startswith("win."):
        b = b[4:]
    return b == "winamp" or b.startswith("winamp.") or b.startswith("winamp-")


def is_browser(bus_name):
    b = base_name(bus_name)
    if b.startswith("win."):
        b = b[4:]
    return any(b == x or b.startswith(x + ".") or b.startswith(x + "-")
               for x in BROWSERS)


def player_label(bus_name, identity=None):
    if is_winamp(bus_name):
        if str(bus_name).startswith("win."):
            return "Winamp"
        return "Winamp-Linux"
    ident = clean_text(identity) if isinstance(identity, str) else ""
    base = base_name(bus_name)
    if base.startswith("win."):
        base = base[4:]
    if ident and ident.lower() not in ("mozilla firefox",):
        return ident
    if base in PRETTY:
        return PRETTY[base]
    if ident:
        return ident
    return base[:1].upper() + base[1:] if base else bus_suffix(bus_name)


# ---------------------------------------------------------------- Windows GSMTC

_WIN_APP_PATTERNS = (
    ("winamp", "win.winamp", "Winamp"),
    ("spotify", "win.spotify", "Spotify"),
    ("vlc", "win.vlc", "VLC"),
    ("musicbee", "win.musicbee", "MusicBee"),
    ("foobar2000", "win.foobar2000", "foobar2000"),
    ("applemusic", "win.apple-music", "Apple Music"),
    ("apple.music", "win.apple-music", "Apple Music"),
    ("zunemusic", "win.windows-media-player", "Windows Media Player"),
    ("mediaplayer", "win.windows-media-player", "Windows Media Player"),
    ("firefox", "win.firefox", "Firefox"),
    ("msedge", "win.msedge", "Edge"),
    ("edge", "win.edge", "Edge"),
    ("chrome", "win.chrome", "Chrome"),
    ("brave", "win.brave", "Brave"),
    ("vivaldi", "win.vivaldi", "Vivaldi"),
    ("opera", "win.opera", "Opera"),
    ("tidal", "win.tidal", "TIDAL"),
    ("mpv", "win.mpv", "mpv"),
    ("aimp", "win.aimp", "AIMP"),
    ("itunes", "win.itunes", "iTunes"),
    ("cider", "win.cider", "Cider"),
    ("youtube music", "win.youtube-music", "YouTube Music"),
)

_WINDOWS_GSMTC_PS = (
    "$ErrorActionPreference='SilentlyContinue';"
    "Add-Type -AssemblyName System.Runtime.WindowsRuntime;"
    "$null=[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime];"
    "$asTask=([System.WindowsRuntimeSystemExtensions].GetMethods()|Where-Object{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0];"
    "function Aw($t,$r){$n=$asTask.MakeGenericMethod($r).Invoke($null,@($t));$n.Wait(1500)|Out-Null;$n.Result};"
    "$m=Aw ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]);"
    "$out=@();"
    "if($m){foreach($s in $m.GetSessions()){"
    "$pb=$s.GetPlaybackInfo();"
    "$md=Aw ($s.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties]);"
    "$tl=$s.GetTimelineProperties();"
    "$pos=$null;$len=$null;"
    "if($tl){$lt=$tl.EndTime.Ticks-$tl.StartTime.Ticks;if($lt -gt 0){$len=[int64]($lt/10)};"
    "$pt=$tl.Position.Ticks-$tl.StartTime.Ticks;if($pt -ge 0){$pos=[int64]($pt/10)}};"
    "$out+=[ordered]@{app_id=[string]$s.SourceAppUserModelId;status=[string]$pb.PlaybackStatus;"
    "title=if($md -and $md.Title){[string]$md.Title}else{''};"
    "artist=if($md -and $md.Artist){[string]$md.Artist}else{''};"
    "album=if($md -and $md.AlbumTitle){[string]$md.AlbumTitle}else{''};"
    "position_us=$pos;length_us=$len}}};"
    "ConvertTo-Json -InputObject @($out) -Compress"
)


def windows_app_info(app_id):
    raw = clean_text(app_id)
    low = raw.lower()
    for pat, bname, label in _WIN_APP_PATTERNS:
        if pat in low:
            return bname, label
    seg = re.split(r"[\\/!]", raw)[-1] if raw else ""
    if seg.lower().endswith(".exe"):
        seg = seg[:-4]
    seg = clean_text(seg) or "Windows Media"
    slug = re.sub(r"[^a-z0-9._-]+", "-", seg.lower()).strip("-") or "player"
    return "win." + slug, seg


def parse_gsmtc_json(raw_json):
    text = (raw_json or "").strip()
    if not text:
        return []
    try:
        data = json.loads(text)
    except ValueError as e:
        raise ReadError("invalid GSMTC JSON: %s" % e)
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        return []
    players = []
    for item in data:
        if not isinstance(item, dict):
            continue
        app_id = item.get("app_id") or item.get("AppId") or ""
        bname, label = windows_app_info(app_id)
        status = str(item.get("status") or "").strip()
        if status.lower() == "closed":
            status = "Stopped"
        meta = {}
        title = item.get("title")
        if title:
            meta["xesam:title"] = str(title)
        artist = item.get("artist")
        if artist:
            meta["xesam:artist"] = [str(artist)] if isinstance(artist, str) else artist
        album = item.get("album")
        if album:
            meta["xesam:album"] = str(album)
        length_us = _as_int(item.get("length_us"))
        if length_us is not None and length_us > 0:
            meta["mpris:length"] = length_us
        props = {"PlaybackStatus": status, "Metadata": meta}
        pos_us = _as_int(item.get("position_us"))
        if pos_us is not None and pos_us >= 0:
            props["Position"] = pos_us
        players.append(Player(bname, props, identity=label))
    return players


def query_windows_players():
    exe = shutil.which("powershell.exe") or shutil.which("powershell") or "powershell.exe"
    kwargs = {}
    no_win = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if no_win:
        kwargs["creationflags"] = no_win
    try:
        p = subprocess.run(
            [exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-Command", _WINDOWS_GSMTC_PS],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=TIMEOUT_SEC + 1,
            **kwargs,
        )
    except subprocess.TimeoutExpired:
        raise ReadError("powershell.exe timed out")
    except OSError as e:
        raise ReadError(str(e))
    out = p.stdout.decode("utf-8", "replace")
    err = p.stderr.decode("utf-8", "replace").strip()
    if p.returncode != 0 and not out.strip():
        raise ReadError(err or "powershell.exe failed")
    return parse_gsmtc_json(out)


class Player:
    def __init__(self, bus_name, props, identity=None):
        self.bus_name = bus_name
        self.props = props if isinstance(props, dict) else {}
        self.identity = identity
        self.status = str(self.props.get("PlaybackStatus") or "").strip()
        self.label = player_label(bus_name, identity)

    @property
    def rank_status(self):
        return {"Playing": 0, "Paused": 1, "Stopped": 2}.get(self.status, 3)

    @property
    def rank_kind(self):
        if is_winamp(self.bus_name):
            return 0
        return 2 if is_browser(self.bus_name) else 1


def query_players():
    """Return Player objects for every detected player (MPRIS2 on Linux, GSMTC on Windows)."""
    if sys.platform == "win32" and _backend is None:
        return query_windows_players()
    backend = get_backend()
    players = []
    for name in backend.list_names():
        try:
            props = backend.get_all(name, PLAYER_IFACE)
        except Exception:
            continue  # vanished or broken player
        identity = None
        try:
            root = backend.get_all(name, ROOT_IFACE)
            if isinstance(root, dict):
                identity = root.get("Identity")
        except Exception:
            identity = None
        players.append(Player(name, props, identity))
    return players


def pick_player(players):
    """Best candidate: Playing > Paused > Stopped, then Winamp > audio > browser."""
    if not players:
        return None
    active = [p for p in players if p.status in ("Playing", "Paused")]
    pool = active or players
    return sorted(pool, key=lambda p: (p.rank_status, p.rank_kind,
                                       base_name(p.bus_name), p.bus_name))[0]


def match_players(players, query):
    q = query.strip().lower()
    if not q:
        return []
    hits = []
    for p in players:
        hay = [bus_suffix(p.bus_name).lower(), base_name(p.bus_name),
               (p.identity or "").lower() if isinstance(p.identity, str) else "",
               p.label.lower()]
        if any(q in h for h in hay if h):
            hits.append(p)
    return hits


# ---------------------------------------------------------------- formatting

_DASHES = "\u2012\u2013\u2014\u2015\u2e3a\u2e3b\u2212"


def clean_text(value):
    """Make metadata safe for one IRC line: no CR/LF/NUL/controls, no em or
    double dashes, whitespace collapsed."""
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        value = ", ".join(clean_text(v) for v in value if clean_text(v))
    s = str(value)
    out = []
    for ch in s:
        if ch in _DASHES:
            out.append("-")
        elif ch in "\r\n\t\v\f\x85\u2028\u2029":
            out.append(" ")
        elif unicodedata.category(ch) in ("Cc", "Cf", "Cs"):
            continue  # NUL, CTCP \x01, colour codes, bidi overrides, ...
        else:
            out.append(ch)
    s = "".join(out)
    s = re.sub(r"-{2,}", "-", s)
    return re.sub(r"\s+", " ", s).strip()


def title_from_url(url):
    if not url:
        return ""
    try:
        path = urlsplit(str(url)).path or str(url)
    except ValueError:
        path = str(url)
    name = os.path.basename(unquote(path).rstrip("/"))
    stem, ext = os.path.splitext(name)
    if ext and len(ext) <= 6 and stem:
        name = stem
    return name


def format_time(us):
    try:
        secs = int(us) // 1000000
    except (TypeError, ValueError):
        return None
    if secs < 0:
        return None
    h, rem = divmod(secs, 3600)
    m, s = divmod(rem, 60)
    if h:
        return "%d:%02d:%02d" % (h, m, s)
    return "%02d:%02d" % (m, s)


def _as_int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


BAR_WIDTH = 10
BAR_FULL = "\u2588"
BAR_EMPTY = "\u2591"
NOTE = "\u266b"

# mIRC colors chosen to stay readable on dark and light backgrounds.
C_ORANGE = "\x0307"
C_GREEN = "\x0303"
C_TEAL = "\x0310"
C_GREY = "\x0314"
BOLD = "\x02"
RESET = "\x0f"


def progress_bar(pos, length, width=BAR_WIDTH):
    """Bar of width blocks for pos/length, clamped to 0..100%."""
    try:
        pos = int(pos)
        length = int(length)
    except (TypeError, ValueError):
        return BAR_EMPTY * width
    if length <= 0:
        return BAR_EMPTY * width
    frac = min(1.0, max(0.0, pos / float(length)))
    filled = int(frac * width + 0.5)
    filled = min(width, max(0, filled))
    return BAR_FULL * filled + BAR_EMPTY * (width - filled)


def build_line(props, color=True, label="Winamp-Linux"):
    """Return (line, problem). line is the IRC text, problem a local message.

    Metadata is sanitized before any mIRC formatting codes are added.
    """
    label = clean_text(label) or "Player"
    status = str(props.get("PlaybackStatus") or "").strip()
    meta = props.get("Metadata") or {}
    if not isinstance(meta, dict):
        meta = {}
    if status == "Stopped" or (not status and not meta):
        return None, label + " is stopped."
    if not meta:
        return None, label + " has nothing loaded."

    title = clean_text(meta.get("xesam:title"))
    if not title:
        title = clean_text(title_from_url(meta.get("xesam:url")))
    if not title:
        return None, label + " has nothing loaded."
    artist = meta.get("xesam:artist")
    if isinstance(artist, str):
        artist = [artist]
    artist = clean_text(artist or [])

    if color:
        line = (C_ORANGE + NOTE + RESET + " " + BOLD + C_ORANGE + "[" + label + "]" +
                RESET + " ")
        line += (BOLD + artist + RESET + " - " + title) if artist else title
    else:
        line = NOTE + " [" + label + "] "
        line += (artist + " - " + title) if artist else title

    length = _as_int(meta.get("mpris:length"))
    pos = _as_int(props.get("Position"))
    pos_txt = format_time(pos) if pos is not None else None
    if length is not None and length > 0:
        len_txt = format_time(length)
        if pos_txt:
            bar = progress_bar(pos, length)
            if color:
                filled = bar.count(BAR_FULL)
                line += (" " + C_GREY + "[" + C_GREEN + bar[:filled] +
                         C_GREY + bar[filled:] + " " + C_TEAL + pos_txt +
                         "/" + len_txt + C_GREY + "]" + RESET)
            else:
                line += " [%s %s/%s]" % (bar, pos_txt, len_txt)
        else:
            line += ((" " + C_GREY + "[" + C_TEAL + len_txt + C_GREY + "]" +
                      RESET) if color else " [%s]" % len_txt)
    elif pos_txt:
        line += ((" " + C_GREY + "[" + C_TEAL + pos_txt + C_GREY + "]" +
                  RESET) if color else " [%s]" % pos_txt)

    if status == "Paused":
        line += (" " + C_ORANGE + "(paused)" + RESET) if color else " (paused)"
    return line, None


def _track_summary(player):
    line, problem = build_line(player.props, color=False, label=player.label)
    if problem:
        return problem
    return line


def now_playing(color=True, target=None):
    """Return (line, problem). target is a player name, or None for auto."""
    try:
        players = query_players()
    except ReadError as e:
        return None, "Could not read media player status: " + clean_text(str(e))
    if target:
        if not players:
            return None, clean_text(target) + " is not running."
        hits = match_players(players, target)
        if not hits:
            return None, clean_text(target) + " is not running."
        chosen = pick_player(hits)
    else:
        if not players:
            return None, "No supported media player is running."
        chosen = pick_player(players)
    return build_line(chosen.props, color=color, label=chosen.label)


def list_lines():
    try:
        players = query_players()
    except ReadError as e:
        return ["Could not read media player status: " + clean_text(str(e))]
    if not players:
        return ["No supported media player is running."]
    out = ["Media players (%d):" % len(players)]
    for p in sorted(players, key=lambda p: (p.rank_status, p.rank_kind,
                                            base_name(p.bus_name))):
        status = clean_text(p.status) or "Unknown"
        summary = _track_summary(p)
        head = NOTE + " [" + clean_text(p.label) + "] "
        if summary.startswith(head):
            summary = summary[len(head):]
        out.append("  %s [%s]: %s" % (clean_text(p.label), status, summary))
    return out


# ---------------------------------------------------------------- commands

def _say_local(text):
    if hexchat is not None:
        hexchat.prnt(text)


KEYWORDS = ("preview", "status", "plain", "list", "players", "help")


def _handle(word, force_target=None):
    raw = [w for w in word[1:]]
    args = [w.lower() for w in raw]
    if "help" in args:
        for l in HELP:
            _say_local(l)
        return hexchat.EAT_ALL
    rest = [w for w in raw if w.lower() not in KEYWORDS]
    if "list" in args or "players" in args:
        for l in list_lines():
            _say_local(l)
        return hexchat.EAT_ALL
    target = force_target or (" ".join(rest) if rest else None)
    plain = "plain" in args
    preview = "preview" in args or "status" in args
    line, problem = now_playing(color=not plain, target=target)
    if problem:
        _say_local(problem)
    elif preview:
        _say_local("[preview] " + line)
    else:
        hexchat.command("SAY " + line)
    return hexchat.EAT_ALL


def np_cb(word, word_eol, userdata=None):
    return _handle(word)


def winamp_cb(word, word_eol, userdata=None):
    return _handle(word, force_target="winamp")


if hexchat is not None:
    _pri = getattr(hexchat, "PRI_HIGHEST", 127)
    hexchat.hook_command("NP", np_cb, priority=_pri,
                         help="Usage: /np [player] [plain] [preview|status] [list] [help]")
    hexchat.hook_command("WINAMP", winamp_cb, priority=_pri,
                         help="Usage: /winamp [plain] [preview|status] [help]")
    hexchat.prnt("now_playing loaded: /np shares what your media player is playing")
