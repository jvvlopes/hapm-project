# Executando o HAPM no Windows

Guia para instalar e rodar o HAPM em um computador com Windows 10 ou 11 que nunca rodou o projeto. A instalação é feita **uma vez**, com internet; depois o HAPM funciona sem conexão. Tudo é feito com **clique duplo**, sem digitar comandos.

| Etapa | Quando | Tempo | Precisa de internet |
| :--- | :--- | :--- | :--- |
| [Parte A · Instalação](#parte-a--instalação) | Com antecedência | 30 a 40 min (a maior parte é download) | Sim, cerca de 6 GB |
| [Parte B · Teste](#parte-b--teste) | Logo depois da instalação | 5 min | Não |
| [Parte C · No dia](#parte-c--no-dia-da-apresentação) | 15 min antes da apresentação | 2 min | Não |

> Use o **Windows**. Se o computador também tiver Ubuntu, não é preciso usá-lo.

---

## Antes de começar

Em **Configurações → Sistema → Sobre**, confira:

| Item | Ideal | Funciona, com ressalvas |
| :--- | :--- | :--- |
| **Memória (RAM instalada)** | 16 GB | 8 GB: feche navegador pesado, Docker e IDEs antes de usar |
| **Espaço livre no disco C:** | 10 GB | 8 GB |

O HAPM roda o modelo de IA na **CPU**, de propósito: é a configuração usada no TCC, e placas de vídeo NVIDIA com pouca memória falham sem avisar. Por isso a placa de vídeo do computador não importa.

---

## Parte A · Instalação

### A1. Instalar os três programas

Se algum já estiver instalado, pule.

1. **Python 3.12**: [python.org/downloads/windows](https://www.python.org/downloads/windows/) → *Windows installer (64-bit)*.
   Na **primeira tela** do instalador, marque **Add python.exe to PATH** e só depois clique em **Install Now**.
2. **Node.js LTS**: [nodejs.org](https://nodejs.org) → botão **LTS** → avance até o fim, mantendo as opções padrão.
3. **Ollama**: [ollama.com/download/windows](https://ollama.com/download/windows) → instale. Um ícone de lhama aparece ao lado do relógio.

Para adiantar o download mais pesado, abra o **Prompt de Comando** (tecla Windows, digite `cmd`, Enter) e rode:

```
ollama pull llama3
```

### A2. Baixar o projeto

1. Acesse **https://github.com/jvvlopes/hapm-project**.
2. Clique no botão verde **Code** → **Download ZIP**.
3. Antes de extrair, clique com o botão direito no ZIP → **Propriedades** → marque **Desbloquear** (se a opção aparecer) → **OK**. Isso evita avisos de segurança nos scripts.
4. Clique com o botão direito no ZIP → **Extrair tudo** → extraia em **`C:\HAPM`**.
   Evite a pasta Documentos se ela estiver no OneDrive: a sincronização atrapalha a instalação.
5. Abra a pasta extraída até ver as pastas `backend`, `frontend` e `scripts`. É a pasta do projeto.

### A3. Instalar as dependências

Na pasta do projeto, abra **`scripts`** e dê **clique duplo** em **`1_INSTALAR.bat`**.

Uma janela preta confere o computador, instala as dependências e baixa o modelo, se ainda não estiver baixado. Ao final aparece:

```
Pronto. Agora rode 2_CARREGAR_DEMO.bat e depois 3_INICIAR_HAPM.bat
```

Se aparecer **"O Windows protegeu o computador"**, clique em **Mais informações** → **Executar assim mesmo**.
Se aparecer uma linha **ERRO**, ela já diz o que fazer. As causas comuns estão em [Problemas comuns](#problemas-comuns).

---

## Parte B · Teste

### B1. Carregar os dados da apresentação

Clique duplo em **`2_CARREGAR_DEMO.bat`**. Isso carrega a base com os três cenários do PAR já processados, as *sprints* encerradas e o *dashboard* populado.

### B2. Abrir o HAPM

Clique duplo em **`3_INICIAR_HAPM.bat`**.

Em cerca de 20 segundos o navegador abre em **http://localhost:5173**. Se o Windows perguntar sobre o **Firewall**, clique em **Cancelar**: o HAPM não precisa de rede.

Confira:

- [ ] O selo do Ollama, no topo da tela, está **verde**
- [ ] A aba **Planning** lista seis priorizações salvas (duas por cenário), todas já promovidas a *sprint*
- [ ] Ao abrir `hapm_cenario1_sprint4`, o ranking aparece, com a integração com o Censo Escolar em 2º lugar
- [ ] O **Dashboard** mostra os gráficos de *velocity*, acurácia equipe × IA e o card *Evolução do Aprendizado*. O bloco de **projeção do backlog** mostra um aviso de "sem dados": é esperado, porque a base não tem rascunhos pendentes

Para encerrar: volte à janela preta e pressione **Enter**.

Se tudo acima funcionou, a instalação está concluída.

---

## Parte C · No dia da apresentação

1. Ligue o carregador. O modelo consome bastante energia.
2. Feche programas pesados.
3. Clique duplo em **`scripts\3_INICIAR_HAPM.bat`** e espere o navegador abrir com o selo do Ollama verde.
4. Deixe a janela preta aberta e minimizada durante a apresentação.

Se precisar desfazer o que foi mexido em um ensaio: encerre (Enter na janela preta), rode **`2_CARREGAR_DEMO.bat`** e inicie de novo.

---

## Problemas comuns

| Mensagem ou sintoma | O que fazer |
| :--- | :--- |
| `Python 3.11 ou superior nao encontrado` | Reinstale o Python marcando **Add python.exe to PATH** (A1) e rode `1_INSTALAR.bat` de novo |
| Abre a Microsoft Store ao procurar o Python | Mesmo caso acima: falta marcar **Add python.exe to PATH** |
| `Node.js nao encontrado` ou versão antiga | Instale o Node.js LTS (A1) |
| `Ollama nao encontrado` | Instale o Ollama (A1) e reinicie o computador |
| `A porta 8000 (ou 5173) esta em uso por outro programa` | Feche o programa indicado na mensagem ou reinicie o computador |
| O antivírus bloqueia o script | Autorize a pasta `C:\HAPM` no antivírus e rode o `.bat` de novo |
| O navegador abre, mas a tela fica em branco | Aguarde 5 segundos e recarregue com **F5** |
| Selo do Ollama vermelho | Feche o HAPM (Enter) e rode `3_INICIAR_HAPM.bat` de novo |
| A janela preta foi fechada no X | Rode `3_INICIAR_HAPM.bat` de novo: ele encerra o que tinha ficado aberto e sobe tudo outra vez |
| Priorização ao vivo muito lenta | Esperado na CPU (alguns minutos). Para a apresentação, use os dados já carregados (B1) |

Os registros de execução ficam na pasta `logs` do projeto.

---

## Desinstalar depois

1. Apague a pasta `C:\HAPM`.
2. No Prompt de Comando: `ollama rm llama3` (libera cerca de 4,7 GB).
3. Opcional: desinstale Ollama, Node.js e Python em **Configurações → Aplicativos**.
