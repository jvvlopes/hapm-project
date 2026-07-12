import React, { useState, useRef, useContext, useEffect, useCallback, memo } from 'react';
import { ThemeContext } from './context/ThemeContext';
import './App.css';

const API = 'http://localhost:8000';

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
            <button className="sp-btn" onClick={() => onSPChange(item.priority_rank, -1)}>−</button>
            <input type="number" className="sp-inp" value={fb.actual || ''} placeholder="—" min="0"
              onChange={e => onFeedbackChange(item.priority_rank, 'actual', e.target.value)} />
            <button className="sp-btn" onClick={() => onSPChange(item.priority_rank, 1)}>+</button>
          </div>
          {delta !== null && (
            <span className={`delta-chip ${delta > 0 ? 'delta-over' : delta < 0 ? 'delta-under' : 'delta-ok'}`}>
              {delta > 0 ? `+${delta}` : delta === 0 ? '±0' : delta} SP {delta > 0 ? '▲' : delta < 0 ? '▼' : '✓'}
            </span>
          )}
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
  const [results, setResults]       = useState(null);
  const [expandedRow, setExpandedRow] = useState(null);
  const fileInputRef  = useRef(null);
  const logsEndRef    = useRef(null);

  // Sprint
  const [sprintPhase, setSprintPhase]       = useState('idle');
  const [currentSprintId, setCurrentSprintId] = useState(null);
  const [currentSprintName, setCurrentSprintName] = useState('');
  const [featureMap, setFeatureMap]         = useState({});
  const [retroFeedback, setRetroFeedback]   = useState({});
  const [retroInsights, setRetroInsights]   = useState(null);
  const [retroLogs, setRetroLogs]           = useState([]);
  const [retroLoading, setRetroLoading]     = useState(false);

  // Sprint name modal
  const [showSprintModal, setShowSprintModal] = useState(false);
  const [pendingSprintName, setPendingSprintName] = useState('');

  // History
  const [sprintHistory, setSprintHistory]   = useState([]);
  const [strategicContext, setStrategicContext] = useState('');
  const [contextSaving, setContextSaving]   = useState(false);
  const [showResetModal, setShowResetModal] = useState(false);

  // Auto-scroll logs
  useEffect(() => { logsEndRef.current?.scrollIntoView({ behavior: 'smooth' }); }, [processingLogs]);
  useEffect(() => { checkOllama(); }, []);
  useEffect(() => { if (activeTab === 'history' || activeTab === 'sprints') { fetchHistory(); }
                    if (activeTab === 'history') fetchContext(); }, [activeTab]);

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

  const fetchHistory = async () => {
    try { const r = await fetch(`${API}/sprints`); setSprintHistory(await r.json()); } catch {}
  };
  const fetchContext = async () => {
    try { const r = await fetch(`${API}/strategic-context`); const d = await r.json(); setStrategicContext(d.content || ''); } catch {}
  };

  // ── Handlers: Planning ─────────────────────────────────────────────────────
  const handleUpload = async () => {
    if (!file) return;
    setLoading(true); setProcessingLogs([]); setResults(null); setProcessingProgress(null); setExpandedRow(null);
    const formData = new FormData(); formData.append('file', file);
    const modelName = ollamaStatus?.active_model || 'llama3';
    try {
      const response = await fetch(`${API}/upload-and-prioritize`, { method:'POST', body:formData });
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
              setProcessingProgress({ current:0, total:ev.total });
              addLog(`🚀 Iniciando análise de ${ev.total} features com Ollama/${modelName}`, 'start');
              addLog(`⏱  Tempo estimado: ~${ev.total * 35}s (${ev.total} features × ~35s cada)`, 'info');
            } else if (ev.type === 'analyzing') {
              setProcessingProgress({ current:ev.current-1, total:ev.total, feature:ev.feature });
              addLog(`⏳ [${ev.current}/${ev.total}] Analisando: "${ev.feature}"`, 'progress');
            } else if (ev.type === 'feature_done') {
              setProcessingProgress(p => ({ ...p, current:ev.current }));
              addLog(`✅ "${ev.feature}" → Inovação: ${ev.scores.innovation} | Risco: ${ev.scores.risk} | Valor: ${ev.scores.value}`, 'success');
              if (ev.imputed?.length > 0) {
                const fields = ev.imputed.map(i => `${i.key}=${i.value}`).join(', ');
                addLog(`   📊 Data Imputation — a IA inferiu ${ev.imputed.length} campo(s) ausente(s): ${fields}`, 'imputed');
              }
              if (ev.justification) addLog(`   💬 ${ev.justification}`, 'justification');
            } else if (ev.type === 'step') {
              addLog(`🔄 ${ev.message}`, 'step');
            } else if (ev.type === 'complete') {
              setResults(ev.result); setProcessingProgress(p => ({ ...p, current:p?.total ?? 0 }));
              addLog(`🎯 Priorização concluída! ${ev.result.backlog.length} features ranqueadas.`, 'complete');
              setLoading(false);
            }
          } catch {}
        }
      }
    } catch (error) { addLog(`❌ Erro: ${error.message}`, 'error'); setLoading(false); }
  };

  // ── Sprint name modal ──────────────────────────────────────────────────────
  const openSprintModal = () => {
    const next = (sprintHistory.length + 1);
    setPendingSprintName(`Sprint ${next}`);
    setShowSprintModal(true);
  };

  const handleStartSprint = async () => {
    setShowSprintModal(false);
    try {
      const payload = { sprint_name: pendingSprintName.trim() || undefined, backlog: results.backlog };
      const res  = await fetch(`${API}/sprints/create`, { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload) });
      if (!res.ok) { const err = await res.json(); alert(err.detail || 'Erro ao criar Sprint.'); return; }
      const data = await res.json();
      setCurrentSprintId(data.sprint_id); setCurrentSprintName(data.sprint_name);
      const map = {}; (data.feature_map || []).forEach(f => { map[f.title] = f.db_id; }); setFeatureMap(map);
      setSprintPhase('active'); setActiveTab('sprints');
    } catch { alert('Erro ao criar Sprint.'); }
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
    const payload = (results?.backlog || []).map(item => {
      const raw = retroFeedback[item.priority_rank]?.actual;
      const actual = parseFloat(raw);
      return {
        feature_id:    featureMap[item.title] || 0,
        actual_effort: isNaN(actual) ? (item.effort_story_points || 0) : actual,
        team_feedback: retroFeedback[item.priority_rank]?.team_feedback || 'Sem feedback.',
      };
    });
    try {
      const response = await fetch(`${API}/sprints/${currentSprintId}/retrospective`,
        { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload) });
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
            if (ev.type === 'start')    addRetroLog(`🧠 ${ev.message}`, 'start');
            else if (ev.type === 'step') addRetroLog(`📊 ${ev.message}`, 'step');
            else if (ev.type === 'analyzing') addRetroLog(`⏳ ${ev.message}`, 'progress');
            else if (ev.type === 'complete') {
              setRetroInsights(ev.result);
              addRetroLog('✅ Análise concluída — retrospectiva gerada pelo Scrum Master IA.', 'complete');
              setRetroLoading(false); setSprintPhase('retro');
            }
          } catch {}
        }
      }
    } catch (error) { addRetroLog(`❌ Erro: ${error.message}`, 'error'); setRetroLoading(false); }
  };

  const handleNextCycle = () => {
    setResults(null); setSprintPhase('idle'); setCurrentSprintId(null); setCurrentSprintName('');
    setFeatureMap({}); setRetroFeedback({}); setRetroInsights(null);
    setProcessingLogs([]); setProcessingProgress(null); setRetroLogs([]); setFile(null);
    setExpandedRow(null); setActiveTab('planning'); fetchHistory();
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
      setFeatureMap({}); setRetroFeedback({}); setRetroInsights(null);
      setProcessingLogs([]); setProcessingProgress(null); setFile(null);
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
  const sprintLabel = sprintPhase === 'active' ? 'Sprints 🔴' : sprintPhase === 'retro' ? 'Sprints ✓' : 'Sprints';
  const TABS = [
    { id:'planning',    label:'📋 Planning' },
    { id:'sprints',     label:`🏃 ${sprintLabel}`, highlight: sprintPhase !== 'idle' },
    { id:'history',     label:'📊 Histórico' },
    { id:'methodology', label:'🧮 Metodologia' },
  ];

  // ── LogPanel component ─────────────────────────────────────────────────────
  const LogPanel = ({ logs, loading: busy, progress, title }) => (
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
      <div className="log-body">
        {logs.map((log, i) => (
          <div key={i} className={`log-line log-${log.type}`}>
            <span className="log-time">{log.time}</span>
            <span className="log-msg">{log.message}</span>
          </div>
        ))}
        <div ref={logsEndRef} />
      </div>
    </div>
  );

  // ── PLANNING VIEW ──────────────────────────────────────────────────────────
  const PlanningView = (
    <div className="view">
      <div className="view-header">
        <div><h2 className="view-title">Sprint Planning</h2>
          <p className="view-sub">Faça upload do backlog para iniciar a priorização híbrida com IA local</p></div>
        <button className="btn-outline" onClick={() => window.open(`${API}/template`, '_blank')}>⬇ Baixar Template Excel</button>
      </div>

      <div className={`upload-zone ${loading ? 'upload-zone--busy' : ''}`} onClick={() => !loading && fileInputRef.current?.click()}>
        <input type="file" ref={fileInputRef} accept=".xlsx,.xls" style={{ display:'none' }} onChange={e => setFile(e.target.files[0])} />
        <div className="upload-icon">📥</div>
        <p className="upload-title">{file ? file.name : 'Clique para fazer upload do backlog (.xlsx)'}</p>
        <p className="upload-hint">Colunas: title, description + métricas opcionais (IA preenche as faltantes)</p>
        {file && !loading && (
          <button className="btn-primary" style={{ marginTop:'1rem' }} onClick={e => { e.stopPropagation(); handleUpload(); }}>
            🚀 Executar Modelo Híbrido HAPM
          </button>
        )}
        {loading && <div className="upload-busy"><span className="spinner" /><span>Processando com Ollama — cada feature leva ~30–60s</span></div>}
      </div>

      {processingLogs.length > 0 && (
        <LogPanel logs={processingLogs} loading={loading} progress={processingProgress}
          title={`Log de Processamento — Ollama/${ollamaStatus?.active_model || 'llama3'}`} />
      )}

      {results && (
        <div className="results-section">
          <div className="results-header">
            <div><h3>Priorização Concluída</h3>
              <p className="results-meta">{results.backlog.length} features · fusão 40% Q + 40% S + 20% E · {ollamaStatus?.active_model || 'llama3'}</p>
            </div>
            {sprintPhase === 'idle'
              ? <button className="btn-primary" onClick={openSprintModal}>🏃 Iniciar Sprint</button>
              : <div className="sprint-active-badge">Sprint ativa: <strong>{currentSprintName}</strong></div>
            }
          </div>
          <p className="results-hint">💡 Clique em qualquer feature para ver o cálculo detalhado</p>
          <div className="table-wrapper">
            <table>
              <thead><tr><th>#</th><th>Feature</th><th>Análise IA</th><th>Score</th><th title="40% Quantitativo | 40% Semântico | 20% Estratégico">Q · S · E</th><th>SP</th><th>Prioridade</th><th></th></tr></thead>
              <tbody>
                {results.backlog.map(item => {
                  const isOpen = expandedRow === item.priority_rank;
                  const rb  = item.rice_breakdown || {};
                  const wb2 = item.wsjf_breakdown || {};
                  return (
                    <React.Fragment key={item.priority_rank}>
                      <tr className={`result-row ${isOpen ? 'result-row--open' : ''}`}
                          onClick={() => setExpandedRow(prev => prev === item.priority_rank ? null : item.priority_rank)}
                          style={{ cursor:'pointer' }}>
                        <td><span className="rank-chip">#{item.priority_rank}</span></td>
                        <td className="td-feature"><strong>{item.title}</strong></td>
                        <td><span className="td-truncate" title={item.ai_justification}>{item.ai_justification || '—'}</span></td>
                        <td><strong className="score-val">{item.final_priority_score}</strong></td>
                        <td><div className="score-pills">
                          <span className="pill pill-q" title="Motor Quantitativo">Q {item.quantitative_score_normalized}</span>
                          <span className="pill pill-s" title="Motor Semântico (Ollama)">S {item.semantic_score_normalized}</span>
                          <span className="pill pill-e" title="Alinhamento Estratégico">E {item.strategic_alignment}</span>
                        </div></td>
                        <td>{item.effort_story_points ?? '?'} SP</td>
                        <td><span className={`badge badge-${item.priority_category==='Alta'?'alta':item.priority_category==='Média'?'media':'baixa'}`}>{item.priority_category}</span></td>
                        <td className="expand-toggle">{isOpen ? '▲' : '▼'}</td>
                      </tr>
                      {isOpen && (
                        <tr className="detail-row"><td colSpan="8">
                          <div className="detail-panel">
                            {item.ai_justification && (
                              <div className="detail-justification">
                                <span className="detail-label">💬 Análise Semântica Completa (Ollama)</span>
                                <p>{item.ai_justification}</p>
                              </div>
                            )}
                            <div className="detail-engines">
                              <div className="detail-engine detail-engine-q">
                                <div className="de-title"><span className="pill pill-q">Q</span>40% Motor Quantitativo</div>
                                <div className="de-rows">
                                  <div className="de-row"><span className="de-key">RICE</span><span className="de-formula">({rb.r??'?'} × {rb.i??'?'} × {rb.c??'?'}) ÷ {rb.e??'?'}</span><span className="de-val">{item.rice_score?.toFixed(2)??'?'}</span></div>
                                  <div className="de-row"><span className="de-key">WSJF</span><span className="de-formula">({wb2.bv??'?'} + {wb2.tc??'?'} + {wb2.rr??'?'}) ÷ {wb2.js??'?'}</span><span className="de-val">{item.wsjf_score?.toFixed(2)??'?'}</span></div>
                                  <div className="de-row"><span className="de-key">Value/Effort</span><span className="de-formula">{wb2.bv??'?'} ÷ {item.effort_story_points??'?'}</span><span className="de-val">{item.value_effort_score?.toFixed(2)??'?'}</span></div>
                                  <div className="de-row de-row-result"><span className="de-key">Normalizado (Min-Max)</span><span className="de-formula">→ 0–10</span><span className="de-val de-val-strong">{item.quantitative_score_normalized}</span></div>
                                </div>
                              </div>
                              <div className="detail-engine detail-engine-s">
                                <div className="de-title"><span className="pill pill-s">S</span>40% Motor Semântico</div>
                                <div className="de-rows">
                                  <div className="de-row"><span className="de-key">Inovação</span><span className="de-formula">avaliação da IA</span><span className="de-val">{item.innovation_score??'?'}/10</span></div>
                                  <div className="de-row"><span className="de-key">Risco Técnico</span><span className="de-formula">avaliação da IA</span><span className="de-val">{item.risk_adjustment_score??'?'}/10</span></div>
                                  <div className="de-row"><span className="de-key">Valor Semântico</span><span className="de-formula">avaliação da IA</span><span className="de-val">{item.semantic_value_score??'?'}/10</span></div>
                                  <div className="de-row de-row-result"><span className="de-key">Média dos 3</span><span className="de-formula">→ score S</span><span className="de-val de-val-strong">{item.semantic_score_normalized}</span></div>
                                </div>
                              </div>
                              <div className="detail-engine detail-engine-e">
                                <div className="de-title"><span className="pill pill-e">E</span>20% Alinhamento Estratégico</div>
                                <div className="de-rows">
                                  <div className="de-row"><span className="de-key">Alinhamento</span><span className="de-formula">cruzamento com contexto</span><span className="de-val">{item.strategic_alignment??'?'}/10</span></div>
                                </div>
                              </div>
                            </div>
                            <div className="detail-fusion">
                              <span className="detail-label">⚖️ Fusão Híbrida Final</span>
                              <div className="fusion-formula">
                                Score = <span className="fq">0,4 × {item.quantitative_score_normalized}</span> + <span className="fs">0,4 × {item.semantic_score_normalized}</span> + <span className="fe">0,2 × {item.strategic_alignment}</span> = <strong>{item.final_priority_score}</strong>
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
  const fmt = (iso) => iso ? new Date(iso).toLocaleDateString('pt-BR', { day:'2-digit', month:'2-digit', year:'numeric' }) : '—';

  const SprintsView = (
    <div className="view">
      {/* Sprint ativa — gestão */}
      {sprintPhase === 'active' && results && (
        <>
          <div className="view-header">
            <div><h2 className="view-title">Sprint Ativa: {currentSprintName}</h2>
              <p className="view-sub">Preencha o esforço real e o questionário ao encerrar a sprint</p></div>
            <div className="fill-counter">
              <span className="fill-n">{(results?.backlog||[]).filter(i => retroFeedback[i.priority_rank]?.actual).length}</span>
              <span className="fill-sep">/</span>
              <span className="fill-t">{results?.backlog.length||0}</span>
              <span className="fill-lbl">preenchidos</span>
            </div>
          </div>
          <div className="fcard-grid">
            {(results?.backlog||[]).map(item => (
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
            <button className="btn-primary btn-lg" onClick={handleFinishSprint} disabled={retroLoading}>
              {retroLoading ? <><span className="spinner" />Analisando com Ollama…</> : '🧠 Encerrar Sprint e Gerar Retrospectiva'}
            </button>
          </div>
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
            <h4>💬 Perguntas Reflexivas para a Equipe</h4>
            <ol className="retro-ol">{retroInsights.retro_questions.map((q,i) => <li key={i}>{q}</li>)}</ol>
          </div>
          <div className="retro-card card-border-default">
            <h4>🔧 Melhorias de Processo Recomendadas</h4>
            <p>{retroInsights.process_improvements}</p>
          </div>
          <div className="retro-learning-card">
            <div className="learning-tag">🔄 LIÇÃO SALVA NO BANCO · SERÁ INJETADA NA PRÓXIMA PLANNING</div>
            {retroInsights.ai_learnings_for_next_sprint
              ? <><p className="learning-q">"{retroInsights.ai_learnings_for_next_sprint}"</p>
                  <p className="learning-hint">Na próxima Planning, o Ollama lerá esta diretriz antes de priorizar qualquer feature.</p></>
              : <p className="learning-hint">Nenhuma diretriz específica gerada neste ciclo.</p>}
          </div>
          <button className="btn-primary" style={{ marginTop:'1.5rem' }} onClick={handleNextCycle}>▶ Iniciar Próximo Ciclo</button>
        </>
      )}

      {/* Lista de todas as sprints */}
      {sprintPhase === 'idle' && (
        <div className="view-center">
          <div className="empty-state">
            <span className="empty-icon">🏃</span>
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

  // ── HISTORY VIEW ───────────────────────────────────────────────────────────
  const HistoryView = (
    <div className="view">
      <div className="view-header">
        <div><h2 className="view-title">Histórico & Memória</h2>
          <p className="view-sub">Aprendizados acumulados e contexto estratégico da organização</p></div>
        <button className="btn-danger-outline" onClick={() => setShowResetModal(true)}>🗑 Resetar Banco</button>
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
                      {s.ai_learnings && <div className="tl-learning"><span>🧠</span><p>{s.ai_learnings}</p></div>}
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
            {contextSaving ? '✓ Salvo!' : '💾 Salvar Contexto'}
          </button>
        </div>
      </div>
      {showResetModal && (
        <div className="modal-overlay"><div className="modal-box">
          <h3>⚠️ Resetar banco de dados?</h3>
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
        <p className="mf-label">FÓRMULA DE PRIORIZAÇÃO FINAL</p>
        <div className="mf-eq">Score = <span className="mf-q">0,4 × Q</span> + <span className="mf-s">0,4 × S</span> + <span className="mf-e">0,2 × E</span></div>
        <div className="mf-legend">
          <span className="mf-q">Q = Motor Quantitativo (0–10, normalizado Min-Max)</span>
          <span className="mf-s">S = Motor Semântico · média(Inovação, Risco, Valor) via Ollama</span>
          <span className="mf-e">E = Alinhamento Estratégico (0–10)</span>
        </div>
      </div>
      <div className="meth-grid">
        {[
          { cls:'q', pct:'40%', title:'Motor Quantitativo', desc:'Média de três frameworks ágeis reconhecidos, normalizados para 0–10 via Min-Max antes da fusão.',
            blocks:[['RICE','(Reach × Impact × Confidence) ÷ Effort'],['WSJF','(Business Value + Time Criticality + Risk Reduction) ÷ Job Size'],['Value / Effort','Business Value ÷ Story Points'],['Normalização Min-Max','(x − min) ÷ (max − min) × 10  |  Necessária: RICE gera milhares, WSJF gera decimais',true]] },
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
        <h3>🔄 Ciclo de Aprendizado Contínuo (Human-in-the-loop)</h3>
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
          <span className="logo-mark">HAPM</span>
          <div className="logo-txt">
            <span className="logo-name">Hybrid AI-based Prioritization Model</span>
            <span className="logo-ver">João Vitor Lopes · TCC 2026</span>
          </div>
        </div>
        <div className="topbar-r"><OllamaBadge /><button className="theme-toggle" onClick={toggleTheme}>{theme==='light'?'🌙':'☀️'}</button></div>
      </header>

      <nav className="tab-nav">
        {TABS.map(tab => (
          <button key={tab.id}
            className={`tab-btn ${activeTab===tab.id?'tab-active':''} ${tab.highlight?'tab-highlight':''}`}
            onClick={() => setActiveTab(tab.id)}>
            {tab.label}
          </button>
        ))}
      </nav>

      <main className="main-content">
        {activeTab === 'planning'    && PlanningView}
        {activeTab === 'sprints'     && SprintsView}
        {activeTab === 'history'     && HistoryView}
        {activeTab === 'methodology' && MethodologyView}
      </main>

      {/* Modal: nome da sprint */}
      {showSprintModal && (
        <div className="modal-overlay">
          <div className="modal-box">
            <h3>🏃 Nomear Sprint</h3>
            <p>Escolha um nome para identificar esta sprint. Você pode usar o padrão ou personalizar.</p>
            <input className="sprint-name-input" type="text" value={pendingSprintName}
              onChange={e => setPendingSprintName(e.target.value)}
              onKeyDown={e => e.key === 'Enter' && handleStartSprint()}
              autoFocus />
            <div className="modal-actions">
              <button className="btn-outline" onClick={() => setShowSprintModal(false)}>Cancelar</button>
              <button className="btn-primary" onClick={handleStartSprint}>Iniciar Sprint</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default App;