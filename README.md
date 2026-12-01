<div align="center">

# HAPM

**Hybrid AI-based Prioritization Model**

Priorização de *backlog* ágil que combina métricas numéricas, leitura semântica por IA local e o plano estratégico da área, e aprende com cada retrospectiva.

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React%20%2B%20Vite-frontend-61DAFB?logo=react&logoColor=black)
![Ollama](https://img.shields.io/badge/Ollama-llama3%20local-000000)
![Uso](https://img.shields.io/badge/uso-acad%C3%AAmico-lightgrey)

</div>

---

## Sumário

- [Sobre o projeto](#sobre-o-projeto)
- [Como funciona](#como-funciona)
- [Funcionalidades](#funcionalidades)
- [Arquitetura](#arquitetura)
- [Requisitos](#requisitos)
- [Instalação](#instalação)
- [Dados de demonstração](#dados-de-demonstração)
- [Como usar](#como-usar)
- [Configuração](#configuração)
- [Solução de problemas](#solução-de-problemas)
- [Resultados e limitações](#resultados-e-limitações)
- [Documentação técnica](#documentação-técnica)
- [Contexto acadêmico](#contexto-acadêmico)

---

## Sobre o projeto

Antes de cada *sprint*, o *Product Owner* decide o que entra. Essa decisão costuma depender da experiência de quem decide e de critérios que ninguém registra. *Frameworks* como RICE e WSJF trazem números para a conversa, mas dependem de preenchimento manual, não leem a descrição da demanda e não aprendem com os erros de estimativa da equipe.

O HAPM é uma ferramenta web que ataca esses três pontos:

1. **Combina três critérios** em uma nota única e auditável, com a memória de cálculo de cada item.
2. **Lê o texto da demanda** com um modelo de linguagem (LLM) que roda na própria máquina, sem enviar dados para a nuvem.
3. **Aprende com a retrospectiva**: os desvios entre o estimado e o realizado viram uma diretriz de calibragem que entra na priorização seguinte.

O projeto é o artefato do Trabalho de Conclusão de Curso descrito em [Contexto acadêmico](#contexto-acadêmico).

---

## Como funciona

```
Score = 0,4 × Q + 0,4 × S + 0,2 × E        (cada componente de 0 a 10)
```

| Motor | O que avalia | Como |
| :--- | :--- | :--- |
| **Q · Quantitativo** | Valor e custo declarados | RICE, WSJF e Valor/Esforço, cada um normalizado por *Min-Max* antes da média, para que o RICE (na casa dos milhões) não anule os outros dois |
| **S · Semântico** | O que o texto diz | llama3 local avalia inovação, risco técnico e valor a partir da descrição, com justificativa em linguagem natural, e infere métricas deixadas em branco (*Data Imputation*) |
| **E · Estratégico** | Aderência ao plano | Nota de alinhamento entre cada demanda e o plano estratégico escrito pela própria área |

Os pesos são configuráveis na interface e ficam registrados em cada priorização.

![Ciclo de aprendizado contínuo](docs/diagramas/diagrama_ciclo_aprendizado.png)

O ciclo *human-in-the-loop* tem cinco etapas: **Planning → Execução → Retrospectiva → Aprendizado → Calibração**. A IA propõe; a equipe decide o escopo, estima e avalia o resultado.

---

## Funcionalidades

- **Priorização híbrida** a partir de uma planilha, com log de processamento em tempo real (SSE) e rascunhos salvos automaticamente
- **Painel por história** com notas Q, S e E, justificativa da IA e memória de cálculo
- **Seleção do escopo da *sprint*** com indicador de capacidade frente à *velocity* histórica
- **Backlog global de pendências**, com repriorização sob o contexto e as diretrizes atuais
- **Estimativa colaborativa** (*Planning Poker*): votos ocultos, mediana e sinalização de divergência
- **Sugestão de horas pela IA** com base no histórico, revelada só depois dos votos para não ancorar a equipe
- **Retrospectiva estruturada** que gera e persiste a diretriz de calibragem
- **Dashboard** com *velocity*, erro de estimativa da equipe × IA, evolução do aprendizado e projeção do *backlog*
- **Pesos da fusão** ajustáveis por *sliders*

---

## Arquitetura

![Arquitetura do HAPM](docs/diagramas/diagrama_arquitetura.png)

| Camada | Tecnologia |
| :--- | :--- |
| Apresentação | React + Vite (SPA) |
| Aplicação | FastAPI (Python), REST + Server-Sent Events |
| Persistência | SQLite + SQLAlchemy |
| IA local | Ollama + llama3, em `http://localhost:11434` |

```
hapm-project/
├── backend/
│   ├── main.py              # endpoints da API
│   ├── engine/              # motores quantitativo, semântico, fusão, retrospectiva, estimativa
│   ├── utils/               # parser da planilha, cliente do Ollama, logger
│   ├── database/            # modelos SQLAlchemy
│   ├── data/                # pesos e contexto estratégico
│   └── requirements.txt
├── frontend/                # React + Vite
├── demo/                    # base de demonstração e planilhas dos cenários
├── docs/                    # diagramas, especificações e guias de execução
└── scripts/                 # instalação e execução em um clique (Windows) ou um comando (macOS)
```

---

## Requisitos

| Item | Mínimo | Recomendado |
| :--- | :--- | :--- |
| Sistema | macOS 12, Windows 10 ou Linux | macOS com Apple Silicon (M1 ou superior) |
| Memória RAM | 8 GB | 16 GB |
| Espaço livre | 8 GB (o modelo llama3 ocupa cerca de 4,7 GB) | 10 GB |
| Python | 3.11 | 3.12 |
| Node.js | 20.19 (ou 22.12) | LTS atual |
| Ollama | versão atual | versão atual |

Em computadores sem GPU compatível, o llama3 roda na CPU: funciona, mas cada priorização pode levar alguns minutos.

---

## Instalação

### Windows (recomendado: clique duplo)

1. Instale os pré-requisitos, todos com instalador gráfico:
   - **Python 3.12**: [python.org/downloads/windows](https://www.python.org/downloads/windows/). Na primeira tela do instalador, marque **Add python.exe to PATH**.
   - **Node.js LTS**: [nodejs.org](https://nodejs.org)
   - **Ollama**: [ollama.com/download/windows](https://ollama.com/download/windows)
2. Baixe o projeto: botão verde **Code → Download ZIP** nesta página, e extraia em `C:\HAPM` (evite pastas sincronizadas pelo OneDrive).
3. Na pasta `scripts`, dê clique duplo, nesta ordem:

   | Arquivo | O que faz | Quando |
   | :--- | :--- | :--- |
   | `1_INSTALAR.bat` | Confere o computador, instala as dependências do backend e do frontend e baixa o llama3 | Uma vez |
   | `2_CARREGAR_DEMO.bat` | Carrega a base de demonstração (faz backup da base atual) | Quando quiser os dados do TCC |
   | `3_INICIAR_HAPM.bat` | Reinicia o Ollama em modo CPU, sobe o backend e o frontend e abre o navegador em http://localhost:5173 | Sempre que for usar |

   Para encerrar, volte à janela preta do `3_INICIAR_HAPM.bat` e pressione **Enter**. Se a janela for fechada no X, a próxima execução encerra o que tiver ficado aberto.

O Ollama roda na **CPU** por padrão, que é a configuração usada no TCC (placas NVIDIA com pouca memória falham em silêncio com o llama3). Para usar a GPU, rode `powershell -ExecutionPolicy Bypass -File scripts\start_windows.ps1 -UseGpu`.

O passo a passo detalhado, com o que esperar em cada tela e os problemas comuns, está em [docs/EXECUTAR_NO_WINDOWS.md](docs/EXECUTAR_NO_WINDOWS.md).

### macOS (scripts)

1. Instale os pré-requisitos, todos com instalador gráfico:
   - **Python 3.12**: [python.org/downloads/macos](https://www.python.org/downloads/macos/)
   - **Node.js LTS**: [nodejs.org](https://nodejs.org)
   - **Ollama**: [ollama.com/download/mac](https://ollama.com/download/mac). Abra o aplicativo uma vez; ele fica no menu superior.
2. Baixe o projeto: botão verde **Code → Download ZIP** nesta página, e descompacte em uma pasta (por exemplo, `Documentos/hapm-project`). Quem usa Git pode clonar:
   ```bash
   git clone https://github.com/jvvlopes/hapm-project.git
   ```
3. No Terminal, dentro da pasta do projeto:
   ```bash
   bash scripts/setup_mac.sh      # dependências do backend e do frontend + download do llama3
   bash scripts/start_mac.sh      # sobe tudo e abre o navegador em http://localhost:5173
   ```
   Para encerrar, volte ao Terminal e pressione `Ctrl + C`.

O passo a passo detalhado, com prints do que esperar e plano B, está em [docs/EXECUTAR_NO_MAC.md](docs/EXECUTAR_NO_MAC.md).

### Linux (manual)

```bash
# 1. Modelo de linguagem
ollama pull llama3

# 2. Backend (terminal 1)
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn main:app --port 8000

# 3. Frontend (terminal 2)
cd frontend
npm ci
npm run dev                       # http://localhost:5173
```

> O backend precisa ser iniciado **de dentro da pasta `backend/`**, porque o banco SQLite é criado no diretório atual.
>
> GPUs NVIDIA com pouca memória (4 GB ou menos) podem falhar em silêncio ao carregar o llama3. Nesse caso, feche o Ollama e inicie-o forçando CPU: `CUDA_VISIBLE_DEVICES=-1 ollama serve`. O valor precisa ser `-1`: uma variável vazia não desliga a GPU. (No Windows, o `3_INICIAR_HAPM.bat` já faz isso.)

---

## Dados de demonstração

A pasta `demo/` traz o material usado na validação do TCC:

| Arquivo | Conteúdo |
| :--- | :--- |
| `demo/hapm_demo.db` | Base com seis priorizações dos três cenários (todas promovidas), seis *sprints* encerradas com diretriz de calibragem e *dashboard* de *velocity* e acurácia populado |
| `demo/cenarios/*.xlsx` | Planilhas de *backlog* dos três cenários do PAR (dados sintéticos) |
| `demo/cenarios/contexto_*.txt` | Plano estratégico de cada cenário |

Para carregar a base de demonstração:

- **Windows:** clique duplo em `scripts\2_CARREGAR_DEMO.bat` (ele encerra um backend que esteja aberto antes de trocar a base).
- **macOS**, com o HAPM parado: `bash scripts/load_demo_mac.sh`.
- **Linux**, com o HAPM parado: copie `demo/hapm_demo.db` para `backend/hapm_agile.db` e o conteúdo de `demo/data/` para `backend/data/`.

Os scripts fazem backup da base atual antes de substituí-la e copiam também `demo/data/` (pesos e contexto estratégico) para `backend/data/`.

---

## Como usar

1. **Contexto estratégico**: na aba *Histórico*, seção *Contexto Estratégico*, cole o plano da área (objetivos, restrições obrigatórias, riscos). A aba *Planning* mostra, no topo, o contexto e os pesos que a próxima priorização vai usar.
2. **Planilha**: baixe o *template* na própria interface, preencha uma linha por história (campos numéricos podem ficar em branco) e envie.
3. **Priorização**: acompanhe o log; ao final, abra o painel de cada história para ver as notas e a justificativa.
4. **Sprint**: marque as histórias que entram, confira a capacidade e inicie a *sprint*.
5. **Estimativa**: a equipe vota as horas de cada história; a sugestão da IA aparece depois da revelação.
6. **Retrospectiva**: ao encerrar, informe esforço e horas reais e responda ao questionário. A diretriz de calibragem gerada entra na próxima priorização.
7. **Dashboard**: acompanhe *velocity* e a precisão das estimativas.

---

## Configuração

| Variável | Padrão | Uso |
| :--- | :--- | :--- |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Endereço do Ollama |
| `OLLAMA_MODEL` | `llama3` | Modelo usado pelos motores semântico, de retrospectiva e de estimativa |

As variáveis são lidas do ambiente do processo. O backend **não** carrega arquivo `.env`: defina-as no terminal antes de iniciar, por exemplo `OLLAMA_MODEL=llama3 bash scripts/start_mac.sh` (os scripts repassam o ambiente ao backend).

O *frontend* chama a API em `http://localhost:8000` (endereço fixo em `frontend/src/App.jsx`), por isso o *backend* precisa rodar na porta 8000.

Os pesos da fusão são ajustados na aba *Histórico* e ficam em `backend/data/weights.json`; o contexto estratégico, editado na mesma aba, fica em `backend/data/strategic_context.txt`. Na ausência dos arquivos, valem os pesos padrão 40/40/20 e um contexto vazio.

> Os resultados do TCC foram obtidos com `llama3` (8B). Outros modelos funcionam, mas produzem notas diferentes.

---

## Solução de problemas

| Sintoma | Causa provável | Solução |
| :--- | :--- | :--- |
| Selo "Ollama offline" na interface | Aplicativo do Ollama fechado | Abra o Ollama e recarregue a página |
| Erro `model "llama3" not found` | Modelo não baixado | `ollama pull llama3` |
| Notas semânticas todas iguais | Modelo caiu em contingência (falta de memória) | Feche outros programas; em GPU NVIDIA pequena, rode o Ollama em CPU (ver Instalação) |
| `Address already in use` na porta 8000 ou 5173 | Outra aplicação usando a porta | Encerre a aplicação ou reinicie o computador |
| Erro de coluna ao abrir a base | Base de uma versão anterior do esquema | Apague `backend/hapm_agile.db` (ou carregue a base de demonstração) |
| Primeira priorização muito lenta | Modelo sendo carregado na memória | Normal na primeira chamada; as seguintes são mais rápidas |
| `permission denied` ao rodar o script | ZIP descompactado sem permissão de execução | Rode com `bash scripts/nome_do_script.sh` |

---

## Resultados e limitações

A validação usou três cenários do **Plano de Ações Articuladas (PAR)**, do Ministério da Educação, com dados sintéticos e 24 histórias, em duas rodadas.

- Na **primeira rodada**, a hipótese foi refutada: 23 das 24 histórias receberam a mesma nota semântica. A investigação encontrou três falhas encadeadas, entre elas a **degradação silenciosa** do modelo local por falta de memória de vídeo.
- Na **segunda rodada**, com avaliação comparativa em lote e execução em CPU, os três motores passaram a discriminar e a fusão alterou a ordem quantitativa, com casos em que a leitura semântica e o alinhamento reverteram a penalização por esforço.
- A hipótese foi **sustentada em parte**: o alinhamento estratégico divergiu do plano em dois casos, e a evidência é qualitativa, com dados sintéticos e três ciclos simulados.

A versão v1.1 corrige o cache semântico e a geração da diretriz de calibragem, problemas identificados após a coleta; os resultados do TCC foram obtidos antes dessas correções.

Trabalhos futuros: refinar o alinhamento estratégico, sinalizar na interface as falhas do modelo local, usar a dispersão dos motores como critério de aceite e validar com equipes reais.

---

## Documentação técnica

| Documento | Conteúdo |
| :--- | :--- |
| [Guia de execução no Windows](docs/EXECUTAR_NO_WINDOWS.md) | Instalação e execução com clique duplo, passo a passo |
| [Guia de execução no macOS](docs/EXECUTAR_NO_MAC.md) | Instalação passo a passo em outro computador |
| [Template de backlog](docs/especificacoes/especificacao_template_backlog.png) | Campos da planilha de entrada |
| [Fusão do score](docs/especificacoes/especificacao_fusao_score.png) | Normalização e fusão ponderada |
| [Questionário de retrospectiva](docs/especificacoes/especificacao_retrospectiva.png) | Dimensões avaliadas ao fim da *sprint* |
| [Diretriz de calibragem](docs/especificacoes/especificacao_diretriz_calibragem.png) | Como o aprendizado é gerado e reinjetado |
| [Fluxo de atores](docs/diagramas/diagrama_fluxo_atores.png) | Quem preenche cada métrica |

---

## Contexto acadêmico

| Campo | Descrição |
| :--- | :--- |
| **Título** | HAPM — Hybrid AI-based Prioritization Model: um modelo híbrido de priorização de backlog ágil com inteligência artificial local e aprendizado contínuo |
| **Curso** | Bacharelado em Sistemas de Informação |
| **Instituição** | Centro Universitário Academia (UniAcademia), Juiz de Fora, MG |
| **Autor** | João Vitor Amorim Lopes |
| **Orientador** | Prof. Dr. Evaldo de Oliveira |
| **Ano** | 2026 |

**Como citar**

> LOPES, J. V. A. **HAPM**: documentação técnica do Hybrid AI-based Prioritization Model. Juiz de Fora, 2026. Disponível em: https://github.com/jvvlopes/hapm-project.

Projeto de finalidade acadêmica. A revisão textual da documentação contou com apoio de ferramenta de IA; arquitetura, decisões e análise são de responsabilidade do autor.
