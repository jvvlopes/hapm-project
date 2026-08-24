# HAPM — Hybrid AI-based Prioritization Model

Ferramenta de priorização inteligente de backlog ágil. TCC de Sistemas de Informação (UniAcademia).
Combina 3 motores: Quantitativo (RICE + WSJF + Valor/Esforço, normalização Min-Max), Semântico (LLM local via Ollama) e Alinhamento Estratégico, fundidos em `Score = w1*Q + w2*S + w3*E` (padrão 40/40/20, pesos configuráveis na UI). Possui ciclo de aprendizado contínuo: retrospectiva gera diretriz de calibragem persistida e reinjetada nas próximas priorizações.

## Stack
- **Backend:** FastAPI (Python), SQLite + SQLAlchemy, httpx async para Ollama (llama3, `http://localhost:11434`, formato JSON forçado)
- **Frontend:** React + Vite (SPA, JSX puro, sem TypeScript), CSS próprio em `App.css` com design system por variáveis CSS (tema light/dark via `ThemeContext`); ícones via `lucide-react` (única dependência de UI, importada ícone a ícone para tree-shaking)
- **Comunicação:** REST + SSE (Server-Sent Events) para logs de processamento em tempo real

## Como rodar
- Backend: `cd backend && python -m uvicorn main:app --reload` (porta 8000)
- Frontend: `cd frontend && npm run dev`
- Ollama precisa estar rodando: `ollama serve` + modelo `llama3` baixado

## Estrutura do backend
- `main.py` — todos os endpoints (health, strategic-context GET/PUT, template xlsx, db/reset, upload-and-prioritize com SSE, sprints CRUD, retrospective com SSE)
- `engine/quantitative.py` — RICE/WSJF/ValorEsforço; usa helper `_f()` para coerção segura de tipos (Ollama às vezes retorna números como string — NUNCA remover)
- `engine/semantic.py` — análise semântica + Data Imputation via Ollama; cache em memória por título+descrição
- `engine/fusion.py` — normalização Min-Max **por indicador** (`rice_norm`/`wsjf_norm`/`ve_norm` 0–10 sobre o backlog; `Q = média dos três normalizados`) e fusão com pesos configuráveis (padrão 40/40/20); gera `fusion_breakdown`. NUNCA voltar à média bruta dos scores: o RICE (milhões) domina WSJF/Value-Effort (unidades) e anula os outros dois frameworks
- Pesos persistidos em `data/weights.json` (mesmo padrão do contexto estratégico): `GET/PUT /weights` (validação: cada peso 0–1, soma 1.0 ± 0.001; arquivo ausente/corrompido cai no padrão). O upload lê `load_weights()` e o resultado carrega `weight_configuration` — o frontend exibe os pesos REAIS da priorização executada, nunca hardcoded
- `engine/retrospective.py` — Scrum Master IA: perguntas reflexivas + diretriz de calibragem
- `engine/context_injector.py` — concatena contexto estratégico + TODAS as diretrizes de sprints fechadas
- `utils/data_parser.py` — parser do xlsx com mapa de sinônimos de colunas; SEM heurísticas de detecção de linha (já causou bug com falso positivo)
- `utils/ollama_client.py` — cliente centralizado com retry/backoff e `safe_parse_json` (3 estratégias)
- `database/models.py` — Sprint (name, status planning|active|closed|cancelled, ai_learnings, created/started/estimated/ended_at), Feature (efforts, feedback, scores, estimated_hours_team, suggested_hours_ai, actual_hours) e Prioritization (name, filename, result_json, status draft|promoted, origin upload|leftover, sprint_id nullable)
- Priorizações são persistidas automaticamente como draft ao final do `/upload-and-prioritize` (evento `complete` traz `prioritization_id`). CRUD em `/prioritizations` (GET lista/detalhe, PATCH rename, DELETE). `POST /sprints/create` aceita `prioritization_id` opcional e marca o draft como `promoted` com o `sprint_id`.
- **Backlog global de pendências**: existe no MÁXIMO UMA Prioritization `origin=leftover` ("Backlog Global — pendentes", sempre no topo da lista). Promoção parcial de upload anexa os não selecionados a ela (cada item ganha `source_name` no result_json; ranks reatribuídos — ranks duplicados quebrariam as chaves/seleção do frontend). Promoção parcial do próprio global remove os selecionados (ele NUNCA vira `promoted`); esvaziou → excluído. Merge de origens seta `unified_analysis=false` (scores de rodadas Min-Max distintas não são comparáveis — a UI avisa e sugere repriorizar); reprioritize seta `true`. Migração idempotente `_migrate_leftover_drafts()` roda no import e funde drafts antigos "Backlog restante — X".
- `POST /prioritizations/{id}/reprioritize` (SSE, 409 se promovida): reexecuta o pipeline completo sobre os itens armazenados com contexto/diretrizes ATUAIS, salvando no próprio draft (preserva `source_name`, seta `unified_analysis`). Invalida o cache semântico dos itens antes (senão a reanálise usaria o contexto antigo). Upload e reprioritize compartilham `_prioritization_pipeline(items, persist_fn)`.
- Retro (`POST /sprints/{id}/retrospective`) recebe `{feedback: [...], ended_at?: "YYYY-MM-DD"}` (data retroativa opcional). `POST /sprints/{id}/cancel` cancela sem retro/aprendizado; canceladas ficam fora da velocity e o bloqueio 409 considera só `active`.

## Estrutura do frontend
- `src/App.jsx` — app inteiro em um arquivo, 5 abas: Planning, Sprints, Dashboard, Histórico, Metodologia
- Dashboard consome `GET /dashboard` (uma chamada consolidada): velocity planejado×real por sprint fechada, MAPE de horas equipe×IA (base = horas reais), delta SP planejado×real por sprint (base = planejado, convenção da retro) e projeção `SP dos drafts não promovidos ÷ velocity média`. Gráficos leves em CSS/SVG inline (sem lib externa); todo bloco tem empty state orientando qual dado falta
- `FeatureCard` é componente `memo()` FORA do App (mover para dentro causa perda de foco ao digitar — bug já resolvido, não regredir)
- Chaves de estado por `priority_rank`, NUNCA por índice de array
- SSE consumido com `fetch` + `ReadableStream` (não EventSource, pois é POST)
- Sprint ativa é recuperável após reload: `recoverActiveSprint()` (mount + aba Sprints) reconstrói `sprintBacklog`/`featureMap` a partir de `GET /sprints/{id}/features` — a tela de gestão NÃO pode depender de estado exclusivo da aba Planning
- Fases da sprint no frontend: `idle → estimating (Planning Poker) → active (execução) → retro`. A recuperação decide entre `estimating`/`active` via `sprint.estimated_at`; votos/votantes vivem só no React (reload em meio à votação recomeça a sessão, por design)
- **Faixa `.run-config` no topo da Planning** ("Esta priorização usará"): contexto estratégico vigente (1ª linha, sem markdown), pesos configurados e modelo Ollama, com atalho para o Histórico. É a única razão de `fetchContext()`/`fetchWeights()` rodarem também na aba Planning — não remover do efeito de `activeTab`. Contexto vazio vira variante `--warn` (o alinhamento estratégico ficaria genérico); o flag `contextLoaded` evita que o aviso pisque antes do fetch responder. Uma linha só, sem editor inline — a edição continua no Histórico
- Aba Planning lista "Priorizações salvas" (drafts): clicar reabre o resultado na tabela (checkboxes + painéis) mesmo após reload. Motivo de o botão Iniciar Sprint estar indisponível aparece em `.results-note` **visível** (sprint ativa, draft já promovido ou nenhuma feature marcada) — tooltip não serve em demo projetada, onde ninguém passa o mouse. Draft `promoted` não mostra Iniciar Sprint (só badge + link); o backlog global é um card destacado (ícone Package) com botão "Repriorizar com IA" e chip de origem por linha na tabela
- Aba Histórico acumula memória (timeline) e configuração (contexto + pesos). O `Resetar Banco` fica em `.danger-zone` ao final da aba, nunca no `view-header` — aquele slot é ocupado por ações benignas nas outras telas (ex.: Baixar Template) e o gesto automático é risco em demo
- Execução de priorização é independente da visualização: estados `liveRun`/`viewingLive` (+ `viewingLiveRef` para o loop SSE, que leria closure obsoleto). Abrir um draft durante execução esconde o log ao vivo e mostra banner flutuante clicável (progresso em andamento → concluída); o item em execução aparece na lista com badge pulsante "executando"
- **Sistema visual**: logo própria em SVG inline (`HapmLogo`, fora do App — três motores convergindo em um indicador de prioridade, cores via `--engine-q/s/e`) e favicon próprio em `public/favicon.svg`. Ícones padronizados pelas constantes `ICO` (16px inline), `ICO_BTN` (18px), `ICO_CHIP` (14px) e `ICO_LG`; o painel de log deriva ícone+cor do `type` do evento SSE via `LOG_ICONS` — a mensagem nunca carrega o símbolo. Cores que só passam em AA como preenchimento ganham um token `-txt` próprio para uso em texto no tema claro (`--warning-txt`, `--engine-e-txt`) — nunca usar `--warning`/`--engine-e` crus como cor de texto
- Movimento: transições de 150–250ms com `--dur-*`/`--ease`, e um bloco `@media (prefers-reduced-motion: reduce)` no fim do CSS desliga tudo. Camada "COMPONENTES UNIFICADOS" ao final do `App.css` centraliza botões, chips/badges, alerts, empty states, inputs e foco — alterar geometria de botão ali, não em regra pontual

## Regras críticas (aprendidas a caminho)
1. **Schema mudou → deletar `backend/hapm_agile.db`** antes de reiniciar. SQLAlchemy só cria tabelas, não migra colunas. Sempre avisar o usuário quando uma mudança em `models.py` exigir isso.
2. Valores vindos do Ollama podem ser string, int ou float — sempre coagir com `_f()` antes de matemática.
3. Template Excel: linha 1 = chaves técnicas, dados a partir da linha 2. Sem linhas de legenda/descrição.
4. Apenas UMA sprint pode ter status `active` (endpoint retorna 409).
5. Não introduzir dependência de nuvem: privacidade via IA 100% local é pilar do TCC.
6. UI em português brasileiro; código (variáveis/funções) em inglês.
7. Commits na branch `develop`, mensagens em inglês estilo conventional commits (`feat:`, `fix:`).
8. Em prompts para o Ollama, NUNCA usar exemplos com números concretos — o llama3 papagueia o exemplo verbatim em vez de derivar dos dados (já aconteceu na diretriz de calibragem da retro). Usar templates abstratos com placeholders + regra explícita de nunca copiar literalmente e de usar os valores reais fornecidos.
9. UI usa exclusivamente ícones lucide-react — nunca emojis como elemento visual, nem no frontend nem em mensagens do backend.

## Roadmap atual (ordem de implementação)
1. **[FEITO] Seleção de subconjunto para sprint**: checkboxes no ranking priorizado + indicador de capacidade (soma SP selecionados vs velocity média via `GET /sprints/velocity`). O frontend envia apenas os itens selecionados; `POST /sprints/create` rejeita backlog vazio (400). Estado `sprintBacklog` guarda o subconjunto da sprint ativa (retro usa ele, não `results.backlog`).
2. **[FEITO] Planning Poker (completo)**: fase `estimating` entre criação e execução — setup de 2 a 8 votantes locais, votos ocultos (chip "votou") até todos votarem, mediana consolidada editável, divergência (maior/menor ≥ 3×) destacada com opção de nova rodada. `PUT /sprints/{id}/estimates` persiste `estimated_hours_team` e seta `Sprint.estimated_at` (lista vazia = pulada, também seta). Retro grava `actual_hours` opcional e compara equipe × IA × real. Sugestão da IA: `POST /sprints/{id}/suggest-estimates` (SSE, `engine/estimation.py`) usa histórico de features de sprints `closed` com `actual_hours`; sem histórico não chama Ollama. **Anti-ancoragem**: a sugestão fica oculta (chip "pronta") até a revelação dos votos da história — nunca exibir antes, invalida a comparação metodológica. Persiste `suggested_hours_ai` por história (justificativa/similares vivem só na sessão React).
3. **[FEITO] Pesos configuráveis na UI**: seção "Pesos da Fusão" na aba Histórico — 3 sliders com redistribuição proporcional (soma sempre 100%, estado em percentuais inteiros), botão restaurar padrão, aviso de que valem a partir da próxima priorização. Persistência em `data/weights.json` via `PUT /weights`.
4. **[FEITO] Dashboard de velocity e previsão**: aba Dashboard com 4 blocos — velocity por sprint (barras planejado×real + linha da média), acurácia equipe×IA (MAPE por sprint + card "quem errou menos" no acumulado), evolução do aprendizado (linha do delta SP por sprint + diretrizes de calibragem listadas) e projeção de conclusão do backlog em rascunho.
