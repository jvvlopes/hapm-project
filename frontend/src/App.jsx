import React, { useState, useRef, useContext } from 'react';
import { ThemeContext } from './context/ThemeContext';
import './App.css';

function App() {
  const { theme, toggleTheme } = useContext(ThemeContext);
  const [file, setFile] = useState(null);
  const [results, setResults] = useState(null);
  const [loading, setLoading] = useState(false);
  const [sprintState, setSprintState] = useState("planning"); // planning, active, retro
  const [currentSprintId, setCurrentSprintId] = useState(null);
  const [retroFeedback, setRetroFeedback] = useState({});
  const [retroInsights, setRetroInsights] = useState(null);
  const fileInputRef = useRef(null);

  const handleUpload = async () => {
    if (!file) return;
    setLoading(true);
    const formData = new FormData(); formData.append("file", file);
    try {
      const response = await fetch("http://localhost:8000/upload-and-prioritize", { method: "POST", body: formData });
      const data = await response.json();
      setResults(data);
    } catch (e) { alert("Erro de API."); } finally { setLoading(false); }
  };

  const handleStartSprint = async () => {
    try {
      const response = await fetch("http://localhost:8000/sprints/create", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(results)
      });
      const data = await response.json();
      setCurrentSprintId(data.sprint_id);
      setSprintState("active");
    } catch (e) { alert("Erro ao criar Sprint."); }
  };

  const handleFinishSprint = async () => {
    setLoading(true);
    const payload = results.backlog.map((item, idx) => ({
      feature_id: idx + 1, // Simulação simples do ID do banco
      actual_effort: parseFloat(retroFeedback[item.id]?.actual || item.effort_story_points),
      team_feedback: retroFeedback[item.id]?.comment || "Ok"
    }));

    try {
      const response = await fetch(`http://localhost:8000/sprints/${currentSprintId}/retrospective`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      const data = await response.json();
      setRetroInsights(data);
      setSprintState("retro");
    } catch (e) { alert("Erro na Retrospectiva."); } finally { setLoading(false); }
  };

  const handleFeedbackChange = (id, field, value) => {
    setRetroFeedback(prev => ({ ...prev, [id]: { ...prev[id], [field]: value } }));
  };

  return (
    <div className="app-container">
      <div className="top-bar">
        <div>
          <h1>HAPM Agile Evolutivo</h1>
          <p>Priorização Baseada em IA com Aprendizado Contínuo</p>
        </div>
        <button className="theme-toggle" onClick={toggleTheme}>{theme === 'light' ? '🌙' : '☀️'}</button>
      </div>

      {sprintState === "planning" && (
        <>
          <div className="upload-card" onClick={() => fileInputRef.current.click()}>
            <input type="file" ref={fileInputRef} onChange={e => setFile(e.target.files[0])} />
            <h2>{file ? file.name : "📥 Upload do Backlog"}</h2>
            {file && <button className="btn-primary" onClick={e => { e.stopPropagation(); handleUpload(); }} disabled={loading}>
              {loading ? "Processando IA..." : "Executar Modelo Híbrido"}
            </button>}
          </div>

          {results && (
            <div className="table-wrapper" style={{ marginTop: '20px' }}>
              <div style={{ padding: '20px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <h3>Priorização Finalizada</h3>
                <button className="btn-primary" onClick={handleStartSprint}>🚀 Iniciar Sprint no Jira/Trello</button>
              </div>
              <table>
                <thead><tr><th>Rank</th><th>Feature</th><th>Esforço Estimado</th><th>Score Final</th></tr></thead>
                <tbody>
                  {results.backlog.map(item => (
                    <tr key={item.id}>
                      <td>#{item.priority_rank}</td>
                      <td>{item.title}</td>
                      <td>{item.effort_story_points} points</td>
                      <td>{item.final_priority_score}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}

      {sprintState === "active" && (
        <div className="info-section">
          <h2>Sprint #{currentSprintId} em Andamento 🏃‍♂️</h2>
          <p>A equipe está codificando. Ao final da Sprint, preencha os dados reais abaixo para realizar a Cerimônia de Retrospectiva com a IA.</p>
          
          <table style={{ marginTop: '20px' }}>
            <thead><tr><th>Feature</th><th>Planejado</th><th>Esforço Real (Preencher)</th><th>Feedback da Equipe</th></tr></thead>
            <tbody>
              {results.backlog.map(item => (
                <tr key={item.id}>
                  <td>{item.title}</td>
                  <td>{item.effort_story_points} pts</td>
                  <td><input type="number" placeholder="Ex: 8" onChange={e => handleFeedbackChange(item.id, 'actual', e.target.value)} style={{padding: '5px', width: '80px'}} /></td>
                  <td><input type="text" placeholder="Ex: Tivemos problemas com a API legada" onChange={e => handleFeedbackChange(item.id, 'comment', e.target.value)} style={{padding: '5px', width: '100%'}}/></td>
                </tr>
              ))}
            </tbody>
          </table>
          <button className="btn-primary" style={{ marginTop: '20px' }} onClick={handleFinishSprint} disabled={loading}>
             {loading ? "Analisando Retrospectiva com IA..." : "Encerrar Sprint e Analisar"}
          </button>
        </div>
      )}

      {sprintState === "retro" && retroInsights && (
        <div className="info-section" style={{ borderColor: '#10b981' }}>
          <h2>🧠 Análise da Retrospectiva (Scrum Master IA)</h2>
          
          <h4 style={{marginTop: '15px'}}>Perguntas para provocar a equipe:</h4>
          <ul>{retroInsights.retro_questions.map((q, i) => <li key={i}>{q}</li>)}</ul>
          
          <h4 style={{marginTop: '15px'}}>Melhorias de Processo Recomendadas:</h4>
          <p>{retroInsights.process_improvements}</p>

          <div style={{ background: 'rgba(37, 99, 235, 0.1)', padding: '15px', borderRadius: '8px', marginTop: '20px' }}>
            <h4>🔄 Lição salva no Banco de Dados para a próxima Planning:</h4>
            <p><em>"{retroInsights.ai_learnings_for_next_sprint}"</em></p>
            <small style={{color: 'var(--text-muted)'}}>Na próxima vez que você subir um Excel, a IA usará essa frase no cálculo semântico!</small>
          </div>

          <button className="btn-primary" onClick={() => window.location.reload()}>Iniciar Próximo Ciclo (Planning)</button>
        </div>
      )}
    </div>
  );
}
export default App;