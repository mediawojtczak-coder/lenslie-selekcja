# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["pillow", "pywebview; sys_platform == 'darwin' or sys_platform == 'win32'"]
# ///
"""Lenslie Selekcja – szybki program do selekcji zdjęć ślubnych.

Uruchom: uv run --script selekcja.py   (albo dwuklik na „Lenslie Selekcja.command”)
Oryginalnych RAW-ów nigdy nie zmienia. Decyzje zapisuje od razu w plikach .xmp obok RAW-ów.
"""
import io, os, re, sys, json, math, time, struct, hashlib, shutil, threading, subprocess, webbrowser
from datetime import datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote
from concurrent.futures import ThreadPoolExecutor
from PIL import Image, ImageOps

VERSION = "0.34"
REPO_RAW = os.environ.get("LS_REPO", "https://raw.githubusercontent.com/mediawojtczak-coder/lenslie-selekcja/main/")
UPDATE_FILES = ("selekcja.py", "selekcja.html")
HERE = os.path.dirname(os.path.abspath(__file__))
if sys.platform == "darwin":
    SUPPORT = os.path.expanduser("~/Library/Application Support/Lenslie Selekcja")
    CACHE = os.path.expanduser("~/Library/Caches/Lenslie Selekcja")
elif sys.platform == "win32":
    SUPPORT = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Lenslie Selekcja")
    CACHE = os.path.join(os.environ.get("LOCALAPPDATA") or SUPPORT, "Lenslie Selekcja", "cache")
else:
    SUPPORT = os.path.expanduser("~/.lenslie-selekcja"); CACHE = os.path.join(SUPPORT, "cache")
WIN32 = sys.platform == "win32"

def fs(p):
    """Ścieżka dla okna programu: zawsze z „/” (Windows też je rozumie)."""
    return str(p).replace("\\", "/") if p else p

def win_hidden(p):
    """Windows: foldery ukryte i systemowe (AppData, Cookies, „Application Data” itp.) nie pokazują się na liście."""
    if not WIN32: return False
    try:
        a = os.stat(p, follow_symlinks=False).st_file_attributes
        return bool(a & (0x2 | 0x4 | 0x400))   # HIDDEN | SYSTEM | REPARSE_POINT (stare skróty folderów)
    except Exception: return False

def disk_of(p):
    """Nazwa dysku, na którym leży ścieżka (do historii i okna eksportu)."""
    p = fs(os.path.abspath(p))
    if WIN32: return p[:2].upper()
    if p.startswith("/Volumes/"): return p.split("/")[2]
    return T("Ten Mac", "This Mac") if sys.platform == "darwin" else T("Ten komputer", "This computer")

def root_of(p):
    p = fs(os.path.abspath(p))
    if WIN32: return p[:2].upper() + "/"
    if p.startswith("/Volumes/"): return "/Volumes/" + p.split("/")[2]
    return fs(os.path.expanduser("~/Desktop"))
os.makedirs(SUPPORT, exist_ok=True); os.makedirs(CACHE, exist_ok=True)
HISTORY = os.path.join(SUPPORT, "historia.json")
CODE = os.path.join(SUPPORT, "kod")   # tu trafiają pobrane nowe wersje, gdy folderu programu nie da się zapisać
RAW_EXT = (".cr3", ".cr2", ".arw", ".nef", ".raf", ".dng", ".orf", ".rw2")
PICK_LABELS = ("Green", "Red")      # zielony = wybór Lindy; czerwony = wybór ze starego Photo Mechanic
SERIES_GAP = 2.0                    # zdjęcia co najwyżej 2 s od siebie (po synchronizacji) = jedna seria
SETTINGS = os.path.join(SUPPORT, "ustawienia.json")
LANG = {}

def settings():
    try: return json.load(open(SETTINGS, encoding="utf-8"))
    except Exception: return {}

def lang():
    """Język programu: wybrany ręcznie w ustawieniach, inaczej wg języka Maca (polski -> pl, każdy inny -> en)."""
    st = settings().get("lang")
    if st in ("pl", "en"): return st
    if "sys" not in LANG:
        LANG["sys"] = "pl"
        if WIN32:
            try:
                import ctypes
                LANG["sys"] = "pl" if (ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF) == 0x15 else "en"
            except Exception: pass
        elif sys.platform == "darwin":
            try:
                out = subprocess.run(["defaults", "read", "-g", "AppleLanguages"], capture_output=True, text=True, timeout=3).stdout
                m = re.search(r'([a-zA-Z]{2})[-_"\s,]', out)
                LANG["sys"] = "pl" if (m and m.group(1).lower() == "pl") else "en"
            except Exception: pass
    return LANG["sys"]

def T(pl, en): return en if lang() == "en" else pl

def log(*a):
    with open(os.path.join(SUPPORT, "log.txt"), "a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(map(str, a)) + "\n")

def atomic_write(path, data):
    """Bezpieczny zapis: najpierw plik tymczasowy obok, potem podmiana. Przerwa w zasilaniu zostawia starą, całą wersję."""
    tmp = f"{path}.{os.getpid()}-{threading.get_ident()}.lstmp"
    with open(tmp, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode("utf-8")); f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)

# ---------- licencja (abonament) ----------
SERVER = os.environ.get("LS_SERVER", "https://pick.lenslie.com").rstrip("/")
LICFILE = os.path.join(SUPPORT, "licencja.json")
OFFLINE_DAYS = 7          # tyle dni program działa bez połączenia z serwerem
LIC_LOCK = threading.Lock()
LOGIN = {}

def lic_load():
    try: return json.load(open(LICFILE, encoding="utf-8"))
    except Exception: return {}

def lic_save(d):
    with LIC_LOCK: atomic_write(LICFILE, json.dumps(d))

def server(path, payload=None, timeout=10, license=None, get=False):
    """Zapytanie do serwera Lenslie Selekcja. Zwraca (kod HTTP, odpowiedź) albo (0, None) bez internetu."""
    import urllib.request, urllib.error
    data = None if get else json.dumps(payload or {}).encode()
    hd = {"Content-Type": "application/json", "User-Agent": "LenslieSelekcja/" + VERSION}
    if license: hd["X-License"] = license
    req = urllib.request.Request(SERVER + path, data=data, headers=hd)
    try:
        r = urllib.request.urlopen(req, timeout=timeout); return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read() or b"{}")
        except Exception: return e.code, {}
    except Exception as e:
        log("serwer niedostępny", path, repr(e)); return 0, None

def device_id():
    """Identyfikator tego komputera (skrót numeru sprzętu – sam numer nie wychodzi z komputera). Ten sam w Select i Styl."""
    import hashlib, subprocess, re, uuid
    raw = ""
    try:
        if sys.platform == "darwin":
            out = subprocess.run(["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"], capture_output=True, text=True, timeout=5).stdout
            m = re.search(r'"IOPlatformUUID" = "([^"]+)"', out); raw = m.group(1) if m else ""
        elif sys.platform == "win32":
            out = subprocess.run(["reg", "query", r"HKLM\SOFTWARE\Microsoft\Cryptography", "/v", "MachineGuid"], capture_output=True, text=True, timeout=5).stdout
            m = re.search(r"MachineGuid\s+REG_SZ\s+(\S+)", out); raw = m.group(1) if m else ""
    except Exception: raw = ""
    if not raw: raw = str(uuid.getnode())
    return hashlib.sha256(("lenslie-device:" + raw).encode()).hexdigest()[:32]

def device_name():
    import platform
    n = (platform.node() or "").replace(".local", "")
    return n[:60] or ("Mac" if sys.platform == "darwin" else "komputer")

def lic_check():
    """Pyta serwer o stan abonamentu i zapisuje wynik. Bez internetu nic nie zmienia."""
    d = lic_load()
    if not d.get("license"): return d
    code, r = server("/api/status", {"license": d["license"], "device": device_id(), "name": device_name(), "app": "select"})
    if code == 200 and r:
        if r.get("license"): d["license"] = r["license"]   # licencja przypisana do tego komputera
        d.update(status=r.get("status"), until=r.get("until"), cancel=r.get("cancel"), free=r.get("free"), checked=time.time())
        if r.get("status") in ("active", "past_due"): d["last_ok"] = time.time()
        lic_save(d)
    elif code == 401 and (r or {}).get("error") == "device":   # konto zalogowane na innym komputerze (limit komputerów)
        d = {"email": d.get("email"), "kicked": time.time()}; lic_save(d)
    elif code == 401:
        d.update(status="none", checked=time.time()); lic_save(d)
    return d

def lic_state():
    """ok | past_due | login (brak konta) | blocked (abonament nieopłacony) | offline (za długo bez internetu)"""
    if os.environ.get("LS_NO_LICENSE"): return {"state": "ok"}
    d = lic_load()
    if not d.get("license"): return {"state": "login", "kicked": bool(d.get("kicked")), "email": d.get("email")}
    base = {"email": d.get("email"), "until": d.get("until"), "cancel": d.get("cancel"), "free": d.get("free")}
    if d.get("status") == "none": return dict(base, state="blocked")
    if time.time() - d.get("last_ok", 0) > OFFLINE_DAYS * 86400: return dict(base, state="offline")
    return dict(base, state="past_due" if d.get("status") == "past_due" else "ok")

def lic_ok(): return lic_state()["state"] in ("ok", "past_due")

def watch_license():
    while True:
        try: lic_check()
        except Exception as e: log("licencja", repr(e))
        time.sleep(4 * 3600)

# ---------- automatyczne aktualizacje ----------
def _v(x): return tuple(int(p) for p in re.findall(r"\d+", str(x)))

def update_check():
    """Przy starcie: jeśli na GitHubie jest nowsza wersja, pobiera ją (sprawdzając sumy kontrolne) i podmienia pliki.
    Bez internetu albo przy jakimkolwiek błędzie program po prostu startuje na obecnej wersji."""
    import urllib.request
    try:
        def get(name):
            # 1) serwer Lenslie Selekcja (tylko z ważną licencją), 2) GitHub (okres przejściowy)
            lic = lic_load().get("license")
            if lic:
                try:
                    return urllib.request.urlopen(urllib.request.Request(SERVER + "/api/update?f=" + name, headers={"X-License": lic, "User-Agent": "LenslieSelekcja"}), timeout=8).read()
                except Exception:
                    pass
            # najpierw API GitHuba (zawsze aktualne), a gdy niedostępne – zwykły adres raw (może być opóźniony o kilka minut)
            if not os.environ.get("LS_REPO"):
                try:
                    u = "https://api.github.com/repos/mediawojtczak-coder/lenslie-selekcja/contents/" + name.replace(" ", "%20") + "?ref=main"
                    return urllib.request.urlopen(urllib.request.Request(u, headers={"Accept": "application/vnd.github.raw", "User-Agent": "LenslieSelekcja"}), timeout=6).read()
                except Exception:
                    pass
            return urllib.request.urlopen(urllib.request.Request(REPO_RAW + name + f"?t={int(time.time())}", headers={"Cache-Control": "no-cache"}), timeout=6).read()
        info = json.loads(get("version.json"))
        if _v(info["version"]) <= _v(VERSION): return False
        new = {}
        for name, sha in info["files"].items():
            if name not in UPDATE_FILES: continue
            data = get(name)
            if hashlib.sha256(data).hexdigest() != sha: log("aktualizacja: zła suma kontrolna", name); return False
            new[name] = data
        try:
            for name, data in new.items(): atomic_write(os.path.join(HERE, name), data)
            target = HERE
        except OSError:
            # aplikacja tylko do odczytu (np. uruchomiona z Pobranych) – nowa wersja do Application Support
            os.makedirs(CODE, exist_ok=True)
            for name, data in new.items(): atomic_write(os.path.join(CODE, name), data)
            target = CODE
        UPD_TARGET["dir"] = target
        atomic_write(os.path.join(SUPPORT, "aktualizacja.json"), json.dumps({"z": VERSION, "na": info["version"], "co": info.get("notes", ""), "co_en": info.get("notes_en", "")}, ensure_ascii=False))
        log("zaktualizowano", VERSION, "->", info["version"])
        return True
    except Exception as e:
        log("aktualizacja niedostępna:", repr(e)); return False

UPD_TARGET = {"dir": None}

def remote_version():
    import urllib.request
    lic = lic_load().get("license")
    if lic:
        try:
            return json.loads(urllib.request.urlopen(urllib.request.Request(SERVER + "/api/update?f=version.json", headers={"X-License": lic, "User-Agent": "LenslieSelekcja"}), timeout=8).read())["version"]
        except Exception:
            pass
    try:
        u = "https://api.github.com/repos/mediawojtczak-coder/lenslie-selekcja/contents/version.json?ref=main"
        return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"Accept": "application/vnd.github.raw", "User-Agent": "LenslieSelekcja"}), timeout=6).read())["version"]
    except Exception:
        return None

def code_version(path):
    try:
        m = re.search(r'^VERSION = "([^"]+)"', open(path, encoding="utf-8").read(), re.M); return m.group(1) if m else "0"
    except Exception: return "0"

def restart():
    py = os.path.join(UPD_TARGET["dir"] or HERE, "selekcja.py")
    if os.environ.get("LS_LAUNCHER") and (UPD_TARGET["dir"] or HERE) == HERE: os._exit(75)
    os.execv(sys.executable, [sys.executable, py] + sys.argv[1:])

def watch_updates():
    """W trakcie pracy sama pobiera nową wersję w tle. Włącza ją przy następnym uruchomieniu
    albo sama, gdy program stoi bezczynnie 15 min (i nic się nie eksportuje) – bez klikania."""
    time.sleep(120)
    while True:
        try:
            if not NEWVER.get("ready"):
                v = remote_version()
                if v and _v(v) > _v(VERSION) and update_check(): NEWVER.update(v=v, ready=True)
            if NEWVER.get("ready") and time.time() - ACT["t"] > 900 and not EXPORT.get("running"):
                log("aktualizacja: restart w bezczynności")
                s = SESS.get("s")
                if s:
                    try: s.save_state(); s.stop()
                    except Exception: pass
                restart()
        except Exception as e: log("aktualizacja w tle", repr(e))
        time.sleep(60 if NEWVER.get("ready") else 1800)

ACT = {"t": time.time()}
NEWVER = {"v": None}
HTML_PAGE = {}

def update_notice():
    p = os.path.join(SUPPORT, "aktualizacja.json")
    if not os.path.exists(p): return None
    try: d = json.load(open(p, encoding="utf-8"))
    except Exception: d = None
    try: os.remove(p)
    except Exception: pass
    return d

# ---------- odczyt RAW: metadane i osadzony podgląd ----------
def _tiff(d, off):
    bo = "<" if d[off:off + 2] == b"II" else ">"
    u16 = lambda p: struct.unpack(bo + "H", d[off + p:off + p + 2])[0]
    u32 = lambda p: struct.unpack(bo + "I", d[off + p:off + p + 4])[0]
    out = {}
    def ifd(p, depth=0):
        if p <= 0 or off + p + 2 > len(d) or depth > 2: return
        n = u16(p)
        if n > 400: return
        for k in range(n):
            e = p + 2 + 12 * k
            if off + e + 12 > len(d): return
            tag, typ, cnt = u16(e), u16(e + 2), u32(e + 4)
            if typ == 3 and cnt == 1: val = u16(e + 8)
            elif typ == 4 and cnt == 1: val = u32(e + 8)
            elif typ in (5, 10) and cnt == 1:   # ułamek (czas, przysłona, ogniskowa)
                vo = u32(e + 8)
                if off + vo + 8 > len(d): val = None
                else:
                    a, b = struct.unpack(bo + ("II" if typ == 5 else "ii"), d[off + vo:off + vo + 8]); val = (a / b) if b else None
            elif typ == 2:
                vo = e + 8 if cnt <= 4 else u32(e + 8)
                val = d[off + vo:off + vo + cnt].split(b"\0")[0].decode("latin1", "ignore")
            else: val = None
            if tag == 0x8769 and val: ifd(val, depth + 1)
            elif val is not None and tag not in out: out[tag] = val
    try: ifd(u32(4))
    except Exception: pass
    return out

def raw_meta(path):
    tags = {}
    for size in (131072, 1_500_000):
        with open(path, "rb") as f: d = f.read(size)
        for m in re.finditer(rb"II\*\x00|MM\x00\*", d):
            t = _tiff(d, m.start())
            if 0x9003 in t and not re.match(r"\d{4}:", str(t[0x9003])): continue   # fałszywy nagłówek (pusta data) – pomijamy
            for k, v in t.items(): tags.setdefault(k, v)
            if 0x9003 in tags and 0x0112 in tags and 0x829A in tags: break
        if 0x9003 in tags: break
    t = None
    try:
        t = datetime.strptime(str(tags.get(0x9003) or tags.get(0x0132)), "%Y:%m:%d %H:%M:%S").timestamp()
        sub = str(tags.get(0x9291, "")).strip()
        if sub.isdigit(): t += float("0." + sub)
    except Exception:
        t = os.stat(path).st_mtime
    def num(k):
        v = tags.get(k); return float(v) if isinstance(v, (int, float)) else None
    return {"t": t, "orient": int(tags.get(0x0112, 1) or 1), "model": str(tags.get(0x0110, "")).strip(),
            "iso": tags.get(0x8827) if isinstance(tags.get(0x8827), int) else None, "exp": num(0x829A), "f": num(0x829D),
            "fl": num(0x920A), "lens": str(tags.get(0xA434, "") or "").strip(), "mv": 2}

def raw_preview(path):
    """Podgląd JPG zapisany przez aparat w RAW-ie (jak w Photo Mechanic) – bez przekodowania, gdy się da."""
    for size in (1_000_000, 3_000_000):
        with open(path, "rb") as f: d = f.read(size)
        best = None
        for m in re.finditer(b"\xff\xd8\xff", d):
            try:
                b = io.BytesIO(d[m.start():]); im = Image.open(b); w = im.size[0]
                if 1000 <= w <= 2600 and (best is None or w > best[0]):
                    im.load(); raw = d[m.start():m.start() + b.tell()]
                    end = raw.rfind(b"\xff\xd9"); best = (w, raw[:end + 2] if end > 0 else raw)
            except Exception: pass
        if best: return best[1]
    with open(path, "rb") as f: d = f.read(40_000_000)
    for m in re.finditer(b"\xff\xd8\xff", d):
        try:
            im = Image.open(io.BytesIO(d[m.start():]))
            if im.size[0] > 2600:
                im.draft("RGB", (2048, 2048)); im = im.convert("RGB"); im.thumbnail((2048, 2048))
                o = io.BytesIO(); im.save(o, "JPEG", quality=88); return o.getvalue()
        except Exception: pass
    return None

def raw_full(path):
    """Największy JPG zapisany w RAW-ie (w Canonach pełna rozdzielczość) – do lupy 100%."""
    with open(path, "rb") as f: d = f.read(16_000_000)
    best = None
    for m in re.finditer(b"\xff\xd8\xff", d):
        try:
            b = io.BytesIO(d[m.start():]); im = Image.open(b); w = im.size[0]
            if w > 2600 and (best is None or w > best[0]):
                im.load(); raw = d[m.start():m.start() + b.tell()]; end = raw.rfind(b"\xff\xd9"); best = (w, raw[:end + 2] if end > 0 else raw)
        except Exception: pass
    return best[1] if best else None

ORIENT = {3: Image.Transpose.ROTATE_180, 6: Image.Transpose.ROTATE_270, 8: Image.Transpose.ROTATE_90}

# ---------- XMP ----------
XMP_NEW = """<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="Lenslie Selekcja {v}">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about=""
    xmlns:xmp="http://ns.adobe.com/xap/1.0/"
   xmp:Label="{label}">
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>
"""

XMPS = {}   # ścieżka RAW bez rozszerzenia -> istniejący plik .xmp (z jednego przejścia po folderze)
def xmp_path(raw):
    base = os.path.splitext(raw)[0]
    if base in XMPS: return XMPS[base]
    return base + (".XMP" if raw[-4:].isupper() else ".xmp")

def xmp_label(raw):
    p = xmp_path(raw)
    if os.path.splitext(raw)[0] not in XMPS: return ""
    try:
        m = re.search(r'xmp:Label\s*=\s*"([^"]*)"', open(p, encoding="utf-8", errors="ignore").read())
        if not m:
            m = re.search(r"<xmp:Label>([^<]*)</xmp:Label>", open(p, encoding="utf-8", errors="ignore").read())
        return m.group(1) if m else ""
    except Exception: return ""

def xmp_set_label(raw, label):
    """Ustawia xmp:Label (Green = wybrane, "" = bez wyboru). Reszta pliku (np. z Photo Mechanic) zostaje bez zmian."""
    p = xmp_path(raw)
    if os.path.exists(p):
        s = open(p, encoding="utf-8", errors="ignore").read()
        if re.search(r'xmp:Label\s*=\s*"[^"]*"', s):
            s = re.sub(r'xmp:Label\s*=\s*"[^"]*"', f'xmp:Label="{label}"', s, count=1)
        elif re.search(r"<xmp:Label>[^<]*</xmp:Label>", s):
            s = re.sub(r"<xmp:Label>[^<]*</xmp:Label>", f"<xmp:Label>{label}</xmp:Label>", s, count=1)
        else:
            if "xmlns:xmp=" not in s:
                s = s.replace("<rdf:Description ", '<rdf:Description xmlns:xmp="http://ns.adobe.com/xap/1.0/" ', 1)
            s = re.sub(r"(<rdf:Description\b)", rf'\1 xmp:Label="{label}"', s, count=1)
        # kolor Photo Mechanic zgodny z naszym wyborem (żeby PM nie pokazywał starego czerwonego)
        pm = {"Red": "1", "Green": "4"}.get(label, "0")
        s = re.sub(r'photomechanic:ColorClass\s*=\s*"[^"]*"', f'photomechanic:ColorClass="{pm}"', s)
    else:
        if not label: return
        s = XMP_NEW.format(v=VERSION, label=label)
    atomic_write(p, s); XMPS[os.path.splitext(raw)[0]] = p

# ---------- sesja (jedno wesele) ----------
# ---------- AI: uczy się na wyborach fotografa (wszystko zostaje na tym komputerze) ----------
# Ze zdjęć liczymy tylko liczby (ostrość, ekspozycja, twarze, oczy, miejsce w serii). Zdjęcia ani nazwy plików
# nie trafiają do nauki ani nigdzie poza ten komputer. Model to regresja logistyczna uczona na decyzjach z selekcji.
AI_DIR = os.path.join(SUPPORT, "ai")
AI_MODEL = os.path.join(AI_DIR, "model.json")
AI_FV = 1                                   # wersja cech – zmiana = nowe liczenie
YUNET_SHA = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
AI_NAMES1 = ["z_shmax", "z_sh", "z_shp75", "lum_dev", "hi", "lo", "con", "sat", "face", "nf", "farea", "z_fsh",
             "eyes", "eyes_min", "eyec", "front", "g_rank", "g_rel", "g_best", "g_size", "dup", "iso", "exp", "fnum", "fl"]
# treść zdjęcia (model CLIP od LAION, licencja MIT – działa na tym komputerze, zdjęcia nigdzie nie wychodzą):
# podobieństwo zdjęcia do opisów słownych, np. „uśmiech”, „ważny moment”, „zamknięte oczy”, „zasłonięty widok”
AI_CONCEPTS = ["smile", "emotion", "beauty", "compos", "eyesclosed", "awkward", "blocked", "accident", "couple", "bride",
               "moment", "kiss", "detail", "group", "dance", "venue", "blur"]
AI_CNAMES = ["c_" + c for c in AI_CONCEPTS] + ["c_ok", "c_grel"]
AI_NAMES = AI_NAMES1 + AI_CNAMES
AI_CV = 1                                   # wersja modelu treści – zmiana = nowe liczenie
CLIP_URL = os.environ.get("LS_CLIP_URL") or "https://raw.githubusercontent.com/mediawojtczak-coder/lenslie-selekcja/ai-tresc/ai-tresc/"
CLIP_FILES = {"clip-b32-q8.onnx": ("0800139ea094ea0c7e8205f5e43408ba932fed69efa18bf559efbd9a9cff5b37", 88598105),
              "pojecia.json": ("441941271103178f6e4e22390ff91d0ad697acc10e82ff3109d707a79ab3f6de", 81990)}
# start bez danych: proste reguły fotografa (ostre, dobrze naświetlone, otwarte oczy, najlepsze w serii)
AI_PRIOR = {"z_shmax": 0.9, "z_sh": 0.4, "z_fsh": 0.7, "eyes": 0.9, "eyes_min": 0.5, "front": 0.3, "g_rank": 1.2, "g_best": 0.8,
            "g_rel": 0.6, "hi": -6.0, "lo": -4.0, "lum_dev": -3.0, "dup": -0.3, "face": 0.4,
            # treść (cechy już ujednolicone w obrębie wesela, więc wagi są małe)
            "c_beauty": 0.35, "c_smile": 0.25, "c_emotion": 0.2, "c_moment": 0.15, "c_couple": 0.15, "c_kiss": 0.1,
            "c_compos": 0.15, "c_eyesclosed": -0.3, "c_awkward": -0.25, "c_blocked": -0.25, "c_accident": -0.5,
            "c_blur": -0.2, "c_grel": 0.3}
AI_LOCK = threading.Lock()
_TL = threading.local()

def ai_on(): return settings().get("ai", True) is not False

AI_PKGS = ["numpy", "opencv-python-headless>=4.8,<6"]
AI_LIB = os.path.join(AI_DIR, f"lib-py{sys.version_info[0]}{sys.version_info[1]}")
AI_ORT = os.path.join(AI_DIR, f"ort-py{sys.version_info[0]}{sys.version_info[1]}")   # silnik modelu treści (onnxruntime)
AI_TRESC = os.path.join(AI_DIR, "tresc")                                             # model treści i opisy pojęć
_LIBS = {}

def _uv():
    for p in (os.environ.get("UV"), shutil.which("uv"), os.path.expanduser("~/.local/bin/uv"), os.path.expanduser("~/.local/bin/uv.exe"),
              os.path.join(os.environ.get("USERPROFILE", ""), ".local", "bin", "uv.exe")):
        if p and os.path.exists(p): return p
    return None

def _ai_est_mb():
    """Ile mniej więcej MB zajmie moduł po rozpakowaniu – do paska postępu."""
    if sys.platform == "win32": return 175
    if sys.platform == "darwin":
        try: return 90 if int(__import__("platform").mac_ver()[0].split(".")[0]) >= 15 else 146
        except Exception: return 120
    return 230

def _dir_mb(d):
    t = 0
    for root, _, fs in os.walk(d):
        for f in fs:
            try: t += os.lstat(os.path.join(root, f)).st_size
            except OSError: pass
    return t / 1e6

STALL_S = 180

def _uv_install(pkgs, target, est, extra=(), st=None):
    """Instaluje paczki (tylko gotowe, bez kompilowania) do folderu `target`. Postęp liczony po rozmiarze pobranych plików.
    Każda próba ma własny folder tymczasowy (stary, zawieszony proces nie blokuje nowego), a gdy przez 3 min nic
    nie przybywa – zamyka proces i próbuje jeszcze raz. Zwraca True/False."""
    st = AI_STATE if st is None else st
    uv = _uv(); last_err = "brak uv"
    os.makedirs(AI_DIR, exist_ok=True)
    for attempt in range(2):
        if not uv: break
        tag = f"{os.getpid()}-{attempt}"
        cache = os.path.join(AI_DIR, "uv-pobieranie-" + tag); tmp = target + ".nowy-" + tag
        for d in (cache, tmp): shutil.rmtree(d, ignore_errors=True)
        flags = 0x08000000 if sys.platform == "win32" else 0   # Windows: bez okna konsoli
        pr = subprocess.Popen([uv, "pip", "install", "--quiet", "--python", sys.executable, "--target", tmp, "--cache-dir", cache,
                               "--link-mode", "copy", "--only-binary", ":all:", *extra] + list(pkgs),
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, creationflags=flags)
        t0 = tlast = time.time(); mlast = -1
        try:
            while pr.poll() is None:
                time.sleep(1)
                mb = _dir_mb(cache) + _dir_mb(tmp) / 4
                if mb > mlast + 0.05: mlast, tlast = mb, time.time()
                st["mb"] = round(mb); st["pct"] = min(99, int(100 * mb / est))
                if time.time() - tlast > STALL_S: raise RuntimeError("brak postępu przez 3 min")
                if time.time() - t0 > 1800: raise RuntimeError("za długo (30 min)")
            out = pr.stdout.read() if pr.stdout else ""
            if pr.returncode != 0: raise RuntimeError(out[-400:])
            shutil.rmtree(target, ignore_errors=True); os.replace(tmp, target)
            st["pct"] = 100
            log("AI: zainstalowano", " ".join(pkgs), f"{round(time.time() - t0)} s")
            return True
        except Exception as e:
            last_err = repr(e); log("AI: próba pobrania", " ".join(pkgs), attempt + 1, last_err)
            if pr.poll() is None:
                try: pr.kill()
                except Exception: pass
        finally:
            for d in (cache, tmp): shutil.rmtree(d, ignore_errors=True)
        st.update(pct=0, mb=0)
    log("AI: nie udało się pobrać", " ".join(pkgs), last_err)
    return False

def ai_install():
    """Moduł AI (numpy + OpenCV) dociąga się w tle – program działa od razu, bez czekania."""
    if AI_STATE.get("installing") or AI_STATE.get("install_failed"): return
    AI_STATE.update(installing=True, pct=0, mb=0)
    try:
        if not _uv_install(AI_PKGS, AI_LIB, _ai_est_mb()): AI_STATE["install_failed"] = True
    finally:
        AI_STATE["installing"] = False

CLIP_STATE = {}

def clip_install():
    """Rozpoznawanie treści zdjęć (jednorazowo, w tle): silnik onnxruntime (~15–40 MB) i model CLIP (89 MB).
    Pliki modelu sprawdzane sumą kontrolną. Postęp 0–100% dla całości."""
    if CLIP_STATE.get("installing") or CLIP_STATE.get("failed"): return
    CLIP_STATE.update(installing=True, pct=0)
    try:
        if not _ort_ok():
            sub = {}
            def watch():
                while CLIP_STATE.get("installing") and "done" not in sub:
                    CLIP_STATE["pct"] = int(sub.get("pct", 0) * 0.25); time.sleep(0.5)
            threading.Thread(target=watch, daemon=True).start()
            ok = _uv_install(["onnxruntime"], AI_ORT, 45 if sys.platform != "linux" else 75, extra=("--no-deps",), st=sub)
            sub["done"] = 1
            if not ok or not _ort_ok(): raise RuntimeError("silnik onnxruntime niedostępny")
        os.makedirs(AI_TRESC, exist_ok=True)
        import urllib.request
        total = sum(sz for _, sz in CLIP_FILES.values()); got = 0
        for name, (sha, size) in CLIP_FILES.items():
            dst = os.path.join(AI_TRESC, name)
            if os.path.exists(dst) and os.path.getsize(dst) == size: got += size; continue
            part = dst + ".part"; h = hashlib.sha256(); last = time.time()
            with urllib.request.urlopen(urllib.request.Request(CLIP_URL + name, headers={"User-Agent": "LenslieSelekcja"}), timeout=60) as r, open(part, "wb") as f:
                while True:
                    b = r.read(1 << 20)
                    if not b: break
                    f.write(b); h.update(b); got += len(b)
                    CLIP_STATE["pct"] = min(99, 25 + int(75 * got / total))
            if h.hexdigest() != sha: os.remove(part); raise RuntimeError("zła suma kontrolna " + name)
            os.replace(part, dst)
        CLIP_STATE["pct"] = 100; log("AI: model treści gotowy")
    except Exception as e:
        CLIP_STATE["failed"] = True; log("AI: nie udało się pobrać modelu treści", repr(e))
    finally:
        CLIP_STATE["installing"] = False

def _ort_ok():
    if "ort" in _LIBS: return True
    if os.path.isdir(AI_ORT) and AI_ORT not in sys.path: sys.path.append(AI_ORT)
    try:
        import importlib; importlib.invalidate_caches()
        import onnxruntime; _LIBS["ort"] = onnxruntime; return True
    except Exception: return False

def clip_ready():
    return all(os.path.exists(os.path.join(AI_TRESC, n)) and os.path.getsize(os.path.join(AI_TRESC, n)) == sz for n, (_, sz) in CLIP_FILES.items()) and _ort_ok()

def clip_model():
    """(sesja onnxruntime, macierz kierunków pojęć) – wczytywane raz."""
    if "clip" in _LIBS: return _LIBS["clip"]
    np, _ = ai_libs()
    if np is None or not clip_ready(): return None
    P = json.load(open(os.path.join(AI_TRESC, "pojecia.json"), encoding="utf-8"))
    if P.get("names") != AI_CONCEPTS: log("AI: pojęcia nie pasują do programu"); return None
    ort = _LIBS["ort"]; so = ort.SessionOptions()
    so.intra_op_num_threads = max(1, min(4, (os.cpu_count() or 2) // 2)); so.inter_op_num_threads = 1
    sess = ort.InferenceSession(os.path.join(AI_TRESC, "clip-b32-q8.onnx"), sess_options=so, providers=["CPUExecutionProvider"])
    _LIBS["clip"] = (sess, np.array(P["dirs"], dtype=np.float32).T)
    return _LIBS["clip"]

CLIP_MEAN = (0.48145466, 0.4578275, 0.40821073); CLIP_STD = (0.26862954, 0.26130258, 0.27577711)

def clip_prep(path):
    np, cv2 = ai_libs()
    im = cv2.imread(path, cv2.IMREAD_REDUCED_COLOR_4 if os.path.getsize(path) > 400_000 else cv2.IMREAD_COLOR)
    if im is None: return None
    h, w = im.shape[:2]; sc = 224 / min(h, w)
    im = cv2.resize(im, (max(224, round(w * sc)), max(224, round(h * sc))), interpolation=cv2.INTER_AREA)
    h, w = im.shape[:2]; y, x = (h - 224) // 2, (w - 224) // 2; im = im[y:y + 224, x:x + 224]
    a = cv2.cvtColor(im, cv2.COLOR_BGR2RGB).astype(np.float32) / 255
    return ((a - np.array(CLIP_MEAN, np.float32)) / np.array(CLIP_STD, np.float32)).transpose(2, 0, 1)

def clip_scores(paths):
    """Podobieństwo zdjęć do pojęć – lista list (albo None dla zdjęcia, którego nie da się odczytać)."""
    np, _ = ai_libs(); cm = clip_model()
    if cm is None: return None
    sess, D = cm; arr = [clip_prep(p) for p in paths]; ok = [k for k, a in enumerate(arr) if a is not None]
    out = [None] * len(paths)
    if ok:
        E = sess.run(None, {"img": np.stack([arr[k] for k in ok])})[0]
        S = E @ D
        for j, k in enumerate(ok): out[k] = [round(float(v), 4) for v in S[j]]
    return out

def ai_libs():
    if "np" not in _LIBS:
        if os.path.isdir(AI_LIB) and AI_LIB not in sys.path: sys.path.insert(0, AI_LIB)
        try:
            import importlib; importlib.invalidate_caches()
            import numpy, cv2
            cv2.setNumThreads(1); _LIBS["np"], _LIBS["cv2"] = numpy, cv2
        except Exception as e:
            if not AI_STATE.get("logged"): AI_STATE["logged"] = True; log("AI: brak modułu", repr(e))
            return None, None
    return _LIBS["np"], _LIBS["cv2"]

def yunet_path():
    """Wykrywacz twarzy YuNet (OpenCV Zoo, licencja MIT). Plik w programie albo pobierany raz z repozytorium programu."""
    for p in (os.path.join(HERE, "yunet.onnx"), os.path.join(AI_DIR, "yunet.onnx")):
        if os.path.exists(p): return p
    if AI_STATE.get("ytried"): return None
    AI_STATE["ytried"] = True
    try:
        import urllib.request
        b = urllib.request.urlopen(urllib.request.Request(REPO_RAW + "yunet.onnx", headers={"User-Agent": "LenslieSelekcja"}), timeout=20).read()
        if hashlib.sha256(b).hexdigest() != YUNET_SHA: raise ValueError("zła suma pliku")
        os.makedirs(AI_DIR, exist_ok=True); p = os.path.join(AI_DIR, "yunet.onnx"); atomic_write(p, b); return p
    except Exception as e:
        log("AI: yunet niedostępny", repr(e)); return None

def _detectors():
    np, cv2 = ai_libs()
    if "yn" not in _TL.__dict__:
        yp = yunet_path(); _TL.yn = None
        if yp:
            try: _TL.yn = cv2.FaceDetectorYN.create(yp, "", (320, 320), 0.7, 0.3, 50)
            except Exception as e: log("AI: yunet błąd", repr(e))
    return _TL

def eye_open(g, ex, ey, ed):
    """Otwartość oka 0–1: otwarte ma wysoką, ciemną tęczówkę; zamknięte – tylko cienką linię rzęs."""
    np, cv2 = ai_libs()
    rw, rh = max(4, int(ed * 0.32)), max(3, int(ed * 0.22))
    p = g[max(0, int(ey) - rh):int(ey) + rh, max(0, int(ex) - rw):int(ex) + rw]
    if p.shape[0] < 5 or p.shape[1] < 7: return None, 0.0
    p = cv2.resize(p, (32, 22), interpolation=cv2.INTER_AREA).astype(np.float32)
    lo, md = float(np.percentile(p, 3)), float(np.median(p)); con = (md - lo) / 255
    if md - lo < 8: return 0.0, con
    dark = p < lo + 0.45 * (md - lo)
    rows = dark.sum(1); cols = dark.sum(0)
    h = float((rows >= 2).sum()) / p.shape[0]; wdt = float((cols >= 1).sum()) / p.shape[1]
    return max(0.0, min(1.0, (h / max(wdt, 0.2) - 0.25) / 0.6)), con

def ai_features(path):
    """Cechy jednego zdjęcia z podglądu JPEG. Zwraca słownik liczb albo None."""
    np, cv2 = ai_libs()
    if np is None: return None
    flag = cv2.IMREAD_REDUCED_COLOR_2 if os.path.getsize(path) > 1_500_000 else cv2.IMREAD_COLOR
    im = cv2.imread(path, flag)
    if im is None: return None
    h, w = im.shape[:2]; s = 1280 / max(h, w)
    if s < 1: im = cv2.resize(im, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA)
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY); H, W = g.shape
    lap = cv2.Laplacian(g, cv2.CV_32F)
    tiles = sorted(float(lap[y * H // 4:(y + 1) * H // 4, x * W // 4:(x + 1) * W // 4].var()) for y in range(4) for x in range(4))
    f = {"sh": math.log1p(float(lap.var())), "shmax": math.log1p(tiles[-1]), "shp75": math.log1p(tiles[11]),
         "lum": float(g.mean()) / 255, "hi": float((g >= 250).mean()), "lo": float((g <= 6).mean()), "con": float(g.std()) / 255,
         "sat": float(cv2.cvtColor(im, cv2.COLOR_BGR2HSV)[..., 1].mean()) / 255}
    sm = cv2.resize(g, (9, 8), interpolation=cv2.INTER_AREA)
    f["dh"] = "%016x" % int("".join("1" if b else "0" for b in (sm[:, 1:] > sm[:, :-1]).flatten()), 2)
    # twarze
    d = _detectors(); faces = []
    sc = min(1.0, 960 / max(H, W)); im2 = cv2.resize(im, (round(W * sc), round(H * sc))) if sc < 1 else im
    if d.yn is not None:
        d.yn.setInputSize((im2.shape[1], im2.shape[0]))
        _, out = d.yn.detect(im2)
        for r in (out if out is not None else []):
            x, y, fw, fh = (float(v) / sc for v in r[:4]); lm = [(float(r[4 + 2 * k]) / sc, float(r[5 + 2 * k]) / sc) for k in range(5)]
            faces.append((x, y, fw, fh, lm))
    faces = [q for q in faces if q[2] * q[3] >= 0.0015 * H * W]
    faces.sort(key=lambda q: -q[2] * q[3])
    info = []
    for (x, y, fw, fh, lm) in faces[:6]:
        x0, y0 = max(0, int(x)), max(0, int(y)); x1, y1 = min(W, int(x + fw)), min(H, int(y + fh))
        if x1 - x0 < 12 or y1 - y0 < 12: continue
        crop = cv2.resize(g[y0:y1, x0:x1], (128, 128), interpolation=cv2.INTER_AREA)
        fsh = math.log1p(float(cv2.Laplacian(crop, cv2.CV_32F).var()))
        ed = math.hypot(lm[0][0] - lm[1][0], lm[0][1] - lm[1][1]) or 1.0
        mid = ((lm[0][0] + lm[1][0]) / 2, (lm[0][1] + lm[1][1]) / 2)
        front = max(0.0, 1 - 2 * abs(lm[2][0] - mid[0]) / ed)
        eo = [eye_open(g, ex, ey, ed) for ex, ey in lm[:2]]
        ops = [o for o, _ in eo if o is not None]
        info.append({"a": fw * fh / (H * W), "fsh": fsh, "eyes": min(ops) if ops else 0.5, "eyec": sum(c for _, c in eo) / 2, "front": front})
    f["nf"] = len(info)
    if info:
        m = info[0]; big = [q for q in info if q["a"] >= 0.25 * m["a"]]
        f.update(farea=m["a"], fsh=m["fsh"], eyes=m["eyes"], eyes_min=min(q["eyes"] for q in big), eyec=m["eyec"], front=m["front"])
    return f

def ai_rows(sess, F):
    """Wiersze cech z kontekstem sesji: porównanie z innymi zdjęciami z tego aparatu i z tej samej serii."""
    np, _ = ai_libs()
    order = [i for i in sess.order if sess.names[i] in F]
    if not order: return [], []
    cam = {}
    for i in order: cam.setdefault((sess.meta[i] or {}).get("cam", ""), []).append(i)
    z = {}
    for c, ids in cam.items():
        for k in ("sh", "shmax", "shp75", "fsh"):
            v = [F[sess.names[i]].get(k) for i in ids if F[sess.names[i]].get(k) is not None]
            if not v: continue
            med = float(np.median(v)); mad = float(np.median(np.abs(np.array(v) - med))) * 1.4826 or 1.0
            for i in ids:
                x = F[sess.names[i]].get(k)
                if x is not None: z[(i, k)] = max(-5.0, min(5.0, (x - med) / mad))
    def ham(a, b):
        try: return bin(int(a, 16) ^ int(b, 16)).count("1")
        except Exception: return 64
    # grupy: seria (≤ 2 s) albo prawie to samo ujęcie (podobny obraz, ≤ 20 s)
    groups, cur = [], []
    for i in order:
        if cur:
            p = cur[-1]; dt = sess.times.get(i, 0) - sess.times.get(p, 0)
            if dt <= SERIES_GAP or (dt <= 20 and ham(F[sess.names[i]]["dh"], F[sess.names[p]]["dh"]) <= 10): cur.append(i); continue
            groups.append(cur)
        cur = [i]
    if cur: groups.append(cur)
    def pre(i):
        f = F[sess.names[i]]; q = z.get((i, "shmax"), 0) + 0.4 * z.get((i, "sh"), 0) - 6 * f["hi"] - 4 * f["lo"]
        if f.get("nf"): q += 0.8 * z.get((i, "fsh"), 0) + 1.2 * f.get("eyes", 0) + 0.5 * f.get("eyes_min", 0)
        return q
    gi = {}
    for gr in groups:
        qs = {i: pre(i) for i in gr}; best = max(qs.values()); srt = sorted(gr, key=lambda i: -qs[i]); n = len(gr)
        for r, i in enumerate(srt): gi[i] = (1.0 if n == 1 else 1 - r / (n - 1), qs[i] - best, 1.0 if r == 0 else 0.0, math.log(n))
    # treść: każde pojęcie porównane z resztą tego wesela (mediana / odchylenie), plus „piękno” względem najlepszego w serii
    K = len(AI_CONCEPTS); cz = {}
    withc = [i for i in order if isinstance(F[sess.names[i]].get("c"), list) and len(F[sess.names[i]]["c"]) == K and F[sess.names[i]].get("cv") == AI_CV]
    if len(withc) >= 20:
        M = np.array([F[sess.names[i]]["c"] for i in withc], dtype=np.float64)
        med = np.median(M, 0); mad = np.median(np.abs(M - med), 0) * 1.4826; mad[mad < 1e-6] = 1.0
        Zc = np.clip((M - med) / mad, -4, 4)
        for r_, i in enumerate(withc): cz[i] = Zc[r_]
    bi = AI_CONCEPTS.index("beauty"); grel = {}
    for gr in groups:
        bs = [cz[i][bi] for i in gr if i in cz]
        if bs:
            top = max(bs)
            for i in gr:
                if i in cz: grel[i] = max(-6.0, float(cz[i][bi] - top))
    pos = {i: k for k, i in enumerate(order)}
    rows, idx = [], []
    for i in order:
        f = F[sess.names[i]]; m = sess.meta[i] or {}; k = pos[i]
        nb = [order[j] for j in (k - 1, k + 1) if 0 <= j < len(order)]
        dup = max([1 - ham(f["dh"], F[sess.names[j]]["dh"]) / 32 for j in nb] + [0.0])
        face = 1.0 if f.get("nf") else 0.0
        r = {"z_shmax": z.get((i, "shmax"), 0), "z_sh": z.get((i, "sh"), 0), "z_shp75": z.get((i, "shp75"), 0),
             "lum_dev": abs(f["lum"] - 0.45), "hi": f["hi"], "lo": f["lo"], "con": f["con"], "sat": f["sat"],
             "face": face, "nf": math.log1p(f.get("nf", 0)), "farea": math.sqrt(f.get("farea", 0)), "z_fsh": z.get((i, "fsh"), 0) * face,
             "eyes": f.get("eyes", 0) * face, "eyes_min": f.get("eyes_min", 0) * face, "eyec": f.get("eyec", 0) * face, "front": f.get("front", 0) * face,
             "g_rank": gi[i][0], "g_rel": max(-6.0, gi[i][1]), "g_best": gi[i][2], "g_size": gi[i][3], "dup": max(0.0, dup),
             "iso": math.log2(max(50, m.get("iso") or 100) / 100), "exp": math.log2(max(1e-4, m.get("exp") or 0.004) * 1000),
             "fnum": math.log2(max(1.0, m.get("f") or 2.8)), "fl": math.log2(max(8.0, m.get("fl") or 35) / 35)}
        c = cz.get(i)
        for k, cn in enumerate(AI_CONCEPTS): r["c_" + cn] = float(c[k]) if c is not None else 0.0
        r["c_ok"] = 1.0 if c is not None else 0.0; r["c_grel"] = grel.get(i, 0.0)
        rows.append([float(r[n]) for n in AI_NAMES]); idx.append(i)
    return rows, idx

AI_BASE = os.path.join(AI_DIR, "wspolny.json")

def ai_align_rows(names, X):
    """Wiersze ze starszej wersji (mniej cech) → obecne cechy; brakujące = 0 (wartość neutralna)."""
    if names == AI_NAMES: return X
    pos = {n: k for k, n in enumerate(names)}
    if any(n not in AI_NAMES for n in names): return None
    mp = [pos.get(n) for n in AI_NAMES]
    return [[(r[k] if k is not None else 0.0) for k in mp] for r in X]

def ai_align_model(m):
    """Model ze starszej wersji → obecne cechy. Nowe cechy treści dostają na start proste wagi (AI_PRIOR)."""
    if not m or m.get("fv") != AI_FV or not isinstance(m.get("names"), list): return None
    if m["names"] == AI_NAMES: return m
    if any(n not in AI_NAMES for n in m["names"]): return None
    pos = {n: k for k, n in enumerate(m["names"])}
    g = lambda key, n, d: m[key][pos[n]] if n in pos else d
    return dict(m, names=AI_NAMES, mu=[g("mu", n, 0.0) for n in AI_NAMES], sd=[g("sd", n, 1.0) for n in AI_NAMES],
                w=[g("w", n, AI_PRIOR.get(n, 0.0) if n in AI_CNAMES else 0.0) for n in AI_NAMES])

def ai_share():
    """Wspólne uczenie AI – domyślnie włączone (prawnie uzasadniony interes, z możliwością wyłączenia).
    Dane wysyłamy dopiero, gdy fotograf zobaczył informację o tym (ai_share_info). False = wyłączył."""
    st = settings()
    return st.get("ai_share") is not False and bool(st.get("ai_share_info") or st.get("ai_share") is True)

def ai_base(fetch=True):
    """Wspólny model (z danych fotografów, którzy się zgodzili) – pobierany z serwera najwyżej raz na 12 h."""
    try: b = json.load(open(AI_BASE, encoding="utf-8"))
    except Exception: b = None
    if fetch and (not b or time.time() - b.get("_got", 0) > 12 * 3600) and not os.environ.get("LS_NO_LICENSE"):
        lic = lic_load().get("license")
        if lic:
            code, r = server("/api/ai-base", license=lic, get=True, timeout=15)
            if code == 200 and r and r.get("w"):
                r["_got"] = time.time(); os.makedirs(AI_DIR, exist_ok=True); atomic_write(AI_BASE, json.dumps(r)); b = r
            elif code in (404, 200) and b: b["_got"] = time.time(); atomic_write(AI_BASE, json.dumps(b))
    return ai_align_model(b) if b else None

def ai_upload(path, key):
    """Za zgodą: wysyła liczby i decyzje z jednej sesji (bez zdjęć, nazw plików i e-maila)."""
    lic = lic_load().get("license")
    if not lic or ai_share() is not True: return False
    try: d = json.load(open(path, encoding="utf-8"))
    except Exception: return False
    code, r = server("/api/ai-upload", {"fv": d["fv"], "names": d["names"], "s": key, "X": d["X"][-30000:], "y": d["y"][-30000:]}, timeout=60, license=lic)
    log("AI wysłane", code, len(d["y"])); return code == 200

def ai_train(files, out=None, prior=None):
    """Regresja logistyczna (metoda Newtona z regularyzacją) na decyzjach z wielu sesji.
    Ze wspólnym modelem: start od niego i dopasowanie do własnych decyzji (im więcej własnych, tym bardziej „Twój”)."""
    np, _ = ai_libs()
    X, y = [], []
    for p in files:
        try: d = json.load(open(p, encoding="utf-8"))
        except Exception: continue
        if d.get("fv") != AI_FV: continue
        rows = ai_align_rows(d.get("names") or [], d.get("X") or [])
        if rows is None: continue
        X += rows; y += d["y"]
    n, pos = len(y), int(sum(y))
    need = (100, 10) if prior else (300, 30)
    if n < need[0] or pos < need[1] or n - pos < need[1]: return None
    X = np.array(X, dtype=np.float64); y = np.array(y, dtype=np.float64)
    if prior:
        mu = np.array(prior["mu"]); sd = np.array(prior["sd"]); w0 = np.array(prior["w"] + [prior["b"]]); lam = 30.0
    else:
        mu = X.mean(0); sd = X.std(0); sd[sd < 1e-6] = 1.0; w0 = np.zeros(X.shape[1] + 1); lam = 1.0 + n * 1e-4
    Z = np.hstack([(X - mu) / sd, np.ones((n, 1))]); w = w0.copy()
    R = lam * np.eye(Z.shape[1]); R[-1, -1] = 0
    for _ in range(30):
        p = 1 / (1 + np.exp(-np.clip(Z @ w, -30, 30))); Wd = p * (1 - p) + 1e-9
        step = np.linalg.solve((Z * Wd[:, None]).T @ Z + R, Z.T @ (y - p) - R @ (w - w0))
        w += step
        if np.abs(step).max() < 1e-6: break
    m = {"fv": AI_FV, "names": AI_NAMES, "mu": mu.tolist(), "sd": sd.tolist(), "w": w[:-1].tolist(), "b": float(w[-1]),
         "n": n, "pos": pos, "ratio": pos / n, "sessions": len(files), "t": time.time(), "base_users": (prior or {}).get("users", 0)}
    if out: os.makedirs(AI_DIR, exist_ok=True); atomic_write(out, json.dumps(m))
    return m

def ai_load_model():
    try:
        return ai_align_model(json.load(open(AI_MODEL, encoding="utf-8")))
    except Exception: pass
    return None

def ai_score(m, rows):
    np, _ = ai_libs()
    X = np.array(rows, dtype=np.float64)
    if m:
        lo = (X - np.array(m["mu"])) / np.array(m["sd"]) @ np.array(m["w"]) + m["b"]
    else:
        wv = np.array([AI_PRIOR.get(n, 0.0) for n in AI_NAMES]); lo = X @ wv - 1.0
    return 1 / (1 + np.exp(-np.clip(lo, -30, 30)))

def ai_sample_files(exclude=None):
    if not os.path.isdir(AI_DIR): return []
    return [os.path.join(AI_DIR, f) for f in os.listdir(AI_DIR) if f.startswith("dane-") and f.endswith(".json") and f != exclude]

AI_STATE = {}

class Session:
    def __init__(self, folder):
        # jeden folder albo kilka (zaznaczonych Cmd/Ctrl+klik) – wszystkie zdjęcia na jednej linii czasu
        fl = folder if isinstance(folder, (list, tuple)) else [folder]
        self.folders = sorted(set(os.path.abspath(f) for f in fl))
        self.folder = self.folders[0] if len(self.folders) == 1 else os.path.commonpath(self.folders)
        self.name = " + ".join(os.path.basename(f.rstrip("/")) for f in self.folders)
        self.key = hashlib.sha1("\n".join(self.folders).encode()).hexdigest()[:16]
        self.cache = os.path.join(CACHE, self.key); os.makedirs(os.path.join(self.cache, "big"), exist_ok=True)
        os.makedirs(os.path.join(self.cache, "th"), exist_ok=True)
        self.state_path = os.path.join(SUPPORT, f"sesja-{self.key}.json")
        self.lock = threading.RLock(); self.stopped = False
        files = []
        for top in self.folders:
            for r, ds, fs in os.walk(top):
                ds[:] = [d for d in ds if not d.startswith(".")]
                for f in fs:
                    if f.startswith("._"): continue
                    if f.lower().endswith(RAW_EXT): files.append(os.path.join(r, f))
                    elif f.lower().endswith(".xmp"): XMPS[os.path.join(r, os.path.splitext(f)[0])] = os.path.join(r, f)
        files = sorted(set(files))
        files.sort()
        self.files = files
        self.names = [os.path.relpath(f, self.folder) for f in files]
        st = {}
        if os.path.exists(self.state_path):
            try: st = json.load(open(self.state_path, encoding="utf-8"))
            except Exception: st = {}
        self.seen = set(st.get("seen", [])); self.pos_name = st.get("pos")
        self.offsets = st.get("offsets", {}); self.undo = st.get("undo", [])[-500:]
        self.work = float(st.get("work", 0)); self.last_act = 0; self.started = st.get("started") or time.time()
        self.meta = [None] * len(files); self.label = [None] * len(files)
        mcache = os.path.join(self.cache, "meta.json")
        self.mcache = json.load(open(mcache, encoding="utf-8")) if os.path.exists(mcache) else {}
        self.meta_done = 0; self.prev_done = 0; self.order = list(range(len(files)))
        self.pool = ThreadPoolExecutor(max(2, (os.cpu_count() or 4) - 2)); self.io = ThreadPoolExecutor(8)
        self.times = {i: 0 for i in range(len(files))}
        for i, f in enumerate(files): self.label[i] = xmp_label(f)
        self.want = []
        # AI: cechy zdjęć z pamięci podręcznej, propozycje, statystyki
        self.ai_cache = os.path.join(self.cache, f"ai-v{AI_FV}.json")
        try: self.ai_feat = json.load(open(self.ai_cache, encoding="utf-8"))
        except Exception: self.ai_feat = {}
        self.ai_pred = {}; self.ai_ver = 0; self.ai_dirty = 0; self.ai_stats = {}; self.ai_model = None; self.ai_busy = False
        self.ai_file = os.path.join(AI_DIR, f"dane-{self.key}.json"); self.aipool = ThreadPoolExecutor(2)
        threading.Thread(target=self._scan, daemon=True).start()
        if ai_on(): threading.Thread(target=self._ai_loop, daemon=True).start()

    def stop(self):
        """Inne wesele otwarte w trakcie wczytywania – przerywa pracę w tle, żeby nie blokowała dysku."""
        self.stopped = True
        try:
            if self.ai_dirty and len(self.ai_feat) == len(self.files): self.ai_save_samples()
        except Exception as e: log("AI zapis", repr(e))
        for p in (self.io, self.pool, self.aipool):
            try: p.shutdown(wait=False, cancel_futures=True)
            except Exception: pass
        try: atomic_write(os.path.join(self.cache, "meta.json"), json.dumps(self.mcache))
        except Exception: pass

    def save_state(self):
        with self.lock:
            st = {"folder": self.folder, "folders": self.folders, "seen": sorted(self.seen), "pos": self.pos_name, "offsets": self.offsets,
                  "undo": self.undo[-500:], "work": self.work, "started": self.started}
        atomic_write(self.state_path, json.dumps(st))

    def _scan(self):
        t0 = time.time()
        def one(i):
            if self.stopped: return
            f = self.files[i]; st = os.stat(f); k = f"{self.names[i]}|{st.st_size}|{int(st.st_mtime)}"
            m = self.mcache.get(k)
            if not m or m.get("mv") != 2:
                m = raw_meta(f); m["cam"] = (m["model"] or "Aparat") + " · " + os.path.basename(f)[:4].upper()
                self.mcache[k] = m
            self.meta[i] = m; self.meta_count += 1
        self.meta_count = 0
        threading.Thread(target=self._previews, daemon=True).start()
        try: list(self.io.map(one, range(len(self.files))))
        except Exception: pass
        if self.stopped: return
        self.meta_done = len(self.files)
        try: atomic_write(os.path.join(self.cache, "meta.json"), json.dumps(self.mcache))
        except Exception: pass
        self.reorder()
        log("skan", self.folder, len(self.files), "zdjęć", round(time.time() - t0, 1), "s")

    def reorder(self):
        with self.lock:
            def t(i):
                m = self.meta[i]; return (m["t"] + float(self.offsets.get(m["cam"], 0))) if m else 0
            self.order = sorted(range(len(self.files)), key=lambda i: (t(i), self.names[i]))
            self.times = {i: t(i) for i in self.order}

    def cached(self, i, kind):
        return os.path.join(self.cache, kind, re.sub(r"[/\\]", "_", self.names[i]) + ".jpg")

    def make_preview(self, i):
        big, th = self.cached(i, "big"), self.cached(i, "th")
        if os.path.exists(big) and os.path.exists(th): return True
        try:
            b = raw_preview(self.files[i])
            if not b: return False
            o = (self.meta[i] or raw_meta(self.files[i])).get("orient", 1)
            im = Image.open(io.BytesIO(b))
            if o in ORIENT:
                im = im.convert("RGB").transpose(ORIENT[o]); bb = io.BytesIO(); im.save(bb, "JPEG", quality=88); b = bb.getvalue()
            atomic_write(big, b)
            t = im.convert("RGB"); t.draft("RGB", (400, 400)); t.thumbnail((360, 360)); tb = io.BytesIO(); t.save(tb, "JPEG", quality=78)
            atomic_write(th, tb.getvalue())
            return True
        except Exception as e:
            log("podgląd błąd", self.names[i], repr(e)); return False

    def make_full(self, i):
        p = self.cached(i, "full")
        if os.path.exists(p): return p
        try:
            b = raw_full(self.files[i])
            if not b: return self.cached(i, "big") if self.make_preview(i) else None
            o = (self.meta[i] or raw_meta(self.files[i])).get("orient", 1)
            if o in ORIENT:
                im = Image.open(io.BytesIO(b)).convert("RGB").transpose(ORIENT[o]); bb = io.BytesIO(); im.save(bb, "JPEG", quality=90); b = bb.getvalue()
            os.makedirs(os.path.dirname(p), exist_ok=True); atomic_write(p, b); return p
        except Exception as e:
            log("lupa błąd", self.names[i], repr(e)); return self.cached(i, "big")

    def _previews(self):
        """Podglądy w tle: najpierw okolice miejsca, w którym jest Linda, potem reszta po kolei."""
        done = set(i for i in range(len(self.files)) if os.path.exists(self.cached(i, "big")) and os.path.exists(self.cached(i, "th")))
        self.prev_done = len(done)
        while len(done) < len(self.files) and not self.stopped:
            with self.lock:
                order = list(self.order)
                pos = order.index(self.pos_index()) if self.pos_name else 0
                self.order_ = order
                ring = order[pos:pos + 60] + order[max(0, pos - 10):pos]
                todo = [i for i in ring if i not in done] or [i for i in order if i not in done]
            batch = todo[:24]
            try:
                for i, ok in zip(batch, self.pool.map(self.make_preview, batch)):
                    done.add(i)
            except Exception:
                if self.stopped: return
                raise
            self.prev_done = len(done)
        log("podglądy gotowe", len(done))

    # ---------- AI ----------
    def _ai_loop(self):
        if getattr(self, "ai_running", False): return
        self.ai_running = True
        np, cv2 = ai_libs()
        if np is None:
            if os.environ.get("LS_NO_AI_INSTALL"): self.ai_running = False; return
            threading.Thread(target=ai_install, daemon=True).start()
            for _ in range(3600):
                time.sleep(1)
                if self.stopped: self.ai_running = False; return
                if not AI_STATE.get("installing") and _ in range(3, 3600):
                    np, cv2 = ai_libs()
                    if np is not None or AI_STATE.get("install_failed"): break
            if np is None: self.ai_running = False; return
        threading.Thread(target=self._clip_loop, daemon=True).start()
        self.ai_model = ai_load_model()
        if not self.ai_model:
            try: self.ai_model = ai_base()
            except Exception as e: log("AI wspólny", repr(e))
        while not self.stopped and self.meta_done < len(self.files): time.sleep(0.5)
        if self.stopped: return
        if self.ai_feat: self.ai_predict()
        last_save = len(self.ai_feat)
        while not self.stopped and len(self.ai_feat) < len(self.files):
            with self.lock:
                order = list(self.order); start = order.index(self.pos_index()) if self.pos_name in self.names else 0
            todo = [i for i in order[start:] + order[:start] if self.names[i] not in self.ai_feat and os.path.exists(self.cached(i, "big"))][:32]
            if not todo:
                if self.prev_done >= len(self.files):   # podglądów nie da się zrobić – pomiń te zdjęcia
                    for i in range(len(self.files)):
                        if self.names[i] not in self.ai_feat and not os.path.exists(self.cached(i, "big")): self.ai_feat[self.names[i]] = None
                    if len(self.ai_feat) >= len(self.files): break
                time.sleep(1); continue
            def one(i):
                if self.stopped: return
                try: self.ai_feat[self.names[i]] = ai_features(self.cached(i, "big"))
                except Exception as e: log("AI cechy", self.names[i], repr(e)); self.ai_feat[self.names[i]] = None
            try: list(self.aipool.map(one, todo))
            except Exception:
                if self.stopped: return
            if len(self.ai_feat) - last_save >= 250:
                last_save = len(self.ai_feat)
                try: atomic_write(self.ai_cache, json.dumps(dict(self.ai_feat)))
                except Exception: pass
                self.ai_predict()
        if self.stopped: return
        try: atomic_write(self.ai_cache, json.dumps(dict(self.ai_feat)))
        except Exception: pass
        log("AI cechy gotowe", len(self.ai_feat))
        self.ai_learn()
        while not self.stopped:   # uczy się w trakcie selekcji
            time.sleep(15)
            if self.ai_dirty >= 250 and ai_on(): self.ai_learn()
            try: self.send_stats()
            except Exception as e: log("statystyki", repr(e))

    def _clip_loop(self):
        """Rozpoznawanie treści: pobiera model (jednorazowo), potem w tle ocenia zdjęcia od bieżącego miejsca."""
        if getattr(self, "clip_running", False) or os.environ.get("LS_NO_CLIP"): return
        self.clip_running = True
        try:
            if not clip_ready():
                clip_install()
                if not clip_ready(): return
            if clip_model() is None: return
            while not self.stopped and self.meta_done < len(self.files): time.sleep(0.5)
            last = 0
            while not self.stopped and ai_on():
                with self.lock:
                    order = list(self.order); start = order.index(self.pos_index()) if self.pos_name in self.names else 0
                feat = self.ai_feat
                todo = [i for i in order[start:] + order[:start]
                        if isinstance(feat.get(self.names[i]), dict) and feat[self.names[i]].get("cv") != AI_CV and os.path.exists(self.cached(i, "big"))][:16]
                if not todo:
                    if len(feat) >= len(self.files) and all(not isinstance(f, dict) or f.get("cv") == AI_CV for f in list(feat.values())): break
                    time.sleep(2); continue
                try: sc = clip_scores([self.cached(i, "big") for i in todo])
                except Exception as e: log("AI treść", repr(e)); sc = None
                if sc is None: time.sleep(5); continue
                for i, v in zip(todo, sc):
                    n = self.names[i]; f = feat.get(n)
                    if isinstance(f, dict): feat[n] = {**f, "c": v or [], "cv": AI_CV}   # podmiana całego wpisu (bez wyścigu z zapisem)
                self.clip_done = sum(1 for f in list(feat.values()) if isinstance(f, dict) and f.get("cv") == AI_CV)
                if self.clip_done - last >= 400:
                    last = self.clip_done
                    try: atomic_write(self.ai_cache, json.dumps(dict(self.ai_feat)))
                    except Exception: pass
                    self.ai_predict()
            if self.stopped: return
            try: atomic_write(self.ai_cache, json.dumps(dict(self.ai_feat)))
            except Exception: pass
            self.ai_predict(); log("AI treść gotowa", getattr(self, "clip_done", 0))
        except Exception as e: log("AI treść", repr(e))
        finally: self.clip_running = False

    def ai_classes(self, p, idx):
        """Najlepsze zdjęcia (tyle, ile zwykle wybiera fotograf) = wybór AI, potem pas „do sprawdzenia”, reszta = odrzut AI."""
        r = min(0.6, max(0.05, (self.ai_model or {}).get("ratio") or 0.3))
        rank = sorted(range(len(idx)), key=lambda k: -p[k]); n = len(idx); ny = round(r * n); nq = round(0.6 * r * n); out = {}
        for pos, k in enumerate(rank): out[idx[k]] = "y" if pos < ny else "?" if pos < ny + nq else "n"
        return out

    def ai_predict(self):
        with AI_LOCK:
            rows, idx = ai_rows(self, {n: f for n, f in list(self.ai_feat.items()) if f})
            if not rows: return
            p = ai_score(self.ai_model, rows); cls = self.ai_classes(p, idx)
            zi = AI_NAMES.index("z_shmax"); fi = AI_NAMES.index("face"); zf = AI_NAMES.index("z_fsh"); hi = AI_NAMES.index("hi")
            for k, i in enumerate(idx):   # wyraźnie nieostre albo prześwietlone – zawsze odrzut
                r_ = rows[k]
                if (r_[zi] < -2.8 and (not r_[fi] or r_[zf] < -2.5)) or r_[hi] > 0.35: cls[i] = "n"
            self.ai_pred = {i: (int(round(float(p[k]) * 100)), cls[i]) for k, i in enumerate(idx)}
            # uczciwa zgodność: model nauczony BEZ tego wesela, sprawdzony na tym, co już obejrzane
            prev = getattr(self, "ai_prev", None)
            c2 = self.ai_classes(ai_score(prev, rows), idx)   # bez modelu z innych wesel: proste reguły
            ok = tot = picks = hit = 0
            for i in idx:
                if self.names[i] not in self.seen: continue
                pk = self.label[i] in PICK_LABELS; c = c2[i]
                if pk: picks += 1; hit += c == "y"
                if c == "?": continue
                tot += 1; ok += (c == "y") == pk
            self.ai_stats = {"agree": round(100 * ok / tot) if tot >= 100 else None, "recall": round(100 * hit / picks) if picks >= 30 else None, "seen": tot}
            self.ai_ver += 1

    def ai_save_samples(self):
        with AI_LOCK:
            rows, idx = ai_rows(self, {n: f for n, f in list(self.ai_feat.items()) if f})
            X, y = [], []
            for r_, i in zip(rows, idx):
                if self.names[i] in self.seen: X.append([round(v, 4) for v in r_]); y.append(1 if self.label[i] in PICK_LABELS else 0)
            self.ai_dirty = 0
            if len(y) < 100 or sum(y) < 5: return False
            os.makedirs(AI_DIR, exist_ok=True)
            atomic_write(self.ai_file, json.dumps({"fv": AI_FV, "names": AI_NAMES, "t": time.time(), "X": X, "y": y}))
            return True

    def ai_learn(self, force=False):
        if self.ai_busy: return
        self.ai_busy = True
        try:
            saved = self.ai_save_samples()
            files = ai_sample_files()
            base = ai_base()
            self.ai_model = ai_train(files, AI_MODEL, prior=base) or base or ai_load_model()
            others = [f for f in files if os.path.basename(f) != os.path.basename(self.ai_file)]
            self.ai_prev = (ai_train(others, prior=base) if others else None) or base
            if saved and ai_share() is True and (force or time.time() - getattr(self, "ai_sent", 0) > 1200):
                if ai_upload(self.ai_file, self.key): self.ai_sent = time.time()
            self.ai_predict()
            log("AI nauka", (self.ai_model or {}).get("n", 0), "decyzji,", len(files), "sesji,", self.ai_stats)
        except Exception as e: log("AI nauka błąd", repr(e))
        finally: self.ai_busy = False

    def send_stats(self, force=False):
        """Statystyki sesji do panelu (same liczby: ile zdjęć, ile wybranych, zgodność AI). Bez zdjęć i nazw plików."""
        if os.environ.get("LS_NO_LICENSE"): return
        lic = lic_load().get("license")
        if not lic: return
        seen = len(self.seen)
        if not force and (seen - getattr(self, "st_seen", 0) < 50 or time.time() - getattr(self, "st_t", 0) < 900): return
        m = self.ai_model or {}; own = "users" not in m
        p = {"s": self.key, "total": len(self.files), "seen": seen, "picks": sum(1 for l in self.label if l in PICK_LABELS),
             "agree": self.ai_stats.get("agree"), "recall": self.ai_stats.get("recall"), "ai_on": ai_on(),
             "ai_n": m.get("n", 0) if own else 0, "ai_sessions": m.get("sessions", 0) if own else 0,
             "base_users": m.get("users") or m.get("base_users") or 0, "share": ai_share() is True, "exported": bool(force)}
        code, _ = server("/api/stats", p, timeout=10, license=lic)
        if code == 200: self.st_seen, self.st_t = seen, time.time()

    def ai_info(self):
        m = self.ai_model or {}
        own = m.get("sessions") is not None and "users" not in m
        feat = self.ai_feat
        cdone = sum(1 for f in list(feat.values()) if isinstance(f, dict) and f.get("cv") == AI_CV)
        ctot = sum(1 for f in list(feat.values()) if isinstance(f, dict)) if len(feat) >= len(self.files) else len(self.files)
        return {"c_installing": bool(CLIP_STATE.get("installing")), "c_pct": CLIP_STATE.get("pct", 0), "c_failed": bool(CLIP_STATE.get("failed")),
                "c_done": cdone, "c_total": ctot, "c_run": bool(getattr(self, "clip_running", False)),
                "on": ai_on(), "installing": bool(AI_STATE.get("installing")), "pct": AI_STATE.get("pct", 0), "mb": AI_STATE.get("mb", 0), "failed": bool(AI_STATE.get("install_failed")) and "np" not in _LIBS, "done": len(self.ai_feat), "total": len(self.files), "ver": self.ai_ver, "n": m.get("n", 0) if own else 0,
                "sessions": m.get("sessions", 0) if own else 0, "ratio": round(100 * m["ratio"]) if m.get("ratio") else None,
                "share": ai_share(), "base_users": m.get("users") or m.get("base_users") or 0,
                "ask": not settings().get("ai_share_info") and settings().get("ai_share") is None, **self.ai_stats}

    def pos_index(self):
        if self.pos_name in self.names: return self.names.index(self.pos_name)
        return self.order[0] if self.order else 0

    def series(self):
        """Serie: kolejne zdjęcia (po synchronizacji czasu) co najwyżej SERIES_GAP s od siebie."""
        out, cur = [], []
        for i in self.order:
            if cur and self.times[i] - self.times[cur[-1]] <= SERIES_GAP: cur.append(i)
            else:
                if len(cur) >= 3: out.append(cur)
                cur = [i]
        if len(cur) >= 3: out.append(cur)
        return out

    def activity(self):
        now = time.time()
        if self.last_act and now - self.last_act < 120: self.work += now - self.last_act
        self.last_act = now

    def snapshot(self):
        with self.lock:
            ser = self.series() if self.meta_done == len(self.files) else []
            sid = {}
            for k, s in enumerate(ser):
                for i in s: sid[i] = k
            def ex(m):
                if not m: return ""
                out = []
                if m.get("iso"): out.append(f"ISO {m['iso']}")
                e = m.get("exp")
                if e: out.append(f"1/{round(1 / e)} s" if e < 0.5 else f"{e:.1f}".rstrip("0").rstrip(".") + " s")
                if m.get("f"): out.append(f"f/{m['f']:.1f}".replace(".0", ""))
                if m.get("fl"): out.append(f"{round(m['fl'])} mm")
                if m.get("lens"): out.append(m["lens"])
                return " · ".join(out)
            photos = [{"i": i, "n": os.path.basename(self.names[i]), "cam": (self.meta[i] or {}).get("cam", ""), "ex": ex(self.meta[i]),
                       "t": round(self.times.get(i, 0), 2) if self.meta_done == len(self.files) else 0,
                       "pick": self.label[i] in PICK_LABELS, "seen": self.names[i] in self.seen, "s": sid.get(i, -1),
                       "ai": self.ai_pred.get(i, (0, ""))[1] if ai_on() else "", "ap": self.ai_pred.get(i, (0, ""))[0]}
                      for i in self.order]
            cams = {}
            for m in self.meta:
                if m: cams[m["cam"]] = cams.get(m["cam"], 0) + 1
            return {"folder": fs(self.folder), "folders": [fs(f) for f in self.folders], "name": self.name, "src_disk": disk_of(self.folder), "src_root": root_of(self.folder), "photos": photos,
                    "ready": self.meta_done == len(self.files), "meta": getattr(self, "meta_count", 0), "previews": self.prev_done, "total": len(self.files),
                    "pos": self.pos_name, "cams": cams, "offsets": self.offsets, "work": round(self.work),
                    "series": len(ser), "ai": self.ai_info()}

    def mark(self, i, pick):
        with self.lock:
            old = self.label[i] or ""
            new = "Green" if pick else ""
            if (old in PICK_LABELS) == pick: return
            xmp_set_label(self.files[i], new)
            self.label[i] = new; self.undo.append([self.names[i], old]); self.activity(); self.ai_dirty += 3
        self.save_state()

    def mark_many(self, idx, pick):
        """Wiele naraz (np. „Przyjmij wybór AI”) – jedno cofnięcie przywraca wszystkie."""
        with self.lock:
            batch = []
            for i in idx:
                old = self.label[i] or ""
                if (old in PICK_LABELS) == pick: continue
                xmp_set_label(self.files[i], "Green" if pick else ""); self.label[i] = "Green" if pick else ""
                batch.append([self.names[i], old])
            if batch: self.undo.append(["*", batch]); self.activity()
        self.save_state(); return len(batch)

    def do_undo(self):
        with self.lock:
            if not self.undo: return None
            name, old = self.undo.pop()
            if name == "*":
                out = []
                for nm, o in old:
                    j = self.names.index(nm); xmp_set_label(self.files[j], o); self.label[j] = o; out.append(j)
                self.save_state(); return out
            i = self.names.index(name)
            xmp_set_label(self.files[i], old); self.label[i] = old
        self.save_state(); return i

    def set_seen(self, idx, pos=None):
        with self.lock:
            for i in idx:
                if self.names[i] not in self.seen: self.seen.add(self.names[i]); self.ai_dirty += 1
            if pos is not None: self.pos_name = self.names[pos]
            self.activity()
        self.save_state()

# ---------- eksport ----------
EXPORT = {"running": False}

def disks():
    out = []
    desk = os.path.expanduser("~/Desktop")
    if WIN32:
        import string
        roots = [f"{d}:/" for d in string.ascii_uppercase if os.path.exists(f"{d}:/")]
    else:
        roots = ["/Volumes/" + d for d in sorted(os.listdir("/Volumes"))] if os.path.isdir("/Volumes") else []
    if os.path.isdir(desk):   # dysk tego komputera (folder na Biurku / Pulpicie)
        name = T("Pulpit (ten komputer)", "Desktop (this computer)") if WIN32 else T("Biurko (ten Mac)", "Desktop (this Mac)")
        try: u = shutil.disk_usage(desk); out.append({"path": fs(desk), "name": name, "desk": True, "free": u.free, "total": u.total})
        except Exception: pass
    if not roots and not out: roots = [os.path.expanduser("~")]
    for r in roots:
        try:
            if not os.path.isdir(r) or os.path.islink(r): continue
            u = shutil.disk_usage(r)
            name = (T("Dysk ", "Drive ") + r[:2]) if WIN32 else (os.path.basename(r) or r)
            out.append({"path": fs(r), "name": name, "free": u.free, "total": u.total})
        except Exception: pass
    return out

def export(sess, dest, who, src_disk=""):
    EXPORT.update(running=True, done=0, total=0, bytes=0, error=None, dest=fs(dest), dest_disk=disk_of(dest), files=[])
    try:
        idx = [i for i in sess.order if sess.label[i] in PICK_LABELS]
        EXPORT["total"] = len(idx); os.makedirs(dest, exist_ok=True); bad = []
        for i in idx:
            src = sess.files[i]; tgt = os.path.join(dest, os.path.basename(src))
            for s, t in [(src, tgt)] + ([(xmp_path(src), os.path.splitext(tgt)[0] + os.path.splitext(xmp_path(src))[1])] if os.path.exists(xmp_path(src)) else []):
                shutil.copy2(s, t + ".lstmp"); os.replace(t + ".lstmp", t)
                if os.path.getsize(s) != os.path.getsize(t): bad.append(os.path.basename(s))
                EXPORT["bytes"] += os.path.getsize(t)
            EXPORT["done"] += 1
        EXPORT["bad"] = bad
        h = json.load(open(HISTORY, encoding="utf-8")) if os.path.exists(HISTORY) else []
        disk = disk_of(dest); EXPORT["dest_disk"] = disk
        h.insert(0, {"date": time.strftime("%Y-%m-%d %H:%M"), "wesele": sess.name,
                     "kto": who, "wybrane": len(idx), "wszystkie": len(sess.files), "dysk": disk, "folder": fs(dest),
                     "zrodlo": fs(sess.folder), "dysk_zrodla": src_disk, "czas": round(sess.work), "bledy": len(bad)})
        atomic_write(HISTORY, json.dumps(h, ensure_ascii=False, indent=1))
        log("eksport", dest, len(idx), "zdjęć, błędów", len(bad))
        def after_export():
            try:
                if ai_on() and len(sess.ai_feat) >= len(sess.files): sess.ai_learn(force=True)
                sess.send_stats(force=True)
            except Exception as e: log("po eksporcie", repr(e))
        threading.Thread(target=after_export, daemon=True).start()
    except Exception as e:
        EXPORT["error"] = str(e); log("eksport BŁĄD", repr(e))
    EXPORT["running"] = False

# ---------- serwer ----------
SESS = {"s": None}

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, code, body, ctype="application/json", cache=False):
        if isinstance(body, (dict, list)): body = json.dumps(body, ensure_ascii=False).encode()
        elif isinstance(body, str): body = body.encode()
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=86400" if cache else "no-store"); self.end_headers(); self.wfile.write(body)
    def body(self):
        n = int(self.headers.get("Content-Length", 0) or 0)
        return json.loads(self.rfile.read(n) or b"{}")
    def do_GET(self):
        u = urlparse(self.path); q = parse_qs(u.query); s = SESS["s"]
        if u.path in ("/", "/index.html"):
            return self.send(200, HTML_PAGE.get("b") or HTML_PAGE.setdefault("b", open(os.path.join(HERE, "selekcja.html"), "rb").read()), "text/html; charset=utf-8")
        if u.path == "/api/license":
            return self.send(200, dict(lic_state(), lang=lang(), version=VERSION, server=SERVER))
        if u.path == "/api/state":
            d = s.snapshot() if s else {"photos": None}
            d["version"] = VERSION; d["newver"] = NEWVER["v"]; d["lang"] = lang(); d["os"] = sys.platform
            if "upd" not in UPD: UPD["upd"] = update_notice()
            if UPD["upd"] and not UPD.get("shown"): d["updated"] = UPD["upd"]; UPD["shown"] = True
            return self.send(200, d)
        if u.path == "/api/progress":
            return self.send(200, {"previews": s.prev_done if s else 0, "total": len(s.files) if s else 0, "ready": bool(s and s.meta_done == len(s.files)), "meta": getattr(s, "meta_count", 0) if s else 0,
                                   "ai": s.ai_info() if s else None})
        if u.path.startswith("/img/"):
            kind, i = u.path.split("/")[2], int(u.path.split("/")[3])
            if not s or i >= len(s.files): return self.send(404, "")
            if kind == "full":
                p = s.make_full(i)
                if p and os.path.exists(p): return self.send(200, open(p, "rb").read(), "image/jpeg", cache=True)
                return self.send(404, "")
            p = s.cached(i, "th" if kind == "th" else "big")
            if not os.path.exists(p): s.make_preview(i)
            if os.path.exists(p): return self.send(200, open(p, "rb").read(), "image/jpeg", cache=True)
            return self.send(404, "")
        if u.path == "/api/disks": return self.send(200, disks())
        if u.path == "/api/export": return self.send(200, EXPORT)
        if u.path == "/api/history":
            return self.send(200, json.load(open(HISTORY, encoding="utf-8")) if os.path.exists(HISTORY) else [])
        if u.path == "/api/ls":
            p = unquote(q.get("p", [""])[0]) or ("/Volumes" if os.path.isdir("/Volumes") else os.path.expanduser("~"))
            if WIN32 and re.fullmatch(r"[A-Za-z]:", p): p += "/"
            try:
                ds = sorted([d for d in os.listdir(p) if os.path.isdir(os.path.join(p, d)) and not d.startswith((".", "$")) and not win_hidden(os.path.join(p, d))], key=str.lower)
                nraw = sum(1 for f in os.listdir(p) if f.lower().endswith(RAW_EXT) and not f.startswith("._"))
            except Exception as e: return self.send(200, {"p": fs(p), "parent": fs(os.path.dirname(p.rstrip("/\\")) or p), "dirs": [], "raw": 0, "error": str(e)})
            # RAW-y w podfolderach (np. „Aparat 1”, „Aparat 2”, drugi fotograf) – do 2 poziomów w dół, z limitem
            sub, budget = {}, [40000]
            def count(d, depth):
                n = 0
                try:
                    with os.scandir(d) as it:
                        for e in it:
                            budget[0] -= 1
                            if budget[0] < 0: return n
                            if e.name.startswith((".", "$")): continue
                            if e.is_file() and e.name.lower().endswith(RAW_EXT): n += 1
                            elif depth > 0 and e.is_dir(follow_symlinks=False): n += count(e.path, depth - 1)
                except Exception: pass
                return n
            if fs(p).rstrip("/") not in ("", "/Volumes", fs(os.path.expanduser("~"))) and not os.path.ismount(p):
                for d in ds: sub[d] = count(os.path.join(p, d), 1)
            par = os.path.dirname(p.rstrip("/\\")) or "/"
            if WIN32 and re.fullmatch(r"[A-Za-z]:", par): par += "/"
            return self.send(200, {"p": fs(p), "parent": fs(par), "dirs": ds, "raw": nraw, "sub": sub, "raw_all": nraw + sum(sub.values())})
        return self.send(404, "")
    def do_POST(self):
        u = urlparse(self.path); b = self.body(); s = SESS["s"]; ACT["t"] = time.time()
        if u.path in ("/api/open", "/api/mark", "/api/mark_many", "/api/export", "/api/undo") and not lic_ok():
            return self.send(403, {"error": T("Abonament nieaktywny.", "Subscription inactive."), "license": True})
        if u.path == "/api/open":
            f = b.get("folders") or b.get("folder", "")
            for x in (f if isinstance(f, list) else [f]):
                if not os.path.isdir(x): return self.send(400, {"error": T("Nie ma takiego folderu.", "This folder does not exist.")})
            old = SESS["s"]
            if old:
                try: old.save_state()
                except Exception: pass
                old.stop()
            SESS["s"] = Session(f); return self.send(200, {"ok": True, "total": len(SESS["s"].files)})
        if u.path == "/api/lic/login":
            code, r = server("/api/login", {"email": b.get("email", ""), "lang": lang()})
            if not code: return self.send(200, {"error": "offline"})
            if r and r.get("ticket"): LOGIN["ticket"] = r["ticket"]; LOGIN["email"] = b.get("email", "").strip().lower(); return self.send(200, {"ok": True})
            return self.send(200, {"error": (r or {}).get("error", "server")})
        if u.path == "/api/lic/verify":
            code, r = server("/api/verify", {"ticket": LOGIN.get("ticket"), "code": b.get("code", ""), "device": device_id(), "name": device_name(), "app": "select", "lang": lang()})
            if not code: return self.send(200, {"error": "offline"})
            if r and r.get("license"):
                lic_save({"license": r["license"], "email": r.get("email"), "status": r.get("status"), "until": r.get("until"), "free": r.get("free"), "checked": time.time(), "last_ok": time.time() if r.get("status") in ("active", "past_due") else 0})
                return self.send(200, dict(lic_state(), ok=True))
            return self.send(200, {"error": (r or {}).get("error", "server")})
        if u.path == "/api/lic/recheck":
            lic_check(); return self.send(200, lic_state())
        if u.path == "/api/lic/portal":
            d = lic_load(); code, r = server("/api/portal", {"license": d.get("license"), "lang": lang()})
            url = (r or {}).get("url") or (r or {}).get("buy") or (SERVER + ("/en" if lang() == "en" else "/"))
            webbrowser.open(url); return self.send(200, {"ok": True, "url": url})
        if u.path == "/api/lic/buy":
            webbrowser.open(SERVER + ("/en" if lang() == "en" else "/")); return self.send(200, {"ok": True})
        if u.path == "/api/lic/logout":
            try: os.remove(LICFILE)
            except Exception: pass
            return self.send(200, {"ok": True})
        if u.path == "/api/lang":
            st = settings(); st["lang"] = b.get("lang") if b.get("lang") in ("pl", "en") else None
            atomic_write(SETTINGS, json.dumps(st)); return self.send(200, {"ok": True, "lang": lang()})
        if u.path == "/api/ai":
            st = settings(); st["ai"] = bool(b.get("on")); atomic_write(SETTINGS, json.dumps(st))
            if st["ai"] and s and not s.stopped: threading.Thread(target=s._ai_loop, daemon=True).start()
            return self.send(200, {"ok": True, "on": st["ai"]})
        if u.path == "/api/ai/share":
            st = settings(); st["ai_share"] = bool(b.get("on")); st["ai_share_info"] = True; atomic_write(SETTINGS, json.dumps(st))
            if st["ai_share"] and s: threading.Thread(target=s.ai_learn, kwargs={"force": True}, daemon=True).start()
            return self.send(200, {"ok": True, "share": st["ai_share"]})
        if u.path == "/api/ai/reset":
            for f in ai_sample_files() + [AI_MODEL]:
                try: os.remove(f)
                except Exception: pass
            if s:
                s.ai_model = ai_base(fetch=False); s.ai_prev = s.ai_model; s.ai_dirty = 0
                threading.Thread(target=s.ai_predict, daemon=True).start()
            return self.send(200, {"ok": True})
        if u.path == "/api/pick_folder":
            w = WIN.get("w")
            if w:
                import webview
                r = w.create_file_dialog(webview.FOLDER_DIALOG)
                return self.send(200, {"folder": fs(r[0]) if r else ""})
            return self.send(200, {"folder": ""})
        if not s: return self.send(400, {"error": T("Najpierw otwórz folder.", "Open a folder first.")})
        if u.path == "/api/mark":
            s.mark(int(b["i"]), bool(b["pick"])); return self.send(200, {"ok": True})
        if u.path == "/api/mark_many":
            n = s.mark_many([int(x) for x in b.get("idx", [])], bool(b.get("pick"))); return self.send(200, {"ok": True, "n": n})
        if u.path == "/api/undo":
            i = s.do_undo()
            if isinstance(i, list): return self.send(200, {"i": i[0] if i else None, "many": [[j, s.label[j] in PICK_LABELS] for j in i]})
            return self.send(200, {"i": i, "pick": (s.label[i] in PICK_LABELS) if i is not None else None})
        if u.path == "/api/seen":
            s.set_seen([int(x) for x in b.get("idx", [])], b.get("pos")); return self.send(200, {"ok": True})
        if u.path == "/api/offsets":
            with s.lock: s.offsets = {k: float(v) for k, v in b.get("offsets", {}).items()}
            s.reorder(); s.save_state(); return self.send(200, {"ok": True})
        if u.path == "/api/export":
            if EXPORT.get("running"): return self.send(400, {"error": T("Eksport już trwa.", "Export is already running.")})
            dest = os.path.join(b["disk"], b["folder"].strip().replace("/", "-"))
            threading.Thread(target=export, args=(s, dest, b.get("who", "Linda"), b.get("src_disk", "")), daemon=True).start()
            return self.send(200, {"ok": True, "dest": dest})
        if u.path == "/api/restart":
            self.send(200, {"ok": True})
            def go():
                time.sleep(0.5)
                if update_check() or UPD_TARGET["dir"]: pass
                restart()
            threading.Thread(target=go, daemon=True).start(); return
        if u.path == "/api/lightroom":
            # otwiera Lightroom Classic z folderem – Lightroom pokazuje okno importu z tym folderem jako źródłem
            p = b.get("path", "")
            if not os.path.isdir(p): return self.send(200, {"error": T("Nie ma takiego folderu.", "This folder does not exist.")})
            if sys.platform == "darwin":
                for app in ("Adobe Lightroom Classic", "Lightroom Classic", "Adobe Lightroom Classic CC"):
                    if subprocess.run(["open", "-a", app, p], capture_output=True).returncode == 0: return self.send(200, {"ok": True})
            elif WIN32:
                import glob
                pf = [os.environ.get(k) for k in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)") if os.environ.get(k)]
                exes = [e for d in pf for e in glob.glob(os.path.join(d, "Adobe", "Adobe Lightroom Classic*", "Lightroom.exe"))]
                if exes:
                    subprocess.Popen([exes[0], os.path.normpath(p)]); return self.send(200, {"ok": True})
            return self.send(200, {"error": T("Nie znalazłem Lightroom Classic na tym komputerze.", "Lightroom Classic was not found on this computer.")})
        if u.path == "/api/reveal":
            p = b.get("path", "")
            if os.path.exists(p):
                if sys.platform == "darwin": subprocess.Popen(["open", p])
                elif WIN32: os.startfile(os.path.normpath(p))
            return self.send(200, {"ok": True})
        return self.send(404, "")

WIN = {}
UPD = {}

def mac_dock_name(name="Lenslie Select"):
    """Nazwa w Docku i w Monitorze aktywności zamiast „python3.x”. Program działa jako proces Pythona,
    więc ustawiamy nazwę wyświetlaną w rejestrze aplikacji macOS (LaunchServices) – tak robią np. Chrome i Java."""
    if sys.platform != "darwin": return
    try:
        from Foundation import NSProcessInfo
        NSProcessInfo.processInfo().setProcessName_(name)
    except Exception as e: log("nazwa procesu:", repr(e))
    guard = os.path.join(SUPPORT, "nazwa-docka.proba")
    if os.path.exists(guard): return   # poprzednia próba zakończyła się awarią – więcej nie próbujemy
    try:
        open(guard, "w").close()
    except Exception: return
    try:
        import ctypes
        ls = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        cf = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        cf.CFStringCreateWithCString.restype = ctypes.c_void_p
        cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
        ls._LSGetCurrentApplicationASN.restype = ctypes.c_void_p
        ls._LSGetCurrentApplicationASN.argtypes = []
        ls._LSSetApplicationInformationItem.restype = ctypes.c_int32
        ls._LSSetApplicationInformationItem.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        key = ctypes.c_void_p.in_dll(ls, "_kLSDisplayNameKey").value
        asn = ls._LSGetCurrentApplicationASN()
        if not asn or not key: return
        val = cf.CFStringCreateWithCString(None, name.encode("utf-8"), 0x08000100)   # kCFStringEncodingUTF8
        ls._LSSetApplicationInformationItem(-2, asn, key, val, None)                   # -2 = bieżąca sesja
    except Exception as e: log("nazwa w Docku:", repr(e))
    finally:
        try: os.remove(guard)
        except Exception: pass

def main():
    # nowsza wersja pobrana wcześniej do Application Support – uruchom ją
    alt = os.path.join(CODE, "selekcja.py")
    if os.path.abspath(HERE) != os.path.abspath(CODE) and os.path.exists(alt) and _v(code_version(alt)) > _v(VERSION):
        os.execv(sys.executable, [sys.executable, alt] + sys.argv[1:])
    if not os.environ.get("LS_NO_UPDATE") and update_check():
        if UPD_TARGET["dir"] and UPD_TARGET["dir"] != HERE:
            os.execv(sys.executable, [sys.executable, os.path.join(UPD_TARGET["dir"], "selekcja.py")] + sys.argv[1:])
        # nowa wersja pobrana – uruchom ją od razu (launcher „.command” ponownie uruchamia uv po kodzie 75)
        if os.environ.get("LS_LAUNCHER"): sys.exit(75)
        os.execv(sys.executable, [sys.executable, os.path.join(HERE, "selekcja.py")] + sys.argv[1:])
    port = int(os.environ.get("LS_PORT", "0"))
    srv = ThreadingHTTPServer(("127.0.0.1", port), H); url = f"http://127.0.0.1:{srv.server_address[1]}/"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    if not os.environ.get("LS_NO_UPDATE"): threading.Thread(target=watch_updates, daemon=True).start()
    if not os.environ.get("LS_NO_LICENSE"): threading.Thread(target=watch_license, daemon=True).start()
    HTML_PAGE["b"] = open(os.path.join(HERE, "selekcja.html"), "rb").read()
    log("start", VERSION, url)
    if len(sys.argv) > 1 and os.path.isdir(sys.argv[1]): SESS["s"] = Session(sys.argv[1])
    if os.environ.get("LS_HEADLESS"):
        print(url, flush=True)
        while True: time.sleep(3600)
    try:
        if sys.platform == "darwin":
            try:   # nazwa w menu i w Docku: „Lenslie Select” zamiast „python”
                from Foundation import NSBundle
                info = NSBundle.mainBundle().infoDictionary()
                info["CFBundleName"] = "Lenslie Select"; info["CFBundleDisplayName"] = "Lenslie Select"
            except Exception as e: log("nazwa:", repr(e))
            mac_dock_name()
        if WIN32:
            try:   # własna ikona na pasku zadań zamiast ikony Pythona
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Lenslie.Select")
            except Exception as e: log("appid:", repr(e))
        import webview
        # okno w tej samej wielkości i miejscu, w jakim zostało zamknięte (pierwszy raz: prawie cały ekran)
        geo_p = os.path.join(SUPPORT, "okno.json"); geo = {}
        try: geo = json.load(open(geo_p, encoding="utf-8"))
        except Exception: pass
        if not geo:
            try:
                sc = webview.screens[0]; geo = {"w": int(sc.width * 0.94), "h": int(sc.height * 0.9), "x": int(sc.width * 0.03), "y": int(sc.height * 0.04)}
            except Exception: geo = {"w": 1440, "h": 920}
        kw = {"width": max(1000, int(geo.get("w", 1440))), "height": max(700, int(geo.get("h", 920)))}
        if "x" in geo and "y" in geo: kw.update(x=int(geo["x"]), y=int(geo["y"]))
        WIN["w"] = webview.create_window("Lenslie Select", url, min_size=(1000, 700), background_color="#0f0f11", **kw)
        cur_geo = dict(geo)
        tmr = {"t": None}
        def save_geo():
            try: atomic_write(geo_p, json.dumps(cur_geo))
            except Exception as e: log("okno:", repr(e))
        def later():   # zapis sekundę po ostatniej zmianie (działa też przy wyjściu przez Cmd+Q)
            if tmr["t"]: tmr["t"].cancel()
            tmr["t"] = threading.Timer(1.0, save_geo); tmr["t"].daemon = True; tmr["t"].start()
        def on_resized(width, height): cur_geo.update(w=width, h=height); later()
        def on_moved(x, y): cur_geo.update(x=x, y=y); later()
        def on_closing():
            save_geo()
            s = SESS.get("s")   # zapis miejsca i przerwanie wczytywania – zamknięcie bez czekania
            if s:
                try: s.save_state()
                except Exception: pass
                s.stop()
        try:
            WIN["w"].events.resized += on_resized; WIN["w"].events.moved += on_moved; WIN["w"].events.closing += on_closing
        except Exception as e: log("zdarzenia okna:", repr(e))
        def set_icon():
            # ikona programu w Docku (zamiast ikony Pythona)
            try:
                from AppKit import NSApplication, NSImage
                ic = next((c for c in (os.path.join(HERE, "AppIcon.icns"), os.path.join(os.getcwd(), "AppIcon.icns")) if os.path.exists(c)), "")
                if os.path.exists(ic): NSApplication.sharedApplication().setApplicationIconImage_(NSImage.alloc().initWithContentsOfFile_(ic))
            except Exception as e: log("ikona:", repr(e))
            mac_dock_name()
        def win_icon():
            try:
                import ctypes
                ico = os.path.join(HERE, "AppIcon.ico")
                if not os.path.exists(ico): return
                u = ctypes.windll.user32
                for _ in range(40):
                    hwnd = u.FindWindowW(None, "Lenslie Select")
                    if hwnd: break
                    time.sleep(0.25)
                if not hwnd: return
                for size, which in ((16, 0), (32, 1), (256, 1)):
                    h = u.LoadImageW(None, ico, 1, size, size, 0x10)   # IMAGE_ICON, LR_LOADFROMFILE
                    if h: u.SendMessageW(hwnd, 0x80, which, h)        # WM_SETICON (0 = mała, 1 = duża)
            except Exception as e: log("ikona win:", repr(e))
        def on_start():
            if WIN32: threading.Thread(target=win_icon, daemon=True).start()
            set_icon()
            try:
                from AppKit import NSApplication
                NSApplication.sharedApplication().activateIgnoringOtherApps_(True)   # okno od razu aktywne – pierwsze kliknięcie działa
            except Exception as e: log("aktywacja:", repr(e))
        webview.start(on_start)
        # okno zamknięte (też Cmd+Q): kończymy od razu, nie czekając na wczytywanie zdjęć w tle
        s = SESS.get("s")
        if s:
            try: s.save_state(); s.stop()
            except Exception: pass
        log("koniec")
        os._exit(0)
    except Exception as e:
        log("okno niedostępne, otwieram przeglądarkę", repr(e)); webbrowser.open(url)
        while True: time.sleep(3600)

if __name__ == "__main__":
    main()
