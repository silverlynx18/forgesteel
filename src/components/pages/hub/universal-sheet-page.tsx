import {
	ArrowLeftOutlined,
	CheckCircleFilled,
	CheckOutlined,
	DeleteOutlined,
	MinusOutlined,
	PlusOutlined,
	SaveOutlined,
	SearchOutlined,
	ThunderboltOutlined
} from '@ant-design/icons';
import {
	Alert,
	Button,
	Card,
	Checkbox,
	Col,
	Empty,
	Input,
	InputNumber,
	Row,
	Segmented,
	Select,
	Space,
	Spin,
	Switch,
	Tabs,
	Tag,
	Tooltip,
	Typography,
	message
} from 'antd';
import { buildDefaultUniversalSheet, getSystemDef } from '../../../models/hub-systems.ts';
import {
	BuilderCatalog,
	BuilderItem,
	BuilderOption,
	BuilderSkill,
	BuilderTalentNode,
	HubApi,
	HubCharacter
} from '../../../utils/hub-api.ts';
import { AppFooter } from '../../panels/app-footer/app-footer.tsx';
import { AppHeader } from '../../panels/app-header/app-header.tsx';
import { ErrorBoundary } from '../../controls/error-boundary/error-boundary.tsx';
import { useEffect, useMemo, useState } from 'react';
import { useNavigate, useParams } from 'react-router';

import './guided-builder.scss';

interface Props {
	highlightAbout: boolean;
	showDirectory: () => void;
	showAbout: () => void;
	showRoll: () => void;
	showReference: () => void;
}

interface SheetItem extends BuilderItem {
	equipped?: boolean;
	qty?: number;
}

interface BuilderState {
	primaryKey: string;
	secondaryKey: string;
	tertiaryKey: string;
	quaternaryKey: string;
	skillRanks: Record<string, number>;
	careerSkills: string[];
	purchasedTalents: Record<string, { name: string; cost: number; description: string; specKey?: string }>;
	items: SheetItem[];
	level: number;
	earnedXp: number;
	speciesBaseStats: Record<string, number>;
	speciesWoundBase: number;
	speciesStrainBase: number;
	balanceTrack: number;
	conditions: string[];
}

const DEFAULT_BUILDER_STATE: BuilderState = {
	primaryKey: '',
	secondaryKey: '',
	tertiaryKey: '',
	quaternaryKey: '',
	skillRanks: {},
	careerSkills: [],
	purchasedTalents: {},
	items: [],
	level: 1,
	earnedXp: 0,
	speciesBaseStats: { brawn: 2, agility: 2, intellect: 2, cunning: 2, willpower: 2, presence: 2 },
	speciesWoundBase: 10,
	speciesStrainBase: 10,
	balanceTrack: 0,
	conditions: []
};

const AVATAR_CONDITIONS = [ 'Afraid', 'Angry', 'Foolish', 'Guilty', 'Insecure' ];

const abilityMod = (score: number) => Math.floor((score - 10) / 2);
const fmtMod = (m: number) => (m >= 0 ? `+${m}` : `${m}`);

const swFfgPool = (charVal: number, rank: number) => {
	const c = Math.max(0, Math.floor(charVal || 0));
	const r = Math.max(0, Math.floor(rank || 0));
	const yellow = Math.min(c, r);
	const green = Math.max(c, r) - yellow;
	return { yellow, green };
};

export const UniversalSheetPage = (props: Props) => {
	const { campaignId, charId } = useParams<{ campaignId: string; charId: string }>();
	const navigate = useNavigate();

	const [ loading, setLoading ] = useState(true);
	const [ saving, setSaving ] = useState(false);
	const [ errorBanner, setErrorBanner ] = useState('');
	const [ savedNotice, setSavedNotice ] = useState('');
	const [ mode, setMode ] = useState<'builder' | 'play'>('builder');
	const [ activeStep, setActiveStep ] = useState<string>('primary');

	const [ char, setChar ] = useState<HubCharacter | null>(null);
	const [ catalog, setCatalog ] = useState<BuilderCatalog | null>(null);

	const [ name, setName ] = useState('');
	const [ playerName, setPlayerName ] = useState('');
	const [ identity, setIdentity ] = useState<Record<string, number | string>>({});
	const [ stats, setStats ] = useState<Record<string, number | string>>({});
	const [ resources, setResources ] = useState<Record<string, number | string>>({});
	const [ notesText, setNotesText ] = useState('');
	const [ builder, setBuilder ] = useState<BuilderState>(DEFAULT_BUILDER_STATE);

	const [ showAllTertiaries, setShowAllTertiaries ] = useState(false);
	const [ skillSearch, setSkillSearch ] = useState('');
	const [ showOnlyTrained, setShowOnlyTrained ] = useState(false);

	// Compendium item picker state
	const [ itemTab, setItemTab ] = useState<string>('');
	const [ itemQuery, setItemQuery ] = useState('');
	const [ pickerItems, setPickerItems ] = useState<BuilderItem[]>([]);
	const [ pickerLoading, setPickerLoading ] = useState(false);

	const [ lastRoll, setLastRoll ] = useState<string>('');

	// Load character + catalog
	useEffect(() => {
		if (!campaignId || !charId) return;
		setLoading(true);
		setErrorBanner('');
		setSavedNotice('');
		setLastRoll('');
		setMode('builder');
		setActiveStep('primary');
		HubApi.ensureLanSession()
			.then(() => HubApi.listCharacters(campaignId))
			.then(async list => {
				const found = list.find(c => c.id === charId) || null;
				if (!found) {
					setErrorBanner('Character not found in this campaign.');
					return;
				}
				setChar(found);
				setName(found.name);
				setPlayerName(found.player_name || '');

				const defaults = buildDefaultUniversalSheet(found.system_id);
				const sj = (found.sheet_json || {}) as Record<string, unknown>;
				const loadedIdentity = { ...defaults.identity, ...((sj.identity as Record<string, number | string>) || {}) };
				const loadedStats = { ...defaults.stats, ...((sj.stats as Record<string, number | string>) || {}) };
				const loadedResources = { ...defaults.resources, ...((sj.resources as Record<string, number | string>) || {}) };
				setIdentity(loadedIdentity);
				setStats(loadedStats);
				setResources(loadedResources);
				setNotesText(typeof sj.notes === 'string' ? sj.notes : '');

				const savedBuilder = (sj.builder as Partial<BuilderState>) || {};
				setBuilder({
					...DEFAULT_BUILDER_STATE,
					...savedBuilder,
					skillRanks: { ...(savedBuilder.skillRanks || {}) },
					careerSkills: Array.isArray(savedBuilder.careerSkills) ? savedBuilder.careerSkills : [],
					purchasedTalents: { ...(savedBuilder.purchasedTalents || {}) },
					items: Array.isArray(savedBuilder.items) ? savedBuilder.items : [],
					speciesBaseStats: {
						...DEFAULT_BUILDER_STATE.speciesBaseStats,
						...(savedBuilder.speciesBaseStats || {})
					},
					conditions: Array.isArray(savedBuilder.conditions) ? savedBuilder.conditions : []
				});

				try {
					const cat = await HubApi.getBuilderCatalog(found.system_id);
					setCatalog(cat);
					if (cat.item_categories.length > 0) {
						setItemTab(cat.item_categories[0].id);
					}
					// If primaryKey not yet set, try matching from existing identity text
					if (!savedBuilder.primaryKey) {
						const idVals = Object.values(loadedIdentity).map(v => String(v || '').toLowerCase());
						const matchP = cat.primaries.find(p => idVals.includes(p.name.toLowerCase()));
						const matchS = cat.secondaries.find(s => idVals.includes(s.name.toLowerCase()));
						const matchT = cat.tertiaries.find(t => idVals.includes(t.name.toLowerCase()));
						if (matchP || matchS || matchT) {
							setBuilder(prev => ({
								...prev,
								primaryKey: prev.primaryKey || matchP?.key || '',
								secondaryKey: prev.secondaryKey || matchS?.key || '',
								tertiaryKey: prev.tertiaryKey || matchT?.key || ''
							}));
						}
					}
				} catch (err) {
					console.warn('[guided-builder] catalog fetch error', err);
				}
			})
			.catch(err => setErrorBanner(err instanceof Error ? err.message : 'Failed to load character'))
			.finally(() => setLoading(false));
	}, [ campaignId, charId ]);

	// Load compendium items when tab or search changes
	useEffect(() => {
		if (!char || !itemTab) return;
		let cancelled = false;
		setPickerLoading(true);
		HubApi.searchBuilderItems(char.system_id, itemTab, itemQuery, 45)
			.then(res => {
				if (!cancelled) setPickerItems(res.items || []);
			})
			.catch(() => {
				if (!cancelled) setPickerItems([]);
			})
			.finally(() => {
				if (!cancelled) setPickerLoading(false);
			});
		return () => {
			cancelled = true;
		};
	}, [ char?.system_id, itemTab, itemQuery ]);

	const sys = char ? getSystemDef(char.system_id) : null;
	const sysId = char?.system_id || '';

	const selectedPrimary: BuilderOption | null = useMemo(
		() => catalog?.primaries.find(p => p.key === builder.primaryKey) || null,
		[ catalog, builder.primaryKey ]
	);
	const selectedSecondary: BuilderOption | null = useMemo(
		() => catalog?.secondaries.find(s => s.key === builder.secondaryKey) || null,
		[ catalog, builder.secondaryKey ]
	);
	const selectedTertiary: BuilderOption | null = useMemo(
		() => catalog?.tertiaries.find(t => t.key === builder.tertiaryKey) || null,
		[ catalog, builder.tertiaryKey ]
	);
	const selectedQuaternary: BuilderOption | null = useMemo(
		() => catalog?.quaternaries.find(q => q.key === builder.quaternaryKey) || null,
		[ catalog, builder.quaternaryKey ]
	);

	// Filtered tertiaries (Specializations for Career in SW FFG; Subclasses for Class in 5e)
	const filteredTertiaries = useMemo(() => {
		if (!catalog) return [];
		if (showAllTertiaries || !selectedSecondary) return catalog.tertiaries;
		if (selectedSecondary.specializations && selectedSecondary.specializations.length > 0) {
			const set = new Set(selectedSecondary.specializations.map(x => x.toLowerCase()));
			const matches = catalog.tertiaries.filter(t => set.has(t.key.toLowerCase()) || set.has(t.name.toLowerCase()));
			if (matches.length > 0) return matches;
		}
		const byParent = catalog.tertiaries.filter(
			t => t.parent_class && t.parent_class.toLowerCase() === selectedSecondary.key.toLowerCase()
		);
		return byParent.length > 0 ? byParent : catalog.tertiaries;
	}, [ catalog, selectedSecondary, showAllTertiaries ]);

	// Combined career skill set (Career + Specialization + manual)
	const effectiveCareerSkillSet = useMemo(() => {
		const s = new Set<string>(builder.careerSkills.map(k => k.toUpperCase()));
		(selectedSecondary?.career_skills || []).forEach(k => s.add(k.toUpperCase()));
		(selectedTertiary?.career_skills || []).forEach(k => s.add(k.toUpperCase()));
		return s;
	}, [ builder.careerSkills, selectedSecondary, selectedTertiary ]);

	// Derived math (SW FFG XP, Soak, Thresholds; 5e/Shadowdark/Dolmenwood Prof/AC/HP)
	const derived = useMemo(() => {
		if (sysId === 'sw-ffg') {
			const brawn = Number(stats.brawn ?? 2);
			const willpower = Number(stats.willpower ?? 2);
			const armorSoak = builder.items
				.filter(i => i.category === 'armor' && i.equipped)
				.reduce((acc, i) => acc + Number((i.stats as Record<string, unknown>)?.soak ?? 0), 0);
			const soak = brawn + armorSoak;
			const woundThreshold = (builder.speciesWoundBase || 10) + brawn;
			const strainThreshold = (builder.speciesStrainBase || 10) + willpower;

			// Characteristic XP spent above species base
			let charXp = 0;
			[ 'brawn', 'agility', 'intellect', 'cunning', 'willpower', 'presence' ].forEach(k => {
				const base = Number(builder.speciesBaseStats[k] ?? 2);
				const cur = Number(stats[k] ?? base);
				for (let r = base + 1; r <= cur; r++) {
					charXp += r * 10;
				}
			});
			// Skill XP spent
			let skillXp = 0;
			Object.entries(builder.skillRanks).forEach(([ skey, rank ]) => {
				const isCar = effectiveCareerSkillSet.has(skey.toUpperCase());
				for (let r = 1; r <= rank; r++) {
					skillXp += isCar ? r * 5 : r * 5 + 5;
				}
			});
			// Talent XP spent
			const talentXp = Object.values(builder.purchasedTalents).reduce((sum, t) => sum + (t.cost || 0), 0);

			const startingXp = Number(selectedPrimary?.starting_xp ?? identity.xp ?? 100);
			const totalXp = startingXp + (builder.earnedXp || 0);
			const spentXp = charXp + skillXp + talentXp;
			const availableXp = totalXp - spentXp;
			return { soak, woundThreshold, strainThreshold, totalXp, spentXp, availableXp, profBonus: 0, ac: 10 };
		}

		const profBonus = Math.floor(((builder.level || 1) - 1) / 4) + 2;
		const dexMod = abilityMod(Number(stats.dex ?? 10));
		const equippedArmor = builder.items.find(i => i.equipped && (i.category === 'equipment' || i.category === 'gear' || i.category === 'armor') && Number((i.stats as Record<string, unknown>)?.ac ?? 0) > 0);
		const ac = equippedArmor ? Number((equippedArmor.stats as Record<string, unknown>)?.ac ?? 10) : 10 + dexMod;
		return { soak: 0, woundThreshold: 0, strainThreshold: 0, totalXp: 0, spentXp: 0, availableXp: 0, profBonus, ac };
	}, [ sysId, stats, builder, selectedPrimary, identity, effectiveCareerSkillSet ]);

	// Handlers for Primary / Secondary / Tertiary / Quaternary selection
	const handleSelectPrimary = (key: string) => {
		const opt = catalog?.primaries.find(p => p.key === key);
		if (!opt) return;

		setBuilder(prev => {
			const next: BuilderState = { ...prev, primaryKey: key };
			if (sysId === 'sw-ffg' && opt.characteristics) {
				next.speciesBaseStats = { ...opt.characteristics };
				next.speciesWoundBase = opt.wound_threshold ?? 10;
				next.speciesStrainBase = opt.strain_threshold ?? 10;
			}
			return next;
		});

		// Sync identity & auto-apply starting stats
		const idKey = sys?.identityFields[0]?.key || 'species';
		setIdentity(prev => ({
			...prev,
			[idKey]: opt.name,
			...(sysId === 'sw-ffg' && opt.starting_xp ? { xp: opt.starting_xp } : {})
		}));

		if (sysId === 'sw-ffg' && opt.characteristics) {
			const ch = opt.characteristics;
			setStats(prev => ({ ...prev, ...ch }));
			const brawn = Number(ch.brawn ?? 2);
			const will = Number(ch.willpower ?? 2);
			setResources(prev => ({
				...prev,
				soak: brawn,
				wound_threshold: (opt.wound_threshold ?? 10) + brawn,
				strain_threshold: (opt.strain_threshold ?? 10) + will
			}));
			message.success(`Applied ${opt.name} base stats & ${opt.starting_xp ?? 100} starting XP`);
		} else if (sysId === 'avatar-legends' && opt.starting_stats) {
			setStats(prev => ({ ...prev, ...opt.starting_stats }));
			message.success(`Applied ${opt.name} playbook stats`);
		} else if (sysId === 'sw-d6' && opt.dice_pool) {
			setStats(prev => ({ ...prev, ...opt.dice_pool }));
			message.success(`Applied ${opt.name} starting dice pool`);
		} else if (opt.speed) {
			setResources(prev => ({ ...prev, speed: opt.speed! }));
			message.success(`Selected ${opt.name} (Speed ${opt.speed} ft)`);
		} else {
			message.success(`Selected ${opt.name}`);
		}
	};

	const handleSelectSecondary = (key: string) => {
		const opt = catalog?.secondaries.find(s => s.key === key);
		if (!opt) return;
		setBuilder(prev => ({
			...prev,
			secondaryKey: key,
			careerSkills: opt.career_skills ? [ ...opt.career_skills ] : prev.careerSkills
		}));
		const idKey = sys?.identityFields[1]?.key || 'career';
		setIdentity(prev => ({ ...prev, [idKey]: opt.name }));
		if (opt.hit_die && (sysId === 'dnd-5e' || sysId === 'shadowdark' || sysId === 'dolmenwood')) {
			const conMod = abilityMod(Number(stats.con ?? 10));
			const hp = Math.max(1, opt.hit_die + conMod);
			setResources(prev => ({ ...prev, hp_max: hp, hp_current: hp }));
		}
		message.success(`Selected ${opt.name}`);
	};

	const handleSelectTertiary = (key: string) => {
		const opt = catalog?.tertiaries.find(t => t.key === key);
		if (!opt) return;
		setBuilder(prev => ({ ...prev, tertiaryKey: key }));
		const idKey = sys?.identityFields[2]?.key || 'specialization';
		setIdentity(prev => ({ ...prev, [idKey]: opt.name }));
		message.success(`Selected ${opt.name}`);
	};

	const handleSelectQuaternary = (key: string) => {
		const opt = catalog?.quaternaries.find(q => q.key === key);
		if (!opt) return;
		setBuilder(prev => ({ ...prev, quaternaryKey: key }));
		const idKey = sys?.identityFields[3]?.key || 'background';
		if (sys?.identityFields[3]) {
			setIdentity(prev => ({ ...prev, [idKey]: opt.name }));
		}
		message.success(`Selected ${opt.name}`);
	};

	const toggleTalentNode = (node: BuilderTalentNode, rowIdx: number, colIdx: number) => {
		const id = `${builder.tertiaryKey || 'spec'}:${rowIdx}:${colIdx}:${node.key}`;
		setBuilder(prev => {
			const copy = { ...prev.purchasedTalents };
			if (copy[id]) {
				delete copy[id];
			} else {
				copy[id] = {
					name: node.name,
					cost: node.cost,
					description: node.description,
					specKey: prev.tertiaryKey
				};
			}
			return { ...prev, purchasedTalents: copy };
		});
	};

	const adjustSkillRank = (skillKey: string, delta: number) => {
		setBuilder(prev => {
			const cur = prev.skillRanks[skillKey] || 0;
			const maxRank = sysId === 'sw-ffg' ? 5 : sysId === 'dnd-5e' ? 2 : 5;
			const next = Math.max(0, Math.min(maxRank, cur + delta));
			return { ...prev, skillRanks: { ...prev.skillRanks, [skillKey]: next } };
		});
	};

	const toggleCareerSkill = (skillKey: string) => {
		const upper = skillKey.toUpperCase();
		setBuilder(prev => {
			const exists = prev.careerSkills.some(k => k.toUpperCase() === upper);
			return {
				...prev,
				careerSkills: exists
					? prev.careerSkills.filter(k => k.toUpperCase() !== upper)
					: [ ...prev.careerSkills, upper ]
			};
		});
	};

	const addItemToSheet = (item: BuilderItem) => {
		setBuilder(prev => {
			const existing = prev.items.find(i => i.id === item.id);
			if (existing) {
				return {
					...prev,
					items: prev.items.map(i => (i.id === item.id ? { ...i, qty: (i.qty || 1) + 1 } : i))
				};
			}
			return {
				...prev,
				items: [ ...prev.items, { ...item, equipped: item.category === 'weapon' || item.category === 'armor', qty: 1 } ]
			};
		});
		message.success(`Added ${item.name}`);
	};

	const removeItemFromSheet = (itemId: string) => {
		setBuilder(prev => ({ ...prev, items: prev.items.filter(i => i.id !== itemId) }));
	};

	const toggleEquipItem = (itemId: string) => {
		setBuilder(prev => ({
			...prev,
			items: prev.items.map(i => (i.id === itemId ? { ...i, equipped: !i.equipped } : i))
		}));
	};

	const handleRollSkill = async (skill: BuilderSkill) => {
		if (!campaignId || !char) return;
		try {
			let params: Record<string, unknown> = {};
			let expression = '1d20';
			if (sysId === 'sw-ffg') {
				const cVal = Number(stats[skill.characteristic.toLowerCase()] ?? 2);
				const rank = builder.skillRanks[skill.key] || 0;
				const { yellow, green } = swFfgPool(cVal, rank);
				params = { proficiency: yellow, ability: green, difficulty: 2 };
				expression = `${yellow}Y ${green}G vs 2P`;
			} else if (sysId === 'dnd-5e' || sysId === 'shadowdark' || sysId === 'dolmenwood') {
				const cVal = Number(stats[skill.characteristic.toLowerCase()] ?? 10);
				const rank = builder.skillRanks[skill.key] || 0;
				const mod = abilityMod(cVal) + (rank >= 2 ? derived.profBonus * 2 : rank === 1 ? derived.profBonus : 0);
				params = { modifier: mod };
				expression = `1d20${fmtMod(mod)}`;
			} else if (sysId === 'avatar-legends') {
				const cVal = Number(stats[skill.characteristic.toLowerCase()] ?? 0);
				params = { modifier: cVal };
				expression = `2d6${fmtMod(cVal)}`;
			} else {
				const rank = builder.skillRanks[skill.key] || 0;
				const d = Math.max(2, 3 + rank);
				params = { dice: d, pips: 0 };
				expression = `${d}D`;
			}
			const res = await HubApi.submitRoll(campaignId, {
				label: `${name} — ${skill.name}`,
				expression,
				character_id: char.id,
				params
			});
			const rj = (res.result_json || {}) as Record<string, unknown>;
			const summary =
				typeof rj.summary === 'string'
					? rj.summary
					: typeof rj.outcome === 'string'
						? rj.outcome
						: typeof rj.total === 'number'
							? `Total: ${rj.total}`
							: JSON.stringify(rj);
			setLastRoll(`${skill.name} (${expression}): ${summary}`);
			message.info(`${skill.name}: ${summary}`);
		} catch (err) {
			message.error(err instanceof Error ? err.message : 'Roll failed');
		}
	};

	const handleQuickRoll = async () => {
		if (!campaignId || !char) return;
		try {
			const params: Record<string, unknown> =
				char.system_id === 'sw-ffg'
					? { ability: 2, proficiency: 1, difficulty: 2 }
					: char.system_id === 'sw-d6'
						? { dice: 4, pips: 0 }
						: { modifier: 2 };
			const expression = char.system_id === 'sw-ffg' ? '1Y 2G vs 2P' : char.system_id === 'sw-d6' ? '4D' : '1d20+2';
			const res = await HubApi.submitRoll(campaignId, {
				label: `${name} Quick Check`,
				expression,
				character_id: char.id,
				params
			});
			const rj = (res.result_json || {}) as Record<string, unknown>;
			const summary =
				typeof rj.summary === 'string'
					? rj.summary
					: typeof rj.outcome === 'string'
						? rj.outcome
						: typeof rj.total === 'number'
							? `Total: ${rj.total}`
							: JSON.stringify(rj);
			setLastRoll(summary);
			message.info(`Roll: ${summary}`);
		} catch (err) {
			message.error(err instanceof Error ? err.message : 'Roll failed');
		}
	};

	const handleSave = async () => {
		if (!char || !campaignId) return;
		setSaving(true);
		setErrorBanner('');
		setSavedNotice('');
		try {
			const finalResources =
				sysId === 'sw-ffg'
					? {
						...resources,
						soak: derived.soak,
						wound_threshold: derived.woundThreshold,
						strain_threshold: derived.strainThreshold
					}
					: resources;

			const skillsSummary = Object.entries(builder.skillRanks)
				.filter(([ , r ]) => r > 0)
				.map(([ k, r ]) => `${k}: ${r}`)
				.join(', ');
			const equipSummary = builder.items.map(i => `${i.name}${i.equipped ? ' [Equipped]' : ''}`).join(', ');

			const sheetPayload = {
				identity,
				stats,
				resources: finalResources,
				skills_text: skillsSummary,
				equipment_text: equipSummary,
				notes: notesText,
				builder
			};
			const summaryPayload = {
				...identity,
				level: builder.level,
				primary: selectedPrimary?.name || '',
				secondary: selectedSecondary?.name || '',
				tertiary: selectedTertiary?.name || ''
			};
			const updated = await HubApi.updateCharacter(campaignId, char.id, {
				name: name.trim() || char.name,
				player_name: playerName.trim(),
				sheet_json: sheetPayload,
				summary_json: summaryPayload
			});
			setChar(updated);
			setResources(finalResources);
			setSavedNotice('Character sheet saved to database.');
			message.success('Character saved');
		} catch (err) {
			const msg = err instanceof Error ? err.message : 'Failed to save character';
			setErrorBanner(msg);
			message.error(msg);
		} finally {
			setSaving(false);
		}
	};

	const handleDelete = async () => {
		if (!char || !campaignId) return;
		try {
			await HubApi.deleteCharacter(campaignId, char.id);
			message.success('Character deleted');
			navigate(`/campaign/${campaignId}`);
		} catch (err) {
			message.error(err instanceof Error ? err.message : 'Failed to delete');
		}
	};

	if (loading || !char || !sys) {
		return (
			<ErrorBoundary>
				<div className='guided-builder-page'>
					<AppHeader subheader='Character Builder' showDirectory={props.showDirectory} />
					<div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 48 }}>
						{loading ? <Spin size='large' /> : <Alert type='error' message={errorBanner || 'Character not found'} />}
					</div>
				</div>
			</ErrorBoundary>
		);
	}

	const labels = catalog?.step_labels || {
		primary: sys.identityFields[0]?.label || 'Ancestry',
		secondary: sys.identityFields[1]?.label || 'Class',
		tertiary: sys.identityFields[2]?.label || 'Specialization',
		quaternary: sys.identityFields[3]?.label || 'Background'
	};

	const steps = [
		{ id: 'primary', title: labels.primary, sub: selectedPrimary?.name || 'Choose…', done: Boolean(selectedPrimary) },
		{ id: 'secondary', title: labels.secondary, sub: selectedSecondary?.name || 'Choose…', done: Boolean(selectedSecondary) },
		{ id: 'tertiary', title: labels.tertiary, sub: selectedTertiary?.name || 'Choose…', done: Boolean(selectedTertiary) },
		{ id: 'quaternary', title: labels.quaternary, sub: selectedQuaternary?.name || 'Optional', done: Boolean(selectedQuaternary) },
		{ id: 'stats', title: 'Characteristics & Attributes', sub: 'Adjust scores & vitals', done: true },
		{
			id: 'skills',
			title: sysId === 'avatar-legends' ? 'Moves & Skills' : 'Skills',
			sub: `${Object.values(builder.skillRanks).filter(r => r > 0).length} trained`,
			done: Object.values(builder.skillRanks).some(r => r > 0)
		},
		{
			id: 'gear',
			title: sysId === 'dnd-5e' || sysId === 'shadowdark' ? 'Spells, Talents & Gear' : 'Weapons, Armor & Gear',
			sub: `${builder.items.length} added`,
			done: builder.items.length > 0
		},
		{ id: 'details', title: 'Identity & Notes', sub: name || 'Details', done: Boolean(name.trim()) }
	];

	const renderOptionPreview = (opt: BuilderOption | null, emptyMsg: string) => {
		if (!opt) {
			return (
				<div className='preview-card'>
					<Empty description={emptyMsg} />
				</div>
			);
		}
		return (
			<div className='preview-card'>
				<div className='preview-header'>
					<h3 className='preview-title'>{opt.name}</h3>
					<Space size={6} wrap>
						{opt.sourcebook && <Tag color='default'>{opt.sourcebook}</Tag>}
						{opt.kind && <Tag color='blue'>{opt.kind}</Tag>}
						{opt.starting_xp ? <Tag color='green'>Starting XP: {opt.starting_xp}</Tag> : null}
						{opt.hit_die ? <Tag color='red'>Hit Die: d{opt.hit_die}</Tag> : null}
						{opt.speed ? <Tag color='geekblue'>Speed: {opt.speed} ft</Tag> : null}
						{opt.size ? <Tag>{opt.size}</Tag> : null}
					</Space>
				</div>
				{opt.description && <div className='preview-desc'>{opt.description}</div>}

				{opt.characteristics && (
					<div>
						<Typography.Text strong style={{ fontSize: 12, textTransform: 'uppercase', color: '#64748b' }}>
							Starting Characteristics & Thresholds
						</Typography.Text>
						<div className='stat-chips'>
							{Object.entries(opt.characteristics).map(([ k, v ]) => (
								<div key={k} className='stat-chip'>
									<div className='chip-label'>{k}</div>
									<div className='chip-val'>{v}</div>
								</div>
							))}
							{opt.wound_threshold ? (
								<div className='stat-chip'>
									<div className='chip-label'>Wound Base</div>
									<div className='chip-val'>{opt.wound_threshold}+BR</div>
								</div>
							) : null}
							{opt.strain_threshold ? (
								<div className='stat-chip'>
									<div className='chip-label'>Strain Base</div>
									<div className='chip-val'>{opt.strain_threshold}+WIL</div>
								</div>
							) : null}
						</div>
					</div>
				)}

				{opt.starting_stats && (
					<div className='stat-chips'>
						{Object.entries(opt.starting_stats).map(([ k, v ]) => (
							<div key={k} className='stat-chip'>
								<div className='chip-label'>{k}</div>
								<div className='chip-val'>{fmtMod(v)}</div>
							</div>
						))}
					</div>
				)}

				{opt.dice_pool && (
					<div className='stat-chips'>
						{Object.entries(opt.dice_pool).map(([ k, v ]) => (
							<div key={k} className='stat-chip'>
								<div className='chip-label'>{k}</div>
								<div className='chip-val'>{v}</div>
							</div>
						))}
					</div>
				)}

				{opt.career_skills && opt.career_skills.length > 0 && (
					<div style={{ marginTop: 12 }}>
						<Typography.Text strong style={{ fontSize: 12, color: '#475569' }}>
							Career / Bonus Skills:{' '}
						</Typography.Text>
						<Space size={[ 4, 4 ]} wrap style={{ marginTop: 4 }}>
							{opt.career_skills.map(sk => {
								const found = catalog?.skills.find(s => s.key.toUpperCase() === sk.toUpperCase());
								return <Tag key={sk} color='blue'>{found ? found.name : sk}</Tag>;
							})}
						</Space>
					</div>
				)}

				{opt.saving_throws && opt.saving_throws.length > 0 && (
					<div style={{ marginTop: 10 }}>
						<Typography.Text strong style={{ fontSize: 12, color: '#475569' }}>Saving Throws: </Typography.Text>
						{opt.saving_throws.map(st => <Tag key={st} color='purple'>{st}</Tag>)}
					</div>
				)}

				{opt.proficiencies && opt.proficiencies.length > 0 && (
					<div style={{ marginTop: 8 }}>
						<Typography.Text strong style={{ fontSize: 12, color: '#475569' }}>Proficiencies: </Typography.Text>
						<Space size={[ 4, 4 ]} wrap style={{ marginTop: 4 }}>
							{opt.proficiencies.slice(0, 12).map(p => <Tag key={p}>{p}</Tag>)}
						</Space>
					</div>
				)}

				{opt.principles && opt.principles.length > 0 && (
					<div style={{ marginTop: 10 }}>
						<Typography.Text strong style={{ fontSize: 12, color: '#475569' }}>Balance Principles: </Typography.Text>
						<Tag color='gold'>{opt.principles.join('  ⟷  ')}</Tag>
					</div>
				)}

				{opt.special_abilities && opt.special_abilities.length > 0 && (
					<div style={{ marginTop: 12 }}>
						<Typography.Text strong style={{ fontSize: 12, color: '#475569' }}>Special Abilities:</Typography.Text>
						<ul style={{ margin: '6px 0 0 18px', padding: 0, fontSize: 13, color: '#374151' }}>
							{opt.special_abilities.map((ab, idx) => <li key={idx}>{ab}</li>)}
						</ul>
					</div>
				)}

				{opt.traits && opt.traits.length > 0 && (
					<div style={{ marginTop: 10 }}>
						<Typography.Text strong style={{ fontSize: 12, color: '#475569' }}>Traits: </Typography.Text>
						<Space size={[ 4, 4 ]} wrap>{opt.traits.map(t => <Tag key={t} color='cyan'>{t}</Tag>)}</Space>
					</div>
				)}

				{opt.moves && opt.moves.length > 0 && (
					<div style={{ marginTop: 12 }}>
						<Typography.Text strong style={{ fontSize: 12, color: '#475569' }}>Playbook Moves:</Typography.Text>
						<div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 6 }}>
							{opt.moves.map(mv => (
								<div key={mv.name} style={{ background: '#f8fafc', border: '1px solid #e2e8f0', borderRadius: 6, padding: '8px 10px' }}>
									<div style={{ fontWeight: 700, fontSize: 13 }}>{mv.name}</div>
									<div style={{ fontSize: 12, color: '#4b5563' }}>{mv.description}</div>
								</div>
							))}
						</div>
					</div>
				)}
			</div>
		);
	};

	const renderBuilderWorkspace = () => {
		if (activeStep === 'primary') {
			return (
				<>
					<Card size='small' title={`Step 1 — Choose ${labels.primary}`}>
						<Select
							showSearch
							size='large'
							style={{ width: '100%' }}
							placeholder={`Search ${catalog?.primaries.length || 0} ${labels.primary} options…`}
							value={builder.primaryKey || undefined}
							onChange={handleSelectPrimary}
							optionFilterProp='label'
							filterOption={(input, option) => String(option?.label ?? '').toLowerCase().includes(input.toLowerCase())}
							options={(catalog?.primaries || []).map(p => ({ value: p.key, label: p.name }))}
						/>
					</Card>
					{renderOptionPreview(selectedPrimary, `Select a ${labels.primary} above to view lore and auto-apply starting stats.`)}
				</>
			);
		}

		if (activeStep === 'secondary') {
			return (
				<>
					<Card size='small' title={`Step 2 — Choose ${labels.secondary}`}>
						<Select
							showSearch
							size='large'
							style={{ width: '100%' }}
							placeholder={`Search ${catalog?.secondaries.length || 0} ${labels.secondary} options…`}
							value={builder.secondaryKey || undefined}
							onChange={handleSelectSecondary}
							optionFilterProp='label'
							filterOption={(input, option) => String(option?.label ?? '').toLowerCase().includes(input.toLowerCase())}
							options={(catalog?.secondaries || []).map(s => ({ value: s.key, label: s.name }))}
						/>
					</Card>
					{renderOptionPreview(selectedSecondary, `Select a ${labels.secondary} above to unlock career skills, hit die, and specializations.`)}
				</>
			);
		}

		if (activeStep === 'tertiary') {
			return (
				<>
					<Card
						size='small'
						title={`Step 3 — Choose ${labels.tertiary}`}
						extra={
							<Space size={6}>
								<Typography.Text type='secondary' style={{ fontSize: 12 }}>Show All</Typography.Text>
								<Switch size='small' checked={showAllTertiaries} onChange={setShowAllTertiaries} />
							</Space>
						}
					>
						<Select
							showSearch
							size='large'
							style={{ width: '100%' }}
							placeholder={`Search ${filteredTertiaries.length} ${labels.tertiary} options…`}
							value={builder.tertiaryKey || undefined}
							onChange={handleSelectTertiary}
							optionFilterProp='label'
							filterOption={(input, option) => String(option?.label ?? '').toLowerCase().includes(input.toLowerCase())}
							options={filteredTertiaries.map(t => ({ value: t.key, label: t.name }))}
						/>
					</Card>
					{renderOptionPreview(selectedTertiary, `Select a ${labels.tertiary} above to view specialization features.`)}

					{selectedTertiary?.talent_tree && selectedTertiary.talent_tree.length > 0 && (
						<Card
							size='small'
							title={`${selectedTertiary.name} — Interactive Talent Tree`}
							extra={
								<Tag color='blue'>
									{Object.keys(builder.purchasedTalents).length} Talents Purchased
								</Tag>
							}
						>
							<Typography.Text type='secondary' style={{ fontSize: 12 }}>
								Click any talent node below to purchase or refund it (XP updates automatically).
							</Typography.Text>
							<div className='talent-tree-grid'>
								{selectedTertiary.talent_tree.flatMap((row, rIdx) =>
									row.map((node, cIdx) => {
										const nid = `${builder.tertiaryKey}:${rIdx}:${cIdx}:${node.key}`;
										const purchased = Boolean(builder.purchasedTalents[nid]);
										return (
											<Tooltip key={nid} title={node.description || node.name} placement='top'>
												<button
													type='button'
													className={`talent-node ${purchased ? 'purchased' : ''}`}
													onClick={() => toggleTalentNode(node, rIdx, cIdx)}
												>
													<div className='tn-head'>
														<span className='tn-name'>
															{purchased ? <CheckOutlined style={{ marginRight: 4, color: '#1677ff' }} /> : null}
															{node.name}
														</span>
														<span className='tn-cost'>{node.cost} XP</span>
													</div>
													<div className='tn-desc'>{node.description || 'Specialization talent'}</div>
												</button>
											</Tooltip>
										);
									})
								)}
							</div>
						</Card>
					)}
				</>
			);
		}

		if (activeStep === 'quaternary') {
			return (
				<>
					<Card size='small' title={`Step 4 — Choose ${labels.quaternary}`}>
						<Select
							showSearch
							size='large'
							style={{ width: '100%' }}
							placeholder={`Search ${catalog?.quaternaries.length || 0} ${labels.quaternary} options…`}
							value={builder.quaternaryKey || undefined}
							onChange={handleSelectQuaternary}
							optionFilterProp='label'
							filterOption={(input, option) => String(option?.label ?? '').toLowerCase().includes(input.toLowerCase())}
							options={(catalog?.quaternaries || []).map(q => ({
								value: q.key,
								label: q.kind ? `${q.name} (${q.kind})` : q.name
							}))}
						/>
					</Card>
					{renderOptionPreview(selectedQuaternary, `Select a ${labels.quaternary} option above.`)}
				</>
			);
		}

		if (activeStep === 'stats') {
			return (
				<>
					<Card
						size='small'
						title={`Step 5 — ${'Characteristics & Attributes'}`}
						extra={
							sysId === 'sw-ffg' ? (
								<Space>
									<Typography.Text type='secondary' style={{ fontSize: 12 }}>Bonus/Earned XP:</Typography.Text>
									<InputNumber
										size='small'
										min={0}
										max={5000}
										step={5}
										value={builder.earnedXp}
										onChange={v => setBuilder(prev => ({ ...prev, earnedXp: Number(v || 0) }))}
										style={{ width: 84 }}
									/>
								</Space>
							) : (
								<Space>
									<Typography.Text type='secondary' style={{ fontSize: 12 }}>Level:</Typography.Text>
									<InputNumber
										size='small'
										min={1}
										max={20}
										value={builder.level}
										onChange={v => setBuilder(prev => ({ ...prev, level: Number(v || 1) }))}
										style={{ width: 70 }}
									/>
								</Space>
							)
						}
					>
						<div className='stat-stepper-grid'>
							{sys.characteristics.map(f => {
								const rawVal = stats[f.key] ?? f.defaultValue;
								const isNum = f.kind === 'number';
								const numVal = Number(rawVal || 0);
								const baseVal = Number(builder.speciesBaseStats[f.key] ?? 1);
								return (
									<div key={f.key} className='stat-box'>
										<div className='stat-label'>{f.label}</div>
										{isNum ? (
											<>
												<div className='stat-big'>{numVal}</div>
												{(sysId === 'dnd-5e' || sysId === 'shadowdark' || sysId === 'dolmenwood') && (
													<div className='stat-mod'>Mod {fmtMod(abilityMod(numVal))}</div>
												)}
												{sysId === 'sw-ffg' && (
													<div className='stat-mod'>
														Base {baseVal} {numVal > baseVal ? `(+${(numVal - baseVal)} raised)` : ''}
													</div>
												)}
												<Space size={6}>
													<Button
														size='small'
														icon={<MinusOutlined />}
														onClick={() => {
															const minV = sysId === 'sw-ffg' ? Math.max(1, baseVal) : sysId === 'avatar-legends' ? -2 : 1;
															setStats(prev => ({ ...prev, [f.key]: Math.max(minV, numVal - 1) }));
														}}
													/>
													<Button
														size='small'
														icon={<PlusOutlined />}
														onClick={() => {
															const maxV = sysId === 'sw-ffg' ? 6 : sysId === 'avatar-legends' ? 3 : 24;
															setStats(prev => ({ ...prev, [f.key]: Math.min(maxV, numVal + 1) }));
														}}
													/>
												</Space>
											</>
										) : (
											<Input
												value={String(rawVal)}
												onChange={e => setStats(prev => ({ ...prev, [f.key]: e.target.value }))}
												style={{ textAlign: 'center', fontWeight: 700 }}
											/>
										)}
									</div>
								);
							})}
						</div>
					</Card>

					<Card size='small' title='Vitals & Derived Resources'>
						<Row gutter={[ 12, 12 ]}>
							{sys.resources.map(f => {
								let displayVal = resources[f.key] ?? f.defaultValue;
								if (sysId === 'sw-ffg') {
									if (f.key === 'soak') displayVal = derived.soak;
									if (f.key === 'wound_threshold') displayVal = derived.woundThreshold;
									if (f.key === 'strain_threshold') displayVal = derived.strainThreshold;
								}
								return (
									<Col xs={12} sm={8} md={6} key={f.key}>
										<Typography.Text type='secondary' style={{ fontSize: 12 }}>{f.label}</Typography.Text>
										<InputNumber
											style={{ width: '100%', marginTop: 4 }}
											value={Number(displayVal)}
											onChange={v => setResources(prev => ({ ...prev, [f.key]: v ?? 0 }))}
										/>
									</Col>
								);
							})}
						</Row>

						{sysId === 'avatar-legends' && (
							<div style={{ marginTop: 16, display: 'flex', flexDirection: 'column', gap: 12 }}>
								<div>
									<Typography.Text strong>Balance Track ({selectedPrimary?.principles?.join(' ⟷ ') || 'Principle A ⟷ Principle B'}):</Typography.Text>
									<div style={{ marginTop: 8 }}>
										<Segmented
											value={builder.balanceTrack}
											onChange={v => setBuilder(prev => ({ ...prev, balanceTrack: Number(v) }))}
											options={[ -3, -2, -1, 0, 1, 2, 3 ].map(n => ({ label: n > 0 ? `+${n}` : `${n}`, value: n }))}
										/>
									</div>
								</div>
								<div>
									<Typography.Text strong>Conditions:</Typography.Text>
									<div style={{ marginTop: 6 }}>
										<Checkbox.Group
											options={AVATAR_CONDITIONS}
											value={builder.conditions}
											onChange={vals => setBuilder(prev => ({ ...prev, conditions: vals as string[] }))}
										/>
									</div>
								</div>
							</div>
						)}
					</Card>
				</>
			);
		}

		if (activeStep === 'skills') {
			const skills = (catalog?.skills || []).filter(s => {
				if (showOnlyTrained && !(builder.skillRanks[s.key] > 0) && !effectiveCareerSkillSet.has(s.key.toUpperCase())) {
					return false;
				}
				if (skillSearch.trim()) {
					const q = skillSearch.toLowerCase();
					return s.name.toLowerCase().includes(q) || s.characteristic.toLowerCase().includes(q);
				}
				return true;
			});

			return (
				<Card
					size='small'
					title={`Step 6 — ${sysId === 'avatar-legends' ? 'Moves & Skills' : 'Skills'} (${skills.length})`}
					extra={
						<Space size={8}>
							<Input
								size='small'
								prefix={<SearchOutlined />}
								placeholder='Filter skills…'
								value={skillSearch}
								onChange={e => setSkillSearch(e.target.value)}
								style={{ width: 170 }}
								allowClear
							/>
							<Checkbox checked={showOnlyTrained} onChange={e => setShowOnlyTrained(e.target.checked)}>
								Career / Trained
							</Checkbox>
						</Space>
					}
				>
					<table className='skills-table'>
						<thead>
							<tr>
								<th>Skill</th>
								<th>Stat</th>
								{sysId === 'sw-ffg' && <th>Career</th>}
								<th>Rank</th>
								<th>Pool / Mod</th>
								<th style={{ width: 80 }}>Roll</th>
							</tr>
						</thead>
						<tbody>
							{skills.map(sk => {
								const rank = builder.skillRanks[sk.key] || 0;
								const isCar = effectiveCareerSkillSet.has(sk.key.toUpperCase());
								const cVal = Number(stats[sk.characteristic.toLowerCase()] ?? (sysId === 'sw-ffg' ? 2 : 10));
								const pool = swFfgPool(cVal, rank);
								const mod5e = abilityMod(cVal) + (rank >= 2 ? derived.profBonus * 2 : rank === 1 ? derived.profBonus : 0);

								return (
									<tr key={sk.key}>
										<td>
											<Tooltip title={sk.description || sk.name}>
												<span style={{ fontWeight: rank > 0 || isCar ? 700 : 500 }}>{sk.name}</span>
											</Tooltip>
											{sk.category && <Tag style={{ marginLeft: 6, fontSize: 10 }}>{sk.category}</Tag>}
										</td>
										<td style={{ textTransform: 'capitalize', color: '#64748b' }}>{sk.characteristic}</td>
										{sysId === 'sw-ffg' && (
											<td>
												<Checkbox checked={isCar} onChange={() => toggleCareerSkill(sk.key)} />
											</td>
										)}
										<td>
											<Space size={4}>
												<Button size='small' icon={<MinusOutlined />} disabled={rank <= 0} onClick={() => adjustSkillRank(sk.key, -1)} />
												<span style={{ minWidth: 18, textAlign: 'center', fontWeight: 700, display: 'inline-block' }}>{rank}</span>
												<Button size='small' icon={<PlusOutlined />} onClick={() => adjustSkillRank(sk.key, 1)} />
											</Space>
										</td>
										<td>
											{sysId === 'sw-ffg' ? (
												<span className='dice-pill'>
													{pool.yellow > 0 && <span className='die-y'>{pool.yellow}Y</span>}
													{pool.green > 0 && <span className='die-g'>{pool.green}G</span>}
													{pool.yellow === 0 && pool.green === 0 && <span>0</span>}
												</span>
											) : sysId === 'dnd-5e' || sysId === 'shadowdark' || sysId === 'dolmenwood' ? (
												<span className='dice-pill'>{fmtMod(mod5e)}</span>
											) : sysId === 'avatar-legends' ? (
												<span className='dice-pill'>2d6 {fmtMod(Number(stats[sk.characteristic.toLowerCase()] ?? 0))}</span>
											) : (
												<span className='dice-pill'>{Math.max(2, 3 + rank)}D</span>
											)}
										</td>
										<td>
											<Button size='small' icon={<ThunderboltOutlined />} onClick={() => handleRollSkill(sk)}>
												Roll
											</Button>
										</td>
									</tr>
								);
							})}
						</tbody>
					</table>
				</Card>
			);
		}

		if (activeStep === 'gear') {
			return (
				<Row gutter={[ 14, 14 ]}>
					<Col xs={24} lg={10}>
						<Card size='small' title={`Added to Character (${builder.items.length})`}>
							{builder.items.length === 0 ? (
								<Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description='Search the compendium on the right and click Add.' />
							) : (
								<div className='compendium-item-list'>
									{builder.items.map(it => (
										<div key={it.id} className='comp-item'>
											<div className='ci-info'>
												<div className='ci-title'>
													{it.name} {it.qty && it.qty > 1 ? <Tag>x{it.qty}</Tag> : null}
												</div>
												<Space size={4} wrap style={{ marginTop: 4 }}>
													<Tag color='blue'>{it.category}</Tag>
													{it.stats && Object.entries(it.stats).slice(0, 4).map(([ k, v ]) => (
														v !== '' && v !== null && v !== undefined ? <Tag key={k}>{k}: {String(v)}</Tag> : null
													))}
												</Space>
												{it.summary && <div className='ci-summary'>{it.summary.slice(0, 160)}</div>}
											</div>
											<Space direction='vertical' size={4} align='end'>
												<Checkbox checked={Boolean(it.equipped)} onChange={() => toggleEquipItem(it.id)}>
													Equip
												</Checkbox>
												<Button size='small' danger type='text' icon={<DeleteOutlined />} onClick={() => removeItemFromSheet(it.id)} />
											</Space>
										</div>
									))}
								</div>
							)}
						</Card>
					</Col>
					<Col xs={24} lg={14}>
						<Card size='small' title='Compendium Picker'>
							<Tabs
								size='small'
								activeKey={itemTab}
								onChange={k => {
									setItemTab(k);
									setItemQuery('');
								}}
								items={(catalog?.item_categories || []).map(c => ({ key: c.id, label: c.label }))}
							/>
							<Input
								prefix={<SearchOutlined />}
								placeholder='Search weapons, armor, spells, talents, gear…'
								value={itemQuery}
								onChange={e => setItemQuery(e.target.value)}
								allowClear
								style={{ marginBottom: 10 }}
							/>
							{pickerLoading ? (
								<div style={{ textAlign: 'center', padding: 24 }}><Spin /></div>
							) : pickerItems.length === 0 ? (
								<Empty description='No matching compendium items found.' />
							) : (
								<div className='compendium-item-list'>
									{pickerItems.map(it => (
										<div key={it.id} className='comp-item'>
											<div className='ci-info'>
												<div className='ci-title'>{it.name}</div>
												{it.stats && (
													<Space size={4} wrap style={{ marginTop: 4 }}>
														{Object.entries(it.stats).slice(0, 5).map(([ k, v ]) => (
															v !== '' && v !== null && v !== undefined ? <Tag key={k} color='geekblue'>{k}: {String(v)}</Tag> : null
														))}
													</Space>
												)}
												{it.summary && <div className='ci-summary'>{it.summary.slice(0, 200)}</div>}
											</div>
											<Button size='small' type='primary' icon={<PlusOutlined />} onClick={() => addItemToSheet(it)}>
												Add
											</Button>
										</div>
									))}
								</div>
							)}
						</Card>
					</Col>
				</Row>
			);
		}

		// Step 8: Identity & Notes
		return (
			<Card size='small' title='Step 8 — Character Details, Backstory & Session Notes'>
				<Row gutter={[ 12, 12 ]}>
					<Col xs={24} md={12}>
						<Typography.Text strong>Character Name</Typography.Text>
						<Input value={name} onChange={e => setName(e.target.value)} style={{ marginTop: 4 }} />
					</Col>
					<Col xs={24} md={12}>
						<Typography.Text strong>Player Name</Typography.Text>
						<Input value={playerName} onChange={e => setPlayerName(e.target.value)} style={{ marginTop: 4 }} />
					</Col>
					<Col xs={24}>
						<Typography.Text strong>Background, Obligation / Bonds & Session Notes</Typography.Text>
						<Input.TextArea
							rows={8}
							value={notesText}
							onChange={e => setNotesText(e.target.value)}
							placeholder='Write character backstory, obligation/duty details, bonds, or session notes…'
							style={{ marginTop: 4 }}
						/>
					</Col>
				</Row>
			</Card>
		);
	};

	const renderPlaySheet = () => {
		const purchasedList = Object.entries(builder.purchasedTalents);
		const equippedWeapons = builder.items.filter(i => i.category === 'weapon' || i.category === 'weapons');
		const trainedSkills = (catalog?.skills || []).filter(
			s => (builder.skillRanks[s.key] || 0) > 0 || effectiveCareerSkillSet.has(s.key.toUpperCase())
		);
		const displaySkills = trainedSkills.length > 0 ? trainedSkills : (catalog?.skills || []).slice(0, 12);

		return (
			<div className='play-sheet-grid'>
				<Row gutter={[ 14, 14 ]}>
					<Col xs={24} lg={14}>
						<Card size='small' title={'Characteristics & Attributes'}>
							<div className='stat-stepper-grid'>
								{sys.characteristics.map(f => {
									const val = stats[f.key] ?? f.defaultValue;
									return (
										<div key={f.key} className='stat-box'>
											<div className='stat-label'>{f.label}</div>
											<div className='stat-big'>{String(val)}</div>
											{(sysId === 'dnd-5e' || sysId === 'shadowdark' || sysId === 'dolmenwood') && (
												<div className='stat-mod'>{fmtMod(abilityMod(Number(val)))}</div>
											)}
										</div>
									);
								})}
							</div>
						</Card>
					</Col>
					<Col xs={24} lg={10}>
						<Card size='small' title='Live Vitals & Trackers'>
							<Row gutter={[ 10, 10 ]}>
								{sys.resources.map(f => {
									let val = Number(resources[f.key] ?? f.defaultValue);
									if (sysId === 'sw-ffg') {
										if (f.key === 'soak') val = derived.soak;
										if (f.key === 'wound_threshold') val = derived.woundThreshold;
										if (f.key === 'strain_threshold') val = derived.strainThreshold;
									}
									return (
										<Col xs={12} key={f.key}>
											<div style={{ border: '1px solid #e5e7eb', borderRadius: 8, padding: '8px 10px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
												<div>
													<div style={{ fontSize: 11, color: '#64748b', textTransform: 'uppercase' }}>{f.label}</div>
													<div style={{ fontSize: 20, fontWeight: 800 }}>{val}</div>
												</div>
												<Space size={4}>
													<Button size='small' icon={<MinusOutlined />} onClick={() => setResources(prev => ({ ...prev, [f.key]: Math.max(0, val - 1) }))} />
													<Button size='small' icon={<PlusOutlined />} onClick={() => setResources(prev => ({ ...prev, [f.key]: val + 1 }))} />
												</Space>
											</div>
										</Col>
									);
								})}
							</Row>
						</Card>
					</Col>
				</Row>

				<Row gutter={[ 14, 14 ]}>
					<Col xs={24} lg={13}>
						<Card size='small' title={`Skills & Moves (${displaySkills.length})`}>
							<table className='skills-table'>
								<thead>
									<tr>
										<th>Skill</th>
										<th>Rank</th>
										<th>Pool / Mod</th>
										<th style={{ width: 80 }}>Roll</th>
									</tr>
								</thead>
								<tbody>
									{displaySkills.map(sk => {
										const rank = builder.skillRanks[sk.key] || 0;
										const cVal = Number(stats[sk.characteristic.toLowerCase()] ?? 2);
										const pool = swFfgPool(cVal, rank);
										const mod5e = abilityMod(cVal) + (rank >= 2 ? derived.profBonus * 2 : rank === 1 ? derived.profBonus : 0);
										return (
											<tr key={sk.key}>
												<td style={{ fontWeight: 600 }}>{sk.name}</td>
												<td>{rank}</td>
												<td>
													{sysId === 'sw-ffg' ? (
														<span className='dice-pill'>
															{pool.yellow > 0 && <span className='die-y'>{pool.yellow}Y</span>}
															{pool.green > 0 && <span className='die-g'>{pool.green}G</span>}
														</span>
													) : (
														<span className='dice-pill'>{fmtMod(mod5e)}</span>
													)}
												</td>
												<td>
													<Button size='small' icon={<ThunderboltOutlined />} onClick={() => handleRollSkill(sk)}>Roll</Button>
												</td>
											</tr>
										);
									})}
								</tbody>
							</table>
						</Card>
					</Col>

					<Col xs={24} lg={11}>
						<Space direction='vertical' size={14} style={{ width: '100%' }}>
							<Card size='small' title={`Weapons & Equipment (${builder.items.length})`}>
								{builder.items.length === 0 ? (
									<Typography.Text type='secondary'>No items added yet — switch to Builder → Weapons & Gear.</Typography.Text>
								) : (
									<div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
										{(equippedWeapons.length > 0 ? builder.items : builder.items).map(it => (
											<div key={it.id} style={{ border: '1px solid #e5e7eb', borderRadius: 6, padding: '8px 10px' }}>
												<div style={{ fontWeight: 700, fontSize: 13 }}>
													{it.name} {it.equipped ? <Tag color='green'>Equipped</Tag> : null}
												</div>
												{it.stats && (
													<Space size={4} wrap style={{ marginTop: 4 }}>
														{Object.entries(it.stats).slice(0, 5).map(([ k, v ]) => (
															v !== '' && v !== null && v !== undefined ? <Tag key={k}>{k}: {String(v)}</Tag> : null
														))}
													</Space>
												)}
											</div>
										))}
									</div>
								)}
							</Card>

							<Card size='small' title={`Talents & Features (${purchasedList.length})`}>
								{purchasedList.length === 0 ? (
									<Typography.Text type='secondary'>No talents purchased yet — open Builder → {labels.tertiary}.</Typography.Text>
								) : (
									<div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
										{purchasedList.map(([ id, t ]) => (
											<div key={id} style={{ border: '1px solid #e5e7eb', borderRadius: 6, padding: '8px 10px' }}>
												<div style={{ fontWeight: 700, fontSize: 13 }}>
													{t.name} <Tag color='blue'>{t.cost} XP</Tag>
												</div>
												<div style={{ fontSize: 12, color: '#4b5563', marginTop: 2 }}>{t.description}</div>
											</div>
										))}
									</div>
								)}
							</Card>
						</Space>
					</Col>
				</Row>
			</div>
		);
	};

	return (
		<ErrorBoundary>
			<div className='guided-builder-page'>
				<AppHeader subheader={`${sys.shortName} Character Builder`} showDirectory={props.showDirectory}>
					<Button icon={<ArrowLeftOutlined />} onClick={() => navigate(`/campaign/${campaignId}`)}>
						Campaign
					</Button>
					<Segmented
						value={mode}
						onChange={v => setMode(v as 'builder' | 'play')}
						options={[
							{ label: 'Builder', value: 'builder' },
							{ label: 'Play Sheet', value: 'play' }
						]}
					/>
					<Button icon={<ThunderboltOutlined />} onClick={handleQuickRoll}>
						Roll
					</Button>
					<Button type='primary' icon={<SaveOutlined />} loading={saving} onClick={handleSave}>
						Save Sheet
					</Button>
					<Button danger icon={<DeleteOutlined />} onClick={handleDelete} />
				</AppHeader>

				<div className='builder-summary-bar'>
					<div className='identity-left'>
						<Input
							value={name}
							onChange={e => setName(e.target.value)}
							style={{ fontSize: 17, fontWeight: 700, width: 220 }}
							placeholder='Character Name'
						/>
						<Tag color={sys.color} style={{ fontSize: 12, padding: '2px 10px' }}>{sys.name}</Tag>
						{selectedPrimary && <Tag>{selectedPrimary.name}</Tag>}
						{selectedSecondary && <Tag color='geekblue'>{selectedSecondary.name}</Tag>}
						{selectedTertiary && <Tag color='purple'>{selectedTertiary.name}</Tag>}
					</div>

					<div className='vitals-pills'>
						{sysId === 'sw-ffg' ? (
							<>
								<span className={`vital-pill ${derived.availableXp >= 0 ? 'xp-ok' : 'xp-over'}`}>
									XP: {derived.availableXp} / {derived.totalXp} avail
								</span>
								<span className='vital-pill'>Soak {derived.soak}</span>
								<span className='vital-pill'>Wounds {resources.wounds ?? 0}/{derived.woundThreshold}</span>
								<span className='vital-pill'>Strain {resources.strain ?? 0}/{derived.strainThreshold}</span>
							</>
						) : (
							<>
								<span className='vital-pill'>Lv {builder.level}</span>
								{(sysId === 'dnd-5e' || sysId === 'shadowdark' || sysId === 'dolmenwood') && (
									<>
										<span className='vital-pill'>Prof +{derived.profBonus}</span>
										<span className='vital-pill'>AC {derived.ac}</span>
									</>
								)}
							</>
						)}
					</div>
				</div>

				<div style={{ flex: 1, overflowY: 'auto' }}>
					<div style={{ maxWidth: 1480, margin: '0 auto', padding: '10px 20px 0' }}>
						{errorBanner && <Alert type='error' message={errorBanner} showIcon closable onClose={() => setErrorBanner('')} style={{ marginBottom: 8 }} />}
						{savedNotice && <Alert type='success' message={savedNotice} showIcon closable onClose={() => setSavedNotice('')} style={{ marginBottom: 8 }} />}
						{lastRoll && <Alert type='info' message={`Latest Roll — ${lastRoll}`} showIcon closable onClose={() => setLastRoll('')} style={{ marginBottom: 8 }} />}
					</div>

					{mode === 'builder' ? (
						<div className='builder-layout'>
							<div className='builder-stepper'>
								{steps.map((st, idx) => (
									<button
										key={st.id}
										type='button'
										className={`step-item ${activeStep === st.id ? 'active' : ''}`}
										onClick={() => setActiveStep(st.id)}
									>
										<div className='step-main'>
											<span className='step-title'>{st.title}</span>
											<span className='step-sub'>{st.sub}</span>
										</div>
										<span className={`step-num ${st.done ? 'done' : ''}`}>
											{st.done ? <CheckCircleFilled /> : idx + 1}
										</span>
									</button>
								))}
							</div>

							<div className='builder-workspace'>
								{renderBuilderWorkspace()}
							</div>
						</div>
					) : (
						renderPlaySheet()
					)}
				</div>

				<AppFooter
					page='heroes'
					highlightAbout={props.highlightAbout}
					showReference={props.showReference}
					showRoll={props.showRoll}
					showAbout={props.showAbout}
				/>
			</div>
		</ErrorBoundary>
	);
};
