export type SystemId =
	| 'draw-steel'
	| 'sw-ffg'
	| 'sw-d6'
	| 'dnd-5e'
	| 'shadowdark'
	| 'dolmenwood'
	| 'avatar-legends';

export interface StatFieldDef {
	key: string;
	label: string;
	defaultValue: number | string;
	kind: 'number' | 'text';
}

export interface SystemDefinition {
	id: SystemId;
	name: string;
	shortName: string;
	tagline: string;
	color: string;
	diceLabel: string;
	defaultRollExpr: string;
	identityFields: StatFieldDef[];
	characteristics: StatFieldDef[];
	resources: StatFieldDef[];
}

export const HUB_SYSTEMS: SystemDefinition[] = [
	{
		id: 'draw-steel',
		name: 'Draw Steel',
		shortName: 'Draw Steel',
		tagline: 'Native Forge Steel Engine — Tactical Heroic Fantasy (2d10 Power Rolls)',
		color: '#1677ff',
		diceLabel: '2d10 Power Roll',
		defaultRollExpr: '2d10+2',
		identityFields: [
			{ key: 'ancestry', label: 'Ancestry', defaultValue: '', kind: 'text' },
			{ key: 'class', label: 'Class', defaultValue: '', kind: 'text' },
			{ key: 'level', label: 'Level', defaultValue: 1, kind: 'number' }
		],
		characteristics: [
			{ key: 'might', label: 'Might', defaultValue: 0, kind: 'number' },
			{ key: 'agility', label: 'Agility', defaultValue: 0, kind: 'number' },
			{ key: 'reason', label: 'Reason', defaultValue: 0, kind: 'number' },
			{ key: 'intuition', label: 'Intuition', defaultValue: 0, kind: 'number' },
			{ key: 'presence', label: 'Presence', defaultValue: 0, kind: 'number' }
		],
		resources: [
			{ key: 'stamina_max', label: 'Max Stamina', defaultValue: 21, kind: 'number' },
			{ key: 'recoveries_max', label: 'Recoveries', defaultValue: 8, kind: 'number' }
		]
	},
	{
		id: 'sw-ffg',
		name: 'Star Wars FFG',
		shortName: 'SW FFG',
		tagline: 'Edge of the Empire / Age of Rebellion / Force & Destiny (Narrative Dice)',
		color: '#d48806',
		diceLabel: 'Narrative Dice Pool',
		defaultRollExpr: '2a 1p 2d',
		identityFields: [
			{ key: 'species', label: 'Species', defaultValue: 'Human', kind: 'text' },
			{ key: 'career', label: 'Career', defaultValue: 'Smuggler', kind: 'text' },
			{ key: 'specialization', label: 'Specialization', defaultValue: 'Pilot', kind: 'text' },
			{ key: 'xp_earned', label: 'Total XP', defaultValue: 110, kind: 'number' }
		],
		characteristics: [
			{ key: 'brawn', label: 'Brawn', defaultValue: 2, kind: 'number' },
			{ key: 'agility', label: 'Agility', defaultValue: 3, kind: 'number' },
			{ key: 'intellect', label: 'Intellect', defaultValue: 2, kind: 'number' },
			{ key: 'cunning', label: 'Cunning', defaultValue: 2, kind: 'number' },
			{ key: 'willpower', label: 'Willpower', defaultValue: 2, kind: 'number' },
			{ key: 'presence', label: 'Presence', defaultValue: 2, kind: 'number' }
		],
		resources: [
			{ key: 'soak', label: 'Soak', defaultValue: 3, kind: 'number' },
			{ key: 'wounds_current', label: 'Wounds', defaultValue: 0, kind: 'number' },
			{ key: 'wounds_threshold', label: 'Wound Threshold', defaultValue: 12, kind: 'number' },
			{ key: 'strain_current', label: 'Strain', defaultValue: 0, kind: 'number' },
			{ key: 'strain_threshold', label: 'Strain Threshold', defaultValue: 12, kind: 'number' },
			{ key: 'force_rating', label: 'Force Rating', defaultValue: 0, kind: 'number' }
		]
	},
	{
		id: 'sw-d6',
		name: 'Star Wars D6',
		shortName: 'SW D6',
		tagline: 'West End Games Classic D6 Space Opera (Wild Die)',
		color: '#cf1322',
		diceLabel: 'D6 + Wild Die',
		defaultRollExpr: '4D+1',
		identityFields: [
			{ key: 'template', label: 'Template', defaultValue: 'Smuggler', kind: 'text' },
			{ key: 'species', label: 'Species', defaultValue: 'Human', kind: 'text' },
			{ key: 'wound_status', label: 'Wound Status', defaultValue: 'Healthy', kind: 'text' }
		],
		characteristics: [
			{ key: 'dexterity', label: 'Dexterity', defaultValue: '3D+1', kind: 'text' },
			{ key: 'knowledge', label: 'Knowledge', defaultValue: '2D+2', kind: 'text' },
			{ key: 'mechanical', label: 'Mechanical', defaultValue: '3D+2', kind: 'text' },
			{ key: 'perception', label: 'Perception', defaultValue: '3D', kind: 'text' },
			{ key: 'strength', label: 'Strength', defaultValue: '2D+2', kind: 'text' },
			{ key: 'technical', label: 'Technical', defaultValue: '3D', kind: 'text' }
		],
		resources: [
			{ key: 'force_points', label: 'Force Points', defaultValue: 1, kind: 'number' },
			{ key: 'character_points', label: 'Character Points', defaultValue: 5, kind: 'number' },
			{ key: 'dark_side_points', label: 'Dark Side Points', defaultValue: 0, kind: 'number' },
			{ key: 'credits', label: 'Credits', defaultValue: 1000, kind: 'number' }
		]
	},
	{
		id: 'dnd-5e',
		name: 'D&D 5e',
		shortName: 'D&D 5e',
		tagline: 'Fifth Edition Fantasy (d20 Advantage / Disadvantage)',
		color: '#c41d7f',
		diceLabel: 'd20 Roll',
		defaultRollExpr: '1d20+5',
		identityFields: [
			{ key: 'species', label: 'Race / Species', defaultValue: 'Human', kind: 'text' },
			{ key: 'class', label: 'Class', defaultValue: 'Fighter', kind: 'text' },
			{ key: 'subclass', label: 'Subclass', defaultValue: '', kind: 'text' },
			{ key: 'level', label: 'Level', defaultValue: 1, kind: 'number' }
		],
		characteristics: [
			{ key: 'str', label: 'STR', defaultValue: 14, kind: 'number' },
			{ key: 'dex', label: 'DEX', defaultValue: 12, kind: 'number' },
			{ key: 'con', label: 'CON', defaultValue: 14, kind: 'number' },
			{ key: 'int', label: 'INT', defaultValue: 10, kind: 'number' },
			{ key: 'wis', label: 'WIS', defaultValue: 12, kind: 'number' },
			{ key: 'cha', label: 'CHA', defaultValue: 10, kind: 'number' }
		],
		resources: [
			{ key: 'hp_current', label: 'HP', defaultValue: 12, kind: 'number' },
			{ key: 'hp_max', label: 'Max HP', defaultValue: 12, kind: 'number' },
			{ key: 'ac', label: 'Armor Class', defaultValue: 16, kind: 'number' },
			{ key: 'speed', label: 'Speed (ft)', defaultValue: 30, kind: 'number' },
			{ key: 'proficiency', label: 'Proficiency', defaultValue: 2, kind: 'number' }
		]
	},
	{
		id: 'shadowdark',
		name: 'Shadowdark',
		shortName: 'Shadowdark',
		tagline: 'Old-School Torchlit Dungeon Crawling (Real-Time 1h Torches)',
		color: '#531dab',
		diceLabel: 'd20 Roll',
		defaultRollExpr: '1d20+2',
		identityFields: [
			{ key: 'ancestry', label: 'Ancestry', defaultValue: 'Dwarf', kind: 'text' },
			{ key: 'class', label: 'Class', defaultValue: 'Fighter', kind: 'text' },
			{ key: 'alignment', label: 'Alignment', defaultValue: 'Lawful', kind: 'text' },
			{ key: 'level', label: 'Level', defaultValue: 1, kind: 'number' }
		],
		characteristics: [
			{ key: 'str', label: 'STR', defaultValue: 14, kind: 'number' },
			{ key: 'dex', label: 'DEX', defaultValue: 11, kind: 'number' },
			{ key: 'con', label: 'CON', defaultValue: 13, kind: 'number' },
			{ key: 'int', label: 'INT', defaultValue: 9, kind: 'number' },
			{ key: 'wis', label: 'WIS', defaultValue: 12, kind: 'number' },
			{ key: 'cha', label: 'CHA', defaultValue: 10, kind: 'number' }
		],
		resources: [
			{ key: 'hp_current', label: 'HP', defaultValue: 8, kind: 'number' },
			{ key: 'hp_max', label: 'Max HP', defaultValue: 8, kind: 'number' },
			{ key: 'ac', label: 'AC', defaultValue: 14, kind: 'number' },
			{ key: 'gear_slots', label: 'Gear Slots', defaultValue: 14, kind: 'number' },
			{ key: 'luck_tokens', label: 'Luck Tokens', defaultValue: 1, kind: 'number' },
			{ key: 'xp', label: 'XP', defaultValue: 0, kind: 'number' }
		]
	},
	{
		id: 'dolmenwood',
		name: 'Dolmenwood',
		shortName: 'Dolmenwood',
		tagline: 'Fairy-Tale Folkloric OSR (Coin-Weight Encumbrance & Kindreds)',
		color: '#389e0d',
		diceLabel: 'd20 / d6 Check',
		defaultRollExpr: '1d20',
		identityFields: [
			{ key: 'kindred', label: 'Kindred', defaultValue: 'Mossling', kind: 'text' },
			{ key: 'class', label: 'Class', defaultValue: 'Hunter', kind: 'text' },
			{ key: 'alignment', label: 'Alignment', defaultValue: 'Neutral', kind: 'text' },
			{ key: 'level', label: 'Level', defaultValue: 1, kind: 'number' }
		],
		characteristics: [
			{ key: 'str', label: 'STR', defaultValue: 12, kind: 'number' },
			{ key: 'int', label: 'INT', defaultValue: 11, kind: 'number' },
			{ key: 'wis', label: 'WIS', defaultValue: 13, kind: 'number' },
			{ key: 'dex', label: 'DEX', defaultValue: 14, kind: 'number' },
			{ key: 'con', label: 'CON', defaultValue: 12, kind: 'number' },
			{ key: 'cha', label: 'CHA', defaultValue: 10, kind: 'number' }
		],
		resources: [
			{ key: 'hp_current', label: 'HP', defaultValue: 6, kind: 'number' },
			{ key: 'hp_max', label: 'Max HP', defaultValue: 6, kind: 'number' },
			{ key: 'ac', label: 'AC', defaultValue: 13, kind: 'number' },
			{ key: 'speed', label: 'Speed', defaultValue: 40, kind: 'number' },
			{ key: 'gold_pieces', label: 'Gold (gp)', defaultValue: 40, kind: 'number' }
		]
	},
	{
		id: 'avatar-legends',
		name: 'Avatar Legends',
		shortName: 'Avatar',
		tagline: 'Powered by the Apocalypse — Bending, Balance & Fatigue (2d6)',
		color: '#08979c',
		diceLabel: '2d6 Move Roll',
		defaultRollExpr: '2d6+1',
		identityFields: [
			{ key: 'playbook', label: 'Playbook', defaultValue: 'The Bold', kind: 'text' },
			{ key: 'training', label: 'Training / Bending', defaultValue: 'Waterbending', kind: 'text' },
			{ key: 'background', label: 'Background', defaultValue: 'Northern Water Tribe', kind: 'text' },
			{ key: 'balance_principles', label: 'Balance Principles', defaultValue: 'Loyalty <-> Confidence', kind: 'text' }
		],
		characteristics: [
			{ key: 'creativity', label: 'Creativity', defaultValue: 1, kind: 'number' },
			{ key: 'focus', label: 'Focus', defaultValue: 1, kind: 'number' },
			{ key: 'harmony', label: 'Harmony', defaultValue: 0, kind: 'number' },
			{ key: 'passion', label: 'Passion', defaultValue: 1, kind: 'number' }
		],
		resources: [
			{ key: 'fatigue', label: 'Fatigue (0-5)', defaultValue: 0, kind: 'number' },
			{ key: 'balance_track', label: 'Balance (-3 to +3)', defaultValue: 0, kind: 'number' },
			{ key: 'growth', label: 'Growth (0-4)', defaultValue: 0, kind: 'number' }
		]
	}
];

export const getSystemDef = (id: string): SystemDefinition => {
	return HUB_SYSTEMS.find(s => s.id === id) || HUB_SYSTEMS[0];
};

export const buildDefaultUniversalSheet = (systemId: SystemId): Record<string, unknown> => {
	const def = getSystemDef(systemId);
	const identity: Record<string, number | string> = {};
	def.identityFields.forEach(f => { identity[f.key] = f.defaultValue; });
	const stats: Record<string, number | string> = {};
	def.characteristics.forEach(f => { stats[f.key] = f.defaultValue; });
	const resources: Record<string, number | string> = {};
	def.resources.forEach(f => { resources[f.key] = f.defaultValue; });
	return {
		system_id: systemId,
		identity,
		stats,
		resources,
		skills_and_abilities: '',
		equipment: '',
		notes: ''
	};
};
