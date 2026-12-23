import assert from 'node:assert/strict';
import {
	cpSync,
	mkdtempSync,
	mkdirSync,
	readFileSync,
	readdirSync,
	rmSync,
	writeFileSync
} from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { generateIndex } from '../scripts/generate_index.mjs';
import { checkTools } from '../scripts/check_tools.mjs';
import { addApp, appId } from '../scripts/add_app.mjs';

function fixture(t) {
	const root = mkdtempSync(join(tmpdir(), 'hub-catalog-'));
	t.after(() => rmSync(root, { recursive: true, force: true }));
	return root;
}
function write(root, file, text) {
	const path = join(root, file);
	mkdirSync(dirname(path), { recursive: true });
	writeFileSync(path, text);
}
const python =
	'"""\ntitle: Legacy tool\ndescription: Kept legacy description\nversion: 2.0\nrequirements: requests\n"""\nclass Tools: pass\n';
const native = '{"runtime":"primeline-native","version":1,"tool":"calculator"}';
const metadata = { title: 'Rechner', description: 'Exakte Rechnung', version: '1.0.1' };

test('every published assistant has a description in its template and discovery index', () => {
	const root = new URL('../', import.meta.url);
	const index = JSON.parse(readFileSync(new URL('index.json', root), 'utf8'));
	for (const directory of readdirSync(new URL('assistants/', root), { withFileTypes: true })) {
		if (!directory.isDirectory()) continue;
		const template = JSON.parse(
			readFileSync(new URL(`assistants/${directory.name}/assistant.json`, root), 'utf8')
		);
		assert.equal(typeof template.description, 'string', `${directory.name}: missing description`);
		assert.ok(template.description.trim(), `${directory.name}: empty description`);
		assert.equal(
			index.assistants.find((entry) => entry.id === template.id)?.description,
			template.description,
			`${directory.name}: discovery description is missing or outdated`
		);
	}
});

function tool(root, id = 'calculator') {
	write(root, `tools/${id}/tool.json`, native);
	write(root, `tools/${id}/metadata.json`, JSON.stringify(metadata));
}

test('standalone index preserves Python metadata and adds an explicit native format', (t) => {
	const root = fixture(t);
	tool(root);
	write(root, 'tools/legacy/tool.py', python);
	write(
		root,
		'assistants/finance/assistant.json',
		JSON.stringify({
			id: 'finance',
			name: 'Finance',
			description: 'Helper',
			version: '1.0',
			system_prompt: 'Help',
			tools: ['calculator', 'legacy']
		})
	);
	const result = generateIndex(root);
	assert.deepEqual(result, {
		version: 1,
		assistants: [
			{
				id: 'finance',
				name: 'Finance',
				description: 'Helper',
				version: '1.0',
				tools: ['calculator', 'legacy']
			}
		],
		tools: [
			{
				id: 'calculator',
				name: 'Rechner',
				description: 'Exakte Rechnung',
				version: '1.0.1',
				format: 'primeline-native'
			},
			{
				id: 'legacy',
				name: 'Legacy tool',
				description: 'Kept legacy description',
				version: '2.0',
				requirements: 'requests'
			}
		],
		apps: [],
		collections: []
	});
	assert.equal(
		readFileSync(join(root, 'index.json'), 'utf8'),
		JSON.stringify(result, null, 2) + '\n'
	);
});

test('index refuses broken source metadata and ambiguous formats without overwriting prior output', (t) => {
	for (const kind of [
		'missing-metadata',
		'missing-version',
		'extra-manifest-field',
		'unsupported-version',
		'ambiguous-source'
	]) {
		const root = fixture(t);
		tool(root);
		write(root, 'index.json', 'previous');
		if (kind === 'missing-metadata') rmSync(join(root, 'tools/calculator/metadata.json'));
		if (kind === 'missing-version') write(root, 'tools/calculator/metadata.json', '{}');
		if (kind === 'extra-manifest-field')
			write(root, 'tools/calculator/tool.json', native.slice(0, -1) + ',"command":"private"}');
		if (kind === 'unsupported-version')
			write(root, 'tools/calculator/tool.json', native.replace('"version":1', '"version":2'));
		if (kind === 'ambiguous-source') write(root, 'tools/calculator/tool.py', python);
		assert.throws(() => generateIndex(root));
		assert.equal(readFileSync(join(root, 'index.json'), 'utf8'), 'previous');
	}
});

test('index keeps assistant portability, identifier and dependency refusals', (t) => {
	for (const change of [
		{ base_model_id: 'forbidden' },
		{ access_grants: [] },
		{ knowledgeBaseIds: [] },
		{ tools: ['missing'] },
		{ id: 'other' },
		{ system_prompt: '' },
		{ description: undefined },
		{ description: '   ' },
		{ description: 7 }
	]) {
		const root = fixture(t);
		tool(root);
		write(
			root,
			'assistants/finance/assistant.json',
			JSON.stringify({
				id: 'finance',
				name: 'Finance',
				description: 'Helper',
				version: '1',
				system_prompt: 'Help',
				tools: ['calculator'],
				...change
			})
		);
		assert.throws(() => generateIndex(root));
	}
	const root = fixture(t);
	write(root, 'tools/Bad-ID/tool.py', python);
	assert.throws(() => generateIndex(root), /identifier/);
});

test('native checker delegates actual descriptor creation for every catalog source', async (t) => {
	const root = fixture(t);
	tool(root);
	write(root, 'tools/legacy/tool.py', python);
	const calls = [];
	const result = await checkTools(root, {
		describe: async (request) => {
			calls.push(request);
			return {
				status: 200,
				body: {
					type: 'tool',
					specs: [{ name: 'run', parameters: { type: 'object', properties: {} } }]
				}
			};
		}
	});
	assert.equal(result.failures.length, 0);
	assert.equal(result.skipped.length, 0);
	assert.equal(calls.length, 2);
	assert.deepEqual(calls[0], { kind: 'tool', id: 'calculator', content: native });
	assert.equal(calls[1].content, python);
});

test('checker refuses dead host imports, failed constructors, empty specs and malformed replies', async (t) => {
	for (const reply of [
		{ status: 400, body: { detail: "No module named 'open_webui.dead'" } },
		{ status: 400, body: { detail: 'constructor failed' } },
		{ status: 200, body: { specs: [] } },
		{ status: 200, body: {} },
		null
	]) {
		const root = fixture(t);
		tool(root);
		const result = await checkTools(root, { describe: async () => reply });
		assert.equal(result.failures.length, 1);
		assert.equal(result.skipped.length, 0);
	}
});

test('checker preserves missing external-dependency notices while continuing other tools', async (t) => {
	const root = fixture(t);
	tool(root);
	write(root, 'tools/legacy/tool.py', python);
	const result = await checkTools(root, {
		describe: async (request) =>
			request.id === 'legacy'
				? { status: 400, body: { detail: "No module named 'requests'" } }
				: {
						status: 200,
						body: {
							type: 'tool',
							specs: [
								{
									name: 'calculate',
									parameters: { properties: { expression: { type: 'string' } } }
								}
							]
						}
					}
	});
	assert.equal(result.failures.length, 0);
	assert.deepEqual(result.skipped, ['legacy']);
	assert.equal(result.checked, 2);
});

const app = {
	id: 'notary',
	name: 'Notary',
	description: 'Property purchases',
	version: '1.0.0',
	category: 'Legal',
	record_types: [{ key: 'case', name: 'Case', fields: [] }],
	views: [],
	records: []
};

test('index lists apps and the apps an assistant brings along', (t) => {
	const root = fixture(t);
	write(root, 'apps/notary/app.json', JSON.stringify(app));
	write(
		root,
		'assistants/notar/assistant.json',
		JSON.stringify({
			id: 'notar',
			name: 'Notar',
			description: 'Helper',
			version: '1',
			system_prompt: 'Help',
			apps: ['notary']
		})
	);
	const result = generateIndex(root);
	assert.deepEqual(result.apps, [
		{
			id: 'notary',
			name: 'Notary',
			description: 'Property purchases',
			version: '1.0.0',
			category: 'Legal'
		}
	]);
	assert.deepEqual(result.assistants[0].apps, ['notary']);
});

test('index refuses non-portable, unnamed or mismatched apps and unknown app dependencies', (t) => {
	for (const change of [
		{ id: 'other' },
		{ version: '' },
		{ record_types: [] },
		{ access_grants: [] },
		{ source_project_id: null },
		{ exported_at: 1 }
	]) {
		const root = fixture(t);
		write(root, 'apps/notary/app.json', JSON.stringify({ ...app, ...change }));
		assert.throws(() => generateIndex(root));
	}
	const root = fixture(t);
	write(
		root,
		'assistants/notar/assistant.json',
		JSON.stringify({
			id: 'notar',
			name: 'Notar',
			description: 'Helper',
			version: '1',
			system_prompt: 'Help',
			apps: ['missing']
		})
	);
	assert.throws(() => generateIndex(root), /unknown hub app/);
});

test('index lists the skill libraries an assistant brings and refuses other addresses', (t) => {
	const assistant = (skill_libraries) =>
		JSON.stringify({
			id: 'anwalt',
			name: 'Anwalt',
			description: 'Helper',
			version: '1',
			system_prompt: 'Help',
			skill_libraries
		});
	const root = fixture(t);
	write(root, 'assistants/anwalt/assistant.json', assistant(['https://github.com/acme/skills']));
	assert.deepEqual(generateIndex(root).assistants[0].skill_libraries, [
		'https://github.com/acme/skills'
	]);
	for (const libraries of [
		'https://github.com/acme/skills',
		['https://gitlab.com/acme/skills'],
		['https://github.com/acme/skills', 'https://github.com/acme/skills']
	]) {
		const refused = fixture(t);
		write(refused, 'assistants/anwalt/assistant.json', assistant(libraries));
		assert.throws(() => generateIndex(refused), /skill/);
	}
});

const vibe = {
	format: 'vibe-app-v1',
	id: 'board',
	name: 'Board',
	version: '1.0.0',
	category: 'Legal',
	description: 'Zuständig für … Nutzen bei … Nicht für …',
	tags: ['Kanzlei'],
	vibe_app: {
		mode: 'vibe',
		entry: 'App.svelte',
		files: { 'App.svelte': '<p>Hi</p>', 'lib/helpers.js': 'export const a = 1;' },
		operations: {},
		capabilities: { knowledge_bases: false, sql_connector: false },
		brand_profile_id: '',
		knowledge_slots: [{ key: 'primary', label: 'Wissen', knowledge_base_id: null }]
	},
	migrations: [{ id: '001', description: 'Tabelle', sql: 'CREATE TABLE t (id INTEGER);' }]
};

function vibeApp(t, change = {}, vibeChange = {}) {
	const root = fixture(t);
	write(
		root,
		'apps/board/app.json',
		JSON.stringify({ ...vibe, ...change, vibe_app: { ...vibe.vibe_app, ...vibeChange } })
	);
	return root;
}

test('index lists a vibe app with its format and leaves legacy app entries unchanged', (t) => {
	const root = vibeApp(t);
	write(root, 'apps/notary/app.json', JSON.stringify(app));
	const result = generateIndex(root);
	assert.deepEqual(result.apps, [
		{
			id: 'board',
			name: 'Board',
			description: vibe.description,
			version: '1.0.0',
			category: 'Legal',
			format: 'vibe-app-v1'
		},
		{
			id: 'notary',
			name: 'Notary',
			description: 'Property purchases',
			version: '1.0.0',
			category: 'Legal'
		}
	]);
	assert.equal(Object.hasOwn(result.apps[1], 'format'), false);
});

test('index refuses vibe apps that are unknown, malformed or not portable', (t) => {
	const many = Object.fromEntries(
		Array.from({ length: 31 }, (_, index) => [`f${index}.js`, 'x'])
	);
	const slot = (extra) => ({ knowledge_slots: [{ key: 'primary', ...extra }] });
	for (const [change, vibeChange] of [
		[{ format: 'vibe-app-v2' }, {}],
		[{ format: undefined, id: 'board' }, {}],
		[{ id: 'other' }, {}],
		[{ category: '' }, {}],
		[{ name: '' }, {}],
		[{ migrations: [] }, {}],
		[{ migrations: [{ id: '001', description: 'x', sql: '' }] }, {}],
		[{ access_grants: [] }, {}],
		[{}, { entry: 'Missing.svelte' }],
		[{}, { entry: 'lib/helpers.js' }],
		[{}, { files: {} }],
		[{}, { files: { 'App.svelte': 'x', '../evil.js': 'x' } }],
		[{}, { files: { 'App.svelte': 'x', '/abs.js': 'x' } }],
		[{}, { files: { 'App.svelte': 'x', 'run.sh': 'x' } }],
		[{}, { files: { ...many, 'App.svelte': 'x' } }],
		[{}, { capabilities: { sql_connector: true } }],
		[{}, { brand_profile_id: 'brand-1' }],
		[{}, slot({ knowledge_base_id: 'kb-1' })],
		[{}, { knowledge_slots: [{ key: 'Bad Key' }] }],
		[{}, { knowledge_slots: Array.from({ length: 9 }, (_, index) => ({ key: `s${index}` })) }]
	]) {
		const root = vibeApp(t, change, vibeChange);
		write(root, 'index.json', 'previous');
		assert.throws(() => generateIndex(root), undefined, JSON.stringify([change, vibeChange]));
		assert.equal(readFileSync(join(root, 'index.json'), 'utf8'), 'previous');
	}
});

const operations = {
	list_sites: { access: 'readers', sql: 'SELECT id, name FROM sites', params: {} },
	insert_defect: {
		access: 'writers',
		sql: 'INSERT INTO defects (id, title) VALUES (:id, :title)',
		params: {
			id: { type: 'string', required: true },
			title: { type: 'string', required: true },
			note: { type: 'string', default: '' }
		}
	}
};
const form = {
	key: 'report',
	name: 'Report',
	definition: { fields: [{ key: 'what', kind: 'text', label: 'What?', required: true }] },
	hand_over: {
		operation: 'insert_defect',
		params: { id: { answer_id: true }, title: { field: 'what' } }
	}
};

test('index accepts an app that brings a form', (t) => {
	const root = vibeApp(t, { requires: ['forms'], forms: [form] }, { operations });
	assert.equal(generateIndex(root).apps[0].id, 'board');
});

test('index refuses forms an installation could not use', (t) => {
	const handOver = (params) => ({ ...form, hand_over: { operation: 'insert_defect', params } });
	const id = { answer_id: true };
	for (const [message, change] of [
		[/must list "forms"/, { forms: [form] }],
		[/1 to 10 forms/, { requires: ['forms'], forms: [] }],
		[/listed twice/, { requires: ['forms'], forms: [form, form] }],
		[/unknown field "audience"/, { requires: ['forms'], forms: [{ ...form, audience: 'website' }] }],
		[/at least one question/, { requires: ['forms'], forms: [{ ...form, definition: {} }] }],
		[/has no param/, { requires: ['forms'], forms: [handOver({ id, title: { field: 'what' }, x: id })] }],
		[/unknown question/, { requires: ['forms'], forms: [handOver({ id, title: { field: 'gone' } })] }],
		[/has no source/, { requires: ['forms'], forms: [handOver({ id })] }],
		[/exactly one source/, { requires: ['forms'], forms: [handOver({ id, title: {} })] }]
	]) {
		const root = vibeApp(t, change, { operations });
		assert.throws(() => generateIndex(root), message);
	}
});

test('a collection may list a vibe app', (t) => {
	const root = vibeApp(t);
	write(
		root,
		'assistants/notar/assistant.json',
		JSON.stringify({
			id: 'notar',
			name: 'Notar',
			description: 'Helper',
			version: '1',
			system_prompt: 'Help'
		})
	);
	write(
		root,
		'collections/kanzlei/collection.json',
		JSON.stringify({ ...collection, apps: ['board'], examples: undefined })
	);
	assert.deepEqual(generateIndex(root).collections[0].apps, ['board']);
});

const collection = {
	id: 'kanzlei',
	name: 'Kanzlei',
	version: '1.0.0',
	description: 'Zuständig für … Nutzen bei … Nicht für …',
	assistants: ['notar'],
	apps: ['notary'],
	examples: {
		face: 'Recht',
		knowledge: {
			name: 'Beispielwissen {{company}} {{face}}',
			description: 'Erfundene Unterlagen.',
			documents: ['ueber-diese-beispiele', 'playbook'],
			assistants: ['notar']
		}
	}
};

function collectionFixture(t, change = {}) {
	const root = fixture(t);
	write(root, 'apps/notary/app.json', JSON.stringify(app));
	write(
		root,
		'assistants/notar/assistant.json',
		JSON.stringify({
			id: 'notar',
			name: 'Notar',
			description: 'Helper',
			version: '1',
			system_prompt: 'Help'
		})
	);
	write(root, 'collections/kanzlei/collection.json', JSON.stringify({ ...collection, ...change }));
	write(root, 'collections/kanzlei/examples/ueber-diese-beispiele.md', '# Über\n');
	write(root, 'collections/kanzlei/examples/playbook.md', '# Playbook {{company}}\n');
	return root;
}

test('index lists a valid collection with its assistants, apps and example flag', (t) => {
	const result = generateIndex(collectionFixture(t));
	assert.deepEqual(result.collections, [
		{
			id: 'kanzlei',
			name: 'Kanzlei',
			description: collection.description,
			version: '1.0.0',
			assistants: ['notar'],
			apps: ['notary'],
			has_examples: true
		}
	]);
	const withoutExamples = generateIndex(
		collectionFixture(t, { examples: undefined, apps: [] })
	).collections[0];
	assert.equal(withoutExamples.has_examples, false);
	assert.deepEqual(withoutExamples.apps, []);
});

test('index refuses a collection with unknown ids, unknown keys, missing examples or a bad id', (t) => {
	for (const change of [
		{ assistants: ['missing'] },
		{ assistants: [] },
		{ assistants: ['notar', 'notar'] },
		{ apps: ['missing'] },
		{ apps: 'notary' },
		{ unknown: true },
		{ id: 'other' },
		{ name: '' },
		{ description: '  ' },
		{ version: undefined },
		{ examples: null },
		{ examples: { ...collection.examples, extra: 1 } },
		{ examples: { face: 'Recht' } },
		{ examples: { ...collection.examples, face: '' } },
		{
			examples: {
				...collection.examples,
				knowledge: { ...collection.examples.knowledge, documents: ['missing-file'] }
			}
		},
		{
			examples: {
				...collection.examples,
				knowledge: { ...collection.examples.knowledge, documents: ['Bad Name'] }
			}
		},
		{
			examples: {
				...collection.examples,
				knowledge: { ...collection.examples.knowledge, documents: [] }
			}
		},
		{
			examples: {
				...collection.examples,
				knowledge: { ...collection.examples.knowledge, assistants: ['other-assistant'] }
			}
		},
		{
			examples: {
				...collection.examples,
				knowledge: { ...collection.examples.knowledge, extra: [] }
			}
		}
	]) {
		const root = collectionFixture(t, change);
		write(root, 'index.json', 'previous');
		assert.throws(() => generateIndex(root), undefined, JSON.stringify(change));
		assert.equal(readFileSync(join(root, 'index.json'), 'utf8'), 'previous');
	}
	const emptyDocument = collectionFixture(t);
	write(emptyDocument, 'collections/kanzlei/examples/playbook.md', ' \n');
	assert.throws(() => generateIndex(emptyDocument), /missing or empty/);
	const badDirectory = collectionFixture(t);
	write(badDirectory, 'collections/Bad_Id/collection.json', JSON.stringify(collection));
	assert.throws(() => generateIndex(badDirectory), /kebab-case/);
});

test('index enforces the server limits and the placeholder company name for example content', (t) => {
	const knowledge = (change) => ({
		examples: {
			...collection.examples,
			knowledge: { ...collection.examples.knowledge, ...change }
		}
	});
	const many = Array.from({ length: 13 }, (_, index) => `dokument-${index}`);
	const tooMany = collectionFixture(t, knowledge({ documents: many }));
	for (const name of many) write(tooMany, `collections/kanzlei/examples/${name}.md`, '# Text\n');
	assert.throws(() => generateIndex(tooMany), /at most 12/);
	const atLimit = collectionFixture(t, knowledge({ documents: many.slice(0, 12) }));
	for (const name of many) write(atLimit, `collections/kanzlei/examples/${name}.md`, '# Text\n');
	assert.equal(generateIndex(atLimit).collections[0].has_examples, true);
	const large = collectionFixture(t);
	write(large, 'collections/kanzlei/examples/playbook.md', 'a'.repeat(1024 * 1024 + 1));
	assert.throws(() => generateIndex(large), /larger than 1 MiB/);
	const exact = collectionFixture(t);
	write(exact, 'collections/kanzlei/examples/playbook.md', 'a'.repeat(1024 * 1024));
	assert.equal(generateIndex(exact).collections.length, 1);
	for (const change of [
		{ examples: { ...collection.examples, face: 'imaginary-part' } },
		knowledge({ name: 'Wissen Imaginary-Part' }),
		knowledge({ description: 'Unterlagen der imaginary-part.' })
	]) {
		assert.throws(() => generateIndex(collectionFixture(t, change)), /imaginary-part/);
	}
	const named = collectionFixture(t);
	write(named, 'collections/kanzlei/examples/playbook.md', '# Playbook der IMAGINARY-PART\n');
	assert.throws(() => generateIndex(named), /imaginary-part/);
});

test('the committed index equals what the generator writes for the committed catalog', (t) => {
	const source = fileURLToPath(new URL('../', import.meta.url));
	const root = fixture(t);
	cpSync(source, root, {
		recursive: true,
		filter: (path) => !/[\\/](\.git|node_modules)([\\/]|$)/.test(path)
	});
	generateIndex(root);
	const bytes = (path) => readFileSync(path, 'utf8').replaceAll('\r', '');
	assert.equal(bytes(join(root, 'index.json')), bytes(join(source, 'index.json')));
	const index = JSON.parse(readFileSync(join(source, 'index.json'), 'utf8'));
	assert.deepEqual(
		index.collections.map((entry) => entry.id),
		[
			'handwerk',
			'it-service',
			'kanzlei',
			'kommune',
			'marketing',
			'praxis',
			'produktion',
			'steuerkanzlei',
			'versicherung',
			'vertrieb',
			'wissensassistent',
			'wissensassistent-anbieter'
		]
	);
});

test('add_app turns an exported app into a portable catalog entry', (t) => {
	const root = fixture(t);
	const exported = {
		...app,
		id: 'notariat_grundstückskauf',
		version: undefined,
		exported_at: 1791360000,
		source_project_id: 'p-1',
		source_project_name: 'Mine',
		access_grants: [{ principal_id: '*' }]
	};
	const written = addApp(root, exported);
	assert.equal(written.id, 'notariat-grundstuckskauf');
	assert.equal(written.version, '1.0.0');
	const stored = JSON.parse(readFileSync(join(root, 'apps', written.id, 'app.json'), 'utf8'));
	for (const key of ['exported_at', 'source_project_id', 'source_project_name', 'access_grants'])
		assert.equal(Object.hasOwn(stored, key), false, key);
	const index = JSON.parse(readFileSync(join(root, 'index.json'), 'utf8'));
	assert.deepEqual(
		index.apps.map((entry) => entry.id),
		['notariat-grundstuckskauf']
	);
	assert.equal(appId('  Ünïcode App!! '), 'unicode-app');
	assert.throws(() => addApp(root, [], {}));
	assert.throws(() => addApp(root, { ...app, id: '---' }, {}));
});
