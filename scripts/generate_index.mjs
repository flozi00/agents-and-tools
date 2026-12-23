#!/usr/bin/env node
// This catalog helper is self-contained when the Hub is checked out separately.
import { existsSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

export const HUB = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const object = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);
const truthy = (value) =>
	Array.isArray(value)
		? value.length > 0
		: object(value)
			? Object.keys(value).length > 0
			: Boolean(value);
const strip = (value) =>
	value.replace(
		/^[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+|[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+$/g,
		''
	);
function compare(left, right) {
	const a = Array.from(left, (char) => char.codePointAt(0));
	const b = Array.from(right, (char) => char.codePointAt(0));
	for (let index = 0; index < Math.min(a.length, b.length); index++)
		if (a[index] !== b[index]) return a[index] - b[index];
	return a.length - b.length;
}
function file(path) {
	return existsSync(path) && statSync(path).isFile();
}
function readJson(path) {
	return JSON.parse(readFileSync(path, 'utf8'));
}
export function directories(root, name) {
	const directory = join(root, name);
	if (!existsSync(directory) || !statSync(directory).isDirectory()) return [];
	return readdirSync(directory)
		.filter((entry) => statSync(join(directory, entry)).isDirectory())
		.sort(compare);
}
function toolId(id) {
	const identifier = /^[_\p{ID_Start}][_\p{ID_Continue}]*$/u;
	return identifier.test(id) && identifier.test(id.normalize('NFKC')) && id === id.toLowerCase();
}
function frontmatter(content) {
	const match = /^\s*("""|''')([\s\S]*?)\1/.exec(content);
	if (!match) return {};
	const result = {};
	for (const line of match[2].split(/\r\n?|\n/))
		if (line.includes(':')) {
			const colon = line.indexOf(':');
			Object.defineProperty(result, strip(line.slice(0, colon)), {
				value: strip(line.slice(colon + 1)),
				enumerable: true,
				writable: true,
				configurable: true
			});
		}
	return result;
}
export function readTool(root, id) {
	if (!toolId(id)) throw new Error(`tool id "${id}" must be a lowercase Python identifier`);
	const base = join(root, 'tools', id);
	const python = join(base, 'tool.py');
	const native = join(base, 'tool.json');
	if (file(python) && file(native))
		throw new Error(`tools/${id} has ambiguous Python and native sources`);
	if (file(native)) {
		const manifest = readJson(native);
		if (
			!object(manifest) ||
			Object.keys(manifest).sort().join(',') !== 'runtime,tool,version' ||
			manifest.runtime !== 'primeline-native' ||
			manifest.version !== 1 ||
			typeof manifest.tool !== 'string' ||
			!toolId(manifest.tool)
		)
			throw new Error(`tools/${id}/tool.json has an unsupported native manifest`);
		const metadata = readJson(join(base, 'metadata.json'));
		if (!object(metadata)) throw new Error(`tools/${id}/metadata.json must contain an object`);
		return {
			id,
			content: readFileSync(native, 'utf8'),
			frontmatter: metadata,
			format: 'primeline-native'
		};
	}
	if (!file(python)) throw new Error(`tools/${id}/tool.py or tool.json is missing`);
	const content = readFileSync(python, 'utf8');
	return { id, content, frontmatter: frontmatter(content), format: 'python' };
}
// Keys an exported app carries that tie it to one installation.
export const APP_LOCAL_KEYS = [
	'access_grants',
	'exported_at',
	'source_project_id',
	'source_project_name'
];
export const APP_ID = /^[a-z0-9][a-z0-9-]{0,63}$/;
// A skill library an assistant brings: the installation validates it fully before importing.
const GITHUB_REPOSITORY = /^https:\/\/github\.com\/[A-Za-z0-9-]+\/[A-Za-z0-9._-]+(\/tree\/\S+)?$/;
// Apps built in the App Studio with their own database. The structure is checked here; the server
// enforces the limits (files, sizes, operations, migrations) and the SQL itself.
export const VIBE_APP_FORMAT = 'vibe-app-v1';
export const VIBE_FILE_EXTENSIONS = ['.svelte', '.js', '.css', '.json'];
export const VIBE_MAX_FILES = 30;
export const VIBE_MAX_SLOTS = 8;
export const VIBE_SLOT_KEY = /^[a-z0-9_-]{1,40}$/;
function vibeText(value, key, label) {
	if (typeof value[key] !== 'string' || !strip(value[key]))
		throw new Error(`${label}: "${key}" must be non-empty text`);
}
function vibeFilePath(path) {
	if (typeof path !== 'string' || !path || path.startsWith('/') || path.includes('\\'))
		return false;
	if (path.split('/').some((part) => part === '' || part === '.' || part === '..')) return false;
	return VIBE_FILE_EXTENSIONS.some((extension) => path.endsWith(extension));
}
// Forms an app brings along. The structure is checked here; the server checks every question and
// the "Add to the app" setup in full before it installs anything.
export const FORM_KEYS = ['key', 'name', 'definition', 'retention_days', 'hand_over'];
export const FORM_KEY = /^[a-z][a-z0-9-]{0,39}$/;
export const MAX_APP_FORMS = 10;
function readForms(template, label) {
	if (!Object.hasOwn(template, 'forms')) return;
	const forms = template.forms;
	if (!Array.isArray(forms) || forms.length === 0 || forms.length > MAX_APP_FORMS)
		throw new Error(`${label}: "forms" must list 1 to ${MAX_APP_FORMS} forms`);
	// Without this an older server would install the app and silently drop its forms.
	if (!Array.isArray(template.requires) || !template.requires.includes('forms'))
		throw new Error(`${label}: an app with forms must list "forms" in "requires"`);
	const keys = new Set();
	for (const form of forms) {
		if (!object(form) || typeof form.key !== 'string' || !FORM_KEY.test(form.key))
			throw new Error(`${label}: every form needs a key matching ${FORM_KEY}`);
		const where = `${label}: form "${form.key}"`;
		if (keys.has(form.key)) throw new Error(`${where} is listed twice`);
		keys.add(form.key);
		for (const key of Object.keys(form))
			if (!FORM_KEYS.includes(key)) throw new Error(`${where}: unknown field "${key}"`);
		vibeText(form, 'name', where);
		const fields = object(form.definition) ? form.definition.fields : undefined;
		if (!Array.isArray(fields) || fields.length === 0)
			throw new Error(`${where}: "definition" needs at least one question in "fields"`);
		const setup = form.hand_over;
		if (setup === undefined || setup === null) continue;
		const operations = object(template.vibe_app.operations) ? template.vibe_app.operations : {};
		if (!object(setup) || !object(setup.params) || !Object.hasOwn(operations, setup.operation))
			throw new Error(`${where}: "hand_over" must name an operation of this app and its params`);
		const known = operations[setup.operation].params ?? {};
		const questions = new Set(fields.map((field) => field?.key));
		for (const [param, source] of Object.entries(setup.params)) {
			if (!Object.hasOwn(known, param))
				throw new Error(`${where}: "${setup.operation}" has no param "${param}"`);
			if (!object(source) || Object.keys(source).length !== 1)
				throw new Error(`${where}: param "${param}" needs exactly one source`);
			if (Object.hasOwn(source, 'field') && !questions.has(source.field))
				throw new Error(`${where}: param "${param}" names an unknown question "${source.field}"`);
			if (Object.hasOwn(source, 'choose') && !Object.hasOwn(operations, source.choose?.operation))
				throw new Error(`${where}: param "${param}" chooses from an unknown operation`);
		}
		for (const param of Object.keys(setup.labels ?? {}))
			if (!Object.hasOwn(known, param))
				throw new Error(`${where}: "labels" names an unknown param "${param}"`);
		for (const [param, spec] of Object.entries(known))
			if (spec?.required === true && !Object.hasOwn(setup.params, param))
				throw new Error(`${where}: required param "${param}" has no source`);
	}
}
function readVibeApp(template, id) {
	const label = `apps/${id}`;
	for (const key of ['name', 'version', 'description', 'category']) vibeText(template, key, label);
	for (const key of APP_LOCAL_KEYS)
		if (Object.hasOwn(template, key))
			throw new Error(`${label}: "${key}" is not portable and not allowed in apps`);
	const vibe = template.vibe_app;
	if (!object(vibe)) throw new Error(`${label}: "vibe_app" must be an object`);
	const files = vibe.files;
	if (!object(files) || Object.keys(files).length === 0)
		throw new Error(`${label}: vibe_app.files must be a non-empty object`);
	if (Object.keys(files).length > VIBE_MAX_FILES)
		throw new Error(`${label}: vibe_app.files has more than ${VIBE_MAX_FILES} files`);
	for (const [path, content] of Object.entries(files)) {
		if (!vibeFilePath(path))
			throw new Error(`${label}: file path "${path}" must be relative, without "..", ending in .svelte, .js, .css or .json`);
		if (typeof content !== 'string')
			throw new Error(`${label}: file "${path}" must contain text`);
	}
	if (typeof vibe.entry !== 'string' || !vibe.entry.endsWith('.svelte') || !Object.hasOwn(files, vibe.entry))
		throw new Error(`${label}: vibe_app.entry must be a .svelte file listed in files`);
	if (!Array.isArray(template.migrations) || template.migrations.length === 0)
		throw new Error(`${label}: "migrations" must be a non-empty array`);
	const migrationIds = new Set();
	for (const migration of template.migrations) {
		if (!object(migration)) throw new Error(`${label}: every migration must be an object`);
		for (const key of ['id', 'description', 'sql']) vibeText(migration, key, `${label}: migration`);
		if (migrationIds.has(migration.id))
			throw new Error(`${label}: migration id "${migration.id}" is used twice`);
		migrationIds.add(migration.id);
	}
	if (vibe.capabilities !== undefined && !object(vibe.capabilities))
		throw new Error(`${label}: vibe_app.capabilities must be an object`);
	if (vibe.capabilities?.sql_connector === true)
		throw new Error(`${label}: capabilities.sql_connector is not portable`);
	if (vibe.brand_profile_id !== undefined && vibe.brand_profile_id !== '')
		throw new Error(`${label}: brand_profile_id is not portable`);
	const slots = vibe.knowledge_slots === undefined ? [] : vibe.knowledge_slots;
	if (!Array.isArray(slots)) throw new Error(`${label}: knowledge_slots must be an array`);
	if (slots.length > VIBE_MAX_SLOTS)
		throw new Error(`${label}: at most ${VIBE_MAX_SLOTS} knowledge slots are allowed`);
	for (const slot of slots) {
		if (!object(slot) || typeof slot.key !== 'string' || !VIBE_SLOT_KEY.test(slot.key))
			throw new Error(`${label}: every knowledge slot needs a key matching ${VIBE_SLOT_KEY}`);
		if (slot.knowledge_base_id !== undefined && slot.knowledge_base_id !== null)
			throw new Error(`${label}: knowledge slot "${slot.key}" must not be bound to a knowledge base`);
	}
	readForms(template, label);
	return {
		id,
		name: template.name,
		description: template.description,
		version: template.version,
		category: template.category,
		format: VIBE_APP_FORMAT
	};
}
export function readApp(root, id) {
	if (!APP_ID.test(id)) throw new Error(`app id "${id}" must be lowercase kebab-case`);
	const path = join(root, 'apps', id, 'app.json');
	if (!file(path)) throw new Error(`apps/${id}/app.json is missing`);
	const template = readJson(path);
	if (!object(template) || template.id !== id)
		throw new Error(`apps/${id}: "id" must equal the directory name`);
	if (Object.hasOwn(template, 'format')) {
		if (template.format !== VIBE_APP_FORMAT)
			throw new Error(`apps/${id}: unsupported app format "${template.format}"`);
		return readVibeApp(template, id);
	}
	for (const key of ['name', 'version', 'description'])
		if (!truthy(template[key])) throw new Error(`apps/${id}: "${key}" is required`);
	for (const key of APP_LOCAL_KEYS)
		if (Object.hasOwn(template, key))
			throw new Error(`apps/${id}: "${key}" is not portable and not allowed in apps`);
	if (!Array.isArray(template.record_types) || template.record_types.length === 0)
		throw new Error(`apps/${id}: record_types must be a non-empty array`);
	const entry = {
		id,
		name: template.name,
		description: template.description,
		version: template.version
	};
	if (truthy(template.category)) entry.category = template.category;
	return entry;
}
// A collection names a target group's assistants and apps; its optional example documents are
// fictional and only installed on demo instances. File locations derive from ids.
export const COLLECTION_KEYS = [
	'id',
	'name',
	'version',
	'description',
	'assistants',
	'apps',
	'examples'
];
export const COLLECTION_EXAMPLES_KEYS = ['face', 'knowledge'];
export const COLLECTION_KNOWLEDGE_KEYS = ['name', 'description', 'documents', 'assistants'];
// The server's limits for the example knowledge base, and the fictional company name that only
// the tokens may stand for (the installer replaces them).
export const COLLECTION_MAX_DOCUMENTS = 12;
export const COLLECTION_MAX_DOCUMENT_BYTES = 1024 * 1024;
export const COLLECTION_COMPANY_NAME = 'imaginary-part';
function collectionKeys(value, allowed, label, optional = []) {
	if (!object(value)) throw new Error(`${label} must be an object`);
	for (const key of Object.keys(value))
		if (!allowed.includes(key)) throw new Error(`${label}: unknown field "${key}"`);
	for (const key of allowed)
		if (!optional.includes(key) && !Object.hasOwn(value, key))
			throw new Error(`${label}: "${key}" is required`);
}
function collectionNoPlaceholder(text, where) {
	if (text.toLowerCase().includes(COLLECTION_COMPANY_NAME))
		throw new Error(`${where} names "${COLLECTION_COMPANY_NAME}": use the tokens only`);
}
function collectionText(value, key, label) {
	if (typeof value[key] !== 'string' || !strip(value[key]))
		throw new Error(`${label}: "${key}" must be non-empty text`);
}
function collectionIds(value, key, known, label, kind, atLeastOne) {
	const ids = value[key];
	if (!Array.isArray(ids)) throw new Error(`${label}: "${key}" must be an array`);
	if (atLeastOne && ids.length === 0)
		throw new Error(`${label}: "${key}" needs at least one entry`);
	for (const id of ids)
		if (typeof id !== 'string' || !known.has(id))
			throw new Error(`${label}: references unknown hub ${kind} "${id}"`);
	if (new Set(ids).size !== ids.length) throw new Error(`${label}: "${key}" lists an id twice`);
	return ids;
}
export function readCollection(root, id, knownAssistants, knownApps) {
	if (!APP_ID.test(id)) throw new Error(`collection id "${id}" must be lowercase kebab-case`);
	const label = `collections/${id}`;
	const path = join(root, 'collections', id, 'collection.json');
	if (!file(path)) throw new Error(`${label}/collection.json is missing`);
	const template = readJson(path);
	if (!object(template)) throw new Error(`${label}: collection.json must contain an object`);
	collectionKeys(template, COLLECTION_KEYS, label, ['examples']);
	if (template.id !== id) throw new Error(`${label}: "id" must equal the directory name`);
	for (const key of ['name', 'description', 'version']) collectionText(template, key, label);
	const assistants = collectionIds(
		template,
		'assistants',
		knownAssistants,
		label,
		'assistant',
		true
	);
	const apps = collectionIds(template, 'apps', knownApps, label, 'app', false);
	const examples = template.examples;
	if (Object.hasOwn(template, 'examples')) {
		const where = `${label}: examples`;
		const inner = `${where}.knowledge`;
		collectionKeys(examples, COLLECTION_EXAMPLES_KEYS, where);
		collectionText(examples, 'face', where);
		collectionNoPlaceholder(examples.face, `${where}.face`);
		const knowledge = examples.knowledge;
		collectionKeys(knowledge, COLLECTION_KNOWLEDGE_KEYS, inner);
		for (const key of ['name', 'description']) {
			collectionText(knowledge, key, inner);
			collectionNoPlaceholder(knowledge[key], `${inner}.${key}`);
		}
		const documents = knowledge.documents;
		if (!Array.isArray(documents) || documents.length === 0)
			throw new Error(`${inner}: "documents" must be a non-empty array`);
		if (documents.length > COLLECTION_MAX_DOCUMENTS)
			throw new Error(`${inner}: at most ${COLLECTION_MAX_DOCUMENTS} documents are allowed`);
		for (const name of documents) {
			if (typeof name !== 'string' || !APP_ID.test(name))
				throw new Error(`${inner}: document name "${name}" must be lowercase kebab-case`);
			const document = join(root, 'collections', id, 'examples', `${name}.md`);
			if (!file(document)) throw new Error(`${label}/examples/${name}.md is missing or empty`);
			const bytes = readFileSync(document);
			if (bytes.length > COLLECTION_MAX_DOCUMENT_BYTES)
				throw new Error(`${label}/examples/${name}.md is larger than 1 MiB`);
			const text = bytes.toString('utf8');
			if (!strip(text)) throw new Error(`${label}/examples/${name}.md is missing or empty`);
			collectionNoPlaceholder(text, `${label}/examples/${name}.md`);
		}
		if (new Set(documents).size !== documents.length)
			throw new Error(`${inner}: "documents" lists a name twice`);
		const members = new Set(assistants);
		collectionIds(knowledge, 'assistants', members, inner, 'assistant', true);
	}
	return {
		id,
		name: template.name,
		description: template.description,
		version: template.version,
		assistants,
		apps,
		has_examples: Object.hasOwn(template, 'examples')
	};
}
export function generateIndex(root = HUB) {
	const tools = directories(root, 'tools').map((id) => {
		const record = readTool(root, id);
		const metadata = record.frontmatter;
		if (!truthy(metadata.version)) throw new Error(`tools/${id} metadata needs a version`);
		const entry = {
			id,
			name: truthy(metadata.title) ? metadata.title : id,
			description: truthy(metadata.description) ? metadata.description : '',
			version: metadata.version
		};
		if (truthy(metadata.requirements)) entry.requirements = metadata.requirements;
		if (record.format === 'primeline-native') entry.format = record.format;
		return entry;
	});
	const known = new Set(tools.map((tool) => tool.id));
	const apps = directories(root, 'apps').map((id) => readApp(root, id));
	const knownApps = new Set(apps.map((app) => app.id));
	const assistants = directories(root, 'assistants').map((id) => {
		if (!/^[a-z0-9][a-z0-9-]{0,63}$/.test(id))
			throw new Error(`assistant id "${id}" must be lowercase kebab-case`);
		const path = join(root, 'assistants', id, 'assistant.json');
		if (!file(path)) throw new Error(`assistants/${id}/assistant.json is missing`);
		const template = readJson(path);
		if (!object(template) || template.id !== id)
			throw new Error(`assistants/${id}: "id" must equal the directory name`);
		for (const key of ['name', 'version', 'description', 'system_prompt'])
			if (!truthy(template[key])) throw new Error(`assistants/${id}: "${key}" is required`);
		if (typeof template.description !== 'string' || !template.description.trim())
			throw new Error(`assistants/${id}: "description" must be non-empty text`);
		for (const key of ['base_model_id', 'access_grants', 'access_control', 'knowledgeBaseIds'])
			if (Object.hasOwn(template, key))
				throw new Error(`assistants/${id}: "${key}" is not portable and not allowed in templates`);
		const dependencies = Object.hasOwn(template, 'tools') ? template.tools : [];
		if (!Array.isArray(dependencies)) throw new Error(`assistants/${id}: tools must be an array`);
		for (const dependency of dependencies)
			if (!known.has(dependency))
				throw new Error(`assistants/${id}: references unknown hub tool "${dependency}"`);
		const appDependencies = Object.hasOwn(template, 'apps') ? template.apps : [];
		if (!Array.isArray(appDependencies)) throw new Error(`assistants/${id}: apps must be an array`);
		for (const dependency of appDependencies)
			if (!knownApps.has(dependency))
				throw new Error(`assistants/${id}: references unknown hub app "${dependency}"`);
		const libraries = Object.hasOwn(template, 'skill_libraries') ? template.skill_libraries : [];
		if (!Array.isArray(libraries))
			throw new Error(`assistants/${id}: skill_libraries must be an array`);
		for (const library of libraries)
			if (typeof library !== 'string' || !GITHUB_REPOSITORY.test(library))
				throw new Error(
					`assistants/${id}: skill library "${library}" is not a public GitHub repository address`
				);
		if (new Set(libraries).size !== libraries.length)
			throw new Error(`assistants/${id}: skill_libraries lists a library twice`);
		const entry = {
			id,
			name: template.name,
			description: template.description,
			version: template.version,
			tools: dependencies
		};
		if (appDependencies.length > 0) entry.apps = appDependencies;
		if (libraries.length > 0) entry.skill_libraries = libraries;
		if (truthy(template.profile_image_url)) entry.profile_image_url = template.profile_image_url;
		return entry;
	});
	const knownAssistants = new Set(assistants.map((assistant) => assistant.id));
	const collections = directories(root, 'collections').map((id) =>
		readCollection(root, id, knownAssistants, knownApps)
	);
	const index = { version: 1, assistants, tools, apps, collections };
	writeFileSync(join(root, 'index.json'), JSON.stringify(index, null, 2) + '\n', 'utf8');
	return index;
}
if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
	try {
		if (process.argv.length !== 2) throw new Error('usage: node scripts/generate_index.mjs');
		const index = generateIndex();
		console.log(
			`index.json written: ${index.assistants.length} assistants, ${index.tools.length} tools, ${index.apps.length} apps, ${index.collections.length} collections`
		);
	} catch (error) {
		console.error(`error: ${error.message}`);
		process.exitCode = 1;
	}
}
