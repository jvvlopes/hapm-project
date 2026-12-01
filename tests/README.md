# Testes funcionais do HAPM

Bateria que confere o comportamento descrito no TCC e ensaia a demonstração da defesa.

## Segurança dos dados

- Nenhum teste abre `backend/hapm_agile.db`. Cada bloco copia a pasta `backend/` (sem `venv`, `.env`, bancos e `data/`) para uma pasta temporária **fora do repositório** e sobe o uvicorn de dentro dessa cópia, com o banco indicado para o bloco.
- O md5 de `backend/hapm_agile.db` e de `demo/hapm_demo.db` é calculado no início e no fim da sessão e aparece no resumo do pytest. Se algum mudar, a sessão falha.
- As cópias temporárias são apagadas ao fim de cada bloco.

## Instalação

```bash
python -m venv .venv-test
.venv-test\Scripts\activate                 # macOS/Linux: source .venv-test/bin/activate
pip install -r backend/requirements-dev.txt
python -m playwright install chromium
```

O frontend precisa de Node.js 20.19+ (o próprio teste roda `npm ci`).

## Execução

Na raiz do repositório:

```bash
pytest tests -m "not llm" -v -p no:cacheprovider     # rápido, sem o LLM (~1 min)
pytest tests -m llm -v -p no:cacheprovider           # usa o Ollama/llama3 (~40 min em CPU)
```

Os testes `llm` exigem o Ollama no ar com `llama3` e **em CPU** (`size_vram = 0`). Em GPU de 4 GB o llama3 falha em silêncio; o teste para com a instrução de reinício:

```powershell
$env:CUDA_VISIBLE_DEVICES="-1"; ollama serve
```

## Blocos

| Arquivo | O que confere | LLM |
| :--- | :--- | :---: |
| `test_block1_demo_db.py` | Base de demonstração: priorizações, ranking do Cenário 1, fórmula da fusão, ausência de contingência, sprints, dashboard, pesos, contexto e template | não |
| `test_block2_learning_cycle.py` | Ciclo completo numa base vazia: upload, critérios da hipótese, sprint, estimativas, retrospectiva, diretriz reinjetada, dashboard | sim |
| `test_block3_estimation.py` | Sugestão de horas usando o histórico de sprints fechadas | sim |
| `test_block3_no_history.py` | Sem histórico, a sugestão responde sem chamar o Ollama | não |
| `test_block4_frontend.py` | `npm ci` e `build`; ensaio da demonstração com Playwright (1440×900), vídeo e prints | não |
| `test_block5_performance.py` | Chamada ao Ollama com o modelo frio e com o modelo carregado | sim |
| `test_unit_engines.py` | Chave do cache semântico (contexto injetado) e validação da diretriz de calibragem (sentido, nomes internos, frações, nova geração e texto determinístico), com o LLM simulado | não |

## Variáveis

| Variável | Padrão | Uso |
| :--- | :--- | :--- |
| `HAPM_TEST_PORT` | `8010` | Porta do backend de teste (o Bloco 4 usa a 8000, fixa no frontend) |
| `HAPM_PLANO_B_DIR` | `Path.home() / "Desktop" / "HAPM_plano_B"` | Onde o Bloco 4 grava o vídeo e os prints (fora do repositório) |
| `HAPM_METRICS_FILE` | `<temp>/hapm_test_metrics.json` | Tempos medidos, também impressos no resumo do pytest |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL` | `http://localhost:11434`, `llama3` | Ollama usado pelos testes e pelo backend |

As portas 8000, 8010 e 5173 precisam estar livres. Vídeos e prints não são versionados.
