# DictFlow

Ditado por voz no Windows e no macOS (Deepgram) + um "radar" que descobre **quais atividades você mais repete**, para você saber o que automatizar primeiro.

```
Ctrl+Win no Windows / Ctrl+Option no Mac (segura ou 2x)  →  Deepgram  →  texto digitado ao vivo onde o cursor está
                                  └──→  cada fala é registrada (radar log)
                                                └──→ à noite o radar classifica em ATIVIDADES
                                                     e gera ranking diário/semanal
```

## Como atualizar

**Automático (padrão).** O DictFlow confere o GitHub 30s depois de abrir e a cada 6h. Se houver versão nova, baixa, valida o código, faz backup em `.update-backup/` e reinicia sozinho, só quando você não está ditando. Funciona com `git clone` e com ZIP (não precisa de git). Seus `.env`, `config.json` e `dictionary.json` nunca são sobrescritos.

**Manual.** Menu da bandeja, **⬆️ Atualizar DictFlow**. O aviso aparece na tela e o app reinicia.

Para só ser avisado (sem atualizar sozinho), ponha `"auto_update": false` no `config.json`. Plano B: `dictation\update.bat` (Windows) ou `dictation/update.sh` (Mac).

Para voltar uma versão, copie o conteúdo de `.update-backup/` por cima dos arquivos.

## Componentes

| Pasta | O que faz |
|---|---|
| `dictation/` | App de bandeja (Windows e macOS): atalho global, gravação, transcrição em tempo real (WebSocket Deepgram `nova-3`, `pt-BR`), digitação ao vivo, HUD e histórico. |
| `dictation/platform_support/` | Código específico de cada sistema: atalho global, digitação ao vivo, app em foco e colar (Win32 no Windows; pynput e Quartz no Mac). |
| `radar/radar.py` | CLI só com biblioteca padrão: registra falas, classifica por dia com o Claude Code CLI, guarda em SQLite, ranqueia e exporta `activities.json`. |
| `deploy/` | Exemplos: tarefa agendada do Windows e `systemd` (service + timer) para rodar o radar numa VPS. |

## Requisitos

- Windows 10/11 ou macOS 12+, com Python 3.10+ (no Mac, instale também o Tk: `brew install python-tk` se usar o Python do Homebrew)
- Conta [Deepgram](https://deepgram.com) (chave de API)
- Para a classificação: [Claude Code CLI](https://claude.com/claude-code) (`claude`) instalado e autenticado

## Instalação do ditado (Windows)

```powershell
cd dictation
pip install -r requirements.txt
copy .env.example .env          # edite e cole sua DEEPGRAM_API_KEY
copy config.example.json config.json   # opcional: ajuste atalho/modelo
python dictation.py
```

A chave é lida de `DEEPGRAM_API_KEY` (variável de ambiente), do `.env` ao lado do `dictation.py`, ou do arquivo apontado em `env_file_path` no `config.json`. **Nunca versione o `.env`.**

Iniciar sem janela: `start_silent.vbs`. Iniciar com o Windows: `install_startup.ps1` (remover: `remove_startup.ps1`). Encerrar: `stop.bat`.

## Instalação do ditado (macOS)

```bash
cd dictation
python3 -m pip install -r requirements.txt
cp .env.example .env            # edite e cole sua DEEPGRAM_API_KEY
./start.sh
```

No primeiro uso, libere em **Ajustes do Sistema → Privacidade e Segurança** o app que roda o Python (Terminal, iTerm ou o próprio `python3`):

- **Microfone** (gravação),
- **Acessibilidade** (digitar ao vivo e colar),
- **Monitoramento de Entrada** (atalho global).

Opcionais: `./install_launchagent.sh` inicia o ditado ao fazer login (`./uninstall_launchagent.sh` remove) e `./stop.sh` encerra. No Mac o atalho é **Ctrl+Option** (segurar ou toque rápido), com `F8` como tecla secundária (nos Macs com teclas de mídia, use `Fn+F8` ou troque `secondary_hotkey` no `config.json`). O título da janela no radar só aparece se você liberar também a **Gravação de Tela**.

> O suporte ao macOS foi escrito sem teste em um Mac real. Se algo falhar, abra uma issue com o trecho do `dictation.log`.

### Uso

- **Segurar** `Ctrl+Win` (Mac: `Ctrl+Option`) enquanto fala; soltar encerra.
- **Toque rápido** em `Ctrl+Win` (ou `F8`) liga a gravação com mãos livres; outro toque encerra.
- O texto aparece digitado ao vivo (`live_typing`), fica no clipboard e no histórico (`history.txt`, clique direito no ícone da bandeja).

Principais opções do `config.json`: `hotkey`, `secondary_hotkey`, `model`, `language`, `live_typing`, `endpointing_ms`, `auto_paste`.

## Dicionário e autocorreção (DictFlow)

Inspirado no dicionário do Wispr Flow. Arquivo `dictation/dictionary.json` (copie de `dictionary.example.json`):

- `terms`: vão ao Deepgram como `keyterm` (nova-3), o que evita o erro antes de ele acontecer.
- `corrections`: trocas `variação → palavra certa`, palavra inteira, sem diferenciar maiúsculas/acentos; frase mais longa vence.
- Fuzzy fonético: palavras parecidas com um termo (ex.: "Geve" → "Jev") são trocadas sozinhas. Desligue com `"dictionary_fuzzy": false` no `config.json`. Palavras de exceção e variações desativadas nunca são mexidas pelo fuzzy.
- Aprender falando: diga **"aprende Geve para Jev"** ou **"adiciona Kanban ao dicionário"**. O comando não é digitado; vira regra na hora.

### Auto spelling (tela de trocas)

Menu da bandeja → **🔤 Auto spelling (trocas de palavras)**. Tabela com Palavra correta, Variações, "Não trocar quando" e Ativo; botões Adicionar, Editar, Excluir e Salvar (já vale no app, sem reiniciar). A caixa **Testar** mostra antes → depois ao vivo, sem gravar. Variação que é palavra comum ("new", "triste") gera aviso: preencha as exceções. O item **📖 Abrir dictionary.json** abre o arquivo cru.

Formato novo (o antigo `{"errado": "Certo"}` continua valendo e fica como está até você editar a entrada):

```json
"Neo": {
  "variants": ["New", "Néo"],
  "except_before": ["a", "brand"],
  "except_after": ["york", "balance"],
  "enabled": true
}
```

- `except_before` / `except_after`: a palavra imediatamente antes/depois da variação que impede a troca ("New York" e "a new feature" ficam como estão). Vírgula não separa; ponto final, `?`, `!`, `;` e `:` separam.
- Na dúvida entre verbo e adjetivo, não troca: com "Triste" → "Trinity", "estou muito triste" e "manda pra Triste" ficam intactos; "fala com a Triste" vira "Trinity".
- Para cadastrar Neo e Trinity no seu dicionário: `cd dictation && python migrate_seed.py` (idempotente, só acrescenta, cria `dictionary.json.bak`). Prefira rodar com o app fechado; se estiver aberto, o dicionário percebe a mudança no arquivo e a incorpora na próxima fala ou edição (nada que você aprendeu por voz se perde).
- Limitações conhecidas: exceções comparam só a palavra vizinha imediata; entradas com exceções não entram na correção aproximada; aprender por voz numa entrada desativada é recusado (reative na tela).

### Corrigir última fala (Ctrl+Shift+F9)

Atalho **Ctrl+Shift+F9** (config `correct_hotkey`, formato `[ctrl+][shift+][alt+]tecla`, ex.: `ctrl+shift+f9`, `ctrl+alt+k`; `"off"` desliga; Win e F8 são recusados; no macOS só pelo menu **✏️ Corrigir última fala**) abre o último texto ditado para edição. **Enter** confirma, **Esc** cancela. O DictFlow compara palavra a palavra e, para cada troca de até 3 palavras (ignorando maiúscula, acento, pontuação e plural simples), pergunta: **Salvar** (vira variação da palavra corrigida; se for palavra comum, abre a edição de exceções), **Não** ou **Nunca sugerir** (grava em `ignored_suggestions`). Nada é salvo sem clique.

### Tela Auto spelling e avisos

Menu da bandeja → **Auto spelling** (janela **Dicionário**). Paleta creme, branco e preto. Topo: **Importar** (arquivo de texto, uma linha `errado -> certo`; palavra comum fica de fora) e **Adicionar**. Abas **Todas / Aprendidas / Manuais**, busca e ordem (A–Z ou recentes). Cartão "Corrija uma vez e o DictFlow aprende" (fecha no ✕). Lista de uma linha por palavra; as aprendidas sozinhas levam ✦. Clique numa linha para **Editar / Excluir** (duplo clique também edita). Tudo grava na hora. Também na tela: interruptor **Aprender sozinho** (grava `auto_learn`), atalho de correção com **Mudar** e **Padrão**, e **Testar** com Antes/Depois. Só as chaves alteradas são gravadas no `config.json`.

Origem no `dictionary.json`: campo opcional `"origin": "auto"` na entrada. Sem o campo (arquivos antigos) = manual. Acrescentar variação a uma entrada manual não a muda.

Quando aprende, o DictFlow mostra um aviso no canto inferior direito, sem tirar o foco do que você digita: **Desfazer** ou **Nunca** (8 s). Palavra comum pede **Sim/Não** (12 s; sem resposta, não aprende). O item **Desfazer último aprendizado** da bandeja continua como reserva.

### Aprendizado automático

Depois de colar um ditado, o DictFlow observa o campo em foco (Windows UI Automation) por alguns segundos. Se você corrigir uma palavra à mão, ele aprende a troca sozinho e mostra um aviso; o item **Desfazer último aprendizado** no menu da bandeja reverte. Palavras comuns continuam pedindo confirmação. Enter encerra a observação.

- **Privacidade:** o texto do campo fica só em variáveis locais; nunca é gravado, logado ou enviado. O log diz apenas `aprendido X → Y`. Campos de senha são ignorados.
- **Config:** `auto_learn` (true/false) e `autolearn_exclude_apps` (apps ignorados).
- **Onde não funciona:** apps Tk e de widgets desenhados à mão (inclui as telas do próprio DictFlow), campos de senha, apps que não expõem texto via UIA, terminais, janelas UWP com pid diferente, macOS. Nesses casos use o atalho de correção.

### Formatação automática (pontuação e listas)

Com `GEMINI_API_KEY` no `.env`, o texto final passa por um modelo Gemini antes de ser colado: vírgulas, ponto, interrogação, reticências, parágrafos e listas ("primeiro..., segundo..." vira `- item`). Detalhes:

- **Sem a chave**, nada muda: o ditado usa o texto cru do Deepgram e digita ao vivo.
- Com a formatação ligada, o texto é colado inteiro ao soltar o atalho (lista precisa da fala completa).
- Falhou, passou de 5s ou o modelo alterou demais o texto? Usa o texto cru.
- A pontuação vem do contexto do texto, não do tom de voz. Opções no `config.json`: `polish`, `polish_model`, `polish_timeout_sec`, `polish_min_words`.
- O texto das falas vai para a API do Google. Desligue com `"polish": false`.

Testes: `cd dictation && python test_dictionary.py && python test_updater.py && python test_spelling.py && python test_autolearn.py`. Por padrão rodam sem abrir janela; os trechos com Tk/worker real só rodam com `DICTFLOW_TEST_GUI=1`.

## Radar

O ditado chama `radar.log_event()` a cada fala. Os eventos ficam em `~/.voice-radar/events/<host>/<data>.jsonl` (campos: horário, app em foco, título da janela, texto). **Tudo fica na sua máquina**; só vai para fora se você configurar o sync ou usar a classificação (o texto das falas é enviado ao modelo do Claude Code).

```powershell
python radar\radar.py report                    # ranking no terminal
python radar\radar.py extract --date 2026-01-31 # classifica um dia
python radar\radar.py nightly                   # sync + extract + export
python radar\radar.py export                    # gera ~/.voice-radar/export/activities.json
python radar\radar.py mark "Publicar carrossel" automated   # pending|automating|automated|ignore
```

Variáveis de ambiente: `VOICE_RADAR_HOME` (pasta de dados), `VOICE_RADAR_MODEL` (padrão `haiku`), `VOICE_RADAR_HOST`.

### Rodar toda noite

- Windows: `deploy\windows-nightly.ps1` cria a tarefa agendada às 23:50.
- macOS: `deploy/macos-nightly.sh` cria um LaunchAgent às 23:50.
- Servidor Linux (opcional): copie o repositório para `/opt/voice-radar`, instale `deploy/voice-radar.service` e `.timer` em `/etc/systemd/system/` e rode `systemctl enable --now voice-radar.timer`.
- Sync Windows → servidor: defina `VOICE_RADAR_VPS` com um alias SSH (e `VOICE_RADAR_VPS_HOME`, padrão `.voice-radar`). Sem isso, o sync fica desligado.

### Exportação

`activities.json` traz o ranking de atividades por repetição (total do dia, da semana, status). Dá para ler com qualquer dashboard.

## Privacidade

O radar registra o que você dita, o app em foco e o título da janela ativa. Revise `~/.voice-radar` antes de compartilhar qualquer dado, e não cole segredos falando em voz alta (a classificação ignora credenciais citadas, mas o texto bruto fica no log local).

## Licença

MIT

## Notificações no WhatsApp (opcional)

`.github/workflows/notify-whatsapp.yml` avisa um grupo de WhatsApp via [Evolution API](https://github.com/EvolutionAPI/evolution-api) a cada push na `main` e a cada release. Para usar no seu fork, crie os secrets `EVOLUTION_URL`, `EVOLUTION_API_KEY`, `EVOLUTION_INSTANCE` e `WHATSAPP_GROUP_JID`. Sem eles, o envio é pulado.
