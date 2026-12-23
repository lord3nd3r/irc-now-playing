#!/usr/bin/env python3
"""Linux MPRIS2 desktop bridge for thelounge-plugin-mpris-np.

Polls local MPRIS2 media players over D-Bus and pushes snapshots over HTTPS
with a Bearer token to The Lounge's /_np/update endpoint.

Zero pip dependencies (Python 3 stdlib only). Reuses now_playing.py when
available next to this script or in the parent directory.
"""

import json
import os
import signal
import socket
import sys
import time
import urllib.error
import urllib.request

# Allow importing now_playing.py from parent dir or same dir
_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (_HERE, os.path.dirname(_HERE)):
    if _p not in sys.path and os.path.isfile(os.path.join(_p, "now_playing.py")):
        sys.path.insert(0, _p)

import now_playing as np_mod  # noqa: E402

DEFAULT_CONFIG_PATH = os.path.expanduser("~/.config/mpris-np/config.json")
_STOP = False


def _handle_signal(signum, frame):
    global _STOP
    _STOP = True


def load_config(path):
    with open(path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    url = str(cfg.get("url") or "").strip()
    token = str(cfg.get("token") or "").strip()
    if not url or not token:
        raise ValueError("config must specify non-empty 'url' and 'token'")
    device = str(cfg.get("device") or socket.gethostname() or "linux").strip()
    poll_interval = max(1.0, float(cfg.get("poll_interval", 3)))
    heartbeat_interval = max(poll_interval, float(cfg.get("heartbeat_interval", 15)))
    idle_heartbeat = max(heartbeat_interval, float(cfg.get("idle_heartbeat_interval", 30)))
    timeout = max(2.0, float(cfg.get("timeout", 8)))
    return {
        "url": url,
        "token": token,
        "device": device,
        "poll_interval": poll_interval,
        "heartbeat_interval": heartbeat_interval,
        "idle_heartbeat": idle_heartbeat,
        "timeout": timeout,
    }


def collect_players():
    """Return serializable list of current MPRIS2 players."""
    players = np_mod.query_players()
    out = []
    for p in players:
        props = p.props if isinstance(p.props, dict) else {}
        meta = props.get("Metadata") if isinstance(props.get("Metadata"), dict) else {}
        artist = meta.get("xesam:artist")
        if isinstance(artist, str):
            artist = [artist]
        elif not isinstance(artist, list):
            artist = []
        artist_str = np_mod.clean_text(artist)
        title = np_mod.clean_text(meta.get("xesam:title"))
        album = np_mod.clean_text(meta.get("xesam:album"))
        url = np_mod.clean_text(meta.get("xesam:url"))
        length_us = np_mod._as_int(meta.get("mpris:length"))
        pos_us = np_mod._as_int(props.get("Position"))
        out.append({
            "bus_name": p.bus_name,
            "identity": p.identity if isinstance(p.identity, str) else "",
            "label": p.label,
            "status": p.status,
            "artist": artist_str,
            "title": title,
            "album": album,
            "url": url,
            "position_us": pos_us,
            "length_us": length_us,
        })
    return out


def _snapshot_signature(players):
    """Comparable tuple ignoring normal playback position drift."""
    sig = []
    for p in sorted(players, key=lambda x: x["bus_name"]):
        sig.append((
            p["bus_name"],
            p["label"],
            p["status"],
            p["artist"],
            p["title"],
            p["album"],
            p["url"],
            p["length_us"],
        ))
    return tuple(sig)


def _seek_detected(prev_players, curr_players, elapsed_sec, threshold_sec=3.5):
    """True if any playing track jumped by more than threshold_sec."""
    prev_map = {p["bus_name"]: p for p in prev_players}
    for p in curr_players:
        old = prev_map.get(p["bus_name"])
        if not old:
            continue
        if p["status"] != "Playing" or old["status"] != "Playing":
            continue
        p_pos = p.get("position_us")
        o_pos = old.get("position_us")
        if p_pos is None or o_pos is None:
            continue
        expected = o_pos + elapsed_sec * 1_000_000
        if abs(p_pos - expected) > threshold_sec * 1_000_000:
            return True
    return False


def push_snapshot(cfg, players):
    payload = {
        "device": cfg["device"],
        "updated_at": time.time(),
        "players": players,
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        cfg["url"],
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + cfg["token"],
            "User-Agent": "mpris-np-bridge/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=cfg["timeout"]) as resp:
        resp.read()
        return resp.status


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    cfg_path = argv[0] if argv else os.environ.get("MPRIS_NP_BRIDGE_CONFIG", DEFAULT_CONFIG_PATH)

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    try:
        cfg = load_config(cfg_path)
    except Exception as e:
        sys.stderr.write("mpris-np-bridge: failed to load config (%s): %s\n" % (cfg_path, e))
        return 1

    sys.stdout.write("mpris-np-bridge: started for device '%s' -> %s\n" % (cfg["device"], cfg["url"]))
    sys.stdout.flush()

    last_sig = None
    last_players = []
    last_push_time = 0.0
    last_poll_time = time.monotonic()
    backoff = 0.0
    next_retry = 0.0

    while not _STOP:
        now_mono = time.monotonic()
        elapsed = max(0.0, now_mono - last_poll_time)
        last_poll_time = now_mono

        try:
            players = collect_players()
        except Exception as e:
            sys.stderr.write("mpris-np-bridge: D-Bus read error: %s\n" % e)
            sys.stderr.flush()
            players = []

        sig = _snapshot_signature(players)
        any_playing = any(p["status"] == "Playing" for p in players)
        hb_interval = cfg["heartbeat_interval"] if any_playing else cfg["idle_heartbeat"]

        changed = (sig != last_sig) or _seek_detected(last_players, players, elapsed)
        due_heartbeat = (now_mono - last_push_time) >= hb_interval

        if (changed or due_heartbeat) and now_mono >= next_retry:
            try:
                push_snapshot(cfg, players)
                last_sig = sig
                last_players = players
                last_push_time = now_mono
                if backoff > 0:
                    sys.stdout.write("mpris-np-bridge: reconnected\n")
                    sys.stdout.flush()
                backoff = 0.0
            except urllib.error.HTTPError as e:
                backoff = min(60.0, max(5.0, backoff * 2 if backoff else 5.0))
                next_retry = now_mono + backoff
                sys.stderr.write("mpris-np-bridge: HTTP %s pushing update (retry in %.0fs)\n" % (e.code, backoff))
                sys.stderr.flush()
            except Exception as e:
                backoff = min(60.0, max(5.0, backoff * 2 if backoff else 5.0))
                next_retry = now_mono + backoff
                sys.stderr.write("mpris-np-bridge: push failed: %s (retry in %.0fs)\n" % (type(e).__name__, backoff))
                sys.stderr.flush()

        # Sleep in short increments so SIGTERM exits promptly
        sleep_left = cfg["poll_interval"]
        while sleep_left > 0 and not _STOP:
            step = min(0.5, sleep_left)
            time.sleep(step)
            sleep_left -= step

    sys.stdout.write("mpris-np-bridge: stopped\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
