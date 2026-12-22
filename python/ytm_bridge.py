"""YouTube Music bridge for Lynxos Music v2.2.32.
Uses ytmusicapi to talk to YouTube Music's InnerTube API.
Called from Java via Chaquopy, exposed to JavaScript via WebView bridge.
Python-only: all music data comes through here, no JavaScript fallbacks.
"""
import json
from ytmusicapi import YTMusic

# Global instance, initialized on first use
_ytm = None

def _get_ytm():
    global _ytm
    if _ytm is None:
        # v2.2.151: steer the shared client to the US. It used to be
        # YTMusic() with no location, so no request ever carried a
        # `gl` and YouTube served its server-side guess — the root of
        # the new-releases feed skewing non-US. Every surface that
        # uses this client (search, radio, albums, artists, charts,
        # new releases) is a US user's surface, so the steering is
        # global rather than per-call.
        _ytm = YTMusic(language="en", location="US")
    return _ytm

def _track_from_song(item):
    """Convert a ytmusicapi song item to Lynxos track format."""
    if item.get("resultType") not in ("song", "video", None):
        # For watch playlist items, resultType may not be present
        pass
    # Only audio tracks, not music videos
    video_type = item.get("videoType", "")
    if video_type == "MUSIC_VIDEO_TYPE_OMV":
        return None
    artists = item.get("artists", [])
    if isinstance(artists, list) and artists:
        artist_name = artists[0].get("name", "") if isinstance(artists[0], dict) else str(artists[0])
    else:
        artist_name = str(artists) if artists else ""
    album = item.get("album", {})
    album_name = album.get("name", "") if isinstance(album, dict) else ""
    duration = item.get("duration", "") or item.get("length", "")
    thumbnails = item.get("thumbnails", []) or item.get("thumbnail", [])
    thumb_url = thumbnails[-1].get("url", "") if thumbnails else ""
    video_id = item.get("videoId", "")
    if not video_id:
        return None
    return {
        "videoId": video_id,
        "title": item.get("title", ""),
        "channel": artist_name,
        "ownerChannel": artist_name,
        "album": album_name,
        "dur": duration,
        "thumb": thumb_url,
        "art": thumb_url,
    }

def is_latin_text(s):
    """v2.2.97: English-only feed filter — True when every alphabetic
    character in the text is Latin-script (ASCII or Latin Extended, which
    covers accented letters in names like Beyoncé or Motörhead). Digits,
    spaces, punctuation and symbols are ignored. Any letter from a
    non-Latin script (Han, Hiragana, Katakana, Hangul, Arabic, Cyrillic,
    Greek, Thai, Devanagari, Hebrew, Armenian, Georgian, ...) fails.
    Latin-script non-English (Spanish, French) cannot be told apart from
    English without a language detector and passes — accepted trade-off."""
    if not s:
        return True
    for ch in str(s):
        if ch.isalpha():
            o = ord(ch)
            if o < 0x80:
                continue  # ASCII letter
            if 0x00C0 <= o <= 0x024F:
                continue  # Latin-1 Supplement + Latin Extended-A/B letters
            if 0x1E00 <= o <= 0x1EFF:
                continue  # Latin Extended Additional (e.g. Vietnamese)
            if 0x2C60 <= o <= 0x2C7F or 0xA720 <= o <= 0xA7FF or 0xAB30 <= o <= 0xAB6F:
                continue  # Latin Extended-C / -D / -E letters
            if 0xFF21 <= o <= 0xFF3A or 0xFF41 <= o <= 0xFF5A:
                continue  # Fullwidth Latin letters
            return False
    return True

def _is_latin_item(title, artist):
    """An item is kept only when BOTH its title and artist are Latin-script."""
    return is_latin_text(title) and is_latin_text(artist)

def search_songs(query, max_results=20):
    """Search YouTube Music for songs. Returns JSON array of tracks."""
    try:
        ytm = _get_ytm()
        results = ytm.search(query, filter="songs", limit=max_results)
        tracks = []
        for item in results:
            t = _track_from_song(item)
            if t:
                tracks.append(t)
        return json.dumps(tracks)
    except Exception as e:
        return json.dumps({"error": str(e)})

def get_song(video_id):
    """Get song details by video ID. Returns JSON object."""
    try:
        ytm = _get_ytm()
        song = ytm.get_song(videoId=video_id)
        details = song.get("videoDetails", {})
        thumbs = details.get("thumbnail", {}).get("thumbnails", [])
        thumb = thumbs[-1].get("url", "") if thumbs else ""
        return json.dumps({
            "videoId": video_id,
            "title": details.get("title", ""),
            "channel": details.get("author", ""),
            "thumb": thumb,
            "art": thumb,
        })
    except Exception as e:
        return json.dumps({"error": str(e)})

def get_radio(video_id, limit=50):
    """Get radio queue for a video. Returns JSON array of tracks."""
    try:
        ytm = _get_ytm()
        playlist = ytm.get_watch_playlist(videoId=video_id, limit=limit)
        tracks = []
        for item in playlist.get("tracks", []):
            t = _track_from_song(item)
            if t:
                tracks.append(t)
        return json.dumps(tracks)
    except Exception as e:
        return json.dumps({"error": str(e)})

def get_artist_top_songs(artist_id, limit=20):
    """Get top songs for an artist. Returns JSON array."""
    try:
        ytm = _get_ytm()
        artist = ytm.get_artist(artist_id)
        songs = artist.get("songs", {}).get("results", [])[:limit]
        tracks = []
        for item in songs:
            t = _track_from_song(item)
            if t:
                tracks.append(t)
        return json.dumps(tracks)
    except Exception as e:
        return json.dumps({"error": str(e)})

def get_artist_info(artist_id):
    """Get artist bio, image, and details. Returns JSON object."""
    try:
        ytm = _get_ytm()
        artist = ytm.get_artist(artist_id)
        thumbnails = artist.get("thumbnails", [])
        thumb_url = thumbnails[-1].get("url", "") if thumbnails else ""
        description = artist.get("description", "")
        return json.dumps({
            "name": artist.get("name", ""),
            "description": description,
            "thumb": thumb_url,
            "browseId": artist_id,
        })
    except Exception as e:
        return json.dumps({"error": str(e)})

def get_artist_albums(artist_id):
    """Get ALL albums and singles from the artist's page. Returns JSON object with albums and singles arrays."""
    try:
        ytm = _get_ytm()
        artist = ytm.get_artist(artist_id)
        albums = []
        singles = []
        # Albums section - try to get full list via browse
        albums_data = artist.get("albums", {})
        for item in albums_data.get("results", []):
            thumbnails = item.get("thumbnails", [])
            thumb_url = thumbnails[-1].get("url", "") if thumbnails else ""
            albums.append({
                "browseId": item.get("browseId", ""),
                "title": item.get("title", ""),
                "year": item.get("year", ""),
                "thumb": thumb_url,
            })
        # v2.2.52: Try to fetch more albums via the browse endpoint if available
        try:
            abid = albums_data.get("browseId", "")
            aparams = albums_data.get("params", "")
            if abid and aparams:
                more = ytm.get_artist_albums(abid, aparams)
                for item in more if isinstance(more, list) else []:
                    thumbnails = item.get("thumbnails", [])
                    thumb_url = thumbnails[-1].get("url", "") if thumbnails else ""
                    bid = item.get("browseId", "")
                    # Deduplicate
                    if bid and not any(a.get("browseId") == bid for a in albums):
                        albums.append({
                            "browseId": bid,
                            "title": item.get("title", ""),
                            "year": item.get("year", ""),
                            "thumb": thumb_url,
                        })
        except Exception:
            pass
        # Singles section
        singles_data = artist.get("singles", {})
        for item in singles_data.get("results", []):
            thumbnails = item.get("thumbnails", [])
            thumb_url = thumbnails[-1].get("url", "") if thumbnails else ""
            singles.append({
                "browseId": item.get("browseId", ""),
                "title": item.get("title", ""),
                "year": item.get("year", ""),
                "thumb": thumb_url,
            })
        # v2.2.52: Try to fetch more singles too
        try:
            sbid = singles_data.get("browseId", "")
            sparams = singles_data.get("params", "")
            if sbid and sparams:
                more = ytm.get_artist_albums(sbid, sparams)
                for item in more if isinstance(more, list) else []:
                    thumbnails = item.get("thumbnails", [])
                    thumb_url = thumbnails[-1].get("url", "") if thumbnails else ""
                    bid = item.get("browseId", "")
                    if bid and not any(s.get("browseId") == bid for s in singles):
                        singles.append({
                            "browseId": bid,
                            "title": item.get("title", ""),
                            "year": item.get("year", ""),
                            "thumb": thumb_url,
                        })
        except Exception:
            pass
        return json.dumps({"albums": albums, "singles": singles})
    except Exception as e:
        return json.dumps({"error": str(e)})

def search_artists(query, limit=10):
    """Search for artists. Returns JSON array."""
    try:
        ytm = _get_ytm()
        results = ytm.search(query, filter="artists", limit=limit)
        artists = []
        for item in results:
            thumbnails = item.get("thumbnails", [])
            thumb_url = thumbnails[-1].get("url", "") if thumbnails else ""
            artists.append({
                "browseId": item.get("browseId", ""),
                "name": item.get("artist", ""),
                "thumb": thumb_url,
            })
        return json.dumps(artists)
    except Exception as e:
        return json.dumps({"error": str(e)})

def get_mood_genre_categories():
    """Get YouTube Music mood/genre categories. Returns JSON."""
    try:
        ytm = _get_ytm()
        result = ytm.get_mood_categories()
        return json.dumps(result)
    except Exception as e:
        return json.dumps({"error": str(e)})

def get_mood_playlists(params, limit=50):
    """Get playlists for a mood/genre params. Returns JSON array of tracks."""
    try:
        ytm = _get_ytm()
        result = ytm.get_mood_playlists(params)
        tracks = []
        # get_mood_playlists returns playlists, need to get tracks from each
        for pl in result[:5]:  # Top 5 playlists for the genre
            playlist_id = pl.get("playlistId", "")
            if not playlist_id:
                continue
            try:
                playlist = ytm.get_playlist(playlist_id, limit=limit//5)
                for item in playlist.get("tracks", []):
                    t = _track_from_song(item)
                    if t:
                        tracks.append(t)
                        if len(tracks) >= limit:
                            break
            except:
                continue
            if len(tracks) >= limit:
                break
        return json.dumps(tracks)
    except Exception as e:
        return json.dumps({"error": str(e)})

# v2.2.150: event state from the most recent authed call. The page
# drains it through take_token_event() after each import/connect
# call and writes what it carries into the Playback log. v2.2.152:
# the channel now carries the OAuth connection's outcomes and raw
# error text (see _stash_import_error) — the Supabase session
# rotation it used to ferry is retired with the borrowed-token
# import path below.
_last_token_event = None

def _stash_token_event(ev):
    global _last_token_event
    _last_token_event = ev
    try:
        print("ytm-auth: " + json.dumps(ev))
    except Exception:
        pass

def take_token_event():
    """Return (and clear) the token event from the last authed call."""
    global _last_token_event
    ev = _last_token_event
    _last_token_event = None
    return json.dumps(ev or {})

# ------------------------------------------------------------------
# v2.2.152: the app's OWN YouTube Music connection — ytmusicapi's
# OAuth device-code flow (OAUTH_CUSTOM_CLIENT), replacing the
# borrowed Supabase provider token for imports. Device evidence
# (v2.2.151): the borrowed token, though fresh, was answered with
# "Request had insufficient authentication scopes" / HTTP 403 —
# the Supabase sign-in never grants the scope YouTube's library
# endpoints demand, so no presentation fix could save that path.
# The device flow mints a token whose ONLY scope is
# https://www.googleapis.com/auth/youtube, issued to the app's own
# OAuth client, and ytmusicapi refreshes it itself thereafter.
#
# The OAuth client id/secret below are PLACEHOLDERS in the repo.
# build-apk.yml replaces them at build time from the repo's
# YTM_OAUTH_CLIENT_ID / YTM_OAUTH_CLIENT_SECRET GitHub secrets and
# fails the build if they are missing or a placeholder survives —
# the same injection pattern Lynxos Retro uses for its Drive
# client. (For TV / limited-input clients the secret is an
# install-time value, not a confidential one; it still never
# appears in the repo or in any log.)
YTM_OAUTH_CLIENT_ID = "__YTM_OAUTH_CLIENT_ID__"
YTM_OAUTH_CLIENT_SECRET = "__YTM_OAUTH_CLIENT_SECRET__"

# Where the OAuth token JSON lives. Java sets this once per
# process from the app's private files dir (YTMusicBridge.
# ensurePython -> set_storage_dir), so the token sits in storage
# only this app can read, survives restarts, and is INDEPENDENT of
# the Supabase session: signing out of the app does not disconnect
# YouTube Music, and the connection outlives any Supabase token.
_storage_dir = None

# The connected client, built lazily from the token file and
# cached; disconnect/connect-success clear it.
_ytm_oauth = None

# The in-flight device flow: {"device_code", "user_code",
# "verification_url", "expires_at"}. v2.2.154: the moment a flow
# is created it is also persisted to ytm_flow.json in the storage
# dir (see _persist_flow), because on Justin's phone Android
# kills the WebView renderer while the app sits backgrounded on
# the approval page — the page that owned the flow dies with it,
# and a flow held only in memory (this variable, or the page's)
# orphans the approval: the user approves, comes back, and the
# app has forgotten the handshake. On disk, whichever page or
# process comes back to life can pick the flow up and finish it.
_pending_flow = None

def _flow_path():
    if not _storage_dir:
        return None
    import os
    return os.path.join(_storage_dir, "ytm_flow.json")

def _persist_flow():
    """Write the pending flow to disk. Best-effort: a failed
    write only loses the crash-survival property, never the
    flow itself."""
    p = _flow_path()
    if not p or not _pending_flow:
        return
    try:
        with open(p, "w", encoding="utf-8") as f:
            json.dump(_pending_flow, f)
    except Exception:
        pass

def _clear_flow_file():
    p = _flow_path()
    if not p:
        return
    try:
        import os
        os.remove(p)
    except Exception:
        pass

def _drop_flow():
    """End the pending flow everywhere: memory and disk."""
    global _pending_flow
    _pending_flow = None
    _clear_flow_file()

def _restore_flow():
    """Reload a persisted flow into memory (a fresh process, or
    a page rebuilt after its window died, asks for status/poll
    with _pending_flow empty). Shape-checked only; the caller
    (_live_flow / ytm_connect_poll) owns the expiry check, so an
    expired file is dropped there and never resurrects."""
    global _pending_flow
    if _pending_flow is not None:
        return
    p = _flow_path()
    if not p:
        return
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
        if not data.get("device_code"):
            return
        _pending_flow = {
            "device_code": data.get("device_code", ""),
            "user_code": data.get("user_code", ""),
            "verification_url": data.get("verification_url", ""),
            "expires_at": float(data.get("expires_at", 0)),
        }
    except Exception:
        _pending_flow = None

def _live_flow():
    """The pending flow if it is still within its lifetime,
    restoring it from disk first if this process never held it.
    An expired flow — in memory or restored — is dropped from
    both and reported as no flow."""
    global _pending_flow
    import time
    if _pending_flow is None:
        _restore_flow()
    if _pending_flow is None:
        return None
    if time.time() > _pending_flow["expires_at"]:
        _drop_flow()
        return None
    return _pending_flow

def set_storage_dir(path):
    """Called by the Java bridge with the app's files dir."""
    global _storage_dir
    if path:
        _storage_dir = path

def _token_path():
    if not _storage_dir:
        return None
    import os
    return os.path.join(_storage_dir, "ytm_oauth.json")

def _oauth_configured():
    """True when the build carries a real OAuth client (the
    placeholders were replaced at build time)."""
    return bool(YTM_OAUTH_CLIENT_ID) and not YTM_OAUTH_CLIENT_ID.startswith("__") \
        and bool(YTM_OAUTH_CLIENT_SECRET) and not YTM_OAUTH_CLIENT_SECRET.startswith("__")

def _oauth_credentials():
    """The library's own credential handler for the app's client —
    it owns the device-code request, the token exchange, and
    refresh (ytmusicapi.auth.oauth.OAuthCredentials)."""
    from ytmusicapi.auth.oauth import OAuthCredentials
    return OAuthCredentials(client_id=YTM_OAUTH_CLIENT_ID,
                            client_secret=YTM_OAUTH_CLIENT_SECRET)

def _token_file_ok():
    """True when a stored OAuth token with every member the
    library's OAuth mode requires is on disk."""
    p = _token_path()
    if not p:
        return False
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
        return all(data.get(k) for k in
                   ("access_token", "refresh_token", "scope", "token_type"))
    except Exception:
        return False

def ytm_connect_status():
    """{"connected": bool, "configured": bool} — a purely local
    check (file presence + shape); no network. v2.2.154: while a
    device flow is still pending, the reply also carries
    "pending": true plus the flow's user_code and
    verification_url, so a page that was rebuilt while the user
    was over in the browser can restore the waiting state and
    resume polling (the existing fields are unchanged)."""
    out = {"connected": _token_file_ok(),
           "configured": _oauth_configured()}
    if not out["connected"]:
        flow = _live_flow()
        if flow:
            out["pending"] = True
            out["user_code"] = flow.get("user_code", "")
            out["verification_url"] = flow.get("verification_url", "")
    return json.dumps(out)

def ytm_connect_start():
    """Step 1 of the device flow: ask Google (through the library's
    credentials) for a user code. Returns the code and the
    verification URL for the page to display; the device code
    itself stays here as the polling handle."""
    global _pending_flow
    import time
    try:
        if not _oauth_configured():
            return json.dumps({"status": "error", "error": "not_configured"})
        if _token_file_ok():
            # A stored connection supersedes any flow still
            # lying around; forget the flow everywhere.
            _drop_flow()
            return json.dumps({"status": "connected"})
        code = _oauth_credentials().get_code()
        # Same consent URL shape the library's own prompt builds.
        url = code.get("verification_url", "") + "?user_code=" + code.get("user_code", "")
        _pending_flow = {
            "device_code": code.get("device_code", ""),
            "user_code": code.get("user_code", ""),
            "verification_url": url,
            "expires_at": time.time() + float(code.get("expires_in", 1800)),
        }
        # v2.2.154: persist before returning, so the flow
        # survives the window death this handshake provokes
        # (the user leaves for the browser; Android may kill
        # the renderer while the app is backgrounded).
        _persist_flow()
        return json.dumps({"status": "code",
                           "user_code": code.get("user_code", ""),
                           "verification_url": url,
                           "expires_in": code.get("expires_in", 1800)})
    except Exception as e:
        _stash_import_error("ytm connect start: " + str(e))
        return json.dumps({"status": "error", "error": str(e)})

def ytm_connect_poll():
    """Step 2: one poll of the token endpoint for the pending
    device code. States: pending (keep waiting), connected (token
    stored), denied, expired, error (real text attached). The page
    polls this every few seconds while it shows the code."""
    global _pending_flow, _ytm_oauth
    import time
    try:
        if _token_file_ok():
            return json.dumps({"status": "connected"})
        if _pending_flow is None:
            # v2.2.154: this process may never have held the
            # flow (the window/process that started it died
            # while the user was approving) — pick it up from
            # disk before declaring there is none.
            _restore_flow()
        if not _pending_flow:
            return json.dumps({"status": "none"})
        if time.time() > _pending_flow["expires_at"]:
            _drop_flow()
            return json.dumps({"status": "expired"})
        raw = _oauth_credentials().token_from_code(_pending_flow["device_code"])
        if raw.get("access_token"):
            # Build the library's RefreshingToken exactly the way
            # its own prompt_for_token does, then point its local
            # cache at the token file: the setter writes the file,
            # and every later refresh rewrites it automatically.
            from pathlib import Path
            from ytmusicapi.auth.oauth import RefreshingToken
            tok = RefreshingToken(
                credentials=_oauth_credentials(),
                access_token=raw["access_token"],
                refresh_token=raw["refresh_token"],
                scope=raw["scope"],
                token_type=raw["token_type"],
                expires_in=raw.get("refresh_token_expires_in", raw["expires_in"]),
            )
            tok.update(raw)
            tok.local_cache = Path(_token_path())
            _drop_flow()
            _ytm_oauth = None
            _stash_token_event({"event": "connected"})
            return json.dumps({"status": "connected"})
        err = raw.get("error") or ""
        if err == "authorization_pending":
            return json.dumps({"status": "pending"})
        if err == "slow_down":
            return json.dumps({"status": "pending", "slow_down": True})
        if err == "access_denied":
            _drop_flow()
            _stash_token_event({"event": "connect_denied"})
            return json.dumps({"status": "denied"})
        if err == "expired_token":
            _drop_flow()
            return json.dumps({"status": "expired"})
        if err:
            detail = err
            if raw.get("error_description"):
                detail += ": " + str(raw["error_description"])
            _stash_import_error("ytm connect poll: " + detail)
            return json.dumps({"status": "error", "error": detail})
        _stash_import_error("ytm connect poll: unexpected token response")
        return json.dumps({"status": "error", "error": "unexpected token response"})
    except Exception as e:
        _stash_import_error("ytm connect poll: " + str(e))
        return json.dumps({"status": "error", "error": str(e)})

def ytm_disconnect():
    """Forget the connection: delete the token file and drop the
    cached client and any pending flow (memory and disk)."""
    global _pending_flow, _ytm_oauth
    import os
    _drop_flow()
    _ytm_oauth = None
    p = _token_path()
    if p:
        try:
            os.remove(p)
        except Exception:
            pass
    _stash_token_event({"event": "disconnected"})
    return json.dumps({"status": "disconnected"})

def _get_ytm_oauth():
    """The connected client, built the library's supported OAuth
    way: the token FILE PATH as `auth` plus the app's credentials.
    Handing the library the path (not the dict) is what makes its
    RefreshingToken treat the file as its local cache, so access
    tokens refresh — and the refreshed values are written back —
    entirely inside the library, with no app code in the loop.
    US-steered like the shared anonymous client.
    v2.2.155: the import getters no longer call this — InnerTube
    is closed to this token (see the Data API note at
    get_ytm_liked). Retained as the library's supported OAuth
    client construction; the connect flow's own token handling
    above does not depend on it."""
    global _ytm_oauth
    if _ytm_oauth is None:
        if not _token_file_ok():
            raise Exception("YouTube Music is not connected")
        _ytm_oauth = YTMusic(auth=_token_path(),
                             oauth_credentials=_oauth_credentials(),
                             language="en", location="US")
    return _ytm_oauth

def _stash_import_error(text):
    """v2.2.151: attach the raw authed-call error to the pending
    token event, so the page's existing drain (take_token_event ->
    diagEvent) writes the REAL exception text into the Playback
    log. Until now the bridge's error string was mapped by the
    page into one of three canned lines and the original was
    discarded — an AttributeError in the bridge read on screen as
    "check your connection"."""
    global _last_token_event
    text = str(text or "")[:300]
    if isinstance(_last_token_event, dict):
        _last_token_event["import_error"] = text
    else:
        _last_token_event = {"event": "", "import_error": text}
    try:
        print("ytm-import-error: " + text)
    except Exception:
        pass

# ------------------------------------------------------------------
# v2.2.155: the import spends the connection's token on the
# official YouTube Data API v3, NOT on InnerTube. Diagnosis
# (music-v22154-scratch/IMPORT400.md): since 2025-08-29 YouTube's
# InnerTube API rejects OAuth tokens issued to TV / limited-input
# clients — the only client type with a device-code grant — on
# every endpoint, with HTTP 400 "Request contains an invalid
# argument." The token's only scope IS the Data API scope, the
# project already has YouTube Data API v3 enabled, and Data API
# endpoints take a plain Bearer with no client-context binding.
# The connect flow above is untouched; only these getters changed.
# Data API v3 has NO watch-history endpoint, so history is out of
# the import entirely (get_ytm_history below).
_DATA_API_BASE = "https://www.googleapis.com/youtube/v3"

def _oauth_token():
    """The stored connection as the library's own RefreshingToken,
    loaded from the token file with the file as its local cache —
    the same construction YTMusic itself uses — so an expiring
    access token refreshes through the app's OAuthCredentials and
    the refreshed values are written back to the file by the
    library, exactly as before."""
    if not _token_file_ok():
        raise Exception("YouTube Music is not connected")
    from pathlib import Path
    from ytmusicapi.auth.oauth import RefreshingToken
    from ytmusicapi.auth.oauth.token import Token
    with open(_token_path(), encoding="utf-8") as f:
        data = json.load(f)
    kwargs = {k: data[k] for k in Token.members() if k in data}
    return RefreshingToken(credentials=_oauth_credentials(),
                           _local_cache=Path(_token_path()), **kwargs)

def _data_error_text(resp):
    """The server's real error text for a failed Data API call,
    in the "Server returned HTTP ..." shape the Playback log
    already carries for this app."""
    msg = ""
    try:
        err = (resp.json() or {}).get("error") or {}
        msg = str(err.get("message") or "")
    except Exception:
        msg = ""
    if not msg:
        msg = (getattr(resp, "reason", "") or "").strip()
    return "Server returned HTTP %d: %s" % (resp.status_code, msg or "Unknown error")

def _force_refresh(tok):
    """One explicit refresh through the library's credentials
    (the 401 path): exchange the stored refresh token, update the
    token in place, and write the result back to the token file.
    Returns the new access token; raises with the server's real
    text when the refresh itself is refused."""
    fresh = _oauth_credentials().refresh_token(tok.refresh_token)
    if not isinstance(fresh, dict) or not fresh.get("access_token"):
        detail = ""
        if isinstance(fresh, dict):
            detail = str(fresh.get("error") or "")
            if fresh.get("error_description"):
                detail += ": " + str(fresh["error_description"])
        raise Exception("token refresh failed" + (": " + detail if detail else ""))
    tok.update(fresh)
    tok.store_token()
    return tok.access_token

def _data_get(tok, path, params):
    """One Data API v3 GET with the connection's bearer. On a 401
    the token is refreshed ONCE (via the library) and the call
    retried ONCE; any other failure — or a second 401 — raises
    with the server's real error text."""
    import requests
    access = tok.access_token
    refreshed = False
    while True:
        resp = requests.get(_DATA_API_BASE + path, params=params,
                            headers={"Authorization": "Bearer " + access},
                            timeout=30)
        if resp.status_code == 401 and not refreshed:
            refreshed = True
            access = _force_refresh(tok)
            continue
        if resp.status_code != 200:
            raise Exception(_data_error_text(resp))
        return resp.json() or {}

def _data_items(tok, path, params, limit):
    """Page a Data API list endpoint (maxResults=50, pageToken
    threaded) until it runs out or `limit` items are in hand."""
    items = []
    page = None
    while True:
        p = dict(params)
        p["maxResults"] = 50
        if page:
            p["pageToken"] = page
        data = _data_get(tok, path, p)
        items.extend(data.get("items", []) or [])
        if limit and len(items) >= limit:
            break
        page = data.get("nextPageToken")
        if not page:
            break
    return items

def _data_thumb(thumbs):
    """Best thumbnail URL from a Data API thumbnails dict
    (largest first)."""
    if not isinstance(thumbs, dict):
        return ""
    for key in ("maxres", "standard", "high", "medium", "default"):
        t = thumbs.get(key)
        if isinstance(t, dict) and t.get("url"):
            return t["url"]
    return ""

def _track_from_data_item(item):
    """Map one Data API playlistItems resource into the bridge's
    track dict shape (the same keys _track_from_song produces).
    Items with no video id (deleted/private uploads surface this
    way) are dropped. Data API playlistItems carries no duration,
    so "dur" is empty — the page treats it as display-only."""
    snip = item.get("snippet") or {}
    cd = item.get("contentDetails") or {}
    video_id = cd.get("videoId") or (snip.get("resourceId") or {}).get("videoId") or ""
    if not video_id:
        return None
    thumb = _data_thumb(snip.get("thumbnails"))
    channel = snip.get("videoOwnerChannelTitle") or ""
    return {
        "videoId": video_id,
        "title": snip.get("title", ""),
        "channel": channel,
        "ownerChannel": channel,
        "album": "",
        "dur": "",
        "thumb": thumb,
        "art": thumb,
    }

def get_ytm_liked(limit=100):
    """Get the user's liked songs via the official YouTube Data
    API v3 (v2.2.155), spending the app's own OAuth connection —
    channels?mine=true gives the channel's likes playlist, and
    playlistItems pages through it. (This is liked *videos*: the
    Data API has no music-only likes list, so the list can hold
    non-music likes the InnerTube "LM" list never showed; the
    page's own filtering experience applies.) When not connected
    this returns the not-connected error — the page checks the
    connection first and says "Connect YouTube Music first", so
    this text is a backstop, and it still lands in the Playback
    log via the stash."""
    try:
        tok = _oauth_token()
        chan = _data_get(tok, "/channels", {"mine": "true", "part": "contentDetails"})
        chan_items = chan.get("items", []) or []
        likes_id = ""
        if chan_items:
            likes_id = ((chan_items[0].get("contentDetails") or {})
                        .get("relatedPlaylists") or {}).get("likes") or ""
        if not likes_id:
            raise Exception("YouTube returned no likes playlist for this channel")
        items = _data_items(tok, "/playlistItems",
                            {"playlistId": likes_id, "part": "snippet,contentDetails"},
                            limit)
        tracks = []
        for item in items:
            t = _track_from_data_item(item)
            if t:
                tracks.append(t)
            if limit and len(tracks) >= limit:
                break
        return json.dumps(tracks)
    except Exception as e:
        _stash_import_error(str(e))
        return json.dumps({"error": str(e)})

def get_ytm_playlists(limit=50):
    """Get the user's playlists via the Data API (v2.2.155), each
    WITH its songs: playlists?mine=true (paged, up to `limit`
    playlists), then playlistItems for each one, so the import
    actually brings the playlists' contents. The reply keeps the
    existing playlist dict shape (playlistId/title/thumb/count)
    and adds "tracks" (track dicts, as in get_ytm_liked). Items
    per playlist are safety-capped at 1000 so one huge playlist
    cannot run the import (and the API quota) away."""
    try:
        tok = _oauth_token()
        pls = _data_items(tok, "/playlists",
                          {"mine": "true", "part": "snippet,contentDetails"},
                          limit)
        out = []
        for p in pls[:limit]:
            snip = p.get("snippet") or {}
            cd = p.get("contentDetails") or {}
            pid = p.get("id", "")
            tracks = []
            if pid:
                items = _data_items(tok, "/playlistItems",
                                    {"playlistId": pid, "part": "snippet,contentDetails"},
                                    1000)
                for item in items:
                    t = _track_from_data_item(item)
                    if t:
                        tracks.append(t)
            out.append({
                "playlistId": pid,
                "title": snip.get("title", ""),
                "thumb": _data_thumb(snip.get("thumbnails")),
                "count": cd.get("itemCount", ""),
                "tracks": tracks,
            })
        return json.dumps(out)
    except Exception as e:
        _stash_import_error(str(e))
        return json.dumps({"error": str(e)})

def get_ytm_history():
    """Watch history is NOT part of the import anymore (v2.2.155):
    the official Data API has no watch-history endpoint, and the
    InnerTube path it used to take is closed to this token (see
    the note above). Kept as a bridge function so the Java method
    that calls it stays harmless: not connected reports the
    not-connected error as before; connected returns a clean
    empty list and makes no request. The page no longer calls
    this at all."""
    try:
        if not _token_file_ok():
            raise Exception("YouTube Music is not connected")
        return json.dumps([])
    except Exception as e:
        _stash_import_error(str(e))
        return json.dumps({"error": str(e)})

def get_charts(country="US", limit=50):
    """Get charts (top singles/trending). Returns JSON.
    v2.2.70: YouTube removed the songs list from charts - now pulls
    tracks from a charts playlist instead.
    v2.2.88: the old code grabbed the first "trending" playlist, which is now
    "Trending 20" (20 tracks max) - the shelf looked short. Prefer the
    "Top 100 Music Videos" playlist (100 tracks) instead; fall back to the
    old first-trending-match only if the Top 100 entry is absent."""
    try:
        ytm = _get_ytm()
        charts = ytm.get_charts(country=country)
        tracks = []
        # Prefer the Top 100 playlist; fall back to the first trending match.
        videos = charts.get("videos", []) or []
        chart_id = None
        for v in videos:
            title = (v.get("title") or "").lower()
            if "top 100" in title:
                chart_id = v.get("playlistId")
                break
        if not chart_id:
            for v in videos:
                title = (v.get("title") or "").lower()
                if "trending" in title:
                    chart_id = v.get("playlistId")
                    break
        if chart_id:
            pl = ytm.get_playlist(chart_id, limit=limit)
            for item in pl.get("tracks", [])[:limit]:
                artists = item.get("artists", [])
                artist = artists[0].get("name", "") if artists else ""
                thumbs = item.get("thumbnails", [])
                thumb = thumbs[-1].get("url", "") if thumbs else ""
                t = {
                    "videoId": item.get("videoId", ""),
                    "title": item.get("title", ""),
                    "channel": artist,
                    "ownerChannel": artist,
                    "thumb": thumb,
                    "art": thumb,
                }
                if t["title"] and t["videoId"]:
                    tracks.append(t)
        return json.dumps(tracks)
    except Exception as e:
        return json.dumps({"error": str(e)})

def search_albums(query, limit=20):
    """Search for albums. Returns JSON array."""
    try:
        ytm = _get_ytm()
        results = ytm.search(query, filter="albums", limit=limit)
        albums = []
        for item in results:
            thumbnails = item.get("thumbnails", [])
            thumb_url = thumbnails[-1].get("url", "") if thumbnails else ""
            artists = item.get("artists", [])
            artist_name = artists[0].get("name", "") if artists else ""
            albums.append({
                "browseId": item.get("browseId", ""),
                "title": item.get("title", ""),
                "artist": artist_name,
                "year": item.get("year", ""),
                "thumb": thumb_url,
            })
        return json.dumps(albums)
    except Exception as e:
        return json.dumps({"error": str(e)})

def find_album_browse_id(album_name, artist_name=""):
    """Find album browseId by searching. Returns JSON with browseId or error."""
    try:
        ytm = _get_ytm()
        # v2.2.57: Try multiple search strategies
        queries = []
        if artist_name:
            queries.append(artist_name + " " + album_name)
        queries.append(album_name)
        
        for query in queries:
            try:
                # Try with albums filter first
                results = ytm.search(query, filter="albums", limit=10)
                for r in results:
                    rtitle = r.get("title", "").lower()
                    aname = album_name.lower()
                    # Fuzzy match
                    if aname in rtitle or rtitle in aname:
                        bid = r.get("browseId", "")
                        if bid:
                            return json.dumps({"browseId": bid})
                # If no fuzzy match, try first result
                if results:
                    bid = results[0].get("browseId", "")
                    if bid:
                        return json.dumps({"browseId": bid})
            except Exception:
                continue
            # Try without filter as fallback
            try:
                results = ytm.search(query, limit=10)
                for r in results:
                    if r.get("resultType") in ("album", "single"):
                        rtitle = r.get("title", "").lower()
                        aname = album_name.lower()
                        if aname in rtitle or rtitle in aname:
                            bid = r.get("browseId", "")
                            if bid:
                                return json.dumps({"browseId": bid})
            except Exception:
                continue
        return json.dumps({"error": "Not found: " + album_name})
    except Exception as e:
        return json.dumps({"error": str(e)})

def get_album(browse_id, limit=50):
    """Get album tracks. Returns JSON array."""
    try:
        ytm = _get_ytm()
        album = ytm.get_album(browse_id)
        album_title = album.get("title", "")
        # Get artist name from album info
        artists = album.get("artists", [])
        artist_name = artists[0].get("name", "") if artists else ""
        # v2.2.51: Get album art for tracks
        athumbs = album.get("thumbnails", [])
        album_thumb = athumbs[-1].get("url", "") if athumbs else ""
        tracks = []
        for item in album.get("tracks", [])[:limit]:
            t = _track_from_song(item)
            if t:
                t["album"] = album_title
                # Fill in artist if missing
                if not t.get("channel") and artist_name:
                    t["channel"] = artist_name
                    t["ownerChannel"] = artist_name
                # v2.2.51: Use album art if track has no thumb
                if not t.get("thumb") and album_thumb:
                    t["thumb"] = album_thumb
                    t["art"] = album_thumb
                tracks.append(t)
            else:
                # v2.2.50: Fallback - try to construct track manually if _track_from_song failed
                video_id = item.get("videoId", "")
                if video_id:
                    tracks.append({
                        "videoId": video_id,
                        "title": item.get("title", ""),
                        "channel": artist_name,
                        "ownerChannel": artist_name,
                        "album": album_title,
                        "dur": item.get("duration", "") or item.get("length", ""),
                        "thumb": album_thumb,
                        "art": album_thumb,
                    })
        return json.dumps(tracks)
    except Exception as e:
        return json.dumps({"error": str(e)})

def _pick_capped_audio_url(info, cap_kbps=160):
    """v2.2.105: pick an audio-only format URL under the cap —
    the highest abr at or under cap_kbps (default 160), else the lowest
    abr available, else the first audio-only format (the pre-cap
    behavior). The heaviest stream starved the player on his ~35 KB/s
    connection. v2.2.129: cap_kbps is the session cap (160, or 70 after
    a stall downgrade). Returns '' when no audio-only format carries
    a URL."""
    audio = []
    for f in info.get('formats', []) or []:
        if f.get('acodec') != 'none' and f.get('vcodec') == 'none':
            if f.get('url', ''):
                audio.append(f)
    if not audio:
        return ''
    known = [f for f in audio if f.get('abr')]
    if known:
        under = [f for f in known if f['abr'] <= cap_kbps]
        pick = max(under, key=lambda f: f['abr']) if under else min(known, key=lambda f: f['abr'])
        return pick.get('url', '')
    return audio[0].get('url', '')

def get_stream_url(video_id, cap_kbps=160):
    """Get playable audio stream URL for a video ID using yt-dlp.
    Returns JSON with url or error. This is the fallback when NewPipe fails."""
    try:
        import yt_dlp
        url = "https://www.youtube.com/watch?v=" + video_id
        ydl_opts = {
            # v2.2.105: capped audio (see _pick_capped_audio_url) — the
            # heaviest stream starved the player on his connection.
            # v2.2.106: the trailing muxed "best" cascade is DELETED —
            # that fallback is a video-bearing format, and on his
            # device it is the prime suspect for the Z-Ro album's
            # stalls. Audio-only or this attempt fails cleanly.
            'format': f'bestaudio[abr<={cap_kbps}]/bestaudio',
            'quiet': True,
            'no_warnings': True,
            'extract_flat': False,
            'noplaylist': True,
            # v2.2.98: was missing here (get_playable_stream has it) — an
            # unbounded socket could hang this path forever.
            'socket_timeout': 10,
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            # Get the best audio URL
            stream_url = info.get('url', '')
            if not stream_url:
                # Try formats list (same ~96 kbps cap as the selector).
                # v2.2.106: the old last-ditch first-format grab is
                # deleted — it could hand back ANY format in list
                # order, including video. No audio-only URL means this
                # attempt fails and the caller's machinery moves on.
                stream_url = _pick_capped_audio_url(info, cap_kbps)
            if stream_url:
                return json.dumps({"url": stream_url})
            else:
                return json.dumps({"error": "No stream URL found"})
    except Exception as e:
        return json.dumps({"error": str(e)})

def get_album_info(browse_id):
    """Get album metadata (title, artist, artistId, year, thumb). Returns JSON object."""
    try:
        ytm = _get_ytm()
        album = ytm.get_album(browse_id)
        artists = album.get("artists", [])
        artist = artists[0] if artists else {}
        thumbs = album.get("thumbnails", [])
        thumb_url = thumbs[-1].get("url", "") if thumbs else ""
        return json.dumps({
            "title": album.get("title", ""),
            "artist": artist.get("name", "") if isinstance(artist, dict) else "",
            "artistId": artist.get("id", "") if isinstance(artist, dict) else "",
            "year": str(album.get("year", "") or ""),
            "type": album.get("type", ""),
            "thumb": thumb_url,
            "browseId": browse_id,
            # v2.2.84: album description for the album page ("...More" expander).
            # ytmusicapi's get_album() carries this (e.g. "Dead Reflection is the
            # ninth studio album by the Canadian post-hardcore band ...").
            "description": album.get("description", "") or "",
        })
    except Exception as e:
        return json.dumps({"error": str(e)})

def _nr_item(item, require_mpre=True):
    """Convert one raw feed item (explore / home-row / search shape)
    to the typed new-releases dict, or None when it can't be used."""
    browse_id = item.get("browseId", "") or ""
    if not browse_id:
        return None
    if require_mpre and not browse_id.startswith("MPRE"):
        return None
    thumbnails = item.get("thumbnails", []) or []
    thumb_url = thumbnails[-1].get("url", "") if thumbnails else ""
    artists = item.get("artists", []) or []
    artist_name = ""
    if artists and isinstance(artists[0], dict):
        artist_name = artists[0].get("name", "") or ""
    rtype = (item.get("type") or "").lower()
    kind = "single" if rtype == "single" else ("ep" if rtype == "ep" else "album")
    return {
        "browseId": browse_id,
        "title": item.get("title", "") or "",
        "artist": artist_name,
        "year": str(item.get("year", "") or ""),
        "thumb": thumb_url,
        "explicit": bool(item.get("isExplicit", False)),
        "kind": kind,
    }

# v2.2.151: new-releases paging session. get_new_releases() (the
# shelves' entry point) starts or continues a session keyed by the
# english_only flag and returns the accumulated list's first
# `limit` items; get_new_releases_more() — driven by the See All
# screen as the reader scrolls — returns the next batch beyond the
# `have` items the page already holds. Sources, in order:
#   stage 1: the Explore page's dedicated new-releases section
#     (get_explore's FEmusic_new_releases_albums) — YouTube's real
#     new-releases surface, US-shaped by the steered client — plus
#     the home feed's new-release rows;
#   stage 2: deeper home rows. get_home() walks YouTube's own
#     sectionList continuations internally as its row limit rises,
#     so each call can surface new-release rows the last one didn't
#     reach. Two consecutive calls that add nothing (or a 60-row
#     walk) end the stage;
#   stage 3: the three legacy global searches, DEMOTED to a
#     last-resort filler — they cannot be region-steered and used
#     to be ~90% of the list, which (with the Latin-script filter
#     passing Spanish by design) is what skewed the feed.
# Everything is deduped by browseId across the whole session, and
# the english_only Latin-script filter is applied before an item
# counts toward any target, exactly as before (v2.2.97/99).
_nr = None

def _nr_new_session(english_only):
    return {"english_only": bool(english_only), "items": [], "seen": set(),
            "home_limit": 0, "home_dry": 0, "stage": 1, "done": False}

def _nr_session(english_only):
    global _nr
    if _nr is None or _nr["english_only"] != bool(english_only):
        _nr = _nr_new_session(english_only)
    return _nr

def _nr_add(st, item, require_mpre=True):
    conv = _nr_item(item, require_mpre=require_mpre)
    if conv is None:
        return False
    if conv["browseId"] in st["seen"]:
        return False
    if st["english_only"] and not _is_latin_item(conv["title"], conv["artist"]):
        return False
    st["seen"].add(conv["browseId"])
    st["items"].append(conv)
    return True

def _nr_from_explore(st, ytm):
    try:
        explore = ytm.get_explore() or {}
        for item in explore.get("new_releases", []) or []:
            _nr_add(st, item)
    except Exception:
        pass

def _nr_from_home(st, ytm):
    try:
        home = ytm.get_home(limit=st["home_limit"]) or []
        for s in home:
            t = (s.get("title") or "").lower()
            if "new release" not in t:
                continue
            for item in s.get("contents", []) or []:
                _nr_add(st, item)
    except Exception:
        pass

def _nr_from_search(st, ytm):
    import datetime
    year = datetime.datetime.now().year
    for query in ["new album %s" % year, "new releases %s" % year, "new music"]:
        try:
            results = ytm.search(query, filter="albums", limit=60)
            for item in results or []:
                conv = _nr_add(st, item, require_mpre=False)
                # The pre-v2.2.151 top-up labelled every hit an
                # album regardless of the feed's own type field.
                if conv:
                    st["items"][-1]["kind"] = "album"
        except Exception:
            continue

def _nr_fill(st, ytm, target_total):
    """Fetch until the session holds target_total items or the
    sources run dry (st["done"])."""
    while len(st["items"]) < target_total and not st["done"]:
        before = len(st["items"])
        if st["stage"] == 1:
            _nr_from_explore(st, ytm)
            st["home_limit"] = 10
            _nr_from_home(st, ytm)
            st["stage"] = 2
        elif st["stage"] == 2:
            st["home_limit"] += 10
            _nr_from_home(st, ytm)
            if len(st["items"]) == before:
                st["home_dry"] += 1
            else:
                st["home_dry"] = 0
            if st["home_dry"] >= 2 or st["home_limit"] > 60:
                st["stage"] = 3
        else:
            _nr_from_search(st, ytm)
            st["done"] = True

def get_new_releases(limit=50, english_only=True):
    """Get new album/single releases. Returns JSON array of typed items.
    v2.2.82: was ytm.search("new album <year>") which is relevance-ranked, not
    date-ranked — the same popular albums matched that query day after day, so
    the shelf never looked fresh. Now uses YouTube Music's real "New releases"
    home section via ytm.get_home(), which YouTube updates with genuinely new
    items.
    v2.2.88: the curated section holds only ~10 items, so the shelf looked
    short. Keep the curated items FIRST (freshness), then top up with the
    search-based queries (deduped) until the list reaches `limit` (~40-50)
    or the searches run dry.
    v2.2.99: english_only comes from the app's Settings toggle ("English
    only for New releases & Top singles", default ON). When False, the
    Latin-script filter below is skipped entirely and items count
    toward TARGET exactly as they did before the filter existed.
    Callers that pass nothing keep the filtered behavior.
    v2.2.151: the primary source is now get_explore()'s dedicated
    FEmusic_new_releases_albums section on the US-steered client,
    and depth comes from the paging session above (home-feed
    continuations, then the old searches as a last-resort filler)
    instead of the searches being the list. The return contract is
    unchanged: the first `limit` items of the accumulated list."""
    TARGET = limit or 50
    try:
        ytm = _get_ytm()
        st = _nr_session(english_only)
        _nr_fill(st, ytm, TARGET)
        return json.dumps(st["items"][:TARGET])
    except Exception as e:
        return json.dumps({"error": str(e)})

def get_new_releases_more(english_only=True, have=0):
    """v2.2.151: the See All screen's next batch. `have` is how many
    album items the page already holds; returns up to 40 more plus
    the session total and whether the feed is exhausted. The page
    dedupes by browseId as well, so a bridge restart (fresh session)
    can never duplicate cards on screen."""
    try:
        ytm = _get_ytm()
        st = _nr_session(english_only)
        try:
            have = int(have)
        except Exception:
            have = 0
        if have < 0:
            have = 0
        _nr_fill(st, ytm, have + 40)
        batch = st["items"][have:have + 40]
        done = bool(st["done"]) and (have + len(batch) >= len(st["items"]))
        return json.dumps({"items": batch, "total": len(st["items"]), "done": done})
    except Exception as e:
        return json.dumps({"error": str(e)})

# v2.2.98: error-text patterns that mean the upload itself is gone for good.
# Retrying a "dead" id can never succeed, so the Java/JS layers treat it
# differently from a "transient" network/throttle failure.
_DEAD_ERROR_PATTERNS = (
    "video unavailable",
    "private video",
    "this video is private",
    "no longer available",
    "video removed",
    "video has been removed",
    "has been removed",
    "account associated with this video has been terminated",
)

def _classify_stream_error(text):
    """Return "dead" when the error text says the upload is gone (private,
    removed, unavailable); "transient" for everything else."""
    t = str(text or "").lower()
    for p in _DEAD_ERROR_PATTERNS:
        if p in t:
            return "dead"
    return "transient"

_VERSION_MARKERS = ("live", "remix", "remixed", "cover", "karaoke",
                    "nightcore", "instrumental", "acoustic", "unplugged",
                    "demo", "tribute", "parody", "mashup", "reverb",
                    "reimagined", "rerecorded", "redux", "revisited",
                    "stripped", "orchestral", "symphonic", "piano",
                    "version", "edit", "mix")

def _title_words(s):
    import re
    s = re.sub(r"\(.*?\)", " ", str(s or "").lower())
    s = re.sub(r"\[.*?\]", " ", s)
    s = re.sub(r"[^a-z0-9]", " ", s)
    return [w for w in s.split() if len(w) > 1]

def _version_markers(s):
    import re
    t = " " + re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()) + " "
    out = set()
    for w in _VERSION_MARKERS:
        if (" " + w + " ") in t:
            out.add(w)
    if " re recorded " in t:
        out.add("rerecorded")
    if " sped up " in t:
        out.add("spedup")
    if " slowed " in t:
        out.add("slowed")
    if " a cappella " in t or " acapella " in t:
        out.add("acapella")
    return out

def _alternative_title_ok(expected_title, candidate_title):
    """v2.2.148: mirror of the page's titleMatches + version guard."""
    if not expected_title:
        return True
    cand_markers = _version_markers(candidate_title)
    exp_markers = _version_markers(expected_title)
    if not cand_markers.issubset(exp_markers):
        return False
    ew = _title_words(expected_title)
    if not ew:
        return True
    vset = set(_title_words(candidate_title))
    hits = sum(1 for w in ew if w in vset)
    return hits >= max(1, -(-len(ew) // 2))

def get_playable_stream(title, artist, video_id, cap_kbps=160, max_alternatives=2):
    """Get a playable stream URL, trying alternatives if the primary fails.
    Returns JSON with url and videoId, or error if all fail.
    This is the permanent fix for skipped tracks.
    v2.2.98: success payloads also carry "resolved_video_id" (the id that
    actually produced the URL — the primary or the winning alternative) and
    error payloads carry "error_kind" ("dead" / "transient") so callers stop
    retrying deleted uploads as if they were network hiccups."""
    import yt_dlp

    def try_video_id(vid):
        """Try to get stream URL for a video ID. Returns (url, error_text)."""
        try:
            url = "https://www.youtube.com/watch?v=" + vid
            ydl_opts = {
                # v2.2.105: capped audio (see _pick_capped_audio_url).
                # v2.2.106: muxed "best" cascade deleted — see
                # get_stream_url. Audio-only or clean failure.
                'format': f'bestaudio[abr<={cap_kbps}]/bestaudio',
                'quiet': True,
                'no_warnings': True,
                'extract_flat': False,
                'noplaylist': True,
                'socket_timeout': 10,
            }
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)
                stream_url = info.get('url', '')
                if not stream_url:
                    # Same ~96 kbps cap as the selector above.
                    # v2.2.106: first-format last-ditch deleted (see
                    # get_stream_url) — no audio-only URL, no stream.
                    stream_url = _pick_capped_audio_url(info, cap_kbps)
                if stream_url:
                    return stream_url, ""
                return None, "No stream URL found"
        except Exception as e:
            return None, str(e)

    # Try the primary video ID first
    url, primary_err = try_video_id(video_id)
    if url:
        return json.dumps({"url": url, "videoId": video_id,
                           "resolved_video_id": video_id})

    # Primary failed - search for alternatives
    last_err = primary_err
    try:
        ytm = _get_ytm()
        query = f"{artist} {title}".strip()
        if not query:
            return json.dumps({"error": "No query for alternatives",
                               "error_kind": _classify_stream_error(primary_err),
                               "detail": primary_err})

        results = ytm.search(query, filter="songs", limit=10)
        tried = {video_id}
        attempts = 0
        for item in results:
            vid = item.get("videoId", "")
            if not vid or vid in tried:
                continue
            # Skip music videos
            if item.get("videoType", "") == "MUSIC_VIDEO_TYPE_OMV":
                continue
            # v2.2.148: version guard — this loop used to adopt the FIRST
            # playable result with no title check at all, so a live /
            # remix / cover upload could replace the original track (and
            # the win is adopted + cached by the callers). A candidate
            # must match the song's title words and carry no version
            # marker the original title doesn't carry.
            if not _alternative_title_ok(title, item.get("title", "")):
                continue
            # v2.2.98: cap checked BEFORE the try — total extractions stay at
            # 1 primary + max_alternatives. (The old check ran after a try
            # and let one extra extraction through.)
            if attempts >= max_alternatives:
                break
            tried.add(vid)
            attempts += 1
            url, alt_err = try_video_id(vid)
            if alt_err:
                last_err = alt_err
            if url:
                return json.dumps({"url": url, "videoId": vid,
                                   "resolved_video_id": vid,
                                   "alternative": True})
    except Exception:
        pass

    return json.dumps({"error": "All alternatives failed",
                       "error_kind": _classify_stream_error(last_err),
                       "detail": last_err})
