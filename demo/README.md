# Dados de demonstração

Material da validação do TCC: três cenários do **Plano de Ações Articuladas (PAR)**, do Ministério da Educação, com **dados sintéticos** elaborados pelo orientador.

| Arquivo | Conteúdo |
| :--- | :--- |
| `hapm_demo.db` | Base SQLite com seis priorizações dos três cenários (todas promovidas), seis *sprints* encerradas com diretriz de calibragem e o *dashboard* de *velocity* e acurácia populado |
| `data/` | Pesos da fusão e contexto estratégico usados na coleta |
| `cenarios/hapm_cenarioN_*.xlsx` | *Backlog* de cada cenário, no formato do *template* do HAPM |
| `cenarios/contexto_cenarioN_*.txt` | Plano estratégico de cada cenário, para colar em *Contexto Estratégico*, na aba *Histórico* |

Carregar no macOS: `bash scripts/load_demo_mac.sh`. Em outros sistemas, com o HAPM parado, copie `hapm_demo.db` para `backend/hapm_agile.db` e o conteúdo de `data/` para `backend/data/`.

Os cenários são: 1) Diagnóstico e Monitoramento; 2) Gestão Financeira e Prestação de Contas; 3) Formação e Capacitação de Gestores. Cada um tem oito histórias de usuário.
