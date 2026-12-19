import { SystemId } from '../models/hub-systems.ts';

export interface HubAuthUser {
	discord_id: string;
	username: string;
	display_name: string;
	avatar_url?: string | null;
}

export interface HubAuthMe {
	authenticated: boolean;
	discord_oauth_configured: boolean;
	public_discord_only: boolean;
	user: HubAuthUser | null;
}

export interface HubCampaign {
	id: string;
	name: string;
	system_id: SystemId;
	description: string;
	invite_code?: string;
	state_json?: Record<string, unknown>;
}

export interface HubCharacter {
	id: string;
	campaign_id: string;
	system_id: SystemId;
	name: string;
	player_name?: string;
	summary_json: Record<string, unknown>;
	sheet_json: Record<string, unknown>;
}

export interface CompendiumEntry {
	id: string;
	system_id: string;
	category: string;
	name: string;
	summary?: string;
	body_text?: string;
}

export interface HubClock {
	id: string;
	title: string;
	segments_total: number;
	segments_filled: number;
	kind?: string;
	status?: string;
	gm_only?: boolean;
	notes?: string;
}

export interface HubLedgerEntry {
	id: string;
	title: string;
	kind?: string;
	quantity: number;
	weight_coins?: number;
	holder?: string;
	notes?: string;
	gm_only?: boolean;
}

export interface HubCombatant {
	id: string;
	name: string;
	kind?: string;
	initiative: number;
	hp_current: number;
	hp_max: number;
	ac_or_defense?: string;
	gm_hidden?: boolean;
}

export interface HubRoll {
	id: string;
	username?: string;
	label?: string;
	expression?: string;
	result_json?: Record<string, unknown>;
	gm_only?: boolean;
	created_at?: string;
}

export interface HubMemberEmail {
	discord_id: string;
	display_name: string;
	role: string;
	email: string;
}

export interface HubTargetedRecipient {
	discord_id: string;
	display_name: string;
	email: string;
	dm_sent: boolean;
}

export interface HubPollSlot {
	slot: string;
	available_count: number;
	available_users: string[];
	vote_count: number;
	voters: string[];
}

export interface HubSchedulePoll {
	id: string;
	title: string;
	status: string;
	timezone_name: string;
	duration_minutes: number;
	min_players: number;
	confirmed_slot?: string | null;
	slots: HubPollSlot[];
	google_calendar_url?: string;
	invite_ics_url?: string;
	targeted_recipients?: HubTargetedRecipient[];
	excluded_non_voters_count?: number;
	excluded_non_members_count?: number;
}

export interface HubLore {
	id: string;
	title: string;
	markdown_body: string;
	gm_only?: boolean;
	category?: string;
}

function normalizePoll(raw: Record<string, unknown>): HubSchedulePoll {
	const inner = (raw.poll && typeof raw.poll === 'object' ? raw.poll : raw) as Record<string, unknown>;
	const rawSlots = Array.isArray(raw.heatmap)
		? (raw.heatmap as Array<Record<string, unknown>>)
		: Array.isArray(raw.slots)
			? (raw.slots as Array<Record<string, unknown>>)
			: [];
	const slots: HubPollSlot[] = rawSlots.map(s => ({
		slot: String(s.slot || ''),
		available_count: Number(s.count ?? s.available_count ?? 0),
		available_users: Array.isArray(s.players) ? (s.players as string[]) : Array.isArray(s.available_users) ? (s.available_users as string[]) : [],
		vote_count: Number(s.votes ?? s.vote_count ?? 0),
		voters: Array.isArray(s.voters) ? (s.voters as string[]) : []
	}));
	return {
		id: String(inner.id || ''),
		title: String(inner.title || 'Session Poll'),
		status: String(inner.status || 'collecting'),
		timezone_name: String(inner.timezone_name || 'America/New_York'),
		duration_minutes: Number(inner.duration_minutes ?? 180),
		min_players: Number(inner.min_players ?? 3),
		confirmed_slot: (inner.confirmed_slot as string | null | undefined) ?? null,
		slots,
		google_calendar_url: (raw.google_calendar_url || inner.google_calendar_url) as string | undefined,
		invite_ics_url: raw.invite_ics_url as string | undefined,
		targeted_recipients: raw.targeted_recipients as HubTargetedRecipient[] | undefined,
		excluded_non_voters_count: raw.excluded_non_voters_count as number | undefined,
		excluded_non_members_count: raw.excluded_non_members_count as number | undefined
	};
}

let lanBootstrapInFlight: Promise<boolean> | null = null;

async function tryLanAutoSession(): Promise<boolean> {
	if (lanBootstrapInFlight) return lanBootstrapInFlight;
	lanBootstrapInFlight = (async () => {
		try {
			const meRes = await fetch('/api/auth/me', { credentials: 'same-origin' });
			if (!meRes.ok) return false;
			const me = (await meRes.json()) as HubAuthMe;
			if (me.authenticated) return true;
			if (me.public_discord_only) return false;
			const devRes = await fetch('/api/auth/dev-login', {
				method: 'POST',
				credentials: 'same-origin',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({
					discord_id: 'owen-gm',
					username: 'owen',
					display_name: 'Owen'
				})
			});
			return devRes.ok;
		} catch {
			return false;
		} finally {
			lanBootstrapInFlight = null;
		}
	})();
	return lanBootstrapInFlight;
}

async function apiJson<T>(url: string, init?: RequestInit, retried = false): Promise<T> {
	const res = await fetch(url, {
		credentials: 'same-origin',
		headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
		...init
	});
	if (res.status === 401 && !retried && !url.startsWith('/api/auth/')) {
		const ok = await tryLanAutoSession();
		if (ok) {
			return apiJson<T>(url, init, true);
		}
	}
	if (!res.ok) {
		const detail = await res.text().catch(() => res.statusText);
		throw new Error(`HTTP ${res.status}: ${detail}`);
	}
	if (res.status === 204) {
		return undefined as unknown as T;
	}
	return res.json() as Promise<T>;
}


export interface BuilderTalentNode {
	key: string;
	name: string;
	cost: number;
	description: string;
	activation?: string;
	ranked?: boolean;
	directions?: Record<string, boolean>;
}

export interface BuilderOption {
	key: string;
	name: string;
	description?: string;
	sourcebook?: string;
	// SW FFG species / career / spec fields
	characteristics?: Record<string, number>;
	wound_threshold?: number;
	strain_threshold?: number;
	starting_xp?: number;
	special_abilities?: string[];
	career_skills?: string[];
	specializations?: string[];
	talent_tree?: BuilderTalentNode[][];
	kind?: string;
	// D&D 5e / Shadowdark / Dolmenwood / SW D6 / Avatar fields
	speed?: number;
	size?: string;
	ability_bonuses?: Record<string, number>;
	traits?: string[];
	hit_die?: number;
	saving_throws?: string[];
	proficiencies?: string[];
	parent_class?: string;
	principles?: string[];
	demeanors?: string[];
	starting_stats?: Record<string, number>;
	starting_gear?: string[];
	moves?: { name: string; description: string }[];
	dice_pool?: Record<string, string>;
}

export interface BuilderSkill {
	key: string;
	name: string;
	characteristic: string;
	category?: string;
	description?: string;
}

export interface BuilderItem {
	id: string;
	name: string;
	category: string;
	summary?: string;
	sourcebook?: string;
	stats?: Record<string, unknown>;
}

export interface BuilderCatalog {
	system_id: string;
	step_labels: {
		primary: string;
		secondary: string;
		tertiary: string;
		quaternary: string;
	};
	primaries: BuilderOption[];
	secondaries: BuilderOption[];
	tertiaries: BuilderOption[];
	quaternaries: BuilderOption[];
	skills: BuilderSkill[];
	item_categories: { id: string; label: string }[];
}

export class HubApi {
	static getAuthMe = () => apiJson<HubAuthMe>('/api/auth/me');

	static devLogin = (discord_id: string, username: string, display_name: string) =>
		apiJson<HubAuthUser>('/api/auth/dev-login', {
			method: 'POST',
			body: JSON.stringify({ discord_id, username, display_name })
		});

	static logout = () => apiJson<Record<string, unknown>>('/api/auth/logout', { method: 'POST', body: '{}' });

	static ensureLanSession = async (): Promise<HubAuthMe> => {
		let me = await HubApi.getAuthMe();
		if (!me.authenticated && !me.public_discord_only) {
			const ok = await tryLanAutoSession();
			if (ok) {
				me = await HubApi.getAuthMe();
			}
		}
		return me;
	};

	static listCampaigns = (systemId?: string) =>
		apiJson<HubCampaign[]>(systemId ? `/api/campaigns?system_id=${encodeURIComponent(systemId)}` : '/api/campaigns');

	static createCampaign = (payload: { name: string; system_id: SystemId; description: string }) =>
		apiJson<HubCampaign>('/api/campaigns', { method: 'POST', body: JSON.stringify(payload) });

	static getCampaign = (campaignId: string) =>
		apiJson<HubCampaign>(`/api/campaigns/${encodeURIComponent(campaignId)}`);

	static listCharacters = (campaignId: string) =>
		apiJson<HubCharacter[]>(`/api/campaigns/${encodeURIComponent(campaignId)}/characters`);

	static createCharacter = (campaignId: string, payload: { name: string; player_name?: string; summary_json: Record<string, unknown>; sheet_json: Record<string, unknown> }) =>
		apiJson<HubCharacter>(`/api/campaigns/${encodeURIComponent(campaignId)}/characters`, { method: 'POST', body: JSON.stringify(payload) });

	static updateCharacter = (campaignId: string, charId: string, payload: { name?: string; player_name?: string; summary_json?: Record<string, unknown>; sheet_json?: Record<string, unknown> }) =>
		apiJson<HubCharacter>(`/api/campaigns/${encodeURIComponent(campaignId)}/characters/${encodeURIComponent(charId)}`, { method: 'PUT', body: JSON.stringify(payload) });

	static deleteCharacter = (campaignId: string, charId: string) =>
		apiJson<void>(`/api/campaigns/${encodeURIComponent(campaignId)}/characters/${encodeURIComponent(charId)}`, { method: 'DELETE' });

	static searchCompendium = (q: string, systemId?: string, limit = 30) => {
		const params = new URLSearchParams({ q, limit: String(limit) });
		if (systemId) params.set('system_id', systemId);
		return apiJson<{ results?: CompendiumEntry[]; entries?: CompendiumEntry[] }>(`/api/compendium/search?${params.toString()}`);
	};

	static getCompendiumStats = () =>
		apiJson<{ totals: Record<string, number>; grand_total: number }>('/api/compendium/stats');

	static listRolls = (campaignId: string) =>
		apiJson<HubRoll[]>(`/api/campaigns/${encodeURIComponent(campaignId)}/rolls`);

	static submitRoll = (campaignId: string, payload: { label?: string; expression: string; gm_only?: boolean; character_id?: string; params?: Record<string, unknown> }) =>
		apiJson<HubRoll>(`/api/campaigns/${encodeURIComponent(campaignId)}/roll`, { method: 'POST', body: JSON.stringify(payload) });

	static flipDestiny = (campaignId: string, direction: 'light_to_dark' | 'dark_to_light' | 'add_light' | 'add_dark' | 'reset') =>
		apiJson<{ campaign_id: string; destiny_pool: { light: number; dark: number } }>(
			`/api/campaigns/${encodeURIComponent(campaignId)}/sw-ffg/destiny/flip`,
			{ method: 'POST', body: JSON.stringify({ direction }) }
		);

	static updateTorch = (campaignId: string, action: 'light' | 'extinguish' | 'reset', holder = 'Party') =>
		apiJson<{ campaign_id: string; torch: Record<string, unknown> }>(
			`/api/campaigns/${encodeURIComponent(campaignId)}/shadowdark/torch`,
			{ method: 'POST', body: JSON.stringify({ action, holder }) }
		);

	static listClocks = (campaignId: string) =>
		apiJson<HubClock[]>(`/api/campaigns/${encodeURIComponent(campaignId)}/clocks`);

	static createClock = (campaignId: string, payload: { title: string; segments_total: number; kind?: string; gm_only?: boolean }) =>
		apiJson<HubClock>(`/api/campaigns/${encodeURIComponent(campaignId)}/clocks`, { method: 'POST', body: JSON.stringify(payload) });

	static updateClock = (campaignId: string, clockId: string, payload: { segments_filled?: number; title?: string; status?: string }) =>
		apiJson<HubClock>(`/api/campaigns/${encodeURIComponent(campaignId)}/clocks/${encodeURIComponent(clockId)}`, { method: 'PATCH', body: JSON.stringify(payload) });

	static listLedger = (campaignId: string) =>
		apiJson<HubLedgerEntry[] | { entries?: HubLedgerEntry[]; items?: HubLedgerEntry[] }>(`/api/campaigns/${encodeURIComponent(campaignId)}/ledger`);

	static addLedger = (campaignId: string, payload: { title: string; quantity: number; weight_coins?: number; holder?: string; kind?: string; notes?: string }) =>
		apiJson<HubLedgerEntry>(`/api/campaigns/${encodeURIComponent(campaignId)}/ledger`, { method: 'POST', body: JSON.stringify(payload) });

	static listEncounters = (campaignId: string) =>
		apiJson<Array<{ id: string; name: string; combatants?: HubCombatant[] }>>(`/api/campaigns/${encodeURIComponent(campaignId)}/encounters`);

	static createEncounter = (campaignId: string, name: string) =>
		apiJson<{ id: string; name: string }>(`/api/campaigns/${encodeURIComponent(campaignId)}/encounters`, { method: 'POST', body: JSON.stringify({ name }) });

	static addCombatant = (campaignId: string, encounterId: string, payload: { name: string; initiative: number; hp_max: number; hp_current: number; gm_hidden?: boolean }) =>
		apiJson<HubCombatant>(`/api/campaigns/${encodeURIComponent(campaignId)}/encounters/${encodeURIComponent(encounterId)}/combatants`, { method: 'POST', body: JSON.stringify(payload) });

	static listLore = (campaignId: string) =>
		apiJson<HubLore[]>(`/api/campaigns/${encodeURIComponent(campaignId)}/lore`);

	static addLore = (campaignId: string, payload: { title: string; markdown_body: string; gm_only?: boolean; category?: string }) =>
		apiJson<HubLore>(`/api/campaigns/${encodeURIComponent(campaignId)}/lore`, { method: 'POST', body: JSON.stringify(payload) });

	static syncObsidian = (campaignId: string) =>
		apiJson<Record<string, unknown>>(`/api/campaigns/${encodeURIComponent(campaignId)}/lore/sync-obsidian`, { method: 'POST', body: JSON.stringify({}) });

	static listPolls = async (campaignId: string): Promise<HubSchedulePoll[]> => {
		const raw = await apiJson<Array<Record<string, unknown>>>(`/api/campaigns/${encodeURIComponent(campaignId)}/polls`);
		return Array.isArray(raw) ? raw.map(normalizePoll) : [];
	};

	static createPoll = async (campaignId: string, payload: { title: string; slots_json: string[]; duration_minutes: number; min_players: number; timezone_name?: string; discord_channel_id?: string; notes?: string }): Promise<HubSchedulePoll> => {
		const raw = await apiJson<Record<string, unknown>>(`/api/campaigns/${encodeURIComponent(campaignId)}/polls`, { method: 'POST', body: JSON.stringify(payload) });
		return normalizePoll(raw);
	};

	static castVote = async (campaignId: string, pollId: string, slot: string): Promise<HubSchedulePoll> => {
		const raw = await apiJson<Record<string, unknown>>(`/api/campaigns/${encodeURIComponent(campaignId)}/polls/${encodeURIComponent(pollId)}/vote`, { method: 'POST', body: JSON.stringify({ slot }) });
		return normalizePoll(raw);
	};

	static postDiscordVote = (campaignId: string, pollId: string, channelId?: string) =>
		apiJson<Record<string, unknown>>(`/api/campaigns/${encodeURIComponent(campaignId)}/polls/${encodeURIComponent(pollId)}/post-discord-vote`, { method: 'POST', body: JSON.stringify(channelId ? { channel_id: channelId } : {}) });

	static confirmPoll = async (campaignId: string, pollId: string, slot: string): Promise<HubSchedulePoll> => {
		const raw = await apiJson<Record<string, unknown>>(`/api/campaigns/${encodeURIComponent(campaignId)}/polls/${encodeURIComponent(pollId)}/confirm`, { method: 'POST', body: JSON.stringify({ slot }) });
		return normalizePoll(raw);
	};

	static getMemberEmails = (campaignId: string) =>
		apiJson<HubMemberEmail[]>(`/api/campaigns/${encodeURIComponent(campaignId)}/member-emails`);

	static setMemberEmail = (campaignId: string, discordId: string, email: string) =>
		apiJson<HubMemberEmail>(`/api/campaigns/${encodeURIComponent(campaignId)}/members/${encodeURIComponent(discordId)}/calendar-email`, { method: 'PUT', body: JSON.stringify({ email }) });

	static uploadSheet = async (systemId: string, file: File, retried = false): Promise<Record<string, unknown>> => {
		const form = new FormData();
		form.append('file', file);
		const res = await fetch(`/api/systems/${encodeURIComponent(systemId)}/upload-sheet`, {
			method: 'POST',
			credentials: 'same-origin',
			body: form
		});
		if (res.status === 401 && !retried) {
			const ok = await tryLanAutoSession();
			if (ok) return HubApi.uploadSheet(systemId, file, true);
		}
		if (!res.ok) {
			const detail = await res.text().catch(() => res.statusText);
			throw new Error(`Upload failed (${res.status}): ${detail}`);
		}
		return res.json();
	};

	static getBuilderCatalog = (systemId: string) =>
		apiJson<BuilderCatalog>(`/api/builder/${encodeURIComponent(systemId)}/catalog`);

	static searchBuilderItems = (systemId: string, kind: string, q = '', limit = 40) => {
		const params = new URLSearchParams();
		if (kind) params.set('kind', kind);
		if (q) params.set('q', q);
		params.set('limit', String(limit));
		return apiJson<{ items: BuilderItem[]; total: number }>(
			`/api/builder/${encodeURIComponent(systemId)}/items?${params.toString()}`
		);
	};
}
