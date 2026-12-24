# The NakarOS gallery

[Español](README.es.md)

Themes, wallpapers, and lock screens made by people for [NakarOS](https://github.com/bgrados31/NakarOS). They are seen, tried, and shared from the **Themes** app of the system.

![Four themes of the gallery, by day and by night](docs/gallery.jpg)

## Sharing yours

1. In NakarOS, open **Themes** and choose the one you made.
2. Press **Share in the gallery**. It asks how to sign it and leaves a `.zip` file ready, without the notes that photos carry (where they were taken, with which phone).
3. In the page that opens, drag the file and send it. You need a GitHub account, which is free.

It is checked on its own in a minute. If something is wrong, the answer says what, and you can edit the same issue with the new file. Then someone looks at it and, once approved, it appears in the app within the hour. To publish a new version, share it again with the same name and account.

## What is accepted

- Images and fonts that are yours or free to share. **No art from games, films, brands, or people who did not agree**: that can still be used on your own computer, opening it from a file.
- Themes with only colors, images, and fonts go straight to approval. Those that include code are read by a person first, and the app says so before getting them.
- Up to 25 MB, and images of up to 8192 pixels.

Each piece belongs to whoever made it. By sharing it, you let anyone get it, use it, change it, and share it for free. If something here is yours and you did not share it, [say so](../../issues/new?template=report.yml) and it will be removed.

## How it works

| Where | What |
|---|---|
| `pieces/KIND/ID/` | Each approved piece, open to be read, with `piece.json`: who sent it, its version, and whether it has code |
| `tools/gallery.py` | Checks what arrives and builds what the app reads. Nothing that arrives is ever run |
| `tools/test.py` | What must be turned down and what must get through |
| `featured.json` | Which ones go first |
| `.github/workflows/receive.yml` | Form → check → pull request. The part that opens the file cannot change anything |
| `.github/workflows/publish.yml` | Each time one is approved: the list, the files, and the previews, on GitHub Pages |

There is no server and no accounts to look at it. The app checks again the size, the fingerprint, and the contents of everything it downloads.

    python -I tools/test.py
    python -I tools/gallery.py build OUTPUT --nakaros ../NakarOS
    NAKAR_GALLERY=file://$PWD/OUTPUT nakar app themes        # see it in the app

**For those who approve:** look at the images in the pull request. If it includes code, read every file, put the `code-reviewed` label on the issue, and compare what arrives again before merging. To remove a piece, delete its folder.

The tools are free software under the [GPL 3](LICENSE).
