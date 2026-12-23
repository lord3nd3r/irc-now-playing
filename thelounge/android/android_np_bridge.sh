#!/data/data/com.termux/files/usr/bin/bash
# Termux media notification bridge for thelounge-plugin-mpris-np.
#
# Requirements:
#   1. Termux + Termux:API app installed (with Notification Access granted to Termux:API)
#   2. pkg install termux-api jq curl
#   3. Create ~/.config/mpris-np/config.json:
#      {
#        "url": "https://lounge.example.com/_np/update",
#        "token": "YOUR_SECRET_TOKEN",
#        "device": "android"
#      }
#
# Run:
#   bash android_np_bridge.sh

set -euo pipefail

CFG="${1:-$HOME/.config/mpris-np/config.json}"
if [[ ! -f "$CFG" ]]; then
  echo "Config not found: $CFG" >&2
  exit 1
fi

URL="$(jq -r '.url' "$CFG")"
TOKEN="$(jq -r '.token' "$CFG")"
DEVICE="$(jq -r '.device // "android"' "$CFG")"
POLL="$(jq -r '.poll_interval // 5' "$CFG")"

if [[ -z "$URL" || "$URL" == "null" || -z "$TOKEN" || "$TOKEN" == "null" ]]; then
  echo "Config must specify 'url' and 'token'." >&2
  exit 1
fi

echo "android-np-bridge: started for device '$DEVICE' -> $URL"

LAST_SIG=""
LAST_PUSH=0

while true; do
  NOW="$(date +%s)"
  # Pick the first media-style notification from common music players
  TRACK_JSON="$(termux-notification-list 2>/dev/null | jq -c '
    [ .[] | select(
        (.packageName | test("spotify|music|vlc|poweramp|foobar|soundcloud|tidal|bandcamp|pandora|audible|plex|jellyfin|symfonium|retro|musicolet|youtube"; "i"))
        and (.title != null and .title != "")
      )
    ][0] // empty
  ' || true)"

  if [[ -n "$TRACK_JSON" ]]; then
    PKG="$(printf '%s' "$TRACK_JSON" | jq -r '.packageName // ""')"
    TITLE="$(printf '%s' "$TRACK_JSON" | jq -r '.title // ""')"
    ARTIST="$(printf '%s' "$TRACK_JSON" | jq -r '.content // ""')"
    case "$PKG" in
      *spotify*) PLAYER="Spotify" ;;
      *youtube.music*|*ytmusic*) PLAYER="YouTube Music" ;;
      *vlc*) PLAYER="VLC" ;;
      *poweramp*) PLAYER="Poweramp" ;;
      *apple.android.music*) PLAYER="Apple Music" ;;
      *tidal*) PLAYER="TIDAL" ;;
      *soundcloud*) PLAYER="SoundCloud" ;;
      *foobar*) PLAYER="foobar2000" ;;
      *plex*) PLAYER="Plexamp" ;;
      *symfonium*) PLAYER="Symfonium" ;;
      *) PLAYER="${PKG##*.}" ;;
    esac
    PAYLOAD="$(jq -nc --arg dev "$DEVICE" --arg pl "$PLAYER" --arg a "$ARTIST" --arg t "$TITLE" '
      {device: $dev, player: $pl, artist: $a, title: $t, status: "Playing", stale_seconds: 180}
    ')"
    SIG="$PLAYER|$ARTIST|$TITLE"
  else
    PAYLOAD="$(jq -nc --arg dev "$DEVICE" '{device: $dev, players: []}')"
    SIG="EMPTY"
  fi

  if [[ "$SIG" != "$LAST_SIG" || $((NOW - LAST_PUSH)) -ge 20 ]]; then
    if curl -fsS -m 8 -X POST "$URL" \
      -H "Authorization: Bearer $TOKEN" \
      -H "Content-Type: application/json" \
      -d "$PAYLOAD" >/dev/null 2>&1; then
      LAST_SIG="$SIG"
      LAST_PUSH="$NOW"
    fi
  fi

  sleep "$POLL"
done
