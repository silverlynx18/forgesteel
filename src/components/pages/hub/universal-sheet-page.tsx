import { ArrowLeftOutlined, DeleteOutlined, SaveOutlined, ThunderboltOutlined } from '@ant-design/icons';
import { Alert, Button, Card, Col, Input, InputNumber, Row, Space, Spin, Tag, Typography, message } from 'antd';
import { buildDefaultUniversalSheet, getSystemDef } from '../../../models/hub-systems.ts';
import { HubApi, HubCharacter } from '../../../utils/hub-api.ts';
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

export const UniversalSheetPage = (props: Props) => {
	const { campaignId, charId } = useParams<{ campaignId: string; charId: string }>();
	const navigate = useNavigate();
	const [ loading, setLoading ] = useState(true);
	const [ saving, setSaving ] = useState(false);
	const [ errorBanner, setErrorBanner ] = useState('');
	const [ savedNotice, setSavedNotice ] = useState('');
	const [ char, setChar ] = useState<HubCharacter | null>(null);
	const [ name, setName ] = useState('');
	const [ playerName, setPlayerName ] = useState('');
	const [ identity, setIdentity ] = useState<Record<string, number | string>>({});
	const [ stats, setStats ] = useState<Record<string, number | string>>({});
	const [ resources, setResources ] = useState<Record<string, number | string>>({});
	const [ skillsText, setSkillsText ] = useState('');
	const [ equipmentText, setEquipmentText ] = useState('');
	const [ notesText, setNotesText ] = useState('');
	const [ lastRoll, setLastRoll ] = useState<string>('');

	useEffect(() => {
		if (!campaignId || !charId) return;
		setLoading(true);
		setErrorBanner('');
		HubApi.ensureLanSession()
			.then(() => HubApi.listCharacters(campaignId))
			.then(list => {
				const found = list.find(c => c.id === charId) || null;
				if (found) {
					setChar(found);
					setName(found.name);
					setPlayerName(found.player_name || '');
					const def = buildDefaultUniversalSheet(found.system_id);
					const sj = found.sheet_json || {};
					setIdentity({ ...(def.identity as Record<string, number | string>), ...((sj.identity as Record<string, number | string>) || {}) });
					setStats({ ...(def.stats as Record<string, number | string>), ...((sj.stats as Record<string, number | string>) || {}) });
					setResources({ ...(def.resources as Record<string, number | string>), ...((sj.resources as Record<string, number | string>) || {}) });
					setSkillsText(String(sj.skills_and_abilities || ''));
					setEquipmentText(String(sj.equipment || ''));
					setNotesText(String(sj.notes || ''));
				}
			})
			.catch(e => setErrorBanner(`Could not load character: ${String(e)}`))
			.finally(() => setLoading(false));
	}, [ campaignId, charId ]);

	const handleSave = async () => {
		if (!campaignId || !charId || !char) return;
		setSaving(true);
		setErrorBanner('');
		setSavedNotice('');
		try {
			await HubApi.updateCharacter(campaignId, charId, {
				name: name.trim() || char.name,
				player_name: playerName.trim(),
				summary_json: { ...identity, system_id: char.system_id },
				sheet_json: {
					system_id: char.system_id,
					identity,
					stats,
					resources,
					skills_and_abilities: skillsText,
					equipment: equipmentText,
					notes: notesText
				}
			});
			setSavedNotice('Saved to database');
			message.success('Character saved to database.');
		} catch (e) {
			const msg = `Save failed: ${String(e)}`;
			setErrorBanner(msg);
			message.error(msg);
		} finally {
			setSaving(false);
		}
	};

	const handleQuickRoll = async () => {
		if (!campaignId || !char) return;
		const sysDef = getSystemDef(char.system_id);
		setErrorBanner('');
		try {
			const res = await HubApi.submitRoll(campaignId, {
				label: name || char.name,
				character_id: char.id,
				expression: sysDef.defaultRollExpr,
				gm_only: false
			});
			setLastRoll(JSON.stringify(res.result_json || res));
		} catch (e) {
			const msg = `Roll failed: ${String(e)}`;
			setErrorBanner(msg);
			message.error(msg);
		}
	};

	const handleDelete = async () => {
		if (!campaignId || !charId) return;
		setErrorBanner('');
		try {
			await HubApi.deleteCharacter(campaignId, charId);
			message.info('Character deleted.');
			navigate('/');
		} catch (e) {
			const msg = `Delete failed: ${String(e)}`;
			setErrorBanner(msg);
			message.error(msg);
		}
	};

	const sysDef = getSystemDef(char?.system_id || 'dnd-5e');

	return (
		<ErrorBoundary>
			<div className='system-hub-page'>
				<AppHeader showDirectory={props.showDirectory}>
					<Button icon={<ArrowLeftOutlined />} onClick={() => navigate('/')}>Back to Hub</Button>
					{campaignId && <Button onClick={() => navigate(`/campaign/${encodeURIComponent(campaignId)}`)}>Campaign Studio</Button>}
					<Button icon={<ThunderboltOutlined />} onClick={handleQuickRoll}>Quick {sysDef.diceLabel}</Button>
					<Button type='primary' icon={<SaveOutlined />} loading={saving} onClick={handleSave}>Save Sheet</Button>
					<Button danger icon={<DeleteOutlined />} onClick={handleDelete}>Delete</Button>
				</AppHeader>
				<div className='system-hub-content'>
					<div className='system-hub-inner'>
						{errorBanner && <Alert type='error' showIcon closable message={errorBanner} onClose={() => setErrorBanner('')} />}
						{loading ? <Spin /> : !char ? (
							<Typography.Text>Character not found.</Typography.Text>
						) : (
							<>
								<div className='system-banner' style={{ borderLeft: `4px solid ${sysDef.color}` }}>
									<Space direction='vertical' size={4} style={{ flex: 1 }}>
										<Space align='center' wrap>
											<Input value={name} onChange={e => setName(e.target.value)} style={{ fontSize: 18, fontWeight: 700, maxWidth: 320 }} />
											<Tag color={sysDef.color}>{sysDef.name}</Tag>
											{savedNotice && <Tag color='green'>{savedNotice}</Tag>}
										</Space>
										<Input addonBefore='Player' value={playerName} onChange={e => setPlayerName(e.target.value)} style={{ maxWidth: 260 }} size='small' />
									</Space>
									{lastRoll && <Tag color='processing'>Last Roll: {lastRoll}</Tag>}
								</div>

								<Row gutter={[ 14, 14 ]}>
									<Col xs={24} md={12}>
										<Card size='small' title={<HeaderText level={3}>Identity</HeaderText>}>
											<Row gutter={[ 10, 10 ]}>
												{sysDef.identityFields.map(f => (
													<Col span={12} key={f.key}>
														<Typography.Text type='secondary' style={{ fontSize: 12 }}>{f.label}</Typography.Text>
														{f.kind === 'number' ? (
															<InputNumber style={{ width: '100%' }} value={Number(identity[f.key] ?? f.defaultValue)} onChange={v => setIdentity(prev => ({ ...prev, [f.key]: v ?? 0 }))} />
														) : (
															<Input value={String(identity[f.key] ?? f.defaultValue)} onChange={e => setIdentity(prev => ({ ...prev, [f.key]: e.target.value }))} />
														)}
													</Col>
												))}
											</Row>
										</Card>
									</Col>
									<Col xs={24} md={12}>
										<Card size='small' title={<HeaderText level={3}>Vitals & Resources</HeaderText>}>
											<Row gutter={[ 10, 10 ]}>
												{sysDef.resources.map(f => (
													<Col span={8} key={f.key}>
														<Typography.Text type='secondary' style={{ fontSize: 12 }}>{f.label}</Typography.Text>
														<InputNumber style={{ width: '100%' }} value={Number(resources[f.key] ?? f.defaultValue)} onChange={v => setResources(prev => ({ ...prev, [f.key]: v ?? 0 }))} />
													</Col>
												))}
											</Row>
										</Card>
									</Col>
								</Row>

								<Card size='small' title={<HeaderText level={3}>Characteristics</HeaderText>}>
									<Row gutter={[ 12, 12 ]}>
										{sysDef.characteristics.map(f => (
											<Col xs={12} sm={8} md={4} key={f.key}>
												<Typography.Text strong style={{ display: 'block', marginBottom: 4 }}>{f.label}</Typography.Text>
												{f.kind === 'number' ? (
													<InputNumber style={{ width: '100%' }} value={Number(stats[f.key] ?? f.defaultValue)} onChange={v => setStats(prev => ({ ...prev, [f.key]: v ?? 0 }))} />
												) : (
													<Input value={String(stats[f.key] ?? f.defaultValue)} onChange={e => setStats(prev => ({ ...prev, [f.key]: e.target.value }))} />
												)}
											</Col>
										))}
									</Row>
								</Card>

								<Row gutter={[ 14, 14 ]}>
									<Col xs={24} md={8}>
										<Card size='small' title='Skills, Talents & Abilities'>
											<Input.TextArea rows={8} value={skillsText} onChange={e => setSkillsText(e.target.value)} placeholder='List skills, moves, spells, talents...' />
										</Card>
									</Col>
									<Col xs={24} md={8}>
										<Card size='small' title='Equipment & Inventory'>
											<Input.TextArea rows={8} value={equipmentText} onChange={e => setEquipmentText(e.target.value)} placeholder='Weapons, armor, gear slots, coins...' />
										</Card>
									</Col>
									<Col xs={24} md={8}>
										<Card size='small' title='Background & Session Notes'>
											<Input.TextArea rows={8} value={notesText} onChange={e => setNotesText(e.target.value)} placeholder='Obligation, Bonds, Principles, session log...' />
										</Card>
									</Col>
								</Row>
							</>
						)}
					</div>
				</div>
				<AppFooter page='heroes' highlightAbout={props.highlightAbout} showAbout={props.showAbout} showRoll={props.showRoll} showReference={props.showReference} />
			</div>
		</ErrorBoundary>
	);
};
