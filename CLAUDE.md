# HAPM — Hybrid AI-based Prioritization Model

Ferramenta de priorização inteligente de backlog ágil. TCC de Sistemas de Informação (UniAcademia).
Combina 3 motores: Quantitativo (RICE + WSJF + Valor/Esforço, normalização Min-Max), Semântico (LLM local via Ollama) e Alinhamento Estratégico, fundidos em `Score = 0.4*Q + 0.4*S + 0.2*E`. Possui ciclo de aprendizado contínuo: retrospectiva gera diretriz de calibragem persistida e reinjetada nas próximas priorizações.

## Stack
- **Backend:** FastAPI (Python), SQLite + SQLAlchemy, httpx async para Ollama (llama3, `http://localhost:11434`, formato JSON forçado)
- **Frontend:** React + Vite (SPA, JSX puro, sem TypeScript), CSS próprio em `App.css` com design system por variáveis CSS (tema light/dark via `ThemeContext`)
- **Comunicação:** REST + SSE (Server-Sent Events) para logs de processamento em tempo real

## Como rodar
- Backend: `cd backend && python -m uvicorn main:app --reload` (porta 8000)
- Frontend: `cd frontend && npm run dev`
- Ollama precisa estar rodando: `ollama serve` + modelo `llama3` baixado

## Estrutura do backend
- `main.py` — todos os endpoints (health, strategic-context GET/PUT, template xlsx, db/reset, upload-and-prioritize com SSE, sprints CRUD, retrospective com SSE)
- `engine/quantitative.py` — RICE/WSJF/ValorEsforço; usa helper `_f()` para coerção segura de tipos (Ollama às vezes retorna números como string — NUNCA remover)
- `engine/semantic.py` — análise semântica + Data Imputation via Ollama; cache em memória por título+descrição
- `engine/fusion.py` — normalização Min-Max e fusão 40/40/20; gera `fusion_breakdown`
- `engine/retrospective.py` — Scrum Master IA: perguntas reflexivas + diretriz de calibragem
- `engine/context_injector.py` — concatena contexto estratégico + TODAS as diretrizes de sprints fechadas
- `utils/data_parser.py` — parser do xlsx com mapa de sinônimos de colunas; SEM heurísticas de detecção de linha (já causou bug com falso positivo)
- `utils/ollama_client.py` — cliente centralizado com retry/backoff e `safe_parse_json` (3 estratégias)
- `database/models.py` — Sprint (name, status planning|active|closed|cancelled, ai_learnings, created/started/estimated/ended_at), Feature (efforts, feedback, scores, estimated_hours_team, suggested_hours_ai, actual_hours) e Prioritization (name, filename, result_json, status draft|promoted, sprint_id nullable)
- Priorizações são persistidas automaticamente como draft ao final do `/upload-and-prioritize` (evento `complete` traz `prioritization_id`). CRUD em `/prioritizations` (GET lista/detalhe, PATCH rename, DELETE). `POST /sprints/create` aceita `prioritization_id` opcional e marca o draft como `promoted` com o `sprint_id`.
- Retro (`POST /sprints/{id}/retrospective`) recebe `{feedback: [...], ended_at?: "YYYY-MM-DD"}` (data retroativa opcional). `POST /sprints/{id}/cancel` cancela sem retro/aprendizado; canceladas ficam fora da velocity e o bloqueio 409 considera só `active`.

## Estrutura do frontend
- `src/App.jsx` — app inteiro em um arquivo, 4 abas: Planning, Sprints, Histórico, Metodologia
- `FeatureCard` é componente `memo()` FORA do App (mover para dentro causa perda de foco ao digitar — bug já resolvido, não regredir)
- Chaves de estado por `priority_rank`, NUNCA por índice de array
- SSE consumido com `fetch` + `ReadableStream` (não EventSource, pois é POST)
- Sprint ativa é recuperável após reload: `recoverActiveSprint()` (mount + aba Sprints) reconstrói `sprintBacklog`/`featureMap` a partir de `GET /sprints/{id}/features` — a tela de gestão NÃO pode depender de estado exclusivo da aba Planning
- Fases da sprint no frontend: `idle → estimating (Planning Poker) → active (execução) → retro`. A recuperação decide entre `estimating`/`active` via `sprint.estimated_at`; votos/votantes vivem só no React (reload em meio à votação recomeça a sessão, por design)
- Aba Planning lista "Priorizações salvas" (drafts): clicar reabre o resultado na tabela (checkboxes + painéis) mesmo após reload; com sprint ativa o botão Iniciar Sprint fica desabilitado com tooltip explicando que o draft não se perde

## Regras críticas (aprendidas a caminho)
1. **Schema mudou → deletar `backend/hapm_agile.db`** antes de reiniciar. SQLAlchemy só cria tabelas, não migra colunas. Sempre avisar o usuário quando uma mudança em `models.py` exigir isso.
2. Valores vindos do Ollama podem ser string, int ou float — sempre coagir com `_f()` antes de matemática.
3. Template Excel: linha 1 = chaves técnicas, dados a partir da linha 2. Sem linhas de legenda/descrição.
4. Apenas UMA sprint pode ter status `active` (endpoint retorna 409).
5. Não introduzir dependência de nuvem: privacidade via IA 100% local é pilar do TCC.
6. UI em português brasileiro; código (variáveis/funções) em inglês.
7. Commits na branch `develop`, mensagens em inglês estilo conventional commits (`feat:`, `fix:`).

## Roadmap atual (ordem de implementação)
1. ✅ **Seleção de subconjunto para sprint** (implementado): checkboxes no ranking priorizado + indicador de capacidade (soma SP selecionados vs velocity média via `GET /sprints/velocity`). O frontend envia apenas os itens selecionados; `POST /sprints/create` rejeita backlog vazio (400). Estado `sprintBacklog` guarda o subconjunto da sprint ativa (retro usa ele, não `results.backlog`).
2. ✅ **Planning Poker (completo)**: fase `estimating` entre criação e execução — setup de 2 a 8 votantes locais, votos ocultos ("✓ votou") até todos votarem, mediana consolidada editável, divergência (maior/menor ≥ 3×) destacada com opção de nova rodada. `PUT /sprints/{id}/estimates` persiste `estimated_hours_team` e seta `Sprint.estimated_at` (lista vazia = pulada, também seta). Retro grava `actual_hours` opcional e compara 👥 equipe × 🤖 IA × real. Sugestão da IA: `POST /sprints/{id}/suggest-estimates` (SSE, `engine/estimation.py`) usa histórico de features de sprints `closed` com `actual_hours`; sem histórico não chama Ollama. **Anti-ancoragem**: a sugestão fica oculta ("🤖 pronta") até a revelação dos votos da história — nunca exibir antes, invalida a comparação metodológica. Persiste `suggested_hours_ai` por história (justificativa/similares vivem só na sessão React).
3. **Pesos configuráveis na UI**: sliders 40/40/20 na aba Histórico, validação soma=100%, persistir em tabela de config ou arquivo.
4. **Dashboard de velocity e previsão**: velocity por sprint, erro de estimativa por categoria, projeção de término do backlog.
