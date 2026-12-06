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
