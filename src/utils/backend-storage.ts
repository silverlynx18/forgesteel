import localforage from 'localforage';
import { Hero } from '../models/hero.ts';
import { Options } from '../models/options.ts';
import { Playbook } from '../models/playbook.ts';
import { Sourcebook } from '../models/sourcebook.ts';

export interface NativeAppState {
	heroes: Hero[];
	homebrewSourcebooks: Sourcebook[];
	hiddenSourcebookIDs: string[];
	playbook: Playbook | null;
	session: Playbook | null;
	options: Options | null;
}

export class BackendStorage {
	static loadState = async (): Promise<NativeAppState> => {
		try {
			const res = await fetch('/api/forgesteel/state', { credentials: 'same-origin' });
			if (res.ok) {
				const data = await res.json();
				const heroes = Array.isArray(data.heroes) ? (data.heroes as Hero[]) : [];
				const homebrewSourcebooks = Array.isArray(data.homebrewSourcebooks) ? (data.homebrewSourcebooks as Sourcebook[]) : [];
				const hiddenSourcebookIDs = Array.isArray(data.hiddenSourcebookIDs) ? (data.hiddenSourcebookIDs as string[]) : [];
				const playbook = (data.playbook as Playbook | null) || null;
				const session = (data.session as Playbook | null) || null;
				const options = (data.options as Options | null) || null;

				// Mirror to localforage as offline cache
				localforage.setItem('forgesteel-heroes', heroes).catch(() => {});
				return { heroes, homebrewSourcebooks, hiddenSourcebookIDs, playbook, session, options };
			}
		} catch (e) {
			console.warn('[forgesteel-storage] backend unavailable, falling back to localforage', e);
		}

		const [ heroes, homebrewSourcebooks, hiddenSourcebookIDs, playbook, session, options ] = await Promise.all([
			localforage.getItem<Hero[]>('forgesteel-heroes'),
			localforage.getItem<Sourcebook[]>('forgesteel-homebrew-settings'),
			localforage.getItem<string[]>('forgesteel-hidden-setting-ids'),
			localforage.getItem<Playbook>('forgesteel-playbook'),
			localforage.getItem<Playbook>('forgesteel-session'),
			localforage.getItem<Options>('forgesteel-options')
		]);
		return {
			heroes: heroes || [],
			homebrewSourcebooks: homebrewSourcebooks || [],
			hiddenSourcebookIDs: hiddenSourcebookIDs || [],
			playbook: playbook || null,
			session: session || null,
			options: options || null
		};
	};

	static saveHero = async (hero: Hero): Promise<void> => {
		const res = await fetch(`/api/forgesteel/hero/${encodeURIComponent(hero.id)}`, {
			method: 'PUT',
			credentials: 'same-origin',
			headers: { 'Content-Type': 'application/json' },
			body: JSON.stringify(hero)
		});
		if (!res.ok) {
			throw new Error(`Failed to save hero (${res.status})`);
		}
	};

	static deleteHero = async (heroId: string): Promise<void> => {
		const res = await fetch(`/api/forgesteel/hero/${encodeURIComponent(heroId)}`, {
			method: 'DELETE',
			credentials: 'same-origin'
		});
		if (!res.ok && res.status !== 404) {
			throw new Error(`Failed to delete hero (${res.status})`);
		}
	};

	static saveStateKey = async (key: string, value: unknown): Promise<void> => {
		const res = await fetch(`/api/forgesteel/state/${encodeURIComponent(key)}`, {
			method: 'PUT',
			credentials: 'same-origin',
			headers: { 'Content-Type': 'application/json' },
			body: JSON.stringify({ value })
		});
		if (!res.ok) {
			throw new Error(`Failed to save ${key} (${res.status})`);
		}
	};
}
