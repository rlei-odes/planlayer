# Screenshots

Screenshots of the main pages of a running development instance, taken with Playwright. They
serve layout reviews and the website.

```
cd tools/screenshots && npm ci && npm run install-browser
npm run shots                      # against http://localhost:5173
node shots.mjs http://localhost:8000
node shots.mjs http://localhost:5173 1920      # wider
SHOTS=capex,status npm run shots              # only these
npm run website                               # light and dark pairs for the website
npm run features                              # one per feature, for the presentation
```

The script logs in through the demo login (`PLANLAYER_DEMO`), so it needs the dev
users (`planlayer seed-dev-users`) and a round with data. Each page is captured at 1440×900, or
the width given, the viewport only, into `out/` (not tracked). Pages are listed in `shots.mjs`.

For the website, `--website` takes the highlights instead (`highlights` in `shots.mjs`): each
page as a given user, in a given round and cost center, brought into the state shown (a menu or
panel open, a preview run) without saving anything. The one exception is the `notes` shot: if
Anna Keller's open task from the CFO on DE1010 6300 is missing, the script writes it, because the
seeded notes give her none. Each is taken twice, as a browser in light and
in dark colour scheme states it, into `out/website/<name>-light.png` and `<name>-dark.png`: the
website shows the one matching its visitor's scheme, e.g. with `<picture>` and
`prefers-color-scheme`. They need the development data: `seed-dev-users`, `seed-dev-plans`,
`seed-dev-notes`, `seed-dev-capex`, `seed-dev-workforce` and `seed-dev-item-lists`.

The sales shots (`sales`, and `sales-*` in `features.mjs`) need Budget 2027 to plan sales, with
Felix Wagner as a planner of the first entity, DE: no `seed-dev-*` command sets that up. A demo
instance (`seed-demo`) has it, with four entities at different stages; on the development data
it is set up by hand (round setup, *Sales* step; Responsibilities, *Sales* tab).

For the presentation, `features.mjs` (`npm run features`, `SHOTS=…` as above) takes one
screenshot per feature into `out/features/<name>.png`, on the same data: each page brought into
the state that shows the feature (a dialog open, rows typed into a gridnote, a preview run) without
saving anything, then cropped to the part that shows it, at twice the pixel density, light unless
the feature names a scheme. Its `notes` shot needs the task the website's `notes` shot writes.
Some shots need a taller viewport than 900, so the part shown fits.
