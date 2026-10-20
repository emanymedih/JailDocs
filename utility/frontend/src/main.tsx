import React, { useEffect, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { QueryClient, QueryClientProvider, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import './style.css';
import { RuleSetPanel, AssessmentPanel, QualityMetadataEditor, LinkStatusControl, categories, type Assessment, type Metadata } from './completeness';

type Project = { id: string; name: string };
type Zone = { id: string; project_id: string; name: string };
type CatalogItem = { id: string; project_id: string; name: string };
type Unit = { id: string; code: string; name: string; dimension: string; allowed_scale: number };
type UploadItem = { id: string; client_item_key: string; display_name: string; state: string; upload_id?: string | null; reused?: boolean; progress?: number; error?: { code: string; message: string } | null };
type Batch = { id: string; counts: Record<string, number>; reused_count?: number; items: UploadItem[] };
type ProcurementItem = { id: string; registry_position_id: string; source_row_key: string; raw_name: string; raw_article: string | null; raw_manufacturer: string | null; raw_quantity: string | null; raw_unit: string | null; match_status: string; review_status: string; proposal_available: boolean; errors: string[]; provenance: Record<string, string | { observation_id: string }>; candidates: { material_id: string; material_name: string; manufacturer: string | null; article: string | null; score: number; factors: Record<string, number>; blocking_conflicts: string[] }[] };
type ProcurementDoc = { id: string; staging_id: string; staging_version: number; staging_state: string; items: ProcurementItem[] };
type QualityLink = { link_id: string; quality_document_id: string; official_title: string | null; internal_category: string; status: string; review_status: string; evidence_basis: string | null; row_version: number; document_version: number; metadata: Metadata; relation_scope: string; validity: string };
type RegistryPosition = { id: string; kind: 'material' | 'equipment' | 'unknown'; display_name: string; review_status: string; row_version: number; material_id: string | null; document_status_label: string; completeness: Assessment; documents: QualityLink[]; source: { procurement_document_id: string; source_row_key: string; raw_quantity: string | null; raw_unit: string | null; errors: string[] } };
type UploadSource = { id: string; display_name: string; created_at: string };
type QualityDraft = { title: string; category: string; evidence: string };
type ManualRow = { page: number; name: string; article: string; manufacturer: string; quantity: string; unit: string };
const newManualRow = (): ManualRow => ({ page: 1, name: '', article: '', manufacturer: '', quantity: '', unit: '' });
const ACTIVE_STATES = new Set(['pending', 'uploading', 'uploaded', 'processing', 'running', 'queued']);
const queryClient = new QueryClient();

function App() {
  const [token, setToken] = useState(localStorage.getItem('jaildocs-token') ?? '');
  const [projectId, setProjectId] = useState('');
  const [zoneId, setZoneId] = useState('');
  const [batch, setBatch] = useState<Batch | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [notice, setNotice] = useState('');
  const [procurementDoc, setProcurementDoc] = useState<ProcurementDoc | null>(null);
  const [candidateChoice, setCandidateChoice] = useState<Record<string, string>>({});
  const [acceptFields, setAcceptFields] = useState(false);
  const [manualUploadId, setManualUploadId] = useState<string | null>(null);
  const [manualRows, setManualRows] = useState<ManualRow[]>([newManualRow()]);
  const [qualityScopes, setQualityScopes] = useState<Record<string, string>>({});
  const [chosenQuality, setChosenQuality] = useState<Record<string, string>>({});
  const [qualityDrafts, setQualityDrafts] = useState<Record<string, QualityDraft>>({});
  // client_item_key -> File, so a failed item is retried with its own file regardless of list order
  const fileByKey = useRef(new Map<string, File>());
  const headers = useMemo(() => ({ Authorization: `Bearer ${token}` }), [token]);
  const qc = useQueryClient();
  const refreshRegistry = async () => { await qc.invalidateQueries({ queryKey: ['positions', token, projectId] }); };
  const projects = useQuery({ queryKey: ['projects', token], enabled: Boolean(token), queryFn: async () => {
    const response = await fetch('/api/v1/projects', { headers });
    if (!response.ok) throw new Error('Проверьте токен локальной сессии');
    return response.json() as Promise<Project[]>;
  }});
  const zones = useQuery({ queryKey: ['zones', token, projectId], enabled: Boolean(token && projectId), queryFn: async () => {
    const response = await fetch(`/api/v1/zones?project_id=${projectId}`, { headers });
    if (!response.ok) throw new Error('Не удалось загрузить зоны');
    return response.json() as Promise<Zone[]>;
  }});
  const crews = useQuery({ queryKey: ['crews', token, projectId], enabled: Boolean(token && projectId), queryFn: async () => {
    const response = await fetch(`/api/v1/crews?project_id=${projectId}`, { headers });
    if (!response.ok) throw new Error('Не удалось загрузить бригады');
    return response.json() as Promise<CatalogItem[]>;
  }});
  const materials = useQuery({ queryKey: ['materials', token, projectId], enabled: Boolean(token && projectId), queryFn: async () => {
    const response = await fetch(`/api/v1/materials?project_id=${projectId}`, { headers });
    if (!response.ok) throw new Error('Не удалось загрузить материалы');
    return response.json() as Promise<CatalogItem[]>;
  }});
  const registry = useQuery({ queryKey: ['positions', token, projectId], enabled: Boolean(token && projectId), queryFn: async () => {
    const response = await fetch(`/api/v1/project-material-positions?project_id=${projectId}`, { headers });
    if (!response.ok) throw new Error('Не удалось открыть реестр проекта');
    return response.json() as Promise<RegistryPosition[]>;
  }});
  const uploadedSources = useQuery({ queryKey: ['uploads', token, projectId], enabled: Boolean(token && projectId), queryFn: async () => {
    const response = await fetch(`/api/v1/uploads?project_id=${projectId}`, { headers });
    if (!response.ok) throw new Error('Не удалось получить список загруженных файлов');
    return response.json() as Promise<UploadSource[]>;
  }});
  const units = useQuery({ queryKey: ['units', token], enabled: Boolean(token), queryFn: async () => {
    const response = await fetch('/api/v1/units', { headers });
    if (!response.ok) throw new Error('Не удалось загрузить единицы измерения');
    return response.json() as Promise<Unit[]>;
  }});
  useEffect(() => { if (!projectId && projects.data?.[0]) setProjectId(projects.data[0].id); }, [projects.data, projectId]);
  useEffect(() => {
    if (zones.data?.length && !zones.data.some(zone => zone.id === zoneId)) setZoneId(zones.data[0].id);
    if (!zones.data?.length) setZoneId('');
  }, [zones.data, zoneId]);
  // Poll only while something can still change; a finished batch needs no traffic.
  const hasActiveItems = batch?.items.some(item => ACTIVE_STATES.has(item.state)) ?? false;
  useEffect(() => {
    if (!batch?.id || !token || !hasActiveItems) return;
    const timer = window.setInterval(async () => {
      try {
        const response = await fetch(`/api/v1/upload-batches/${batch.id}`, { headers });
        if (response.ok) {
          const next = await response.json() as Batch;
          setBatch(current => current?.id === batch.id ? { ...current, ...next } : current);
        }
      } catch {
        // a transient network error must not break the page; the next tick retries
      }
    }, 2000);
    return () => window.clearInterval(timer);
  }, [batch?.id, headers, token, hasActiveItems]);
  const uploadMutation = useMutation({ mutationFn: async () => {
    if (!projectId || !zoneId || files.length === 0) throw new Error('Выберите проект, зону и файлы');
    const items = files.map((file, i) => ({ client_item_key: `${Date.now()}-${i}`, display_name: file.name }));
    const created = await fetch('/api/v1/upload-batches', { method: 'POST', headers: { ...headers, 'Content-Type': 'application/json' }, body: JSON.stringify({ project_id: projectId, default_zone_id: zoneId, items }) });
    if (!created.ok) throw new Error('Не удалось создать пакет');
    const newBatch = await created.json() as Batch;
    fileByKey.current = new Map(items.map((item, i) => [item.client_item_key, files[i]]));
    setBatch(newBatch);
    const outcomes = await Promise.allSettled(files.map((file, i) => uploadWithProgress(
      file,
      `/api/v1/uploads?batch_id=${newBatch.id}&client_item_key=${encodeURIComponent(items[i].client_item_key)}`,
      token,
      (progress) => setBatch(current => current?.id === newBatch.id ? {
        ...current, items: current.items.map((row, index) => index === i ? { ...row, state: 'uploading', progress } : row),
      } : current),
    )));
    const latest = await fetch(`/api/v1/upload-batches/${newBatch.id}`, { headers });
    const refreshed = await latest.json() as Batch;
    setBatch(refreshed);
    const failures = outcomes.filter(result => result.status === 'rejected').length;
    if (failures) throw new Error(`Не удалось сохранить ${failures} файл(а). Ошибочные позиции отмечены в пакете.`);
    return newBatch.id;
  }, onSuccess: async (id) => {
    const response = await fetch(`/api/v1/upload-batches/${id}`, { headers });
    setBatch(await response.json() as Batch); setNotice('Оригиналы сохранены. Разбор УПД запускается из статуса пакета для CSV, XLSX и текстовых PDF.');
    setFiles([]); await qc.invalidateQueries({ queryKey: ['projects'] }); await qc.invalidateQueries({ queryKey: ['uploads', token, projectId] });
  }, onError: (error) => setNotice(error instanceof Error ? error.message : 'Ошибка загрузки') });
  const retryFailed = async () => {
    if (!batch) return;
    const failed = batch.items.map(item => ({ item, file: fileByKey.current.get(item.client_item_key) })).filter(row => row.item.state === 'failed' && row.file);
    await Promise.allSettled(failed.map(({ item, file }) => uploadWithProgress(
      file!, `/api/v1/uploads?batch_id=${batch.id}&client_item_key=${encodeURIComponent(item.client_item_key)}`,
      token, progress => setBatch(current => current?.id === batch.id ? {
        ...current, items: current.items.map(row => row.id === item.id ? { ...row, state: 'uploading', progress } : row),
      } : current),
    )));
    const response = await fetch(`/api/v1/upload-batches/${batch.id}`, { headers });
    if (response.ok) setBatch(await response.json() as Batch);
  };
  const parseProcurement = async (uploadId: string) => {
    const response = await fetch('/api/v1/procurement-documents/parse', { method: 'POST', headers: { ...headers, 'Content-Type': 'application/json' }, body: JSON.stringify({ upload_id: uploadId, doc_kind: 'UPD' }) });
    if (!response.ok) { const failure = await response.json() as { error?: { code?: string } }; const isPdf = batch?.items.some(item => item.upload_id === uploadId && /\.pdf$/i.test(item.display_name)); setNotice(failure.error?.code === 'OCR_REQUIRED' ? 'В PDF нет текстового слоя. Введите товарные строки со страниц документа в форме ниже.' : isPdf ? 'Не удалось извлечь строки PDF. Внесите строки со страниц вручную.' : 'Не удалось разобрать таблицу. Проверьте CSV/XLSX и колонку наименования.'); setManualUploadId(isPdf ? uploadId : null); return; }
    const doc = await response.json() as ProcurementDoc; setProcurementDoc(doc); setCandidateChoice({}); setAcceptFields(false); await qc.invalidateQueries({ queryKey: ['positions', token, projectId] }); setNotice(`В реестр добавлено позиций: ${doc.items.length}. Совпадения пока не подтверждены.`);
  };
  const saveManualRows = async () => {
    if (!manualUploadId || manualRows.some(row => !row.name.trim())) { setNotice('Для каждой строки укажите наименование из УПД.'); return; }
    const response = await fetch('/api/v1/procurement-documents/manual-rows', { method: 'POST', headers: { ...headers, 'Content-Type': 'application/json' }, body: JSON.stringify({ upload_id: manualUploadId, rows: manualRows.map(row => ({ page: row.page, name: row.name, article: row.article || null, manufacturer: row.manufacturer || null, quantity: row.quantity || null, unit: row.unit || null })) }) });
    if (!response.ok) { setNotice('Не удалось сохранить строки. Проверьте номера страниц и значения.'); return; }
    const doc = await response.json() as ProcurementDoc; setProcurementDoc(doc); setManualUploadId(null); setManualRows([newManualRow()]); await qc.invalidateQueries({ queryKey: ['positions', token, projectId] }); setNotice(`В реестр добавлено вручную: ${doc.items.length}. Проверьте привязки материалов.`);
  };
  const commitProcurementReview = async () => {
    if (!procurementDoc || !acceptFields) { setNotice('Отметьте принятие распознанных полей перед сохранением review.'); return; }
    const decisions: Record<string, Record<string, string>> = {};
    for (const item of procurementDoc.items) {
      const choice = candidateChoice[item.source_row_key];
      if (choice === '__new__') decisions[item.source_row_key] = { action: 'create_material', canonical_name: item.raw_name };
      else if (choice) {
        const candidate = item.candidates.find(row => row.material_id === choice);
        if (!candidate) continue;
        const decision: Record<string, string> = { action: 'confirm_existing', material_id: choice };
        if (candidate.blocking_conflicts.length) {
          const reason = window.prompt(`Укажите причину подтверждения при конфликте: ${candidate.blocking_conflicts.join(', ')}`);
          if (!reason?.trim()) return;
          decision.reason = reason.trim();
        }
        decisions[item.source_row_key] = decision;
      } else decisions[item.source_row_key] = { action: 'leave_unmatched' };
    }
    const accepted = procurementDoc.items.flatMap(item => Object.values(item.provenance).map(value => typeof value === 'string' ? value : value.observation_id));
    const response = await fetch(`/api/v1/staging/${procurementDoc.staging_id}/commit`, { method: 'POST', headers: { ...headers, 'Content-Type': 'application/json', 'Idempotency-Key': `procurement-${crypto.randomUUID()}` }, body: JSON.stringify({ expected_staging_version: procurementDoc.staging_version, accepted_observation_ids: accepted, decisions }) });
    if (!response.ok) { setNotice(response.status === 409 ? 'Данные review изменились. Разберите документ заново.' : 'Не удалось сохранить review.'); return; }
    const saved = await response.json() as ProcurementDoc; setProcurementDoc(saved); await qc.invalidateQueries({ queryKey: ['positions', token, projectId] }); setNotice('Review сохранён. Позиции реестра сохранили свои ID.');
  };
  const classifyPosition = async (position: RegistryPosition, kind: RegistryPosition['kind']) => {
    const response = await fetch(`/api/v1/project-material-positions/${position.id}`, { method: 'PATCH', headers: { ...headers, 'Content-Type': 'application/json' }, body: JSON.stringify({ kind, expected_version: position.row_version }) });
    if (!response.ok) { setNotice(response.status === 409 ? 'Позиция изменилась. Обновите реестр.' : 'Не удалось сохранить вид позиции.'); return; }
    await qc.invalidateQueries({ queryKey: ['positions', token, projectId] });
  };
  const attachQuality = async (position: RegistryPosition) => {
    const uploadId = chosenQuality[position.id]; if (!uploadId) { setNotice('Выберите загруженный подтверждающий файл.'); return; }
    const response = await fetch(`/api/v1/project-material-positions/${position.id}/documents`, { method: 'POST', headers: { ...headers, 'Content-Type': 'application/json' }, body: JSON.stringify({ upload_id: uploadId, relation_scope: qualityScopes[position.id] ?? 'series' }) });
    if (!response.ok) { setNotice('Не удалось привязать файл. Проверьте, что выбран подтверждающий документ этого проекта.'); return; }
    await qc.invalidateQueries({ queryKey: ['positions', token, projectId] }); setNotice('Файл привязан как кандидат. Проверьте заголовок, вид и применимость.');
  };
  const reviewQuality = async (link: QualityLink) => {
    const draft = qualityDrafts[link.link_id] ?? { title: link.official_title ?? '', category: link.internal_category, evidence: '' };
    if (!draft?.title.trim() || !draft.evidence.trim()) { setNotice('Укажите буквальный заголовок документа и основание применимости.'); return; }
    const response = await fetch(`/api/v1/position-quality-links/${link.link_id}/review`, { method: 'POST', headers: { ...headers, 'Content-Type': 'application/json' }, body: JSON.stringify({ expected_version: link.row_version, official_title: draft.title.trim(), internal_category: draft.category, evidence_basis: draft.evidence.trim() }) });
    if (!response.ok) { setNotice('Не удалось подтвердить связь. Проверьте версию и точное название документа.'); return; }
    await qc.invalidateQueries({ queryKey: ['positions', token, projectId] }); setNotice('Применимость документа подтверждена. Статус комплектности зависит от правил проекта.');
  };
  const downloadPositionDocs = async (position: RegistryPosition) => {
    const created = await fetch(`/api/v1/project-material-positions/${position.id}/documents/export`, { method: 'POST', headers: { ...headers, 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID() }, body: JSON.stringify({ include_candidates: false }) });
    if (!created.ok) { setNotice('Нет подтверждённых документов для выгрузки либо один из файлов недоступен.'); return; }
    const job = await created.json() as { id: string };
    const downloaded = await fetch(`/api/v1/exports/${job.id}/file`, { headers });
    if (!downloaded.ok) { setNotice('Не удалось получить архив документов позиции.'); return; }
    const url = URL.createObjectURL(await downloaded.blob());
    const link = document.createElement('a'); link.href = url; link.download = `position-${position.id}.zip`; link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
  };
  const openSource = async (path: string) => {
    const response = await fetch(path, { headers });
    if (!response.ok) { setNotice('Не удалось открыть исходный УПД.'); return; }
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement('a'); link.href = url; link.target = '_blank'; link.rel = 'noopener'; link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
  };
  const createProject = async () => {
    const name = window.prompt('Название проекта'); if (!name) return;
    const response = await fetch('/api/v1/projects', { method: 'POST', headers: { ...headers, 'Content-Type': 'application/json' }, body: JSON.stringify({ name }) });
    if (!response.ok) { setNotice('Не удалось создать проект'); return; }
    const project = await response.json() as Project; setProjectId(project.id); setZoneId(''); await qc.invalidateQueries({ queryKey: ['projects'] });
  };
  const createZone = async () => {
    const name = window.prompt('Название зоны'); if (!name || !projectId) return;
    const response = await fetch('/api/v1/zones', { method: 'POST', headers: { ...headers, 'Content-Type': 'application/json' }, body: JSON.stringify({ project_id: projectId, name }) });
    if (!response.ok) { setNotice('Не удалось создать зону'); return; }
    const zone = await response.json() as Zone; setZoneId(zone.id); await qc.invalidateQueries({ queryKey: ['zones', token, projectId] });
  };
  const createCatalogItem = async (kind: 'crews' | 'materials', label: string) => {
    const name = window.prompt(`Название: ${label}`); if (!name || !projectId) return;
    const response = await fetch(`/api/v1/${kind}`, { method: 'POST', headers: { ...headers, 'Content-Type': 'application/json' }, body: JSON.stringify({ project_id: projectId, name }) });
    if (!response.ok) { setNotice(`Не удалось создать запись: ${label}`); return; }
    await qc.invalidateQueries({ queryKey: [kind, token, projectId] });
  };
  const createUnit = async () => {
    const code = window.prompt('Код единицы, например box'); if (!code) return;
    const name = window.prompt('Обозначение единицы, например кор.'); if (!name) return;
    const response = await fetch('/api/v1/units', { method: 'POST', headers: { ...headers, 'Content-Type': 'application/json' }, body: JSON.stringify({ code, name, dimension: 'count', allowed_scale: 0 }) });
    if (!response.ok) { setNotice('Не удалось создать единицу измерения'); return; }
    await qc.invalidateQueries({ queryKey: ['units', token] });
  };
  const saveToken = (value: string) => { setToken(value); localStorage.setItem('jaildocs-token', value); };
  return <main>
    <header><div><p className="eyebrow">ЛОКАЛЬНОЕ ХРАНИЛИЩЕ</p><h1>Документация проекта</h1><p className="sub">Загрузка УПД и реестр позиций проекта</p></div><span className="badge">Этап 2</span></header>
    <section className="panel auth"><label>Токен локальной сессии<input type="password" value={token} onChange={e => saveToken(e.target.value)} placeholder="app_data/config/session.token" autoComplete="off" /></label><small>Токен хранится только в этом браузере и проверяется локальным API.</small></section>
    {token && <>
      {projects.isError && <div className="notice error">{String(projects.error)}</div>}
      <section className="panel"><div className="row"><label>Проект<select value={projectId} onChange={e => { setProjectId(e.target.value); setZoneId(''); }}><option value="">Выберите проект</option>{projects.data?.map(project => <option key={project.id} value={project.id}>{project.name}</option>)}</select></label><button className="secondary" onClick={createProject}>Создать проект</button></div><div className="row catalog-select"><label>Зона<select value={zoneId} onChange={e => setZoneId(e.target.value)} disabled={!projectId}><option value="">Выберите зону</option>{zones.data?.map(zone => <option key={zone.id} value={zone.id}>{zone.name}</option>)}</select></label><button className="secondary" disabled={!projectId} onClick={() => void createZone()}>Создать зону</button></div></section>
      <details className="panel"><summary>Справочники проекта</summary><div className="catalog"><div><strong>Бригады</strong><button className="secondary" disabled={!projectId} onClick={() => void createCatalogItem('crews', 'бригады')}>Добавить</button>{crews.data?.map(row => <small key={row.id}>{row.name}</small>)}</div><div><strong>Материалы</strong><button className="secondary" disabled={!projectId} onClick={() => void createCatalogItem('materials', 'материала')}>Добавить</button>{materials.data?.map(row => <small key={row.id}>{row.name}</small>)}</div><div><strong>Единицы измерения</strong><button className="secondary" onClick={() => void createUnit()}>Добавить</button>{units.data?.map(unit => <small key={unit.id}>{unit.code} · {unit.name}</small>)}</div></div></details>
      <RuleSetPanel key={projectId} token={token} projectId={projectId} onChange={refreshRegistry} />
      <section className="panel">
        <h2>Материалы и оборудование проекта</h2>
        <p className="muted">Позиции УПД появляются после разбора. Добавьте подтверждающие файлы к нужной позиции и проверьте область применения каждого.</p>
        {registry.isError && <p className="error-text">{String(registry.error)}</p>}
        {registry.data?.length === 0 && <p className="muted">Позиций пока нет. Загрузите и разберите УПД.</p>}
        {registry.data?.map(position => <div className="file procurement-row" key={position.id}>
          <div><strong>{position.display_name}</strong>
            <small>УПД: строка {position.source.source_row_key} · {position.source.raw_quantity ?? 'количество неизвестно'} {position.source.raw_unit ?? ''}</small>
            <small>Проверка названия: {position.review_status === 'reviewed' ? 'проверено' : 'требует проверки'} · Документы: {position.document_status_label}</small>
            <AssessmentPanel token={token} projectId={projectId} positionId={position.id} summary={position.completeness} onChange={refreshRegistry} />
            {position.source.errors.length > 0 && <small className="error-text">Исходная строка неполная: {position.source.errors.join(', ')}</small>}
            <button className="secondary" onClick={() => void openSource(`/api/v1/procurement-documents/${position.source.procurement_document_id}/file`)}>Открыть исходный УПД</button>
            <div className="row"><select aria-label={`Подтверждающий файл для ${position.display_name}`} value={chosenQuality[position.id] ?? ''} onChange={e => setChosenQuality(current => ({ ...current, [position.id]: e.target.value }))}>
              <option value="">Выберите загруженный документ</option>
              {uploadedSources.data?.filter(file => /\.(pdf|docx|png|jpg|jpeg)$/i.test(file.display_name)).map(file => <option key={file.id} value={file.id}>{file.display_name}</option>)}
            </select><select aria-label="Область применения" value={qualityScopes[position.id] ?? 'series'} onChange={e => setQualityScopes(v => ({ ...v, [position.id]: e.target.value }))}><option value="series">Серия материала</option><option value="system">Система / решение</option><option value="other">Другая область</option></select><button className="secondary" onClick={() => void attachQuality(position)}>Привязать документ</button></div>
            {position.documents.map(link => <div className="quality-link" key={link.link_id}>
              <strong>{link.official_title ?? 'Заголовок требует проверки'}</strong>
              <small>{link.status === 'confirmed' ? 'Применимость подтверждена' : link.status === 'rejected' ? 'Привязка отклонена' : 'На проверке'} · {categories[link.internal_category] ?? link.internal_category} · {link.relation_scope === 'series' ? 'серия' : link.relation_scope === 'system' ? 'система' : 'прочее'}</small>
              <button className="secondary" onClick={() => void openSource(`/api/v1/quality-documents/${link.quality_document_id}/file`)}>Открыть документ</button>
              <QualityMetadataEditor token={token} documentId={link.quality_document_id} version={link.document_version} metadata={link.metadata} onChange={refreshRegistry} />
              <LinkStatusControl token={token} linkId={link.link_id} version={link.row_version} status={link.status} onChange={refreshRegistry} />
              {link.status === 'candidate' && <div className="quality-review">
                <label>Заголовок как в документе<input value={qualityDrafts[link.link_id]?.title ?? link.official_title ?? ''} onChange={e => setQualityDrafts(current => ({ ...current, [link.link_id]: { ...(current[link.link_id] ?? { title: link.official_title ?? '', category: link.internal_category, evidence: '' }), title: e.target.value } }))} /></label>
                <label>Вид документа<select value={qualityDrafts[link.link_id]?.category ?? link.internal_category} onChange={e => setQualityDrafts(current => ({ ...current, [link.link_id]: { ...(current[link.link_id] ?? { title: link.official_title ?? '', category: link.internal_category, evidence: '' }), category: e.target.value } }))}>
                  <option value="certificate">Сертификат</option><option value="declaration">Декларация</option><option value="passport">Паспорт</option><option value="quality_passport">Паспорт качества</option><option value="refusal_letter">Отказное письмо</option><option value="information_letter">Информационное письмо</option><option value="technical_description">Техническое описание</option><option value="other">Другое</option>
                </select></label>
                <label>Основание применимости: артикул, марка, страница<input value={qualityDrafts[link.link_id]?.evidence ?? ''} onChange={e => setQualityDrafts(current => ({ ...current, [link.link_id]: { ...(current[link.link_id] ?? { title: link.official_title ?? '', category: link.internal_category, evidence: '' }), evidence: e.target.value } }))} /></label>
                <button onClick={() => void reviewQuality(link)}>Подтвердить связь</button>
              </div>}
            </div>)}
            {position.documents.some(link => link.status === 'confirmed') && <button onClick={() => void downloadPositionDocs(position)}>Скачать подтверждающие документы позиции</button>}
          </div>
          <label><span>Вид позиции</span><select value={position.kind} onChange={event => void classifyPosition(position, event.target.value as RegistryPosition['kind'])}><option value="unknown">Пока не определён</option><option value="material">Материал</option><option value="equipment">Оборудование</option></select></label>
        </div>)}
      </section>
      <section className="panel"><h2>Новый пакет</h2><p className="muted">Можно добавить УПД, сертификаты, письма, РД и другие исходники в одной загрузке.</p>
        <label className="drop" onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); setFiles(current => [...current, ...Array.from(e.dataTransfer.files)]); }}><input type="file" multiple onChange={e => setFiles(current => [...current, ...Array.from(e.target.files ?? [])])}/><strong>Перетащите файлы сюда</strong><span>или нажмите, чтобы выбрать</span><small>До 100 МиБ на файл. Исходные байты сохраняются без изменений.</small></label>
        {files.length > 0 && <div className="file-list">{files.map((file, i) => <div className="file" key={`${file.name}-${i}`}><span className="fileicon">DOC</span><div><strong>{file.name}</strong><small>{(file.size / 1024 / 1024).toFixed(2)} МиБ</small></div><button className="remove" onClick={() => setFiles(files.filter((_, index) => index !== i))}>Убрать</button></div>)}</div>}
        <button disabled={uploadMutation.isPending || !projectId || !zoneId || files.length === 0} onClick={() => uploadMutation.mutate()}>{uploadMutation.isPending ? 'Сохраняю пакет…' : `Загрузить ${files.length || ''} ${files.length ? 'файлов' : 'файлы'}`}</button>
      </section>
      {notice && <div className="notice">{notice}</div>}
      {batch && <section className="panel"><div className="row"><h2>Статус пакета</h2><span className="muted">{batch.id}</span></div>{batch.items.map(item => <div className="file" key={item.id}><span className={`state ${item.state}`}>{stateLabel(item.state)}</span><div><strong>{item.display_name}</strong>{item.state === 'uploading' && <progress max="100" value={item.progress ?? 0} />}{item.reused && <small>Такой файл уже был загружен — повторно не сохранялся</small>}{item.error && <small>{item.error.message}</small>}</div></div>)}{batch.items.some(item => item.state === 'failed') && <button className="secondary" onClick={() => void retryFailed()}>Повторить ошибочные файлы</button>}</section>}
      {batch?.items.filter(item => item.upload_id && /\.(csv|xlsx|pdf)$/i.test(item.display_name)).map(item => <button className="secondary" key={`parse-${item.id}`} onClick={() => void parseProcurement(item.upload_id!)}>Разобрать УПД: {item.display_name}</button>)}
      {manualUploadId && <section className="panel"><h2>Строки УПД по страницам PDF</h2><p className="muted">Сверьте значения с исходным документом. Каждая введённая строка получит отдельный ID и отметку ручного ввода.</p><button className="secondary" onClick={() => void openSource(`/api/v1/uploads/${manualUploadId}/file`)}>Открыть исходный PDF</button>{manualRows.map((row, index) => <div className="file procurement-row" key={index}><label>Страница<input type="number" min="1" value={row.page} onChange={e => setManualRows(rows => rows.map((value, i) => i === index ? { ...value, page: Number(e.target.value) } : value))} /></label>{(['name', 'article', 'manufacturer', 'quantity', 'unit'] as const).map(field => <label key={field}>{({ name: 'Наименование', article: 'Артикул', manufacturer: 'Изготовитель', quantity: 'Количество', unit: 'Ед. изм.' })[field]}<input value={row[field]} onChange={e => setManualRows(rows => rows.map((value, i) => i === index ? { ...value, [field]: e.target.value } : value))} /></label>)}</div>)}<div className="row"><button className="secondary" onClick={() => setManualRows(rows => [...rows, newManualRow()])}>Добавить строку</button><button onClick={() => void saveManualRows()}>Сохранить позиции</button><button className="secondary" onClick={() => setManualUploadId(null)}>Закрыть</button></div></section>}
      {procurementDoc && <section className="panel"><h2>Проверка строк УПД</h2><p className="muted">Позиции уже сохранены в реестре. Совпадение с общей карточкой материала подтверждается отдельно.</p>{procurementDoc.items.map(item => <div className="file procurement-row" key={item.id}><div><strong>{item.raw_name || 'Наименование отсутствует'}</strong><small>{item.raw_quantity ?? 'Количество отсутствует'} {item.raw_unit ?? ''} · {item.raw_article ?? 'без артикула'} · {item.raw_manufacturer ?? 'производитель не указан'}</small>{item.errors.length > 0 && <small className="error-text">Неполные данные: {item.errors.join(', ')}</small>}</div><label><span>Решение</span><select disabled={procurementDoc.staging_state === 'committed'} value={candidateChoice[item.source_row_key] ?? ''} onChange={event => setCandidateChoice(current => ({ ...current, [item.source_row_key]: event.target.value }))}><option value="">Оставить без привязки</option>{item.candidates.map(candidate => <option key={candidate.material_id} value={candidate.material_id}>{candidate.material_name}{candidate.manufacturer ? ` · ${candidate.manufacturer}` : ''} · score {candidate.score.toFixed(2)}{candidate.blocking_conflicts.length ? ` · конфликт: ${candidate.blocking_conflicts.join(', ')}` : ''}</option>)}{item.proposal_available && <option value="__new__">Создать новую карточку</option>}</select>{item.candidates.map(candidate => <small key={`factors-${candidate.material_id}`}>Факторы: {Object.entries(candidate.factors).map(([factor, value]) => `${factor} ${value.toFixed(2)}`).join(' · ') || 'неизвестны'}</small>)}</label></div>)}<label className="review-accept"><input type="checkbox" disabled={procurementDoc.staging_state === 'committed'} checked={acceptFields} onChange={event => setAcceptFields(event.target.checked)} />Проверил и принимаю показанные извлечённые поля</label><button disabled={procurementDoc.staging_state === 'committed'} onClick={() => void commitProcurementReview()}>{procurementDoc.staging_state === 'committed' ? 'Review сохранён' : 'Сохранить решения'}</button></section>}
    </>}
    <footer>JailDocs • Файлы обрабатываются локально • Облачная передача выключена</footer>
  </main>;
}
function stateLabel(state: string) { return ({ pending: 'ожидает', uploading: 'загрузка', uploaded: 'сохранён', reused: 'повтор', processing: 'обработка', running: 'обработка', queued: 'в очереди', needs_review: 'проверка', imported: 'импортирован', failed: 'ошибка' } as Record<string, string>)[state] ?? state; }
function uploadWithProgress(file: File, url: string, token: string, onProgress: (progress: number) => void) {
  return new Promise<void>((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open('POST', url);
    request.setRequestHeader('Authorization', `Bearer ${token}`);
    request.upload.onprogress = event => { if (event.lengthComputable) onProgress(Math.round(event.loaded / event.total * 100)); };
    request.onload = () => request.status >= 200 && request.status < 300 ? resolve() : reject(new Error(file.name));
    request.onerror = () => reject(new Error(file.name));
    const body = new FormData(); body.append('file', file); request.send(body);
  });
}
createRoot(document.getElementById('root')!).render(<React.StrictMode><QueryClientProvider client={queryClient}><App /></QueryClientProvider></React.StrictMode>);
