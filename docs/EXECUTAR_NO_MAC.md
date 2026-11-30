# Executando o HAPM em um Mac

Guia para instalar e rodar o HAPM em um MacBook que nunca rodou o projeto. A instalação é feita **uma vez**, com internet; depois o HAPM funciona sem conexão.

| Etapa | Quando | Tempo | Precisa de internet |
| :--- | :--- | :--- | :--- |
| [Parte A · Instalação](#parte-a--instalação) | Com antecedência, em casa ou no escritório | 30 a 40 min (a maior parte é download) | Sim, cerca de 6 GB |
| [Parte B · Teste](#parte-b--teste) | Logo depois da instalação | 5 min | Não |
| [Parte C · No dia](#parte-c--no-dia-da-apresentação) | 15 min antes da apresentação | 3 min | Não |

---

## Antes de começar

No menu da maçã (canto superior esquerdo) → **Sobre este Mac**, confira:

| Item | Ideal | Funciona, com ressalvas |
| :--- | :--- | :--- |
| **Chip** | Apple M1, M2, M3 ou M4 | Intel: o modelo roda na CPU e cada priorização leva alguns minutos |
| **Memória** | 16 GB | 8 GB: feche navegador pesado, Docker e IDEs antes de usar |
| **Espaço livre** | 10 GB | 8 GB |

Para abrir o **Terminal**: `Cmd + Espaço`, digite `Terminal` e tecle Enter.

---

## Parte A · Instalação

### A1. Instalar os três programas

Todos têm instalador gráfico. Se algum já estiver instalado, pule.

1. **Python 3.12**: [python.org/downloads/macos](https://www.python.org/downloads/macos/) → *macOS 64-bit universal2 installer* → abra o `.pkg` e avance até o fim.
2. **Node.js LTS**: [nodejs.org](https://nodejs.org) → botão **LTS** → abra o `.pkg` e avance até o fim. Se o Mac já tiver Node, ele precisa ser 20.19 ou superior (22.12+ na linha 22); versões mais antigas não rodam o *frontend*.
3. **Ollama**: [ollama.com/download/mac](https://ollama.com/download/mac) → arraste o Ollama para **Aplicativos** → abra-o. Se perguntar sobre instalar a linha de comando, clique em **Install** e informe a senha do Mac. Um ícone de lhama aparece na barra superior.

Para conferir, no Terminal:

```bash
python3 --version   # Python 3.12.x
node --version      # v20.19 ou superior (v22.12+ na linha 22)
ollama --version    # ollama version is ...
```

### A2. Baixar o projeto

1. Acesse **https://github.com/jvvlopes/hapm-project**.
2. Clique no botão verde **Code** → **Download ZIP**.
3. Abra o ZIP baixado (ele descompacta sozinho) e mova a pasta para **Documentos**, renomeando-a para `hapm-project`.

### A3. Instalar as dependências e o modelo

No Terminal:

```bash
cd ~/Documents/hapm-project
bash scripts/setup_mac.sh
```

O script confere o Mac, instala as dependências do *backend* e do *frontend* e baixa o llama3 (cerca de 4,7 GB). Ao final aparece:

```
Pronto. Para abrir o HAPM: bash scripts/start_mac.sh
```

Se aparecer uma linha **ERRO**, ela já diz o que fazer. As causas mais comuns estão em [Problemas comuns](#problemas-comuns).

---

## Parte B · Teste

### B1. Carregar os dados da apresentação

```bash
bash scripts/load_demo_mac.sh
```

Isso carrega a base com os três cenários do PAR já processados, as *sprints* encerradas e o *dashboard* populado.

### B2. Abrir o HAPM

```bash
bash scripts/start_mac.sh
```

Em cerca de 20 segundos o navegador abre em **http://localhost:5173**. Confira:

- [ ] O selo do Ollama, no topo da tela, está **verde**
- [ ] A aba **Planning** lista seis priorizações salvas (duas por cenário), todas já promovidas a *sprint*
- [ ] Ao abrir uma do Cenário 1, o ranking aparece e o painel de uma história mostra notas e justificativa
- [ ] A aba **Dashboard** mostra os gráficos de *velocity*, acurácia equipe × IA e evolução do aprendizado. O bloco de **projeção do backlog** mostra um aviso de "sem dados": é esperado, porque a base não tem rascunhos pendentes (ele passa a ter dados depois de uma nova priorização que não vire *sprint*)

Para encerrar: volte ao Terminal e pressione **`Ctrl + C`**.

Se tudo acima funcionou, a instalação está concluída. Pode desligar o Mac normalmente.

---

## Parte C · No dia da apresentação

1. Ligue o carregador. O modelo consome bastante energia.
2. Feche programas pesados (Docker, IDEs, muitas abas).
3. No Terminal:
   ```bash
   cd ~/Documents/hapm-project
   bash scripts/start_mac.sh
   ```
4. Espere o navegador abrir e o selo do Ollama ficar verde. O script já carrega o modelo na memória, então a primeira resposta da IA não demora.
5. Deixe o Terminal aberto e minimizado durante a apresentação.

Se precisar zerar o que foi mexido durante um ensaio, encerre com `Ctrl + C`, rode `bash scripts/load_demo_mac.sh` e inicie de novo.

---

## Problemas comuns

| Mensagem ou sintoma | O que fazer |
| :--- | :--- |
| `Python 3 não encontrado` ou versão antiga | Instale o Python 3.12 (A1) e abra um Terminal novo |
| `xcode-select: note: no developer tools were found` | O macOS está oferecendo ferramentas que não são necessárias. Cancele e instale o Python pelo link de A1 |
| `Ollama não encontrado` | Abra o aplicativo Ollama e aceite instalar a linha de comando; depois abra um Terminal novo |
| `O Ollama não respondeu em 30 s` | Abra o Ollama em Aplicativos e confira o ícone na barra superior |
| `A porta 8000 (ou 5173) já está em uso` | Há outro HAPM aberto em outro Terminal, ou outro sistema usando a porta. Feche-o ou reinicie o Mac |
| `permission denied` | Use sempre `bash scripts/...` (com `bash` na frente) |
| O navegador abre, mas a tela fica em branco | Aguarde 5 segundos e recarregue com `Cmd + R` |
| Priorização muito lenta | Esperado em Mac Intel ou com 8 GB. Para a apresentação, use os dados já carregados (B1) |
| O macOS bloqueia o Ollama ("desenvolvedor não identificado") | **Ajustes do Sistema → Privacidade e Segurança** → **Abrir Mesmo Assim** |

---

## Desinstalar depois

1. Apague a pasta `~/Documents/hapm-project`.
2. Remova o modelo: `ollama rm llama3` (libera cerca de 4,7 GB).
3. Opcional: arraste o Ollama de **Aplicativos** para o Lixo. Python e Node.js podem ficar, não interferem em nada.
