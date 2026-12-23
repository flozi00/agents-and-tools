# EUPrompt Hub

Public catalog of predefined assistants, tools and apps for EUPrompt installations.
Installations browse this repo under **Workspace → Hub**, install items, and pull
updates when versions change here.

EU-Prompt images bundle this catalog at `/app/hub`, the default `HUB_URL`.
An operator can select a remote catalog or another local checkout through
`HUB_URL`. Remote catalogs are read live; bundled changes arrive with the
application image. This repository is embedded as the `hub/` git submodule.

## Layout

```
index.json                       generated catalog index (commit it)
scripts/generate_index.mjs       regenerates index.json, validates entries
scripts/check_tools.mjs          checks live native-runtime descriptors
scripts/add_app.mjs              adds an app exported from EU-Prompt
tools/<tool_id>/tool.json        native implementation manifest
tools/<tool_id>/metadata.json    native catalog metadata
tools/<tool_id>/tool.py          external Python catalog compatibility
assistants/<assistant_id>/assistant.json
apps/<app_id>/app.json
collections/<collection_id>/collection.json
collections/<collection_id>/examples/<name>.md   optional fictional example documents
```

The backend reads `index.json`, each tool's selected source (`tool.json` for
`format: "primeline-native"`, otherwise `tool.py`), and
`assistants/<id>/assistant.json`, `apps/<id>/app.json` and
`collections/<id>/collection.json`. File locations are derived from ids, never
from paths inside the index. Both tool formats retain the installation's
existing access checks, valves and private execution VM.

## Tools

`tool_id` must be a lowercase Python identifier (letters, digits, underscores).
18 bundled tools use compiled native implementations. Their
`tool.json` has exactly three fields:

```json
{ "runtime": "primeline-native", "version": 1, "tool": "calculator" }
```

The integer `version` is the manifest format version. Catalog title,
description and tool version come from sibling `metadata.json`; the catalog
index marks these entries with `format: "primeline-native"`. Native entries
require an installation that supports this format. Unknown implementations,
fields or format versions are refused; the manifest cannot select an
executable or grant access.

`zammad_read` and `zammad_write` ship as Python catalog tools (`tool.py` only),
so an installation can add them without a matching execution image.

Existing external Python catalogs and saved Python tools remain supported.
Their `tool.py` starts with a frontmatter docstring followed by a `class Tools`.
The frontmatter drives the catalog entry:

```python
"""
title: Rechner
description: Kurze Beschreibung für den Katalog.
version: 1.0.0
"""
```

Bump the catalog tool `version` on every content change — installations only
see an update when it differs from what they installed. Native implementation
changes also require the matching EU-Prompt execution image.

## Assistants

`assistant_id` must be lowercase kebab-case. `assistant.json`:

```json
{
	"id": "email-profi",
	"name": "E-Mail-Profi",
	"version": "1.0.0",
	"description": "Kurze Beschreibung für den Katalog.",
	"system_prompt": "…",
	"params": { "temperature": 0.4 },
	"suggestion_prompts": [{ "content": "…" }],
	"tools": ["calculator"]
}
```

Optional keys: `profile_image_url` (https URL or data URI), `capabilities`,
`builtin_tools` (category toggles, e.g. `{ "web": true }`), `apps` (hub app ids;
each is created as a new app when the assistant is first installed),
`skill_libraries` (public GitHub repository addresses,
`https://github.com/<owner>/<repo>[/tree/<ref>[/<path>]]`). An administrator's
install adds each library the installation does not have yet (its import runs
in the background) and keeps the assistant's skill search to these libraries;
a private copy of the template links only libraries that are already there.

Every assistant needs a nonempty text `description`. Keep it short and actionable:
“Responsible for … Use when … Not for …” (German: “Zuständig für … Nutzen bei …
Nicht für …”). Describe actual tools and responsibilities, including exclusions;
do not copy the system prompt. Discovery shows this text to people and agents.
The index generator refuses missing, blank and non-text descriptions. Bump the
assistant version and regenerate the index when changing its description so
installed assistants can receive the update through the existing update flow.

Portability rules — assistants must work on every installation, so a template
**never** contains: a base model (chosen at install time), access grants,
knowledge bases, or references to tool servers / MCP connections. `tools` may
only list tool ids from this hub; they are installed as dependencies. `apps` may
only list app ids from this hub. `skill_libraries` may only name public GitHub
repositories.

### Vorlagen für Wissensassistenten

Fünf aufeinander abgestimmte Assistenten bilden den Aufbau eines Wissensassistenten ab. Jede Vorlage ist einzeln installierbar; zusammen ergeben sie den Ablauf von den Handbüchern bis zum gepflegten Wissen.

| Vorlage | Baustein | Ergebnis |
| --- | --- | --- |
| `wissensassistent-ingestion` | Handbücher für die Wissensbasis aufbereiten | Bestandsaufnahme, Zuschnitt an den Markdown-Überschriften, Metadaten, Prüffragen vor dem Hochladen |
| `wissensassistent-gespraechsfuehrung` | Prompting und Gesprächsführung | System-Prompt mit Antwortregeln, Rückfragen, Fundstellen und Übergabe an Menschen |
| `wissensassistent-abnahmetest` | Nachweis vor dem Livegang | Prüffragensatz, Bewertung von Antwort und Fundstelle, Kennzahlen und Schwellen |
| `wissensassistent-flywheel` | Wissens-Flywheel mit Human in the Loop | Auswertung des Anfrageprotokolls, gebündelte Lücken, Prüfaufträge, Wirkungsmessung |
| `wissensassistent-experteninterview` | Geführte Experteninterviews | Interviewleitfaden, Gesprächsführung und Wissensartikel für Wissen, das in keinem Handbuch steht |

Die Vorlagen enthalten bewusst keine Wissensbasis, kein Basismodell und keine Zugriffsrechte: Diese Entscheidungen trifft die Installation. `wissensassistent-ingestion`, `wissensassistent-abnahmetest` und `wissensassistent-flywheel` bringen `table_analysis` für angehängte Bestands-, Prüf- und Frageprotokolle mit.

Die App `wissens-flywheel` ist der Ort für den Regelkreis: Fragen, Lücken, Maßnahmen und Freigaben als Board, mit Kennzahlen und einem wöchentlichen Durchlauf. Sie ist unabhängig von den Assistenten installierbar.

## Apps

An app is a ready-made EU-Prompt app (record types, views, dashboard,
automations, optional sample records) in the portable template format the app
page downloads (**App → Settings → Download template**). `app_id` must be
lowercase kebab-case; `app.json` needs `id`, `name`, `version`, `description`
and non-empty `record_types`.

Every installation lists hub apps in its app template gallery, and agents find
them through `list_app_templates`, so anyone allowed to create apps — and their
agents — can install one. Each install creates a new app; its automations start
paused and the creator decides who gets access.

To share an app:

```sh
node scripts/add_app.mjs ~/Downloads/my-app.json [app-id] [version]
```

The script derives a kebab-case id, sets `version` (default `1.0.0`), removes
installation-local keys (`access_grants`, `exported_at`, `source_project_id`,
`source_project_name`) and regenerates `index.json`. It warns when records are
included: publish only sample data, never client data. Bump `version` when you
replace an app.

### Vibe apps (`"format": "vibe-app-v1"`)

A second app format carries an app built in the App Studio with its own
database. `app.json` has a top-level `"format": "vibe-app-v1"`, `id` (equal to
the directory), `name`, `version`, `description`, `category`, optional `tags`,
a `vibe_app` object and `migrations`:

- `vibe_app.files` maps relative paths (`.svelte`, `.js`, `.css`, `.json`) to
  source text; `vibe_app.entry` is one of them and ends in `.svelte`.
  `vibe_app.operations` are the named, parameterised SQL statements the app may
  run; `vibe_app.capabilities`, `brand_profile_id` and `knowledge_slots` complete
  the shape.
- `migrations` is a non-empty list of `{id, description, sql}` that create the
  schema. They contain no seed rows and no real names.

An app may bring forms in an optional top-level `forms` list (1 to 10). It must
then list `"forms"` in `requires`, so that an older server refuses the app
instead of installing it without them. Each form has a `key`, a `name`, a
`definition` (the questions, as the forms builder of the App Studio stores
them) and optionally:

- `retention_days`: how long answers are kept.
- `hand_over`: the setup of "Add to the app", with which an editor turns one
  answer into an entry. It names a writing operation of the app and a source
  for its params: `{"field": "<question>"}`, `{"value": …}`,
  `{"answer_id": true}` (a stable id, so that a second try adds nothing twice),
  `{"choose": {"operation", "value", "label"}}` (the editor picks a row) or
  `{"ask": true}` (the editor types it). Optional `labels` name the params in
  the reader's language: `{"site_id": "Baustelle"}`.

An installed form is always closed. Who may fill it in, and the privacy notice
a website form needs, are decided on the installation and are not part of the
template. A newer version of an app does not change an installed copy.

`index.json` lists such an app like a legacy app (`id`, `name`, `description`,
`version`, `category`) plus `"format": "vibe-app-v1"`; legacy entries have no
`format` key. Any other `format` value is refused.

Generator-enforced (structure and portability): the keys and non-empty texts
above, `entry` in `files`, safe relative file paths with the allowed
extensions and at most 30 files, a non-empty `migrations` list with unique
ids, no `capabilities.sql_connector`, `brand_profile_id` absent or empty, at
most 8 `knowledge_slots` whose `key` matches `^[a-z0-9_-]{1,40}$` and whose
`knowledge_base_id` is absent or `null`.

Server-enforced when the app is installed (not checked here): at most 30
files, 200 KiB per file and 600 KiB in total, 64 operations, 8 knowledge slots
and 20 migrations, plus the SQL, parameters and access rules themselves.

A collection may list such apps in its `apps`, and one app may be listed by
several collections (the server keeps one copy). On a demo instance, a
collection install with example documents binds the knowledge slot `primary`
of its apps to the collection's example knowledge base; on any other
installation slots stay unbound.

## Collections

A collection is a named set of assistants and apps for one target group (law
firm, practice, insurance, IT service, sales, marketing). An administrator
installs the whole set in one step. `collection_id` must be lowercase
kebab-case and equal to the directory name. `collection.json`:

```json
{
	"id": "kanzlei",
	"name": "Kanzlei",
	"version": "1.0.0",
	"description": "Zuständig für … Nutzen bei … Nicht für …",
	"assistants": ["kanzlei-vertragspruefung"],
	"apps": [],
	"examples": {
		"face": "Recht",
		"knowledge": {
			"name": "Beispielwissen {{company}} {{face}}",
			"description": "Erfundene Unterlagen …",
			"documents": ["ueber-diese-beispiele", "klausel-playbook-liefervertraege"],
			"assistants": ["kanzlei-vertragspruefung"]
		}
	}
}
```

Enforced by `generate_index.mjs` (the index is not written when one fails):

- Exactly these keys; `examples` is optional. `name`, `description` and
  `version` are non-empty text.
- `assistants` (at least one) and `apps` list ids that exist in this Hub, each
  at most once.
- `examples.knowledge.documents`: 1 to 12 kebab-case names, each at most once,
  each with a non-empty `examples/<name>.md` of at most 1 MiB.
  `examples.knowledge.assistants` is a non-empty subset of the collection's
  `assistants`.
- The fictional company is called “imaginary-part”; the server replaces
  `{{company}}` with it. The literal name (compared case-insensitively) appears
  nowhere in `examples.face`, the knowledge name or description, or any example
  document; only the tokens stand for it.
- `index.json` lists each collection as `id`, `name`, `description`, `version`,
  `assistants`, `apps` and `has_examples`.

Conventions reviewers check (not machine-enforced):

- The description follows the assistant rule (“Zuständig für … Nutzen bei …
  Nicht für …”).
- A collection brings no new kind of content: its assistants and apps stay
  portable and work for real customers without the example documents. Installing
  a collection must not download anything or need credentials, so a collection
  does not list assistants with `skill_libraries` or tools that call external
  services needing access.
- Assistant suggestion prompts make sense without the example documents.
- The example documents are the only fictional part. The first one
  (`ueber-diese-beispiele`) says that company, people, cases and figures are
  invented and that nothing is advice. They contain no real firm, person, case
  number, IBAN, phone number or e-mail address, and no product or competitor
  brands.
- Example documents are only installed on demo instances, never on a production
  installation. They may use two tokens that the installer replaces: `{{company}}`
  (the fictional umbrella company) and `{{face}}` (the collection's
  `examples.face`). Only `examples.knowledge.name` and the documents use them.

## Übernommene Werkzeuge

Herkunft, Urheber und Lizenz übernommener Werkzeuge stehen in
[THIRD_PARTY.md](THIRD_PARTY.md) und zusätzlich im Kopf jeder betroffenen
`tool.py` beziehungsweise in `metadata.json` bei nativen Werkzeugen.
Die ursprünglichen Herkunftsblöcke bleiben zusätzlich in
[SOURCE_NOTICES.md](SOURCE_NOTICES.md) erhalten; der native Ausführungsdienst
liefert die zugehörigen Hinweise und Lizenztexte mit.

## Workflow

1. Add or edit items.
2. `node scripts/generate_index.mjs` (validates and rewrites `index.json`).
3. `node scripts/check_tools.mjs` delegates each source to
   `primeline-exec-runner --describe-tool`, evaluating its live constructor and
   function schemas. Set `PRIMELINE_EXEC_RUNNER_BIN` if the native executable
   is not on PATH. Its interpreter needs the tool's external dependencies;
   missing dependencies produce skip notices, while dead host imports and
   invalid constructors or schemas fail. The command starts no listener and
   installs no packages.
4. Commit everything, including `index.json`.

The helpers require Node.js 18 or newer and use only built-in modules. They
work from a standalone Hub checkout; the checker additionally needs the
native runtime and its matching interpreter environment.
