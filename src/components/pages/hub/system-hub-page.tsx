import { BookOutlined, CompassOutlined, PlusOutlined, SearchOutlined, TeamOutlined, UploadOutlined } from '@ant-design/icons';
import { Badge, Button, Card, Empty, Flex, Input, Modal, Segmented, Space, Spin, Tag, Typography, message } from 'antd';
import { HUB_SYSTEMS, SystemId, buildDefaultUniversalSheet, getSystemDef } from '../../../models/hub-systems.ts';
import { CompendiumEntry, HubApi, HubCampaign, HubCharacter } from '../../../utils/hub-api.ts';
import { AppFooter } from '../../panels/app-footer/app-footer.tsx';
import { AppHeader } from '../../panels/app-header/app-header.tsx';
import { ErrorBoundary } from '../../controls/error-boundary/error-boundary.tsx';
import { HeaderText } from '../../controls/header-text/header-text.tsx';
import { Hero } from '../../../models/hero.ts';
import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router';

import './system-hub-page.scss';

interface Props {
	heroes: Hero[];
	createHero: (folder: string) => void;
	highlightAbout: boolean;
	showDirectory: () => void;
	showAbout: () => void;
	showRoll: () => void;
	showReference: () => void;
}

export const SystemHubPage = (props: Props) => {
	const navigate = useNavigate();
	const [ activeSystem, setActiveSystem ] = useState<SystemId>('draw-steel');
	const [ activeTab, setActiveTab ] = useState<'pool' | 'campaigns' | 'compendium'>('pool');
	const [ campaigns, setCampaigns ] = useState<HubCampaign[]>([]);
	const [ systemChars, setSystemChars ] = useState<HubCharacter[]>([]);
	const [ loading, setLoading ] = useState(false);
	const [ poolSearch, setPoolSearch ] = useState('');
	const [ compendiumQuery, setCompendiumQuery ] = useState('');
	const [ compendiumResults, setCompendiumResults ] = useState<CompendiumEntry[]>([]);
	const [ compendiumTotals, setCompendiumTotals ] = useState<Record<string, number>>({});
	const [ newCharModal, setNewCharModal ] = useState(false);
	const [ newCharName, setNewCharName ] = useState('');
	const [ newCharPlayer, setNewCharPlayer ] = useState('Owen');
	const [ newCampModal, setNewCampModal ] = useState(false);
	const [ newCampName, setNewCampName ] = useState('');
	const [ newCampDesc, setNewCampDesc ] = useState('');
	const fileInputRef = useRef<HTMLInputElement | null>(null);

	const sysDef = useMemo(() => getSystemDef(activeSystem), [ activeSystem ]);

	const refreshSystemData = async (sys: SystemId) => {
		setLoading(true);
		try {
			const camps = await HubApi.listCampaigns(sys);
			setCampaigns(camps);
			if (sys !== 'draw-steel') {
				const allChars: HubCharacter[] = [];
				for (const c of camps) {
					const list = await HubApi.listCharacters(c.id).catch(() => []);
					allChars.push(...list);
				}
				setSystemChars(allChars);
			}
		} catch (e) {
			console.warn('[system-hub] failed to load system data', e);
		} finally {
			setLoading(false);
		}
	};

	useEffect(() => {
		refreshSystemData(activeSystem);
		setCompendiumResults([]);
	}, [ activeSystem ]);

	useEffect(() => {
		HubApi.getCompendiumStats().then(s => setCompendiumTotals(s.totals || {})).catch(() => {});
	}, []);

	const filteredDrawSteelHeroes = useMemo(() => {
		const q = poolSearch.trim().toLowerCase();
		const list = props.heroes.filter(h => {
			if (!q) return true;
			return (
				(h.name || '').toLowerCase().includes(q)
				|| (h.folder || '').toLowerCase().includes(q)
				|| (h.class?.name || '').toLowerCase().includes(q)
				|| (h.ancestry?.name || '').toLowerCase().includes(q)
			);
		});
		// Sort full native sheets (with class/ancestry) first, then alphabetical
		return [ ...list ].sort((a, b) => {
			const aNative = a.class ? 0 : 1;
			const bNative = b.class ? 0 : 1;
			if (aNative !== bNative) return aNative - bNative;
			return (a.name || '').localeCompare(b.name || '');
		});
	}, [ props.heroes, poolSearch ]);

	const filteredSystemChars = useMemo(() => {
		const q = poolSearch.trim().toLowerCase();
		return systemChars.filter(c => !q || c.name.toLowerCase().includes(q) || (c.player_name || '').toLowerCase().includes(q));
	}, [ systemChars, poolSearch ]);

	const handleCreateUniversalCharacter = async () => {
		if (!newCharName.trim()) {
			message.warning('Enter a character name first.');
			return;
		}
		try {
			let targetCamp = campaigns[0];
			if (!targetCamp) {
				targetCamp = await HubApi.createCampaign({
					name: `${sysDef.name} — Character Pool`,
					system_id: activeSystem,
					description: `Default ${sysDef.name} campaign & character pool`
				});
			}
			const sheet = buildDefaultUniversalSheet(activeSystem);
			const created = await HubApi.createCharacter(targetCamp.id, {
				name: newCharName.trim(),
				player_name: newCharPlayer.trim() || 'Owen',
				summary_json: { system_id: activeSystem },
				sheet_json: sheet
			});
			setNewCharModal(false);
			setNewCharName('');
			navigate(`/sheet/${encodeURIComponent(targetCamp.id)}/${encodeURIComponent(created.id)}`);
		} catch (e) {
			message.error(`Could not create character: ${String(e)}`);
		}
	};

	const handleCreateCampaign = async () => {
		if (!newCampName.trim()) {
			message.warning('Enter a campaign name first.');
			return;
		}
		try {
			const created = await HubApi.createCampaign({
				name: newCampName.trim(),
				system_id: activeSystem,
				description: newCampDesc.trim() || `${sysDef.name} campaign`
			});
			setNewCampModal(false);
			setNewCampName('');
			setNewCampDesc('');
			navigate(`/campaign/${encodeURIComponent(created.id)}`);
		} catch (e) {
			message.error(`Could not create campaign: ${String(e)}`);
		}
	};

	const handleCompendiumSearch = async () => {
		if (!compendiumQuery.trim()) return;
		setLoading(true);
		try {
			const res = await HubApi.searchCompendium(compendiumQuery.trim(), activeSystem, 30);
			setCompendiumResults(res.results || res.entries || []);
		} catch (e) {
			message.error(`Search failed: ${String(e)}`);
		} finally {
			setLoading(false);
		}
	};

	return (
		<ErrorBoundary>
			<div className='system-hub-page'>
				<AppHeader showDirectory={props.showDirectory}>
					<Button icon={<TeamOutlined />} onClick={() => navigate('/hero')}>Draw Steel Heroes</Button>
					<Button icon={<BookOutlined />} onClick={() => navigate('/library/ancestry')}>Library</Button>
					<Button icon={<CompassOutlined />} onClick={() => navigate('/session/director')}>Director Session</Button>
				</AppHeader>
				<div className='system-hub-content'>
					<div className='system-hub-inner'>
						<div className='system-selector-bar'>
							{HUB_SYSTEMS.map(sys => (
								<Button
									key={sys.id}
									type={activeSystem === sys.id ? 'primary' : 'default'}
									style={activeSystem === sys.id ? { backgroundColor: sys.color, borderColor: sys.color } : undefined}
									onClick={() => setActiveSystem(sys.id)}
								>
									{sys.shortName}
								</Button>
							))}
						</div>

						<div className='system-banner' style={{ borderLeft: `4px solid ${sysDef.color}` }}>
							<div>
								<HeaderText level={1}>{sysDef.name}</HeaderText>
								<Typography.Text type='secondary'>{sysDef.tagline}</Typography.Text>
							</div>
							<Space wrap>
								<Tag color={sysDef.color}>{sysDef.diceLabel}</Tag>
								<Tag>{(compendiumTotals[activeSystem] || 0).toLocaleString()} compendium entries</Tag>
								{activeSystem === 'draw-steel' ? (
									<Button type='primary' icon={<PlusOutlined />} onClick={() => props.createHero('The Sovereign Vanguard')}>
										New Draw Steel Hero
									</Button>
								) : (
									<Button type='primary' icon={<PlusOutlined />} onClick={() => setNewCharModal(true)}>
										New {sysDef.shortName} Character
									</Button>
								)}
								<input
									ref={fileInputRef}
									type='file'
									accept='.ds-hero,.json,.pdf,.xml'
									style={{ display: 'none' }}
									onChange={async e => {
										const f = e.target.files?.[0];
										if (!f) return;
										try {
											await HubApi.uploadSheet(activeSystem, f);
											message.success(`Imported ${f.name} into ${sysDef.name}`);
											refreshSystemData(activeSystem);
										} catch (err) {
											message.error(`Upload failed: ${String(err)}`);
										}
										e.target.value = '';
									}}
								/>
								<Button icon={<UploadOutlined />} onClick={() => fileInputRef.current?.click()}>Upload Sheet</Button>
								<Button icon={<PlusOutlined />} onClick={() => setNewCampModal(true)}>New Campaign</Button>
							</Space>
						</div>

						<Flex justify='space-between' align='center' wrap='wrap' gap={12}>
							<Segmented
								value={activeTab}
								onChange={v => setActiveTab(v as 'pool' | 'campaigns' | 'compendium')}
								options={[
									{ value: 'pool', label: `Character Pool (${activeSystem === 'draw-steel' ? props.heroes.length : systemChars.length})` },
									{ value: 'campaigns', label: `Campaigns (${campaigns.length})` },
									{ value: 'compendium', label: 'Compendium Search' }
								]}
							/>
							{activeTab === 'pool' && (
								<Input
									placeholder='Filter characters by name, class, campaign...'
									prefix={<SearchOutlined />}
									value={poolSearch}
									onChange={e => setPoolSearch(e.target.value)}
									style={{ maxWidth: 320 }}
									allowClear
								/>
							)}
						</Flex>

						{loading && <Spin />}

						{activeTab === 'pool' && activeSystem === 'draw-steel' && (
							<div className='hub-card-grid'>
								{filteredDrawSteelHeroes.map(hero => (
									<Card
										key={hero.id}
										size='small'
										hoverable
										className='hub-char-card'
										title={hero.name || 'Unnamed Hero'}
										extra={hero.class ? <Badge status='success' text={`Lv ${hero.class.level}`} /> : <Tag>PDF Sheet</Tag>}
										onClick={() => navigate(`/hero/view/${encodeURIComponent(hero.id)}`)}
									>
										<Space direction='vertical' size={4} style={{ width: '100%' }}>
											<Space wrap size={4}>
												{hero.ancestry && <Tag color='blue'>{hero.ancestry.name}</Tag>}
												{hero.class && <Tag color='geekblue'>{hero.class.name}</Tag>}
												{hero.career && <Tag>{hero.career.name}</Tag>}
											</Space>
											<Typography.Text type='secondary' style={{ fontSize: 12 }}>
												{hero.folder || 'Draw Steel Pool'}
											</Typography.Text>
										</Space>
									</Card>
								))}
							</div>
						)}

						{activeTab === 'pool' && activeSystem !== 'draw-steel' && (
							filteredSystemChars.length === 0 ? (
								<Empty description={`No ${sysDef.name} characters yet — create one to open the native sheet.`}>
									<Button type='primary' icon={<PlusOutlined />} onClick={() => setNewCharModal(true)}>
										Create {sysDef.shortName} Character
									</Button>
								</Empty>
							) : (
								<div className='hub-card-grid'>
									{filteredSystemChars.map(char => (
										<Card
											key={char.id}
											size='small'
											hoverable
											className='hub-char-card'
											title={char.name}
											extra={<Tag color={sysDef.color}>{sysDef.shortName}</Tag>}
											onClick={() => navigate(`/sheet/${encodeURIComponent(char.campaign_id)}/${encodeURIComponent(char.id)}`)}
										>
											<Typography.Text type='secondary'>Player: {char.player_name || 'Open'}</Typography.Text>
										</Card>
									))}
								</div>
							)
						)}

						{activeTab === 'campaigns' && (
							campaigns.length === 0 ? (
								<Empty description={`No ${sysDef.name} campaigns yet.`}>
									<Button type='primary' icon={<PlusOutlined />} onClick={() => setNewCampModal(true)}>Create Campaign</Button>
								</Empty>
							) : (
								<div className='hub-card-grid'>
									{campaigns.map(c => (
										<Card
											key={c.id}
											size='small'
											hoverable
											title={c.name}
											extra={<Tag color={sysDef.color}>{sysDef.shortName}</Tag>}
											onClick={() => navigate(`/campaign/${encodeURIComponent(c.id)}`)}
										>
											<Typography.Paragraph ellipsis={{ rows: 2 }} type='secondary' style={{ marginBottom: 8 }}>
												{c.description || 'Active campaign workspace'}
											</Typography.Paragraph>
											{c.invite_code && <Tag>Invite: {c.invite_code}</Tag>}
										</Card>
									))}
								</div>
							)
						)}

						{activeTab === 'compendium' && (
							<Space direction='vertical' style={{ width: '100%' }} size={12}>
								<Input.Search
									placeholder={`Search ${(compendiumTotals[activeSystem] || 0).toLocaleString()} ${sysDef.name} compendium entries...`}
									enterButton='Search'
									value={compendiumQuery}
									onChange={e => setCompendiumQuery(e.target.value)}
									onSearch={handleCompendiumSearch}
								/>
								<div className='hub-card-grid'>
									{compendiumResults.map(entry => (
										<Card key={entry.id} size='small' title={entry.name} extra={<Tag>{entry.category}</Tag>}>
											<Typography.Paragraph ellipsis={{ rows: 4 }} style={{ marginBottom: 0 }}>
												{entry.summary || entry.body_text || ''}
											</Typography.Paragraph>
										</Card>
									))}
								</div>
							</Space>
						)}
					</div>
				</div>
				<AppFooter page='welcome' highlightAbout={props.highlightAbout} showAbout={props.showAbout} showRoll={props.showRoll} showReference={props.showReference} />
			</div>

			<Modal
				title={`New ${sysDef.name} Character`}
				open={newCharModal}
				onCancel={() => setNewCharModal(false)}
				onOk={handleCreateUniversalCharacter}
				okText='Create & Open Sheet'
			>
				<Space direction='vertical' style={{ width: '100%' }}>
					<Input placeholder='Character Name' value={newCharName} onChange={e => setNewCharName(e.target.value)} />
					<Input placeholder='Player Name' value={newCharPlayer} onChange={e => setNewCharPlayer(e.target.value)} />
				</Space>
			</Modal>

			<Modal
				title={`New ${sysDef.name} Campaign`}
				open={newCampModal}
				onCancel={() => setNewCampModal(false)}
				onOk={handleCreateCampaign}
				okText='Create Campaign'
			>
				<Space direction='vertical' style={{ width: '100%' }}>
					<Input placeholder='Campaign Name' value={newCampName} onChange={e => setNewCampName(e.target.value)} />
					<Input.TextArea rows={3} placeholder='Pitch / Notes' value={newCampDesc} onChange={e => setNewCampDesc(e.target.value)} />
				</Space>
			</Modal>
		</ErrorBoundary>
	);
};
