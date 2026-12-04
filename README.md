# chips
What's this chip business about and why does it matter to the everyday American?

## Nvidia: The Network (static site)

A source-graded map of the evidence base: actors, sourced relationships, a linked timeline, and the contradictions file. Plain HTML, CSS and JavaScript. No server, no build tool, no external requests at runtime (d3 is vendored in `vendor/`). All paths are relative, so it works at `username.github.io/repo/` and when opened straight from disk.

## What is in this folder

| Path | What it is |
|---|---|
| `index.html` | The page |
| `assets/app.js`, `assets/app.css` | Page logic and styles |
| `vendor/d3.min.js` | d3 v7.9.0 (ISC licence in `vendor/d3-LICENSE.txt`) |
| `data/data.js` | All data in one file the page loads. **Generated, never edit by hand.** |
| `data/*.json` | The same data as separate JSON files, linked from the About tab |
| `data/build-report.json` | Rules check from the last export: withheld links and why, how each do-not-draw row was read, every dollar figure with its kind |
| `build/export_data.py` | Regenerates `data/` from the project CSVs |
| `data-src/actor-groups.csv` | Hand-kept: which group each actor belongs to (Nvidia, Washington, Beijing, intermediaries, foreign governments, server makers, litigants, and so on), plus a short note |
| `data-src/front-door.json` | Hand-kept: the Start page wording, the "why it reaches you" facts and the question walk-throughs (which events, actors, connections and contradictions each step lights up). The export warns if any id in it doesn't exist. |
| `data-src/display-names.csv`, `edge-sentences.csv`, `glossary.csv` | Hand-kept: plain names for agencies, each connection written as a sentence, and the tap-to-explain glossary |
| `data-src/dnd-classes.csv`, `unproven-links.csv` | Hand-kept: sorts each do-not-draw row into "ruled out" (never drawn) or "lead, not proven" (an opt-in, visibly marked layer), plus extra leads |
| `data-src/aliases.csv` | Hand-kept: spellings shown as one node (for example Stephen C. Neal and Stephen Neal) |
| `.nojekyll` | Tells GitHub Pages to serve the files as they are |

## Updating the data

When new rows land (the 10-Q, Trump's October and November 278-Ts, the official hearing transcript, Singapore registry profiles):

1. Add the rows to the thread folder as usual, then rebuild the consolidated layer: `python3 consolidated/build/build_events.py` and then `python3 consolidated/build/build_edges_cx.py`.
2. From the project folder, run `python3 site/build/export_data.py`.
3. Read the last lines it prints. A warning such as `actor not in data-src/actor-groups.csv` means a new actor arrived. Add a line for them to `data-src/actor-groups.csv` and run step 2 again. Until then they appear in a grey "Not yet grouped" cluster.

The script only reads the uploaded files and the consolidated layer. It writes only into `site/data/`.

## Rules the export enforces

- A relationship whose status is `withdrawn` is never drawn.
- A pair on `consolidated/do-not-draw.csv` is never drawn. If a do-not-draw row names a specific relation, for example "Nvidia → Donald Trump (personal recipient of ballroom donation)", other sourced relationships between the pair still show, but the optional shared-event layer never links the pair.
- The script stops with an error if any person node other than Steven Chang (SDNY) is named Chang, so the two Changs can't be merged by accident.
- Dollar figures pass through one at a time with their kind. Nothing is added up anywhere.
- The page checks the do-not-draw list a second time before drawing.

## Deploying to GitHub Pages

The site files sit at the root of this repository, so Pages can serve them as they are.

1. In the repository, go to **Settings → Pages → Build and deployment**, choose **Deploy from a branch**, then pick `main` and `/ (root)`.
2. After a minute the site is at `https://savarsa530.github.io/chips/`.

To update it later, run the export in the project folder (it reads `consolidated/` and the thread folders, which are not in this repository), then copy `data/` (and any changed `assets/` or `data-src/`) here and push.

**Note:** this repository and its Pages site are public. The page names real people. Every claim shows its grade and source, and the page has a `noindex` tag asking search engines not to list it, but anyone with the link can read it.
