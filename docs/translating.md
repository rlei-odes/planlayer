# Translating Planlayer

The interface is written in English. Every other language has a catalog in `frontend/src/locales`
(`de-CH.po`, `fr.po`, `it.po`), and one for the server's messages and exports in
`backend/src/planlayer/locales` (`de-CH.json`, …). A phrase without a translation shows in English.
`en.po` and `en.json` are extracted from the code: to change the English, change the code.

Translators work in one CSV instead of the catalogs. All commands run in `frontend/`.

```
npm run i18n:export                  # the catalogs into translations/phrases.csv
npm run i18n:translate               # optional: drafts by a language model, for every language
npm run i18n:translate -- de-CH      # or for one
npm run i18n:import                  # the CSV back into the catalogs
```

See the result by choosing the language in the top bar at http://localhost:5173. Development shows
every language, an installation only those marked `offered` in `languages.json`.

## The CSV

`translations/phrases.csv` is a working file, not tracked in Git. LibreOffice and Excel open it:
semicolons, UTF-8. Import all columns as text.

| Column | Content |
|---|---|
| `id`, `where`, `note`, `en` | The phrase, the component or server module it is in, and what a translator should know. The server's phrases have an `id` that starts with `be-`. Leave them as they are. |
| `de-CH`, `fr`, `it` | The translation. |
| `de-CH status`, … | Its state, see below. |

| Status | Meaning | What to do |
|---|---|---|
| `new` | No translation | Type one; the import marks it `ok` |
| `changed` | The English changed; the translation shown is the old one | Correct it, or set `ok` if it still fits |
| `draft` | Written by the model, not read yet. The app shows it. | Correct it if needed, then set `ok` |
| `ok` | Done | |

- Keep placeholders such as `{count}` and tags such as `<0>…</0>` as they are; they may move within the sentence.
- A phrase with a number has a row per plural form, `one` and `other`. Form `one` may leave the number out ("Eine Änderung").
- The import refuses a translation with a missing or unknown placeholder, a phrase with only some of its forms, and `ß` in `de-CH`. It names each one and imports the rest.
- An empty cell changes nothing.
- An export stops while the CSV holds translations that are not imported. `npm run i18n:export -- --discard` overwrites them.

## Drafts by a language model

`i18n:translate` fills the `new` and `changed` rows through an OpenAI-compatible API, such as vLLM,
Ollama or llama.cpp on a machine of your own. It needs structured output (`response_format` with a
JSON schema). Its address goes into `translations/.env`, which Git ignores:

```
PLANLAYER_LLM_URL=http://localhost:8000/v1
PLANLAYER_LLM_MODEL=the-model-name
PLANLAYER_LLM_KEY=only-if-the-server-asks-for-one
```

The model gets the phrases, their notes, and two files that shape its answers:

- `translations/prompt.md`: the rules for all languages, and a section per language.
- `translations/glossary.csv`: the terms to use, each with a note on its meaning. A phrase is sent with the terms it contains.

After a change to one of the two, `npm run i18n:translate -- --again` drafts anew what is still a
`draft`, `--again=word` only the phrases with that word. What is `ok` stays.

An answer that breaks a rule of the import, or ends with a full stop the English doesn't have, is sent back once, then left untranslated and listed.

## Adding a language

1. A line in `frontend/src/locales/languages.json`, e.g. `{ "code": "pl", "name": "Polski", "offered": false }`.
2. A column with its code in `translations/glossary.csv`, and a section in `translations/prompt.md`.
3. `npm run i18n:export`: the catalog and its columns are created, with a row for every plural form the language has. The server knows the forms `one` and `other`; a language with more, such as Polish, needs its rule in `plural` (`backend/src/planlayer/texts.py`).
4. `"offered": true` once it is translated and read: from then on users can choose it.
