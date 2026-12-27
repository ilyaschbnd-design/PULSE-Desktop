from flask import Flask, jsonify, render_template, request, send_from_directory, send_file
import io
import psutil, socket, time, secrets, ctypes, subprocess, json
from pathlib import Path
import os, re, urllib.request, sys, threading, uuid
from urllib.parse import urlencode\nimport media_control

app = Flask(__name__)
app.config['TEMPLATES_AUTO_RELOAD'] = True
BASE = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "PULSE"
DATA_DIR.mkdir(parents=True, exist_ok=True)
PC_ID_FILE = DATA_DIR / "pc_instance_id.txt"
try:
    PC_ID = str(uuid.UUID(PC_ID_FILE.read_text(encoding="utf-8").strip()))
except Exception:
    PC_ID = str(uuid.uuid4())
    PC_ID_FILE.write_text(PC_ID, encoding="utf-8")

PAIR_LOCK = threading.RLock()
PAIR_CODE = ""
PAIR_EXPIRES = 0.0
PHONE_SESSIONS_FILE = DATA_DIR / "phone_sessions.json"
try:
    PHONE_SESSIONS = json.loads(PHONE_SESSIONS_FILE.read_text(encoding="utf-8"))
    if not isinstance(PHONE_SESSIONS, dict):
        PHONE_SESSIONS = {}
except Exception:
    PHONE_SESSIONS = {}

def save_phone_sessions():
    with PAIR_LOCK:
        temp = PHONE_SESSIONS_FILE.with_suffix(".tmp")
        temp.write_text(json.dumps(PHONE_SESSIONS, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(PHONE_SESSIONS_FILE)

def issue_pair_code():
    global PAIR_CODE, PAIR_EXPIRES
    with PAIR_LOCK:
        PAIR_CODE = secrets.token_urlsafe(8)
        PAIR_EXPIRES = time.time() + 120
        return PAIR_CODE, PAIR_EXPIRES

def current_pair_code():
    with PAIR_LOCK:
        if not PAIR_CODE or time.time() >= PAIR_EXPIRES:
            return issue_pair_code()
        return PAIR_CODE, PAIR_EXPIRES

def request_session_token():
    header = request.headers.get("X-PULSE-Token", "").strip()
    if header:
        return header
    data = request.get_json(silent=True) or {}
    return str(data.get("token", "")).strip()

def authenticated_phone():
    token = request_session_token()
    with PAIR_LOCK:
        return token if token and token in PHONE_SESSIONS else None

HARDWARE_CACHE = {"updated": 0.0, "data": None}
last_net = None
last_time = None

DEFAULT_APPS = [
    {"name": "Проводник", "path": "explorer.exe", "args": []},
    {"name": "Блокнот", "path": "notepad.exe", "args": []},
    {"name": "Калькулятор", "path": "calc.exe", "args": []},
]
APPS_FILE = DATA_DIR / "apps.json"
SETTINGS_FILE = DATA_DIR / "control_settings.json"

def load_control_settings():
    defaults = {"phone_enabled": True, "refresh_interval": 2500}
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        return {**defaults, **data}
    except Exception:
        return defaults

def save_control_settings(data):
    SETTINGS_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=4),
        encoding="utf-8"
    )

def load_apps():
    if not APPS_FILE.exists():
        bundled_apps = BASE / "apps.json"
        try:
            initial_apps = json.loads(bundled_apps.read_text(encoding="utf-8")) if bundled_apps.is_file() else DEFAULT_APPS
        except Exception:
            initial_apps = DEFAULT_APPS
        APPS_FILE.write_text(json.dumps(initial_apps, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        data = json.loads(APPS_FILE.read_text(encoding="utf-8"))
        return [x for x in data if isinstance(x, dict) and x.get("name") and x.get("path")]
    except Exception:
        return DEFAULT_APPS

_LAN_IP_CACHE = {"value": None, "updated": 0.0}
_LAN_IP_LOCK = threading.Lock()
_VIRTUAL_ADAPTER_RE = re.compile(
    r"vpn|virtual|виртуал|happ.?xray|xray|wintun|wireguard|"
    r"tap[- ]|tun[- ]|tailscale|zerotier|hyper.?v|vmware|"
    r"virtualbox|docker|wsl|loopback|bluetooth",
    re.IGNORECASE,
)

def lan_ip(force=False):
    """Return the IPv4 address of a real LAN adapter with a default gateway.

    Prefer physical Ethernet/Wi-Fi and explicitly ignore VPN/tunnel/virtual
    adapters so QR pairing never advertises an unreachable virtual address.
    """
    now = time.monotonic()
    with _LAN_IP_LOCK:
        if not force and _LAN_IP_CACHE["value"] and now - _LAN_IP_CACHE["updated"] < 5:
            return _LAN_IP_CACHE["value"]

    if os.name == "nt":
        ps = r"""
$items = @(
  Get-NetIPConfiguration | Where-Object {
    $_.NetAdapter.Status -eq 'Up' -and
    $_.IPv4Address -and $_.IPv4DefaultGateway
  } | ForEach-Object {
    $adapter = $_.NetAdapter
    $ip = @($_.IPv4Address | Where-Object {
      $_.IPAddress -and $_.IPAddress -notlike '169.254.*' -and $_.IPAddress -notlike '127.*'
    }) | Select-Object -First 1
    if ($ip) {
      [pscustomobject]@{
        Alias = $_.InterfaceAlias
        Description = $adapter.InterfaceDescription
        IP = $ip.IPAddress
        Gateway = $_.IPv4DefaultGateway[0].NextHop
        Metric = (Get-NetIPInterface -InterfaceIndex $_.InterfaceIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue).InterfaceMetric
      }
    }
  } | Where-Object {
    $_.IP -and $_.Gateway -and
    $_.Alias -notmatch 'vpn|virtual|happ.?xray|xray|wintun|wireguard|tap|tun|tailscale|zerotier|hyper.?v|vmware|virtualbox|docker|wsl|bluetooth' -and
    $_.Description -notmatch 'vpn|virtual|happ.?xray|xray|wintun|wireguard|tap|tun|tailscale|zerotier|hyper.?v|vmware|virtualbox|docker|wsl|bluetooth'
  }
$items | Sort-Object @{Expression={if ($_.Alias -match '^(Ethernet|Wi-Fi|WLAN)') {0} else {1}}}, @{Expression={if ($null -eq $_.Metric) {9999} else {$_.Metric}}} | Select-Object -First 1 | ConvertTo-Json -Compress
"""
        try:
            completed = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", ps],
                capture_output=True, text=True, timeout=6,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                check=False,
            )
            if completed.returncode == 0 and completed.stdout.strip():
                selected = json.loads(completed.stdout.strip())
                if isinstance(selected, list):
                    selected = selected[0] if selected else {}
                ip = str((selected or {}).get("IP") or "").strip()
                if ip and not _VIRTUAL_ADAPTER_RE.search(
                    str((selected or {}).get("Alias", "")) + " " +
                    str((selected or {}).get("Description", ""))
                ):
                    with _LAN_IP_LOCK:
                        _LAN_IP_CACHE.update(value=ip, updated=time.monotonic())
                    return ip
        except Exception:
            pass

    # Fallback: inspect active adapters and prefer physical Ethernet/Wi-Fi.
    try:
        candidates = []
        for name, addresses in psutil.net_if_addrs().items():
            stats = psutil.net_if_stats().get(name)
            if not stats or not stats.isup or _VIRTUAL_ADAPTER_RE.search(name):
                continue
            for address in addresses:
                if address.family == socket.AF_INET and not address.address.startswith(("127.", "169.254.")):
                    priority = 0 if re.search(r"ethernet|wi-?fi|wlan", name, re.I) else 1
                    candidates.append((priority, name, address.address))
        if candidates:
            ip = sorted(candidates)[0][2]
            with _LAN_IP_LOCK:
                _LAN_IP_CACHE.update(value=ip, updated=time.monotonic())
            return ip
    except Exception:
        pass

    return "Не удалось определить"

def gpu_stats():
    try:
        import pynvml
        pynvml.nvmlInit()
        h = pynvml.nvmlDeviceGetHandleByIndex(0)
        name = pynvml.nvmlDeviceGetName(h)
        if isinstance(name, bytes): name = name.decode(errors="replace")
        u, m = pynvml.nvmlDeviceGetUtilizationRates(h), pynvml.nvmlDeviceGetMemoryInfo(h)
        try: temp = pynvml.nvmlDeviceGetTemperature(h, pynvml.NVML_TEMPERATURE_GPU)
        except Exception: temp = None
        try:
            import time
            _, samples = pynvml.nvmlDeviceGetSamples(
                h, pynvml.NVML_TOTAL_POWER_SAMPLES, 0
            )
            now_us = time.time_ns() // 1000
            fresh = [
                s.sampleValue.uiVal
                for s in samples
                if 0 <= now_us - s.timeStamp <= 5_000_000
            ]
            power = round(sum(fresh) / len(fresh) / 1000, 1) if fresh else None
        except Exception:
            power = None
        return {"available": True, "name": name, "usage": int(u.gpu),
                "memory_used": round(m.used/1024**3,1), "memory_total": round(m.total/1024**3,1),
                "temperature": temp, "power": power}
    except Exception as e:
        return {"available": False, "error": str(e)}


def hardware_inventory(force=False):
    now = time.time()
    if not force and HARDWARE_CACHE['data'] is not None and now - HARDWARE_CACHE['updated'] < 120:
        return HARDWARE_CACHE['data']
    fallback = {'computer': socket.gethostname(), 'cpu': {'name': 'Не определено'}, 'motherboard': {'manufacturer': '', 'model': 'Не определена'}, 'gpu': [], 'memory': [], 'disks': [], 'source': 'Частичная информация Windows'}
    try:
        req = urllib.request.Request('http://127.0.0.1:18085/hardware.json', headers={'User-Agent': 'PULSE-Desktop/1.0.0'})
        with urllib.request.urlopen(req, timeout=2.5) as response:
            data = json.loads(response.read().decode('utf-8-sig'))
            if isinstance(data, dict): fallback.update(data)
    except Exception:
        try:
            import winreg
            key_path = 'HARDWARE' + chr(92) + 'DESCRIPTION' + chr(92) + 'System' + chr(92) + 'CentralProcessor' + chr(92) + '0'
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
                fallback['cpu']['name'] = winreg.QueryValueEx(key, 'ProcessorNameString')[0].strip()
        except Exception:
            pass
        gpu = gpu_stats()
        if gpu.get('name'): fallback['gpu'] = [{'name': gpu['name']}]
    HARDWARE_CACHE.update({'updated': now, 'data': fallback})
    return fallback

def _device_label(device):
    manufacturer = str(device.get('manufacturer') or '').strip()
    model = str(device.get('model') or '').strip()
    return ' '.join(x for x in (manufacturer, model) if x) or str(device.get('name') or 'Android-телефон')

def _sensor_number(value):
    """Extract a numeric reading from LHM values such as '62.5 В°C' or '1082 RPM'."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r"-?\d+(?:[.,]\d+)?", str(value).replace("\u00a0", " "))
    if not match:
        return None
    try:
        return float(match.group(0).replace(",", "."))
    except ValueError:
        return None


def hardware_sensors():
    """Read CPU, GPU and fan readings from the local LibreHardwareMonitor service."""
    endpoint = os.environ.get("LHM_URL", "http://127.0.0.1:18085/data.json")
    result = {"available": False, "cpu_temp": None, "cpu_frequency": None, "cpu_power": None, "gpu": {"available": False, "usage": None, "temperature": None, "power": None}, "fans": [], "note": "Фоновая служба датчиков не запущена. Проверь службу PULSE Hardware Sensor Service."}
    try:
        req = urllib.request.Request(endpoint, headers={"User-Agent": "PULSE-Desktop/1.0.0"})
        with urllib.request.urlopen(req, timeout=1.5) as response:
            tree = json.loads(response.read().decode("utf-8-sig"))
        cpu_temps, cpu_clocks, cpu_powers, fans = [], [], [], []
        gpu_loads, gpu_temps, gpu_powers = [], [], []

        def walk(node, parents=(), cpu_context=False, gpu_context=False):
            if isinstance(node, list):
                for child in node: walk(child, parents, cpu_context, gpu_context)
                return
            if not isinstance(node, dict): return
            label = str(node.get("text", node.get("name", node.get("Text", node.get("Name", ""))))).strip()
            sensor_type = str(node.get("type", node.get("sensorType", node.get("Type", node.get("SensorType", ""))))).lower()
            value = _sensor_number(node.get("value", node.get("Value")))
            path = parents + ((label,) if label else ())
            cpu_context = cpu_context or sensor_type == "cpu" or any(part.lower() in ("cpu", "processor") for part in parents)
            gpu_context = gpu_context or sensor_type.startswith("gpu") or any(any(word in part.lower() for word in ("gpu", "graphics", "video")) for part in parents)

            if value is not None and sensor_type == "temperature" and cpu_context and value > 0:
                cpu_temps.append((label, value))
            if value is not None and sensor_type == "clock" and cpu_context and ("cpu core" in label.lower() or "core #" in label.lower()):
                cpu_clocks.append(value)
            if value is not None and sensor_type == "power" and cpu_context:
                cpu_powers.append((label, value))

            if value is not None and gpu_context:
                low = label.lower()
                if sensor_type == "load" and ("core" in low or "gpu" in low or "d3d" in low): gpu_loads.append((label, value))
                if sensor_type == "temperature" and value > 0: gpu_temps.append((label, value))
                if sensor_type == "power": gpu_powers.append((label, value))

            if value is not None and sensor_type == "fan" and value >= 0:
                fans.append({"name": label or "Fan", "rpm": round(value)})
            children = node.get("children", node.get("Children", []))
            if isinstance(children, (list, dict)): walk(children, path, cpu_context, gpu_context)

        walk(tree)
        if cpu_temps:
            preferred = [(n, v) for n, v in cpu_temps if "package" in n.lower() or "core average" in n.lower()]
            result["cpu_temp"] = round((preferred[0][1] if preferred else max(v for _, v in cpu_temps)), 1)
        if cpu_clocks: result["cpu_frequency"] = round(sum(cpu_clocks) / len(cpu_clocks))
        if cpu_powers:
            preferred_power = [(n, v) for n, v in cpu_powers if "package" in n.lower() or "total" in n.lower()]
            result["cpu_power"] = round((preferred_power[-1][1] if preferred_power else cpu_powers[-1][1]), 1)
        if gpu_loads:
            preferred_load = [(n, v) for n, v in gpu_loads if "core" in n.lower() or "gpu core" in n.lower()]
            result["gpu"]["usage"] = round(preferred_load[0][1] if preferred_load else max(v for _, v in gpu_loads), 1)
        if gpu_temps:
            preferred_temp = [(n, v) for n, v in gpu_temps if "core" in n.lower() or "gpu" in n.lower()]
            result["gpu"]["temperature"] = round(preferred_temp[0][1] if preferred_temp else max(v for _, v in gpu_temps), 1)
        if gpu_powers:
            preferred_gpu_power = [(n, v) for n, v in gpu_powers if "total" in n.lower() or "board" in n.lower() or "package" in n.lower()]
            result["gpu"]["power"] = round((preferred_gpu_power[0][1] if preferred_gpu_power else gpu_powers[-1][1]), 1)
        result["gpu"]["available"] = any(result["gpu"][k] is not None for k in ("usage", "temperature", "power"))
        seen, unique_fans = set(), []
        for fan in fans:
            key = (fan["name"], fan["rpm"])
            if key not in seen: seen.add(key); unique_fans.append(fan)
        result.update({"available": True, "fans": unique_fans, "note": "Данные LibreHardwareMonitor · " + endpoint})
        if result["cpu_temp"] is None: result["note"] = "LibreHardwareMonitor подключён, но датчик температуры CPU не найден."
        return result
    except Exception as e:
        result["note"] = "Нет связи со службой датчиков PULSE. Проверь, что она запущена. " + str(e)[:120]
        return result

@app.route("/")
def home():
    return render_template("index.html", ip=lan_ip())

@app.get("/manifest.json")
def manifest():
    return send_from_directory(BASE, "manifest.json", mimetype="application/manifest+json")

@app.get("/service-worker.js")
def service_worker():
    response = send_from_directory(BASE, "service-worker.js", mimetype="application/javascript")
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response

@app.route("/api/stats")
def stats():
    global last_net, last_time
    user_agent = request.headers.get("User-Agent", "")
    is_phone = "Android" in user_agent
    if not desktop_local_only() and not authenticated_phone():
        return jsonify(ok=False, error="Сначала подключи телефон по QR-коду PULSE"), 403
    settings = load_control_settings()

    if is_phone and not settings.get("phone_enabled", True):
        return jsonify({"paused": True})

    cpu = psutil.cpu_percent(interval=.12)
    mem = psutil.virtual_memory()
    freq = psutil.cpu_freq()
    net = psutil.net_io_counters()
    now = time.time()
    down = up = 0
    if last_net is not None:
        dt = max(now-last_time, .001)
        down = max(0, net.bytes_recv-last_net.bytes_recv)/dt/1024**2
        up = max(0, net.bytes_sent-last_net.bytes_sent)/dt/1024**2
    last_net, last_time = net, now

    disks = []
    for p in psutil.disk_partitions(all=False):
        try:
            u = psutil.disk_usage(p.mountpoint)
            disks.append({"name": p.device or p.mountpoint, "mount": p.mountpoint,
                          "used": round(u.used/1024**3,1), "total": round(u.total/1024**3,1),
                          "percent": u.percent})
        except (PermissionError, OSError):
            pass

    sensors = hardware_sensors()
    gpu = gpu_stats()
    if not gpu.get("available") and sensors.get("gpu", {}).get("available"):
        gpu = {**sensors["gpu"], "available": True, "name": (hardware_inventory().get("gpu") or [{}])[0].get("name", "Видеокарта")}

    payload = {
        "hardware": hardware_inventory(),
        "refresh_interval": settings.get("refresh_interval", 2500),
        "cpu": {
            "usage": cpu,
            "frequency": sensors.get("cpu_frequency") if sensors.get("cpu_frequency") is not None else (round(freq.current) if freq else None),
            "power": sensors.get("cpu_power"),
            "cores": psutil.cpu_count(logical=False),
            "threads": psutil.cpu_count(logical=True)
        },
        "memory": {"used": round(mem.used/1024**3,1), "total": round(mem.total/1024**3,1), "percent": mem.percent},
        "disks": disks,
        "network": {"down": round(down,2), "up": round(up,2)},
        "gpu": gpu,
        "sensors": sensors
    }

    # Фильтруем набор датчиков, передаваемых на Android-телефон.
    selected = settings.get("phone_sensors")
    if is_phone and isinstance(selected, list):
        selected = set(selected)

        if "cpu_usage" not in selected:
            payload["cpu"]["usage"] = 0
        if "cpu_temp" not in selected:
            payload["sensors"]["cpu_temp"] = None
        if "cpu_frequency" not in selected:
            payload["cpu"]["frequency"] = None
        if "cpu_power" not in selected:
            payload["cpu"]["power"] = None
            payload["sensors"]["cpu_power"] = None

        if "gpu_usage" not in selected:
            payload["gpu"]["usage"] = 0
        if "gpu_temperature" not in selected:
            payload["gpu"]["temperature"] = None
        if "gpu_power" not in selected:
            payload["gpu"]["power"] = None
        if "gpu_memory" not in selected:
            payload["gpu"]["memory_used"] = 0
            payload["gpu"]["memory_total"] = 0

        if "ram" not in selected:
            payload["memory"] = {"used": 0, "total": 0, "percent": 0}
        if "network" not in selected:
            payload["network"] = {"down": 0, "up": 0}
        if "disks" not in selected:
            payload["disks"] = []

        fans = payload["sensors"].get("fans", [])
        payload["sensors"]["fans"] = [
            fan for i, fan in enumerate(fans)
            if f"fan_{i}" in selected
        ]

    return jsonify(payload)

def media_key(vk):
    ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
    ctypes.windll.user32.keybd_event(vk, 0, 2, 0)


def desktop_local_only():
    return request.remote_addr in ("127.0.0.1", "::1")

@app.get("/api/desktop/connection")
def desktop_connection():
    if not desktop_local_only():
        return jsonify(ok=False, error="Доступ только с этого компьютера"), 403
    ip = lan_ip()
    code, expires = current_pair_code()
    pc_name = socket.gethostname()
    pair_url = "pulse://pair?" + urlencode({"host": ip, "port": 8765, "code": code, "pc": PC_ID, "name": pc_name})
    return jsonify(ok=True, pc_id=PC_ID, pc_name=pc_name, ip=ip, address=f"http://{ip}:8765", pair_code=code, expires_at=int(expires), expires_in=max(0, int(expires - time.time())), qr_url=pair_url)

@app.post("/api/desktop/connection/refresh")
def desktop_connection_refresh():
    if not desktop_local_only():
        return jsonify(ok=False, error="Доступ только с этого компьютера"), 403
    ip = lan_ip()
    code, expires = issue_pair_code()
    pc_name = socket.gethostname()
    pair_url = "pulse://pair?" + urlencode({"host": ip, "port": 8765, "code": code, "pc": PC_ID, "name": pc_name})
    return jsonify(ok=True, pc_id=PC_ID, pc_name=pc_name, ip=ip, address=f"http://{ip}:8765", pair_code=code, expires_at=int(expires), expires_in=120, qr_url=pair_url)

@app.get("/api/desktop/qr.png")
def desktop_qr():
    if not desktop_local_only():
        return jsonify(ok=False), 403
    import qrcode
    code, _ = current_pair_code()
    pair_url = "pulse://pair?" + urlencode({"host": lan_ip(), "port": 8765, "code": code, "pc": PC_ID, "name": socket.gethostname()})
    image = qrcode.make(pair_url)
    output = io.BytesIO()
    image.save(output, format="PNG")
    output.seek(0)
    return send_file(output, mimetype="image/png", max_age=0)

@app.post("/api/pair")
def pair_phone():
    global PAIR_CODE, PAIR_EXPIRES
    data = request.get_json(silent=True) or {}
    code = str(data.get("code", "")).strip()
    pc_id = str(data.get("pc_id", "")).strip()
    device = data.get("device") if isinstance(data.get("device"), dict) else {}
    with PAIR_LOCK:
        if pc_id != PC_ID or not code or not PAIR_CODE or time.time() >= PAIR_EXPIRES or not secrets.compare_digest(code, PAIR_CODE):
            return jsonify(ok=False, error="QR-код устарел или относится к другому компьютеру. Обнови QR-код на ПК."), 403
        PAIR_CODE = ""
        PAIR_EXPIRES = 0.0
        token = secrets.token_urlsafe(32)
        now = time.time()
        record = {"phone_id": str(uuid.uuid4()), "name": _device_label(device), "manufacturer": str(device.get("manufacturer") or "")[:80], "model": str(device.get("model") or "")[:120], "android_version": str(device.get("android_version") or "")[:40], "app_version": str(device.get("app_version") or "1.0.0")[:40], "ip": request.remote_addr or "", "paired_at": now, "last_seen": now}
        PHONE_SESSIONS[token] = record
        save_phone_sessions()
    return jsonify(ok=True, token=token, pc_id=PC_ID, pc_name=socket.gethostname(), pc_ip=lan_ip(), device=record)

@app.get("/api/desktop/phones")
def desktop_phones():
    if not desktop_local_only():
        return jsonify(ok=False, error="Доступ только с этого компьютера"), 403
    now = time.time()
    devices = []
    with PAIR_LOCK:
        sessions = list(PHONE_SESSIONS.items())
    for token, device in sessions:
        age = max(0, int(now - float(device.get("last_seen", 0))))
        devices.append({**device, "connected": age <= 20, "seconds_ago": age})
    devices.sort(key=lambda x: x.get("last_seen", 0), reverse=True)
    return jsonify(ok=True, phones=devices, connected=sum(1 for x in devices if x["connected"]))

@app.post("/api/desktop/phones/revoke")
def revoke_phone():
    if not desktop_local_only():
        return jsonify(ok=False, error="Доступ только с этого компьютера"), 403
    data = request.get_json(silent=True) or {}
    phone_id = str(data.get("phone_id", ""))
    with PAIR_LOCK:
        token = next((key for key, value in PHONE_SESSIONS.items() if value.get("phone_id") == phone_id), None)
        if not token:
            return jsonify(ok=False, error="Телефон уже отключён"), 404
        PHONE_SESSIONS.pop(token, None)
        save_phone_sessions()
    return jsonify(ok=True)

@app.get("/api/mobile/snapshot")
def mobile_snapshot():
    token = authenticated_phone()
    if not token:
        return jsonify(ok=False, error="Сессия не найдена. Отсканируй QR-код компьютера."), 401
    with PAIR_LOCK:
        device = PHONE_SESSIONS.get(token)
        if not device:
            return jsonify(ok=False, error="Сессия уже отключена"), 401
        device["last_seen"] = time.time()
        device["ip"] = request.remote_addr or device.get("ip", "")
        save_phone_sessions()
    response = stats()
    payload = response.get_json() if hasattr(response, "get_json") else None
    if not isinstance(payload, dict):
        return jsonify(ok=False, error="Не удалось получить данные компьютера"), 502
    payload["pc"] = {"id": PC_ID, "name": socket.gethostname(), "ip": lan_ip(), "os": __import__("platform").platform()}\n    payload["media"] = media_control.get_media_snapshot()
    payload["hardware"] = hardware_inventory()
    payload["connection"] = {"connected": True, "device": device, "last_seen": time.time()}
    return jsonify(payload)

@app.post("/api/mobile/media/action")
def mobile_media_action():
    token = authenticated_phone()
    if not token:
        return jsonify(ok=False, error="Телефон не подключён к этому компьютеру"), 403
    data = request.get_json(silent=True) or {}
    action = str(data.get("action") or "").strip()
    result = media_control.perform_media_action(action)
    return (jsonify(result), 200) if result.get("ok") else (jsonify(result), 409)


@app.post("/api/mobile/disconnect")
def mobile_disconnect():
    token = authenticated_phone()
    if not token:
        return jsonify(ok=False, error="Сессия уже отключена"), 401
    with PAIR_LOCK:
        PHONE_SESSIONS.pop(token, None)
        save_phone_sessions()
    return jsonify(ok=True)

@app.get("/api/mobile/qr.png")
def mobile_pulse_qr():
    if not desktop_local_only():
        return jsonify(ok=False, error="Доступ только с этого компьютера"), 403
    import qrcode
    url = "https://github.com/ilyaschbnd-design/PULSE-Mobile/releases/latest"
    image = qrcode.make(url)
    output = io.BytesIO()
    image.save(output, format="PNG")
    output.seek(0)
    return send_file(output, mimetype="image/png")


@app.route("/api/desktop/settings", methods=["GET", "POST"])
def desktop_settings():
    if not desktop_local_only():
        return jsonify(ok=False, error="Доступ только с этого компьютера"), 403

    settings = load_control_settings()

    if request.method == "POST":
        data = request.get_json(silent=True) or {}

        if "phone_enabled" in data:
            settings["phone_enabled"] = bool(data["phone_enabled"])

        if "refresh_interval" in data:
            try:
                interval = int(data["refresh_interval"])
                if interval not in (500, 1000, 2500, 5000, 10000):
                    raise ValueError()
                settings["refresh_interval"] = interval
            except (TypeError, ValueError):
                return jsonify(ok=False, error="Недопустимый интервал обновления"), 400

        if "phone_sensors" in data:
            value = data["phone_sensors"]
            if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
                return jsonify(ok=False, error="Недопустимый список датчиков"), 400
            settings["phone_sensors"] = list(dict.fromkeys(value))

        save_control_settings(settings)

    static_options = [
        {"id": "cpu_usage", "name": "CPU \u2014 \u0417\u0430\u0433\u0440\u0443\u0437\u043a\u0430"},
        {"id": "cpu_temp", "name": "CPU \u2014 \u0422\u0435\u043c\u043f\u0435\u0440\u0430\u0442\u0443\u0440\u0430"},
        {"id": "cpu_frequency", "name": "CPU \u2014 \u0427\u0430\u0441\u0442\u043e\u0442\u0430"},
        {"id": "cpu_power", "name": "CPU \u2014 \u041c\u043e\u0449\u043d\u043e\u0441\u0442\u044c"},
        {"id": "gpu_usage", "name": "GPU \u2014 \u0417\u0430\u0433\u0440\u0443\u0437\u043a\u0430"},
        {"id": "gpu_temperature", "name": "GPU \u2014 \u0422\u0435\u043c\u043f\u0435\u0440\u0430\u0442\u0443\u0440\u0430"},
        {"id": "gpu_power", "name": "GPU \u2014 \u041c\u043e\u0449\u043d\u043e\u0441\u0442\u044c"},
        {"id": "gpu_memory", "name": "GPU \u2014 \u0412\u0438\u0434\u0435\u043e\u043f\u0430\u043c\u044f\u0442\u044c"},
        {"id": "ram", "name": "\u041e\u043f\u0435\u0440\u0430\u0442\u0438\u0432\u043d\u0430\u044f \u043f\u0430\u043c\u044f\u0442\u044c"},
        {"id": "network", "name": "\u0421\u0435\u0442\u0435\u0432\u043e\u0439 \u0442\u0440\u0430\u0444\u0438\u043a"},
        {"id": "disks", "name": "\u041d\u0430\u043a\u043e\u043f\u0438\u0442\u0435\u043b\u0438"}
    ]

    fans = hardware_sensors().get("fans", [])
    fan_options = [
        {"id": f"fan_{i}", "name": "\u0412\u0435\u043d\u0442\u0438\u043b\u044f\u0442\u043e\u0440 \u2014 " + str(f.get("name") or f"Fan {i+1}")}
        for i, f in enumerate(fans)
    ]
    options = static_options + fan_options

    selected = settings.get("phone_sensors")
    if not isinstance(selected, list):
        selected = [x["id"] for x in options]

    return jsonify(
        ok=True,
        phone_enabled=settings.get("phone_enabled", True),
        refresh_interval=settings.get("refresh_interval", 2500),
        phone_sensors=selected,
        sensor_options=options
    )
@app.post("/api/action")
def action():
    data = request.get_json(silent=True) or {}
    token = authenticated_phone()
    if not token:
        return jsonify(ok=False,error="Телефон не подключён к этому компьютеру"),403
    a = data.get("action")
    try:
        if a == "lock": ctypes.windll.user32.LockWorkStation()
        elif a == "sleep": ctypes.windll.powrprof.SetSuspendState(False, True, False)
        elif a == "shutdown": subprocess.Popen(["shutdown","/s","/t","30"], creationflags=0x08000000)
        elif a == "restart": subprocess.Popen(["shutdown","/r","/t","30"], creationflags=0x08000000)
        elif a == "cancel_power": subprocess.Popen(["shutdown","/a"], creationflags=0x08000000)
        elif a == "vol_up": media_key(0xAF)
        elif a == "vol_down": media_key(0xAE)
        elif a == "mute": media_key(0xAD)
        elif a == "play_pause": media_key(0xB3)
        elif a == "next": media_key(0xB0)
        elif a == "previous": media_key(0xB1)
        elif a == "open_powershell":
            result = ctypes.windll.shell32.ShellExecuteW(None, "runas", "powershell.exe", "-NoLogo", None, 1)
            if result <= 32:
                return jsonify(ok=False,error="Не удалось запросить запуск PowerShell от имени администратора"),500
        elif a == "open_settings":
            os.startfile("ms-settings:")
        elif a == "open_control":
            subprocess.Popen(["control.exe"], creationflags=0)
        elif a == "mic_toggle":
            # Windows microphone mute hotkey (supported by Windows 11 apps/devices).
            user32 = ctypes.windll.user32
            keys = (0x5B, 0x12, 0x4B)  # Win + Alt + K
            for key in keys: user32.keybd_event(key, 0, 0, 0)
            for key in reversed(keys): user32.keybd_event(key, 0, 2, 0)
        else: return jsonify(ok=False,error="Неизвестная команда"),400
        return jsonify(ok=True,message="Команда отправлена")
    except Exception as e:
        return jsonify(ok=False,error=str(e)),500

@app.get("/api/apps")
def apps():
    return jsonify([{"id": i, "name": x["name"]} for i,x in enumerate(load_apps())])

@app.post("/api/launch")
def launch():
    data = request.get_json(silent=True) or {}
    token = authenticated_phone()
    if not token:
        return jsonify(ok=False,error="Телефон не подключён к этому компьютеру"),403
    try: idx = int(data.get("id"))
    except (TypeError, ValueError): return jsonify(ok=False,error="Неверный номер приложения"),400
    items = load_apps()
    if idx < 0 or idx >= len(items): return jsonify(ok=False,error="Приложение не найдено"),404
    item = items[idx]
    try:
        subprocess.Popen([str(item["path"]), *[str(a) for a in item.get("args", [])]],
                         cwd=str(item.get("cwd") or BASE), shell=False,
                         creationflags=0x08000000)
        return jsonify(ok=True,message="Р—Р°РїСѓСЃРє: " + item["name"])
    except Exception as e:
        return jsonify(ok=False,error=str(e)),400


@app.get("/api/about")
def about():
    import platform
    hardware = hardware_inventory()
    gpu = hardware.get("gpu") or []
    gpu_name = gpu[0].get("name", "Не определена") if gpu else "Не определена"
    cpu_name = hardware.get("cpu", {}).get("name", "Не определён")
    return jsonify({
        "pc_name": socket.gethostname(),
        "os": platform.platform(),
        "cpu": cpu_name,
        "gpu": gpu_name,
        "motherboard": hardware.get("motherboard", {}).get("model", "Не определена"),
        "ip": lan_ip(),
        "pc_id": PC_ID,
        "connected_phones": sum(1 for x in PHONE_SESSIONS.values() if time.time() - x.get("last_seen", 0) <= 20)
    })

@app.get("/api/github/check")
def github_check():
    import datetime
    token_candidates = [
        Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "PulseCDC" / "github_token.txt",
        BASE / "github_token.txt",
        Path(sys.executable).resolve().parent / "github_token.txt",
    ]
    token_path = next((p for p in token_candidates if p.is_file()), token_candidates[0])
    token = token_path.read_text(encoding="utf-8-sig").strip() if token_path.is_file() else ""
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "PULSE-Desktop"
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    def github_get(url):
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=15) as response:
            return json.loads(response.read().decode("utf-8"))
    try:
        base_url = "https://api.github.com/repos/ilyaschbnd-design/PULSE-Desktop"
        commit_data = github_get(base_url + "/commits/main")
        runs_data = github_get(base_url + "/actions/runs?per_page=1")
        commit = commit_data.get("commit", {})
        author = commit.get("author", {})
        runs = runs_data.get("workflow_runs", [])
        latest_run = runs[0] if runs else {}
        return jsonify(
            ok=True,
            commit={
                "sha": commit_data.get("sha", "")[:7],
                "message": commit.get("message", "").splitlines()[0],
                "date": author.get("date", ""),
                "url": commit_data.get("html_url", "")
            },
            build={
                "status": latest_run.get("status", "unknown"),
                "conclusion": latest_run.get("conclusion"),
                "run_number": latest_run.get("run_number"),
                "url": latest_run.get("html_url", "")
            }
        )
    except Exception as exc:
        return jsonify(ok=False, error=str(exc)), 502
if __name__ == "__main__":
    ip = lan_ip()
    code, _ = issue_pair_code()
    print("\\nPULSE DESKTOP 1.0.0")
    print("Локальная панель: http://127.0.0.1:8765")
    print(f"Компьютер: {socket.gethostname()} · {ip}")
    print(f"Временный код подключения (действует 2 минуты): {code}")
    print("Открой вкладку «Подключение» в приложении PULSE и отсканируй QR-код.")
    print("Только локальная сеть. Не открывай порт 8765 в интернет.\\n")
    app.run(host="0.0.0.0", port=8765, debug=False)
