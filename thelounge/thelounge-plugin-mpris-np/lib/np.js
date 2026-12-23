"use strict";

const path = require("path");

const MPRIS_PREFIX = "org.mpris.MediaPlayer2.";

const BAR_WIDTH = 10;
const BAR_FULL = "\u2588";
const BAR_EMPTY = "\u2591";
const NOTE = "\u266b";

// mIRC colors matching now_playing.py
const C_ORANGE = "\x0307";
const C_GREEN = "\x0303";
const C_TEAL = "\x0310";
const C_GREY = "\x0314";
const BOLD = "\x02";
const RESET = "\x0f";

const HELP = [
  "Now playing:",
  "  /np                  send the colored now playing line from the active player",
  "  /np <filter>         target a specific player or device, e.g. /np vlc, /np spotify, /np android",
  "  /np plain [filter]   send it without colors (for channels that block colors)",
  "  /np preview [plain] [filter]  show the line locally without sending (also /np status)",
  "  /np list             list detected players across devices with status and track (also /np players)",
  "  /np help             show this help",
  "  /winamp              same as /np winamp",
];

const BROWSERS = [
  "firefox",
  "chromium",
  "chrome",
  "brave",
  "vivaldi",
  "edge",
  "msedge",
  "microsoft-edge",
  "opera",
  "zen",
  "librewolf",
  "epiphany",
  "plasma-browser-integration",
  "plasma_browser_integration",
  "falkon",
  "thorium",
  "waterfox",
  "safari",
];

const PRETTY = {
  vlc: "VLC",
  spotify: "Spotify",
  mpv: "mpv",
  deadbeef: "DeaDBeeF",
  audacious: "Audacious",
  rhythmbox: "Rhythmbox",
  strawberry: "Strawberry",
  clementine: "Clementine",
  elisa: "Elisa",
  cmus: "cmus",
  amarok: "Amarok",
  lollypop: "Lollypop",
  amberol: "Amberol",
  cider: "Cider",
  moc: "MOC",
  mpd: "MPD",
  mpdris2: "MPD",
  gmusicbrowser: "gmusicbrowser",
  quodlibet: "Quod Libet",
  pragha: "Pragha",
  sayonara: "Sayonara",
  qmmp: "QMMP",
  cantata: "Cantata",
  shortwave: "Shortwave",
  "tidal-hifi": "TIDAL Hi-Fi",
  tidal_hifi: "TIDAL Hi-Fi",
  feishin: "Feishin",
  supersonic: "Supersonic",
  musikcube: "musikcube",
  harmonoid: "Harmonoid",
  ncspot: "ncspot",
  spotifyd: "spotifyd",
  audacity: "Audacity",
  firefox: "Firefox",
  chromium: "Chromium",
  chrome: "Chrome",
  brave: "Brave",
  vivaldi: "Vivaldi",
  edge: "Edge",
  msedge: "Edge",
  "microsoft-edge": "Edge",
  musicbee: "MusicBee",
  foobar2000: "foobar2000",
  "apple-music": "Apple Music",
  applemusic: "Apple Music",
  "youtube-music": "YouTube Music",
  ytmusic: "YouTube Music",
  "windows-media-player": "Windows Media Player",
  kdeconnect: "KDE Connect",
  "plasma-browser-integration": "Browser",
  tauon: "Tauon",
  celluloid: "Celluloid",
  smplayer: "SMPlayer",
};

const INSTANCE_RE = /^instance[_\-]?\d+([_\-]\d+)*$/i;
const DASHES_RE = /[\u2012\u2013\u2014\u2015\u2e3a\u2e3b\u2212]/g;
const LINEBREAK_RE = /[\r\n\t\v\f\x85\u2028\u2029]/g;
const CTRL_RE = /[\p{Cc}\p{Cf}\p{Cs}]/gu;

function cleanText(value) {
  if (value === null || value === undefined) return "";
  if (Array.isArray(value)) {
    return value
      .map((v) => cleanText(v))
      .filter(Boolean)
      .join(", ");
  }
  let s = String(value);
  s = s.replace(DASHES_RE, "-");
  s = s.replace(LINEBREAK_RE, " ");
  s = s.replace(CTRL_RE, "");
  s = s.replace(/-{2,}/g, "-");
  return s.replace(/\s+/g, " ").trim();
}

function titleFromUrl(rawUrl) {
  if (!rawUrl) return "";
  let p = String(rawUrl);
  try {
    const parsed = new URL(p);
    if (parsed.pathname) p = parsed.pathname;
  } catch (_) {
    // keep raw string
  }
  try {
    p = decodeURIComponent(p);
  } catch (_) {
    // ignore malformed escapes
  }
  p = p.replace(/\/+$/, "");
  const name = path.posix.basename(p.replace(/\\/g, "/"));
  const dot = name.lastIndexOf(".");
  if (dot > 0 && name.length - dot <= 6) {
    return name.slice(0, dot);
  }
  return name;
}

function asInt(v) {
  if (v === null || v === undefined || v === "" || typeof v === "boolean") {
    return null;
  }
  const n = Number(v);
  if (!Number.isFinite(n)) return null;
  return Math.trunc(n);
}

function formatTime(us) {
  const n = asInt(us);
  if (n === null || n < 0) return null;
  const secs = Math.floor(n / 1_000_000);
  if (secs < 0) return null;
  const h = Math.floor(secs / 3600);
  const rem = secs % 3600;
  const m = Math.floor(rem / 60);
  const s = rem % 60;
  const mm = String(m).padStart(2, "0");
  const ss = String(s).padStart(2, "0");
  if (h > 0) return `${h}:${mm}:${ss}`;
  return `${mm}:${ss}`;
}

function progressBar(pos, length, width = BAR_WIDTH) {
  const p = asInt(pos);
  const l = asInt(length);
  if (p === null || l === null || l <= 0) {
    return BAR_EMPTY.repeat(width);
  }
  const frac = Math.min(1, Math.max(0, p / l));
  let filled = Math.floor(frac * width + 0.5);
  filled = Math.min(width, Math.max(0, filled));
  return BAR_FULL.repeat(filled) + BAR_EMPTY.repeat(width - filled);
}

function busSuffix(busName) {
  const s = String(busName || "");
  return s.startsWith(MPRIS_PREFIX) ? s.slice(MPRIS_PREFIX.length) : s;
}

function baseName(busName) {
  const suf = busSuffix(busName);
  const parts = suf
    .split(".")
    .filter((p) => p && !INSTANCE_RE.test(p));
  return (parts.join(".") || suf).toLowerCase();
}

function isWinamp(busName, label) {
  const b = baseName(busName);
  if (b === "winamp" || b.startsWith("winamp.") || b.startsWith("winamp-")) {
    return true;
  }
  const l = cleanText(label).toLowerCase();
  return l === "winamp" || l === "winamp-linux" || l.startsWith("winamp ");
}

function isBrowser(busName, label) {
  const b = baseName(busName);
  if (
    BROWSERS.some(
      (x) => b === x || b.startsWith(x + ".") || b.startsWith(x + "-")
    )
  ) {
    return true;
  }
  const l = cleanText(label).toLowerCase();
  return BROWSERS.some(
    (x) => l === x || l.startsWith(x + " ") || l.includes("mozilla firefox") || l.includes("google chrome") || l.includes("microsoft edge")
  );
}

function playerLabel(busName, identity, explicitLabel) {
  if (isWinamp(busName, explicitLabel || identity)) {
    const cleanExp = cleanText(explicitLabel);
    if (cleanExp && cleanExp.toLowerCase() === "winamp") return "Winamp";
    return "Winamp-Linux";
  }
  const exp = cleanText(explicitLabel);
  if (exp) return exp;
  const ident = typeof identity === "string" ? cleanText(identity) : "";
  const base = baseName(busName);
  if (ident && ident.toLowerCase() !== "mozilla firefox") {
    return ident;
  }
  if (PRETTY[base]) return PRETTY[base];
  if (ident) return ident;
  if (base) return base.charAt(0).toUpperCase() + base.slice(1);
  return busSuffix(busName) || "Player";
}

function rankStatus(status) {
  switch (status) {
    case "Playing":
      return 0;
    case "Paused":
      return 1;
    case "Stopped":
      return 2;
    default:
      return 3;
  }
}

function rankKind(player) {
  if (isWinamp(player.bus_name, player.label)) return 0;
  return isBrowser(player.bus_name, player.label) ? 2 : 1;
}

function normalizeStatus(raw, hasTrack) {
  const s = cleanText(raw).toLowerCase();
  if (!s) return hasTrack ? "Playing" : "Stopped";
  if (s === "playing" || s === "play") return "Playing";
  if (s === "paused" || s === "pause") return "Paused";
  if (s === "stopped" || s === "stop") return "Stopped";
  return cleanText(raw);
}

function readDurationUs(obj, prefix) {
  if (obj[prefix + "_us"] !== undefined && obj[prefix + "_us"] !== null) {
    return asInt(obj[prefix + "_us"]);
  }
  if (obj[prefix + "_ms"] !== undefined && obj[prefix + "_ms"] !== null) {
    const ms = Number(obj[prefix + "_ms"]);
    return Number.isFinite(ms) ? Math.trunc(ms * 1000) : null;
  }
  if (obj[prefix + "_s"] !== undefined && obj[prefix + "_s"] !== null) {
    const sec = Number(obj[prefix + "_s"]);
    return Number.isFinite(sec) ? Math.trunc(sec * 1_000_000) : null;
  }
  return null;
}

function normalizePlayerEntry(entry, device, updatedAt) {
  if (!entry || typeof entry !== "object") return null;
  const props = entry.props && typeof entry.props === "object" ? entry.props : null;
  const meta = props && props.Metadata && typeof props.Metadata === "object" ? props.Metadata : {};

  const busName = cleanText(entry.bus_name || entry.busName || entry.player || entry.app || entry.label || "player");
  const identity = entry.identity !== undefined ? cleanText(entry.identity) : cleanText(entry.player || entry.app || "");
  const label = playerLabel(busName, identity, entry.label || entry.player || entry.app);

  const title = cleanText(entry.title !== undefined ? entry.title : meta["xesam:title"]);
  const rawArtist = entry.artist !== undefined ? entry.artist : meta["xesam:artist"];
  const artist = cleanText(Array.isArray(rawArtist) ? rawArtist : rawArtist ? [rawArtist] : []);
  const album = cleanText(entry.album !== undefined ? entry.album : meta["xesam:album"]);
  const url = cleanText(entry.url !== undefined ? entry.url : meta["xesam:url"]);

  const hasTrack = Boolean(title || url);
  const rawStatus = entry.status !== undefined ? entry.status : props ? props.PlaybackStatus : "";
  const status = normalizeStatus(rawStatus, hasTrack);

  let positionUs = readDurationUs(entry, "position");
  if (positionUs === null && props && props.Position !== undefined) {
    positionUs = asInt(props.Position);
  }
  let lengthUs = readDurationUs(entry, "length");
  if (lengthUs === null && meta["mpris:length"] !== undefined) {
    lengthUs = asInt(meta["mpris:length"]);
  }

  return {
    device,
    bus_name: busName,
    identity,
    label,
    status,
    title,
    artist,
    album,
    url,
    position_us: positionUs,
    length_us: lengthUs,
    updated_at: updatedAt,
  };
}

function interpolatePositionUs(player, nowSec) {
  if (player.position_us === null || player.position_us === undefined) {
    return null;
  }
  let pos = player.position_us;
  if (player.status === "Playing" && typeof player.updated_at === "number") {
    const elapsedSec = Math.max(0, nowSec - player.updated_at);
    pos = Math.trunc(pos + elapsedSec * 1_000_000);
  }
  if (player.length_us !== null && player.length_us !== undefined && player.length_us > 0) {
    pos = Math.min(pos, player.length_us);
  }
  return Math.max(0, pos);
}

function buildLine(player, options = {}) {
  const color = options.color !== false;
  const nowSec = typeof options.nowSec === "number" ? options.nowSec : Date.now() / 1000;
  const label = cleanText(player.label) || "Player";
  const status = cleanText(player.status);

  const title = cleanText(player.title) || cleanText(titleFromUrl(player.url));
  if (status === "Stopped" || (!status && !title)) {
    return { line: null, problem: `${label} is stopped.` };
  }
  if (!title) {
    return { line: null, problem: `${label} has nothing loaded.` };
  }
  const artist = cleanText(player.artist);

  let line;
  if (color) {
    line = `${C_ORANGE}${NOTE}${RESET} ${BOLD}${C_ORANGE}[${label}]${RESET} `;
    line += artist ? `${BOLD}${artist}${RESET} - ${title}` : title;
  } else {
    line = `${NOTE} [${label}] `;
    line += artist ? `${artist} - ${title}` : title;
  }

  const length = asInt(player.length_us);
  const pos = interpolatePositionUs(player, nowSec);
  const posTxt = pos !== null ? formatTime(pos) : null;

  if (length !== null && length > 0) {
    const lenTxt = formatTime(length);
    if (posTxt) {
      const bar = progressBar(pos, length);
      if (color) {
        let filled = 0;
        for (const ch of bar) if (ch === BAR_FULL) filled++;
        line +=
          ` ${C_GREY}[${C_GREEN}${bar.slice(0, filled)}${C_GREY}${bar.slice(filled)} ` +
          `${C_TEAL}${posTxt}/${lenTxt}${C_GREY}]${RESET}`;
      } else {
        line += ` [${bar} ${posTxt}/${lenTxt}]`;
      }
    } else if (lenTxt) {
      line += color
        ? ` ${C_GREY}[${C_TEAL}${lenTxt}${C_GREY}]${RESET}`
        : ` [${lenTxt}]`;
    }
  } else if (posTxt) {
    line += color
      ? ` ${C_GREY}[${C_TEAL}${posTxt}${C_GREY}]${RESET}`
      : ` [${posTxt}]`;
  }

  if (status === "Paused") {
    line += color ? ` ${C_ORANGE}(paused)${RESET}` : " (paused)";
  }
  return { line, problem: null };
}

function comparePlayers(a, b) {
  const rs = rankStatus(a.status) - rankStatus(b.status);
  if (rs !== 0) return rs;
  const rk = rankKind(a) - rankKind(b);
  if (rk !== 0) return rk;
  const ut = (b.updated_at || 0) - (a.updated_at || 0);
  if (ut !== 0) return ut;
  const ba = baseName(a.bus_name);
  const bb = baseName(b.bus_name);
  if (ba !== bb) return ba < bb ? -1 : 1;
  if (a.bus_name !== b.bus_name) return a.bus_name < b.bus_name ? -1 : 1;
  return a.device < b.device ? -1 : a.device > b.device ? 1 : 0;
}

function pickPlayer(players) {
  if (!players || players.length === 0) return null;
  const active = players.filter((p) => p.status === "Playing" || p.status === "Paused");
  const pool = active.length > 0 ? active : players;
  return [...pool].sort(comparePlayers)[0];
}

function matchPlayers(players, query) {
  const q = cleanText(query).toLowerCase();
  if (!q) return [];
  return players.filter((p) => {
    const hay = [
      busSuffix(p.bus_name).toLowerCase(),
      baseName(p.bus_name),
      (p.identity || "").toLowerCase(),
      (p.label || "").toLowerCase(),
      (p.device || "").toLowerCase(),
    ];
    return hay.some((h) => h && h.includes(q));
  });
}

class SnapshotStore {
  constructor(defaultStaleSeconds = 120) {
    this.defaultStaleSeconds = defaultStaleSeconds;
    this.devices = new Map();
  }

  ingest(payload, nowSec = Date.now() / 1000) {
    if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
      throw new Error("Payload must be a JSON object");
    }
    const rawDevice = cleanText(payload.device || payload.source || "default") || "default";
    const device = rawDevice.slice(0, 64);
    const updatedAt =
      typeof payload.updated_at === "number" && Number.isFinite(payload.updated_at)
        ? payload.updated_at
        : nowSec;

    let players = [];
    if (Array.isArray(payload.players)) {
      players = payload.players
        .slice(0, 32)
        .map((p) => normalizePlayerEntry(p, device, updatedAt))
        .filter(Boolean);
    } else if (
      payload.title !== undefined ||
      payload.artist !== undefined ||
      payload.player !== undefined ||
      payload.app !== undefined ||
      payload.status !== undefined
    ) {
      const single = normalizePlayerEntry(payload, device, updatedAt);
      if (single) players = [single];
    }

    const ttl =
      typeof payload.stale_seconds === "number" &&
      Number.isFinite(payload.stale_seconds) &&
      payload.stale_seconds > 0
        ? Math.min(payload.stale_seconds, 86400)
        : null;

    this.devices.set(device, {
      device,
      updated_at: updatedAt,
      received_at: nowSec,
      stale_seconds: ttl,
      players,
    });

    return { device, count: players.length };
  }

  getFreshSnapshots(nowSec = Date.now() / 1000, staleSeconds = this.defaultStaleSeconds) {
    const fresh = [];
    for (const snap of this.devices.values()) {
      const limit = snap.stale_seconds || staleSeconds;
      const age = nowSec - snap.received_at;
      if (age <= limit) {
        fresh.push(snap);
      }
    }
    return fresh;
  }

  getFreshPlayers(nowSec = Date.now() / 1000, staleSeconds = this.defaultStaleSeconds) {
    const snaps = this.getFreshSnapshots(nowSec, staleSeconds);
    const players = [];
    for (const s of snaps) {
      for (const p of s.players) {
        players.push(p);
      }
    }
    return { snaps, players };
  }

  health(nowSec = Date.now() / 1000, staleSeconds = this.defaultStaleSeconds) {
    const fresh = this.getFreshSnapshots(nowSec, staleSeconds);
    let players = 0;
    let minAge = null;
    for (const snap of fresh) {
      players += snap.players.length;
      const age = Math.max(0, Math.round((nowSec - snap.received_at) * 10) / 10);
      if (minAge === null || age < minAge) minAge = age;
    }
    return {
      ok: true,
      devices: fresh.length,
      total_devices: this.devices.size,
      players,
      age_seconds: minAge,
    };
  }
}

const KEYWORDS = new Set(["preview", "status", "plain", "list", "players", "help"]);

function parseCommandArgs(cmd, rawArgs, forceTarget = null) {
  const raw = (rawArgs || []).filter((w) => w && w.length > 0);
  const lower = raw.map((w) => w.toLowerCase());
  if (lower.includes("help")) {
    return { mode: "help" };
  }
  if (lower.includes("list") || lower.includes("players")) {
    return { mode: "list" };
  }
  const rest = raw.filter((w) => !KEYWORDS.has(w.toLowerCase()));
  const target = forceTarget || (rest.length > 0 ? rest.join(" ") : null);
  const plain = lower.includes("plain");
  const preview = lower.includes("preview") || lower.includes("status");
  return { mode: "np", target, plain, preview };
}

function nowPlayingFromStore(store, options = {}) {
  const color = options.color !== false;
  const target = options.target || null;
  const nowSec = typeof options.nowSec === "number" ? options.nowSec : Date.now() / 1000;
  const staleSeconds = options.staleSeconds || store.defaultStaleSeconds;

  if (store.devices.size === 0) {
    return {
      line: null,
      problem: "No now-playing data received yet. Make sure your desktop or mobile bridge is running.",
    };
  }

  const { snaps, players } = store.getFreshPlayers(nowSec, staleSeconds);
  if (snaps.length === 0) {
    return {
      line: null,
      problem: `Now-playing data is stale (older than ${staleSeconds}s). Check that your bridge is running.`,
    };
  }

  if (target) {
    if (players.length === 0) {
      return { line: null, problem: `${cleanText(target)} is not running.` };
    }
    const hits = matchPlayers(players, target);
    if (hits.length === 0) {
      return { line: null, problem: `${cleanText(target)} is not running.` };
    }
    const chosen = pickPlayer(hits);
    return buildLine(chosen, { color, nowSec });
  }

  if (players.length === 0) {
    return { line: null, problem: "No supported media player is running." };
  }
  const chosen = pickPlayer(players);
  return buildLine(chosen, { color, nowSec });
}

function listLinesFromStore(store, options = {}) {
  const nowSec = typeof options.nowSec === "number" ? options.nowSec : Date.now() / 1000;
  const staleSeconds = options.staleSeconds || store.defaultStaleSeconds;

  if (store.devices.size === 0) {
    return ["No now-playing data received yet. Make sure your desktop or mobile bridge is running."];
  }

  const { snaps, players } = store.getFreshPlayers(nowSec, staleSeconds);
  if (snaps.length === 0) {
    return [`Now-playing data is stale (older than ${staleSeconds}s). Check that your bridge is running.`];
  }
  if (players.length === 0) {
    return ["No supported media player is running."];
  }

  const multiDevice = snaps.length > 1;
  const sorted = [...players].sort(comparePlayers);
  const out = [`Media players (${sorted.length}):`];
  for (const p of sorted) {
    const status = cleanText(p.status) || "Unknown";
    const res = buildLine(p, { color: false, nowSec });
    let summary = res.problem || res.line || "";
    const head = `${NOTE} [${cleanText(p.label)}] `;
    if (summary.startsWith(head)) {
      summary = summary.slice(head.length);
    }
    const devTag = multiDevice ? ` (${p.device})` : "";
    out.push(`  ${cleanText(p.label)}${devTag} [${status}]: ${summary}`);
  }
  return out;
}

module.exports = {
  HELP,
  NOTE,
  C_ORANGE,
  C_GREEN,
  C_TEAL,
  C_GREY,
  BOLD,
  RESET,
  cleanText,
  titleFromUrl,
  formatTime,
  progressBar,
  busSuffix,
  baseName,
  isWinamp,
  isBrowser,
  playerLabel,
  rankStatus,
  rankKind,
  interpolatePositionUs,
  buildLine,
  pickPlayer,
  matchPlayers,
  SnapshotStore,
  parseCommandArgs,
  nowPlayingFromStore,
  listLinesFromStore,
};
