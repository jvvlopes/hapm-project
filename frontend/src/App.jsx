import React, { useState, useRef, useContext } from 'react';
import { ThemeContext } from './context/ThemeContext';
import './App.css';

function App() {
  const { theme, toggleTheme } = useContext(ThemeContext);
  const [file, setFile] = useState(null);
  const [results, setResults] = useState(null);
  const [loading, setLoading] = useState(false);
  const fileInputRef = useRef(null);

  const handleFileChange = (e) => setFile(e.target.files[0]);

  const handleUpload = async () => {
    if (!file) return alert("Selecione um arquivo .xlsx");
    setLoading(true);
    
    const formData = new FormData();
    formData.append("file", file);

    try {
      const response = await fetch("http://localhost:8000/upload-and-prioritize", {
        method: "POST",
        body: formData,
      });
      if (!response.ok) throw new Error("Erro na API");
      const data = await response.json();
      setResults(data);
    } catch (error) {
      alert("Falha de conexão. O backend está rodando?");
    } finally {
      setLoading(false);
    }
  };

  const getBadgeClass = (cat) => {
    if(cat === 'Alta') return 'badge badge-alta';
    if(cat === 'Média') return 'badge badge-media';
    return 'badge badge-baixa';
  };

  return (
    <div className="app-container">
      <div className="top-bar">
        <div>
          <h1>HAPM Dashboard</h1>
          <p style={{color: "var(--text-muted)"}}>Modelo Híbrido Baseado em IA para Priorização Ágil</p>
        </div>
        <button className="theme-toggle" onClick={toggleTheme}>
          {theme === 'light' ? '🌙 Modo Escuro' : '☀️ Modo Claro'}
        </button>
      </div>

      <div className="info-section">
        <h3>Como este sistema toma decisões? (Metodologia do TCC)</h3>
        <p>Para eliminar o viés humano, o HAPM transforma todas as métricas em uma escala justa de <strong>0 a 10</strong> e avalia os itens em 3 pilares:</p>
        
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: '1rem', marginTop: '1rem' }}>
          <div style={{ background: 'var(--bg-color)', padding: '1rem', borderRadius: '8px' }}>
            <h4>📊 Pilar 1: Quantitativo (40%)</h4>
            <p style={{ fontSize: '0.85rem' }}>Utiliza matemática pura através de dois frameworks famosos de mercado, cujos resultados são "esmagados" (normalizados) para a escala de 0 a 10:</p>
            <ul style={{ fontSize: '0.85rem', marginLeft: '1rem', marginTop: '0.5rem' }}>
              <li><strong>RICE:</strong> (Reach × Impact × Confidence) ÷ Effort. Foca no alcance de usuários pelo esforço.</li>
              <li><strong>WSJF:</strong> Cost of Delay ÷ Job Size. Foca na agilidade (o que perdemos se não fizermos agora).</li>
            </ul>
          </div>

          <div style={{ background: 'var(--bg-color)', padding: '1rem', borderRadius: '8px' }}>
            <h4>🧠 Pilar 2: IA Semântica (40%)</h4>
            <p style={{ fontSize: '0.85rem' }}>Um modelo LLM (Gemini) lê a descrição da feature e recebe uma <strong>Injeção de Contexto</strong> com os objetivos estratégicos atuais da empresa.</p>
            <p style={{ fontSize: '0.85rem', marginTop: '0.5rem' }}>A IA julga (de 0 a 10) coisas que a matemática não vê: risco técnico escondido, potencial de inovação e valor real perante a estratégia.</p>
          </div>

          <div style={{ background: 'var(--bg-color)', padding: '1rem', borderRadius: '8px' }}>
            <h4>🎯 Pilar 3: Estratégico (20%)</h4>
            <p style={{ fontSize: '0.85rem' }}>Uma nota direta (0 a 10) dada pela gestão sobre o quanto este item está alinhado aos OKRs do trimestre.</p>
            <p style={{ fontSize: '0.85rem', marginTop: '0.5rem' }}><strong>O Score Final</strong> é a soma ponderada destes três pilares. O melhor dos dados com o melhor da análise de contexto.</p>
          </div>
        </div>
      </div>

      <div className="upload-card" onClick={() => fileInputRef.current.click()}>
        <input type="file" ref={fileInputRef} accept=".xlsx, .csv" onChange={handleFileChange} />
        <h2>{file ? `📄 ${file.name}` : "📥 Clique aqui para fazer upload do Backlog (.xlsx)"}</h2>
        {file && (
          <button className="btn-primary" onClick={(e) => { e.stopPropagation(); handleUpload(); }} disabled={loading}>
            {loading ? <><div className="spinner"></div> Analisando Contexto com IA (~1 min)...</> : "Executar Modelo Híbrido"}
          </button>
        )}
      </div>

      {results && (
        <div className="table-wrapper">
          <table>
            <thead>
              <tr>
                <th>Rank</th>
                <th>Feature</th>
                <th>Cálculo Matemático</th>
                <th>Score Híbrido Final</th>
                <th>Parecer da Inteligência Artificial</th>
              </tr>
            </thead>
            <tbody>
              {results.backlog.map((item) => (
                <tr key={item.id}>
                  <td><strong>#{item.priority_rank}</strong></td>
                  <td>
                    <div className="text-truncate" title={item.description}>
                      <strong>{item.title}</strong>
                    </div>
                  </td>
                  <td>
                    <span className="badge badge-baixa">Nota Normalizada: {item.quantitative_score_normalized.toFixed(1)}/10</span>
                    <span className="math-breakdown" title="Reach * Impact * Conf / Effort">
                      RICE Bruto: <strong>{item.rice_score.toFixed(1)}</strong>
                    </span>
                    <span className="math-breakdown" title="(BizVal + TimeCrit + RiskRed) / JobSize">
                      WSJF Bruto: <strong>{item.wsjf_score.toFixed(1)}</strong>
                    </span>
                  </td>
                  <td>
                    <span className={getBadgeClass(item.priority_category)}>{item.priority_category}</span>
                    <div style={{ fontSize: '1.2rem', marginTop: '4px' }}>
                      <strong>{item.final_priority_score.toFixed(2)}</strong> <span style={{fontSize: '0.7rem', color: 'var(--text-muted)'}}>/ 10</span>
                    </div>
                  </td>
                  <td>
                    <div className="text-truncate" style={{ maxWidth: "350px", whiteSpace: "normal" }}>
                      <span className="badge badge-media" style={{marginBottom: "4px", display: "inline-block"}}>Nota Semântica: {item.semantic_score_normalized.toFixed(1)}/10</span>
                      <p style={{fontSize: "0.85rem", margin: 0}}>{item.ai_justification}</p>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export default App;