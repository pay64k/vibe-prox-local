# Prox Local

Prox Local is a PySide6 desktop application for arranging local card images into print-ready PDF sheets. It runs on your computer and does not require a web service.

## Run

Install Python 3.15 and the app dependencies, then launch the app:

```powershell
py -3.15 -m pip install -r requirements.txt
py -3.15 prox_local.py
```

With Just installed, `just run` installs the runtime dependencies first, then launches the app. Just uses Python 3.15 by default; set the `PYTHON` environment variable to use another compatible interpreter. Run `just init` to install dependencies without launching. On Windows, you can also double-click `start.bat` after installing the dependencies.

## Build executable

The release version is stored in [VERSION](VERSION). On Windows, run `just build` to install runtime and build dependencies, then package the app with PyInstaller. The build runs `just init` first and includes the version in the release folder and executable name, such as `dist/ProxLocal-1.0.0/ProxLocal-1.0.0.exe`.

To publish a release, push a tag matching the version with a `v` prefix (for example, `v1.0.0`). GitHub Actions checks that the tag matches `VERSION`, runs the tests, builds the Windows executable, and attaches a zip of the packaged app to the GitHub Release.

## Tests

Run the saved regression tests with:

```powershell
py -3.15 -m unittest discover -s tests -v
```

Or, with Just installed, run `just test`.

## Code layout

- `prox_local.py` is the desktop launcher and compatibility entry point.
- `prox_local_core/config.py` and `rendering.py` contain card settings, layout calculations, and image/PDF rendering.
- `prox_local_core/ui.py`, `theme.py`, `preview.py`, and `dialogs.py` contain the window widgets, visual styling, preview interactions, and crop dialog.
- `prox_local_core/library.py`, `projects.py`, and `exporting.py` contain card management, project persistence, and PDF export.
- `prox_local_core/app.py` composes those responsibilities into the application class.

## Included features

- Import images individually or from a folder, or drag image files/folders from Windows Explorer into the app; arrange cards by dragging them on the preview.
- Clear all cards in one confirmed action; this change can be undone.
- Set standard/custom card dimensions, paper size, orientation, margins, card gap, and individual row/column offsets in millimeters.
- Automatically paginate and export at a selectable DPI with page-level progress feedback; preview sheets are cached and prefetched in the background for responsive browsing.
- Save and reopen project files (`.proxlocal.json`).
- Crop images, rotate or duplicate cards, and set copy counts by right-clicking a card in the preview or its list row (quick choices 1–4; Other accepts 5–60).
- Configure edge-extended bleed outside the unchanged trim size, trim marks, rounded corners, and an optional card-back image.
- Add printed filename labels, sort by name, and use undo/redo shortcuts.
- Use a dark charcoal theme with periwinkle controls and a pink PDF export action by default; toggle dark mode off for the light palette.

New projects default to 0 mm margins, 0 mm card gap, 0 mm row/column offsets, 1 mm bleed, 1200 DPI, and 10 px cut lines. Export supports 72–1200 DPI; outside-only cut lines extend to the paper edges. Cut-line width is adjustable from 1–20 px.

Projects reference the original image files by path; keep those files available when reopening a project.

For maintained architecture and behavior details, see [PROJECT_GUIDE.md](PROJECT_GUIDE.md).

## Shortcuts

- `Ctrl+O`: import images
- `Ctrl+S`: save project
- `Ctrl+Shift+S`: save project as
- `Ctrl+E`: export PDF
- `Ctrl+Z` / `Ctrl+Y`: undo / redo card edits
- `Delete`: remove selected card
