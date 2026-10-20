import { useEffect, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';

export const categories: Record<string, string> = {
  certificate: 'Сертификат', declaration: 'Декларация', passport: 'Паспорт',
  quality_passport: 'Паспорт качества', information_letter: 'Информационное письмо',
  refusal_letter: 'Отказное письмо', sgr: 'Свидетельство госрегистрации',
  technical_description: 'Техническое описание', other: 'Другое',
};
const fields: Record<string, string> = {
  document_number: 'Номер документа', issue_date: 'Дата выдачи', valid_from: 'Действует с',
  valid_to: 'Действует по', issuer: 'Кем выдан', manufacturer: 'Изготовитель', scope_text: 'Область действия',
};
const issueLabels: Record<string, string> = {
  SERIES_REVIEW_REQUIRED: 'Подтвердите серийную применимость после проверки названия позиции',
  MISSING_FIELDS: 'Не хватает реквизитов', VALIDITY_EXPIRED: 'Срок истёк до конца периода',
  VALIDITY_FUTURE: 'Документ начинает действовать после начала периода',
  VALIDITY_UNKNOWN: 'Границы срока действия неизвестны', BROKEN_BLOB: 'Файл отсутствует или повреждён',
};
export type Metadata = Record<string, string | null>;
export type Assessment = {
  id: string | null; state: string; label: string; stale: boolean; mode?: string;
  rule_set_version?: number; date_mode?: string; reference_start?: string; reference_end?: string;
  findings: { code: string; rule_id: string | null; severity: string; expected: string; action: string;
    observed?: { documents?: { document_id: string; issues: string[]; missing_fields: string[] }[]; candidates?: string[] } | null }[];
};
type Rule = {
  rule_id: string; description: string; position_kind: string; material_group: string | null;
  manufacturer: string | null; accepted_categories: string[]; relation_scope: string;
  date_policy: string; required_fields: string[]; required_attachment_count: number;
  missing_severity: string; unknown_severity: string; enabled: boolean;
};
type RuleSet = { id: string; version: number; name: string; mode: string; review_status: string;
  rules: Rule[]; approval_basis: string | null };
type RuleSets = { active_id: string | null; items: RuleSet[] };
type Common = { token: string; onChange: () => Promise<void> };
const newRule = (): Rule => ({
  rule_id: `rule-${crypto.randomUUID().slice(0, 8)}`, description: '', position_kind: 'any',
  material_group: null, manufacturer: null, accepted_categories: [], relation_scope: 'series',
  date_policy: 'reference_interval', required_fields: [], required_attachment_count: 0,
  missing_severity: 'BLOCKER', unknown_severity: 'BLOCKER', enabled: true,
});
async function request<T>(token: string, url: string, body?: unknown, method = 'POST'): Promise<T> {
  const response = await fetch(url, { method, headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json', ...(method === 'POST' ? { 'Idempotency-Key': crypto.randomUUID() } : {}) }, body: body === undefined ? undefined : JSON.stringify(body) });
  if (!response.ok) {
    const message = response.status === 409 ? 'Данные изменились. Обновите карточку и повторите действие.'
      : response.status === 422 ? 'Проверьте заполнение полей, даты и допустимость операции.'
      : 'Не удалось выполнить действие. Проверьте доступ к проекту и соединение.';
    throw new Error(message);
  }
  return response.json() as Promise<T>;
}
function useRuleSets(token: string, projectId: string) {
  return useQuery({ queryKey: ['rules', token, projectId], enabled: Boolean(token && projectId),
    queryFn: () => request<RuleSets>(token, `/api/v1/position-rule-sets?project_id=${projectId}`, undefined, 'GET') });
}

export function RuleSetPanel({ token, projectId, onChange }: Common & { projectId: string }) {
  const query = useRuleSets(token, projectId);
  const qc = useQueryClient();
  const [name, setName] = useState('');
  const [rules, setRules] = useState<Rule[]>([newRule()]);
  const [mode, setMode] = useState('project');
  const [approval, setApproval] = useState<Record<string, string>>({});
  const [confirmed, setConfirmed] = useState<Record<string, boolean>>({});
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => { setName(''); setRules([newRule()]); setMode('project'); setNotice(''); }, [projectId]);
  const update = (index: number, patch: Partial<Rule>) => setRules(rows => rows.map((row, i) => i === index ? { ...row, ...patch } : row));
  const act = async (task: () => Promise<unknown>) => {
    setBusy(true); setNotice('');
    try { await task(); await qc.invalidateQueries({ queryKey: ['rules', token, projectId] }); await onChange(); }
    catch (error) { setNotice(String(error)); } finally { setBusy(false); }
  };
  return <details className="panel rules-panel"><summary>Правила комплектности проекта</summary>
    <p>Каждое требование задаёт допустимые документы и область применения. Утверждённая версия используется для индикатора позиций. Изменения сохраняются новой версией.</p>
    {query.isError && <p role="alert">Не удалось загрузить правила.</p>}
    {!query.data?.active_id && <p className="notice">Рабочие правила пока не утверждены.</p>}
    {query.data?.items.map(set => <details className="rule-version" key={set.id}>
      <summary>{set.name} · версия {set.version} · {set.mode === 'demo' ? 'учебная' : set.id === query.data?.active_id ? 'действует' : set.review_status === 'reviewed' ? 'предыдущая' : 'черновик'}</summary>
      <ul>{set.rules.map(rule => <li key={rule.rule_id}>{rule.description} — {rule.accepted_categories.map(category => categories[category]).join(' / ')}; {rule.relation_scope === 'series' ? 'серия' : rule.relation_scope === 'system' ? 'система' : rule.relation_scope === 'batch' ? 'партия' : 'прочее'}; {rule.date_policy === 'ignore' ? 'срок не проверяется' : 'срок должен покрывать весь период'}
        <small>{rule.material_group ? `Группа: ${rule.material_group}. ` : ''}{rule.manufacturer ? `Изготовитель: ${rule.manufacturer}. ` : ''}Реквизиты: {rule.required_fields.map(field => fields[field]).join(', ') || 'без дополнительных требований'}. Приложений: {rule.required_attachment_count}.</small>
      </li>)}</ul>
      {set.approval_basis && <p>Основание: {set.approval_basis}</p>}
      <button className="secondary" disabled={busy} onClick={() => { setName(`${set.name} — новая версия`); setMode('project'); setRules(set.rules.map(rule => ({ ...rule }))); }}>Подготовить новую версию</button>
      {set.mode === 'project' && set.review_status === 'draft' && <div className="quality-review">
        <label>Основание принятия требований<input value={approval[set.id] ?? ''} onChange={e => setApproval(v => ({ ...v, [set.id]: e.target.value }))} placeholder="Форма АОСР, требования проекта, согласование" /></label>
        <label className="checkbox"><input type="checkbox" checked={confirmed[set.id] ?? false} onChange={e => setConfirmed(v => ({ ...v, [set.id]: e.target.checked }))} />Я проверил состав требований для этого проекта</label>
        <button disabled={busy || !confirmed[set.id] || !approval[set.id]?.trim()} onClick={() => void act(() => request(token, `/api/v1/position-rule-sets/${set.id}/approve`, { expected_version: set.version, approval_basis: approval[set.id] }))}>Утвердить эту версию</button>
      </div>}
    </details>)}
    <h3>Новая версия правил</h3>
    <div className="row"><label>Название<input value={name} onChange={e => setName(e.target.value)} /></label><label>Назначение<select value={mode} onChange={e => setMode(e.target.value)}><option value="project">Для рабочего проекта</option><option value="demo">Учебный пример</option></select></label></div>
    <button className="secondary" disabled={busy} onClick={() => { setName('Учебный пример: серийный сертификат'); setMode('demo'); setRules([{ ...newRule(), description: 'Учебный пример требования сертификата', accepted_categories: ['certificate'], required_fields: ['document_number'] }]); }}>Заполнить учебный пример</button>
    {rules.map((rule, index) => <fieldset key={rule.rule_id} className="rule-editor"><legend>Требование {index + 1}</legend>
      <label>Описание<input value={rule.description} onChange={e => update(index, { description: e.target.value })} /></label>
      <div className="row"><label>Вид позиции<select value={rule.position_kind} onChange={e => update(index, { position_kind: e.target.value })}><option value="any">Любой</option><option value="material">Материал</option><option value="equipment">Оборудование</option></select></label>
        <label>Группа материала (точное название)<input value={rule.material_group ?? ''} onChange={e => update(index, { material_group: e.target.value || null })} /></label>
        <label>Изготовитель (точное название)<input value={rule.manufacturer ?? ''} onChange={e => update(index, { manufacturer: e.target.value || null })} /></label></div>
      <p>Подходит один из выбранных видов документов:</p><div className="checks">{Object.entries(categories).map(([value, label]) => <label className="checkbox" key={value}><input type="checkbox" checked={rule.accepted_categories.includes(value)} onChange={e => update(index, { accepted_categories: e.target.checked ? [...rule.accepted_categories, value] : rule.accepted_categories.filter(v => v !== value) })} />{label}</label>)}</div>
      <div className="row"><label>Область применения<select value={rule.relation_scope} onChange={e => update(index, { relation_scope: e.target.value })}><option value="series">Серия материала</option><option value="system">Система / выбранное решение</option><option value="batch">Партия — проверка в разработке</option><option value="other">Другая область</option></select></label>
        <label>Проверка срока<select value={rule.date_policy} onChange={e => update(index, { date_policy: e.target.value })}><option value="reference_interval">На весь выбранный период</option><option value="ignore">По этому правилу срок не проверять</option></select></label></div>
      <p>Обязательные реквизиты:</p><div className="checks">{Object.entries(fields).filter(([key]) => !['valid_from', 'valid_to'].includes(key)).map(([value, label]) => <label className="checkbox" key={value}><input type="checkbox" checked={rule.required_fields.includes(value)} onChange={e => update(index, { required_fields: e.target.checked ? [...rule.required_fields, value] : rule.required_fields.filter(v => v !== value) })} />{label}</label>)}</div>
      <div className="row"><label>Если документ отсутствует<select value={rule.missing_severity} onChange={e => update(index, { missing_severity: e.target.value })}><option value="BLOCKER">Блокирующее замечание</option><option value="WARNING">Предупреждение</option></select></label>
        <label>Если сведения неизвестны<select value={rule.unknown_severity} onChange={e => update(index, { unknown_severity: e.target.value })}><option value="BLOCKER">Блокирующее замечание</option><option value="WARNING">Предупреждение</option></select></label></div>
      <label>Минимум обязательных приложений<input type="number" min="0" max="100" value={rule.required_attachment_count} onChange={e => update(index, { required_attachment_count: Number(e.target.value) })} /></label>
      {(rule.relation_scope === 'batch' || rule.required_attachment_count > 0) && <p className="notice">Это требование сохранится, но будет блокировать достаточность до реализации проверки партии и приложений.</p>}
      <button className="secondary" disabled={rules.length === 1 || busy} onClick={() => setRules(v => v.filter((_, i) => i !== index))}>Удалить требование из черновика</button>
    </fieldset>)}
    <div className="row"><button className="secondary" disabled={busy || rules.length >= 100} onClick={() => setRules(v => [...v, newRule()])}>Добавить требование</button>
      <button disabled={busy || !projectId || !name.trim() || rules.some(rule => !rule.description.trim() || !rule.accepted_categories.length)} onClick={() => void act(async () => { await request(token, '/api/v1/position-rule-sets', { project_id: projectId, name, mode, rules }); setNotice(mode === 'demo' ? 'Учебные правила сохранены.' : 'Черновик сохранён. Проверьте его состав и утвердите версию.'); })}>Сохранить новую версию</button></div>
    {notice && <p role="status">{notice}</p>}
  </details>;
}

export function AssessmentPanel({ token, projectId, positionId, summary, onChange }: Common & { projectId: string; positionId: string; summary: Assessment }) {
  const rules = useRuleSets(token, projectId);
  const [demo, setDemo] = useState('');
  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');
  const [report, setReport] = useState<Assessment | null>(null);
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => { setReport(null); }, [positionId, projectId]);
  useEffect(() => {
    if (!report?.id) return;
    let canceled = false;
    void request<Assessment>(token, `/api/v1/position-assessments/${report.id}`, undefined, 'GET')
      .then(result => { if (!canceled) setReport(result); })
      .catch(error => { if (!canceled) setNotice(String(error)); });
    return () => { canceled = true; };
  }, [summary, report?.id, token]);
  const shown = report && (report.mode === 'demo' || report.date_mode === 'explicit') ? report : summary;
  const run = async () => {
    if (Boolean(start) !== Boolean(end) || (start && start > end)) { setNotice('Укажите обе границы периода в правильном порядке.'); return; }
    setBusy(true); setNotice('');
    try {
      const result = await request<Assessment>(token, `/api/v1/project-material-positions/${positionId}/assess`, {
        reference_interval: start ? { start, end } : null, demo_rule_set_id: demo || null,
      });
      await onChange(); setReport(result);
    } catch (error) { setNotice(String(error)); } finally { setBusy(false); }
  };
  return <div className="assessment">
    <strong className={`assessment-state state-${shown.state}`}>{shown.state === 'sufficient' ? '✓ ' : shown.state === 'stale' ? '↻ ' : '○ '}{shown.label}</strong>
    {shown.rule_set_version && <small>Версия правил: {shown.rule_set_version} · Период: {shown.reference_start} — {shown.reference_end}</small>}
    {shown.stale && <small>Сохранённые замечания относятся к предыдущему состоянию данных.</small>}
    {shown.findings.length > 0 && <ul className="findings">{shown.findings.map((finding, index) => <li key={index}><strong>{finding.rule_id ? `${finding.rule_id}: ` : ''}{finding.expected}</strong><span>{finding.action}</span>
      {finding.observed?.documents?.map(doc => <small key={doc.document_id}>{doc.issues.map(issue => issueLabels[issue] ?? issue).join('; ')}{doc.missing_fields.length ? `: ${doc.missing_fields.map(field => fields[field]).join(', ')}` : ''}</small>)}
      {!!finding.observed?.candidates?.length && <small>Неподтверждённых связей: {finding.observed.candidates.length}</small>}
    </li>)}</ul>}
    <details><summary>Проверить комплектность</summary><p>Без дат проверка выполняется на сегодня. Исторический период сохраняется отдельной оценкой.</p>
      <div className="row"><label>Начало<input type="date" value={start} onChange={e => setStart(e.target.value)} /></label><label>Окончание<input type="date" value={end} onChange={e => setEnd(e.target.value)} /></label>
        <label>Правила<select value={demo} onChange={e => setDemo(e.target.value)}><option value="">Действующие правила проекта</option>{rules.data?.items.filter(set => set.mode === 'demo').map(set => <option key={set.id} value={set.id}>Учебные: {set.name} · {set.version}</option>)}</select></label></div>
      <button disabled={busy} onClick={() => void run()}>Проверить сейчас</button>
      {notice && <p role="status">{notice}</p>}
    </details>
  </div>;
}

export function QualityMetadataEditor({ token, documentId, version, metadata, onChange }: Common & { documentId: string; version: number; metadata: Metadata }) {
  const [draft, setDraft] = useState<Metadata>(metadata);
  const [evidence, setEvidence] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => { setDraft(metadata); setEvidence(''); }, [documentId, version]);
  const save = async () => {
    setBusy(true); setNotice('');
    try {
      await request(token, `/api/v1/quality-documents/${documentId}/metadata`, { expected_version: version, fields: draft, evidence_basis: evidence }, 'PATCH');
      await onChange(); setNotice('Реквизиты сохранены. Проверьте применимость документа заново.');
    } catch (error) { setNotice(String(error)); } finally { setBusy(false); }
  };
  return <details className="metadata-editor"><summary>Реквизиты и срок действия</summary>
    <p>Заполните сведения по оригиналу. Пустые поля сохраняются как неизвестные. Изменения потребуют повторного подтверждения всех связей этого документа.</p>
    <div className="metadata-grid">{Object.entries(fields).map(([key, label]) => <label key={key}>{label}<input type={['issue_date', 'valid_from', 'valid_to'].includes(key) ? 'date' : 'text'} value={draft[key] ?? ''} onChange={e => setDraft(v => ({ ...v, [key]: e.target.value || null }))} /></label>)}</div>
    <label>Основание: страницы и проверенные сведения<input value={evidence} onChange={e => setEvidence(e.target.value)} /></label>
    <button className="secondary" disabled={busy || !evidence.trim()} onClick={() => void save()}>Сохранить проверенные реквизиты</button>
    {notice && <p role="status">{notice}</p>}
  </details>;
}

export function LinkStatusControl({ token, linkId, version, status, onChange }: Common & { linkId: string; version: number; status: string }) {
  const [reason, setReason] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const change = async (next: string) => {
    setBusy(true);
    try { await request(token, `/api/v1/position-quality-links/${linkId}/status`, { expected_version: version, status: next, reason }); await onChange(); setReason(''); setNotice('Статус обновлён.'); }
    catch (error) { setNotice(String(error)); } finally { setBusy(false); }
  };
  return <details><summary>Пересмотреть привязку</summary><label>Причина<input value={reason} onChange={e => setReason(e.target.value)} /></label>
    <div className="row">{status !== 'candidate' && <button className="secondary" disabled={busy || !reason.trim()} onClick={() => void change('candidate')}>Вернуть на проверку</button>}
      {status !== 'rejected' && <button className="secondary" disabled={busy || !reason.trim()} onClick={() => void change('rejected')}>Отклонить привязку</button>}</div>
    {notice && <p role="status">{notice}</p>}
  </details>;
}
