import React, { useState, useRef, useContext, useEffect, useCallback, memo } from 'react';
import {
  Activity, ArrowDown, ArrowRight, ArrowUp, Ban, Bot, Brain, Calculator, ChartColumn,
  Check, CheckCheck, ChevronDown, ChevronUp, CircleCheck, CircleCheckBig, CircleX,
  ClipboardList, Cog, Download, FileSpreadsheet, FileText, Gauge, History, Hourglass,
  Info, Lightbulb, LoaderCircle, MessageSquare, Minus, Moon, Package, Pencil, Play,
  Plus, RefreshCw, Rocket, RotateCcw, Save, Scale, SkipForward, Sparkles, Spade, Sun,
  Target, Telescope, Trash2, TrendingDown, TrendingUp, TriangleAlert, Users, Wrench, X,
} from 'lucide-react';
import { ThemeContext } from './context/ThemeContext';
import './App.css';

const API = 'http://localhost:8000';

// ─── Sistema de ícones ───────────────────────────────────────────────────────
// Tamanhos padronizados: 16px inline · 18px em botões · 14px em chips/badges.
// Ícones decorativos recebem aria-hidden; botões só de ícone levam aria-label próprio.
const ICO      = { size: 16, strokeWidth: 1.75, 'aria-hidden': 'true' };
const ICO_BTN  = { size: 18, strokeWidth: 1.75, 'aria-hidden': 'true' };
const ICO_CHIP = { size: 14, strokeWidth: 2,    'aria-hidden': 'true' };
const ICO_LG   = { size: 40, strokeWidth: 1.25, 'aria-hidden': 'true' };

// Ícone derivado do TIPO do evento SSE — nunca de emoji embutido na mensagem.
// A cor de cada tipo continua vindo do CSS (.log-{type}), preservando o código de cores.
const LOG_ICONS = {
  start:         Rocket,
  info:          Info,
  progress:      Hourglass,
  analyzing:     Brain,
  step:          Cog,
  success:       CircleCheck,
  complete:      CircleCheckBig,
  imputed:       Sparkles,
  justification: MessageSquare,
  error:         CircleX,
};

// Identidade de um item entre CÓPIAS (draft × backlog global) — o rank difere de um lado
// para o outro. Precisa bater exatamente com `_item_key()` do backend.
const itemKey = (it) =>
  `${(it?.title || '').trim().toLowerCase()}::${(it?.description || '').trim().toLowerCase()}`;

// Duração legível para os tempos do log (estimado e decorrido)
const fmtDur = (secs) => {
  const n = Math.max(0, Math.round(secs || 0));
  if (n < 60) return `${n}s`;
  const m = Math.floor(n / 60), r = n % 60;
  return r ? `${m}min ${r}s` : `${m}min`;
};

// ── Nomes de priorização ─────────────────────────────────────────────────────
// O backend deriva o nome do arquivo quando nenhum é informado; a checagem de
// colisão aqui é só para AVISAR — nunca bloqueia a execução.
const normName   = (s) => (s || '').trim().toLowerCase();
const baseNameOf = (filename) => (filename || '').replace(/\.[^.]+$/, '').trim() || 'Nova Priorização';

const suggestFreeName = (base, existing) => {
  const taken = new Set((existing || []).map(p => normName(p.name)));
  if (!taken.has(normName(base))) return base;
  let n = 2;
  while (taken.has(normName(`${base} (${n})`))) n++;
  return `${base} (${n})`;
};

// ─── Logo HAPM ───────────────────────────────────────────────────────────────
// Os três motores (Quantitativo, Semântico, Estratégico) convergindo em um único
// indicador de prioridade. Usa as variáveis de cor do design system (light/dark).
const HapmLogo = ({ size = 36 }) => (
  <svg className="hapm-logo" width={size} height={size} viewBox="0 0 36 36" fill="none"
       role="img" aria-label="HAPM">
    <rect x=".5" y=".5" width="35" height="35" rx="9"
          fill="var(--primary-light)" stroke="var(--border-strong)" />
    <path d="M10 10.5C17 10.5 17 18 23.5 18" stroke="var(--engine-q)" strokeWidth="2.2" strokeLinecap="round" />
    <path d="M10 18H23.5"                    stroke="var(--engine-s)" strokeWidth="2.2" strokeLinecap="round" />
    <path d="M10 25.5C17 25.5 17 18 23.5 18"  stroke="var(--engine-e)" strokeWidth="2.2" strokeLinecap="round" />
    <circle cx="10" cy="10.5" r="2.6" fill="var(--engine-q)" />
    <circle cx="10" cy="18"   r="2.6" fill="var(--engine-s)" />
    <circle cx="10" cy="25.5" r="2.6" fill="var(--engine-e)" />
    <circle cx="25.6" cy="18" r="4.4" fill="var(--primary)" />
  </svg>
);

const todayLocalISO = () => {
  const d = new Date();
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
  return d.toISOString().slice(0, 10);
};

// ─── Questões da retrospectiva (baseadas no doc de avaliação do TCC) ─────────
const RETRO_QUESTIONS = [
  { id:'q1', dim:'2.1 · Alinhamento PO/IA vs Execução',
    text:'A funcionalidade entregue reflete a intenção original descrita no backlog?',
    opts:['Sim, completamente','Parcialmente','Não'] },
  { id:'q2', dim:'2.1 · Alinhamento PO/IA vs Execução',
    text:'Houve mudanças de entendimento que impactaram o esforço estimado?',
    opts:['Não','Sim — impacto baixo','Sim — impacto alto'] },
  { id:'q3', dim:'2.2 · Acurácia das Estimativas',
    text:'A equipe tendeu a subestimar ou superestimar o esforço desta tarefa?',
    opts:['Estimativa correta','Subestimou o esforço','Superestimou o esforço'] },
  { id:'q4', dim:'2.2 · Acurácia das Estimativas',
    text:'Houve influência de fatores externos (prazo, urgência, dependências)?',
    opts:['Não','Sim — baixa influência','Sim — alta influência'] },
  { id:'q5', dim:'2.3 · Eficiência de Priorização',
    text:'Esta tarefa deveria ter sido incluída nesta sprint?',
    opts:['Sim, definitivamente','Sim, mas poderia esperar','Não deveria ter sido priorizada'] },
];

// ─── FeatureCard — fora do App para evitar re-criação e perda de foco ────────
const FeatureCard = memo(({ item, feedback, onFeedbackChange, onSPChange }) => {
  const fb        = feedback || {};
  const actual    = parseFloat(fb.actual);
  const estimated = item.effort_story_points || 0;
  const delta     = !isNaN(actual) ? actual - estimated : null;

  const formatFeedback = () => {
    const answers = RETRO_QUESTIONS.map(q => `[${q.id.toUpperCase()}: ${fb[q.id] || '—'}]`).join(' ');
    const obs = fb.obs ? ` Obs: ${fb.obs}` : '';
    return answers + obs;
  };

  // Atualiza team_feedback concatenado sempre que qualquer campo muda
  useEffect(() => {
    onFeedbackChange(item.priority_rank, 'team_feedback', formatFeedback());
  }, [fb.q1, fb.q2, fb.q3, fb.q4, fb.q5, fb.obs]);

  return (
    <div className={`fcard ${!isNaN(actual) ? 'fcard--done' : ''}`}>
      <div className="fcard-top">
        <div>
          <span className="fcard-rank">#{item.priority_rank}</span>
          <h4 className="fcard-title">{item.title}</h4>
        </div>
        <div className="fcard-est">
          <span className="est-label">PLANEJADO</span>
          <span className="est-val">{estimated} SP</span>
        </div>
      </div>

      {item.ai_justification && <p className="fcard-just">{item.ai_justification}</p>}

      {/* SP real */}
      <div className="fcard-sp-row">
        <div className="sp-group">
          <label className="inp-label">ESFORÇO REAL (SP)</label>
          <div className="sp-stepper">
            <button className="sp-btn" aria-label="Diminuir esforço real em 1 SP"
              onClick={() => onSPChange(item.priority_rank, -1)}><Minus {...ICO} /></button>
            <input type="number" className="sp-inp" value={fb.actual || ''} placeholder="—" min="0"
              onChange={e => onFeedbackChange(item.priority_rank, 'actual', e.target.value)} />
            <button className="sp-btn" aria-label="Aumentar esforço real em 1 SP"
              onClick={() => onSPChange(item.priority_rank, 1)}><Plus {...ICO} /></button>
          </div>
          {delta !== null && (
            <span className={`delta-chip ${delta > 0 ? 'delta-over' : delta < 0 ? 'delta-under' : 'delta-ok'}`}>
              {delta > 0 ? `+${delta}` : delta === 0 ? '±0' : delta} SP
              {delta > 0 ? <ArrowUp {...ICO_CHIP} /> : delta < 0 ? <ArrowDown {...ICO_CHIP} /> : <Check {...ICO_CHIP} />}
            </span>
          )}
        </div>
        {(item.estimated_hours_team != null || item.suggested_hours_ai != null) && (
          <div className="sp-group">
            <label className="inp-label">ESTIMATIVAS DE TEMPO</label>
            <div className="hours-compare">
              {item.estimated_hours_team != null && (
                <span className="hc-chip hc-team" title="Estimativa consolidada da equipe (Planning Poker)">
                  <Users {...ICO_CHIP} />{item.estimated_hours_team} h
                </span>
              )}
              {item.suggested_hours_ai != null && (
                <span className="hc-chip hc-ai" title="Sugestão da IA (histórias similares do histórico)">
                  <Bot {...ICO_CHIP} />{item.suggested_hours_ai} h
                </span>
              )}
            </div>
          </div>
        )}
        <div className="sp-group">
          <label className="inp-label">HORAS REAIS (opcional)</label>
          <input type="number" className="hours-inp" min="0" step="0.5" placeholder="—"
            value={fb.actualHours || ''}
            onChange={e => onFeedbackChange(item.priority_rank, 'actualHours', e.target.value)} />
        </div>
      </div>

      {/* Questões estruturadas */}
      <div className="fcard-questions">
        {RETRO_QUESTIONS.map(q => (
          <div key={q.id} className="retro-q">
            <div className="retro-q-dim">{q.dim}</div>
            <p className="retro-q-text">{q.text}</p>
            <div className="retro-q-opts">
              {q.opts.map(opt => (
                <button key={opt}
                  className={`retro-opt ${fb[q.id] === opt ? 'retro-opt--selected' : ''}`}
                  onClick={() => onFeedbackChange(item.priority_rank, q.id, opt)}>
                  {opt}
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>

      {/* Observações livres */}
      <div className="fb-group" style={{ marginTop: '1rem' }}>
        <label className="inp-label">OBSERVAÇÕES ADICIONAIS (opcional)</label>
        <textarea className="fb-ta" rows={2}
          placeholder="Fatores técnicos, contexto adicional, descobertas relevantes…"
          value={fb.obs || ''}
          onChange={e => onFeedbackChange(item.priority_rank, 'obs', e.target.value)} />
      </div>
    </div>
  );
});

// ─── App principal ────────────────────────────────────────────────────────────
function App() {
  const { theme, toggleTheme } = useContext(ThemeContext);

  const [activeTab, setActiveTab]   = useState('planning');
  const [ollamaStatus, setOllamaStatus] = useState(null);

  // Planning
  const [file, setFile]             = useState(null);
  const [loading, setLoading]       = useState(false);
  const [processingLogs, setProcessingLogs] = useState([]);
  const [processingProgress, setProcessingProgress] = useState(null);
  const [batchWait, setBatchWait] = useState(null);   // { elapsed, eta } durante a chamada em lote
  const [prioName, setPrioName]   = useState('');     // nome escolhido para desambiguar homônimas
  const [results, setResults]       = useState(null);
  const [expandedRow, setExpandedRow] = useState(null);
  const [selectedRanks, setSelectedRanks] = useState(new Set());
  const [velocityInfo, setVelocityInfo]   = useState(null);

  // Priorizações salvas (drafts)
  const [prioritizations, setPrioritizations] = useState([]);
  const [currentPrioritizationId, setCurrentPrioritizationId] = useState(null);
  const [editingPrioId, setEditingPrioId]     = useState(null);
  const [editingPrioName, setEditingPrioName] = useState('');
  const [deletePrioId, setDeletePrioId]       = useState(null);

  // Incorporação de pendências do backlog global a uma priorização de upload
  const [globalItems, setGlobalItems] = useState([]);
  const [globalOpen, setGlobalOpen]   = useState(false);
  const [globalBusy, setGlobalBusy]   = useState(false);

  // Execução ao vivo (upload/repriorização) — independente do que está sendo visualizado
  const [liveRun, setLiveRun] = useState(null);   // { source:'upload'|'reprioritize', prioId, label, done, result, resultPrioId }
  const [viewingLive, setViewingLiveState] = useState(true);
  const viewingLiveRef = useRef(true);            // o loop do stream lê via ref (o closure ficaria obsoleto)
  const setViewingLive = (v) => { viewingLiveRef.current = v; setViewingLiveState(v); };
  const fileInputRef  = useRef(null);
  const logsEndRef    = useRef(null);

  // Sprint
  const [sprintPhase, setSprintPhase]       = useState('idle');
  const [currentSprintId, setCurrentSprintId] = useState(null);
  const [currentSprintName, setCurrentSprintName] = useState('');
  const [sprintBacklog, setSprintBacklog]   = useState(null);
  const [featureMap, setFeatureMap]         = useState({});
  const [retroFeedback, setRetroFeedback]   = useState({});
  const [retroInsights, setRetroInsights]   = useState(null);
  const [retroLogs, setRetroLogs]           = useState([]);
  const [retroLoading, setRetroLoading]     = useState(false);
  const [sprintEndDate, setSprintEndDate]   = useState(todayLocalISO);
  const [showCancelModal, setShowCancelModal] = useState(false);

  // Estimativa (Planning Poker local — máquina única, votos por revezamento)
  const [voterNames, setVoterNames]     = useState(['Membro 1', 'Membro 2', 'Membro 3']);
  const [voters, setVoters]             = useState([]);   // vazio = setup da sessão ainda não concluído
  const [votes, setVotes]               = useState({});   // { [rank]: { [voterIdx]: number } }
  const [voteDrafts, setVoteDrafts]     = useState({});   // { "rank:voterIdx": string } — valor digitado antes do OK
  const [consolidated, setConsolidated] = useState({});   // { [rank]: string } — override manual da mediana

  // Sugestões da IA (ocultas até a revelação dos votos — anti-ancoragem)
  const [aiSuggestions, setAiSuggestions] = useState({}); // { [rank]: { hours, similar, justification, noHistory } }
  const [aiLogs, setAiLogs]           = useState([]);
  const [aiLoading, setAiLoading]     = useState(false);
  const [aiProgress, setAiProgress]   = useState(null);
  const [aiDone, setAiDone]           = useState(false);

  // Sprint name modal
  const [showSprintModal, setShowSprintModal] = useState(false);
  const [pendingSprintName, setPendingSprintName] = useState('');

  // History
  const [sprintHistory, setSprintHistory]   = useState([]);
  const [strategicContext, setStrategicContext] = useState('');
  const [contextLoaded, setContextLoaded]   = useState(false);  // evita falso aviso de "sem contexto" antes do fetch
  const [contextSaving, setContextSaving]   = useState(false);
  const [showResetModal, setShowResetModal] = useState(false);

  // Pesos da fusão (percentuais inteiros — soma sempre 100)
  const [weights, setWeights]           = useState({ q: 40, s: 40, e: 20 });
  const [weightsSaving, setWeightsSaving] = useState(false);

  // Dashboard
  const [dashboard, setDashboard] = useState(null);

  // Auto-scroll logs
  useEffect(() => { logsEndRef.current?.scrollIntoView({ behavior: 'smooth' }); }, [processingLogs]);
  useEffect(() => { checkOllama(); recoverActiveSprint(); fetchPrioritizations(); }, []);
  useEffect(() => { if (activeTab === 'history' || activeTab === 'sprints') { fetchHistory(); }
                    // Contexto e pesos são pré-condições da priorização: a Planning precisa deles
                    // carregados para exibir a faixa de configuração ANTES da execução, não só o Histórico.
                    if (activeTab === 'history' || activeTab === 'planning') { fetchContext(); fetchWeights(); }
                    if (activeTab === 'planning') fetchPrioritizations();
                    if (activeTab === 'dashboard') fetchDashboard();
                    if (activeTab === 'sprints' && sprintPhase === 'idle') recoverActiveSprint(); }, [activeTab]);

  const checkOllama = async () => {
    try { const r = await fetch(`${API}/health/ollama`); setOllamaStatus(await r.json()); }
    catch { setOllamaStatus({ status: 'offline' }); }
  };

  const addLog = useCallback((message, type = 'info') => {
    const time = new Date().toLocaleTimeString('pt-BR', { hour:'2-digit', minute:'2-digit', second:'2-digit' });
    setProcessingLogs(prev => [...prev, { message, type, time }]);
  }, []);

  const addRetroLog = useCallback((message, type = 'info') => {
    const time = new Date().toLocaleTimeString('pt-BR', { hour:'2-digit', minute:'2-digit', second:'2-digit' });
    setRetroLogs(prev => [...prev, { message, type, time }]);
  }, []);

  const addAiLog = useCallback((message, type = 'info') => {
    const time = new Date().toLocaleTimeString('pt-BR', { hour:'2-digit', minute:'2-digit', second:'2-digit' });
    setAiLogs(prev => [...prev, { message, type, time }]);
  }, []);

  const fetchHistory = async () => {
    try { const r = await fetch(`${API}/sprints`); setSprintHistory(await r.json()); } catch {}
  };
  const fetchContext = async () => {
    try { const r = await fetch(`${API}/strategic-context`); const d = await r.json(); setStrategicContext(d.content || ''); setContextLoaded(true); } catch {}
  };
  const fetchDashboard = async () => {
    try { const r = await fetch(`${API}/dashboard`); setDashboard(await r.json()); } catch {}
  };

  const fetchWeights = async () => {
    try {
      const r = await fetch(`${API}/weights`); const d = await r.json();
      const q = Math.round((d.quantitative_weight ?? 0.4) * 100);
      const s = Math.round((d.semantic_weight ?? 0.4) * 100);
      setWeights({ q, s, e: 100 - q - s });
    } catch {}
  };

  // Move um slider e redistribui o restante proporcionalmente entre os outros dois (soma sempre 100)
  const handleWeightChange = (key, rawVal) => {
    const val = Math.max(0, Math.min(100, Math.round(rawVal)));
    setWeights(prev => {
      const others = ['q', 's', 'e'].filter(k => k !== key);
      const rest = 100 - val;
      const prevSum = prev[others[0]] + prev[others[1]];
      const a = prevSum <= 0 ? Math.round(rest / 2)
                             : Math.min(rest, Math.round(rest * prev[others[0]] / prevSum));
      return { ...prev, [key]: val, [others[0]]: a, [others[1]]: rest - a };
    });
  };

  const handleSaveWeights = async () => {
    setWeightsSaving(true);
    try {
      const body = {
        quantitative_weight: weights.q / 100,
        semantic_weight:     weights.s / 100,
        strategic_weight:    weights.e / 100,
      };
      const r = await fetch(`${API}/weights`,
        { method:'PUT', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body) });
      if (!r.ok) { const err = await r.json(); alert(err.detail || 'Erro ao salvar pesos.'); setWeightsSaving(false); return; }
      setTimeout(() => setWeightsSaving(false), 1500);
    } catch { setWeightsSaving(false); alert('Erro ao salvar pesos.'); }
  };
  const fetchVelocity = async () => {
    try { const r = await fetch(`${API}/sprints/velocity`); setVelocityInfo(await r.json()); } catch {}
  };
  useEffect(() => { if (results) fetchVelocity(); }, [results]);

  // ── Priorizações salvas (drafts) ───────────────────────────────────────────
  const fetchPrioritizations = async () => {
    try { const r = await fetch(`${API}/prioritizations`); setPrioritizations(await r.json()); } catch {}
  };

  // Backlog global: existe no máximo um. Seus itens ficam disponíveis para incorporação
  // enquanto uma priorização de upload estiver aberta na tabela de resultados.
  const globalPrio = prioritizations.find(p => p.origin === 'leftover');
  useEffect(() => {
    const gid = globalPrio?.id;
    if (!gid) { setGlobalItems([]); return; }
    let cancelled = false;
    (async () => {
      try {
        const r = await fetch(`${API}/prioritizations/${gid}`);
        if (!r.ok) return;
        const d = await r.json();
        if (!cancelled) setGlobalItems(d.result?.backlog || []);
      } catch {}
    })();
    return () => { cancelled = true; };
  }, [globalPrio?.id, globalPrio?.item_count]);

  const loadPrioritization = async (id) => {
    if (loading && liveRun?.prioId === id) { returnToLive(); return; }   // clicar no item em execução volta ao vivo
    try {
      const r = await fetch(`${API}/prioritizations/${id}`);
      if (!r.ok) return;
      const d = await r.json();
      setResults(d.result);
      setSelectedRanks(new Set((d.result.backlog || []).map(i => i.priority_rank)));
      setCurrentPrioritizationId(d.id);
      setExpandedRow(null); setFile(null);
      if (loading || liveRun) {
        setViewingLive(false);   // preserva logs/progresso da execução — o banner permite voltar
      } else {
        setProcessingLogs([]); setProcessingProgress(null);
      }
    } catch {}
  };

  const startRenamePrio = (p) => { setEditingPrioId(p.id); setEditingPrioName(p.name); };

  const commitRenamePrio = async () => {
    const id = editingPrioId, name = editingPrioName.trim();
    setEditingPrioId(null);
    if (!id || !name) return;
    try {
      const r = await fetch(`${API}/prioritizations/${id}`,
        { method:'PATCH', headers:{'Content-Type':'application/json'}, body:JSON.stringify({ name }) });
      if (r.ok) setPrioritizations(prev => prev.map(p => p.id === id ? { ...p, name } : p));
    } catch {}
  };

  const handleDeletePrioritization = async () => {
    const id = deletePrioId;
    setDeletePrioId(null);
    try {
      const r = await fetch(`${API}/prioritizations/${id}`, { method:'DELETE' });
      if (!r.ok) return;
      setPrioritizations(prev => prev.filter(p => p.id !== id));
      if (currentPrioritizationId === id) {
        setCurrentPrioritizationId(null); setResults(null); setSelectedRanks(new Set()); setExpandedRow(null);
      }
    } catch {}
  };

  // Reconstrói a sprint ativa a partir do banco (ex.: após reload da página).
  // Sem isso, o React perde o estado mas o backend segue bloqueando novas sprints (409).
  const recoverActiveSprint = async () => {
    try {
      const r = await fetch(`${API}/sprints`);
      const sprints = await r.json();
      setSprintHistory(sprints);
      const active = sprints.find(s => s.status === 'active');
      if (!active) return;

      const fr = await fetch(`${API}/sprints/${active.id}/features`);
      if (!fr.ok) return;
      const data = await fr.json();
      const backlog = (data.features || [])
        .slice()
        .sort((a, b) => (a.priority_rank || 0) - (b.priority_rank || 0))
        .map(f => ({
          priority_rank:        f.priority_rank,
          title:                f.title,
          effort_story_points:  f.estimated_effort,
          priority_category:    f.priority_category,
          final_priority_score: f.final_priority_score,
          estimated_hours_team: f.estimated_hours_team,
          suggested_hours_ai:   f.suggested_hours_ai,
        }));
      const map = {}; (data.features || []).forEach(f => { map[f.title] = f.id; });

      // Restaura sugestões da IA persistidas (justificativa/similares só existem na sessão em que foram geradas)
      const restored = {};
      (data.features || []).forEach(f => {
        if (f.suggested_hours_ai != null && f.priority_rank != null) {
          restored[f.priority_rank] = { hours: f.suggested_hours_ai, similar: [], justification: null };
        }
      });
      if (Object.keys(restored).length > 0) { setAiSuggestions(restored); setAiDone(true); }

      setCurrentSprintId(active.id); setCurrentSprintName(active.name);
      setSprintBacklog(backlog); setFeatureMap(map);
      // Estimativas ainda não confirmadas/puladas → retoma na fase de estimativa
      setSprintPhase(data.sprint?.estimated_at ? 'active' : 'estimating');
    } catch {}
  };

  // ── Handlers: Planning ─────────────────────────────────────────────────────
  // Consome o SSE do pipeline de priorização — upload e repriorização compartilham os mesmos eventos
  const consumePrioritizationStream = async (response) => {
    const modelName = ollamaStatus?.active_model || 'llama3';
    const reader = response.body.getReader(); const decoder = new TextDecoder(); let buffer = '';
    while (true) {
      const { done, value } = await reader.read(); if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n'); buffer = lines.pop() ?? '';
      for (const line of lines) {
        if (!line.startsWith('data: ')) continue;
        try {
          const ev = JSON.parse(line.slice(6));
          if (ev.type === 'start') {
            setProcessingProgress({ current:0, total:ev.total });
            setBatchWait(null);
            addLog(`Iniciando análise de ${ev.total} features com Ollama/${modelName}`, 'start');
            if (ev.eta_seconds) {
              // Premissa declarada: sem detectar o modo de execução, a estimativa é a de CPU
              const basis = ev.eta_basis === 'gpu'  ? 'medido com offload em GPU'
                          : ev.eta_basis === 'cpu'  ? 'medido em CPU'
                          : 'estimativa de CPU — modo de execução não detectado';
              addLog(`Tempo estimado: ~${fmtDur(ev.eta_seconds)} — análise comparativa em lote, chamada única (${basis})`, 'info');
            }
          } else if (ev.type === 'batch_progress') {
            setBatchWait({ elapsed: ev.elapsed, eta: ev.eta_seconds });
          } else if (ev.type === 'batch_done') {
            setBatchWait(null);
            addLog(`Lote concluído em ${fmtDur(ev.elapsed)}.`, 'success');
          } else if (ev.type === 'analyzing') {
            setBatchWait(null);
            setProcessingProgress({ current:ev.current-1, total:ev.total, feature:ev.feature });
            addLog(`[${ev.current}/${ev.total}] Analisando: "${ev.feature}"`, 'progress');
          } else if (ev.type === 'feature_done') {
            setProcessingProgress(p => ({ ...p, current:ev.current }));
            addLog(`"${ev.feature}" → Inovação: ${ev.scores.innovation} | Risco: ${ev.scores.risk} | Valor: ${ev.scores.value}`, 'success');
            if (ev.imputed?.length > 0) {
              const fields = ev.imputed.map(i => `${i.key}=${i.value}`).join(', ');
              addLog(`Data Imputation — a IA inferiu ${ev.imputed.length} campo(s) ausente(s): ${fields}`, 'imputed');
            }
            if (ev.justification) addLog(ev.justification, 'justification');
          } else if (ev.type === 'step') {
            addLog(ev.message, 'step');
          } else if (ev.type === 'complete') {
            setProcessingProgress(p => ({ ...p, current:p?.total ?? 0 }));
            setBatchWait(null);
            addLog(`Priorização concluída! ${ev.result.backlog.length} features ranqueadas.`, 'complete');
            setLoading(false);
            fetchPrioritizations();
            if (viewingLiveRef.current) {
              setResults(ev.result);
              setSelectedRanks(new Set(ev.result.backlog.map(i => i.priority_rank)));
              setCurrentPrioritizationId(ev.prioritization_id ?? null);
              setLiveRun(null);
            } else {
              // usuário está vendo outra coisa: guarda o resultado — o banner vira "clique para ver"
              setLiveRun(prev => prev ? { ...prev, done: true, result: ev.result, resultPrioId: ev.prioritization_id ?? null } : null);
            }
          }
        } catch {}
      }
    }
  };

  const handleUpload = async () => {
    if (!file || loading) return;
    const chosenName = prioName.trim();
    setLoading(true); setProcessingLogs([]); setResults(null); setProcessingProgress(null); setExpandedRow(null);
    setBatchWait(null); setCurrentPrioritizationId(null);
    setLiveRun({ source:'upload', prioId:null, label:chosenName || file.name, done:false, result:null, resultPrioId:null });
    setViewingLive(true);
    const formData = new FormData(); formData.append('file', file);
    if (chosenName) formData.append('name', chosenName);   // vazio → backend deriva do arquivo
    try {
      const response = await fetch(`${API}/upload-and-prioritize`, { method:'POST', body:formData });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      await consumePrioritizationStream(response);
    } catch (error) { addLog(`Erro: ${error.message}`, 'error'); setLoading(false); setLiveRun(null); setBatchWait(null); }
  };

  const handleReprioritize = async (p) => {
    if (loading) return;
    setLoading(true); setProcessingLogs([]); setResults(null); setProcessingProgress(null); setExpandedRow(null); setFile(null);
    setBatchWait(null); setCurrentPrioritizationId(null);
    setLiveRun({ source:'reprioritize', prioId:p.id, label:p.name, done:false, result:null, resultPrioId:null });
    setViewingLive(true);
    addLog(`Repriorizando "${p.name}" com o contexto estratégico e as diretrizes de calibragem atuais…`, 'start');
    try {
      const response = await fetch(`${API}/prioritizations/${p.id}/reprioritize`, { method:'POST' });
      if (!response.ok) {
        const err = await response.json().catch(() => ({}));
        addLog(err.detail || `HTTP ${response.status}`, 'error');
        setLoading(false); setLiveRun(null); return;
      }
      await consumePrioritizationStream(response);
    } catch (error) { addLog(`Erro: ${error.message}`, 'error'); setLoading(false); setLiveRun(null); setBatchWait(null); }
  };

  // Volta à visão ao vivo (execução em andamento ou resultado recém-concluído)
  const returnToLive = () => {
    setActiveTab('planning');
    setViewingLive(true);
    if (liveRun?.done && liveRun.result) {
      setResults(liveRun.result);
      setSelectedRanks(new Set(liveRun.result.backlog.map(i => i.priority_rank)));
      setCurrentPrioritizationId(liveRun.resultPrioId ?? liveRun.prioId ?? null);
      setExpandedRow(null);
      setLiveRun(null);
    } else {
      setResults(null); setCurrentPrioritizationId(null); setExpandedRow(null);
    }
  };

  // ── Seleção de subconjunto para a sprint ───────────────────────────────────
  const selectedItems = (results?.backlog || []).filter(i => selectedRanks.has(i.priority_rank));
  const selectedSP    = selectedItems.reduce((sum, i) => sum + (i.effort_story_points || 0), 0);

  const toggleSelected = useCallback((rank) => {
    setSelectedRanks(prev => {
      const next = new Set(prev);
      next.has(rank) ? next.delete(rank) : next.add(rank);
      return next;
    });
  }, []);

  const toggleSelectAll = () => {
    setSelectedRanks(prev => prev.size === (results?.backlog?.length || 0)
      ? new Set()
      : new Set((results?.backlog || []).map(i => i.priority_rank)));
  };

  // ── Incorporação de pendências do backlog global ───────────────────────────
  // Quais itens do global já estão dentro da priorização aberta (casa por título+descrição:
  // o rank do item muda ao entrar no draft, então não serve como identidade).
  const includedKeys = new Set((results?.backlog || []).filter(i => i.from_global).map(itemKey));

  const toggleGlobalItem = async (rank) => {
    if (!currentPrioritizationId || globalBusy || loading) return;
    const ranks = new Set(globalItems.filter(it => includedKeys.has(itemKey(it))).map(it => it.priority_rank));
    ranks.has(rank) ? ranks.delete(rank) : ranks.add(rank);

    // O backend reordena por score e reatribui ranks — a seleção de escopo precisa ser
    // remapeada por identidade, senão marcaria as features erradas.
    const prevKeys    = new Set((results?.backlog || []).map(itemKey));
    const prevSelKeys = new Set(selectedItems.map(itemKey));

    setGlobalBusy(true);
    try {
      const r = await fetch(`${API}/prioritizations/${currentPrioritizationId}/global-items`, {
        method:'PUT', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({ ranks: [...ranks] }),
      });
      if (r.ok) {
        const d = await r.json();
        const backlog = d.result?.backlog || [];
        setResults(d.result);
        setSelectedRanks(new Set(backlog
          .filter(i => prevKeys.has(itemKey(i)) ? prevSelKeys.has(itemKey(i)) : true)   // recém-incorporado entra marcado
          .map(i => i.priority_rank)));
        setExpandedRow(null);
        fetchPrioritizations();
      }
    } catch {}
    setGlobalBusy(false);
  };

  // ── Sprint name modal ──────────────────────────────────────────────────────
  const openSprintModal = () => {
    const next = (sprintHistory.length + 1);
    setPendingSprintName(`Sprint ${next}`);
    setShowSprintModal(true);
  };

  const handleStartSprint = async () => {
    setShowSprintModal(false);
    const backlogToSend = selectedItems;
    try {
      const payload = { sprint_name: pendingSprintName.trim() || undefined, backlog: backlogToSend,
                        prioritization_id: currentPrioritizationId || undefined };
      const res  = await fetch(`${API}/sprints/create`, { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload) });
      if (!res.ok) { const err = await res.json(); alert(err.detail || 'Erro ao criar Sprint.'); return; }
      const data = await res.json();
      setCurrentSprintId(data.sprint_id); setCurrentSprintName(data.sprint_name);
      setSprintBacklog(backlogToSend);
      const map = {}; (data.feature_map || []).forEach(f => { map[f.title] = f.db_id; }); setFeatureMap(map);
      // Refetch em vez de update otimista: o backlog global encolhe/some ao ser promovido, não vira 'promoted'
      fetchPrioritizations();
      resetEstimationSession();
      setSprintPhase('estimating'); setActiveTab('sprints');
    } catch { alert('Erro ao criar Sprint.'); }
  };

  // ── Estimativa (Planning Poker) ────────────────────────────────────────────
  const resetEstimationSession = () => {
    setVoters([]); setVotes({}); setVoteDrafts({}); setConsolidated({});
    setVoterNames(['Membro 1', 'Membro 2', 'Membro 3']);
    setAiSuggestions({}); setAiLogs([]); setAiLoading(false); setAiProgress(null); setAiDone(false);
  };

  const handleGenerateSuggestions = async () => {
    if (aiLoading || !currentSprintId) return;
    setAiLoading(true); setAiLogs([]); setAiProgress(null);
    const rankByFeatureId = {};
    (sprintBacklog || []).forEach(it => {
      const fid = featureMap[it.title];
      if (fid) rankByFeatureId[fid] = it.priority_rank;
    });
    try {
      const response = await fetch(`${API}/sprints/${currentSprintId}/suggest-estimates`, { method:'POST' });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const reader = response.body.getReader(); const decoder = new TextDecoder(); let buffer = '';
      while (true) {
        const { done, value } = await reader.read(); if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n'); buffer = lines.pop() ?? '';
        for (const line of lines) {
          if (!line.startsWith('data: ')) continue;
          try {
            const ev = JSON.parse(line.slice(6));
            if (ev.type === 'start') {
              setAiProgress({ current:0, total:ev.total });
              if (ev.history_count > 0) {
                addAiLog(`Gerando sugestões para ${ev.total} histórias com base em ${ev.history_count} item(ns) concluído(s) do histórico…`, 'start');
                addAiLog(`Tempo estimado: ~${ev.estimated_seconds}s (${ev.total} histórias × ~35s cada)`, 'info');
              } else {
                addAiLog('Sem histórico com horas reais — nenhuma sugestão será gerada.', 'info');
              }
            } else if (ev.type === 'analyzing') {
              setAiProgress({ current:ev.current-1, total:ev.total });
              addAiLog(`[${ev.current}/${ev.total}] Analisando similaridade: "${ev.feature}"`, 'progress');
            } else if (ev.type === 'suggestion') {
              setAiProgress({ current:ev.current, total:ev.total });
              const rank = rankByFeatureId[ev.feature_id];
              if (rank != null) {
                setAiSuggestions(prev => ({ ...prev, [rank]: {
                  hours: ev.suggested_hours, similar: ev.similar_items || [],
                  justification: ev.justification, noHistory: !!ev.no_history,
                } }));
              }
              if (ev.suggested_hours != null) {
                addAiLog(`"${ev.title}" → ${ev.suggested_hours} h (base: ${(ev.similar_items || []).join(', ') || 'histórico geral'})`, 'success');
              } else {
                addAiLog(`"${ev.title}" → sem sugestão (${ev.justification})`, 'info');
              }
            } else if (ev.type === 'complete') {
              addAiLog(ev.message, 'complete');
              setAiProgress(p => ({ ...p, current: p?.total ?? 0 }));
              setAiLoading(false); setAiDone(true);
            }
          } catch {}
        }
      }
    } catch (error) { addAiLog(`Erro: ${error.message}`, 'error'); setAiLoading(false); }
  };

  const addVoter = () => setVoterNames(prev => {
    if (prev.length >= 8) return prev;
    let n = 1;
    while (prev.includes(`Membro ${n}`)) n++;   // menor número livre — não renomeia os já editados
    return [...prev, `Membro ${n}`];
  });

  const removeVoter = (idx) => setVoterNames(prev =>
    prev.length <= 2 ? prev : prev.filter((_, i) => i !== idx));

  const median = (arr) => {
    const s = [...arr].sort((a, b) => a - b);
    const mid = Math.floor(s.length / 2);
    return s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
  };

  const castVote = (rank, idx) => {
    const v = parseFloat(voteDrafts[`${rank}:${idx}`]);
    if (isNaN(v) || v < 0) return;
    setVotes(prev => ({ ...prev, [rank]: { ...prev[rank], [idx]: v } }));
  };

  const unvote = (rank, idx) => {
    setVoteDrafts(prev => ({ ...prev, [`${rank}:${idx}`]: String(votes[rank]?.[idx] ?? '') }));
    setVotes(prev => { const nr = { ...prev[rank] }; delete nr[idx]; return { ...prev, [rank]: nr }; });
  };

  const handleRevote = (rank) => {
    setVotes(prev => ({ ...prev, [rank]: {} }));
    setConsolidated(prev => { const n = { ...prev }; delete n[rank]; return n; });
    setVoteDrafts(prev => {
      const n = { ...prev };
      voters.forEach((_, i) => delete n[`${rank}:${i}`]);
      return n;
    });
  };

  // Estimativa consolidada de uma história: override manual ou mediana dos votos (null = ainda não revelada/inválida)
  const storyConsolidated = (item) => {
    const votesFor = votes[item.priority_rank] || {};
    const allVoted = voters.length > 0 && voters.every((_, i) => votesFor[i] != null);
    if (!allVoted) return null;
    const med = median(voters.map((_, i) => votesFor[i]));
    const v = parseFloat(consolidated[item.priority_rank] ?? med);
    return isNaN(v) || v < 0 ? null : v;
  };

  const handleConfirmEstimates = async () => {
    const estimates = (sprintBacklog || []).map(item => ({
      feature_id: featureMap[item.title] || 0,
      estimated_hours_team: storyConsolidated(item),
    }));
    if (estimates.some(e => e.estimated_hours_team == null)) return;
    try {
      const res = await fetch(`${API}/sprints/${currentSprintId}/estimates`,
        { method:'PUT', headers:{'Content-Type':'application/json'}, body:JSON.stringify({ estimates }) });
      if (!res.ok) { const err = await res.json(); alert(err.detail || 'Erro ao salvar estimativas.'); return; }
      setSprintBacklog(prev => prev.map(item => ({
        ...item,
        estimated_hours_team: storyConsolidated(item),
        suggested_hours_ai:   aiSuggestions[item.priority_rank]?.hours ?? item.suggested_hours_ai ?? null,
      })));
      setSprintPhase('active');
    } catch { alert('Erro ao salvar estimativas.'); }
  };

  const handleSkipEstimation = async () => {
    try {
      const res = await fetch(`${API}/sprints/${currentSprintId}/estimates`,
        { method:'PUT', headers:{'Content-Type':'application/json'}, body:JSON.stringify({ estimates: [] }) });
      if (!res.ok) { const err = await res.json(); alert(err.detail || 'Erro ao pular estimativa.'); return; }
      setSprintBacklog(prev => prev.map(item => ({
        ...item,
        suggested_hours_ai: aiSuggestions[item.priority_rank]?.hours ?? item.suggested_hours_ai ?? null,
      })));
      setSprintPhase('active');
    } catch { alert('Erro ao pular estimativa.'); }
  };

  const handleFeedbackChange = useCallback((rank, field, value) => {
    setRetroFeedback(prev => ({ ...prev, [rank]: { ...prev[rank], [field]: value } }));
  }, []);

  const handleSPChange = useCallback((rank, delta) => {
    setRetroFeedback(prev => {
      const cur = parseFloat(prev[rank]?.actual) || 0;
      return { ...prev, [rank]: { ...prev[rank], actual: String(Math.max(0, cur + delta)) } };
    });
  }, []);

  const handleFinishSprint = async () => {
    setRetroLoading(true); setRetroLogs([]);
    const payload = (sprintBacklog || []).map(item => {
      const raw = retroFeedback[item.priority_rank]?.actual;
      const actual = parseFloat(raw);
      const hours = parseFloat(retroFeedback[item.priority_rank]?.actualHours);
      return {
        feature_id:    featureMap[item.title] || 0,
        actual_effort: isNaN(actual) ? (item.effort_story_points || 0) : actual,
        actual_hours:  isNaN(hours) ? null : hours,
        team_feedback: retroFeedback[item.priority_rank]?.team_feedback || 'Sem feedback.',
      };
    });
    try {
      const response = await fetch(`${API}/sprints/${currentSprintId}/retrospective`,
        { method:'POST', headers:{'Content-Type':'application/json'},
          body:JSON.stringify({ feedback: payload, ended_at: sprintEndDate || undefined }) });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const reader = response.body.getReader(); const decoder = new TextDecoder(); let buffer = '';
      while (true) {
        const { done, value } = await reader.read(); if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n'); buffer = lines.pop() ?? '';
        for (const line of lines) {
          if (!line.startsWith('data: ')) continue;
          try {
            const ev = JSON.parse(line.slice(6));
            if (ev.type === 'start') {
              addRetroLog(ev.message, 'start');
              addRetroLog(`Tempo estimado: ~${ev.estimated_seconds || 45}s (análise consolidada da sprint em uma única chamada ao Ollama, independente do nº de features)`, 'info');
            }
            else if (ev.type === 'step') addRetroLog(ev.message, 'step');
            else if (ev.type === 'analyzing') addRetroLog(ev.message, 'progress');
            else if (ev.type === 'complete') {
              setRetroInsights(ev.result);
              addRetroLog('Análise concluída — retrospectiva gerada pelo Scrum Master IA.', 'complete');
              setRetroLoading(false); setSprintPhase('retro');
              fetchHistory();   // reflete status closed/ended_at na tabela "Todas as Sprints" imediatamente
            }
          } catch {}
        }
      }
    } catch (error) { addRetroLog(`Erro: ${error.message}`, 'error'); setRetroLoading(false); }
  };

  const handleCancelSprint = async () => {
    try {
      const res = await fetch(`${API}/sprints/${currentSprintId}/cancel`, { method:'POST' });
      if (!res.ok) { const err = await res.json(); alert(err.detail || 'Erro ao cancelar sprint.'); return; }
      setShowCancelModal(false);
      setSprintPhase('idle'); setCurrentSprintId(null); setCurrentSprintName('');
      setSprintBacklog(null); setFeatureMap({}); setRetroFeedback({}); setRetroInsights(null);
      setRetroLogs([]); setSprintEndDate(todayLocalISO()); resetEstimationSession();
      fetchHistory();
    } catch { alert('Erro ao cancelar sprint.'); }
  };

  const handleNextCycle = () => {
    setResults(null); setSprintPhase('idle'); setCurrentSprintId(null); setCurrentSprintName('');
    setSprintBacklog(null); setSelectedRanks(new Set()); setVelocityInfo(null); setCurrentPrioritizationId(null);
    setFeatureMap({}); setRetroFeedback({}); setRetroInsights(null); setSprintEndDate(todayLocalISO());
    setProcessingLogs([]); setProcessingProgress(null); setRetroLogs([]); setFile(null);
    setExpandedRow(null); resetEstimationSession(); setActiveTab('planning'); fetchHistory();
  };

  const handleSaveContext = async () => {
    setContextSaving(true);
    try { await fetch(`${API}/strategic-context`, { method:'PUT', headers:{'Content-Type':'application/json'}, body:JSON.stringify({ content: strategicContext }) });
      setTimeout(() => setContextSaving(false), 1500); }
    catch { setContextSaving(false); alert('Erro ao salvar contexto.'); }
  };

  const handleResetDB = async () => {
    try {
      await fetch(`${API}/db/reset?confirm=CONFIRMAR`, { method:'DELETE' });
      setShowResetModal(false); setResults(null); setSprintPhase('idle'); setCurrentSprintId(null);
      setSprintBacklog(null); setSelectedRanks(new Set()); setVelocityInfo(null);
      setFeatureMap({}); setRetroFeedback({}); setRetroInsights(null); setSprintEndDate(todayLocalISO());
      setProcessingLogs([]); setProcessingProgress(null); setFile(null); resetEstimationSession();
      setPrioritizations([]); setCurrentPrioritizationId(null); setEditingPrioId(null); setDeletePrioId(null);
      setSprintHistory([]); setExpandedRow(null); setActiveTab('planning');
    } catch { alert('Erro ao resetar banco.'); }
  };

  // ── OllamaBadge ────────────────────────────────────────────────────────────
  const OllamaBadge = () => {
    if (!ollamaStatus) return null;
    const online = ollamaStatus.status === 'online';
    return (
      <div className={`ollama-badge ${online ? 'badge-ollama-online' : 'badge-ollama-offline'}`}>
        <span className="ollama-dot" />{online ? `${ollamaStatus.active_model || 'llama3'} · Online` : 'Ollama Offline'}
      </div>
    );
  };

  // ── Tabs ───────────────────────────────────────────────────────────────────
  // Ícone de status da sprint: baralho (estimativa) · atividade (execução) · concluída (retro)
  const SprintPhaseIcon = sprintPhase === 'estimating' ? Spade
                        : sprintPhase === 'active'     ? Activity
                        : sprintPhase === 'retro'      ? CheckCheck : null;
  const sprintPhaseLabel = sprintPhase === 'estimating' ? 'em estimativa'
                         : sprintPhase === 'active'     ? 'em execução'
                         : sprintPhase === 'retro'      ? 'em retrospectiva' : null;
  const TABS = [
    { id:'planning',    label:'Planning',    Icon: ClipboardList },
    { id:'sprints',     label:'Sprints',     Icon: Rocket, StatusIcon: SprintPhaseIcon,
      statusLabel: sprintPhaseLabel, highlight: sprintPhase !== 'idle' },
    { id:'dashboard',   label:'Dashboard',   Icon: TrendingUp },
    { id:'history',     label:'Histórico',   Icon: History },
    { id:'methodology', label:'Metodologia', Icon: Calculator },
  ];

  // ── LogPanel component ─────────────────────────────────────────────────────
  const LogPanel = ({ logs, loading: busy, progress, title, wait }) => (
    <div className="log-panel">
      <div className="log-header">
        <div className="log-header-l">
          <span className="log-title">{title}</span>
          {busy && <span className="live-dot" />}
        </div>
        {progress && <span className="log-prog">{progress.current}/{progress.total} features</span>}
      </div>
      {progress && (
        <div className="prog-track">
          <div className="prog-fill" style={{ width:`${Math.round((progress.current/progress.total)*100)}%` }} />
        </div>
      )}
      {/* Sinal de vida durante o lote: tempo decorrido contra o estimado. Não há
          progresso por história para mostrar — a chamada é única e responde de uma vez. */}
      {wait && (
        <div className="log-wait">
          <Hourglass {...ICO} className="lw-ico" />
          <span className="lw-txt">
            Análise comparativa em andamento — chamada única ao Ollama.
            {' '}Decorrido <strong>{fmtDur(wait.elapsed)}</strong>
            {wait.eta ? <> de ~<strong>{fmtDur(wait.eta)}</strong> estimados</> : null}.
            {' '}Os resultados das {progress?.total ?? 0} histórias aparecem todos de uma vez.
          </span>
        </div>
      )}
      <div className="log-body">
        {logs.map((log, i) => {
          const LogIcon = LOG_ICONS[log.type] || Info;   // ícone derivado do tipo do evento SSE
          return (
            <div key={i} className={`log-line log-${log.type}`}>
              <span className="log-time">{log.time}</span>
              <LogIcon size={14} strokeWidth={2} className="log-ico" aria-hidden="true" />
              <span className="log-msg">{log.message}</span>
            </div>
          );
        })}
        <div ref={logsEndRef} />
      </div>
    </div>
  );

  const fmt = (iso) => iso ? new Date(iso).toLocaleDateString('pt-BR', { day:'2-digit', month:'2-digit', year:'numeric' }) : '—';

  // Pesos reais da priorização exibida (vêm no resultado; 40/40/20 é só o fallback de resultados antigos)
  const wc = results?.weight_configuration || {};
  const wQ = wc.quantitative_weight ?? 0.4, wS = wc.semantic_weight ?? 0.4, wE = wc.strategic_weight ?? 0.2;
  const pQ = Math.round(wQ * 100), pS = Math.round(wS * 100), pE = Math.round(wE * 100);
  const fw = (w) => String(Math.round(w * 100) / 100).replace('.', ',');
  const fmtRaw = (v) => v == null ? '?' : Number(v).toLocaleString('pt-BR', { maximumFractionDigits: 2 });
  const fmtN   = (v) => v == null ? '?' : String(v).replace('.', ',');

  // Resumo do contexto estratégico vigente: primeira linha com conteúdo, sem marcação markdown.
  // Serve só para identificar QUAL contexto está ativo — a edição continua no Histórico.
  const ctxPreview = (strategicContext || '')
    .split('\n').map(l => l.replace(/^[#>\-*\s]+/, '').trim()).find(Boolean) || '';
  const hasContext   = ctxPreview.length > 0;
  const ctxUnset     = contextLoaded && !hasContext;   // só avisa depois de confirmar com o backend

  // Colisão de nome, checada na lista já carregada por GET /prioritizations — só avisa,
  // nunca bloqueia: sem nome informado o backend mantém o comportamento de derivar do arquivo.
  const uploadBaseName = file ? baseNameOf(file.name) : '';
  const nameCollisions = uploadBaseName
    ? prioritizations.filter(p => normName(p.name) === normName(uploadBaseName))
    : [];
  const latestCollision = nameCollisions.reduce(
    (acc, p) => (!acc || (p.created_at || '') > (acc.created_at || '') ? p : acc), null);

  // Priorização atualmente exibida na tabela de resultados (se veio de um draft salvo)
  const viewedPrio     = prioritizations.find(p => p.id === currentPrioritizationId);
  const viewedPromoted = viewedPrio?.status === 'promoted';

  // Itens de rodadas Min-Max distintas no mesmo conjunto → scores não comparáveis.
  // O backend é a fonte da verdade: seta o flag ao fundir origens e o limpa ao repriorizar.
  const mixedOrigins = results?.unified_analysis === false;

  // Bloco de incorporação: só faz sentido em priorização de upload ainda em rascunho
  const canIncludeGlobal = !!viewedPrio && viewedPrio.origin !== 'leftover'
                           && viewedPrio.status === 'draft' && globalItems.length > 0;

  // ── PLANNING VIEW ──────────────────────────────────────────────────────────
  const PlanningView = (
    <div className="view">
      <div className="view-header">
        <div><h2 className="view-title">Sprint Planning</h2>
          <p className="view-sub">Faça upload do backlog para iniciar a priorização híbrida com IA local</p></div>
        <button className="btn-outline" onClick={() => window.open(`${API}/template`, '_blank')}>
          <Download {...ICO_BTN} />Baixar Template Excel
        </button>
      </div>

      {/* Pré-condições da priorização, visíveis no momento da decisão (não só no Histórico):
          qual contexto estratégico alimenta o motor E e com quais pesos a fusão vai rodar. */}
      <div className={`run-config ${ctxUnset ? 'run-config--warn' : ''}`}
           role={ctxUnset ? 'status' : undefined}>
        <span className="rc-lead">Esta priorização usará</span>
        <span className="rc-seg rc-seg--ctx">
          {ctxUnset
            ? <><TriangleAlert {...ICO_CHIP} /><span className="rc-ctx-txt"><strong>Sem contexto estratégico</strong> — o alinhamento estratégico ({weights.e}% do score) ficará genérico</span></>
            : <><Target {...ICO_CHIP} /><span className="rc-ctx-txt" title={ctxPreview}>Contexto: <strong>{hasContext ? ctxPreview : 'carregando…'}</strong></span></>}
        </span>
        <span className="rc-seg">
          <Scale {...ICO_CHIP} />Pesos
          <strong className="rc-w rc-w--q">{weights.q}% Q</strong>
          <strong className="rc-w rc-w--s">{weights.s}% S</strong>
          <strong className="rc-w rc-w--e">{weights.e}% E</strong>
        </span>
        <span className="rc-seg">
          <Bot {...ICO_CHIP} />{ollamaStatus?.active_model || 'llama3'}
        </span>
        <button className="link-btn rc-edit" onClick={() => setActiveTab('history')}>
          {ctxUnset ? 'Configurar no Histórico' : 'Editar no Histórico'}
        </button>
      </div>

      <div className={`upload-zone ${loading ? 'upload-zone--busy' : ''}`} onClick={() => !loading && fileInputRef.current?.click()}>
        <input type="file" ref={fileInputRef} accept=".xlsx,.xls" style={{ display:'none' }}
          onChange={e => {
            const chosen = e.target.files[0];
            setFile(chosen);
            // Pré-preenche com uma sugestão livre só quando há colisão; sem colisão o
            // campo fica vazio e o backend deriva o nome do arquivo, como hoje.
            if (!chosen) { setPrioName(''); return; }
            const base = baseNameOf(chosen.name);
            const clashes = prioritizations.some(p => normName(p.name) === normName(base));
            setPrioName(clashes ? suggestFreeName(base, prioritizations) : '');
          }} />
        <div className="upload-icon"><FileSpreadsheet {...ICO_LG} /></div>
        <p className="upload-title">{file ? file.name : 'Clique para fazer upload do backlog (.xlsx)'}</p>
        <p className="upload-hint">Colunas: title, description + métricas opcionais (IA preenche as faltantes)</p>
        {file && !loading && (
          <button className="btn-primary" style={{ marginTop:'1rem' }} onClick={e => { e.stopPropagation(); handleUpload(); }}>
            <Play {...ICO_BTN} />Executar Modelo Híbrido HAPM
          </button>
        )}
        {loading && <div className="upload-busy"><span className="spinner" /><span>Processando com Ollama — análise comparativa em lote, chamada única</span></div>}
      </div>

      {/* Aviso de homônima: informativo, fora da zona de upload (um clique lá reabre o
          seletor de arquivo). A execução segue liberada com ou sem nome informado. */}
      {file && !loading && nameCollisions.length > 0 && (
        <div className="alert alert--warn name-dup" role="status">
          <TriangleAlert {...ICO} className="alert-ico" />
          <div className="nd-body">
            <span className="nd-msg">
              Já {nameCollisions.length === 1 ? 'existe' : 'existem'} <strong>{nameCollisions.length}</strong>{' '}
              {nameCollisions.length === 1 ? 'priorização' : 'priorizações'} com o nome <strong>{uploadBaseName}</strong>
              {latestCollision?.created_at && <> — a mais recente de <strong>{fmt(latestCollision.created_at)}</strong></>}.
              {' '}Ajuste o nome para diferenciar, ou execute assim mesmo.
            </span>
            <label className="nd-field">
              <span className="nd-label">Nome desta priorização</span>
              <input type="text" className="nd-input" value={prioName}
                placeholder={uploadBaseName}
                onChange={e => setPrioName(e.target.value)} />
            </label>
          </div>
        </div>
      )}

      {(prioritizations.length > 0 || (loading && liveRun)) && (
        <div className="pz-section">
          <div className="pz-head">
            <h3 className="section-title">Priorizações salvas</h3>
            <span className="pz-hint">Clique em uma priorização para reabri-la — nada se perde ao recarregar a página</span>
          </div>
          <div className="pz-list">
            {loading && liveRun?.source === 'upload' && (
              <div className="pz-item pz-item--running" onClick={returnToLive}>
                <div className="pz-main">
                  <span className="pz-name">{liveRun.label}</span>
                  <span className="pz-meta">priorização em andamento — clique para acompanhar ao vivo</span>
                </div>
                <div className="pz-actions">
                  <span className="pz-badge pz-badge--running"><LoaderCircle {...ICO_CHIP} className="spin-ico" />executando</span>
                </div>
              </div>
            )}
            {prioritizations.map(p => {
              const isRunning = loading && liveRun?.prioId === p.id;
              return (
              <div key={p.id}
                className={`pz-item ${currentPrioritizationId === p.id ? 'pz-item--open' : ''} ${isRunning ? 'pz-item--running' : ''} ${p.origin === 'leftover' ? 'pz-item--global' : ''}`}
                onClick={() => isRunning ? returnToLive() : loadPrioritization(p.id)}>
                <div className="pz-main">
                  {editingPrioId === p.id
                    ? <input type="text" className="pz-name-inp" value={editingPrioName} autoFocus
                        onClick={e => e.stopPropagation()}
                        onChange={e => setEditingPrioName(e.target.value)}
                        onBlur={commitRenamePrio}
                        onKeyDown={e => { if (e.key === 'Enter') commitRenamePrio(); if (e.key === 'Escape') setEditingPrioId(null); }} />
                    : <span className="pz-name">
                        {p.origin === 'leftover' && <Package {...ICO} className="pz-name-ico" />}{p.name}
                      </span>}
                  <span className="pz-meta">{p.origin === 'leftover' ? 'pendências acumuladas de promoções parciais' : (p.filename || 'sem arquivo')} · {fmt(p.created_at)} · {p.item_count} {p.item_count === 1 ? 'item' : 'itens'}{isRunning ? ' · repriorizando…' : ''}</span>
                </div>
                <div className="pz-actions" onClick={e => e.stopPropagation()}>
                  {isRunning
                    ? <span className="pz-badge pz-badge--running"><LoaderCircle {...ICO_CHIP} className="spin-ico" />executando</span>
                    : <span className={`pz-badge pz-badge--${p.status}`}>
                        {p.status === 'promoted'
                          ? <><Rocket {...ICO_CHIP} />promovida</>
                          : <><FileText {...ICO_CHIP} />rascunho</>}
                      </span>}
                  {p.origin === 'leftover' && p.status === 'draft' && !isRunning && (
                    <button className="pz-reprio-btn" disabled={loading}
                      title="Reexecuta o pipeline completo destes itens usando o contexto estratégico e as diretrizes de calibragem atuais"
                      onClick={() => handleReprioritize(p)}><RefreshCw {...ICO_CHIP} />Repriorizar com IA</button>
                  )}
                  <button className="pz-icon-btn" title="Renomear" aria-label={`Renomear ${p.name}`}
                    onClick={() => startRenamePrio(p)}><Pencil {...ICO} /></button>
                  <button className="pz-icon-btn pz-icon-btn--danger" title="Excluir" aria-label={`Excluir ${p.name}`}
                    onClick={() => setDeletePrioId(p.id)}><Trash2 {...ICO} /></button>
                </div>
              </div>
              );
            })}
          </div>
        </div>
      )}

      {deletePrioId && (
        <div className="modal-overlay"><div className="modal-box">
          <h3><Trash2 {...ICO_BTN} className="modal-ico modal-ico--danger" />Excluir priorização?</h3>
          <p>"{prioritizations.find(p => p.id === deletePrioId)?.name}" será removida <strong>permanentemente</strong>.
             Sprints já criadas a partir dela não são afetadas.</p>
          <div className="modal-actions">
            <button className="btn-outline" onClick={() => setDeletePrioId(null)}>Cancelar</button>
            <button className="btn-danger" onClick={handleDeletePrioritization}>Excluir</button>
          </div>
        </div></div>
      )}

      {processingLogs.length > 0 && viewingLive && (
        <LogPanel logs={processingLogs} loading={loading} progress={processingProgress} wait={batchWait}
          title={`Log de Processamento — Ollama/${ollamaStatus?.active_model || 'llama3'}`} />
      )}

      {results && (
        <div className="results-section">
          <div className="results-header">
            <div><h3>Priorização Concluída</h3>
              <p className="results-meta">{results.backlog.length} features · fusão {pQ}% Q + {pS}% S + {pE}% E · {ollamaStatus?.active_model || 'llama3'}</p>
            </div>
            {viewedPromoted
              ? <div className="promoted-note">
                  <CircleCheck {...ICO} className="promoted-ico" />
                  Já promovida a sprint{viewedPrio?.sprint_id ? ` #${viewedPrio.sprint_id}` : ''} ·
                  <button className="link-btn" onClick={() => setActiveTab('sprints')}>ver sprint</button>
                </div>
              : <button className="btn-primary" onClick={openSprintModal}
                  disabled={sprintPhase !== 'idle' || selectedItems.length === 0}
                  title={sprintPhase !== 'idle'
                    ? 'Encerre a sprint ativa para iniciar outra — esta priorização fica salva como rascunho'
                    : selectedItems.length === 0 ? 'Selecione ao menos uma feature' : undefined}>
                  <Rocket {...ICO_BTN} />Iniciar Sprint ({selectedItems.length})
                </button>}
          </div>

          {/* Por que não dá para iniciar uma sprint daqui: o motivo precisa estar VISÍVEL
              (tooltip exige hover — inútil em demo projetada). */}
          {(() => {
            if (viewedPromoted) return (
              <div className="results-note" role="status">
                <Info {...ICO} className="rn-ico" />
                <span>
                  Esta priorização já foi promovida{viewedPrio?.sprint_id ? ` à sprint #${viewedPrio.sprint_id}` : ''} e
                  fica preservada como registro. Para montar um novo escopo, abra outra priorização salva ou faça um novo upload.
                </span>
                <button className="link-btn" onClick={() => setActiveTab('sprints')}>ir para Sprints</button>
              </div>
            );
            if (sprintPhase !== 'idle') return (
              <div className="results-note" role="status">
                <Info {...ICO} className="rn-ico" />
                <span>
                  Sprint <strong>{currentSprintName}</strong> em andamento — encerre-a para iniciar outra.
                  Esta priorização fica salva como rascunho e pode ser reaberta a qualquer momento.
                </span>
                <button className="link-btn" onClick={() => setActiveTab('sprints')}>ir para a sprint</button>
              </div>
            );
            if (selectedItems.length === 0) return (
              <div className="results-note" role="status">
                <Info {...ICO} className="rn-ico" />
                <span>Selecione ao menos uma feature na tabela abaixo para iniciar a sprint.</span>
              </div>
            );
            return null;
          })()}

          {mixedOrigins && (
            <div className="alert alert--warn mixed-warn" role="status">
              <TriangleAlert {...ICO} className="alert-ico" />
              <span>Itens de priorizações diferentes — os scores não são diretamente comparáveis. Repriorize com IA para unificar a análise.</span>
              {viewedPrio?.status === 'draft' && !loading && (
                <button className="pz-reprio-btn" onClick={() => handleReprioritize(viewedPrio)}>
                  <RefreshCw {...ICO_CHIP} />Repriorizar com IA
                </button>
              )}
            </div>
          )}

          {/* Puxar pendências acumuladas para dentro do escopo que está sendo montado.
              A incorporação é cópia: o item só sai do global se a sprint for promovida com ele. */}
          {canIncludeGlobal && !viewedPromoted && (
            <div className="gi-block">
              <button className="gi-head" onClick={() => setGlobalOpen(o => !o)}
                      aria-expanded={globalOpen} aria-controls="gi-list">
                <span className="gi-head-title">
                  <Package {...ICO} />Incluir pendências do Backlog Global
                </span>
                <span className="gi-head-meta">
                  {globalItems.length} pendente{globalItems.length > 1 ? 's' : ''}
                  {includedKeys.size > 0 && <> · <strong>{includedKeys.size} incorporado{includedKeys.size > 1 ? 's' : ''}</strong></>}
                  {globalOpen ? <ChevronUp {...ICO} /> : <ChevronDown {...ICO} />}
                </span>
              </button>
              {globalOpen && (
                <div className="gi-list" id="gi-list">
                  <p className="gi-hint">
                    Marcar um item o traz para a tabela desta priorização, onde ele participa da seleção
                    de escopo e do cálculo de capacidade. Ele só sai do Backlog Global se a sprint for
                    iniciada com ele marcado.
                  </p>
                  {globalItems.map(it => {
                    const on = includedKeys.has(itemKey(it));
                    return (
                      <label key={it.priority_rank} className={`gi-item ${on ? 'gi-item--on' : ''}`}>
                        <input type="checkbox" className="row-check" checked={on} disabled={globalBusy || loading}
                               onChange={() => toggleGlobalItem(it.priority_rank)} />
                        <span className="gi-title">{it.title}</span>
                        {it.source_name && (
                          <span className="pz-src-chip" title={`Origem: ${it.source_name}`}>{it.source_name}</span>
                        )}
                        <span className="gi-score" title="Score da rodada em que foi priorizado">
                          {fmtN(it.final_priority_score)}
                        </span>
                        <span className="gi-sp">{fmtN(it.effort_story_points)} SP</span>
                      </label>
                    );
                  })}
                  {globalBusy && <div className="gi-busy"><span className="spinner" />atualizando priorização…</div>}
                </div>
              )}
            </div>
          )}

          {sprintPhase === 'idle' && !viewedPromoted && (() => {
            const avg  = velocityInfo?.average_velocity;
            const over = avg != null && selectedSP > avg;
            const pct  = avg ? Math.min((selectedSP / avg) * 100, 100) : 0;
            return (
              <div className={`capacity-bar ${over ? 'capacity-bar--over' : ''}`}>
                <div className="cap-head">
                  <span className="cap-label"><Gauge {...ICO_CHIP} />Capacidade da Sprint</span>
                  <span className="cap-values">
                    <strong className="cap-sp">{selectedSP} SP</strong> selecionados
                    <span className="cap-sep">·</span>{selectedItems.length}/{results.backlog.length} features
                    <span className="cap-sep">·</span>
                    {avg != null
                      ? <>velocity média: <strong>{avg} SP</strong> ({velocityInfo.closed_sprints} sprint{velocityInfo.closed_sprints > 1 ? 's' : ''} fechada{velocityInfo.closed_sprints > 1 ? 's' : ''})</>
                      : <span className="cap-nodata">sem sprints fechadas para calcular velocity</span>}
                  </span>
                </div>
                {avg != null && (
                  <>
                    <div className="prog-track cap-track"><div className="prog-fill cap-fill" style={{ width:`${pct}%` }} /></div>
                    {over && (
                      <p className="cap-warn">
                        <TriangleAlert {...ICO_CHIP} />
                        Seleção excede a velocity média em {(selectedSP - avg).toFixed(1)} SP — considere remover itens de menor prioridade.
                      </p>
                    )}
                  </>
                )}
              </div>
            );
          })()}

          <p className="results-hint">
            <Lightbulb {...ICO_CHIP} />
            Clique em qualquer feature para ver o cálculo detalhado · use os checkboxes para montar o escopo da sprint
          </p>
          <div className="table-wrapper">
            <table>
              <thead><tr>
                <th className="td-check">
                  <input type="checkbox" className="row-check" disabled={sprintPhase !== 'idle' || viewedPromoted}
                    checked={selectedRanks.size === results.backlog.length && results.backlog.length > 0}
                    onChange={toggleSelectAll} title="Selecionar todas" />
                </th>
                <th>#</th><th>Feature</th><th>Análise IA</th><th>Score</th><th title={`${pQ}% Quantitativo | ${pS}% Semântico | ${pE}% Estratégico`}>Q · S · E</th><th>SP</th><th>Prioridade</th><th></th>
              </tr></thead>
              <tbody>
                {results.backlog.map(item => {
                  const isOpen = expandedRow === item.priority_rank;
                  const rb  = item.rice_breakdown || {};
                  const wb2 = item.wsjf_breakdown || {};
                  // Drafts antigos (cálculo anterior) não têm os normalizados por indicador — fallback gracioso
                  const hasNorm = item.rice_norm != null && item.wsjf_norm != null && item.ve_norm != null;
                  return (
                    <React.Fragment key={item.priority_rank}>
                      <tr className={`result-row ${isOpen ? 'result-row--open' : ''} ${!selectedRanks.has(item.priority_rank) ? 'result-row--excluded' : ''}`}
                          onClick={() => setExpandedRow(prev => prev === item.priority_rank ? null : item.priority_rank)}
                          style={{ cursor:'pointer' }}>
                        <td className="td-check" onClick={e => e.stopPropagation()}>
                          <input type="checkbox" className="row-check" disabled={sprintPhase !== 'idle' || viewedPromoted}
                            checked={selectedRanks.has(item.priority_rank)}
                            onChange={() => toggleSelected(item.priority_rank)} />
                        </td>
                        <td><span className="rank-chip">#{item.priority_rank}</span></td>
                        <td className="td-feature"><strong>{item.title}</strong>
                          {item.source_name && <span className="pz-src-chip" title={`Origem: ${item.source_name}`}>{item.source_name}</span>}</td>
                        <td><span className="td-truncate" title={item.ai_justification}>{item.ai_justification || '—'}</span></td>
                        <td><strong className="score-val">{item.final_priority_score}</strong></td>
                        <td><div className="score-pills">
                          <span className="pill pill-q" title="Motor Quantitativo">Q {item.quantitative_score_normalized}</span>
                          <span className="pill pill-s" title="Motor Semântico (Ollama)">S {item.semantic_score_normalized}</span>
                          <span className="pill pill-e" title="Alinhamento Estratégico">E {item.strategic_alignment}</span>
                        </div></td>
                        <td>{item.effort_story_points ?? '?'} SP</td>
                        <td><span className={`badge badge-${item.priority_category==='Alta'?'alta':item.priority_category==='Média'?'media':'baixa'}`}>{item.priority_category}</span></td>
                        <td className="expand-toggle">
                          {isOpen ? <ChevronUp {...ICO} /> : <ChevronDown {...ICO} />}
                        </td>
                      </tr>
                      {isOpen && (
                        <tr className="detail-row"><td colSpan="9">
                          <div className="detail-panel">
                            {item.ai_justification && (
                              <div className="detail-justification">
                                <span className="detail-label"><MessageSquare {...ICO_CHIP} />Análise Semântica Completa (Ollama)</span>
                                <p>{item.ai_justification}</p>
                              </div>
                            )}
                            <div className="detail-engines">
                              <div className="detail-engine detail-engine-q">
                                <div className="de-title"><span className="pill pill-q">Q</span>{pQ}% Motor Quantitativo</div>
                                <div className="de-rows">
                                  <div className="de-row"><span className="de-key">RICE</span><span className="de-formula">({rb.r??'?'} × {rb.i??'?'} × {rb.c??'?'}) ÷ {rb.e??'?'}</span>
                                    <span className="de-val">{hasNorm
                                      ? <>{fmtRaw(item.rice_score)} <ArrowRight {...ICO_CHIP} className="de-arrow" /><strong>{fmtN(item.rice_norm)}</strong></>
                                      : (item.rice_score?.toFixed(2) ?? '?')}</span></div>
                                  <div className="de-row"><span className="de-key">WSJF</span><span className="de-formula">({wb2.bv??'?'} + {wb2.tc??'?'} + {wb2.rr??'?'}) ÷ {wb2.js??'?'}</span>
                                    <span className="de-val">{hasNorm
                                      ? <>{fmtRaw(item.wsjf_score)} <ArrowRight {...ICO_CHIP} className="de-arrow" /><strong>{fmtN(item.wsjf_norm)}</strong></>
                                      : (item.wsjf_score?.toFixed(2) ?? '?')}</span></div>
                                  <div className="de-row"><span className="de-key">Value/Effort</span><span className="de-formula">{wb2.bv??'?'} ÷ {item.effort_story_points??'?'}</span>
                                    <span className="de-val">{hasNorm
                                      ? <>{fmtRaw(item.value_effort_score)} <ArrowRight {...ICO_CHIP} className="de-arrow" /><strong>{fmtN(item.ve_norm)}</strong></>
                                      : (item.value_effort_score?.toFixed(2) ?? '?')}</span></div>
                                  {hasNorm
                                    ? <div className="de-row de-row-result"><span className="de-key">Q = média dos 3 normalizados</span><span className="de-formula">({fmtN(item.rice_norm)} · {fmtN(item.wsjf_norm)} · {fmtN(item.ve_norm)}) ÷ 3</span><span className="de-val de-val-strong">{item.quantitative_score_normalized}</span></div>
                                    : <div className="de-row de-row-result"><span className="de-key">Normalizado (Min-Max)</span><span className="de-formula">→ 0–10</span><span className="de-val de-val-strong">{item.quantitative_score_normalized}</span></div>}
                                </div>
                              </div>
                              <div className="detail-engine detail-engine-s">
                                <div className="de-title"><span className="pill pill-s">S</span>{pS}% Motor Semântico</div>
                                <div className="de-rows">
                                  <div className="de-row"><span className="de-key">Inovação</span><span className="de-formula">avaliação da IA</span><span className="de-val">{item.innovation_score??'?'}/10</span></div>
                                  <div className="de-row"><span className="de-key">Risco Técnico</span><span className="de-formula">avaliação da IA</span><span className="de-val">{item.risk_adjustment_score??'?'}/10</span></div>
                                  <div className="de-row"><span className="de-key">Valor Semântico</span><span className="de-formula">avaliação da IA</span><span className="de-val">{item.semantic_value_score??'?'}/10</span></div>
                                  <div className="de-row de-row-result"><span className="de-key">Média dos 3</span><span className="de-formula">→ score S</span><span className="de-val de-val-strong">{item.semantic_score_normalized}</span></div>
                                </div>
                              </div>
                              <div className="detail-engine detail-engine-e">
                                <div className="de-title"><span className="pill pill-e">E</span>{pE}% Alinhamento Estratégico</div>
                                <div className="de-rows">
                                  <div className="de-row"><span className="de-key">Alinhamento</span><span className="de-formula">cruzamento com contexto</span><span className="de-val">{item.strategic_alignment??'?'}/10</span></div>
                                </div>
                              </div>
                            </div>
                            <div className="detail-fusion">
                              <span className="detail-label"><Scale {...ICO_CHIP} />Fusão Híbrida Final</span>
                              <div className="fusion-formula">
                                Score = <span className="fq">{fw(wQ)} × {item.quantitative_score_normalized}</span> + <span className="fs">{fw(wS)} × {item.semantic_score_normalized}</span> + <span className="fe">{fw(wE)} × {item.strategic_alignment}</span> = <strong>{item.final_priority_score}</strong>
                              </div>
                            </div>
                          </div>
                        </td></tr>
                      )}
                    </React.Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );

  // ── SPRINTS VIEW ───────────────────────────────────────────────────────────
  const revealedCount = (sprintBacklog || []).filter(it => storyConsolidated(it) != null).length;

  const SprintsView = (
    <div className="view">
      {/* Fase de estimativa — Planning Poker */}
      {sprintPhase === 'estimating' && sprintBacklog && (
        <>
          <div className="view-header">
            <div><h2 className="view-title"><Spade {...ICO_BTN} className="title-ico" />Estimativa — {currentSprintName}</h2>
              <p className="view-sub">Planning Poker: cada membro vota o <strong>tempo estimado em HORAS de trabalho</strong> para concluir cada história; os votos são revelados quando todos votarem</p></div>
            {voters.length > 0 && (
              <div className="fill-counter">
                <span className="fill-n">{revealedCount}</span>
                <span className="fill-sep">/</span>
                <span className="fill-t">{sprintBacklog.length}</span>
                <span className="fill-lbl">histórias reveladas</span>
              </div>
            )}
          </div>

          {voters.length === 0 ? (
            <div className="est-setup">
              <h3>Quem participa da votação?</h3>
              <p className="est-setup-sub">De 2 a 8 votantes. Os nomes são opcionais — a votação é local, por revezamento na mesma máquina.</p>
              <div className="est-voter-list">
                {voterNames.map((name, i) => (
                  <div key={i} className="est-voter-setup-row">
                    <input type="text" className="sprint-name-input" value={name} placeholder={`Membro ${i + 1}`}
                      onChange={e => setVoterNames(prev => prev.map((v, j) => j === i ? e.target.value : v))} />
                    <button className="est-remove-voter" title="Remover votante"
                      aria-label={`Remover votante ${name || i + 1}`}
                      onClick={() => removeVoter(i)} disabled={voterNames.length <= 2}><X {...ICO} /></button>
                  </div>
                ))}
                <button className="est-add-voter" onClick={addVoter} disabled={voterNames.length >= 8}>
                  <Plus {...ICO} />Adicionar votante {voterNames.length >= 8 ? '(máx. 8)' : ''}
                </button>
              </div>
              <div className="est-setup-actions">
                <button className="btn-outline" onClick={handleSkipEstimation}>
                  <SkipForward {...ICO_BTN} />Pular estimativa
                </button>
                <button className="btn-primary" onClick={() => setVoters(voterNames.map((n, i) => n.trim() || `Membro ${i + 1}`))}>
                  <Play {...ICO_BTN} />Iniciar votação
                </button>
              </div>
            </div>
          ) : (
            <>
              <div className="ai-suggest-bar">
                <p className="ai-suggest-info">
                  <strong><Bot {...ICO_CHIP} />Sugestão da IA</strong> — calculada a partir de histórias semanticamente similares já concluídas.
                  Fica <strong>oculta até a revelação dos votos</strong> de cada história, para não ancorar a estimativa da equipe.
                </p>
                <button className="btn-outline" onClick={handleGenerateSuggestions} disabled={aiLoading || aiDone}>
                  {aiLoading ? <><span className="spinner" />Gerando…</>
                    : aiDone ? <><Check {...ICO_BTN} />Sugestões geradas</>
                    : <><Bot {...ICO_BTN} />Gerar sugestões da IA</>}
                </button>
              </div>
              {aiLogs.length > 0 && (
                <LogPanel logs={aiLogs} loading={aiLoading} progress={aiProgress}
                  title={`Log — Sugestões de Estimativa (Ollama/${ollamaStatus?.active_model || 'llama3'})`} />
              )}
              <div className="est-grid">
                {sprintBacklog.map(item => {
                  const rank     = item.priority_rank;
                  const votesFor = votes[rank] || {};
                  const allVoted = voters.every((_, i) => votesFor[i] != null);
                  const vals     = allVoted ? voters.map((_, i) => votesFor[i]) : [];
                  const med      = allVoted ? median(vals) : null;
                  const minV     = allVoted ? Math.min(...vals) : null;
                  const maxV     = allVoted ? Math.max(...vals) : null;
                  const divergent = allVoted && (minV === 0 ? maxV > 0 : maxV / minV >= 3);
                  return (
                    <div key={rank} className={`est-card ${allVoted ? 'est-card--revealed' : ''} ${divergent ? 'est-card--divergent' : ''}`}>
                      <div className="fcard-top">
                        <div>
                          <span className="fcard-rank">#{rank}</span>
                          <h4 className="fcard-title">{item.title}</h4>
                        </div>
                        <div className="fcard-est">
                          <span className="est-label">COMPLEXIDADE PLANEJADA</span>
                          <span className="est-val">{item.effort_story_points || 0} SP</span>
                          {!allVoted && aiSuggestions[rank] && !aiSuggestions[rank].noHistory && aiSuggestions[rank].hours != null && (
                            <span className="est-ai-ready-chip" title="Sugestão da IA pronta — será exibida após a revelação dos votos">
                              <Bot {...ICO_CHIP} />pronta
                            </span>
                          )}
                        </div>
                      </div>
                      <div className="est-voters">
                        {voters.map((name, i) => {
                          const draftKey = `${rank}:${i}`;
                          const voted = votesFor[i] != null;
                          return (
                            <div key={i} className="est-voter">
                              <span className="est-voter-name">{name}</span>
                              {allVoted
                                ? <span className="est-vote-value">{votesFor[i]} h</span>
                                : voted
                                  ? <button className="est-voted-chip" title="Clique para alterar o voto"
                                      onClick={() => unvote(rank, i)}><Check {...ICO_CHIP} />votou</button>
                                  : <div className="est-vote-row">
                                      <div className="est-inp-wrap">
                                        <input type="number" className="est-vote-inp" min="0" step="0.5" placeholder="0"
                                          value={voteDrafts[draftKey] ?? ''}
                                          onChange={e => setVoteDrafts(prev => ({ ...prev, [draftKey]: e.target.value }))}
                                          onKeyDown={e => e.key === 'Enter' && castVote(rank, i)} />
                                        <span className="est-inp-suffix">h</span>
                                      </div>
                                      <button className="est-ok-btn" onClick={() => castVote(rank, i)}
                                        disabled={!(parseFloat(voteDrafts[draftKey]) >= 0)}>OK</button>
                                    </div>}
                            </div>
                          );
                        })}
                      </div>
                      {allVoted && (
                        <div className="est-result">
                          {divergent && (
                            <p className="est-diverge-warn">
                              <TriangleAlert {...ICO_CHIP} />
                              Divergência alta: maior voto ({maxV} h) ≥ 3× o menor ({minV} h) — recomenda-se rediscutir a história e abrir nova rodada.
                            </p>
                          )}
                          <div className="est-result-row">
                            <div className="est-median">
                              <span className="est-label">MEDIANA DA EQUIPE</span>
                              <span className="est-median-val">{med} h</span>
                            </div>
                            {aiSuggestions[rank]
                              ? (aiSuggestions[rank].hours != null
                                  ? <div className="est-ai-box">
                                      <span className="est-label">SUGESTÃO DA IA</span>
                                      <span className="est-ai-val"><Bot {...ICO_BTN} />{aiSuggestions[rank].hours} h</span>
                                    </div>
                                  : <div className="est-ai-box est-ai-box--empty">
                                      <span className="est-label">SUGESTÃO DA IA</span>
                                      <span className="est-ai-empty">sem histórico suficiente</span>
                                    </div>)
                              : !aiDone && (
                                  <div className="est-ai-box est-ai-box--empty">
                                    <span className="est-label">SUGESTÃO DA IA</span>
                                    <button className="est-ai-gen-btn" onClick={handleGenerateSuggestions} disabled={aiLoading}>
                                      {aiLoading ? 'gerando…' : <><Bot {...ICO_CHIP} />Gerar agora</>}
                                    </button>
                                  </div>
                                )}
                            <div className="est-cons-group">
                              <label className="inp-label">ESTIMATIVA CONSOLIDADA</label>
                              <div className="est-inp-wrap est-cons-wrap">
                                <input type="number" className="est-cons-inp" min="0" step="0.5"
                                  value={consolidated[rank] ?? String(med)}
                                  onChange={e => setConsolidated(prev => ({ ...prev, [rank]: e.target.value }))} />
                                <span className="est-inp-suffix">h</span>
                              </div>
                            </div>
                            <button className="btn-outline est-revote-btn" onClick={() => handleRevote(rank)}>
                              <RefreshCw {...ICO} />Nova rodada
                            </button>
                          </div>
                          {aiSuggestions[rank]?.justification && aiSuggestions[rank].hours != null && (
                            <p className="est-ai-just">
                              <MessageSquare {...ICO_CHIP} />{aiSuggestions[rank].justification}
                              {aiSuggestions[rank].similar?.length > 0 && <> · <strong>Base:</strong> {aiSuggestions[rank].similar.join(', ')}</>}
                            </p>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
              <div className="close-bar">
                <div className="close-bar-row">
                  <button className="btn-outline" onClick={handleSkipEstimation}>
                    <SkipForward {...ICO_BTN} />Pular estimativa
                  </button>
                  <button className="btn-primary btn-lg" onClick={handleConfirmEstimates}
                    disabled={revealedCount < sprintBacklog.length}
                    title={revealedCount < sprintBacklog.length ? 'Todas as histórias precisam de estimativa consolidada' : undefined}>
                    <CircleCheck {...ICO_BTN} />Confirmar Estimativas e Iniciar Execução
                  </button>
                </div>
              </div>
            </>
          )}
        </>
      )}

      {/* Sprint ativa — gestão */}
      {sprintPhase === 'active' && sprintBacklog && (
        <>
          <div className="view-header">
            <div><h2 className="view-title">Sprint Ativa: {currentSprintName}</h2>
              <p className="view-sub">Preencha o esforço real e o questionário ao encerrar a sprint</p></div>
            <div className="fill-counter">
              <span className="fill-n">{sprintBacklog.filter(i => retroFeedback[i.priority_rank]?.actual).length}</span>
              <span className="fill-sep">/</span>
              <span className="fill-t">{sprintBacklog.length}</span>
              <span className="fill-lbl">preenchidos</span>
            </div>
          </div>
          <div className="fcard-grid">
            {sprintBacklog.map(item => (
              <FeatureCard key={item.priority_rank} item={item}
                feedback={retroFeedback[item.priority_rank]}
                onFeedbackChange={handleFeedbackChange}
                onSPChange={handleSPChange} />
            ))}
          </div>
          {retroLogs.length > 0 && (
            <LogPanel logs={retroLogs} loading={retroLoading} progress={null}
              title="Log da Retrospectiva — Scrum Master IA" />
          )}
          <div className="close-bar">
            <div className="close-bar-row">
              <div className="end-date-group">
                <label className="inp-label" htmlFor="sprint-end-date">DATA DE TÉRMINO (opcional)</label>
                <input id="sprint-end-date" type="date" className="date-inp"
                  value={sprintEndDate}
                  onChange={e => setSprintEndDate(e.target.value)} disabled={retroLoading} />
              </div>
              <button className="btn-primary btn-lg" onClick={handleFinishSprint} disabled={retroLoading}>
                {retroLoading
                  ? <><span className="spinner" />Analisando com Ollama…</>
                  : <><Brain {...ICO_BTN} />Encerrar Sprint e Gerar Retrospectiva</>}
              </button>
            </div>
            <button className="btn-cancel-sprint" onClick={() => setShowCancelModal(true)} disabled={retroLoading}>
              <Ban {...ICO_CHIP} />Cancelar sprint
            </button>
          </div>

          {showCancelModal && (
            <div className="modal-overlay"><div className="modal-box">
              <h3><TriangleAlert {...ICO_BTN} className="modal-ico modal-ico--warn" />Cancelar a sprint "{currentSprintName}"?</h3>
              <p>A sprint será marcada como <strong>cancelada</strong>: sem retrospectiva, sem aprendizado de IA
                 e fora do cálculo de velocity. Esta ação não pode ser desfeita.</p>
              <div className="modal-actions">
                <button className="btn-outline" onClick={() => setShowCancelModal(false)}>Voltar</button>
                <button className="btn-danger" onClick={handleCancelSprint}>Cancelar Sprint</button>
              </div>
            </div></div>
          )}
        </>
      )}

      {/* Retrospectiva */}
      {sprintPhase === 'retro' && retroInsights && (
        <>
          <div className="view-header">
            <div><h2 className="view-title">Retrospectiva — {currentSprintName}</h2>
              <p className="view-sub">Análise gerada pelo Scrum Master IA · Ollama/{ollamaStatus?.active_model||'llama3'}</p></div>
          </div>
          {retroLogs.length > 0 && <LogPanel logs={retroLogs} loading={false} progress={null} title="Log da Retrospectiva" />}
          <div className="retro-card card-border-default">
            <h4><MessageSquare {...ICO} />Perguntas Reflexivas para a Equipe</h4>
            <ol className="retro-ol">{retroInsights.retro_questions.map((q,i) => <li key={i}>{q}</li>)}</ol>
          </div>
          <div className="retro-card card-border-default">
            <h4><Wrench {...ICO} />Melhorias de Processo Recomendadas</h4>
            <p>{retroInsights.process_improvements}</p>
          </div>
          <div className="retro-learning-card">
            <div className="learning-tag"><RefreshCw {...ICO_CHIP} />LIÇÃO SALVA NO BANCO · SERÁ INJETADA NA PRÓXIMA PLANNING</div>
            {retroInsights.ai_learnings_for_next_sprint
              ? <><p className="learning-q">"{retroInsights.ai_learnings_for_next_sprint}"</p>
                  <p className="learning-hint">Na próxima Planning, o Ollama lerá esta diretriz antes de priorizar qualquer feature.</p></>
              : <p className="learning-hint">Nenhuma diretriz específica gerada neste ciclo.</p>}
          </div>
          <button className="btn-primary" style={{ marginTop:'1.5rem' }} onClick={handleNextCycle}>
            <Play {...ICO_BTN} />Iniciar Próximo Ciclo
          </button>
        </>
      )}

      {/* Lista de todas as sprints */}
      {sprintPhase === 'idle' && (
        <div className="view-center">
          <div className="empty-state">
            <span className="empty-icon"><Rocket size={44} strokeWidth={1.25} aria-hidden="true" /></span>
            <h3>Nenhuma sprint ativa</h3>
            <p>Vá para Planning, faça o upload do backlog e clique em "Iniciar Sprint".</p>
          </div>
        </div>
      )}

      {sprintHistory.length > 0 && (
        <div style={{ marginTop: sprintPhase !== 'idle' ? '2rem' : 0 }}>
          <h3 className="section-title">Todas as Sprints</h3>
          <div className="sprints-table-wrapper table-wrapper">
            <table>
              <thead><tr><th>Nome</th><th>Status</th><th>Features</th><th>Criação</th><th>Início</th><th>Término</th><th>Aprendizado IA</th></tr></thead>
              <tbody>
                {sprintHistory.map(s => (
                  <tr key={s.id}>
                    <td><strong>{s.name}</strong></td>
                    <td><span className={`status-chip sc-${s.status}`}>{s.status}</span></td>
                    <td>{s.feature_count}</td>
                    <td>{fmt(s.created_at)}</td>
                    <td>{fmt(s.started_at)}</td>
                    <td>{fmt(s.ended_at)}</td>
                    <td><span className="td-truncate" title={s.ai_learnings}>{s.ai_learnings || '—'}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );

  // ── DASHBOARD VIEW ─────────────────────────────────────────────────────────
  const DashboardView = (() => {
    const d        = dashboard;
    const dSprints = d?.sprints || [];
    const avg      = d?.average_velocity;
    const acc      = d?.accuracy_summary || {};
    const br       = d?.backlog_remaining || {};
    const num      = (v) => v == null ? '—' : String(v).replace('.', ',');

    const maxVel      = Math.max(1, ...dSprints.flatMap(s => [s.planned_sp, s.actual_sp]));
    const accSprints  = dSprints.filter(s => s.team_mape != null || s.ai_mape != null);
    const maxMape     = Math.max(1, ...accSprints.flatMap(s => [s.team_mape || 0, s.ai_mape || 0]));
    const deltaSprints = dSprints.filter(s => s.sp_delta_pct != null);
    const maxDelta    = Math.max(1, ...deltaSprints.map(s => s.sp_delta_pct));
    const learnings   = dSprints.filter(s => s.ai_learnings);
    const shortName   = (n) => n.length > 12 ? n.slice(0, 11) + '…' : n;

    // Geometria do gráfico de linha (SVG responsivo via viewBox)
    const W = 600, H = 215, PADX = 45, PADY = 28;
    const plotW = W - PADX * 2, plotH = H - PADY * 2 - 22;
    const px = (i) => deltaSprints.length === 1 ? W / 2 : PADX + i * (plotW / (deltaSprints.length - 1));
    const py = (v) => PADY + plotH - (v / maxDelta) * plotH;

    const trendDelta = deltaSprints.length >= 2
      ? deltaSprints[deltaSprints.length - 1].sp_delta_pct - deltaSprints[0].sp_delta_pct
      : null;

    const accWinner = (acc.team_mape != null && acc.ai_mape != null)
      ? (acc.team_mape < acc.ai_mape ? 'team' : acc.ai_mape < acc.team_mape ? 'ai' : 'tie')
      : null;

    return (
      <div className="view">
        <div className="view-header">
          <div><h2 className="view-title">Dashboard</h2>
            <p className="view-sub">Velocity, acurácia de estimativas e evolução do aprendizado · sprints canceladas ficam fora das métricas</p></div>
        </div>

        {!d ? <div className="dash-empty">Carregando métricas…</div> : (
          <div className="dash-grid">

            {/* 1 — Velocity por sprint */}
            <div className="dash-card">
              <h3 className="dash-title"><ChartColumn {...ICO} />Velocity por Sprint</h3>
              {dSprints.length === 0
                ? <div className="dash-empty">Nenhuma sprint fechada ainda.<br/>Feche a primeira sprint para ver a velocity aqui.</div>
                : <>
                    <div className="dash-legend">
                      <span className="leg"><i className="leg-dot leg-planned" />SP planejado</span>
                      <span className="leg"><i className="leg-dot leg-actual" />SP real</span>
                      <span className="leg"><i className="leg-dash" />velocity média: {num(avg)} SP</span>
                    </div>
                    <div className="vel-chart">
                      <div className="vel-avg-line" style={{ bottom: `${(avg / maxVel) * 100}%` }} />
                      {dSprints.map(s => (
                        <div key={s.id} className="vel-group">
                          <div className="vel-bars">
                            <div className="vel-bar vel-bar--planned" style={{ height: `${Math.max((s.planned_sp / maxVel) * 100, 2)}%` }}
                               title={`${s.planned_sp} SP planejados`}><span className="vel-val">{num(s.planned_sp)}</span></div>
                            <div className="vel-bar vel-bar--actual" style={{ height: `${Math.max((s.actual_sp / maxVel) * 100, 2)}%` }}
                               title={`${s.actual_sp} SP reais`}><span className="vel-val">{num(s.actual_sp)}</span></div>
                          </div>
                          <span className="vel-name" title={s.name}>{shortName(s.name)}</span>
                        </div>
                      ))}
                    </div>
                  </>}
            </div>

            {/* 2 — Acurácia Equipe × IA */}
            <div className="dash-card">
              <h3 className="dash-title"><Target {...ICO} />Acurácia das Estimativas de Tempo — Equipe × IA</h3>
              <p className="dash-sub">Quanto as horas estimadas erraram em relação às horas reais trabalhadas</p>
              {accSprints.length === 0
                ? <div className="dash-empty">Sem dados de horas ainda.<br/>Compare estimativas fechando uma sprint com <strong>horas reais</strong> preenchidas na retrospectiva — e gere as <strong>sugestões da IA</strong> na fase de estimativa.</div>
                : <>
                    <div className={`acc-summary ${accWinner ? `acc-summary--${accWinner}` : ''}`}>
                      {accWinner
                        ? <>
                            <span className="acc-vs">
                              <Users {...ICO} />{num(acc.team_mape)}% <em>×</em> <Bot {...ICO} />{num(acc.ai_mape)}%
                            </span>
                            <span className="acc-verdict">
                              {accWinner === 'team' ? 'A equipe errou menos no acumulado'
                                : accWinner === 'ai' ? 'A IA errou menos no acumulado' : 'Empate técnico no acumulado'}
                            </span>
                          </>
                        : <span className="acc-verdict">
                            <Users {...ICO_CHIP} />{num(acc.team_mape)}% de erro médio · <Bot {...ICO_CHIP} />sem dados da IA para comparar
                          </span>}
                      <span className="acc-explain">
                        <Users {...ICO_CHIP} />Equipe: mediana da votação × horas reais · <Bot {...ICO_CHIP} />IA: sugestão automática × horas reais — menor % = estimativa mais próxima da realidade
                      </span>
                      <span className="acc-n">erro percentual médio absoluto (MAPE) · n = {acc.team_n} histórias (equipe) · {acc.ai_n} (IA){acc.ai_n !== acc.team_n ? ' — os n diferem porque a IA só sugere quando há histórico de horas reais' : ''}</span>
                    </div>
                    <div className="vel-chart acc-chart">
                      {accSprints.map(s => (
                        <div key={s.id} className="vel-group">
                          <div className="vel-bars">
                            {s.team_mape != null &&
                              <div className="vel-bar vel-bar--team" style={{ height: `${Math.max((s.team_mape / maxMape) * 100, 2)}%` }}
                                 title={`Equipe: ${s.team_mape}% de erro (n=${s.team_n})`}><span className="vel-val">{num(s.team_mape)}%</span></div>}
                            {s.ai_mape != null &&
                              <div className="vel-bar vel-bar--ai" style={{ height: `${Math.max((s.ai_mape / maxMape) * 100, 2)}%` }}
                                 title={`IA: ${s.ai_mape}% de erro (n=${s.ai_n})`}><span className="vel-val">{num(s.ai_mape)}%</span></div>}
                          </div>
                          <span className="vel-name" title={s.name}>{shortName(s.name)}</span>
                        </div>
                      ))}
                    </div>
                  </>}
            </div>

            {/* 3 — Evolução do aprendizado */}
            <div className="dash-card dash-card--wide">
              <h3 className="dash-title"><Brain {...ICO} />Evolução do Aprendizado — Delta Planejado × Real (SP)</h3>
              <p className="dash-sub">Diferença média entre o esforço planejado (SP) e o realmente executado por sprint — a tese do aprendizado contínuo é que este erro caia ao longo das sprints</p>
              {deltaSprints.length === 0
                ? <div className="dash-empty">O delta planejado × real aparece após fechar sprints com <strong>esforço real</strong> registrado na retrospectiva.</div>
                : <>
                    {trendDelta != null && (
                      <div className={`trend-badge ${trendDelta < 0 ? 'trend-badge--good' : trendDelta > 0 ? 'trend-badge--bad' : ''}`}>
                        {trendDelta < 0
                          ? <><TrendingDown {...ICO} />O erro médio caiu de {num(deltaSprints[0].sp_delta_pct)}% para {num(deltaSprints[deltaSprints.length - 1].sp_delta_pct)}% — as diretrizes de calibragem estão surtindo efeito.</>
                          : trendDelta > 0
                            ? <><TrendingUp {...ICO} />O erro médio subiu de {num(deltaSprints[0].sp_delta_pct)}% para {num(deltaSprints[deltaSprints.length - 1].sp_delta_pct)}% — revise as diretrizes de calibragem.</>
                            : <><Minus {...ICO} />Erro médio estável em {num(deltaSprints[0].sp_delta_pct)}%.</>}
                        {deltaSprints.length <= 3 && <span className="trend-sample"> Amostra pequena ({deltaSprints.length} sprints) — acompanhe a tendência nas próximas sprints.</span>}
                      </div>
                    )}
                    <svg className="delta-svg" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="xMidYMid meet">
                      <line className="delta-axis" x1={PADX - 8} y1={PADY + plotH} x2={W - PADX + 8} y2={PADY + plotH} />
                      {deltaSprints.length > 1 && (
                        <polyline className="delta-line"
                          points={deltaSprints.map((s, i) => `${px(i)},${py(s.sp_delta_pct)}`).join(' ')} />
                      )}
                      {deltaSprints.map((s, i) => (
                        <g key={s.id}>
                          <circle className="delta-dot" cx={px(i)} cy={py(s.sp_delta_pct)} r="5" />
                          <text className="delta-val" x={px(i)} y={py(s.sp_delta_pct) - 12} textAnchor="middle">{num(s.sp_delta_pct)}%</text>
                          <text className="delta-name" x={px(i)} y={PADY + plotH + 16} textAnchor="middle">{shortName(s.name)}</text>
                        </g>
                      ))}
                    </svg>
                    {learnings.length > 0 && (
                      <div className="learn-list">
                        {learnings.map(s => (
                          <div key={s.id} className="learn-item">
                            <span className="learn-sprint"><Brain {...ICO_CHIP} />{s.name}</span>
                            <p className="learn-text">{s.ai_learnings}</p>
                          </div>
                        ))}
                      </div>
                    )}
                  </>}
            </div>

            {/* 4 — Projeção de conclusão */}
            <div className="dash-card dash-card--wide">
              <h3 className="dash-title"><Telescope {...ICO} />Projeção de Conclusão do Backlog</h3>
              {!avg
                ? <div className="dash-empty">Sem velocity ainda — feche a primeira sprint para habilitar a projeção.</div>
                : (br.total_sp || 0) <= 0
                  ? <div className="dash-empty">Nenhum rascunho de priorização pendente — todo o backlog priorizado já foi promovido a sprint (ou ainda não há priorizações salvas).</div>
                  : <div className="proj-row">
                      <div className="proj-big">≈ {Math.ceil(br.total_sp / avg)} {Math.ceil(br.total_sp / avg) === 1 ? 'sprint' : 'sprints'}</div>
                      <div className="proj-detail">
                        para concluir o backlog atual: <strong>{num(br.total_sp)} SP</strong> em {br.draft_count} {br.draft_count === 1 ? 'rascunho' : 'rascunhos'} ({br.items} histórias)
                        ÷ velocity média de <strong>{num(avg)} SP</strong> por sprint
                      </div>
                    </div>}
            </div>

          </div>
        )}
      </div>
    );
  })();

  // ── HISTORY VIEW ───────────────────────────────────────────────────────────
  const HistoryView = (
    <div className="view">
      <div className="view-header">
        <div><h2 className="view-title">Histórico & Memória</h2>
          <p className="view-sub">Aprendizados acumulados e contexto estratégico da organização</p></div>
      </div>
      <div className="history-grid">
        <div className="h-left">
          <h3 className="section-title">Aprendizados por Sprint</h3>
          {sprintHistory.length === 0
            ? <div className="h-empty"><p>Nenhuma sprint registrada ainda.</p></div>
            : <div className="timeline">
                {sprintHistory.map(s => (
                  <div key={s.id} className="tl-item">
                    <div className="tl-dot" />
                    <div className="tl-body">
                      <div className="tl-head"><h4>{s.name}</h4><span className={`status-chip sc-${s.status}`}>{s.status}</span></div>
                      <p className="tl-meta">{s.feature_count} features{s.created_at ? ` · ${fmt(s.created_at)}` : ''}</p>
                      {s.ai_learnings && (
                        <div className="tl-learning"><Brain {...ICO} /><p>{s.ai_learnings}</p></div>
                      )}
                    </div>
                  </div>
                ))}
              </div>
          }
        </div>
        <div className="h-right">
          <h3 className="section-title">Contexto Estratégico</h3>
          <p className="ctx-desc">Este texto é injetado no prompt do Ollama como referência de negócio. Edite conforme as prioridades da sua organização.</p>
          <textarea className="ctx-ta" value={strategicContext} rows={18}
            onChange={e => setStrategicContext(e.target.value)}
            placeholder="# OBJETIVOS ESTRATÉGICOS..." />
          <button className="btn-primary" style={{ marginTop:'.75rem' }} onClick={handleSaveContext} disabled={contextSaving}>
            {contextSaving ? <><Check {...ICO_BTN} />Salvo!</> : <><Save {...ICO_BTN} />Salvar Contexto</>}
          </button>

          <div className="weights-panel">
            <h3 className="section-title">Pesos da Fusão</h3>
            <p className="ctx-desc">Importância de cada motor na fórmula <code>Score = Q×w₁ + S×w₂ + E×w₃</code>. Ao mover um slider, o restante é redistribuído proporcionalmente — a soma é sempre 100%.</p>
            {[['q', 'Quantitativo', 'pill-q'], ['s', 'Semântico', 'pill-s'], ['e', 'Estratégico', 'pill-e']].map(([k, label, pill]) => (
              <div key={k} className="weight-row">
                <span className={`pill ${pill} weight-pill`}>{label}</span>
                <input type="range" className="weight-slider" min="0" max="100" step="1"
                  value={weights[k]} onChange={e => handleWeightChange(k, +e.target.value)} />
                <span className="weight-pct">{weights[k]}%</span>
              </div>
            ))}
            <p className="weights-warn">
              <TriangleAlert {...ICO_CHIP} />
              Os novos pesos valem a partir da <strong>próxima priorização</strong> — resultados e sprints já existentes não são recalculados.
            </p>
            <div className="weights-actions">
              <button className="btn-outline" onClick={() => setWeights({ q: 40, s: 40, e: 20 })}>
                <RotateCcw {...ICO_BTN} />Restaurar padrão (40/40/20)
              </button>
              <button className="btn-primary" onClick={handleSaveWeights} disabled={weightsSaving}>
                {weightsSaving ? <><Check {...ICO_BTN} />Salvo!</> : <><Save {...ICO_BTN} />Salvar Pesos</>}
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Ação destrutiva fora do cabeçalho: aquele slot é usado por ações benignas
          nas outras abas (ex.: Baixar Template) e o gesto automático é um risco em demo. */}
      <div className="danger-zone">
        <div className="dz-text">
          <h4 className="dz-title"><TriangleAlert {...ICO} />Zona de perigo</h4>
          <p className="dz-desc">
            Apaga permanentemente todas as sprints, features, aprendizados e priorizações salvas.
            Não há como desfazer.
          </p>
        </div>
        <button className="btn-danger-outline" onClick={() => setShowResetModal(true)}>
          <Trash2 {...ICO_BTN} />Resetar Banco
        </button>
      </div>

      {showResetModal && (
        <div className="modal-overlay"><div className="modal-box">
          <h3><TriangleAlert {...ICO_BTN} className="modal-ico modal-ico--danger" />Resetar banco de dados?</h3>
          <p>Todas as sprints, features e aprendizados serão <strong>permanentemente apagados</strong>.</p>
          <div className="modal-actions">
            <button className="btn-outline" onClick={() => setShowResetModal(false)}>Cancelar</button>
            <button className="btn-danger" onClick={handleResetDB}>Confirmar Reset</button>
          </div>
        </div></div>
      )}
    </div>
  );

  // ── METHODOLOGY VIEW ───────────────────────────────────────────────────────
  const MethodologyView = (
    <div className="view">
      <div className="view-header"><div>
        <h2 className="view-title">Como o HAPM funciona?</h2>
        <p className="view-sub">Hybrid AI-based Prioritization Model · Arquitetura e fundamentação acadêmica</p>
      </div></div>
      <div className="meth-formula">
        <p className="mf-label">FÓRMULA DE PRIORIZAÇÃO FINAL — PESOS PADRÃO 40/40/20, CONFIGURÁVEIS NA ABA HISTÓRICO</p>
        <div className="mf-eq">Score = <span className="mf-q">0,4 × Q</span> + <span className="mf-s">0,4 × S</span> + <span className="mf-e">0,2 × E</span></div>
        <div className="mf-legend">
          <span className="mf-q">Q = Motor Quantitativo (0–10, normalizado Min-Max)</span>
          <span className="mf-s">S = Motor Semântico · média(Inovação, Risco, Valor) via Ollama</span>
          <span className="mf-e">E = Alinhamento Estratégico (0–10)</span>
        </div>
        <p className="mf-note">Os percentuais 40/40/20 são o padrão inicial — cada organização pode recalibrar os pesos na aba Histórico; cada priorização registra e exibe os pesos com que foi executada.</p>
      </div>
      <div className="meth-grid">
        {[
          { cls:'q', pct:'40%', title:'Motor Quantitativo', desc:'Três frameworks ágeis reconhecidos — cada um normalizado SEPARADAMENTE para 0–10 (Min-Max sobre o backlog) e só então tirada a média: Q = média(RICEₙ, WSJFₙ, V/Eₙ).',
            blocks:[['RICE','(Reach × Impact × Confidence) ÷ Effort'],['WSJF','(Business Value + Time Criticality + Risk Reduction) ÷ Job Size'],['Value / Effort','Business Value ÷ Story Points'],['Normalização por indicador','(x − min) ÷ (max − min) × 10, aplicada a cada framework antes da média  |  Sem isso o RICE (milhões) dominaria WSJF e Value/Effort (unidades) e os dois últimos não influenciariam o resultado',true]] },
          { cls:'s', pct:'40%', title:'Motor Semântico (IA)', desc:'O Ollama analisa a descrição qualitativa de cada feature e extrai três dimensões de 0 a 10.',
            blocks:[['Innovation Score','Nível de inovação e diferenciação'],['Risk Adjustment Score','Risco técnico percebido (10 = altíssimo)'],['Semantic Value Score','Valor de negócio inferido da descrição'],['Data Imputation','Se métricas forem omitidas pelo PO, a IA infere valores realistas com base na descrição',true]] },
          { cls:'e', pct:'20%', title:'Alinhamento Estratégico', desc:'O Ollama pontua o quanto cada feature está alinhada com as diretrizes da organização.',
            blocks:[['strategic_alignment (0–10)','Cruzamento com o Contexto Estratégico configurado na aba Histórico'],['Configurável por empresa','Cada organização define seus próprios critérios estratégicos sem alterar código',true]] },
        ].map(e => (
          <div key={e.cls} className={`meth-card meth-card-${e.cls}`}>
            <div className="meth-pct">{e.pct}</div><h3>{e.title}</h3><p>{e.desc}</p>
            <div className="meth-blocks">
              {e.blocks.map(([k,v,note]) => <div key={k} className={`mb ${note?'mb-note':''}`}><strong>{k}</strong><br/>{v}</div>)}
            </div>
          </div>
        ))}
      </div>
      <div className="meth-cycle">
        <h3><RefreshCw {...ICO} />Ciclo de Aprendizado Contínuo (Human-in-the-loop)</h3>
        <div className="cycle-steps">
          {[['Planning','Upload do backlog · priorização híbrida com contexto histórico injetado automaticamente'],
            ['Execução','Sprint em andamento · equipe desenvolve as features na ordem priorizada'],
            ['Retrospectiva','Equipe reporta esforço real e responde questionário estruturado por feature'],
            ['Aprendizado','Ollama analisa deltas Planejado vs Real e gera Diretriz de Calibragem salva no SQLite'],
            ['Calibração','Na próxima Planning, a diretriz é injetada no prompt — IA prioriza calibrada pelos erros passados'],
          ].map(([t,d],i) => (
            <div key={i} className="cs-item">
              <div className="cs-n">{i+1}</div>
              <div className="cs-body"><strong>{t}</strong><p>{d}</p></div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );

  // ── Render principal ───────────────────────────────────────────────────────
  return (
    <div className="app-wrap">
      <header className="topbar">
        <div className="topbar-l">
          <HapmLogo />
          <div className="logo-txt">
            <span className="logo-brand">HAPM</span>
            <span className="logo-name">Hybrid AI-based Prioritization Model</span>
            <span className="logo-ver">João Vitor Lopes · TCC 2026</span>
          </div>
        </div>
        <div className="topbar-r">
          <OllamaBadge />
          <button className="theme-toggle" onClick={toggleTheme}
            aria-label={theme === 'light' ? 'Ativar tema escuro' : 'Ativar tema claro'}
            title={theme === 'light' ? 'Tema escuro' : 'Tema claro'}>
            {theme === 'light' ? <Moon {...ICO} /> : <Sun {...ICO} />}
          </button>
        </div>
      </header>

      <nav className="tab-nav">
        {TABS.map(({ id, label, Icon, StatusIcon, statusLabel, highlight }) => (
          <button key={id}
            className={`tab-btn ${activeTab===id?'tab-active':''} ${highlight?'tab-highlight':''}`}
            aria-current={activeTab === id ? 'page' : undefined}
            onClick={() => setActiveTab(id)}>
            <Icon {...ICO} />{label}
            {StatusIcon && <StatusIcon {...ICO_CHIP} className="tab-status" />}
            {statusLabel && <span className="sr-only"> ({statusLabel})</span>}
          </button>
        ))}
      </nav>

      <main className="main-content">
        {activeTab === 'planning'    && PlanningView}
        {activeTab === 'sprints'     && SprintsView}
        {activeTab === 'dashboard'   && DashboardView}
        {activeTab === 'history'     && HistoryView}
        {activeTab === 'methodology' && MethodologyView}
      </main>

      {/* Banner flutuante: priorização rodando/concluída enquanto o usuário vê outra coisa */}
      {liveRun && (loading || liveRun.done) && (!viewingLive || activeTab !== 'planning') && (
        <button className={`live-banner ${liveRun.done ? 'live-banner--done' : ''}`} onClick={returnToLive}>
          {liveRun.done
            ? <><CircleCheck {...ICO} />Priorização concluída — clique para ver</>
            : <><LoaderCircle {...ICO} className="spin-ico" />Priorização em execução — {liveRun.label} ({processingProgress?.current ?? 0}/{processingProgress?.total ?? '…'} features)</>}
        </button>
      )}

      {/* Modal: nome da sprint */}
      {showSprintModal && (
        <div className="modal-overlay">
          <div className="modal-box">
            <h3><Rocket {...ICO_BTN} className="modal-ico" />Nomear Sprint</h3>
            <p>Escolha um nome para identificar esta sprint. Você pode usar o padrão ou personalizar.</p>
            <input className="sprint-name-input" type="text" value={pendingSprintName}
              onChange={e => setPendingSprintName(e.target.value)}
              onKeyDown={e => e.key === 'Enter' && handleStartSprint()}
              autoFocus />
            <div className="modal-actions">
              <button className="btn-outline" onClick={() => setShowSprintModal(false)}>Cancelar</button>
              <button className="btn-primary" onClick={handleStartSprint}>
                <Rocket {...ICO_BTN} />Iniciar Sprint
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default App;