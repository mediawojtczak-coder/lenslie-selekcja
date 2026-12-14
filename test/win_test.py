# Test Lenslie Select na Windows (GitHub Actions): API bez okna + okno programu ze zrzutem ekranu.
import os, sys, json, time, subprocess, urllib.request, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = pathlib.Path(os.environ.get("OUT", "out")); OUT.mkdir(exist_ok=True)
SAMPLES = pathlib.Path(os.environ["SAMPLES"])
UV = os.environ.get("UV", "uv")
log = []
def L(*a):
    s = " ".join(str(x) for x in a); print(s, flush=True); log.append(s)
def api(port, path, body=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode() if body is not None else None, headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=60).read() or b"{}")
env = dict(os.environ, LS_NO_UPDATE="1", LS_NO_LICENSE="1", LS_HEADLESS="1", LS_PORT="8765")
p = subprocess.Popen([UV, "run", "--script", str(ROOT / "selekcja.py")], env=env, stdout=open(OUT / "headless.log", "w"), stderr=subprocess.STDOUT)
ok = True
try:
    for _ in range(120):
        try: api(8765, "/api/license"); break
        except Exception: time.sleep(2)
    L("license:", api(8765, "/api/license"))
    L("disks:", api(8765, "/api/disks"))
    ls = api(8765, "/api/ls?p=" + urllib.parse.quote(str(SAMPLES).replace("\\", "/"))) if False else None
    import urllib.parse
    ls = api(8765, "/api/ls?p=" + urllib.parse.quote(str(SAMPLES.parent).replace("\\", "/")))
    L("ls:", ls)
    r = api(8765, "/api/open", {"folder": str(SAMPLES).replace("\\", "/")}); L("open:", r)
    for _ in range(90):
        pr = api(8765, "/api/progress")
        if pr["ready"] and pr["previews"] >= pr["total"]: break
        time.sleep(2)
    L("progress:", pr)
    st = api(8765, "/api/state")
    L("state:", {k: st[k] for k in ("folder", "name", "src_disk", "src_root", "os")}, "photos:", len(st["photos"]), st["photos"][:2])
    img = urllib.request.urlopen(f"http://127.0.0.1:8765/img/big/{st['photos'][0]['i']}", timeout=60).read(); L("preview bytes:", len(img))
    (OUT / "preview0.jpg").write_bytes(img)
    L("mark:", api(8765, "/api/mark", {"i": st["photos"][0]["i"], "pick": True}))
    dest = str(pathlib.Path(os.environ["USERPROFILE"]) / "Desktop").replace("\\", "/")
    L("export:", api(8765, "/api/export", {"disk": dest, "folder": "Test eksport", "who": "CI", "src_disk": "C:"}))
    time.sleep(5); ex = api(8765, "/api/export"); L("export state:", ex)
    if ex.get("error"): ok = False
    L("history:", api(8765, "/api/history")[:1])
    for _ in range(60):   # AI: cechy zdjęć i propozycje (numpy + OpenCV na Windows)
        a = api(8765, "/api/progress").get("ai") or {}
        if a.get("done", 0) >= a.get("total", 1) and a.get("ver"): break
        time.sleep(2)
    L("AI:", a); st2 = api(8765, "/api/state"); L("AI zdjęcia:", [(x["n"], x["ai"], x["ap"]) for x in st2["photos"]])
    if not a.get("ver") or not any(x["ai"] for x in st2["photos"]): ok = False
    try: L("log:", (pathlib.Path(os.environ["APPDATA"]) / "Lenslie Selekcja" / "log.txt").read_text(encoding="utf-8")[-1500:])
    except Exception as e: L("log BŁĄD", repr(e))
    L("lightroom:", api(8765, "/api/lightroom", {"path": dest + "/Test eksport"}))
    if not (len(st["photos"]) > 0 and len(img) > 1000): ok = False
except Exception as e:
    L("BŁĄD:", repr(e)); ok = False
finally:
    p.kill()
# okno programu (pywebview / WebView2) + zrzut ekranu – po polsku
sd = pathlib.Path(os.environ["APPDATA"]) / "Lenslie Selekcja"; sd.mkdir(parents=True, exist_ok=True)
(sd / "ustawienia.json").write_text('{"lang": "pl"}', encoding="utf-8")
env2 = dict(os.environ, LS_NO_UPDATE="1", LS_NO_LICENSE="1", LS_PORT="8766")
g = subprocess.Popen([UV, "run", "--script", str(ROOT / "selekcja.py"), str(SAMPLES)], env=env2, stdout=open(OUT / "gui.log", "w"), stderr=subprocess.STDOUT)
time.sleep(75)
try:
    from PIL import ImageGrab
    ImageGrab.grab().save(OUT / "okno.png"); L("zrzut okna zapisany")
except Exception as e: L("zrzut BŁĄD:", repr(e))
L("okno działa:", g.poll() is None)
try:
    l2 = api(8766, "/api/ls?p=" + urllib.parse.quote(os.environ["USERPROFILE"].replace("\\", "/")))
    L("home dirs:", l2["dirs"])
except Exception as e: L("ls home BŁĄD:", repr(e))
g.kill()
(OUT / "wynik.txt").write_text("\n".join(log), encoding="utf-8")
sys.exit(0 if ok else 1)
