#!/usr/bin/env python3
"""The NakarOS gallery: checks what people send and builds what the Themes app reads.

    gallery.py check FILE.zip OUTPUT --by LOGIN [--reviewed]    checks one piece; OUTPUT gets the piece and verdict.json
    gallery.py receive OUTPUT --by LOGIN [--reviewed]           the same with the file linked in $BODY, what the form sent
    gallery.py place FOLDER [--issue N]                         puts what `check` left in FOLDER in pieces/, and writes what to answer
    gallery.py build OUTPUT --nakaros FOLDER                    index.json, packs/ and previews/ from pieces/

What arrives is from strangers: nothing in it is ever run, and only known names and values get through."""
import argparse, hashlib, io, json, os, pathlib, re, shutil, sys, urllib.request, warnings, zipfile
from PIL import Image, ImageOps

HERE = pathlib.Path(__file__).resolve().parent.parent
PIECES = HERE / "pieces"
KINDS = {"theme": "theme.json", "wallpaper": "wallpaper.json", "lock": "lock.json"}
MOST = 25_000_000                       # one file, as GitHub takes it
OPEN = 60_000_000                       # once unpacked
IMAGES, FILMS, FONTS, NOTES = {".jpg", ".png", ".webp"}, {".mp4", ".webm"}, {".ttf", ".otf"}, {".txt", ".md"}
COLOR = re.compile(r"#[0-9a-fA-F]{6}")
NAME = re.compile(r"[A-Za-z0-9_][\w.-]*", re.A)
TINTS = {"surface", "raised", "text", "muted", "accent", "onAccent", "line"}
Image.MAX_IMAGE_PIXELS = 60_000_000
warnings.simplefilter("error", Image.DecompressionBombWarning)


class No(Exception):
    """Why a piece can't be accepted, in words for whoever sent it."""


def want(ok, why):
    if not ok:
        raise No(why)


def is_id(s):
    return isinstance(s, str) and re.fullmatch(r"[a-z][a-z0-9-]{0,59}", s) is not None


def slug(name):
    import unicodedata
    s = unicodedata.normalize("NFD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:40].strip("-")
    return s if s[:1].isalpha() else ("piece-" + s).strip("-")


def words(v, most, why):
    v = v.strip() if isinstance(v, str) else ""
    want(1 <= len(v) <= most and v.isprintable(), why)
    return v


def number(v, a, b):
    return v is None or isinstance(v, (int, float)) and not isinstance(v, bool) and a <= v <= b


def dig(v, *path):
    for p in path:
        v = v.get(p) if isinstance(v, dict) else None
    return v


# ---------- what each kind may say ----------
def lock_style(v):
    c = v.get("clock")
    return (c is None or isinstance(c, dict)) and dig(c, "place") in (None, "center", "top", "left", "corner") and number(dig(c, "size"), .6, 1.8) \
        and dig(c, "stack") in (None, True, False) and dig(c, "color") in (None, "white", "accent") and number(v.get("veil"), 0, .8) and v.get("card") in (None, "card", "bare")


def theme(v, files, reviewed):
    """The same rules as base/Theme.qml, plus that whatever it names is there."""
    parts = v.get("parts") or {}
    borrowed = parts.get("list") or []
    want(isinstance(borrowed, list) and all(isinstance(n, str) and NAME.fullmatch(n) for n in borrowed), "What it takes from another theme can’t be read.")
    want(not borrowed or parts.get("from") == "tide", "It takes parts from a theme that doesn’t come with NakarOS.")
    want(not {f.split("/")[0] for f in files} & set(borrowed), "It says that it takes from NakarOS something that it also brings.")

    def there(f):
        return isinstance(f, str) and all(NAME.fullmatch(p) for p in f.split("/")) and (f in files or f.split("/")[0] in borrowed)
    for where in ((), ("dark",)):
        colors = dig(v, *where, "colors") or {}
        want(isinstance(colors, dict) and all(k in TINTS and isinstance(c, str) and COLOR.fullmatch(c) for k, c in colors.items()), "One of its colors isn’t valid.")
        wall = dig(v, *where, "wallpaper")
        want(wall is None or there(wall), "Its wallpaper is missing.")
    want(dig(v, "wallpaper"), "It has no wallpaper.")
    for w in v.get("wallpapers") or []:
        want(isinstance(w, dict) and there(w.get("day")) and (w.get("night") is None or there(w["night"])), "One of its wallpapers is missing.")
    for f in list((v.get("views") or {}).values()) + list(v.get("fonts") or []) + ([v["entry"]] if v.get("entry") else []):
        want(there(f), f"The file “{f}” is missing.")
    want(number(v.get("radius"), 0, 40), "Its corner radius isn’t valid.")
    code = any(pathlib.Path(f).suffix.lower() not in IMAGES | FILMS | FONTS | NOTES | {".json", ".jpeg"} for f in files) \
        or bool(dig(v, "apps", "fileActions")) or bool(dig(v, "dark", "apps", "fileActions"))
    want(not code or reviewed, "It includes code, so a person has to read it before it can be published. That can take a while.")
    return code


def photo(raw, suffix):
    """Checks that it is an image and returns it without notes: where it was taken, with which phone…"""
    try:
        i = Image.open(io.BytesIO(raw))
        want({"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}.get(i.format) == suffix, "One of its images isn’t what its name says.")
        want(max(i.size) <= 8192, "One of its images is over 8192 pixels.")
        i.load()
    except No:
        raise
    except Exception:
        raise No("One of its images can’t be opened.")
    if not (i.getexif() or i.info.get("exif") or i.info.get("xmp") or i.info.get("comment")):
        return raw
    out, color = io.BytesIO(), i.info.get("icc_profile")
    turned = ImageOps.exif_transpose(i)
    for k in ("exif", "xmp", "comment", "XML:com.adobe.xmp"):
        turned.info.pop(k, None)
    turned.save(out, {".jpg": "JPEG", ".png": "PNG", ".webp": "WEBP"}[suffix], icc_profile=color, **({} if suffix == ".png" else {"quality": 94}))
    return out.getvalue()


def opened(file):
    """What the file has inside, as {path: content}, without writing anything."""
    want(file.stat().st_size <= MOST, "It’s over 25 MB.")
    try:
        z = zipfile.ZipFile(file)
    except zipfile.BadZipFile:
        raise No("It isn’t a .zip file. In the Themes app, “Share in the gallery” leaves the right one ready.")
    all_, total = {}, 0
    for i in z.infolist():
        if i.is_dir() or i.filename.startswith("__MACOSX/") or i.filename.endswith((".DS_Store", "Thumbs.db")):
            continue
        parts = i.filename.split("/")
        want(all(NAME.fullmatch(p) for p in parts) and len(parts) <= 6, f"The name “{i.filename[:80]}” can’t be used.")
        want((i.external_attr >> 16) & 0o170000 in (0, 0o100000), "It contains something that isn’t a file.")
        total += i.file_size
        want(total <= OPEN and len(all_) < 300, "It’s too big inside.")
        with z.open(i) as f:
            raw = f.read(i.file_size + 1)
        want(len(raw) == i.file_size, "The file is damaged.")
        all_[i.filename] = raw
    for kind, manifest in KINDS.items():
        for at in [f for f in all_ if f.split("/")[-1] == manifest and f.count("/") <= 1]:
            root = at[:-len(manifest)]
            return kind, {f[len(root):]: raw for f, raw in all_.items() if f.startswith(root)}
    raise No("It isn’t a theme, a wallpaper or a lock screen.")


def sound(kind, files, reviewed=False):
    """Checks a piece already opened and returns its manifest and whether it has code. Leaves its images without notes."""
    try:
        v = json.loads(files[KINDS[kind]])
    except (KeyError, ValueError):
        raise No("What it says about itself can’t be read.")
    want(isinstance(v, dict) and v.get("api") in ((1, 2) if kind == "theme" else (1,)), "It’s for another version of NakarOS.")
    v["name"] = words(v.get("name"), 40, "It needs a name of up to 40 characters.")
    v["author"] = words(v.get("author"), 40, "It needs to be signed. In the Themes app, “Share in the gallery” asks for it.")
    v["about"] = words(v.get("about"), 200, "It needs a description of up to 200 characters.")
    v.pop("gallery", None)
    code = False
    if kind == "theme":
        code = theme(v, files, reviewed)
    else:
        named = {v[k] for k in ("day", "night") if v.get(k) is not None}
        want(all(isinstance(f, str) and f in files and pathlib.Path(f).suffix in IMAGES for f in named), "One of its images is missing.")
        want(set(files) == named | {KINDS[kind]}, "It has files that aren’t needed.")
        want(kind == "lock" or v.get("day"), "It has no image.")
        want(kind == "wallpaper" or lock_style(v), "The style of the lock screen isn’t valid.")
    for f in files:
        if pathlib.Path(f).suffix.lower() in IMAGES:
            files[f] = photo(files[f], pathlib.Path(f).suffix.lower())
    files[KINDS[kind]] = (json.dumps(v, indent=2, ensure_ascii=False) + "\n").encode()
    return v, code


def check(a):
    a.output.mkdir(parents=True, exist_ok=True)
    said = {"ok": False}
    try:
        kind, files = opened(a.file)
        v, code = sound(kind, files, a.reviewed)
        id_ = slug(v["name"])
        want(is_id(id_), "It needs a name with letters.")
        before = PIECES / kind / id_ / "piece.json"
        version = 1
        if before.is_file():
            old = json.loads(before.read_text())
            want(old["by"] == a.by, f"There is already a {kind} called “{v['name']}” by someone else. Choose another name.")
            version = old["version"] + 1
        to = a.output / "piece"
        shutil.rmtree(to, ignore_errors=True)
        for f, raw in files.items():
            (to / f).parent.mkdir(parents=True, exist_ok=True)
            (to / f).write_bytes(raw)
        (to / "piece.json").write_text(json.dumps({"by": a.by, "version": version, "code": code}, indent=2) + "\n")
        said = {"ok": True, "kind": kind, "id": id_, "name": v["name"], "author": v["author"], "about": v["about"], "version": version, "code": code}
    except No as e:
        said["why"] = str(e)
    except (AttributeError, KeyError, TypeError, ValueError, IndexError, RecursionError, OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError):
        said = {"ok": False, "why": "What it says about itself can’t be read."}
    (a.output / "verdict.json").write_text(json.dumps(said, ensure_ascii=False))
    print(json.dumps(said, ensure_ascii=False, indent=1))


LINK = re.compile(r"https://github\.com/user-attachments/files/[0-9]{1,14}/[\w.%-]{1,200}\.zip\b", re.A)


def receive(a):
    """Downloads the file the form brought: only an attachment of GitHub, and only up to the size it accepts."""
    a.output.mkdir(parents=True, exist_ok=True)
    links = LINK.findall(os.environ.get("BODY", ""))
    a.file = a.output / "sent.zip"
    why = None
    if len(set(links)) != 1:
        why = "The file is missing: edit the issue and drag the .zip file into its box." if not links else "There is more than one file. Send each piece in its own issue."
    else:
        try:
            with urllib.request.urlopen(links[0], timeout=60) as r:
                raw = r.read(MOST + 1)
            a.file.write_bytes(raw)
        except OSError:
            why = "The file couldn’t be downloaded. Edit the issue and drag it again."
    if why:
        (a.output / "verdict.json").write_text(json.dumps({"ok": False, "why": why}, ensure_ascii=False))
        return print(why)
    print("sha256", hashlib.sha256(a.file.read_bytes()).hexdigest())
    check(a)
    a.file.unlink()


def plain(s):
    """Words from a stranger inside a comment: no links, no mentions, no format."""
    return re.sub(r"([\\`*_{}\[\]()<>#+!|~@&:/.-])", lambda m: f"&#{ord(m[1])};", " ".join(str(s).split()))


def place(a):
    """What to answer goes to answer.md, and, if it is accepted, title.txt, request.md and branch.txt for the pull request."""
    said = json.loads((a.folder / "verdict.json").read_text())
    if not said["ok"]:
        (a.folder / "answer.md").write_text(f"Thank you for sharing it. It can’t be published yet:\n\n> {plain(said['why'])}\n\nEdit this issue with the new file and it will be checked again.\n")
        return
    kind, id_ = said["kind"], said["id"]
    assert kind in KINDS and is_id(id_) and said["version"] == int(said["version"])
    to = PIECES / kind / id_
    shutil.rmtree(to, ignore_errors=True)
    shutil.copytree(a.folder / "piece", to)
    images = [f for f in sorted(to.rglob("*")) if f.suffix in IMAGES][:4]
    where = f"https://raw.githubusercontent.com/{os.environ.get('GITHUB_REPOSITORY', '')}/BRANCH"
    (a.folder / "branch.txt").write_text(f"piece/{int(a.issue)}")
    (a.folder / "title.txt").write_text(f"{kind.capitalize()}: {re.sub(r'[^\w .,-]', '', said['name'])}")
    (a.folder / "request.md").write_text("\n".join([
        f"**{plain(said['name'])}**, by {plain(said['author'])}. {plain(said['about'])}", "",
        f"{kind.capitalize()}, version {said['version']}" + (". **It includes code: read every file before merging.**" if said["code"] else ", only images, colors, and fonts."), "",
        *(f'<img width="420" src="{where}/{f.relative_to(HERE)}">' for f in images), "",
        "Before merging: is the art theirs or free? No games, films, brands, or people who didn’t agree.", "", f"Closes #{int(a.issue)}", ""]))
    (a.folder / "answer.md").write_text("Thank you! It passed every check. Someone will look at it and, once approved, it will appear in the Themes app within the hour.\n")


# ---------- what the app reads ----------
def still(f):
    return re.sub(r"\.(mp4|webm)$", ".jpg", f)


def small(src, to):
    i = ImageOps.fit(Image.open(src).convert("RGB"), (960, 540), Image.Resampling.LANCZOS)
    to.parent.mkdir(parents=True, exist_ok=True)
    i.save(to, "JPEG", quality=82, optimize=True, progressive=True)


def build(a):
    out = a.output
    tide = a.nakaros / "themes/tide"
    base = json.loads((tide / "theme.json").read_text())
    items = []
    for made in sorted(PIECES.glob("*/*/piece.json")):
        d, kind, id_ = made.parent, made.parent.parent.name, made.parent.name
        about = json.loads(made.read_text())
        assert kind in KINDS and is_id(id_), d
        files = {str(f.relative_to(d)): f.read_bytes() for f in sorted(d.rglob("*")) if f.is_file() and f != made}
        try:
            v, code = sound(kind, files, about["code"])
        except No as e:
            sys.exit(f"{d}: {e}")
        assert code == about["code"], f"{d}: code"
        pack = f"packs/{kind}-{id_}-{about['version']}.zip"
        (out / pack).parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out / pack, "w") as z:         # always the same bytes for the same piece
            for f, raw in files.items():
                i = zipfile.ZipInfo(f"{id_}/{f}", (2026, 1, 1, 0, 0, 0))
                i.external_attr = 0o100644 << 16
                i.compress_type = zipfile.ZIP_STORED if pathlib.Path(f).suffix in IMAGES | FILMS else zipfile.ZIP_DEFLATED
                z.writestr(i, raw)
        raw = (out / pack).read_bytes()
        x = {"kind": kind, "id": id_, "name": v["name"], "author": v["author"], "about": v["about"], "version": about["version"], "code": code,
             "file": pack, "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}

        def place(f):
            return d / f if (d / f).is_file() else tide / f
        if kind == "theme":
            day, night = v["wallpaper"], dig(v, "dark", "wallpaper")
            light = {**{k: base["colors"][k] for k in sorted(TINTS)}, **(v.get("colors") or {})}
            x |= {"lightColors": light, "darkColors": {**light, **(dig(v, "dark", "colors") or {})}, "hasDark": isinstance(v.get("dark"), dict),
                  "angular": dig(v, "apps", "shape") == "angular", "radius": v.get("radius", 18)}
        else:
            day, night = v.get("day"), v.get("night")
            if kind == "lock":
                x["style"] = {k: v.get(k) for k in ("clock", "veil", "card")}
        for k, f in (("preview", day or base["wallpaper"]), ("previewNight", night or (base["dark"]["wallpaper"] if kind == "lock" and not day else None))):
            if f:
                x[k] = f"previews/{kind}-{id_}{'-night' if k != 'preview' else ''}.jpg"
                small(place(still(f)), out / x[k])
        items.append(x)
    order = json.loads((HERE / "featured.json").read_text()) if (HERE / "featured.json").is_file() else []
    items.sort(key=lambda x: (order.index(x["kind"] + "/" + x["id"]) if x["kind"] + "/" + x["id"] in order else 999, x["name"].lower()))
    (out / "index.json").write_text(json.dumps({"api": 1, "items": items}, ensure_ascii=False, separators=(",", ":")))
    print(f"{len(items)} pieces")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(required=True)
    c = s.add_parser("check"); c.add_argument("file", type=pathlib.Path); c.add_argument("output", type=pathlib.Path)
    c.add_argument("--by", required=True); c.add_argument("--reviewed", action="store_true"); c.set_defaults(do=check)
    r = s.add_parser("receive"); r.add_argument("output", type=pathlib.Path)
    r.add_argument("--by", required=True); r.add_argument("--reviewed", action="store_true"); r.set_defaults(do=receive)
    l = s.add_parser("place"); l.add_argument("folder", type=pathlib.Path); l.add_argument("--issue", type=int, default=0); l.set_defaults(do=place)
    b = s.add_parser("build"); b.add_argument("output", type=pathlib.Path); b.add_argument("--nakaros", type=pathlib.Path, required=True); b.set_defaults(do=build)
    a = p.parse_args()
    a.do(a)
