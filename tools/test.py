#!/usr/bin/env python3
"""What the gallery must turn down, and what it must let through: python -I tools/test.py. It writes only in a temporary folder."""
import argparse, importlib.util, io, json, os, pathlib, sys, tempfile, zipfile
from PIL import Image

spec = importlib.util.spec_from_file_location("gallery", pathlib.Path(__file__).with_name("gallery.py"))
g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
failures = 0


def told(name, ok, detail=""):
    global failures
    failures += not ok
    print("✔" if ok else "✘", name, "" if ok else detail)


def image(kind="JPEG", **more):
    b = io.BytesIO(); Image.new("RGB", (64, 36), "#d9793f").save(b, kind, **more); return b.getvalue()


JPG = image()
exif = Image.Exif(); exif[0x010F] = "SecretPhone"; exif[0x8825] = {1: "N", 2: (12.0, 3.0, 4.0)}
NOTED = image(exif=exif)
T = {"api": 1, "name": "Trap", "author": "Ana", "about": "x", "colors": {"accent": "#d9793f"}, "wallpaper": "a.jpg"}
W = {"api": 1, "name": "Calm", "author": "Ana", "about": "x", "day": "a.jpg"}
L = {"api": 1, "name": "Tall", "author": "Ana", "about": "x", "clock": {"place": "left", "size": 1.4, "stack": True}, "card": "bare"}


def sent(folder, files, links=(), by="ana", reviewed=False, packed=zipfile.ZIP_STORED):
    f = folder / "sent.zip"
    with zipfile.ZipFile(f, "w", packed) as z:
        for n, raw in files.items(): z.writestr(n, json.dumps(raw) if isinstance(raw, dict) else raw)
        for n, to in links:
            i = zipfile.ZipInfo(n); i.external_attr = 0o120777 << 16; z.writestr(i, to)
    return judged(folder, f, by, reviewed)


def judged(folder, f, by="ana", reviewed=False):
    out = sys.stdout; sys.stdout = io.StringIO()
    try: g.check(argparse.Namespace(file=f, output=folder / "out", by=by, reviewed=reviewed))
    finally: sys.stdout = out
    return json.loads((folder / "out/verdict.json").read_text())


with tempfile.TemporaryDirectory() as t:
    t = pathlib.Path(t); g.PIECES = t / "pieces"
    for name, files, links in [
        ("a name that climbs out", {"t/theme.json": T, "t/a.jpg": JPG, "t/../../evil.txt": "x"}, ()),
        ("an absolute name", {"/etc/evil": "x", "t/theme.json": T, "t/a.jpg": JPG}, ()),
        ("a link", {"t/theme.json": T, "t/a.jpg": JPG}, [("t/s", "/etc/passwd")]),
        ("code nobody has read", {"t/theme.json": {**T, "views": {"bar": "Bar.qml"}}, "t/a.jpg": JPG, "t/Bar.qml": "import QtQuick"}, ()),
        ("code nobody names", {"t/theme.json": T, "t/a.jpg": JPG, "t/more/run.sh": "x"}, ()),
        ("orders in the manifest", {"t/theme.json": {**T, "apps": {"fileActions": [{"run": ["sh", "-c", "x"]}]}}, "t/a.jpg": JPG}, ()),
        ("something that isn’t an image", {"t/theme.json": T, "t/a.jpg": "import QtQuick"}, ()),
        ("an image of another kind", {"t/theme.json": T, "t/a.jpg": image("PNG")}, ()),
        ("parts from outside", {"t/theme.json": {**T, "api": 2, "parts": {"from": "../../x", "list": ["../../.ssh"]}}, "t/a.jpg": JPG}, ()),
        ("a manifest of odd shapes", {"t/theme.json": {**T, "views": [1], "wallpapers": 7}, "t/a.jpg": JPG}, ()),
        ("a manifest that is a list", {"t/theme.json": "[1]", "t/a.jpg": JPG}, ()),
        ("a wallpaper that is missing", {"t/theme.json": T}, ()),
        ("a color with something behind", {"t/theme.json": {**T, "colors": {"accent": "#d9793f; x"}}, "t/a.jpg": JPG}, ()),
        ("files that aren’t needed", {"t/wallpaper.json": W, "t/a.jpg": JPG, "t/b.jpg": JPG}, ()),
        ("a style of its own invention", {"t/lock.json": {**L, "clock": {"place": "x; rm"}}}, ()),
        ("a piece without a signature", {"t/wallpaper.json": {**W, "author": ""}, "t/a.jpg": JPG}, ()),
    ]:
        r = sent(t, files, links); told("turns down " + name, not r["ok"], r)
    r = sent(t, {"t/theme.json": T, "t/a.jpg": b"\0" * 200_000_000}, packed=zipfile.ZIP_DEFLATED); told("turns down a bomb", not r["ok"], r)
    (t / "no.zip").write_text("no"); told("turns down what isn’t a .zip", not judged(t, t / "no.zip")["ok"])

    r = sent(t, {"t/wallpaper.json": W, "t/a.jpg": NOTED}); told("accepts a wallpaper", r["ok"], r)
    told("without where it was taken", b"SecretPhone" in NOTED and b"SecretPhone" not in (t / "out/piece/a.jpg").read_bytes())
    told("accepts a lock screen", sent(t, {"t/lock.json": L})["ok"])
    r = sent(t, {"t/theme.json": {**T, "views": {"bar": "Bar.qml"}}, "t/a.jpg": JPG, "t/Bar.qml": "import QtQuick"}, reviewed=True)
    told("accepts code once read, and says so", r["ok"] and r["code"], r)

    # its place, and whose it is
    sent(t, {"t/wallpaper.json": {**W, "about": "[x](http://bad.example) @everyone <img src=x>"}, "t/a.jpg": JPG})
    g.HERE = t; g.place(argparse.Namespace(folder=t / "out", issue=7))
    said = (t / "out/request.md").read_text()
    told("puts it in its place", (t / "pieces/wallpaper/calm/piece.json").is_file())
    told("and what it says can’t call anyone or link anywhere", "](http" not in said and "@everyone" not in said and "<img src=x" not in said, said)
    told("nobody else can replace it", not sent(t, {"t/wallpaper.json": W, "t/a.jpg": JPG}, by="other")["ok"])
    r = sent(t, {"t/wallpaper.json": W, "t/a.jpg": JPG}); told("its owner can, as the next version", r["ok"] and r["version"] == 2, r)

    # the form: only one file, and only from where GitHub keeps them
    for name, body in [("nothing", "hello"), ("another site", "https://example.com/user-attachments/files/1/a.zip"),
                       ("a lookalike", "https://github.com.example.com/user-attachments/files/1/a.zip"), ("two files", "https://github.com/user-attachments/files/1/a.zip https://github.com/user-attachments/files/2/b.zip")]:
        os.environ["BODY"] = body; told("does not go looking for " + name, len(set(g.LINK.findall(body))) != 1)
    told("finds the one of the form", g.LINK.findall("### The file\n\n[calm.zip](https://github.com/user-attachments/files/123/calm.zip)\n") == ["https://github.com/user-attachments/files/123/calm.zip"])
print("✘ %d wrong" % failures if failures else "✔ all right"); sys.exit(failures > 0)
