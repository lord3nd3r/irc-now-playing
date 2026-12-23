# iOS Now Playing Bridge for The Lounge (Apple Shortcuts)

Send your current Apple Music track from iPhone or iPad to `thelounge-plugin-mpris-np` using the built-in **Shortcuts** app (no third-party apps required).

## Setup (Apple Shortcuts)

1. Open the **Shortcuts** app and tap **+** to create a new shortcut named **Update Lounge NP**.
2. Add action **Get Current Song** (from the Music app).
3. Add action **Get Contents of URL**:
   - **URL:** `https://your-lounge-host/_np/update`
   - Tap the arrow to expand options:
   - **Method:** `POST`
   - **Headers:**
     - `Authorization` = `Bearer YOUR_SECRET_TOKEN`
     - `Content-Type` = `application/json`
   - **Request Body:** `JSON`
     - `device` (Text): `ios`
     - `player` (Text): `Apple Music`
     - `title` (Text): select **Current Song** -> tap it -> choose **Title**
     - `artist` (Text): select **Current Song** -> tap it -> choose **Artist**
     - `album` (Text): select **Current Song** -> tap it -> choose **Album**
     - `status` (Text): `Playing`
     - `stale_seconds` (Number): `300`

4. Run the shortcut once while a song is playing, then type `/np ios` or `/np` in The Lounge.

## Ways to trigger it quickly

- **Back Tap:** Settings -> Accessibility -> Touch -> Back Tap -> Double Tap -> **Update Lounge NP**.
- **Action Button / Lock Screen Widget / Control Center:** Bind the shortcut for one-tap updates before running `/np`.
- **Siri:** "Hey Siri, Update Lounge NP".
- **Personal Automation:** Shortcuts -> Automation -> when opening Music or connecting to Bluetooth headphones -> Run Immediately -> **Update Lounge NP**.

## Note on iOS background limits

iOS does not allow third-party apps or Shortcuts to continuously poll or listen for track-change events in the background. Because of that, iOS updates are on-demand (via Shortcut tap, Back Tap, Siri, or Automation trigger) rather than live-polled like Linux, Windows, or Android. Setting `stale_seconds` to `300` (or higher) keeps your last pushed track available in `/np` for several minutes after you trigger the shortcut.
