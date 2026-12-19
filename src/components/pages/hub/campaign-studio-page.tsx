import { ArrowLeftOutlined, CalendarOutlined, CloudSyncOutlined, PlusOutlined, ThunderboltOutlined } from '@ant-design/icons';
import { Alert, Button, Card, Col, Input, InputNumber, Progress, Row, Space, Spin, Switch, Tabs, Tag, Typography, message } from 'antd';
import { getSystemDef } from '../../../models/hub-systems.ts';
import { HubApi, HubCampaign, HubCharacter, HubClock, HubCombatant, HubLedgerEntry, HubLore, HubMemberEmail, HubRoll, HubSchedulePoll } from '../../../utils/hub-api.ts';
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
	const [ activeTab, setActiveTab ] = useState('roster');
	const [ errorBanner, setErrorBanner ] = useState('');
	const [ statusNotice, setStatusNotice ] = useState('');
	const [ campaign, setCampaign ] = useState<HubCampaign | null>(null);
	const [ chars, setChars ] = useState<HubCharacter[]>([]);
	const [ rolls, setRolls ] = useState<HubRoll[]>([]);
	const [ clocks, setClocks ] = useState<HubClock[]>([]);
	const [ ledger, setLedger ] = useState<HubLedgerEntry[]>([]);
	const [ activeEncounterId, setActiveEncounterId ] = useState<string>('');
	const [ combatants, setCombatants ] = useState<HubCombatant[]>([]);
	const [ lore, setLore ] = useState<HubLore[]>([]);
	const [ polls, setPolls ] = useState<HubSchedulePoll[]>([]);
	const [ memberEmails, setMemberEmails ] = useState<HubMemberEmail[]>([]);
	const [ pollTitle, setPollTitle ] = useState('Next Session');
	const [ pollSlotsText, setPollSlotsText ] = useState('2026-12-21T19:00, 2026-12-22T19:00, 2026-12-23T19:00');
	const [ pollChannelId, setPollChannelId ] = useState('');
	const [ lastConfirmed, setLastConfirmed ] = useState<HubSchedulePoll | null>(null);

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

	const runAction = async (fn: () => Promise<void>, successMsg?: string) => {
		setErrorBanner('');
		setStatusNotice('');
		try {
			await fn();
			if (successMsg) {
				setStatusNotice(successMsg);
				message.success(successMsg);
			}
		} catch (e) {
			const msg = String(e);
			setErrorBanner(msg);
			message.error(msg);
		}
	};

	const loadAll = async (silent = false) => {
		if (!campaignId) return;
		if (!silent) setLoading(true);
		try {
			await HubApi.ensureLanSession();
			const [ c, ch, rl, cl, lg, cb, lr, pl, me ] = await Promise.all([
				HubApi.getCampaign(campaignId),
				HubApi.listCharacters(campaignId).catch(() => []),
				HubApi.listRolls(campaignId).catch(() => []),
				HubApi.listClocks(campaignId).catch(() => []),
				HubApi.listLedger(campaignId).catch(() => []),
				HubApi.listEncounters(campaignId).catch(() => []),
				HubApi.listLore(campaignId).catch(() => []),
				HubApi.listPolls(campaignId).catch(() => []),
				HubApi.getMemberEmails(campaignId).catch(() => [])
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
			setPolls(Array.isArray(pl) ? pl : []);
			setMemberEmails(Array.isArray(me) ? me : []);
			if (!rollExpr) {
				setRollExpr(getSystemDef(c.system_id).defaultRollExpr);
			}
		} catch (e) {
			setErrorBanner(`Failed to load campaign: ${String(e)}`);
		} finally {
			setLoading(false);
		}
	};

	useEffect(() => { loadAll(); }, [ campaignId ]);

	const sysDef = getSystemDef(campaign?.system_id || 'draw-steel');
	const destinyPool = (campaign?.state_json?.destiny_pool as { light?: number; dark?: number } | undefined) || { light: 2, dark: 1 };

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
						onClick={() => runAction(async () => {
							if (!campaignId) return;
							await HubApi.syncObsidian(campaignId);
						}, 'Synced campaign lore to Obsidian.')}
					>
						Sync Obsidian
					</Button>
				</AppHeader>
				<div className='system-hub-content'>
					<div className='system-hub-inner'>
						{errorBanner && <Alert type='error' showIcon closable message={errorBanner} onClose={() => setErrorBanner('')} />}
						{statusNotice && <Alert type='success' showIcon closable message={statusNotice} onClose={() => setStatusNotice('')} />}
						{(loading && !campaign) ? <Spin /> : !campaign ? <Typography.Text>Campaign not found.</Typography.Text> : (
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
									activeKey={activeTab}
									onChange={setActiveTab}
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
															onClick={() => runAction(async () => {
																await HubApi.submitRoll(campaign.id, { label: sysDef.diceLabel, expression: rollExpr || sysDef.defaultRollExpr, gm_only: gmSecret });
																await loadAll(true);
															})}
														>
															Roll {sysDef.diceLabel}
														</Button>
														{campaign.system_id === 'sw-ffg' && (
															<>
																<Tag color='gold'>Light: {destinyPool.light ?? 2}</Tag>
																<Tag color='volcano'>Dark: {destinyPool.dark ?? 1}</Tag>
																<Button onClick={() => runAction(async () => { await HubApi.flipDestiny(campaign.id, 'light_to_dark'); await loadAll(true); }, 'Flipped Light → Dark Destiny')}>Use Light</Button>
																<Button onClick={() => runAction(async () => { await HubApi.flipDestiny(campaign.id, 'dark_to_light'); await loadAll(true); }, 'Flipped Dark → Light Destiny')}>Use Dark</Button>
															</>
														)}
														{campaign.system_id === 'shadowdark' && (
															<>
																<Button onClick={() => runAction(async () => { await HubApi.updateTorch(campaign.id, 'light'); await loadAll(true); }, '1-hour Torch lit!')}>Light 1h Torch</Button>
																<Button onClick={() => runAction(async () => { await HubApi.updateTorch(campaign.id, 'extinguish'); await loadAll(true); }, 'Torch extinguished.')}>Extinguish</Button>
															</>
														)}
													</Space>
													{rolls.slice(0, 15).map(r => (
														<Card key={r.id} size='small'>
															<Space wrap>
																<Typography.Text strong>{r.username || r.label || 'Table'}</Typography.Text>
																<Tag>{r.expression}</Tag>
																{r.gm_only && <Tag color='purple'>GM Secret</Tag>}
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
														<Button type='primary' icon={<PlusOutlined />} onClick={() => runAction(async () => {
															if (!combName.trim()) return;
															let encId = activeEncounterId;
															if (!encId) {
																const createdEnc = await HubApi.createEncounter(campaign.id, 'Active Encounter');
																encId = createdEnc.id;
															}
															await HubApi.addCombatant(campaign.id, encId, { name: combName.trim(), initiative: combInit, hp_max: combHp, hp_current: combHp });
															setCombName('');
															await loadAll(true);
														}, 'Combatant added.')}>Add</Button>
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
														<Button type='primary' icon={<PlusOutlined />} onClick={() => runAction(async () => {
															if (!clockName.trim()) return;
															await HubApi.createClock(campaign.id, { title: clockName.trim(), segments_total: clockSegs });
															setClockName('');
															await loadAll(true);
														}, 'Clock created.')}>Add Clock</Button>
													</Space>
													<div className='hub-card-grid'>
														{clocks.map(cl => (
															<Card key={cl.id} size='small' title={cl.title} extra={<Tag>{cl.segments_filled}/{cl.segments_total}</Tag>}>
																<Progress percent={Math.round((cl.segments_filled / Math.max(1, cl.segments_total)) * 100)} steps={cl.segments_total} />
																<Space style={{ marginTop: 8 }}>
																	<Button size='small' onClick={() => runAction(async () => {
																		await HubApi.updateClock(campaign.id, cl.id, { segments_filled: Math.max(0, cl.segments_filled - 1) });
																		await loadAll(true);
																	})}>-1</Button>
																	<Button size='small' type='primary' onClick={() => runAction(async () => {
																		await HubApi.updateClock(campaign.id, cl.id, { segments_filled: Math.min(cl.segments_total, cl.segments_filled + 1) });
																		await loadAll(true);
																	})}>+1</Button>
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
														<InputNumber addonBefore='Weight / Coins' value={itemCoins} onChange={v => setItemCoins(v ?? 0)} />
														<Button type='primary' icon={<PlusOutlined />} onClick={() => runAction(async () => {
															if (!itemName.trim()) return;
															await HubApi.addLedger(campaign.id, { title: itemName.trim(), quantity: 1, weight_coins: itemCoins });
															setItemName('');
															await loadAll(true);
														}, 'Loot added to ledger.')}>Add Loot</Button>
													</Space>
													{ledger.map(item => (
														<Card key={item.id} size='small'>
															<Space>
																<Typography.Text strong>{item.title}</Typography.Text>
																<Tag>x{item.quantity}</Tag>
																{item.weight_coins ? <Tag color='gold'>{item.weight_coins} coins</Tag> : null}
																{item.holder ? <Tag>{item.holder}</Tag> : null}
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
														<Button type='primary' onClick={() => runAction(async () => {
															if (!loreTitle.trim()) return;
															await HubApi.addLore(campaign.id, { title: loreTitle.trim(), markdown_body: loreBody, gm_only: loreGmOnly });
															setLoreTitle('');
															setLoreBody('');
															await loadAll(true);
														}, 'Lore entry saved.')}>Save Lore</Button>
													</Space>
													{lore.map(entry => (
														<Card key={entry.id} size='small' title={entry.title} extra={entry.gm_only ? <Tag color='purple'>GM Only</Tag> : <Tag>Shared</Tag>}>
															<Typography.Paragraph style={{ marginBottom: 0 }}>{entry.markdown_body}</Typography.Paragraph>
														</Card>
													))}
												</Space>
											)
										},
										{
											key: 'schedule',
											label: `Schedule & Calendar (${polls.length})`,
											children: (
												<Space direction='vertical' style={{ width: '100%' }} size={14}>
													<Card size='small' title='Campaign Member Google Calendar Emails (Targeted Invites Only)'>
														<Space direction='vertical' style={{ width: '100%' }} size={8}>
															{memberEmails.map((m, idx) => (
																<Space key={m.discord_id} wrap>
																	<Tag color={m.role === 'gm' ? 'gold' : 'blue'}>{m.display_name} ({m.role})</Tag>
																	<Input
																		size='small'
																		style={{ width: 260 }}
																		placeholder='player@gmail.com'
																		value={m.email}
																		onChange={e => {
																			const val = e.target.value;
																			setMemberEmails(prev => prev.map((x, i) => i === idx ? { ...x, email: val } : x));
																		}}
																	/>
																	<Button size='small' onClick={() => runAction(async () => {
																		await HubApi.setMemberEmail(campaign.id, m.discord_id, m.email);
																	}, `Saved calendar email for ${m.display_name}`)}>Save</Button>
																</Space>
															))}
														</Space>
													</Card>

													<Card size='small' title='Create Session Scheduling Poll'>
														<Space wrap>
															<Input placeholder='Session title' value={pollTitle} onChange={e => setPollTitle(e.target.value)} style={{ width: 200 }} />
															<Input placeholder='ISO slots (comma-separated)' value={pollSlotsText} onChange={e => setPollSlotsText(e.target.value)} style={{ width: 340 }} />
															<Input placeholder='Discord Channel ID (optional)' value={pollChannelId} onChange={e => setPollChannelId(e.target.value)} style={{ width: 200 }} />
															<Button type='primary' icon={<PlusOutlined />} onClick={() => runAction(async () => {
																const slots = pollSlotsText.split(',').map(s => s.trim()).filter(Boolean);
																if (!pollTitle.trim() || slots.length === 0) return;
																await HubApi.createPoll(campaign.id, {
																	title: pollTitle.trim(),
																	slots_json: slots,
																	duration_minutes: 180,
																	min_players: 1,
																	discord_channel_id: pollChannelId.trim() || undefined
																});
																await loadAll(true);
															}, 'Scheduling poll created.')}>Create Poll</Button>
														</Space>
													</Card>

													{lastConfirmed && (
														<Card size='small' title={`Finalized: ${lastConfirmed.title} (${lastConfirmed.confirmed_slot})`}>
															<Space direction='vertical' size={6}>
																<Space wrap>
																	{lastConfirmed.google_calendar_url && (
																		<Button type='primary' icon={<CalendarOutlined />} href={lastConfirmed.google_calendar_url} target='_blank'>
																			Open Google Calendar Invite (Voted Members Pre-Filled)
																		</Button>
																	)}
																	{lastConfirmed.invite_ics_url && (
																		<Button href={lastConfirmed.invite_ics_url} target='_blank'>Download Targeted .ics</Button>
																	)}
																</Space>
																<Typography.Text type='secondary'>
																	Targeted recipients (voted &amp; in campaign): {(lastConfirmed.targeted_recipients || []).map(r => `${r.display_name}${r.email ? ` <${r.email}>` : ''}${r.dm_sent ? ' [DM sent]' : ''}`).join(', ') || 'None yet'} · Excluded non-voters: {lastConfirmed.excluded_non_voters_count ?? 0}
																</Typography.Text>
															</Space>
														</Card>
													)}

													{polls.map(poll => (
														<Card
															key={poll.id}
															size='small'
															title={poll.title}
															extra={
																<Space>
																	<Tag color={poll.status === 'confirmed' ? 'green' : 'blue'}>{poll.status}</Tag>
																	<Button size='small' onClick={() => runAction(async () => {
																		await HubApi.postDiscordVote(campaign.id, poll.id, pollChannelId.trim() || undefined);
																	}, 'Posted scheduling poll to Discord!')}>Post Discord Poll</Button>
																</Space>
															}
														>
															<Space direction='vertical' style={{ width: '100%' }} size={8}>
																{(poll.slots || []).map(s => (
																	<Space key={s.slot} wrap style={{ justifyContent: 'space-between', width: '100%' }}>
																		<Space>
																			<Typography.Text code>{s.slot}</Typography.Text>
																			<Tag color='cyan'>Votes: {s.vote_count}</Tag>
																			<Tag>Avail: {s.available_count}</Tag>
																		</Space>
																		<Space>
																			<Button size='small' onClick={() => runAction(async () => {
																				await HubApi.castVote(campaign.id, poll.id, s.slot);
																				await loadAll(true);
																			}, `Voted for ${s.slot}`)}>Vote</Button>
																			<Button size='small' type='primary' onClick={() => runAction(async () => {
																				const res = await HubApi.confirmPoll(campaign.id, poll.id, s.slot);
																				setLastConfirmed(res);
																				await loadAll(true);
																			}, 'Slot finalized — calendar invites scoped to voted campaign members only.')}>Finalize &amp; Invite Voters</Button>
																		</Space>
																	</Space>
																))}
															</Space>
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
				<AppFooter page='heroes' highlightAbout={props.highlightAbout} showAbout={props.showAbout} showRoll={props.showRoll} showReference={props.showReference} />
			</div>
		</ErrorBoundary>
	);
};
