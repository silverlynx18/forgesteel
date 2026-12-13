import { FactoryLogic } from './logic/factory-logic.ts';
import { Format } from './utils/format.ts';
import { HashRouter } from 'react-router';
import { Hero } from './models/hero.ts';
import { HeroUpdateLogic } from './logic/update/hero-update-logic.ts';
import { Main } from './components/main/main.tsx';
import { Options } from './models/options.ts';
import { OptionsUpdateLogic } from './logic/update/options-update-logic.ts';
import { Playbook } from './models/playbook.ts';
import { PlaybookUpdateLogic } from './logic/update/playbook-update-logic.ts';
import { Sourcebook } from './models/sourcebook.ts';
import { SourcebookData } from './data/sourcebook-data.ts';
import { SourcebookUpdateLogic } from './logic/update/sourcebook-update-logic.ts';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import localforage from 'localforage';

import './index.scss';

// --- Forge Steel Bridge: ?hero_id hydration before boot ---
// If URL has ?hero_id=<charId>, fetch the hydrated Hero JSON from the FastAPI bridge
// and inject it into localforage so the SPA opens on that character instead of empty.
async function hydrateFromBridgeIfNeeded(): Promise<Hero | null> {
	try {
		const params = new URLSearchParams(window.location.search);
		const heroId = params.get('hero_id');
		if (!heroId) return null;
		// Fetch from same origin (works on :8093 and games.ryuns.net via Tunnel)
		const res = await fetch(`/api/forgesteel/hero/${encodeURIComponent(heroId)}`);
		if (!res.ok) {
			console.warn(`[forgesteel-bridge] hydrating hero_id=${heroId} failed: HTTP ${res.status}`);
			return null;
		}
		const data = await res.json();
		const hero: Hero = data.hero;
		if (!hero || !hero.id) {
			console.warn('[forgesteel-bridge] invalid hero payload', data);
			return null;
		}
		// Update existing heroes list: replace or append
		const existing = (await localforage.getItem<Hero[]>('forgesteel-heroes')) || [];
		const filtered = existing.filter(h => h.id !== hero.id);
		filtered.push(hero as Hero);
		// Sort and persist for next load
		filtered.sort((a, b) => a.name.localeCompare(b.name));
		await localforage.setItem<Hero[]>('forgesteel-heroes', filtered);
		console.info(`[forgesteel-bridge] hydrated hero ${hero.name} (${hero.id}) into localforage`);
		// Also expose global for save-back helper
		(window as unknown as Record<string, unknown>).__FORGESTEEL_BRIDGE_HERO_ID = heroId;
		return hero as Hero;
	} catch (e) {
		console.warn('[forgesteel-bridge] hydration error', e);
		return null;
	}
}

const promises: Promise<unknown>[] = [
	localforage.getItem<Hero[]>('forgesteel-heroes'),
	localforage.getItem<Sourcebook[]>('forgesteel-homebrew-settings'),
	localforage.getItem<string[]>('forgesteel-hidden-setting-ids'),
	localforage.getItem<Playbook>('forgesteel-playbook'),
	localforage.getItem<Playbook>('forgesteel-session'),
	localforage.getItem<Options[]>('forgesteel-options')
];

Promise.all(promises).then(async results => {
	// #region Homebrew sourcebooks

	let sourcebooks = results[1] as Sourcebook[] | null;
	if (!sourcebooks) {
		sourcebooks = [];
	}
	sourcebooks.forEach(sourcebook => {
		SourcebookUpdateLogic.updateSourcebook(sourcebook);
	});

	[ SourcebookData.core, SourcebookData.orden, ...sourcebooks ].forEach(sourcebook => {
		sourcebook.items.forEach(item => {
			if (item.crafting) {
				item.crafting.id = `${item.id}-crafting`;
				item.crafting.name = `Craft ${item.name}`;
				item.crafting.description = `Craft ${Format.startsWithVowel(item.name) ? 'an' : 'a'} ${item.name}`;
			}
		});
		sourcebook.imbuements.forEach(imbuement => {
			if (imbuement.crafting) {
				imbuement.crafting.id = `${imbuement.id}-crafting`;
				imbuement.crafting.name = `Imbue ${imbuement.name}`;
				imbuement.crafting.description = `Imbue an item with ${imbuement.name}`;
			}
		});
	});

	// #endregion

	// #region Heroes
	let heroes = results[0] as Hero[] | null;
	if (!heroes) {
		heroes = [];
	}
	heroes.forEach(hero => {
		HeroUpdateLogic.updateHero(hero, [ SourcebookData.core, SourcebookData.orden, ...sourcebooks ]);
	});

	// Bridge hydration: if ?hero_id present, fetch and merge now (before render)
	const bridgedHero = await hydrateFromBridgeIfNeeded();
	if (bridgedHero) {
		// Insert/replace bridged hero into in-memory list so SPA immediately sees it
		const idx = heroes.findIndex(h => h.id === bridgedHero.id);
		if (idx >= 0) heroes[idx] = bridgedHero;
		else heroes.push(bridgedHero);
		heroes.sort((a, b) => a.name.localeCompare(b.name));
		// If this is a direct hero link, auto-redirect HashRouter to hero view after mount
		// Use replaceState to set hash before React Router reads it
		const targetHash = `#/hero/view/${bridgedHero.id}`;
		if (!window.location.hash || window.location.hash === '#/' || window.location.hash === '#') {
			window.location.hash = targetHash;
		}
	}
	// #endregion

	// #region Hidden sourcebook IDs
	let hiddenSourcebookIDs = results[2] as string[] | null;
	if (!hiddenSourcebookIDs) {
		hiddenSourcebookIDs = [];
	}
	// #endregion
	// #region Playbook
	let playbook = results[3] as Playbook | null;
	if (!playbook) {
		playbook = FactoryLogic.createPlaybook();
	}
	PlaybookUpdateLogic.updatePlaybook(playbook);
	// #endregion
	// #region Session
	let session = results[4] as Playbook | null;
	if (!session) {
		session = FactoryLogic.createPlaybook();
	}
	PlaybookUpdateLogic.updatePlaybook(session);
	// #endregion
	// #region Options
	let options = results[5] as Options | null;
	if (!options) {
		options = FactoryLogic.createOptions();
	}
	OptionsUpdateLogic.updateOptions(options);
	// #endregion
	createRoot(document.getElementById('root')!).render(
		<StrictMode>
			<HashRouter>
				<Main
					heroes={heroes}
					homebrewSourcebooks={sourcebooks}
					hiddenSourcebookIDs={hiddenSourcebookIDs}
					playbook={playbook}
					session={session}
					options={options}
				/>
			</HashRouter>
		</StrictMode>
	);
});
