# 0045: Interface languages

- **Status:** Accepted
- **Closes:** D-35
- **Date:** 2026-12-27

## Context

Planlayer's interface is English. Its users work in German, French and Italian as well, and more languages may follow on request. The frontend has some 2,000 phrases, many of them sentences with values and counts; the backend has some 900 texts that users read: refusals, reasons a sheet is read only, column names, checks and the headings of exports. Planlayer runs without outside services (no CDN, no translation platform), and a translator is a person who knows cost accounting, not necessarily a developer.

## Decision

### Languages

- **English is the text in the code**; its catalog is extracted, never edited. German with Swiss spelling (`de-CH`), French and Italian have a translated catalog each. All are listed in `frontend/src/locales/languages.json`. A language is added there, without a change to code.
- A phrase without a translation shows in English. A language is **offered** to users once it is translated in full (`offered` in `languages.json`); until then only development shows it. With one language offered, there is nothing to choose and the setting stays hidden.
- The installation has a default language, which the login page shows, and each user may choose their own, as with the number format. The server stores a language's code without a list of its own, so a new language needs no migration. Dates and months follow the language; number separators stay a setting of their own.
- Master data, notes and whatever else users enter are shown as entered.

### Frontend

- **Lingui** extracts the phrases from the code into PO catalogs and compiles these into the app, with the English text where a translation is missing.
- **The language is fixed while a page is loaded.** `main.tsx` loads it before the app's modules; changing it reloads the page.
- **A phrase is a whole sentence**, never assembled from translated pieces. Lines of separate facts joined by `·` are separate phrases.
- **A phrase with a count is a plural**, also where English has the same text for one and several.
- **Nothing is looked up by a label.** Settings, states and columns have keys.
- Counts are written as the language writes them; one that can pass 999 (rows, cells, members) takes the user's number format, as amounts do.
- `npm run lint` fails on text that is not wrapped for translation (`scripts/check-text.mjs`), and when a catalog lacks a phrase of the code.

### Backend

- A text is a template with its values, translated where it is made: `tr("no active user {login}", login=login)`, `plural(...)` for one with a count. A constant evaluated on import is marked (`mark`) and translated when it is shown (`planlayer/texts.py`).
- **The page names its language with every request** (`Accept-Language`), so an answer is in the language of the page it appears on. The scheduler, the command line and a client that names no known language get English.
- **Logs and the login events stay English.** A translated text keeps its English beside it, which `english(e)` gives.
- **The catalogs are JSON files** in the package (`planlayer/locales`), keyed by the English template. `planlayer extract-texts` writes the English one from the source; a test fails when it is out of date, when an error for a user has a literal text, and when a text is translated on import.
- **The database's refusals** come from triggers, in English. The known ones are listed in `planlayer/database_texts.py` and translated there; another one shows as the database said it.
- Files made for a user (Excel, slides, Markdown) are in the language of the page they are downloaded from. The columns of the salary template and of published data are names for programs and stay as they are.
- What is stored is stored once, for every reader: a scheduled job's message, the problems a check lists and the word in front of a confirmation's note ("Declined: …") are English.

### Translating

- The translator works in **one CSV** with every language and both sides, frontend and backend: plain text with `{placeholders}`, and a row per plural form. The import checks placeholders, plural forms and Swiss spelling, and refuses what does not fit.
- A translation is missing, outdated, a draft or done. Drafts are marked in the catalog (`fuzzy`) and shown in the app, so that they are reviewed in context.
- A language model of the translator's own may write the drafts, given a prompt and a glossary kept in the repository ([translating.md](../translating.md)).

## Reasons

- **Lingui** leaves the English sentence readable where it is used, has plural rules for every language, and writes PO files with notes for the translator. Its Vite plugin compiles the catalogs without another build tool.
- **A fixed language per page load** lets labels be constants of a module, as they are throughout the app. Text already on screen and in memoised grid cells can't be left in the former language.
- **Whole sentences and plurals:** word order, gender and agreement differ. "61 planned" is one text in English for any number; in French it is "1 planifié" and "61 planifiés".
- **A catalog for English too:** the production build holds only ids in the code and compiled phrases in the catalog loaded, so the app carries no message parser and one language at a time. The lint check keeps the catalogs complete.
- **A CSV over the PO files:** spreadsheets are the translator's tool. Plural syntax and the quoting of apostrophes (`d'{name}`) are the most common source of broken messages; the export hides both.

- **The language with the request, not from the user's settings:** the login page and a page opened in another language have one too, and nothing is read from the database to word an answer.
- **JSON keyed by the English text** needs no dependency and no build step in the backend, and the code reads as plain English sentences.

## Consequences

- Every feature adds its phrases to the catalogs, and its wording in three more languages follows later.
- Changing an English sentence makes its translations outdated; the export shows the old one beside the new English.
- Layouts have to hold longer text: German and French labels are often a third longer.
- Tests read the English text.
