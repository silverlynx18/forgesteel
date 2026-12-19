import { BackendStorage } from './utils/backend-storage.ts';
import { FactoryLogic } from './logic/factory-logic.ts';
import { Format } from './utils/format.ts';
import { HashRouter } from 'react-router';
import { HeroUpdateLogic } from './logic/update/hero-update-logic.ts';
import { Main } from './components/main/main.tsx';
import { OptionsUpdateLogic } from './logic/update/options-update-logic.ts';
import { PlaybookUpdateLogic } from './logic/update/playbook-update-logic.ts';
import { SourcebookData } from './data/sourcebook-data.ts';
import { SourcebookUpdateLogic } from './logic/update/sourcebook-update-logic.ts';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import './index.scss';

BackendStorage.loadState().then(state => {
	// #region Homebrew sourcebooks
	const sourcebooks = state.homebrewSourcebooks || [];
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
	const heroes = state.heroes || [];
	heroes.forEach(hero => {
		try {
			HeroUpdateLogic.updateHero(hero, [ SourcebookData.core, SourcebookData.orden, ...sourcebooks ]);
		} catch (e) {
			console.warn('[forgesteel] HeroUpdateLogic warning for', hero.name, e);
		}
	});
	heroes.sort((a, b) => a.name.localeCompare(b.name));
	// #endregion

	// #region Hidden sourcebook IDs
	const hiddenSourcebookIDs = state.hiddenSourcebookIDs || [];
	// #endregion

	// #region Playbook
	const playbook = state.playbook || FactoryLogic.createPlaybook();
	PlaybookUpdateLogic.updatePlaybook(playbook);
	// #endregion

	// #region Session
	const session = state.session || FactoryLogic.createPlaybook();
	PlaybookUpdateLogic.updatePlaybook(session);
	// #endregion

	// #region Options
	const options = { ...FactoryLogic.createOptions(), ...(state.options || {}) };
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
