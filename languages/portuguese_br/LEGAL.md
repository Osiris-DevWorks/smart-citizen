# Smart Citizen: Aspectos Legais e Conformidade

> Esta página é uma tradução fornecida apenas para fins informativos. **A versão em inglês prevalece**; em caso de divergência, o texto em inglês (e os arquivos `LICENSE` e `NOTICE` distribuídos ao lado do executável) tem precedência.

Esta página reúne em um só lugar todas as informações legais, de licenciamento e de tratamento de dados do Smart Citizen. Se algo aqui conflitar com os arquivos `LICENSE` ou `NOTICE` distribuídos ao lado do executável, esses arquivos são a fonte autoritativa.

## Reconhecimento Star Citizen / Cloud Imperium

O Smart Citizen é uma **ferramenta comunitária não oficial** para Star Citizen. Não é desenvolvido, endossado, patrocinado nem afiliado à Cloud Imperium Games (CIG) ou à Roberts Space Industries (RSI) de forma alguma. O Smart Citizen se enquadra nas diretrizes "Made by the Community" da CIG para conteúdos e ferramentas feitos por fãs.

**Star Citizen®**, **Roberts Space Industries®** e **Cloud Imperium®** são marcas registradas da Cloud Imperium Rights LLC e da Cloud Imperium Rights Ltd. Todos os dados do jogo Star Citizen, incluindo o conteúdo do `Data.p4k`, modelos de naves e componentes, nomes de itens, textos de missão e lore, são propriedade intelectual da Cloud Imperium Rights LLC.

Fora as imagens de naves, os logotipos de fabricantes e o símbolo do aUEC que o overlay mostra (veja *Software de Terceiros Embarcado*), o Smart Citizen não redistribui nenhum conteúdo da CIG ou da RSI. O app lê arquivos da **sua própria instalação licenciada do Star Citizen** na sua máquina local e grava strings personalizadas pelo usuário de volta nessa mesma instalação. Nenhum conteúdo da CIG sai do seu computador por meio do Smart Citizen.

## Licença do Smart Citizen

O Smart Citizen é software de código aberto licenciado sob a **Licença Apache, Versão 2.0**. Você pode obter uma cópia da Licença em [apache.org/licenses/LICENSE-2.0](https://www.apache.org/licenses/LICENSE-2.0). O texto completo da licença acompanha o executável no arquivo `LICENSE`, e o código-fonte está disponível no [repositório GitHub](https://github.com/Osiris-DevWorks/smart-citizen).

Salvo quando exigido pela lei aplicável ou acordado por escrito, o software distribuído sob a Licença é distribuído **"NO ESTADO EM QUE SE ENCONTRA", sem garantias ou condições de qualquer tipo**, expressas ou implícitas. Consulte a Licença para o texto específico que rege permissões e limitações.

## Software de Terceiros Embarcado

O Smart Citizen distribui no instalador os softwares de terceiros abaixo. O texto completo de atribuição de cada um está no arquivo `NOTICE` ao lado do executável.

- **unp4k / unforge**: embarcados em `assets/unp4k/` como `unp4k.exe` e `unforge.exe`. A Osiris DevWorks distribui o próprio fork ([odw-fast-unp4k](https://github.com/Osiris-DevWorks/odw-fast-unp4k)) do projeto original [dolkensp/unp4k](https://github.com/dolkensp/unp4k), com extração paralela e melhorias de desempenho. Usados para descompactar o `Data.p4k` e converter arquivos de entidades do DataForge em XML. Licenciados sob a **Licença MIT**.
- **PyQt6**: framework de interface gráfica, da Riverbank Computing. Usado sob a **GNU General Public License v3 (GPL-3.0)** para distribuição não comercial; licenciamento comercial também está disponível na Riverbank. O Smart Citizen é uma ferramenta comunitária gratuita e de código aberto e se qualifica nos termos da GPL-3.0.
- **lxml**: biblioteca de análise XML, de lxml.de. Usada sob a **Licença BSD-3-Clause**.
- **grpcio**: biblioteca gRPC, dos gRPC Authors. Usada sob a **Licença Apache 2.0**, só para o feed de telemetria do próprio jogo quando você o liga.
- **Fontes dos temas do overlay**: Audiowide, Cinzel, Exo 2, Jura, Krona One, Michroma, Orbitron, Oswald, Rajdhani, Russo One e Teko, incluídas em `assets/fonts/makers/` para os temas dos fabricantes de naves. Cada uma está sob a **SIL Open Font License 1.1**, com o texto da licença ao lado. Os nomes e logos dos fabricantes mostrados por esses temas são marcas de Star Citizen da Cloud Imperium Rights LLC, usadas aqui como conteúdo de fã.
- **segno**: biblioteca de códigos QR, de Lars Heuer. Usada sob a **Licença BSD 3-Clause**, só para desenhar o código QR da visão no tablet da aba Sobreposição.
- **PyAV** e **FFmpeg** (com x264) — bibliotecas de vídeo, do projeto PyAV e dos desenvolvedores do FFmpeg e do x264. O PyAV é usado sob a **licença BSD 3-Clause**, o FFmpeg e o x264 sob a **GNU General Public License v2 ou posterior**, só para gravar os clipes de tela do Citizen Guard.
- **Vistas de cima das naves**: as imagens de cada nave vista de cima que a aba Nave do overlay desenha dentro do indicador de escudos, incluídas em `assets/ship_tops/`. Renders das naves cortesia de [Starjump Fleetviewer](https://hangar.link/fleet/canvas), por meio do Battlestations da Osiris DevWorks. As naves são conteúdo de Star Citizen da Cloud Imperium Rights LLC, usado aqui como conteúdo de fãs.
- **Símbolo do aUEC**: o símbolo do próprio jogo para sua moeda, mostrado na aba Ganhos do overlay. É conteúdo de Star Citizen da Cloud Imperium Rights LLC, usado aqui como conteúdo de fãs.
- **Vozes do Safe Citizen**: os alertas falados incluídos em `assets/sounds/safe_citizen/`, criados de antemão com o modelo de texto para fala Kokoro, de hexgrad (vozes Feminina UK, Masculina UK e Feminina US), usado sob a **Licença Apache 2.0**, e o modelo de texto para fala Supertonic, da Supertone (voz Masculina US), usado sob a **Licença OpenRAIL-M**. O Smart Citizen toca as gravações e não embarca nenhum dos dois modelos.

A biblioteca padrão do Python e as demais dependências empacotadas pelo PyInstaller têm suas próprias licenças; veja a licença da Python Software Foundation em [docs.python.org/3/license.html](https://docs.python.org/3/license.html).

## Privacidade e Tratamento de Dados

O Smart Citizen é um **aplicativo de desktop local**. Ele não transmite suas edições, seu `user.ini`, seu `base.ini`, suas personalizações nem qualquer outro conteúdo do seu computador para nenhum servidor operado pela Osiris DevWorks ou por terceiros.

### O que fica no seu computador

Tudo. Suas edições de localização, backups, configurações do app e cache do DataForge residem exclusivamente no seu disco local:

- **Configurações**: Registro do Windows em `HKEY_CURRENT_USER\Software\Osiris DevWorks\Smart Citizen` na instalação padrão, ou `config.json` ao lado do executável na versão portátil.
- **Edições do usuário + backups**: `Documents\Smart Citizen\{canal}\` por padrão (configurável na aba Config; a versão portátil usa `<pasta-do-exe>\data\`).
- **Cache XML do DataForge**: `%LOCALAPPDATA%\Smart Citizen\{canal}\cache\dataforge\`.
- **Relatórios de travamento + exportações manuais de log**: `Documents\Smart Citizen\logs\` (ou equivalente portátil), gravados somente quando o app trava ou quando você clica em *Exportar* na aba Log.
- **Smart Sync** — só se você ativar. O Smart Citizen grava seus blueprints possuídos, edições de textos e configurações na pasta que você escolher na aba Config, e lê dela os arquivos dos seus outros PCs. Se essa pasta for uma pasta de nuvem (OneDrive, Dropbox, Google Drive), é esse serviço que copia os arquivos; o Smart Citizen em si não envia nada.

### O que passa pela rede

O Smart Citizen faz requisições de rede de saída em apenas oito circunstâncias:

- **Verificação de atualização**: uma pequena requisição não autenticada para `api.github.com/repos/Osiris-DevWorks/smart-citizen/releases/latest`, aproximadamente a cada 6 horas, para comparar a versão instalada com o release mais recente do GitHub. Retorna apenas metadados do release (nome da tag, URL); nenhum estado do Smart Citizen é enviado.
- **Download de idiomas**: quando você troca para um idioma diferente do inglês, o Smart Citizen baixa o `global.ini` traduzido pela comunidade para aquele idioma a partir da URL configurada (por padrão, o repositório GitHub [Dymerz/StarCitizen-Localization](https://github.com/Dymerz/StarCitizen-Localization)). O download fica em cache local; nada da sua máquina é enviado.
- **Fontes remotas configuradas pelo usuário**: se você configurou uma fonte de dados apontando para uma URL `http(s)://` na aba Config, o Smart Citizen consulta essa URL ao atualizar os arquivos de fontes. De fábrica, isso só se aplica à forma de URL GitHub-raw da fonte `global`; a configuração padrão desde a v1.0 lê o `base.ini` da sua extração local do Data.p4k.
- **Lista de lojas do Localizador de itens do SCO** — Enquanto o overlay roda com a seção Localizador de itens ligada, o Smart Citizen baixa a lista de lojas e preços da API do [UEX](https://uexcorp.space) (`api.uexcorp.uk`), no máximo a cada 12 horas. São duas requisições simples que enviam apenas o nome e a versão do app; nada da sua máquina é enviado. A lista fica em cache local. Desligue o Localizador de itens na aba Sobreposição para parar.
- **Preços da aba Mercadorias do SCO** — Enquanto o overlay roda com a seção Mercadorias ligada, o Smart Citizen baixa preços de mercadorias, terminais de comércio e tamanhos de porão das naves da API do [UEX](https://uexcorp.space) (`api.uexcorp.uk`), no máximo uma vez por hora ou quando você clica em Atualizar. Quando você informa onde está ou ordena por proximidade, ele também pede ao UEX a distância entre pares de terminais, uma pequena requisição por par, e a guarda por 30 dias. As requisições levam só o nome e a versão do app e os números dos terminais; seu saldo, nave e localização ficam no seu computador. Tudo é guardado em cache localmente. Desligue a seção Mercadorias na aba Sobreposição para parar.
- **Timer dos Hangares executivos do SCO** — Enquanto o overlay roda com a seção Info ligada, o Smart Citizen lê as configurações do timer dos hangares em [exec.xyxyll.com](https://exec.xyxyll.com) (o timer dos Hangares executivos de Xyxyll, licença MIT), no máximo uma vez a cada 6 horas. É uma requisição simples que leva só o nome e a versão do app; nada do seu computador é enviado. As configurações ficam em cache local, e o relógio mundial acima usa só o relógio do seu PC. Desligue a seção Info na aba Sobreposição para parar.
- **Vínculo da conta do Battlestations**: só se você clicar em **Vincular conta** na aba Sobreposição. Seu navegador abre o Battlestations (`battlestations.osiris-devworks.com`, da Osiris DevWorks), onde você entra com o Discord e clica em Permitir; o Smart Citizen nunca vê seu login do Discord. Depois ele guarda uma chave de vínculo, criptografada com sua conta do Windows e nunca incluída em um backup de configurações nem no Smart Sync. Enquanto vinculado, o Resolvedor pede a `api-battlestations.osiris-devworks.com` o equipamento que você salvou para a nave de mineração exibida, uma vez por nave em cada sessão; a requisição leva só a chave e o nome da nave. **Desvincular** na aba Sobreposição, ou Apps vinculados no site, remove a chave.
- **Equipamento da aba Nave**: só enquanto o overlay roda com a aba Nave e a telemetria do jogo ligadas. Na primeira vez que você pilota uma nave em cada sessão, o Smart Citizen pede a `api-battlestations.osiris-devworks.com` o equipamento dessa nave: o que você salvou, se a conta estiver vinculada, senão o de fábrica. A requisição leva só o nome da nave e, com a conta vinculada, a chave do vínculo. Desligue a aba Nave para parar.

### A sobreposição do Smart Citizen

A sobreposição fica desligada até você iniciá-la. Enquanto ela roda, tudo o que ela lê fica no seu computador:

- **Tela** — ela captura uma pequena área ao redor do mostrador do scanner de mineração para ler o número do sinal. **Detectar automaticamente**, na janela "Definir área", procura o número na tela inteira. As capturas são lidas na memória e não são salvas.
- **Game.log** — ela lê o log do Star Citizen para encontrar os blueprints que você recebe e, para a aba Ganhos, as missões que você aceita e conclui, o que você compra e vende, e as naves que você reivindica.
- **Windows** — ela pergunta ao Windows qual janela está em primeiro plano e se o ponteiro do mouse está visível, para que a gaveta deixe seus cliques passarem para o jogo enquanto você mira. Ela também pergunta em qual tela o jogo está. A aba Sobreposição também pergunta isso enquanto está aberta, assim como **Início automático** com o Star Citizen, para ver quando o jogo inicia e fecha.
- **Modo de janela** — a aba Sobreposição lê o modo de janela salvo no seu perfil do jogo, para avisar você se o jogo não está em Sem bordas (Borderless).
- **Atalho da gaveta** — só se você definir um. Enquanto o Star Citizen está em primeiro plano, ela pergunta ao Windows se a tecla do atalho está pressionada, e as teclas Ctrl, Alt, Shift e Win só quando ela está. Ela não pergunta sobre nenhuma outra tecla e nunca recebe o que você digita.

Ela nunca lê a memória do jogo e nunca se conecta nem se injeta no jogo. Ela não envia nada ao jogo, a menos que você ligue **Ativar controles do jogo** (veja abaixo).

**Ativar telemetria do jogo**, na aba Sobreposição, fica desligado até você ligá-lo. Enquanto está ligado, o Smart Citizen adiciona três linhas ao `user.cfg` do Star Citizen em cada canal instalado (desligar as remove) e, enquanto a sobreposição roda, lê o fluxo de telemetria que o próprio jogo oferece neste PC (127.0.0.1, porta 2942) para preencher as abas Nave, Jogador, Info e Ganhos da gaveta e as abas da visão no tablet. Sozinha, essa opção só lê esse fluxo e nunca envia comandos ao jogo. Nada do que é lido sai do seu computador, a não ser o que a **Visão no tablet** mostra na sua própria rede. No Star Citizen 5.0, ele também lê a senha do feed no seu perfil de jogo a cada conexão e a envia só ao jogo neste PC. Uma senha colada na aba Sobreposição fica nas configurações do Smart Citizen neste PC e nunca é exportada nem sincronizada.

**Ganhos**, na aba Sobreposição, fica desligado até você ligá-lo. Durante uma sessão, ele anota cada vez que seus aUEC sobem ou descem, o que você compra, vende e reivindica e, com **Registrar missões concluídas** ativado, as missões que você conclui. Só a última sessão é guardada, nas configurações do Smart Citizen neste PC. Ela nunca é exportada nem sincronizada, e iniciar uma nova sessão a substitui.

**Notas**, na aba Sobreposição, fica desligado até você ligá-lo. O que você escreve ali, e quando iniciou um cronômetro, é guardado nas configurações do Smart Citizen neste PC e vai em um backup de configurações. Nunca é sincronizado. Enquanto a visão no tablet está ligada, qualquer dispositivo da sua rede doméstica que abra a página dela pode ler e alterar suas notas.

**Safe Citizen** só pede algo ao jogo quando você toca um botão em um tablet: Sair do quantum pede ao fluxo de telemetria do jogo a ação do próprio jogo `v_toggle_qdrive_engagement` e Desligar energia pede `v_power_set_off`, uma vez por toque. Nada é enviado por causa do que a telemetria ou a tela mostram, e ele não envia teclas nem qualquer outra entrada. Enquanto o Safe Citizen está ligado, ele lê o fluxo de telemetria (quando Ativar telemetria do jogo está ligado) mesmo com a sobreposição parada. Para mostrar suas próprias teclas, ele lê os atalhos salvos no seu perfil do jogo (`actionmaps.xml`). Para perceber uma interdição, ele captura cerca de uma vez por segundo, enquanto você voa, a caixa que você posicionou na tela e a lê com o leitor de texto do próprio Windows, no seu PC. As imagens não são guardadas nem enviadas.

O **Citizen Guard** fica desligado até você ligá-lo. Enquanto está ligado, ele pergunta ao Windows a cada poucos segundos quais programas estão conectados à porta de telemetria do jogo (127.0.0.1:2942), com o arquivo e o assinante de cada um, e lê o `user.cfg` e o seu perfil do jogo para as configurações de telemetria. Com a verificação de teclas, pergunta ao Windows se as teclas e botões de joystick configurados para desligar, ejetar e autodestruir estão apertados, e nenhuma outra tecla. Com Salvar clipe, guarda na memória os últimos segundos da tela do jogo. Incidentes, clipes e os programas em que você confia ficam neste PC, em `Documents\Smart Citizen\incidents` e nas configurações do Smart Citizen; nada é enviado a lugar nenhum, e você escolhe o que anexar a um ticket do suporte da CIG. Ele só muda o `user.cfg` quando você aperta Corrigir ou Desligar, e só fecha um programa quando você aperta Fechar programa.

**Ativar controles do jogo**, na aba Sobreposição, fica desligado até você ligá-lo, e também precisa de **Game Telemetry Actions** ligado nas opções do próprio jogo. Enquanto está ligado, você pode usar os controles da nave, de mineração, de salvamento e em primeira pessoa pela sobreposição, como trem de pouso, portas, energia, assistências de voo, ajustes de disparo, pedidos de pouso, acoplagem e início de um salto quântico. O Smart Citizen só envia um controle quando você o usa, nunca sozinho, e só pelo fluxo que o jogo oferece neste PC. Ele não envia teclas nem entradas do mouse, e não pode disparar armas, ejetar nem acionar a autodestruição.

**Visão no tablet**, na aba Sobreposição, fica desligada até você ligá-la. Enquanto ligada e com a sobreposição rodando, o Smart Citizen serve as abas da gaveta como uma página web a partir deste PC (porta 8765, ou a próxima livre) só para tablets, celulares e outros PCs da sua rede local. Qualquer pessoa nessa rede pode abrir a página, ver o que a gaveta mostra (sua carteira e localização também, quando a telemetria do jogo está ligada) e usá-la como na gaveta. Nada vai para a Internet. A página não pode usar os controles do jogo, a menos que você também ligue **Ativar controles do jogo na visão no tablet**, que fica desligado até você ligá-lo. Enquanto está ligado, qualquer pessoa nessa rede pode usá-los.

### O que o Smart Citizen **não** faz

- Nenhuma telemetria, análise ou relatório de uso de qualquer tipo.
- Nenhuma informação pessoalmente identificável coletada, armazenada ou transmitida.
- Nenhum envio de dados em segundo plano.
- Nenhum relatório automático de travamento para servidor remoto: os relatórios de travamento são gravados **somente localmente** em `Documents\Smart Citizen\logs\`. Se quiser compartilhar um em um relatório de bug, é você quem copia e cola o arquivo.
- Nenhuma conta, nenhum login, nenhuma identidade remota.

Se você descobrir um comportamento que contrarie o que está acima, registre um bug em [github.com/Osiris-DevWorks/smart-citizen/issues](https://github.com/Osiris-DevWorks/smart-citizen/issues).

## Declaração de Uso de IA

Partes do código-fonte do Smart Citizen foram escritas com a ajuda do **Claude**, o assistente de programação com IA da Anthropic. O código gerado é **revisado e aprovado por um mantenedor humano antes do merge**: a IA não commita diretamente e é tratada como qualquer outra contribuição de código, lida, testada e aceita apenas pelos próprios méritos.

Especificamente:

- A assistência de IA acelera o desenvolvimento de geradores, classificadores, refatorações e testes; commits feitos com ajuda de IA carregam um trailer `Co-Authored-By: Claude` na mensagem, para que o histórico seja auditável.
- Toda a lógica de leitura dos dados do jogo, a classificação de missões e as regras de tratamento de strings são projetadas pelos mantenedores humanos e validadas com amostras reais do cache do DataForge.
- Algumas traduções da interface e da documentação do Smart Citizen são geradas por IA como provisórias, até que traduções humanas cheguem. Elas são registradas, por idioma e por string, em `languages/TRANSLATIONS.md`, e substituídas conforme as traduções humanas chegam. Traduções humanas existentes nunca são modificadas pela IA.
- **O aplicativo em si não contém nenhum recurso de IA ou aprendizado de máquina.** O Smart Citizen não embarca nenhum modelo, não chama nenhum serviço de IA em tempo de execução e não transmite suas edições nem os dados do jogo Star Citizen a nenhum provedor de IA.
- As falas do Safe Citizen foram criadas com modelos de texto para fala antes do lançamento (veja os créditos acima). O aplicativo toca essas gravações; ele não executa nenhum modelo.

## Relatar Questões Legais

Se você acredita que o Smart Citizen infringe direitos autorais, marcas ou outro direito que você detém, ou se tem uma pergunta sobre como o app trata seus dados, abra uma issue ou contate os mantenedores pelo [Discord da Osiris DevWorks](https://discord.gg/BNzRegKZ7k).
