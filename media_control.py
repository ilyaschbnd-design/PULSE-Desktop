"""Windows system media-session bridge for PULSE Desktop."""
import asyncio
import threading
import time

_CACHE_LOCK = threading.RLock()
_CACHE = {"updated": 0.0, "data": None}
_CACHE_TTL = 0.8


def _source_label(app_id):
    value = str(app_id or "").strip()
    lowered = value.lower()
    labels = (
        ("spotify", "SPOTIFY"),
        ("chrome", "CHROME"),
        ("msedge", "MICROSOFT EDGE"),
        ("firefox", "FIREFOX"),
        ("opera", "OPERA"),
        ("yandex", "ЯНДЕКС БРАУЗЕР"),
        ("vk", "VK МУЗЫКА"),
        ("kion", "KION"),
    )
    for needle, label in labels:
        if needle in lowered:
            return label
    if not value:
        return "ПЛЕЕР WINDOWS"
    tail = value.rsplit("!", 1)[-1].rsplit(".", 1)[-1]
    return tail.replace("_", " ").strip().upper()[:48] or "ПЛЕЕР WINDOWS"


async def _get_manager():
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager
    return await GlobalSystemMediaTransportControlsSessionManager.request_async()


def _is_playing(session):
    try:
        status = session.get_playback_info().playback_status
        name = str(status).rsplit(".", 1)[-1].upper()
        return name == "PLAYING" or name.endswith("_PLAYING") or status == 4
    except Exception:
        return False


async def _read_snapshot():
    try:
        manager = await _get_manager()
        sessions = list(manager.get_sessions())
        current = manager.get_current_session()
        selected = next((item for item in sessions if _is_playing(item)), None) or current
        if selected is None and sessions:
            selected = sessions[0]
        if selected is None:
            return {
                "available": True, "active": False, "title": "",
                "artist": "", "album": "", "source": "PULSE PC",
                "playing": False, "status": "STOPPED"
            }

        props = await selected.try_get_media_properties_async()
        info = selected.get_playback_info()
        status = str(info.playback_status).rsplit(".", 1)[-1].upper()
        app_id = selected.source_app_user_model_id
        title = str(props.title or "").strip()
        artist = str(props.artist or "").strip()
        album = str(props.album_title or "").strip()
        return {
            "available": True,
            "active": bool(title or artist or app_id),
            "title": title,
            "artist": artist,
            "album": album,
            "source": _source_label(app_id),
            "playing": _is_playing(selected),
            "status": status or "UNKNOWN"
        }
    except Exception as exc:
        return {
            "available": False, "active": False, "title": "",
            "artist": "", "album": "", "source": "PULSE PC",
            "playing": False, "status": "UNAVAILABLE",
            "error": str(exc)[:180]
        }


def get_media_snapshot(force=False):
    now = time.monotonic()
    with _CACHE_LOCK:
        cached = _CACHE["data"]
        if not force and cached is not None and now - _CACHE["updated"] < _CACHE_TTL:
            return dict(cached)
    try:
        data = asyncio.run(_read_snapshot())
    except Exception as exc:
        data = {
            "available": False, "active": False, "title": "",
            "artist": "", "album": "", "source": "PULSE PC",
            "playing": False, "status": "UNAVAILABLE",
            "error": str(exc)[:180]
        }
    with _CACHE_LOCK:
        _CACHE.update(updated=time.monotonic(), data=data)
    return dict(data)


async def _send_action(action):
    manager = await _get_manager()
    sessions = list(manager.get_sessions())
    current = manager.get_current_session()
    selected = next((item for item in sessions if _is_playing(item)), None) or current
    if selected is None and sessions:
        selected = sessions[0]
    if selected is None:
        return False
    if action == "play_pause":
        return bool(await selected.try_toggle_play_pause_async())
    if action == "next":
        return bool(await selected.try_skip_next_async())
    if action == "previous":
        return bool(await selected.try_skip_previous_async())
    return False


def perform_media_action(action):
    if action not in {"play_pause", "next", "previous"}:
        return {"ok": False, "error": "Неизвестная команда плеера"}
    try:
        accepted = asyncio.run(_send_action(action))
        if not accepted:
            return {"ok": False, "error": "Активный плеер не принял команду"}
        with _CACHE_LOCK:
            _CACHE["updated"] = 0.0
        return {"ok": True, "message": "Команда отправлена на компьютер"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:180]}
