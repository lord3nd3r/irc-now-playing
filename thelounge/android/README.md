# Android Now Playing Bridge for The Lounge

Send what is playing on your Android phone to `thelounge-plugin-mpris-np` so `/np` works in The Lounge from any device.

The Lounge endpoint accepts a simple single-track JSON body on `POST https://your-lounge-host/_np/update` with `Authorization: Bearer <TOKEN>`:

```json
{
  "device": "android",
  "player": "Spotify",
  "artist": "Artist Name",
  "title": "Track Title",
  "album": "Album Name",
  "status": "Playing",
  "position_s": 42,
  "length_s": 210,
  "stale_seconds": 300
}
```

`position_s` / `length_s` (or `_ms` / `_us`) are optional; `status` defaults to `"Playing"`. Setting `stale_seconds` to `300` (5 minutes) keeps a song fresh between track changes when using event-driven triggers like Tasker or MacroDroid.

---

## Option A: Tasker (recommended, zero code)

1. Create a new **Profile** -> **Event** -> **System** -> **Music Track Changed**.
2. Add a Task with one action: **Net** -> **HTTP Request**:
   - **Method:** `POST`
   - **URL:** `https://your-lounge-host/_np/update`
   - **Headers:**
     ```
     Authorization: Bearer YOUR_SECRET_TOKEN
     Content-Type: application/json
     ```
   - **Body:**
     ```json
     {
       "device": "android",
       "player": "%mt_app",
       "artist": "%mt_artist",
       "title": "%mt_track",
       "album": "%mt_album",
       "status": "%mt_state",
       "length_s": %mt_duration,
       "stale_seconds": 300
     }
     ```
   *(If `%mt_state` is `playing` or `paused`, the plugin normalizes it automatically. If your Tasker version does not populate `%mt_duration`, omit the `length_s` line.)*

## Option B: MacroDroid (zero code)

1. Create a new **Macro**:
   - **Trigger:** **Device Events** -> **Music/Sound Playing** (or **Notification Received** from your music app).
   - **Action:** **Web Interactions** -> **HTTP Request**:
     - **Request Method:** `POST`
     - **URL:** `https://your-lounge-host/_np/update`
     - **Header params:** `Authorization` = `Bearer YOUR_SECRET_TOKEN`, `Content-Type` = `application/json`
     - **Content Body (Text):**
       ```json
       {
         "device": "android",
         "player": "[not_app_name]",
         "artist": "[not_text]",
         "title": "[not_title]",
         "status": "Playing",
         "stale_seconds": 300
       }
       ```

## Option C: Termux CLI (`android_np_bridge.sh`)

If you prefer a shell script:

1. Install **Termux** and **Termux:API** (from F-Droid) and grant **Notification Access** to Termux:API in Android settings.
2. In Termux:
   ```bash
   pkg install termux-api jq curl
   mkdir -p ~/.config/mpris-np
   chmod 700 ~/.config/mpris-np
   ```
3. Create `~/.config/mpris-np/config.json` (mode `600`):
   ```json
   {
     "url": "https://your-lounge-host/_np/update",
     "token": "YOUR_SECRET_TOKEN",
     "device": "android"
   }
   ```
4. Run:
   ```bash
   bash android_np_bridge.sh
   ```
