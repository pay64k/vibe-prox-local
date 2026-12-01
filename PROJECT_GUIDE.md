# Prox Local Project Guide

This is the maintained project reference for future development. Keep it current whenever application behavior, defaults, architecture, project data, or development workflows change. Record durable decisions and current behavior here; do not turn it into a dated session log.

## Purpose and platform

Prox Local is a Python desktop application for arranging local card images into print-ready PDF sheets. It runs locally on Windows and is not a website or web service.

Launch with `py -3.15 prox_local.py` or `start.bat`; with Just installed, `just run` runs `just init` first to install runtime dependencies from `requirements.txt`. Just uses Python 3.15 by default for install, run, test, and build recipes; set `PYTHON` to override the interpreter. Run `just init` alone to install dependencies without launching. On Windows, Just runs recipes with PowerShell and does not require a POSIX `sh`. Run tests with `py -3.15 -m unittest discover -s tests -v` or `just test`. On Windows, `just build` also runs `just init`, installs `requirements-build.txt`, and creates a versioned PyInstaller build in `dist/ProxLocal-<version>/`.

## Architecture

- `prox_local.py`: PySide6 desktop launcher and compatibility exports.
- `prox_local_core/app.py`: Qt main window, application state, shortcuts, and composition of the mixins.
- `prox_local_core/config.py`: app name/version, defaults, card and paper dimensions, grid layout, and position validation. The root `VERSION` file is the single release-version source and is included in PyInstaller builds.
- `.github/workflows/release.yml`: pull requests run tests and build the Windows executable; a matching `v<VERSION>` tag additionally packages it and publishes a GitHub Release.
- `prox_local_core/ui.py`, `theme.py`: PySide6 widgets and the fixed dark theme.
- `prox_local_core/preview.py`: Qt preview widget, rendering jobs, caching, scrolling, hit testing, and card dragging.
- `prox_local_core/rendering.py`: image preparation, card/page rendering, bleed, and cut lines.
- `prox_local_core/debug_dimensions.py`: technical-drawing annotations used on PDF exports when Debug mode is enabled.
- `prox_local_core/exporting.py`: asynchronous PDF export and Qt progress dialog.
- `prox_local_core/projects.py`: project open/save.
- `prox_local_core/library.py`: image import and card-library management.
- `tests/test_app.py`, `tests/test_rendering.py`: application and rendering regression tests.

The desktop UI uses PySide6 6.12 or newer; `rendering.py` and the project file format remain independent of the GUI toolkit. PySide6 offers LGPLv3/GPL/commercial licensing; review the applicable Qt terms and preserve required notices when redistributing builds. Keep changes in the existing modules when practical and preserve the separation between UI, layout, rendering, preview, project persistence, and export.

## Layout and print behavior

- New-project defaults: 0 mm margins, 0 mm card gap, 0 mm row/column offsets, 1 mm bleed, 1200 DPI, and 10 px cut-line width.
- Export DPI range: 72–1200. Cut-line width range: 1–20 px.
- Card gap is the shared gap between grid slots. Row/column offsets are separate positional adjustments, not per-boundary gap amounts.
- In the Page tab, **Adjust row/column offsets…** opens numeric controls in millimeters for each grid row and column. Each offset moves the whole row/column from its normal position: positive moves columns right and rows down; negative moves them left/up.
- Row and column offsets apply by index on every page. Missing offset entries mean 0 mm; new projects show all offsets as 0 mm. Offsets are saved in project settings.
- `layout_for` calculates the positions shared by rendering and preview hit testing. It rejects layouts where offsets make rows/columns overlap or move cards outside paper margins.
- Images are scaled up or down to fill card bounds, preserving aspect ratio with a centered crop where needed; low-resolution images may appear soft when enlarged. Bleed extends image pixels outside the unchanged trim size. Cut lines are outside-only and extend toward paper edges only in the direction of the corresponding outside edge; they must not cross neighboring card artwork. Preview scales line width to its preview DPI.
- Cut lines are enabled by default with a 10 px width; their width range is 1–20 px.
- Finish → Print Options includes a default-off **Debug mode** setting. When enabled, exported PDF pages show per-card trim and overall dimensions, bleed, horizontal/vertical gaps, and total active-layout dimensions, with small bleed/gap spans enlarged as leader-connected callouts. The dimension marks are drawn in the top and left areas of the sheet and are not added to previews. The setting is saved in project files; older files use the default-off setting.
- PDF export is suggested with the same basename as the saved project file, in the project file's directory, with `.pdf` as the extension. Unsaved projects use `unsaved-project.pdf` regardless of project-name text.
- Other settings include card dimensions/presets, paper and orientation, rounded corners, and sorting.

## Cards, projects, and interaction

- Import images individually, from folders, or by dragging files/folders from Windows Explorer.
- The card library shows each card's quantity. Cards can be reordered by dragging in preview, duplicated, or removed. Right-click a preview card to set 1–4 copies or a custom amount from 5–60. **Clear all cards** asks for confirmation and is undoable.
- Projects use `.proxlocal.json` files and reference source images by path. Keep the image files available when reopening a project.
- Opening older project files without row/column offset arrays uses zero offsets. Legacy crop, rotation, and card-back fields are ignored; saved copy counts are retained. Legacy trim-mark settings are migrated to cut-line settings. New project files store each image path and copy count.
- Undo/redo applies to card edits.

## Preview and export engineering

- Preview pages render asynchronously, with background prefetching and bounded caches. Qt widgets and `QPixmap` objects must only be accessed on the Qt main thread; workers return Pillow images through a queue polled by `QTimer`.
- Preview page cache keys must remain hashable when settings or layout data include lists.
- PDF pages render at the selected export DPI. Export runs in a background worker; progress/error events go through a queue and Qt updates happen on the main thread. Keep the progress dialog responsive and surface failures visibly.
- Image-resolution warnings appear when an image is more than 10% below the required pixel width or height for the selected export DPI; unavailable image files remain warnings.
- Large-image behavior matters. A reported stress case is 60 PNGs at 2944×4096, around 15 MB each. Validate performance changes against large image sets where practical.

## Visual direction

This is a desktop application, not a website. Preserve the existing visual style unless the user asks for a redesign. The user previously rejected unsolicited visual redesigns.
- The sidebar holds the PX brand and version above a tabbed card-library panel. The Cards, Page, Finish, and Actions tabs contain card management, page settings, print/finish settings, and project actions respectively. Add cards and Add folder appear at the top of the Cards tab. The ready/status message appears in Actions; the window has no separate top toolbar.
- The print-preview header shows the card count and sheet number, without duplicate per-sheet capacity or grid-dimension text. The footer has the Export PDF button; scrolling over the canvas changes sheets without previous/next buttons.
- The Actions tab shows project actions first, followed by unboxed project details for name, description, decklist, and decklist URL. New Project prompts before discarding dirty changes and resets cards, settings, metadata, and project-file state to the fresh-project defaults. Open Project and Save Project prompt or persist existing projects; Save Project writes to the current project file; Save Project As opens the save dialog with a normalized suggested filename. The READY/status label remains at the bottom of the tab. These values are saved in the project JSON and restored when reopening it.
- Save As suggests a Windows-safe, lowercase hyphenated filename based on the project name, with `.proxlocal.json` appended; untitled projects default to `untitled.proxlocal.json`.
- Projects are not saved automatically. Opening another project or exiting prompts to save, discard, or cancel changes when the current project is dirty.
- Right-clicking a card in the preview opens the copy-count menu. Left-clicking selects cards and dragging reorders cards in the preview.
- The app always uses its dark theme. Text and row selections use transparent backgrounds so they do not add black or colored highlight blocks behind selected content. Labels and checkbox/radio text use transparent backgrounds rather than inheriting the app canvas fill, and preview pages have no extra black shadow behind the rendered sheet.

## Maintenance

- Update this guide in the same change whenever a durable behavior, default, architecture boundary, project setting, or development command changes.
- Keep `README.md` focused on running the app and user-facing features; link to this guide for implementation and behavior details.
- Keep `justfile` recipes and `requirements-build.txt` in sync when changing run, test, or executable packaging workflows.
- Runtime GUI dependencies are Pillow and PySide6; keep the minimum Qt binding version compatible with the Python version used in the Windows release workflow.
- Publish releases by manually running the **Release** workflow from the Actions UI. It uses the selected ref and publishes a GitHub Release tagged `v<VERSION>` from the root `VERSION` file.
- Add or update focused tests for behavior changes. Run `python -m unittest discover -s tests -v` before considering a code change complete.
- Keep `.gitignore` focused on generated caches, environments, build/test output, and OS files. Do not ignore user PDFs or project files by default.
