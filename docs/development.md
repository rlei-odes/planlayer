# Developing Planlayer

Requirements: Docker with Compose, [uv](https://docs.astral.sh/uv/), Node 24.

## Running it

Everything in containers (database plus the built app on http://localhost:8000):

```
docker compose up --build
```

With reload, database in a container and the rest local:

```
docker compose up -d db
cd backend && cp .env.example .env && uv sync && uv run planlayer migrate && uv run planlayer serve --reload
cd frontend && npm ci && npm run dev        # http://localhost:5173, /api goes to the backend
```

## Test data

Test data (Nordwerk, see [tools/gen_testdata](../tools/gen_testdata/README.md)) into the `dwh`
database, then the demo's plans into an empty app store:

```
cd tools/gen_testdata && uv run gen-testdata --db postgresql://postgres:postgres@localhost:5432/dwh
docker compose exec app planlayer seed-demo
```

`compose.yaml` runs a demo installation: the login lists the users, among them
`controller@nordwerk.example`, `admin@nordwerk.example`, `cfo@nordwerk.example` and
`auditor@nordwerk.example`. Keycloak and lldap to develop the login against:
`docker compose --profile auth up -d keycloak lldap`
([login.md](login.md#developing-against-real-providers)).

## Checks

As run in CI:

```
cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy
PLANLAYER_TEST_DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/postgres uv run pytest
cd frontend && npm run lint && npm run typecheck && npm test && npm run build
```

Frontend unit tests sit next to the code they test (`src/amounts.test.ts`) and run on Vitest. It
is a dependency for that reason: it runs on the app's own Vite setup, so tests import the source
as the build does.

Prettier formats the frontend, as ruff formats the backend: `npm run format` writes it, and
`npm run lint` fails on a file it would change. It is a dependency for that reason; its settings
are in `frontend/.prettierrc.json`, and the generated `src/schema.ts` is left as generated.

The interface's languages are [Lingui](https://lingui.dev) catalogs in `frontend/src/locales`
([ADR 0045](adr/0045-interface-languages.md)): `npm run i18n:extract` after changing text,
the top bar's language menu to see one, [translating.md](translating.md) to translate.
`@lingui/core` and `@lingui/react` run in the app. For development, `@lingui/vite-plugin` compiles
the catalogs, `@lingui/cli`, `@lingui/native-tools` and `@lingui/format-po` extract and read them,
and `@messageformat/parser` splits plurals into the translator's rows; `@babel/parser` reads the source
for `scripts/check-text.mjs`, which fails on text not wrapped for translation.

The backend's texts go through `tr`, `plural` and `mark` (`planlayer/texts.py`); `i18n:extract` also
writes their English catalog (`planlayer extract-texts`). A comment `# Translators: …` above a text
is its note for the translator. Log errors that carry such a text with `english(e)`.
To see an answer in another language: `curl -H 'Accept-Language: de-CH' …`. After a change to the
backend's translations, restart it: it reads a catalog once.

`pre-commit install` enables ruff, prettier and oxlint on commit.

## Where things are decided

Design decisions are recorded in [adr/](adr/), open work in [BACKLOG.md](../BACKLOG.md), what v1
does and does not do in [scope.md](scope.md), versioning in [releasing.md](releasing.md). Bugs and
security issues: [GitHub issues](https://github.com/rlei-odes/planlayer/issues).
