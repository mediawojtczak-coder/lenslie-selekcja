# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["numpy", "pillow", "scikit-learn", "onnxruntime", "rawpy", "opencv-python-headless>=4.8,<5.1"]
# ///
"""Lenslie Styl – uczy się, jak Adam poprawia ekspozycję i balans bieli, i robi to sam.
Komendy (wywołuje je wtyczka Lightrooma):
  prep   <lista.tsv>            – robi podglądy i cechy zdjęć (cache)
  predict <lista.tsv> <out.tsv> – zapisuje poprawki dla zdjęć (ścieżka, ekspozycja, temperatura)
  learn  <dane.tsv>             – dopisuje obrobione zdjęcia do nauki i uczy model od nowa
  stats                         – ile zdjęć/sesji zna program
  update                        – pobiera nową wersję programu i wtyczki z GitHuba (jeśli jest)
"""
import sys, os, json, math, hashlib, subprocess, tempfile, time
import numpy as np
from PIL import Image
try: sys.stdout.reconfigure(encoding="utf-8")   # Windows: polskie znaki w odpowiedziach dla wtyczki
except Exception: pass
MAC = sys.platform == "darwin"

def _lang():
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tmp", "jezyk.txt"), encoding="utf-8") as f:
            return "en" if f.read().strip() == "en" else "pl"
    except OSError:
        return "pl"
LANG = _lang()
def T(pl, en): return en if LANG == "en" else pl

def system_lang():
    """Język systemu: pl albo en (Mac: ustawienia regionu, Windows/Linux: locale)."""
    try:
        if MAC:
            out = subprocess.run(["defaults", "read", "-g", "AppleLanguages"], capture_output=True, text=True, timeout=5).stdout
            first = out.replace("(", "").replace('"', "").split()[0] if out.strip() else ""
        else:
            import locale
            first = (locale.getlocale()[0] or "") or os.environ.get("LANG", "")
            if sys.platform == "win32" and not first:
                import ctypes; first = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
        return "pl" if first.lower().startswith("pl") or "polish" in first.lower() else "en"
    except Exception:
        return "pl"

HOME = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HOME, "cache"); os.makedirs(CACHE, exist_ok=True)
DATA = os.path.join(HOME, "dane.npz")
MODEL = os.path.join(HOME, "model.pkl")
LOG = os.path.join(HOME, "log.txt")
APPLIED = os.path.join(HOME, "zastosowane.tsv")   # co ustawił program (ścieżka, ekspozycja, temperatura)
HIST = os.path.join(HOME, "historia.tsv")         # trafność na kolejnych weselach
ONNX = os.path.join(HOME, "dino.onnx")            # „oczy” programu: sieć neuronowa DINOv2 (rozumie, co jest na zdjęciu)
START = os.path.join(HOME, "dino_start.npz")      # gotowe „spojrzenia” sieci na zdjęcia startowe (boot-…)
YUNET = os.path.join(HOME, "yunet.onnx")           # wykrywacz twarzy (OpenCV Zoo, licencja MIT)
NX = 9   # cechy dodatkowe: balans bieli zmierzony przez aparat (z RAW) i kolor skóry na twarzach
MODEL_V = 3
KEYS = ["Exposure2012", "Temperature"]   # suwaki, które program ustawia sam (Tint dawał gorsze wyniki niż preset)
# pozostałe suwaki – na razie tylko zapisywane (zbieramy dane), program ich jeszcze nie ustawia
EXTRA = ["Tint", "Highlights2012", "Shadows2012", "Whites2012", "Blacks2012", "Contrast2012", "Vibrance", "Saturation",
         "HueAdjustmentOrange", "SaturationAdjustmentOrange", "LuminanceAdjustmentOrange",
         "HueAdjustmentYellow", "SaturationAdjustmentYellow", "LuminanceAdjustmentYellow",
         "HueAdjustmentGreen", "SaturationAdjustmentGreen", "LuminanceAdjustmentGreen",
         "HueAdjustmentAqua", "SaturationAdjustmentAqua", "LuminanceAdjustmentAqua",
         "HueAdjustmentBlue", "SaturationAdjustmentBlue", "LuminanceAdjustmentBlue"]
LIMITS = {"Exposure2012": 2.0, "Temperature": 3000, "Tint": 30}

def log(*a):
    with open(LOG, "a", encoding="utf-8") as f: f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(map(str, a)) + "\n")

def key(path):
    try: st = os.stat(path); s = f"{path}|{st.st_size}|{int(st.st_mtime)}"
    except OSError: s = path
    return hashlib.sha1(s.encode()).hexdigest()[:20]

_exif = None
def exif_map():
    """Dane EXIF z Lightrooma (Windows: podgląd z RAW-a ich nie ma) – plik tmp/exif.tsv pisany przez wtyczkę."""
    global _exif
    if _exif is None:
        _exif = {}
        p = os.path.join(HOME, "tmp", "exif.tsv")
        if os.path.exists(p):
            for r in read_tsv(p):
                if len(r) >= 8: _exif[r[0]] = r[1:8]
    return _exif

def preview(path):
    """Mały podgląd RAW-a, 320 px. Mac: sips (jak przy zbieraniu danych). Windows: podgląd zapisany w RAW + EXIF z Lightrooma."""
    out = os.path.join(CACHE, key(path) + ".jpg")
    if not os.path.exists(out):
        if MAC:
            subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions", "70", "-Z", "320", path, "--out", out],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            try: preview_raw(path, out)
            except Exception as e: log("BŁĄD podglądu:", path, repr(e))
    return out if os.path.exists(out) else None

def preview_raw(path, out):
    import io, rawpy
    from PIL import ImageOps
    with rawpy.imread(path) as r:
        t = r.extract_thumb()
        if t.format == rawpy.ThumbFormat.JPEG: im = Image.open(io.BytesIO(t.data))
        else: im = Image.fromarray(t.data)
    old = im.getexif() if hasattr(im, "getexif") else Image.Exif()
    im = ImageOps.exif_transpose(im).convert("RGB"); im.thumbnail((320, 320), Image.LANCZOS)
    ex = Image.Exif(); ifd = {}
    try: ifd = dict(old.get_ifd(0x8769))
    except Exception: pass
    if old.get(0x0110): ex[0x0110] = old.get(0x0110)
    m = exif_map().get(path)
    if m:   # iso, czas (s), przysłona, lampa (0/1), data „RRRR:MM:DD GG:MM:SS”, model, korekta EV
        f = lambda x: float(x) if x not in ("", None) else None
        iso, tt, N, fl, dt, model, bias = f(m[0]), f(m[1]), f(m[2]), m[3], m[4], m[5], f(m[6])
        from fractions import Fraction
        from PIL.TiffImagePlugin import IFDRational
        R = lambda x, d: (lambda q: IFDRational(q.numerator, q.denominator))(Fraction(x).limit_denominator(d))
        if iso: ifd[0x8827] = int(iso)
        if tt: ifd[0x829a] = R(tt, 100000)
        if N: ifd[0x829d] = R(N, 100)
        if bias is not None: ifd[0x9204] = R(bias, 100)
        if fl in ("0", "1"): ifd[0x9209] = int(fl)
        if dt: ifd[0x9003] = dt
        if model: ex[0x0110] = model
    ex[0x8769] = ifd
    im.save(out, "JPEG", quality=70, exif=ex)

def features_img(jpg):
    im = Image.open(jpg); e = im.getexif(); ex = e.get_ifd(0x8769); im = im.convert("RGB")
    a = np.asarray(im.resize((160, max(1, int(160 * im.height / im.width)))), dtype=np.float32) / 255
    L = 0.2126 * a[..., 0] + 0.7152 * a[..., 1] + 0.0722 * a[..., 2]
    f = list(np.percentile(L, [1, 5, 25, 50, 75, 95, 99])) + [L.mean(), L.std(), (L < 0.03).mean(), (L > 0.97).mean()]
    m = a.reshape(-1, 3).mean(0)
    f += list(m) + [m[2] - m[0], m[1] - (m[0] + m[2]) / 2]
    f += list(np.histogram(L, 16, (0, 1))[0] / L.size) + [im.width / im.height]
    num = lambda k: float(ex.get(k, 0) or 0)
    t, N, iso = num(0x829a), num(0x829d), num(0x8827)
    ev = math.log2(N * N / t) - math.log2(iso / 100) if t > 0 and N > 0 and iso > 0 else 0
    f += [ev, math.log2(iso) if iso > 0 else 0, math.log2(t) if t > 0 else 0, N, num(0x9203), num(0x9204), num(0x920a),
          int(num(0x9209)) & 1, num(0xa403), num(0x9208), 1.0 if "ILCE" in str(e.get(0x0110, "")) else 0.0]
    return np.array(f, dtype=np.float64)

def shot_info(jpg):
    """Czas zrobienia (s) i ustawienia aparatu – do wyłapywania serii."""
    from datetime import datetime
    e = Image.open(jpg).getexif(); ex = e.get_ifd(0x8769)
    try:
        t = datetime.strptime(str(ex.get(0x9003) or e.get(0x0132)), "%Y:%m:%d %H:%M:%S").timestamp()
        t += float("0." + str(ex.get(0x9291, "0")).strip() or 0)
    except Exception:
        t = None
    num = lambda k: float(ex.get(k, 0) or 0)
    tt, N, iso = num(0x829a), num(0x829d), num(0x8827)
    ev = math.log2(N * N / tt) - math.log2(iso / 100) if tt > 0 and N > 0 and iso > 0 else 0
    return t, ev, str(e.get(0x0110, "")), int(num(0x9209)) & 1

def series(infos, gap=5.0, dev=0.34):
    """Dzieli zdjęcia na serie: zrobione po sobie (≤ gap s), tym samym aparatem, z tą samą ekspozycją aparatu i tym samym ustawieniem lampy."""
    order = sorted([i for i, x in enumerate(infos) if x[0] is not None], key=lambda i: infos[i][0])
    groups, cur = [], []
    for i in order:
        if cur:
            a = infos[cur[-1]]; b = infos[i]
            if b[0] - a[0] <= gap and b[2] == a[2] and abs(b[1] - a[1]) < dev and b[3] == a[3]:
                cur.append(i); continue
            groups.append(cur)
        cur = [i]
    if cur: groups.append(cur)
    return [g for g in groups if len(g) > 1]

def smooth(P, infos):
    """W obrębie serii wszystkie zdjęcia dostają tę samą poprawkę (medianę serii)."""
    P = P.copy()
    for g in series(infos):
        P[g] = np.median(P[g], axis=0)
    return P

_sess = None
def emb_img(jpg):
    """Wektor 768 liczb: jak sieć neuronowa „widzi” zdjęcie (światło, scena, twarze, kolory)."""
    global _sess
    if _sess is None:
        import onnxruntime as ort
        o = ort.SessionOptions(); o.log_severity_level = 3
        _sess = ort.InferenceSession(ONNX, o, providers=["CPUExecutionProvider"])
    im = Image.open(jpg).convert("RGB"); w, h = im.size; s = 224 / max(w, h)
    im = im.resize((max(14, round(w * s / 14) * 14), max(14, round(h * s / 14) * 14)), Image.BICUBIC)
    a = (np.asarray(im) / 255. - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]
    return _sess.run(None, {"x": a.transpose(2, 0, 1)[None].astype(np.float32)})[0][0].astype(np.float32)

DINO_URL = os.environ.get("LS_DINO_URL", "https://raw.githubusercontent.com/mediawojtczak-coder/lenslie-selekcja/ai-tresc/styl/dino.onnx")
DINO_SHA = "25ddd4f13d0edabc2d9f8ac61f1f66677d6584d456418e7d8c4f0b47816ae7d7"

def ensure_ai():
    """Pobiera „mózg AI” (DINOv2, 88 MB) przy pierwszej nauce – nowy użytkownik nie musi nic robić."""
    if os.path.exists(ONNX): return True
    import urllib.request
    tmp = ONNX + ".pobieranie"
    try:
        h = hashlib.sha256()
        with urllib.request.urlopen(DINO_URL, timeout=30) as r, open(tmp, "wb") as f:
            while True:
                b = r.read(1 << 20)
                if not b: break
                f.write(b); h.update(b)
        if h.hexdigest() != DINO_SHA: log("mózg AI: zła suma kontrolna"); os.remove(tmp); return False
        os.replace(tmp, ONNX); log("mózg AI: pobrany"); return True
    except Exception as e:
        log("mózg AI: pobieranie nieudane", repr(e))
        try: os.remove(tmp)
        except OSError: pass
        return False

def ai_ok():
    if not os.path.exists(ONNX): return False
    try: import onnxruntime; return True
    except Exception: return False

def emb(path=None, k=None):
    k = k or key(path); fp = os.path.join(CACHE, k + ".e.npy")
    if os.path.exists(fp): return np.load(fp)
    j = preview(path) if path else os.path.join(CACHE, k + ".jpg")
    if not j or not os.path.exists(j): return None
    v = emb_img(j); np.save(fp, v); return v

def ensure_E(d):
    """Dopisuje do danych „spojrzenia” sieci (raz, przy pierwszym uruchomieniu nowej wersji)."""
    n = len(d["Y"])
    if "E" in d and len(d["E"]) == n: return d
    E = np.full((n, 768), np.nan, dtype=np.float32)
    st = {}
    if os.path.exists(START):
        z = np.load(START, allow_pickle=True); st = dict(zip([str(i) for i in z["ids"]], z["E"]))
    for i, k in enumerate(d["K"].tolist()):
        k = str(k)
        if k.startswith("boot-"):
            if k[5:] in st: E[i] = st[k[5:]]
        else:
            try:
                v = emb(k=k)
                if v is not None: E[i] = v
            except Exception: pass
    d["E"] = E; np.savez(DATA, **d); log("dane: dodano spojrzenia sieci,", int((~np.isnan(E).any(1)).sum()), "z", n)
    return d

def wb_raw(path):
    """Balans bieli zmierzony przez aparat (zapisany w pliku RAW): log2 R/G, B/G, R/B. Najsilniejsza wskazówka,
    jakie było światło – podgląd z aparatu jest już „wyrównany” automatycznym balansem i tego nie pokazuje."""
    try:
        import rawpy
        with rawpy.imread(path) as r: cm = [float(x) for x in r.camera_whitebalance[:3]]
        if min(cm) <= 0: return [np.nan] * 3
        return [math.log2(cm[0] / cm[1]), math.log2(cm[2] / cm[1]), math.log2(cm[0] / cm[2])]
    except Exception:
        return [np.nan] * 3

_yn = None
def skin_img(jpg):
    """Kolor skóry na twarzach (środek twarzy między oczami a ustami), w przestrzeni Lab: L, a, b, udział twarzy, b−a."""
    global _yn
    try:
        import cv2
        if _yn is None:
            if not os.path.exists(YUNET): return [0.0] + [np.nan] * 5
            _yn = cv2.FaceDetectorYN.create(YUNET, "", (320, 320), 0.6, 0.3, 50)
        im = cv2.imread(jpg)
        if im is None: return [0.0] + [np.nan] * 5
        big = cv2.resize(im, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        _yn.setInputSize((big.shape[1], big.shape[0])); _, f = _yn.detect(big)
        if f is None or len(f) == 0: return [0.0] + [np.nan] * 5
        lab = cv2.cvtColor(big, cv2.COLOR_BGR2LAB).astype(np.float32); px = []; area = 0.0
        for r in f[:5]:
            x, y, w, h = r[:4]; ey = (r[5] + r[7]) / 2; my = (r[11] + r[13]) / 2
            x0, x1 = int(x + 0.25 * w), int(x + 0.75 * w); y0, y1 = int(ey + 0.1 * h), int(my - 0.05 * h)
            if x1 - x0 < 3 or y1 - y0 < 3 or x0 < 0 or y0 < 0: continue
            q = lab[y0:y1, x0:x1].reshape(-1, 3); q = q[(q[:, 0] > 40) & (q[:, 0] < 245)]
            if len(q) < 6: continue
            px.append(q); area += float(w * h) / (big.shape[0] * big.shape[1])
        if not px: return [0.0] + [np.nan] * 5
        m = np.median(np.vstack(px), 0)
        return [float(len(px)), float(m[0]), float(m[1]), float(m[2]), area, float(m[2] - m[1])]
    except Exception:
        return [0.0] + [np.nan] * 5

def extra(path):
    """[R/G, B/G, R/B z aparatu, L, a, b skóry, udział twarzy, b−a skóry, czy jest twarz] – NaN, gdy brak."""
    fp = os.path.join(CACHE, key(path) + ".x.npy")
    if os.path.exists(fp): return np.load(fp)
    j = preview(path)
    sk = skin_img(j) if j else [0.0] + [np.nan] * 5
    v = np.array(wb_raw(path) + sk[1:] + [1.0 if sk[0] > 0 else 0.0], dtype=np.float64)
    np.save(fp, v); return v

def camera_id(path):
    """Model i numer seryjny korpusu (z EXIF podglądu) – żeby odróżnić Twoje aparaty."""
    try:
        j = preview(path)
        e = Image.open(j).getexif(); ex = e.get_ifd(0x8769)
        return (str(e.get(0x0110, "")).strip() + "|" + str(ex.get(0xA431, "")).strip()).strip("|")
    except Exception:
        return ""

def center_nan(A, S):
    """Odejmuje medianę sesji (pomija brakujące wartości)."""
    A = A.copy()
    for s in set(S.tolist()):
        i = S == s
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            m = np.nanmedian(A[i], 0)
        A[i] -= np.where(np.isfinite(m), m, 0)
    return A

def feat(path):
    fp = os.path.join(CACHE, key(path) + ".npy")
    if os.path.exists(fp): return np.load(fp)
    j = preview(path)
    if not j: return None
    v = features_img(j); np.save(fp, v); return v

def read_tsv(p):
    with open(p, encoding="utf-8") as f:
        return [l.rstrip("\n").split("\t") for l in f if l.strip()]

def load_data():
    if not os.path.exists(DATA): return None
    d = np.load(DATA, allow_pickle=True); d = {k: d[k] for k in d.files}
    if "X" not in d or len(d["X"]) != len(d["Y"]):   # starsze dane: cechy dodatkowe nieznane
        X0 = d["X"] if "X" in d else np.zeros((0, NX))
        d["X"] = np.vstack([X0, np.full((len(d["Y"]) - len(X0), NX), np.nan)])[:len(d["Y"])]
    if "Z" not in d or len(d["Z"]) != len(d["Y"]):   # pozostałe suwaki (zbierane od wersji 1.8.2)
        Z0 = d["Z"] if "Z" in d else np.zeros((0, len(EXTRA)))
        d["Z"] = np.vstack([Z0, np.full((len(d["Y"]) - len(Z0), len(EXTRA)), np.nan)])[:len(d["Y"])]
    n = len(d["Y"])
    if "C" not in d or len(d["C"]) != n:   # aparat (od 1.8.3)
        C0 = d["C"].tolist() if "C" in d else []
        d["C"] = np.array((C0 + [""] * n)[:n], dtype=object)
    if "A" not in d or len(d["A"]) != n:   # co ustawił program przed Twoimi poprawkami (od 1.8.3)
        A0 = d["A"] if "A" in d else np.zeros((0, len(KEYS)))
        d["A"] = np.vstack([A0, np.full((n - len(A0), len(KEYS)), np.nan)])[:n]
    return d

def applied_map():
    out = {}
    if os.path.exists(APPLIED):
        for r in read_tsv(APPLIED):
            try: out[r[0]] = [float(r[1]), float(r[2])]
            except (ValueError, IndexError): pass
    return out

def extra_vals(r):
    """Pozostałe suwaki z wiersza nauki (kolumny po temperaturze); brakujące = NaN."""
    z = np.full(len(EXTRA), np.nan)
    for j, x in enumerate(r[2 + len(KEYS):2 + len(KEYS) + len(EXTRA)]):
        try: z[j] = float(x)
        except ValueError: pass
    return z

def train():
    import pickle
    from sklearn.ensemble import HistGradientBoostingRegressor
    d = load_data(); F, Y, S = d["F"], d["Y"], d["S"]
    Fs, Ys = F.copy(), Y.copy()
    for s in set(S):
        i = S == s; Fs[i] -= F[i].mean(0); Ys[i] -= np.median(Y[i], 0)
    Fs = np.hstack([Fs, center_nan(d["X"], S)])   # + balans z aparatu i kolor skóry (względem reszty sesji)
    # wagi: sesje dodane już po starcie (z Twoimi poprawkami po programie) liczą się 3×, a nowsze bardziej niż starsze
    K = d["K"]; w = np.ones(len(Y))
    live = np.array([not str(k).startswith("boot-") for k in K])
    if live.any():
        order = {s: i for i, s in enumerate(dict.fromkeys(S[live].tolist()))}
        n = max(1, len(order) - 1)
        for i in np.where(live)[0]: w[i] = 3.0 + 2.0 * order[S[i]] / n
    hgb = lambda X, y, ww: HistGradientBoostingRegressor(max_iter=400, learning_rate=0.03, max_leaf_nodes=15,
                                                         min_samples_leaf=10, random_state=0).fit(X, y, sample_weight=ww)
    models = {"v": MODEL_V, "f": {k: hgb(Fs, Ys[:, j], w) for j, k in enumerate(KEYS)}}
    if ai_ok():
        try:
            d = ensure_E(d); E = d["E"]; ve = ~np.isnan(E).any(1)
            if ve.sum() >= 300:
                from sklearn.decomposition import PCA
                from sklearn.linear_model import Ridge
                from sklearn.neighbors import KNeighborsRegressor
                from sklearn.preprocessing import normalize
                Ec = E[ve].astype(np.float64); Sv = S[ve]
                for s in set(Sv):
                    i = Sv == s; Ec[i] -= Ec[i].mean(0)
                pca = PCA(32, random_state=0).fit(Ec); X2 = np.hstack([Fs[ve], pca.transform(Ec)])
                models["ai"] = {
                    "pca": pca,
                    "dr": {k: hgb(X2, Ys[ve, j], w[ve]) for j, k in enumerate(KEYS)},
                    "ridge": Ridge(30).fit(Ec, Ys[ve, KEYS.index("Temperature")], sample_weight=w[ve]),
                    "knn": KNeighborsRegressor(25, weights="distance", metric="cosine").fit(normalize(Ec), Ys[ve]),
                }
        except Exception as e:
            log("BŁĄD sieci (zostaje zwykły model):", repr(e))
    with open(MODEL, "wb") as f: pickle.dump(models, f)
    log("nauka:", len(Y), "zdjęć,", len(set(S)), "sesji, mózg AI:", "tak" if "ai" in models else "nie")
    return models

def load_models():
    import pickle
    try:
        with open(MODEL, "rb") as f: m = pickle.load(f)
        if isinstance(m, dict) and m.get("v") == MODEL_V and ("ai" in m or not ai_ok()): return m
        return train()
    except Exception:
        return train()  # brak modelu albo inna wersja bibliotek – uczę od nowa (kilka sekund)

def predict(lst, out):
    rows = read_tsv(lst); paths = [r[0] for r in rows]
    F = [feat(p) for p in paths]; ok = [i for i, v in enumerate(F) if v is not None]
    res = {}
    if ok:
        X = np.array([F[i] for i in ok]); X = X - X.mean(0)
        XX = np.array([extra(paths[i]) for i in ok]); X = np.hstack([X, center_nan(XX, np.zeros(len(ok)))])
        models = load_models()
        med = lambda p: p - np.median(p, axis=0)
        P = med(np.column_stack([models["f"][k].predict(X) for k in KEYS]))
        if "ai" in models:
            try:
                from sklearn.preprocessing import normalize
                a = models["ai"]; E = np.array([emb(paths[i]) for i in ok], dtype=np.float64); Ec = E - E.mean(0)
                X2 = np.hstack([X, a["pca"].transform(Ec)])
                DR = med(np.column_stack([a["dr"][k].predict(X2) for k in KEYS]))
                Kn = med(a["knn"].predict(normalize(Ec)))
                Dt = med(a["ridge"].predict(Ec))
                P = 0.7 * DR + 0.3 * Kn
                P[:, 1] = 0.7 * (0.5 * DR[:, 1] + 0.5 * Dt) + 0.3 * Kn[:, 1]
            except Exception as e:
                log("BŁĄD sieci przy dopasowaniu (użyty zwykły model):", repr(e))
        P -= np.median(P, axis=0)  # przesunięcie względem „typowego” zdjęcia z tej sesji (to ma preset)
        P = smooth(P, [shot_info(preview(paths[i])) for i in ok])  # serie zdjęć dostają te same ustawienia
        for n, i in enumerate(ok):
            res[paths[i]] = {k: float(np.clip(P[n, j], -LIMITS[k], LIMITS[k])) for j, k in enumerate(KEYS)}
    with open(out, "w", encoding="utf-8") as f:   # ścieżka \t zmiana ekspozycji \t zmiana temperatury
        for p, v in res.items():
            f.write(p + "\t" + "\t".join(f"{v[k]:.4f}" for k in KEYS) + "\n")
    log("przewidywanie:", len(paths), "zdjęć, gotowe", len(res))
    wyslij_statystyki(matched=len(res))

def learn(tsv):
    """Wiersz: ścieżka \t sesja \t Exposure2012 \t Temperature \t Tint"""
    ensure_ai()
    d = load_data() or {"F": np.zeros((0, 0)), "Y": np.zeros((0, len(KEYS))), "S": np.array([], dtype=object), "K": np.array([], dtype=object), "X": np.zeros((0, NX)), "Z": np.zeros((0, len(EXTRA))),
                         "C": np.array([], dtype=object), "A": np.zeros((0, len(KEYS)))}
    if ai_ok() and len(d["Y"]): d = ensure_E(d)
    known = {k: i for i, k in enumerate(d["K"].tolist())}; F, Y, S, K, EN, XN, ZN = [], [], [], [], [], [], []; upd = 0
    zupd = False; CN, AN = [], []; apm = applied_map()
    for r in read_tsv(tsv):
        p, s = r[0], r[1]
        try: y = [float(x) for x in r[2:2 + len(KEYS)]]
        except ValueError: continue
        k = key(p)
        if k in known:  # zdjęcie już znane – zapamiętaj nowsze (poprawione) ustawienia
            i = known[k]
            if not np.allclose(d["Y"][i], y): d["Y"][i] = y; upd += 1
            z = extra_vals(r)
            if not np.isnan(z).all() and not np.array_equal(np.nan_to_num(d["Z"][i], nan=-999), np.nan_to_num(z, nan=-999)): d["Z"][i] = z; zupd = True
            if p in apm and np.isnan(d["A"][i]).all(): d["A"][i] = apm[p]; zupd = True
            if not d["C"][i]: d["C"][i] = camera_id(p); zupd = True
            continue
        v = feat(p)
        if v is None: continue
        e = None
        if ai_ok():
            try: e = emb(p)
            except Exception: e = None
        F.append(v); Y.append(y); S.append(s); K.append(k); EN.append(e if e is not None else np.full(768, np.nan, np.float32))
        XN.append(extra(p)); ZN.append(extra_vals(r)); CN.append(camera_id(p)); AN.append(apm.get(p, [np.nan] * len(KEYS)))
    if F or upd or zupd:
        F0 = d["F"] if d["F"].size else np.zeros((0, len(F[0])))
        if F:
            E0 = d["E"] if "E" in d and len(d["E"]) == len(d["Y"]) else np.full((len(d["Y"]), 768), np.nan, np.float32)
            d = {"F": np.vstack([F0, F]), "Y": np.vstack([d["Y"], Y]), "S": np.concatenate([d["S"], np.array(S, dtype=object)]),
                 "K": np.concatenate([d["K"], np.array(K, dtype=object)]), "E": np.vstack([E0, np.array(EN, np.float32)]),
                 "X": np.vstack([d["X"] if "X" in d else np.full((len(d["Y"]), NX), np.nan), np.array(XN)]),
                 "Z": np.vstack([d["Z"], np.array(ZN)]),
                 "C": np.concatenate([d["C"], np.array(CN, dtype=object)]), "A": np.vstack([d["A"], np.array(AN, dtype=float)])}
        np.savez(DATA, **d)
    log("nauka – nowe zdjęcia:", len(F), "zaktualizowane:", upd)
    train()
    raport = measure(tsv)
    wyslij_statystyki(learned=len(F) + upd)
    print(T(f"Dodano {len(F)} zdjęć, zaktualizowano {upd}. Program zna teraz {len(d['Y'])} zdjęć z {len(set(d['S']))} sesji.",
            f"Added {len(F)} photos, updated {upd}. Lenslie Styl now knows {len(d['Y'])} photos from {len(set(d['S']))} wedding{'' if len(set(d['S'])) == 1 else 's'}.") + raport)

def ocena():
    """Uczciwa trafność: każda sesja sprawdzana modelem nauczonym BEZ niej. Wynik: OCENA|sesje|program%|preset%"""
    from sklearn.ensemble import HistGradientBoostingRegressor
    d = load_data()
    if d is None: print("OCENA|0|0|0"); return
    S = d["S"]; live = np.array([not str(k).startswith("boot-") for k in d["K"]])
    if live.sum() >= 30: S = S.copy(); keep = live
    else: keep = np.ones(len(S), bool)
    F, Y = d["F"].copy(), d["Y"].copy(); Fs, Ys = F.copy(), Y.copy()
    for s in set(S):
        i = S == s; Fs[i] -= F[i].mean(0); Ys[i] -= np.median(Y[i], 0)
    Fs = np.nan_to_num(np.hstack([Fs, center_nan(d["X"], S)]))
    sess = [s for s in dict.fromkeys(S[keep].tolist()) if (S == s).sum() >= 30]
    if len(set(S)) < 2 or not sess: print(f"OCENA|{len(set(S))}|0|0"); return
    hit = base = tot = 0
    for s in sess[-6:]:
        te = S == s; tr = ~te
        P = np.column_stack([HistGradientBoostingRegressor(max_iter=300, learning_rate=0.04, max_leaf_nodes=15, min_samples_leaf=10,
                             random_state=0).fit(Fs[tr], Ys[tr, j]).predict(Fs[te]) for j in range(len(KEYS))])
        P -= np.median(P, 0)
        ok = lambda D: (np.abs(D[:, 0]) <= 0.25) & (np.abs(D[:, 1]) <= 300)
        hit += ok(Ys[te] - P).sum(); base += ok(Ys[te]).sum(); tot += te.sum()
    print(f"OCENA|{len(set(S))}|{100 * hit / tot:.0f}|{100 * base / tot:.0f}")

def measure(tsv):
    """Porównuje to, co ustawił program, z Twoimi końcowymi ustawieniami – ile zdjęć zostawiłeś bez zmian."""
    if not os.path.exists(APPLIED): return ""
    applied = {}
    for r in read_tsv(APPLIED):
        try: applied[r[0]] = (float(r[1]), float(r[2]))
        except (ValueError, IndexError): pass
    de, dt, sesja, used = [], [], "", set()
    for r in read_tsv(tsv):
        if r[0] in applied:
            try: e, t = float(r[2]), float(r[3])
            except ValueError: continue
            de.append(abs(e - applied[r[0]][0])); dt.append(abs(t - applied[r[0]][1])); sesja = r[1]; used.add(r[0])
    if len(de) < 5: return ""
    de, dt = np.array(de), np.array(dt)
    bez = 100 * ((de < 0.05) & (dt < 50)).mean()
    ok = 100 * ((de <= 0.25) & (dt <= 300)).mean()
    with open(APPLIED, "w", encoding="utf-8") as f:   # zmierzone zdjęcia usuwamy z listy
        for p, v in applied.items():
            if p not in used: f.write(f"{p}\t{v[0]}\t{v[1]}\n")
    nazwa = os.path.basename(os.path.dirname(sesja)) if os.path.basename(sesja).lower() in ("po selekcji", "do selekcji") else os.path.basename(sesja)
    with open(HIST, "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d')}\t{nazwa}\t{len(de)}\t{bez:.0f}\t{ok:.0f}\t{de.mean():.2f}\t{dt.mean():.0f}\n")
    out = T(f"\n\nTRAFNOŚĆ NA TEJ SESJI ({len(de)} zdjęć):\n• bez Twoich zmian: {bez:.0f}%\n• prawie trafione (±0,25 EV i ±300 K): {ok:.0f}%\n"
            f"• średnia Twoja poprawka: {de.mean():.2f} EV, {dt.mean():.0f} K",
            f"\n\nHIT RATE ON THIS WEDDING ({len(de)} photos):\n• left unchanged by you: {bez:.0f}%\n• nearly right (±0.25 EV and ±300 K): {ok:.0f}%\n"
            f"• your average correction: {de.mean():.2f} EV, {dt.mean():.0f} K")
    hist = read_tsv(HIST)
    if len(hist) > 1:
        out += T("\n\nPoprzednie sesje (prawie trafione): ", "\n\nPrevious weddings (nearly right): ") + ", ".join(f"{h[1][:18]} {h[4]}%" for h in hist[-6:-1])
    return out

# ---------- licencja: Lenslie Styl to dodatek do konta Lenslie Select ----------
SERVER = os.environ.get("LS_SERVER", "https://pick.lenslie.com").rstrip("/")
LIC = os.path.join(HOME, "licencja.json")
OFFLINE_DAYS = 7
def select_lic_file():
    if MAC: return os.path.expanduser("~/Library/Application Support/Lenslie Selekcja/licencja.json")
    if sys.platform == "win32": return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Lenslie Selekcja", "licencja.json")
    return os.path.expanduser("~/.lenslie-selekcja/licencja.json")

def api(path, payload):
    import urllib.request, urllib.error
    req = urllib.request.Request(SERVER + path, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": "LenslieStyl"})
    try:
        r = urllib.request.urlopen(req, timeout=12); return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read() or b"{}")
        except Exception: return e.code, {}
    except Exception as e:
        log("serwer niedostępny", path, repr(e)); return 0, None

def lic_load(p=None):
    try:
        with open(p or LIC, encoding="utf-8") as f: return json.load(f)
    except Exception: return {}

def lic_save(d):
    tmp = LIC + ".nowy"
    with open(tmp, "w", encoding="utf-8") as f: json.dump(d, f)
    os.replace(tmp, LIC)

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

def licencja():
    """LIC|stan|email|token – stan: ok | brak_stylu | login | offline"""
    if os.environ.get("LS_NO_LICENSE"): print("LIC|ok||"); return
    d = lic_load()
    if not d.get("license"):   # zalogowany Lenslie Select na tym komputerze → bez drugiego logowania
        s = lic_load(select_lic_file())
        if s.get("license"): d = {"license": s["license"], "email": s.get("email", "")}
    if not d.get("license"): print("LIC|login||"); return
    code, r = api("/api/status", {"license": d["license"], "device": device_id(), "name": device_name(), "app": "styl"})
    if code == 200 and r:
        if r.get("license"): d["license"] = r["license"]   # licencja przypisana do tego komputera
        d.update(status=r.get("status"), styl=bool(r.get("styl")), email=r.get("email", d.get("email", "")), checked=time.time())
        if d["styl"]: d["last_ok"] = time.time()   # sam abonament Styl wystarczy (Select nie jest wymagany)
        lic_save(d)
    elif code == 401:   # nieważna licencja albo konto zalogowane na innym komputerze (limit komputerów)
        d = {"kicked": time.time()} if (r or {}).get("error") == "device" else {}; lic_save(d); print("LIC|" + ("wylogowany" if d else "login") + "||"); return
    if d.get("status") is None and d.get("styl") is None: st = "offline"
    elif not d.get("styl"): st = "brak_stylu"
    elif time.time() - d.get("last_ok", 0) > OFFLINE_DAYS * 86400: st = "offline"
    else: st = "ok"
    if code == 0 and time.time() - d.get("last_ok", 0) <= OFFLINE_DAYS * 86400 and d.get("styl"): st = "ok"   # bez internetu: 7 dni działa
    print(f"LIC|{st}|{d.get('email', '')}|{d.get('license', '')}")

# ---------- statystyki dla panelu Lenslie (same liczby: bez zdjęć, nazw plików i ustawień) ----------
def wyslij_statystyki(matched=0, learned=0):
    try:
        import urllib.request, re
        cp = os.path.join(HOME, "licznik.json")
        c = lic_load(cp) or {}
        c["matched"] = int(c.get("matched", 0)) + int(matched); c["learned"] = int(c.get("learned", 0)) + int(learned)
        if matched: c["match_runs"] = int(c.get("match_runs", 0)) + 1
        with open(cp, "w", encoding="utf-8") as f: json.dump(c, f)
        if os.environ.get("LS_NO_LICENSE"): return
        lic = lic_load().get("license") or lic_load(select_lic_file()).get("license")
        if not lic: return
        d = load_data(); known, sess = (0, 0) if d is None else (len(d["Y"]), len(set(d["S"])))
        ver = ""
        try:
            m = re.search(r"major = (\d+), minor = (\d+), revision = (\d+)", open(os.path.join(HOME, "LenslieStyl.lrplugin", "Info.lua"), encoding="utf-8").read())
            if m: ver = ".".join(m.groups())
        except Exception: pass
        acc = None
        try:
            rows = read_tsv(os.path.join(HOME, "historia.tsv"))
            if rows: acc = int(float(rows[-1][4]))
        except Exception: pass
        body = {"app": "styl", "ver": ver, "os": "win" if sys.platform == "win32" else "mac", "known": known, "sessions": sess,
                "matched": c["matched"], "learned": c["learned"], "match_runs": c.get("match_runs", 0), "acc": acc, "ai": bool(ai_ok())}
        req = urllib.request.Request(SERVER + "/api/stats", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "User-Agent": "LenslieStyl/" + ver, "x-license": lic})
        urllib.request.urlopen(req, timeout=4).read()
    except Exception as e:
        log("statystyki niewysłane", repr(e))

def login(email):
    code, r = api("/api/login", {"email": email, "lang": LANG, "app": "styl"})
    if code == 200 and r and r.get("ticket"):
        d = lic_load(); d["ticket"] = r["ticket"]; d["email"] = email; lic_save(d); print("LOGIN|kod"); return
    print("LOGIN|" + ((r or {}).get("error") or ("offline" if code == 0 else "blad")))

def kod(code_):
    d = lic_load()
    code, r = api("/api/verify", {"ticket": d.get("ticket", ""), "code": code_, "device": device_id(), "name": device_name(), "app": "styl", "lang": LANG})
    if code == 200 and r and r.get("license"):
        lic_save({"license": r["license"], "email": r.get("email", ""), "status": r.get("status"), "styl": bool(r.get("styl")),
                  "last_ok": time.time() if r.get("styl") else 0, "checked": time.time()})
        print("KOD|ok"); return
    print("KOD|" + ((r or {}).get("error") or "blad"))

REPO = os.environ.get("LS_STYL_REPO", "https://raw.githubusercontent.com/mediawojtczak-coder/lenslie-selekcja/main/styl/")

def update():
    """Porównuje sumy kontrolne plików z wersją na GitHubie i pobiera tylko zmienione. Dane i model (nauka) nigdy nie są ruszane."""
    import urllib.request
    get = lambda n: urllib.request.urlopen(urllib.request.Request(REPO + n.replace(" ", "%20") + f"?t={int(time.time())}", headers={"Cache-Control": "no-cache"}), timeout=8).read()
    try: info = json.loads(get("version.json"))
    except Exception as e:
        log("aktualizacja niedostępna:", repr(e)); print("BEZ ZMIAN"); return
    changed = []
    for name, sha in info.get("files", {}).items():
        if ".." in name or name.startswith("/"): continue
        path = os.path.join(HOME, name)
        cur = hashlib.sha256(open(path, "rb").read()).hexdigest() if os.path.exists(path) else ""
        if cur == sha: continue
        data = get(name)
        if hashlib.sha256(data).hexdigest() != sha: log("aktualizacja: zła suma", name); print("BEZ ZMIAN"); return
        changed.append((path, data, name))
    for path, data, _ in changed:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".nowy"; open(tmp, "wb").write(data); os.replace(tmp, path)
    if not changed: print("BEZ ZMIAN"); return
    plugin = any(n.startswith("LenslieStyl.lrplugin/") for _, _, n in changed)
    log("zaktualizowano do", info.get("version"), [n for _, _, n in changed])
    notes = info.get("notes_en", info.get("notes", "")) if LANG == "en" else info.get("notes", "")
    print("AKTUALIZACJA|" + str(info.get("version", "")) + "|" + ("1" if plugin else "0") + "|" + notes.replace("\n", " / "))

if __name__ == "__main__":
    c = sys.argv[1] if len(sys.argv) > 1 else "stats"
    try:
        if c == "prep":
            ai = ai_ok()
            for r in read_tsv(sys.argv[2]):
                if feat(r[0]) is not None:
                    try: extra(r[0])
                    except Exception as e: log("BŁĄD cech dodatkowych:", repr(e))
                if ai and os.path.exists(os.path.join(CACHE, key(r[0]) + ".npy")):
                    try: emb(r[0])
                    except Exception as e: log("BŁĄD sieci:", repr(e)); ai = False
        elif c == "predict": predict(sys.argv[2], sys.argv[3])
        elif c == "learn": learn(sys.argv[2])
        elif c == "train": train()
        elif c == "ocena": ocena()
        elif c == "ai": print("OK" if ensure_ai() else "BRAK")
        elif c == "jezyk": print("JEZYK|" + system_lang())
        elif c == "licencja": licencja()
        elif c == "login": login(sys.argv[2].strip().lower())
        elif c == "kod": kod(sys.argv[2].strip())
        elif c == "update": update()
        else:
            d = load_data(); n, ns = (0, 0) if d is None else (len(d["Y"]), len(set(d["S"])))
            print(T(f"Program zna {n} zdjęć z {ns} sesji.", f"{n} photos from {ns} wedding{'' if ns == 1 else 's'}.") + (T(" Mózg AI: włączony.", " AI model: on.") if ai_ok() else ""))
    except Exception as e:
        log("BŁĄD", c, repr(e)); print(T("BŁĄD:", "ERROR:"), e); sys.exit(1)
