"use strict";

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const http = require("node:http");

const np = require("../lib/np");
const plugin = require("../index");

describe("formatting and sanitization", () => {
  it("sanitizes dashes, control chars, and whitespace", () => {
    assert.equal(np.cleanText("A \u2014 B -- C\r\n\x0304red"), "A - B - C 04red");
    assert.equal(np.cleanText(["Artist 1", "Artist 2"]), "Artist 1, Artist 2");
  });

  it("formats timestamps and progress bars identically to now_playing.py", () => {
    assert.equal(np.formatTime(69_000_000), "01:09");
    assert.equal(np.formatTime(3661_000_000), "1:01:01");
    assert.equal(np.progressBar(69_000_000, 211_000_000), "\u2588\u2588\u2588\u2591\u2591\u2591\u2591\u2591\u2591\u2591");
  });

  it("builds colored and plain lines with live position interpolation", () => {
    const player = {
      device: "ser",
      bus_name: "org.mpris.MediaPlayer2.winamp",
      label: "Winamp-Linux",
      status: "Playing",
      artist: "lord3nd3r",
      title: "Eve",
      position_us: 60_000_000,
      length_us: 211_000_000,
      updated_at: 1000,
    };

    const plain = np.buildLine(player, { color: false, nowSec: 1009 });
    assert.equal(plain.problem, null);
    assert.equal(
      plain.line,
      "\u266b [Winamp-Linux] lord3nd3r - Eve [\u2588\u2588\u2588\u2591\u2591\u2591\u2591\u2591\u2591\u2591 01:09/03:31]"
    );

    const colored = np.buildLine(player, { color: true, nowSec: 1009 });
    assert.equal(colored.problem, null);
    assert.ok(colored.line.includes("\x0307\u266b\x0f \x02\x0307[Winamp-Linux]\x0f"));
    assert.ok(colored.line.includes("\x02lord3nd3r\x0f - Eve"));
    assert.ok(colored.line.includes("\x031001:09/03:31\x0314]\x0f"));
  });

  it("does not advance position when paused and appends (paused)", () => {
    const player = {
      device: "ser",
      bus_name: "org.mpris.MediaPlayer2.vlc",
      label: "VLC",
      status: "Paused",
      artist: "Artist",
      title: "Song",
      position_us: 30_000_000,
      length_us: 120_000_000,
      updated_at: 1000,
    };
    const res = np.buildLine(player, { color: false, nowSec: 1050 });
    assert.ok(res.line.includes("00:30/02:00"));
    assert.ok(res.line.endsWith("(paused)"));
  });

  it("clamps interpolated position to track length", () => {
    const player = {
      status: "Playing",
      position_us: 100_000_000,
      length_us: 120_000_000,
      updated_at: 1000,
    };
    assert.equal(np.interpolatePositionUs(player, 1050), 120_000_000);
  });
});

describe("multi-device SnapshotStore and ranking", () => {
  it("merges full array and simple mobile payloads without overwriting devices", () => {
    const store = new np.SnapshotStore(120);
    store.ingest(
      {
        device: "linux-ser",
        updated_at: 1000,
        players: [
          {
            bus_name: "org.mpris.MediaPlayer2.winamp",
            status: "Paused",
            artist: "Band",
            title: "Paused Track",
            position_us: 10_000_000,
            length_us: 180_000_000,
          },
        ],
      },
      1000
    );

    store.ingest(
      {
        device: "android",
        player: "Spotify",
        artist: "Mobile Artist",
        title: "Mobile Track",
        position_s: 42,
        length_s: 210,
      },
      1005
    );

    // Playing on android beats Paused on linux-ser
    const auto = np.nowPlayingFromStore(store, { color: false, nowSec: 1010 });
    assert.equal(auto.problem, null);
    assert.ok(auto.line.startsWith("\u266b [Spotify] Mobile Artist - Mobile Track"));
    assert.ok(auto.line.includes("00:47/03:30"));

    // Filter by device name works
    const linux = np.nowPlayingFromStore(store, { color: false, target: "linux-ser", nowSec: 1010 });
    assert.ok(linux.line.startsWith("\u266b [Winamp-Linux] Band - Paused Track"));

    const mob = np.nowPlayingFromStore(store, { color: false, target: "android", nowSec: 1010 });
    assert.ok(mob.line.startsWith("\u266b [Spotify] Mobile Artist - Mobile Track"));

    // /np list shows device tags when multiple devices report
    const lines = np.listLinesFromStore(store, { nowSec: 1010 });
    assert.equal(lines[0], "Media players (2):");
    assert.ok(lines[1].includes("Spotify (android) [Playing]"));
    assert.ok(lines[2].includes("Winamp-Linux (linux-ser) [Paused]"));
  });

  it("supports position_ms/length_ms and stale guard", () => {
    const store = new np.SnapshotStore(60);
    store.ingest(
      {
        device: "ios",
        player: "Apple Music",
        artist: "Singer",
        title: "Hit",
        status: "Playing",
        position_ms: 15000,
        length_ms: 150000,
      },
      2000
    );

    const fresh = np.nowPlayingFromStore(store, { color: false, nowSec: 2010 });
    assert.ok(fresh.line.includes("00:25/02:30"));

    const stale = np.nowPlayingFromStore(store, { color: false, nowSec: 2100 });
    assert.equal(stale.line, null);
    assert.ok(stale.problem.includes("stale"));
  });

  it("parses command args identically to now_playing.py", () => {
    assert.deepEqual(np.parseCommandArgs("np", []), {
      mode: "np",
      target: null,
      plain: false,
      preview: false,
    });
    assert.deepEqual(np.parseCommandArgs("np", ["plain", "vlc"]), {
      mode: "np",
      target: "vlc",
      plain: true,
      preview: false,
    });
    assert.deepEqual(np.parseCommandArgs("np", ["preview", "plain", "android"]), {
      mode: "np",
      target: "android",
      plain: true,
      preview: true,
    });
    assert.deepEqual(np.parseCommandArgs("np", ["list"]), { mode: "list" });
    assert.deepEqual(np.parseCommandArgs("np", ["help"]), { mode: "help" });
    assert.deepEqual(np.parseCommandArgs("winamp", ["plain"], "winamp"), {
      mode: "np",
      target: "winamp",
      plain: true,
      preview: false,
    });
  });
});

describe("HTTP bridge server", () => {
  it("enforces Bearer auth and serves /update and /health", async () => {
    const store = new np.SnapshotStore(120);
    const server = plugin.createBridgeServer(
      store,
      { token: "test-secret-token", host: "127.0.0.1", port: 0, staleSeconds: 120 },
      console
    );

    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    const port = server.address().port;

    const req = (method, urlPath, headers, body) =>
      new Promise((resolve, reject) => {
        const r = http.request({ host: "127.0.0.1", port, method, path: urlPath, headers }, (res) => {
          const chunks = [];
          res.on("data", (c) => chunks.push(c));
          res.on("end", () =>
            resolve({
              status: res.statusCode,
              json: JSON.parse(Buffer.concat(chunks).toString("utf8")),
            })
          );
        });
        r.on("error", reject);
        if (body) r.write(body);
        r.end();
      });

    try {
      const unauth = await req("POST", "/update", { "Content-Type": "application/json" }, "{}");
      assert.equal(unauth.status, 401);

      const ok = await req(
        "POST",
        "/_np/update",
        {
          "Content-Type": "application/json",
          Authorization: "Bearer test-secret-token",
        },
        JSON.stringify({ device: "android", player: "Spotify", artist: "A", title: "B" })
      );
      assert.equal(ok.status, 200);
      assert.equal(ok.json.ok, true);
      assert.equal(ok.json.device, "android");

      const health = await req("GET", "/health", {});
      assert.equal(health.status, 200);
      assert.equal(health.json.ok, true);
      assert.equal(health.json.devices, 1);
      assert.equal(health.json.players, 1);
    } finally {
      await new Promise((resolve) => server.close(resolve));
    }
  });
});
