import { SystemId } from '../models/hub-systems.ts';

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
	name: string;
	segments: number;
	filled: number;
	kind?: string;
	gm_only?: boolean;
}

export interface HubLedgerEntry {
	id: string;
	item_name: string;
	quantity: number;
	coins_gp?: number;
	weight_coins?: number;
	owner_name?: string;
	notes?: string;
}

export interface HubCombatant {
	id: string;
	name: string;
	initiative: number;
	hp_current: number;
	hp_max: number;
	conditions?: string;
	gm_hidden?: boolean;
}

export interface HubRoll {
	id: string;
	roller_name?: string;
	expression?: string;
	result_json?: Record<string, unknown>;
	gm_secret?: boolean;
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

export interface HubSchedulePoll {
	id: string;
	title: string;
	status: string;
	timezone_name: string;
	duration_minutes: number;
	min_players: number;
	confirmed_slot?: string | null;
	slots: Array<{
		slot: string;
		available_count?: number;
		available_users?: string[];
		vote_count?: number;
		voters?: string[];
	}>;
	google_calendar_url?: string;
	invite_ics_url?: string;
	targeted_recipients?: HubTargetedRecipient[];
	excluded_non_voters_count?: number;
	excluded_non_members_count?: number;
}

export interface HubLore {
	id: string;
	title: string;
	content: string;
	gm_only?: boolean;
	category?: string;
}

async function apiJson<T>(url: string, init?: RequestInit): Promise<T> {
	const res = await fetch(url, {
		credentials: 'same-origin',
		headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
		...init
	});
	if (!res.ok) {
		const detail = await res.text().catch(() => res.statusText);
		throw new Error(`HTTP ${res.status}: ${detail}`);
	}
	if (res.status === 204) {
		return undefined as unknown as T;
	}
	return res.json() as Promise<T>;
}

export class HubApi {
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

	static submitRoll = (campaignId: string, payload: Record<string, unknown>) =>
		apiJson<HubRoll>(`/api/campaigns/${encodeURIComponent(campaignId)}/roll`, { method: 'POST', body: JSON.stringify(payload) });

	static flipDestiny = (campaignId: string, side: 'light' | 'dark') =>
		apiJson<Record<string, unknown>>(`/api/campaigns/${encodeURIComponent(campaignId)}/sw-ffg/destiny/flip`, { method: 'POST', body: JSON.stringify({ side }) });

	static updateTorch = (campaignId: string, action: 'light' | 'extinguish' | 'status', holder = 'Party') =>
		apiJson<Record<string, unknown>>(`/api/campaigns/${encodeURIComponent(campaignId)}/shadowdark/torch`, { method: 'POST', body: JSON.stringify({ action, holder }) });

	static listClocks = (campaignId: string) =>
		apiJson<HubClock[]>(`/api/campaigns/${encodeURIComponent(campaignId)}/clocks`);

	static createClock = (campaignId: string, payload: { name: string; segments: number; kind?: string; gm_only?: boolean }) =>
		apiJson<HubClock>(`/api/campaigns/${encodeURIComponent(campaignId)}/clocks`, { method: 'POST', body: JSON.stringify(payload) });

	static tickClock = (campaignId: string, clockId: string, delta: number) =>
		apiJson<HubClock>(`/api/campaigns/${encodeURIComponent(campaignId)}/clocks/${encodeURIComponent(clockId)}`, { method: 'PUT', body: JSON.stringify({ delta }) });

	static listLedger = (campaignId: string) =>
		apiJson<HubLedgerEntry[] | { entries?: HubLedgerEntry[]; items?: HubLedgerEntry[] }>(`/api/campaigns/${encodeURIComponent(campaignId)}/ledger`);

	static addLedger = (campaignId: string, payload: { item_name: string; quantity: number; coins_gp?: number; weight_coins?: number; owner_name?: string; notes?: string }) =>
		apiJson<HubLedgerEntry>(`/api/campaigns/${encodeURIComponent(campaignId)}/ledger`, { method: 'POST', body: JSON.stringify(payload) });

	static listEncounters = (campaignId: string) =>
		apiJson<Array<{ id: string; name: string; combatants?: HubCombatant[] }>>(`/api/campaigns/${encodeURIComponent(campaignId)}/encounters`);

	static createEncounter = (campaignId: string, name: string) =>
		apiJson<{ id: string; name: string }>(`/api/campaigns/${encodeURIComponent(campaignId)}/encounters`, { method: 'POST', body: JSON.stringify({ name }) });

	static addCombatant = (campaignId: string, encounterId: string, payload: { name: string; initiative: number; hp_max: number; hp_current: number; gm_hidden?: boolean }) =>
		apiJson<HubCombatant>(`/api/campaigns/${encodeURIComponent(campaignId)}/encounters/${encodeURIComponent(encounterId)}/combatants`, { method: 'POST', body: JSON.stringify(payload) });

	static listLore = (campaignId: string) =>
		apiJson<HubLore[]>(`/api/campaigns/${encodeURIComponent(campaignId)}/lore`);

	static addLore = (campaignId: string, payload: { title: string; content: string; gm_only?: boolean; category?: string }) =>
		apiJson<HubLore>(`/api/campaigns/${encodeURIComponent(campaignId)}/lore`, { method: 'POST', body: JSON.stringify(payload) });

	static syncObsidian = (campaignId: string) =>
		apiJson<Record<string, unknown>>(`/api/campaigns/${encodeURIComponent(campaignId)}/lore/sync-obsidian`, { method: 'POST', body: JSON.stringify({}) });

	static listPolls = (campaignId: string) =>
		apiJson<HubSchedulePoll[]>(`/api/campaigns/${encodeURIComponent(campaignId)}/polls`);

	static createPoll = (campaignId: string, payload: { title: string; slots_json: string[]; duration_minutes: number; min_players: number; timezone_name?: string; discord_channel_id?: string; notes?: string }) =>
		apiJson<HubSchedulePoll>(`/api/campaigns/${encodeURIComponent(campaignId)}/polls`, { method: 'POST', body: JSON.stringify(payload) });

	static castVote = (campaignId: string, pollId: string, slot: string) =>
		apiJson<HubSchedulePoll>(`/api/campaigns/${encodeURIComponent(campaignId)}/polls/${encodeURIComponent(pollId)}/vote`, { method: 'POST', body: JSON.stringify({ slot }) });

	static postDiscordVote = (campaignId: string, pollId: string, channelId?: string) =>
		apiJson<Record<string, unknown>>(`/api/campaigns/${encodeURIComponent(campaignId)}/polls/${encodeURIComponent(pollId)}/post-discord-vote`, { method: 'POST', body: JSON.stringify(channelId ? { channel_id: channelId } : {}) });

	static confirmPoll = (campaignId: string, pollId: string, slot: string) =>
		apiJson<HubSchedulePoll>(`/api/campaigns/${encodeURIComponent(campaignId)}/polls/${encodeURIComponent(pollId)}/confirm`, { method: 'POST', body: JSON.stringify({ slot }) });

	static getMemberEmails = (campaignId: string) =>
		apiJson<HubMemberEmail[]>(`/api/campaigns/${encodeURIComponent(campaignId)}/member-emails`);

	static setMemberEmail = (campaignId: string, discordId: string, email: string) =>
		apiJson<HubMemberEmail>(`/api/campaigns/${encodeURIComponent(campaignId)}/members/${encodeURIComponent(discordId)}/calendar-email`, { method: 'PUT', body: JSON.stringify({ email }) });

	static uploadSheet = async (systemId: string, file: File): Promise<Record<string, unknown>> => {
		const form = new FormData();
		form.append('file', file);
		const res = await fetch(`/api/systems/${encodeURIComponent(systemId)}/upload-sheet`, {
			method: 'POST',
			credentials: 'same-origin',
			body: form
		});
		if (!res.ok) throw new Error(`Upload failed (${res.status})`);
		return res.json();
	};
}
