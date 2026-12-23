"use strict";

const crypto = require("crypto");
const fs = require("fs");
const http = require("http");
const path = require("path");
const {
  HELP,
  SnapshotStore,
  parseCommandArgs,
  nowPlayingFromStore,
  listLinesFromStore,
} = require("./lib/np");

const MAX_BODY_BYTES = 64 * 1024;

function tokenEquals(expected, provided) {
  if (typeof expected !== "string" || typeof provided !== "string" || !expected) {
    return false;
  }
  const a = crypto.createHash("sha256").update(expected, "utf8").digest();
  const b = crypto.createHash("sha256").update(provided, "utf8").digest();
  return crypto.timingSafeEqual(a, b);
}

function loadConfig(api) {
  const candidates = [];
  if (process.env.MPRIS_NP_CONFIG) {
    candidates.push(process.env.MPRIS_NP_CONFIG);
  }
  if (api && api.Config && typeof api.Config.getPersistentStorageDir === "function") {
    try {
      const storageDir = api.Config.getPersistentStorageDir();
      // storageDir is <THELOUNGE_HOME>/packages/<pkgName>
      candidates.push(path.resolve(storageDir, "..", "..", "mpris-np.json"));
      candidates.push(path.join(storageDir, "config.json"));
    } catch (_) {
      // ignore
    }
  }
  if (process.env.THELOUNGE_HOME) {
    candidates.push(path.join(process.env.THELOUNGE_HOME, "mpris-np.json"));
  }
  candidates.push("/etc/thelounge/mpris-np.json");

  for (const cfgPath of candidates) {
    if (fs.existsSync(cfgPath)) {
      const raw = fs.readFileSync(cfgPath, "utf8");
      const parsed = JSON.parse(raw);
      return {
        path: cfgPath,
        token: typeof parsed.token === "string" ? parsed.token.trim() : "",
        host: typeof parsed.host === "string" && parsed.host ? parsed.host : "127.0.0.1",
        port: Number.isInteger(parsed.port) && parsed.port > 0 ? parsed.port : 19876,
        staleSeconds:
          typeof parsed.staleSeconds === "number" && parsed.staleSeconds > 0
            ? parsed.staleSeconds
            : 120,
      };
    }
  }
  return {
    path: null,
    token: "",
    host: "127.0.0.1",
    port: 19876,
    staleSeconds: 120,
  };
}

function sendJson(res, statusCode, obj) {
  const body = JSON.stringify(obj);
  res.writeHead(statusCode, {
    "Content-Type": "application/json; charset=utf-8",
    "Content-Length": Buffer.byteLength(body),
    "Cache-Control": "no-store",
  });
  res.end(body);
}

function createBridgeServer(store, config, logger) {
  return http.createServer((req, res) => {
    const urlPath = (req.url || "/").split("?")[0];

    if (req.method === "GET" && (urlPath === "/health" || urlPath === "/_np/health")) {
      return sendJson(res, 200, store.health(Date.now() / 1000, config.staleSeconds));
    }

    if (req.method === "POST" && (urlPath === "/update" || urlPath === "/_np/update")) {
      if (!config.token) {
        return sendJson(res, 503, { ok: false, error: "Server token not configured" });
      }
      const auth = req.headers["authorization"] || "";
      const m = /^Bearer\s+(.+)$/i.exec(String(auth).trim());
      if (!m || !tokenEquals(config.token, m[1].trim())) {
        return sendJson(res, 401, { ok: false, error: "Unauthorized" });
      }

      const chunks = [];
      let total = 0;
      let tooLarge = false;

      req.on("data", (chunk) => {
        total += chunk.length;
        if (total > MAX_BODY_BYTES) {
          tooLarge = true;
          req.destroy();
          return;
        }
        chunks.push(chunk);
      });

      req.on("end", () => {
        if (tooLarge) {
          return sendJson(res, 413, { ok: false, error: "Payload too large" });
        }
        try {
          const text = Buffer.concat(chunks).toString("utf8");
          const body = JSON.parse(text);
          const info = store.ingest(body, Date.now() / 1000);
          return sendJson(res, 200, { ok: true, device: info.device, players: info.count });
        } catch (err) {
          return sendJson(res, 400, { ok: false, error: "Invalid JSON payload" });
        }
      });

      req.on("error", () => {
        if (!res.headersSent) {
          sendJson(res, 400, { ok: false, error: "Request error" });
        }
      });
      return;
    }

    return sendJson(res, 404, { ok: false, error: "Not found" });
  });
}

function makeCommandHandler(store, config, forceTarget) {
  return function handleNpCommand(client, target, cmd, args) {
    const parsed = parseCommandArgs(cmd, args, forceTarget);

    if (parsed.mode === "help") {
      for (const line of HELP) {
        client.sendMessage(line, target.chan);
      }
      return;
    }

    if (parsed.mode === "list") {
      const lines = listLinesFromStore(store, { staleSeconds: config.staleSeconds });
      for (const line of lines) {
        client.sendMessage(line, target.chan);
      }
      return;
    }

    const res = nowPlayingFromStore(store, {
      color: !parsed.plain,
      target: parsed.target,
      staleSeconds: config.staleSeconds,
    });

    if (res.problem) {
      client.sendMessage(res.problem, target.chan);
      return;
    }

    if (parsed.preview) {
      client.sendMessage("[preview] " + res.line, target.chan);
      return;
    }

    if (!target.network || !target.network.irc || !target.network.irc.connected) {
      client.sendMessage(
        "You are not connected to the IRC network, unable to send now playing.",
        target.chan
      );
      return;
    }

    client.runAsUser(res.line, target.chan.id);
  };
}

let activeServer = null;

function onServerStart(api) {
  const logger = api.Logger || console;
  let config;
  try {
    config = loadConfig(api);
  } catch (err) {
    logger.error("Failed to load mpris-np.json:", err.message);
    config = { path: null, token: "", host: "127.0.0.1", port: 19876, staleSeconds: 120 };
  }

  if (!config.token) {
    logger.warn("No token found in mpris-np.json; POST /update will reject requests until configured.");
  } else {
    logger.info(`Loaded mpris-np config from ${config.path} (listening on ${config.host}:${config.port})`);
  }

  const store = new SnapshotStore(config.staleSeconds);

  if (activeServer) {
    try {
      activeServer.close();
    } catch (_) {
      // ignore
    }
  }

  activeServer = createBridgeServer(store, config, logger);
  activeServer.on("error", (err) => {
    logger.error("Bridge HTTP server error:", err.message);
  });
  activeServer.listen(config.port, config.host, () => {
    logger.info(`Now-playing bridge endpoint listening on http://${config.host}:${config.port}`);
  });

  api.Commands.add("np", {
    input: makeCommandHandler(store, config, null),
    allowDisconnected: true,
  });

  api.Commands.add("winamp", {
    input: makeCommandHandler(store, config, "winamp"),
    allowDisconnected: true,
  });
}

module.exports = {
  onServerStart,
  createBridgeServer,
  tokenEquals,
};
