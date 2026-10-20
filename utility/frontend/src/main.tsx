import React, { useEffect, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { QueryClient, QueryClientProvider, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import './style.css';

type Project = { id: string; name: string };
type Zone = { id: string; project_id: string; name: string };
type CatalogItem = { id: string; project_id: string; name: string };
type Unit = { id: string; code: string; name: string; dimension: string; allowed_scale: number };
type UploadItem = { id: string; client_item_key: string; display_name: string; state: string; reused?: boolean; progress?: number; error?: { code: string; message: string } | null };
type Batch = { id: string; counts: Record<string, number>; reused_count?: number; items: UploadItem[] };
const ACTIVE_STATES = new Set(['pending', 'uploading', 'uploaded', 'processing', 'running', 'queued']);
const queryClient = new QueryClient();

function App() {
  const [token, setToken] = useState(localStorage.getItem('jaildocs-token') ?? '');
  const [projectId, setProjectId] = useState('');
  const [zoneId, setZoneId] = useState('');
  const [batch, setBatch] = useState<Batch | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [notice, setNotice] = useState('');
  // client_item_key -> File, so a failed item is retried with its own file regardless of list order
  const fileByKey = useRef(new Map<string, File>());
  const headers = useMemo(() => ({ Authorization: `Bearer ${token}` }), [token]);
  const qc = useQueryClient();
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
    setBatch(await response.json() as Batch); setNotice('Оригиналы сохранены. Классификация и разбор полей ожидают следующих этапов.');
    setFiles([]); await qc.invalidateQueries({ queryKey: ['projects'] });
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
    <header><div><p className="eyebrow">ЛОКАЛЬНОЕ ХРАНИЛИЩЕ</p><h1>Документация проекта</h1><p className="sub">Загрузка исходников и контроль статусов пакета</p></div><span className="badge">Этап 1</span></header>
    <section className="panel auth"><label>Токен локальной сессии<input type="password" value={token} onChange={e => saveToken(e.target.value)} placeholder="app_data/config/session.token" autoComplete="off" /></label><small>Токен хранится только в этом браузере и проверяется локальным API.</small></section>
    {token && <>
      {projects.isError && <div className="notice error">{String(projects.error)}</div>}
      <section className="panel"><div className="row"><label>Проект<select value={projectId} onChange={e => { setProjectId(e.target.value); setZoneId(''); }}><option value="">Выберите проект</option>{projects.data?.map(project => <option key={project.id} value={project.id}>{project.name}</option>)}</select></label><button className="secondary" onClick={createProject}>Создать проект</button></div><div className="row catalog-select"><label>Зона<select value={zoneId} onChange={e => setZoneId(e.target.value)} disabled={!projectId}><option value="">Выберите зону</option>{zones.data?.map(zone => <option key={zone.id} value={zone.id}>{zone.name}</option>)}</select></label><button className="secondary" disabled={!projectId} onClick={() => void createZone()}>Создать зону</button></div></section>
      <details className="panel"><summary>Справочники проекта</summary><div className="catalog"><div><strong>Бригады</strong><button className="secondary" disabled={!projectId} onClick={() => void createCatalogItem('crews', 'бригады')}>Добавить</button>{crews.data?.map(row => <small key={row.id}>{row.name}</small>)}</div><div><strong>Материалы</strong><button className="secondary" disabled={!projectId} onClick={() => void createCatalogItem('materials', 'материала')}>Добавить</button>{materials.data?.map(row => <small key={row.id}>{row.name}</small>)}</div><div><strong>Единицы измерения</strong><button className="secondary" onClick={() => void createUnit()}>Добавить</button>{units.data?.map(unit => <small key={unit.id}>{unit.code} · {unit.name}</small>)}</div></div></details>
      <section className="panel"><h2>Новый пакет</h2><p className="muted">Можно добавить УПД, сертификаты, письма, РД и другие исходники в одной загрузке.</p>
        <label className="drop" onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); setFiles(current => [...current, ...Array.from(e.dataTransfer.files)]); }}><input type="file" multiple onChange={e => setFiles(current => [...current, ...Array.from(e.target.files ?? [])])}/><strong>Перетащите файлы сюда</strong><span>или нажмите, чтобы выбрать</span><small>До 100 МиБ на файл. Исходные байты сохраняются без изменений.</small></label>
        {files.length > 0 && <div className="file-list">{files.map((file, i) => <div className="file" key={`${file.name}-${i}`}><span className="fileicon">DOC</span><div><strong>{file.name}</strong><small>{(file.size / 1024 / 1024).toFixed(2)} МиБ</small></div><button className="remove" onClick={() => setFiles(files.filter((_, index) => index !== i))}>Убрать</button></div>)}</div>}
        <button disabled={uploadMutation.isPending || !projectId || !zoneId || files.length === 0} onClick={() => uploadMutation.mutate()}>{uploadMutation.isPending ? 'Сохраняю пакет…' : `Загрузить ${files.length || ''} ${files.length ? 'файлов' : 'файлы'}`}</button>
      </section>
      {notice && <div className="notice">{notice}</div>}
      {batch && <section className="panel"><div className="row"><h2>Статус пакета</h2><span className="muted">{batch.id}</span></div>{batch.items.map(item => <div className="file" key={item.id}><span className={`state ${item.state}`}>{stateLabel(item.state)}</span><div><strong>{item.display_name}</strong>{item.state === 'uploading' && <progress max="100" value={item.progress ?? 0} />}{item.reused && <small>Такой файл уже был загружен — повторно не сохранялся</small>}{item.error && <small>{item.error.message}</small>}</div></div>)}{batch.items.some(item => item.state === 'failed') && <button className="secondary" onClick={() => void retryFailed()}>Повторить ошибочные файлы</button>}</section>}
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
