"""Unit tests for now_playing.py.  Run: python3 tests/test_now_playing.py"""

import importlib.util
import json
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "now_playing.py")  # repo root
if not os.path.exists(SCRIPT):
    SCRIPT = os.path.join(HERE, "..", "scripts", "now_playing.py")
if not os.path.exists(SCRIPT):
    SCRIPT = os.path.join(HERE, "now_playing.py")
spec = importlib.util.spec_from_file_location("now_playing", SCRIPT)
np = importlib.util.module_from_spec(spec)
spec.loader.exec_module(np)


def props(status="Playing", pos=53000000, **meta):
    return {"PlaybackStatus": status, "Position": pos, "Metadata": meta}


O, G, T, Y, B, R = "\x0307", "\x0303", "\x0310", "\x0314", "\x02", "\x0f"
HEAD_C = O + "\u266b" + R + " " + B + O + "[Winamp-Linux]" + R + " "
HEAD_P = "\u266b [Winamp-Linux] "


def cbar(filled, times):
    return (" " + Y + "[" + G + "\u2588" * filled + Y + "\u2591" * (10 - filled) +
            " " + T + times + Y + "]" + R)


class FormatTests(unittest.TestCase):
    def test_playing_full_colored(self):
        # 53/154 = 34% -> 3 blocks
        p = props(pos=53000000, **{"xesam:title": "Song", "xesam:artist": ["Band"],
                                   "mpris:length": 154000000})
        self.assertEqual(np.build_line(p),
                         (HEAD_C + B + "Band" + R + " - Song" + cbar(3, "00:53/02:34"), None))

    def test_playing_full_plain(self):
        p = props(pos=53000000, **{"xesam:title": "Song", "xesam:artist": ["Band"],
                                   "mpris:length": 154000000})
        line = np.build_line(p, color=False)[0]
        self.assertEqual(line, HEAD_P + "Band - Song [\u2588\u2588\u2588\u2591\u2591\u2591\u2591\u2591\u2591\u2591 00:53/02:34]")
        for code in ("\x02", "\x03", "\x0f"):
            self.assertNotIn(code, line)

    def test_example_59_of_121(self):
        p = props(pos=59000000, **{"xesam:title": "Title", "xesam:artist": ["Artist"],
                                   "mpris:length": 121000000})
        self.assertEqual(np.build_line(p, color=False)[0],
                         "\u266b [Winamp-Linux] Artist - Title [\u2588\u2588\u2588\u2588\u2588\u2591\u2591\u2591\u2591\u2591 00:59/02:01]")
        self.assertEqual(np.build_line(p)[0],
                         O + "\u266b" + R + " " + B + O + "[Winamp-Linux]" + R + " " +
                         B + "Artist" + R + " - Title " + Y + "[" + G + "\u2588" * 5 +
                         Y + "\u2591" * 5 + " " + T + "00:59/02:01" + Y + "]" + R)

    def test_multiple_artists(self):
        p = props(**{"xesam:title": "Song", "xesam:artist": ["A", "B"],
                     "mpris:length": 60000000})
        self.assertEqual(np.build_line(p, color=False)[0],
                         HEAD_P + "A, B - Song [\u2588" * 1 + "\u2588" * 8 + "\u2591 00:53/01:00]")

    def test_no_artist(self):
        p = props(**{"xesam:title": "Song", "mpris:length": 60000000})
        self.assertEqual(np.build_line(p, color=False)[0],
                         HEAD_P + "Song [" + "\u2588" * 9 + "\u2591 00:53/01:00]")
        self.assertEqual(np.build_line(p)[0], HEAD_C + "Song" + cbar(9, "00:53/01:00"))

    def test_paused_colored_and_plain(self):
        p = props("Paused", **{"xesam:title": "Song", "xesam:artist": ["Band"],
                               "mpris:length": 60000000})
        self.assertEqual(np.build_line(p)[0],
                         HEAD_C + B + "Band" + R + " - Song" + cbar(9, "00:53/01:00") +
                         " " + O + "(paused)" + R)
        self.assertTrue(np.build_line(p, color=False)[0].endswith(" (paused)"))

    def test_stopped(self):
        self.assertEqual(np.build_line(props("Stopped")), (None, "Winamp-Linux is stopped."))

    def test_stopped_with_metadata(self):
        p = props("Stopped", **{"xesam:title": "Song"})
        self.assertEqual(np.build_line(p), (None, "Winamp-Linux is stopped."))

    def test_nothing_loaded(self):
        self.assertEqual(np.build_line(props("Playing")),
                         (None, "Winamp-Linux has nothing loaded."))

    def test_missing_title_falls_back_to_url(self):
        p = props(**{"xesam:artist": ["Less Than Jake"],
                     "xesam:url": "file:///home/ender/Music/14%20-%20Al%27s%20War.mp3",
                     "mpris:length": 182155000})
        self.assertEqual(np.build_line(p, color=False)[0],
                         HEAD_P + "Less Than Jake - 14 - Al's War [" + "\u2588" * 3 +
                         "\u2591" * 7 + " 00:53/03:02]")

    def test_blank_title_falls_back_to_url(self):
        p = props(**{"xesam:title": "  ", "xesam:url": "file:///m/Track%2001.flac"})
        self.assertEqual(np.build_line(p, color=False)[0], HEAD_P + "Track 01 [00:53]")

    def test_url_without_extension_and_stream(self):
        self.assertEqual(np.title_from_url("http://radio.example/live"), "live")
        self.assertEqual(np.title_from_url(""), "")

    def test_stream_no_length(self):
        p = props(pos=65000000, **{"xesam:title": "Radio"})
        self.assertEqual(np.build_line(p, color=False)[0], HEAD_P + "Radio [01:05]")
        self.assertEqual(np.build_line(p)[0],
                         HEAD_C + "Radio " + Y + "[" + T + "01:05" + Y + "]" + R)

    def test_stream_zero_or_negative_length(self):
        for ln in (0, -1):
            p = props(pos=5000000, **{"xesam:title": "Radio", "mpris:length": ln})
            self.assertEqual(np.build_line(p, color=False)[0], HEAD_P + "Radio [00:05]")
            self.assertNotIn("\u2588", np.build_line(p)[0])

    def test_length_without_position(self):
        p = {"PlaybackStatus": "Playing",
             "Metadata": {"xesam:title": "Song", "mpris:length": 60000000}}
        self.assertEqual(np.build_line(p, color=False)[0], HEAD_P + "Song [01:00]")

    def test_no_length_no_position(self):
        p = {"PlaybackStatus": "Playing", "Metadata": {"xesam:title": "Radio"}}
        self.assertEqual(np.build_line(p)[0], HEAD_C + "Radio")

    def test_progress_bar_edges(self):
        F, E = "\u2588", "\u2591"
        self.assertEqual(np.progress_bar(0, 100), E * 10)
        self.assertEqual(np.progress_bar(50, 100), F * 5 + E * 5)
        self.assertEqual(np.progress_bar(100, 100), F * 10)
        self.assertEqual(np.progress_bar(150, 100), F * 10)
        self.assertEqual(np.progress_bar(-5, 100), E * 10)
        self.assertEqual(np.progress_bar(4, 100), E * 10)
        self.assertEqual(np.progress_bar(5, 100), F + E * 9)
        self.assertEqual(np.progress_bar(10, 0), E * 10)
        p = props(pos=0, **{"xesam:title": "S", "mpris:length": 60000000})
        self.assertEqual(np.build_line(p, color=False)[0], HEAD_P + "S [" + E * 10 + " 00:00/01:00]")
        p = props(pos=99000000, **{"xesam:title": "S", "mpris:length": 60000000})
        self.assertEqual(np.build_line(p, color=False)[0], HEAD_P + "S [" + F * 10 + " 01:39/01:00]")
        self.assertEqual(np.build_line(p)[0], HEAD_C + "S" + cbar(10, "01:39/01:00"))

    def test_time_formatting(self):
        self.assertEqual(np.format_time(0), "00:00")
        self.assertEqual(np.format_time(5999999), "00:05")
        self.assertEqual(np.format_time(154595000), "02:34")
        self.assertEqual(np.format_time(3723000000), "1:02:03")
        self.assertIsNone(np.format_time(None))
        self.assertIsNone(np.format_time(-5))

    def test_injection_sanitized(self):
        evil = "Song\r\nQUIT :bye\nPRIVMSG #x :hi\x00\x01ACTION x\x01"
        p = props(**{"xesam:title": evil, "xesam:artist": ["Ba\rnd"],
                     "mpris:length": 60000000})
        for color in (True, False):
            line = np.build_line(p, color=color)[0]
            for bad in ("\r", "\n", "\x00", "\x01"):
                self.assertNotIn(bad, line)
        self.assertEqual(np.build_line(p, color=False)[0],
                         HEAD_P + "Ba nd - Song QUIT :bye PRIVMSG #x :hiACTION x [" +
                         "\u2588" * 9 + "\u2591 00:53/01:00]")

    def test_dashes_normalized(self):
        p = props(**{"xesam:title": "A \u2014 B -- C \u2013 D", "mpris:length": 1000000})
        for color in (True, False):
            line = np.build_line(p, color=color)[0]
            self.assertNotIn("\u2014", line)
            self.assertNotIn("--", line)
        self.assertIn("A - B - C - D", np.build_line(p)[0])

    def test_colour_codes_stripped_before_formatting(self):
        p = props(**{"xesam:title": "\x0304red\x0f\x02b", "xesam:artist": ["\x0313A"],
                     "mpris:length": 60000000})
        line = np.build_line(p)[0]
        self.assertEqual(line, HEAD_C + B + "13A" + R + " - 04redb" + cbar(9, "00:53/01:00"))
        self.assertNotIn("\x03", np.build_line(p, color=False)[0])


class BackendParsingTests(unittest.TestCase):
    def test_gdbus_metadata(self):
        txt = """(<{'mpris:length': <int64 182155000>, 'mpris:trackid': <objectpath '/org/mpris/Track/1'>, 'xesam:album': <'Hello Rockview'>, 'xesam:artist': <['Less Than Jake', 'Other, One']>, 'xesam:title': <"Al\\'s \\"War\\"">, 'xesam:url': <'file:///m/14%20-%20Al.mp3'>}>,)"""
        v = np.parse_gdbus(txt)
        meta = v[0]
        self.assertEqual(meta["mpris:length"], 182155000)
        self.assertEqual(meta["xesam:artist"], ["Less Than Jake", "Other, One"])
        self.assertEqual(meta["xesam:title"], 'Al\'s "War"')
        self.assertEqual(np.parse_gdbus("(<'Playing'>,)"), ["Playing"])
        self.assertEqual(np.parse_gdbus("(<int64 4310000>,)"), [4310000])
        self.assertEqual(np.parse_gdbus("(<@as []>,)"), [[]])

    def test_busctl_wrapped_variants(self):
        raw = {"mpris:length": {"type": "x", "data": 5},
               "xesam:artist": {"type": "as", "data": ["A"]},
               "xesam:title": {"type": "s", "data": "T"}}
        self.assertEqual(np._unwrap_busctl(raw),
                         {"mpris:length": 5, "xesam:artist": ["A"], "xesam:title": "T"})
        plain = {"mpris:length": 5, "xesam:artist": ["A"]}
        self.assertEqual(np._unwrap_busctl(plain), plain)
        vals = np._busctl_variants('{"type":"s","data":"Playing"}\n{"type":"x","data":7}\n')
        self.assertEqual(vals, ["Playing", 7])


class FakeBackend:
    name = "fake"

    def __init__(self, players, broken=()):
        self.players = players  # bus name -> (player props, identity)
        self.broken = set(broken)

    def list_names(self):
        return sorted(self.players)

    def get_all(self, bus_name, iface):
        if bus_name in self.broken or bus_name not in self.players:
            raise np.NotRunning()
        props, ident = self.players[bus_name]
        if iface == np.ROOT_IFACE:
            return {"Identity": ident} if ident is not None else {}
        return props


def pl(status, title="Song", artist="Band", pos=53000000, length=154000000, ident=None):
    meta = {"xesam:title": title, "mpris:length": length}
    if artist is not None:
        meta["xesam:artist"] = artist
    return ({"PlaybackStatus": status, "Position": pos, "Metadata": meta}, ident)


M = "org.mpris.MediaPlayer2."


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.saved = np._backend

    def tearDown(self):
        np._backend = self.saved

    def use(self, players, broken=()):
        np._backend = FakeBackend(players, broken)

    def test_mpris_name_filter(self):
        names = ["org.freedesktop.DBus", ":1.5", M + "vlc.instance42", M + "winamp",
                 M, M + "vlc.instance42"]
        self.assertEqual(np._mpris_names(names), [M + "vlc.instance42", M + "winamp"])

    def test_instance_suffixes(self):
        self.assertEqual(np.base_name(M + "vlc.instance12345"), "vlc")
        self.assertEqual(np.base_name(M + "firefox.instance_1_120"), "firefox")
        self.assertEqual(np.base_name(M + "mpv.instance-7"), "mpv")
        self.assertEqual(np.base_name(M + "spotify"), "spotify")
        self.assertTrue(np.is_winamp(M + "winamp"))
        self.assertTrue(np.is_winamp(M + "winamp.instance3"))

    def test_labels(self):
        self.assertEqual(np.player_label(M + "winamp", "Winamp"), "Winamp-Linux")
        self.assertEqual(np.player_label(M + "winamp.instance1", None), "Winamp-Linux")
        self.assertEqual(np.player_label(M + "vlc.instance99", "VLC media player"), "VLC media player")
        self.assertEqual(np.player_label(M + "vlc.instance99", None), "VLC")
        self.assertEqual(np.player_label(M + "spotify", ""), "Spotify")
        self.assertEqual(np.player_label(M + "deadbeef", None), "DeaDBeeF")
        self.assertEqual(np.player_label(M + "mpv", None), "mpv")
        self.assertEqual(np.player_label(M + "firefox.instance_1_120", "Mozilla firefox"), "Firefox")
        self.assertEqual(np.player_label(M + "someplayer.instance1", None), "Someplayer")
        self.assertEqual(np.player_label(M + "rhythmbox", "Rhythm\nbox \u2014 x"), "Rhythm box - x")

    def test_rank_playing_over_paused_over_stopped(self):
        players = [np.Player(M + "winamp", *pl("Stopped")),
                   np.Player(M + "vlc", *pl("Paused")),
                   np.Player(M + "spotify", *pl("Playing"))]
        self.assertEqual(np.pick_player(players).bus_name, M + "spotify")
        players = [np.Player(M + "winamp", *pl("Stopped")),
                   np.Player(M + "spotify", *pl("Paused"))]
        self.assertEqual(np.pick_player(players).bus_name, M + "spotify")

    def test_rank_winamp_then_audio_then_browser(self):
        players = [np.Player(M + "firefox.instance_1_120", *pl("Playing")),
                   np.Player(M + "vlc.instance55", *pl("Playing")),
                   np.Player(M + "winamp", *pl("Playing"))]
        self.assertEqual(np.pick_player(players).bus_name, M + "winamp")
        players = [np.Player(M + "chromium.instance9", *pl("Playing")),
                   np.Player(M + "audacious", *pl("Playing"))]
        self.assertEqual(np.pick_player(players).bus_name, M + "audacious")
        # a playing browser beats a paused audio player
        players = [np.Player(M + "firefox.instance_1_120", *pl("Playing")),
                   np.Player(M + "vlc", *pl("Paused"))]
        self.assertEqual(np.pick_player(players).bus_name, M + "firefox.instance_1_120")

    def test_all_stopped_picks_one(self):
        players = [np.Player(M + "vlc", *pl("Stopped")), np.Player(M + "winamp", *pl("Stopped"))]
        self.assertEqual(np.pick_player(players).bus_name, M + "winamp")

    def test_auto_uses_label(self):
        self.use({M + "vlc.instance77": pl("Playing", ident="VLC media player"),
                  M + "firefox.instance_1_1": pl("Playing", ident="Mozilla firefox")})
        self.assertEqual(np.now_playing(color=False)[0],
                         "\u266b [VLC media player] Band - Song [\u2588\u2588\u2588\u2591\u2591\u2591\u2591\u2591\u2591\u2591 00:53/02:34]")

    def test_vanished_player_skipped(self):
        self.use({M + "winamp": pl("Playing"), M + "vlc": pl("Playing")}, broken=[M + "winamp"])
        self.assertIn("[VLC]", np.now_playing(color=False)[0])

    def test_target_substring(self):
        self.use({M + "winamp": pl("Playing"), M + "vlc.instance3": pl("Paused", title="Clip"),
                  M + "spotify": pl("Playing", title="Track", ident="Spotify")})
        self.assertIn("[VLC] Band - Clip", np.now_playing(color=False, target="VLC")[0])
        self.assertIn("(paused)", np.now_playing(color=False, target="vlc")[0])
        self.assertIn("[Spotify] Band - Track", np.now_playing(color=False, target="spot")[0])
        self.assertIn("[Winamp-Linux]", np.now_playing(color=False, target="Winamp")[0])
        self.assertEqual(np.now_playing(target="mpv"), (None, "mpv is not running."))

    def test_target_prefers_playing_instance(self):
        self.use({M + "vlc.instance1": pl("Stopped"), M + "vlc.instance2": pl("Playing")})
        line = np.now_playing(color=False, target="vlc")[0]
        self.assertIn("[VLC] Band - Song", line)

    def test_no_players(self):
        self.use({})
        self.assertEqual(np.now_playing(), (None, "No supported media player is running."))
        self.assertEqual(np.now_playing(target="winamp"), (None, "winamp is not running."))
        self.assertEqual(np.list_lines(), ["No supported media player is running."])

    def test_stopped_messages(self):
        self.use({M + "winamp": pl("Stopped")})
        self.assertEqual(np.now_playing(), (None, "Winamp-Linux is stopped."))
        self.use({M + "spotify": pl("Stopped", ident="Spotify")})
        self.assertEqual(np.now_playing(), (None, "Spotify is stopped."))

    def test_list(self):
        self.use({M + "winamp": pl("Playing"), M + "firefox.instance_1_120": pl("Paused", title="v.mp3", artist=[""], ident="Mozilla firefox")})
        lines = np.list_lines()
        self.assertEqual(lines[0], "Media players (2):")
        self.assertEqual(lines[1], "  Winamp-Linux [Playing]: Band - Song [\u2588\u2588\u2588\u2591\u2591\u2591\u2591\u2591\u2591\u2591 00:53/02:34]")
        self.assertEqual(lines[2], "  Firefox [Paused]: v.mp3 [\u2588\u2588\u2588\u2591\u2591\u2591\u2591\u2591\u2591\u2591 00:53/02:34] (paused)")

    def test_quirks(self):
        # artist as string, uint64-like length, no position
        props = {"PlaybackStatus": "Playing",
                 "Metadata": {"xesam:title": "Pod", "xesam:artist": "Host",
                              "mpris:length": 121000000}}
        self.assertEqual(np.build_line(props, color=False, label="Spotify")[0],
                         "\u266b [Spotify] Host - Pod [02:01]")
        # string length
        props["Metadata"]["mpris:length"] = "121000000"
        props["Position"] = "59000000"
        self.assertEqual(np.build_line(props, color=False, label="Spotify")[0],
                         "\u266b [Spotify] Host - Pod [\u2588\u2588\u2588\u2588\u2588\u2591\u2591\u2591\u2591\u2591 00:59/02:01]")
        # empty artist list
        props = {"PlaybackStatus": "Playing", "Position": 1000000,
                 "Metadata": {"xesam:title": "Ep", "xesam:artist": [""]}}
        self.assertEqual(np.build_line(props, color=False, label="Firefox")[0],
                         "\u266b [Firefox] Ep [00:01]")

    def test_label_sanitized(self):
        p = pl("Playing")[0]
        line = np.build_line(p, color=False, label="Bad\r\nLabel\x0304 \u2014 x")[0]
        self.assertNotIn("\n", line)
        self.assertNotIn("\x03", line)
        self.assertIn("[Bad Label04 - x]", line)

    def test_live_backends_list(self):
        for cls in np.BACKENDS:
            try:
                b = cls()
                names = b.list_names()
            except Exception as e:
                if isinstance(e, ImportError):
                    continue
                self.fail("%s: %s" % (cls.name, e))
            for n in names:
                self.assertTrue(n.startswith(M))


class ErrorTests(unittest.TestCase):
    def setUp(self):
        self.saved = np._backend

    def tearDown(self):
        np._backend = self.saved

    def test_read_error(self):
        class Bad:
            def list_names(self):
                raise np.ReadError("busctl timed out")
        np._backend = Bad()
        line, problem = np.now_playing()
        self.assertIsNone(line)
        self.assertIn("busctl timed out", problem)


class FakeHexchat(types.ModuleType):
    EAT_ALL = 3
    PRI_HIGHEST = 127

    def __init__(self):
        super().__init__("hexchat")
        self.cmds, self.prints, self.hooks = [], [], []

    def command(self, c):
        self.cmds.append(c)

    def prnt(self, t):
        self.prints.append(t)

    def hook_command(self, name, cb, priority=0, help=None):
        self.hooks.append((name, priority))
        return len(self.hooks)


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeHexchat()
        self.saved_mod = sys.modules.get("hexchat")
        sys.modules["hexchat"] = self.fake
        spec = importlib.util.spec_from_file_location("now_playing_cmd", SCRIPT)
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        self.backend = FakeBackend({M + "winamp": pl("Playing"),
                                    M + "vlc.instance8": pl("Playing", title="Clip", ident="VLC"),
                                    M + "firefox.instance_1_2": pl("Paused", ident="Mozilla firefox")})
        self.m._backend = self.backend

    def tearDown(self):
        if self.saved_mod is None:
            sys.modules.pop("hexchat", None)
        else:
            sys.modules["hexchat"] = self.saved_mod

    def run_cmd(self, *args):
        word = [""] + list(args)
        return self.m.np_cb(word, [""] * len(word), None)

    def run_winamp(self, *args):
        word = [""] + list(args)
        return self.m.winamp_cb(word, [""] * len(word), None)

    def test_registers_np_and_winamp_high_priority(self):
        self.assertEqual(sorted(self.fake.hooks), [("NP", 127), ("WINAMP", 127)])

    def test_np_sends_colored_auto(self):
        self.assertEqual(self.run_cmd(), 3)
        self.assertEqual(len(self.fake.cmds), 1)
        self.assertTrue(self.fake.cmds[0].startswith("SAY " + HEAD_C))
        self.assertIn("Band", self.fake.cmds[0])

    def test_np_plain_sends_plain(self):
        self.run_cmd("plain")
        self.run_cmd("PLAIN")
        self.assertEqual(self.fake.cmds, ["SAY " + HEAD_P + "Band - Song [" + "\u2588" * 3 + "\u2591" * 7 + " 00:53/02:34]"] * 2)

    def test_np_player_and_plain_player(self):
        self.run_cmd("vlc")
        self.assertIn("[VLC]", self.fake.cmds[-1])
        self.assertIn("\x03", self.fake.cmds[-1])
        self.run_cmd("plain", "vlc")
        self.assertEqual(self.fake.cmds[-1], "SAY \u266b [VLC] Band - Clip [\u2588\u2588\u2588\u2591\u2591\u2591\u2591\u2591\u2591\u2591 00:53/02:34]")
        self.run_cmd("vlc", "plain")
        self.assertEqual(self.fake.cmds[-1], self.fake.cmds[-2])

    def test_np_unknown_player_local(self):
        self.run_cmd("mpv")
        self.assertEqual(self.fake.cmds, [])
        self.assertEqual(self.fake.prints[-1], "mpv is not running.")

    def test_preview_and_status_local_only(self):
        self.run_cmd("preview")
        self.run_cmd("STATUS")
        self.run_cmd("preview", "vlc")
        self.run_cmd("preview", "plain", "firefox")
        self.assertEqual(self.fake.cmds, [])
        pv = [x for x in self.fake.prints if x.startswith("[preview] ")]
        self.assertTrue(pv[0].startswith("[preview] " + HEAD_C))
        self.assertIn("[VLC]", pv[2])
        self.assertEqual(pv[3],
 "[preview] \u266b [Firefox] Band - Song [\u2588\u2588\u2588\u2591\u2591\u2591\u2591\u2591\u2591\u2591 00:53/02:34] (paused)")
        self.assertNotIn("\x03", pv[3])

    def test_list_local_only(self):
        self.run_cmd("list")
        self.run_cmd("players")
        self.assertEqual(self.fake.cmds, [])
        self.assertIn("Media players (3):", self.fake.prints)

    def test_winamp_alias_targets_winamp(self):
        self.backend.players[M + "winamp"] = pl("Paused")
        self.backend.players[M + "vlc.instance8"] = pl("Playing", title="Clip", ident="VLC")
        self.run_cmd()
        self.assertIn("[VLC]", self.fake.cmds[-1])
        self.run_winamp()
        self.assertIn("[Winamp-Linux]", self.fake.cmds[-1])
        self.assertIn("(paused)", self.fake.cmds[-1])
        self.run_winamp("plain", "preview")
        self.assertEqual(self.fake.cmds.__len__(), 2)
        self.assertTrue(self.fake.prints[-1].startswith("[preview] \u266b [Winamp-Linux]"))
        del self.backend.players[M + "winamp"]
        self.run_winamp()
        self.assertEqual(self.fake.prints[-1], "winamp is not running.")

    def test_help_local_only(self):
        self.run_cmd("help")
        self.run_winamp("help")
        self.assertEqual(self.fake.cmds, [])
        self.assertTrue(any("/np preview" in p for p in self.fake.prints))
        self.assertTrue(any("/np plain" in p for p in self.fake.prints))
        self.assertTrue(any("/np list" in p for p in self.fake.prints))
        for p in self.fake.prints:
            self.assertNotIn("\u2014", p)
            self.assertNotIn("--", p)

    def test_problem_is_local(self):
        self.backend.players.clear()
        self.run_cmd()
        self.assertEqual(self.fake.cmds, [])
        self.assertEqual(self.fake.prints[-1], "No supported media player is running.")

    def test_only_standard_hexchat_calls(self):
        with open(SCRIPT, encoding="utf-8") as f:
            src = f.read()
        import re as _re
        used = set(_re.findall(r"hexchat\.(\w+)", src))
        allowed = {"hook_command", "prnt", "command", "EAT_ALL", "PRI_HIGHEST",
                   "hook_print", "hook_server", "hook_timer", "get_info",
                   "emit_print", "unhook", "nickcmp", "EAT_NONE"}
        self.assertTrue(used <= allowed, used - allowed)




class TestWindowsGsmtc(unittest.TestCase):
    def test_windows_app_info_mapping(self):
        self.assertEqual(np.windows_app_info("SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify"),
                         ("win.spotify", "Spotify"))
        self.assertEqual(np.windows_app_info("vlc.exe"), ("win.vlc", "VLC"))
        self.assertEqual(np.windows_app_info("C:\\Program Files\\Winamp\\winamp.exe"),
                         ("win.winamp", "Winamp"))
        self.assertEqual(np.windows_app_info("chrome.exe"), ("win.chrome", "Chrome"))
        self.assertEqual(np.windows_app_info("msedge.exe"), ("win.msedge", "Edge"))
        self.assertEqual(np.windows_app_info("firefox.exe"), ("win.firefox", "Firefox"))
        self.assertEqual(np.windows_app_info("MusicBee.exe"), ("win.musicbee", "MusicBee"))
        self.assertEqual(np.windows_app_info("foobar2000.exe"), ("win.foobar2000", "foobar2000"))
        self.assertEqual(np.windows_app_info("AppleInc.AppleMusicWin_nzyj5cx40ttqa!App"),
                         ("win.apple-music", "Apple Music"))
        self.assertEqual(np.windows_app_info("Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic"),
                         ("win.windows-media-player", "Windows Media Player"))
        self.assertEqual(np.windows_app_info("CustomPlayer.exe"),
                         ("win.customplayer", "CustomPlayer"))

    def test_parse_gsmtc_json_array_and_ranking(self):
        raw = json.dumps([
            {
                "app_id": "chrome.exe",
                "status": "Playing",
                "title": "YouTube Video",
                "artist": "Channel",
                "position_us": 10000000,
                "length_us": 100000000,
            },
            {
                "app_id": "SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify",
                "status": "Playing",
                "title": "Track One",
                "artist": "Artist One",
                "album": "Album",
                "position_us": 60000000,
                "length_us": 240000000,
            },
            {
                "app_id": "winamp.exe",
                "status": "Paused",
                "title": "Winamp Song",
                "artist": "DJ",
                "position_us": 5000000,
                "length_us": 180000000,
            },
        ])
        players = np.parse_gsmtc_json(raw)
        self.assertEqual(len(players), 3)
        chosen = np.pick_player(players)
        self.assertEqual(chosen.label, "Spotify")
        line, prob = np.build_line(chosen.props, color=False, label=chosen.label)
        self.assertIsNone(prob)
        self.assertIn("[Spotify] Artist One - Track One", line)
        self.assertIn("01:00/04:00", line)
        hits = np.match_players(players, "winamp")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].label, "Winamp")
        self.assertTrue(np.is_winamp(hits[0].bus_name))
        self.assertTrue(np.is_browser(players[0].bus_name))

    def test_parse_gsmtc_json_single_dict_and_empty(self):
        raw = json.dumps({
            "app_id": "vlc.exe",
            "status": "Closed",
            "title": "Clip",
            "artist": "",
        })
        players = np.parse_gsmtc_json(raw)
        self.assertEqual(len(players), 1)
        self.assertEqual(players[0].status, "Stopped")
        self.assertEqual(np.parse_gsmtc_json(""), [])
        with self.assertRaises(np.ReadError):
            np.parse_gsmtc_json("{not json")


if __name__ == "__main__":
    unittest.main(verbosity=2)
