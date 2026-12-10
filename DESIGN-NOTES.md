# Visual Redesign — Setup, Dependencies & Compatibility

## How to install
1. Copy `README.md`, the `assets/` folder and `.github/workflows/snake.yml` into your `lovnishverma/lovnishverma` profile repository. The new banners replace your old `banner-dark.svg` / `banner-light.svg`.
2. Keep your existing `.github/workflows/metrics.yml` (it produces `assets/metrics/*.svg`).
3. In the repo, open **Actions → Contribution snake → Run workflow** once. It creates an `output` branch holding the snake SVGs. Until it has run, the snake image is blank.
4. Under **Settings → Actions → General → Workflow permissions**, allow "Read and write permissions" so the workflow can push.

## Custom assets (all local, in `assets/`)
| File | What it shows | Animation |
| :-- | :-- | :-- |
| `banner-dark.svg` / `banner-light.svg` | Name, IIT Ropar title, neural network, circuit traces | Pulsing nodes, data flowing along connections |
| `impact-dashboard.svg` | Six metric cards | Pulsing status dots |
| `mission-raftaar.svg` | Platform modules + scale chips | — |
| `sightline.svg` | Gating pipeline with "skip VLM" branch | Flowing arrows |
| `ai-assistant.svg` | Data → LoRA → Gradio → CPU pipeline | Flowing arrows |
| `certificate-automation.svg` | Roster → render → split → reconcile → email | Flowing arrows |
| `research.svg` | 2024–2027 timeline, colour-coded by status | Pulsing year markers |

Every SVG has a `<title>`/`<desc>` for screen readers, uses CSS animations that stop under `prefers-reduced-motion`, has its own opaque background (so it reads correctly in GitHub light and dark themes), uses system fonts only, and is 5–17 KB.

## External services and dependencies
| Service | Used for | If it goes down |
| :-- | :-- | :-- |
| img.shields.io | All badges | Badges show as broken images; text links still work |
| readme-typing-svg.demolab.com | Two typing animations | Blank space; alt text remains |
| media.giphy.com | 8 section-heading GIFs | Headings still readable |
| skillicons.dev | Skill icon rows | Shields badges in the same rows still show |
| komarev.com | Profile view counter | One badge missing |
| raw.githubusercontent.com (`output` branch) | Contribution snake | Blank until `snake.yml` runs |
| GitHub Actions: `Platane/snk/svg-only@v3`, `crazy-max/ghaction-github-pages@v4` | Snake generation | Snake stops updating |
| Local `assets/metrics/` via `metrics.yml` | Stats, languages, streak | Stops updating, never breaks |

## GitHub rendering & mobile checklist
- [x] One H1, H2 per section, H3/H4 inside; 8 nav links resolve via explicit `<a id>` anchors (works with GIF headings)
- [x] All `<details>`, `<div>`, `<picture>`, `<table>`, `<p>` tags balanced
- [x] SVGs validated as XML; rendered and visually checked
- [x] Only GitHub-allowed HTML (`picture`, `details`, `table`, `sub`, `img`, `a`); no scripts or inline styles in the README
- [x] SVG animation uses CSS inside the SVG files, which GitHub's image rendering supports
- [x] Wide images use `width="100%"` so they scale down on phones
- [x] Two-column SmartLane / GatePass table stacks acceptably on mobile (columns narrow; no fixed widths in content)
- [x] Badge text with `-`, `_` and `/` escaped correctly for shields.io
- [ ] After pushing, check once on the GitHub mobile app and in light mode
- [x] Confirm `./assets/metrics/` files exist and refresh daily via `./.github/workflows/metrics.yml`
