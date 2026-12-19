import { ArrowLeftOutlined, CalendarOutlined, CloudSyncOutlined, PlusOutlined, ThunderboltOutlined } from '@ant-design/icons';
import { Button, Card, Col, Input, InputNumber, Progress, Row, Space, Spin, Switch, Tabs, Tag, Typography, message } from 'antd';
import { getSystemDef } from '../../../models/hub-systems.ts';
import { HubApi, HubCampaign, HubCharacter, HubClock, HubCombatant, HubLedgerEntry, HubLore, HubRoll } from '../../../utils/hub-api.ts';
import { AppFooter } from '../../panels/app-footer/app-footer.tsx';
import { AppHeader } from '../../panels/app-header/app-header.tsx';
import { ErrorBoundary } from '../../controls/error-boundary/error-boundary.tsx';
import { HeaderText } from '../../controls/header-text/header-text.tsx';
import { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router';

interface Props {
	highlightAbout: boolean;
	showDirectory: () => void;
	showAbout: () => void;
	showRoll: () => void;
	showReference: () => void;
}

export const CampaignStudioPage = (props: Props) => {
	const { campaignId } = useParams<{ campaignId: string }>();
	const navigate = useNavigate();
	const [ loading, setLoading ] = useState(true);
	const [ campaign, setCampaign ] = useState<HubCampaign | null>(null);
	const [ chars, setChars ] = useState<HubCharacter[]>([]);
	const [ rolls, setRolls ] = useState<HubRoll[]>([]);
	const [ clocks, setClocks ] = useState<HubClock[]>([]);
	const [ ledger, setLedger ] = useState<HubLedgerEntry[]>([]);
	const [ activeEncounterId, setActiveEncounterId ] = useState<string>('');
	const [ combatants, setCombatants ] = useState<HubCombatant[]>([]);
	const [ lore, setLore ] = useState<HubLore[]>([]);

	// Form inputs
	const [ rollExpr, setRollExpr ] = useState('');
	const [ gmSecret, setGmSecret ] = useState(false);
	const [ clockName, setClockName ] = useState('');
	const [ clockSegs, setClockSegs ] = useState(6);
	const [ itemName, setItemName ] = useState('');
	const [ itemCoins, setItemCoins ] = useState(0);
	const [ combName, setCombName ] = useState('');
	const [ combInit, setCombInit ] = useState(10);
	const [ combHp, setCombHp ] = useState(20);
	const [ loreTitle, setLoreTitle ] = useState('');
	const [ loreBody, setLoreBody ] = useState('');
	const [ loreGmOnly, setLoreGmOnly ] = useState(false);

	const loadAll = async () => {
		if (!campaignId) return;
		setLoading(true);
		try {
			const [ c, ch, rl, cl, lg, cb, lr ] = await Promise.all([
				HubApi.getCampaign(campaignId),
				HubApi.listCharacters(campaignId).catch(() => []),
				HubApi.listRolls(campaignId).catch(() => []),
				HubApi.listClocks(campaignId).catch(() => []),
				HubApi.listLedger(campaignId).catch(() => []),
				HubApi.listEncounters(campaignId).catch(() => []),
				HubApi.listLore(campaignId).catch(() => [])
			]);
			setCampaign(c);
			setChars(Array.isArray(ch) ? ch : []);
			setRolls(Array.isArray(rl) ? rl : []);
			setClocks(Array.isArray(cl) ? cl : []);
			setLedger(Array.isArray(lg) ? lg : ((lg as { entries?: HubLedgerEntry[]; items?: HubLedgerEntry[] })?.entries || (lg as { items?: HubLedgerEntry[] })?.items || []));
			const encList = Array.isArray(cb) ? cb : [];
			setActiveEncounterId(encList[0]?.id || '');
			setCombatants(encList[0]?.combatants || []);
			setLore(Array.isArray(lr) ? lr : []);
			if (!rollExpr) {
				setRollExpr(getSystemDef(c.system_id).defaultRollExpr);
			}
		} finally {
			setLoading(false);
		}
	};

	useEffect(() => { loadAll(); }, [ campaignId ]);

	const sysDef = getSystemDef(campaign?.system_id || 'draw-steel');

	return (
		<ErrorBoundary>
			<div className='system-hub-page'>
				<AppHeader showDirectory={props.showDirectory}>
					<Button icon={<ArrowLeftOutlined />} onClick={() => navigate('/')}>Back to Hub</Button>
					{campaignId && (
						<Button icon={<CalendarOutlined />} href={`/api/campaigns/${encodeURIComponent(campaignId)}/calendar.ics`} target='_blank'>
							Subscribe .ics
						</Button>
					)}
					<Button
						icon={<CloudSyncOutlined />}
						onClick={async () => {
							if (!campaignId) return;
							await HubApi.syncObsidian(campaignId);
							message.success('Synced campaign lore to Obsidian.');
						}}
					>
						Sync Obsidian
					</Button>
				</AppHeader>
				<div className='system-hub-content'>
					<div className='system-hub-inner'>
						{loading ? <Spin /> : !campaign ? <Typography.Text>Campaign not found.</Typography.Text> : (
							<>
								<div className='system-banner' style={{ borderLeft: `4px solid ${sysDef.color}` }}>
									<div>
										<HeaderText level={1}>{campaign.name}</HeaderText>
										<Typography.Text type='secondary'>{campaign.description}</Typography.Text>
									</div>
									<Space>
										<Tag color={sysDef.color}>{sysDef.name}</Tag>
										{campaign.invite_code && <Tag>Invite: {campaign.invite_code}</Tag>}
									</Space>
								</div>

								<Tabs
									items={[
										{
											key: 'roster',
											label: `Party Roster (${chars.length})`,
											children: (
												<div className='hub-card-grid'>
													{chars.map(c => (
														<Card
															key={c.id}
															size='small'
															hoverable
															title={c.name}
															onClick={() => campaign.system_id === 'draw-steel'
																? navigate(`/hero/view/${encodeURIComponent(c.id)}`)
																: navigate(`/sheet/${encodeURIComponent(campaign.id)}/${encodeURIComponent(c.id)}`)}
														>
															<Typography.Text type='secondary'>Player: {c.player_name || 'Open'}</Typography.Text>
														</Card>
													))}
												</div>
											)
										},
										{
											key: 'dice',
											label: `Dice & Tools (${rolls.length})`,
											children: (
												<Space direction='vertical' style={{ width: '100%' }}>
													<Space wrap>
														<Input value={rollExpr} onChange={e => setRollExpr(e.target.value)} style={{ width: 220 }} placeholder={sysDef.defaultRollExpr} />
														<Switch checked={gmSecret} onChange={setGmSecret} checkedChildren='GM Secret' unCheckedChildren='Public' />
														<Button
															type='primary'
															icon={<ThunderboltOutlined />}
															onClick={async () => {
																await HubApi.submitRoll(campaign.id, { expression: rollExpr, gm_secret: gmSecret });
																loadAll();
															}}
														>
															Roll {sysDef.diceLabel}
														</Button>
														{campaign.system_id === 'sw-ffg' && (
															<>
																<Button onClick={async () => { await HubApi.flipDestiny(campaign.id, 'light'); message.info('Flipped Light Side Destiny'); }}>Flip Light</Button>
																<Button onClick={async () => { await HubApi.flipDestiny(campaign.id, 'dark'); message.info('Flipped Dark Side Destiny'); }}>Flip Dark</Button>
															</>
														)}
														{campaign.system_id === 'shadowdark' && (
															<Button onClick={async () => { const t = await HubApi.updateTorch(campaign.id, 'light'); message.info(`Torch lit: ${JSON.stringify(t)}`); }}>Light 1h Torch</Button>
														)}
													</Space>
													{rolls.slice(0, 15).map(r => (
														<Card key={r.id} size='small'>
															<Space wrap>
																<Typography.Text strong>{r.roller_name || 'Table'}</Typography.Text>
																<Tag>{r.expression}</Tag>
																{r.gm_secret && <Tag color='purple'>GM Secret</Tag>}
																<Typography.Text code>{JSON.stringify(r.result_json)}</Typography.Text>
															</Space>
														</Card>
													))}
												</Space>
											)
										},
										{
											key: 'combat',
											label: `Combat (${combatants.length})`,
											children: (
												<Space direction='vertical' style={{ width: '100%' }}>
													<Space wrap>
														<Input placeholder='Combatant name' value={combName} onChange={e => setCombName(e.target.value)} style={{ width: 200 }} />
														<InputNumber addonBefore='Init' value={combInit} onChange={v => setCombInit(v ?? 0)} />
														<InputNumber addonBefore='HP' value={combHp} onChange={v => setCombHp(v ?? 1)} />
														<Button type='primary' icon={<PlusOutlined />} onClick={async () => {
															if (!combName.trim()) return;
															let encId = activeEncounterId;
															if (!encId) {
																const createdEnc = await HubApi.createEncounter(campaign.id, 'Active Encounter');
																encId = createdEnc.id;
															}
															await HubApi.addCombatant(campaign.id, encId, { name: combName.trim(), initiative: combInit, hp_max: combHp, hp_current: combHp });
															setCombName('');
															loadAll();
														}}>Add</Button>
													</Space>
													<Row gutter={[ 10, 10 ]}>
														{combatants.map(cb => (
															<Col xs={24} sm={12} md={8} key={cb.id}>
																<Card size='small' title={cb.name} extra={<Tag color='volcano'>Init {cb.initiative}</Tag>}>
																	<Typography.Text>HP: {cb.hp_current} / {cb.hp_max}</Typography.Text>
																</Card>
															</Col>
														))}
													</Row>
												</Space>
											)
										},
										{
											key: 'clocks',
											label: `Clocks & Fronts (${clocks.length})`,
											children: (
												<Space direction='vertical' style={{ width: '100%' }}>
													<Space wrap>
														<Input placeholder='Clock / Front name' value={clockName} onChange={e => setClockName(e.target.value)} style={{ width: 220 }} />
														<InputNumber addonBefore='Segments' min={2} max={12} value={clockSegs} onChange={v => setClockSegs(v ?? 6)} />
														<Button type='primary' icon={<PlusOutlined />} onClick={async () => {
															if (!clockName.trim()) return;
															await HubApi.createClock(campaign.id, { name: clockName.trim(), segments: clockSegs });
															setClockName('');
															loadAll();
														}}>Add Clock</Button>
													</Space>
													<div className='hub-card-grid'>
														{clocks.map(cl => (
															<Card key={cl.id} size='small' title={cl.name} extra={<Tag>{cl.filled}/{cl.segments}</Tag>}>
																<Progress percent={Math.round((cl.filled / Math.max(1, cl.segments)) * 100)} steps={cl.segments} />
																<Space style={{ marginTop: 8 }}>
																	<Button size='small' onClick={async () => { await HubApi.tickClock(campaign.id, cl.id, -1); loadAll(); }}>-1</Button>
																	<Button size='small' type='primary' onClick={async () => { await HubApi.tickClock(campaign.id, cl.id, 1); loadAll(); }}>+1</Button>
																</Space>
															</Card>
														))}
													</div>
												</Space>
											)
										},
										{
											key: 'ledger',
											label: `Loot & Ledger (${ledger.length})`,
											children: (
												<Space direction='vertical' style={{ width: '100%' }}>
													<Space wrap>
														<Input placeholder='Loot / Item name' value={itemName} onChange={e => setItemName(e.target.value)} style={{ width: 220 }} />
														<InputNumber addonBefore='Coins (gp)' value={itemCoins} onChange={v => setItemCoins(v ?? 0)} />
														<Button type='primary' icon={<PlusOutlined />} onClick={async () => {
															if (!itemName.trim()) return;
															await HubApi.addLedger(campaign.id, { item_name: itemName.trim(), quantity: 1, coins_gp: itemCoins });
															setItemName('');
															loadAll();
														}}>Add Loot</Button>
													</Space>
													{ledger.map(item => (
														<Card key={item.id} size='small'>
															<Space>
																<Typography.Text strong>{item.item_name}</Typography.Text>
																<Tag>x{item.quantity}</Tag>
																{item.coins_gp ? <Tag color='gold'>{item.coins_gp} gp</Tag> : null}
															</Space>
														</Card>
													))}
												</Space>
											)
										},
										{
											key: 'lore',
											label: `Lore & GM Notes (${lore.length})`,
											children: (
												<Space direction='vertical' style={{ width: '100%' }}>
													<Input placeholder='Lore title' value={loreTitle} onChange={e => setLoreTitle(e.target.value)} />
													<Input.TextArea rows={3} placeholder='Notes / recap / secret GM prep...' value={loreBody} onChange={e => setLoreBody(e.target.value)} />
													<Space>
														<Switch checked={loreGmOnly} onChange={setLoreGmOnly} checkedChildren='GM Only' unCheckedChildren='Shared' />
														<Button type='primary' onClick={async () => {
															if (!loreTitle.trim()) return;
															await HubApi.addLore(campaign.id, { title: loreTitle.trim(), content: loreBody, gm_only: loreGmOnly });
															setLoreTitle('');
															setLoreBody('');
															loadAll();
														}}>Save Lore</Button>
													</Space>
													{lore.map(entry => (
														<Card key={entry.id} size='small' title={entry.title} extra={entry.gm_only ? <Tag color='purple'>GM Only</Tag> : <Tag>Shared</Tag>}>
															<Typography.Paragraph style={{ marginBottom: 0 }}>{entry.content}</Typography.Paragraph>
														</Card>
													))}
												</Space>
											)
										}
									]}
								/>
							</>
						)}
					</div>
				</div>
				<AppFooter page='session' highlightAbout={props.highlightAbout} showAbout={props.showAbout} showRoll={props.showRoll} showReference={props.showReference} />
			</div>
		</ErrorBoundary>
	);
};
