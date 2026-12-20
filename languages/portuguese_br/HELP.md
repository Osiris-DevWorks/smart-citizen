# Smart Citizen: Guia de Início Rápido

> Esta página é uma tradução fornecida para sua conveniência. Em caso de divergência, a versão em inglês prevalece. Status das traduções: `languages/TRANSLATIONS.md`.

## Primeira Configuração

Ao iniciar, o Smart Citizen recarrega as personalizações da sessão anterior e procura sua instalação do Star Citizen: o instalador preenche esse caminho automaticamente, mas você pode alterá-lo na aba **Config**. Toda a localização original e os dados do DataForge vêm **diretamente do seu `Data.p4k` instalado** (sem downloads, sem espelhos da comunidade), então extrair uma vez é um primeiro passo obrigatório após a instalação ou após qualquer patch do jogo.

## Modo Simples e Modo Avançado

O Smart Citizen abre em um de dois modos, e você pode alternar a qualquer momento.

- O **Modo Simples** é uma tela de três botões: um deles, **Aplicar Aprimoramentos**, executa toda a cadeia com suas configurações atuais (extração, geração e aplicação, com backup prévio do arquivo do jogo); **Iniciar sobreposição** inicia ou para a sobreposição do Smart Citizen, igual ao botão **Sobreposição** da barra de ferramentas no Modo Avançado; o último muda para o **Modo Avançado**. É o caminho rápido quando você só quer os aprimoramentos aplicados, sem editar strings à mão.
- O **Modo Avançado** é o app completo: a tabela de strings, os filtros, a aba Aprimoramentos, a aba Config e todo o resto deste guia.

Escolha seu modo padrão na instalação, ou alterne entre eles dentro do app. O Modo Simples usa as últimas configurações salvas no Avançado.

## 1. Extrair a Localização Base do Data.p4k

Abra a aba **Config** e clique em **Extrair do Data.p4k**. Isso descompacta o `global.ini` original e os XMLs de entidades do DataForge usados pelo gerador de aprimoramentos: naves, componentes, armas, missões, blueprints etc.

Quando a extração termina, o `base.ini` extraído é carregado na tabela automaticamente, mesclado com os arquivos de aprimoramento e com as suas alterações salvas no `user.ini`.

Para continuar trabalhando enquanto ela roda, pressione **Esc** ou feche a janela de progresso e escolha **Executar em segundo plano**: o progresso passa para a barra de status, e as configurações das quais a tarefa depende (pastas do jogo, de dados e de cache, canal, idioma, escolhas de aprimoramentos) ficam bloqueadas até ela terminar. **Parar** encerra a execução; você pode iniciá-la de novo depois. A geração de aprimoramentos oferece a mesma escolha.

## 2. Editar Strings de Localização

Abra a aba **Editor de Strings**. Cada linha é uma nave, um item ou uma missão, com seu nome e sua descrição.

- Clique em uma linha e edite o texto dela no editor ao lado da lista, em **Valor Personalizado**. Com **Nome**, **Nome Curto** e **Descrição** você escolhe qual dos textos da linha editar.
- **Desfazer** volta atrás no que você digitou. **Restaurar original** remove sua edição, e o texto volta a ser como era antes dela.
- **Desacoplar** dá ao editor uma janela própria. Feche essa janela e o editor volta para o lado da lista.
- **Tabela Completa** mostra cada texto em uma linha própria, com as colunas abaixo. Dê um duplo clique em qualquer célula de **Valor Personalizado** para editar o texto ali.
- **Valor Padrão**: texto original do `base.ini` extraído do `Data.p4k`.
- **Valor Atual**: o valor efetivo antes da sua alteração (base + camadas INI importadas).
- **Valor Personalizado**: a sua edição pessoal. Salva automaticamente a cada mudança e mantida em `<pasta de dados>\<canal>\user.ini` (a pasta de dados padrão é `Documents\Smart Citizen`, e cada canal do Star Citizen, LIVE, PTU, EPTU, HOTFIX, TECH-PREVIEW, tem suas próprias alterações isoladas).
- A coluna **Status** indica a origem do valor atual de cada linha:
  - **Modificado**: você editou explicitamente o Valor Personalizado.
  - **Aprimorado**: gerado automaticamente pelo processo de aprimoramentos (sobreposições de estatísticas, tags de blueprint etc.).
  - **Inalterado**: texto original do `base.ini`.
  - **Novo**: a chave só existe nas suas alterações ou nos aprimoramentos, não no `base.ini` original.
- **Redimensione qualquer coluna** arrastando o separador entre dois cabeçalhos, ou dê um duplo clique em um separador para ajustar a coluna à largura do seu conteúdo mais longo. Suas larguras são lembradas entre as execuções. Enquanto você não redimensionar nada, o Smart Citizen ajusta as colunas à sua janela automaticamente, de modo que uma instalação nova sempre abre de forma adequada na própria tela. Para recuperar esse layout automático, use **Redefinir proporções da janela** (veja abaixo). Arraste a linha entre a lista e o editor para dar mais espaço a qualquer um dos dois.

## 3. Painel de Pré-visualização

O **painel de pré-visualização** abaixo do editor, na aba **Editor de Strings**, mostra o texto renderizado da linha selecionada e acompanha o que você digita. Os tokens de localização do jogo são convertidos em HTML estilizado para você ver mais ou menos como a string aparecerá no jogo:

- `\n` → quebra de linha
- `<EM3>...</EM3>` → cabeçalho de seção sublinhado
- `<EM4>...</EM4>` → ênfase em azul e negrito (normalmente valores de estatísticas)
- `~mission(Name)` → marcador `[Name]` acinzentado (o jogo substitui pelo valor real em tempo de execução)

Ele é útil para conferir a formatação de uma descrição de missão longa ou de uma entrada de diário antes de aplicar. O nome de uma nave mostra o lugar dela na lista de naves no jogo, entre as naves às quais você deu uma estrela ou um número.

## 4. Categorias

Use o filtro de **Categoria** para focar em um domínio:

- **Naves**: nomes e descrições de naves (`vehicle_Name*`, `vehicle_Desc*`, além das variantes Wikelo/Collector).
- **Itens de nave**: escudos, usinas de energia, refrigeradores, motores quânticos, motores de salto, armas de nave, mísseis, bombas, torretas.
- **Missões**: briefings de missão, textos de contratos, descrições de recompensas.
- **Equipamento**: armas de FPS, armaduras, capacetes, trajes, miras.
- **Mercadorias**: mercadorias e materiais de fabricação.
- **Diário**: entradas de diário do jogo, estilo Galactapedia.
- **Outros**: todo o resto.

## 5. Busca e Filtros

- Use a **caixa de busca** para encontrar strings por chave ou conteúdo. **Buscar em** escolhe onde ela procura.
- Combine com os filtros de **Categoria** e **Status** (Modificado / Aprimorado / Inalterado / Novo). O número em cada um indica quantas linhas ele contém.
- Deixe marcado apenas **Modificado** para focar apenas nas suas edições.
- Na **Tabela Completa**, as **caixas de filtro por coluna** sob cada cabeçalho refinam ainda mais.
- Clique em qualquer cabeçalho de coluna para ordenar. Clique no cabeçalho **★** para trazer os favoritos para o topo. **Ordenar**, acima da lista, oferece **Relevância**, **De A a Z** e **Chave**.

## 6. Naves Favoritas

- Clique na coluna **★** de qualquer linha de nave para marcá-la como favorita. Na **Tabela Completa**, apenas a linha de nome de uma nave pode ser favoritada; a linha de descrição da mesma nave não tem comportamento equivalente no jogo, então as colunas de estrela e de ordenação ficam em branco nela.
- Naves favoritas recebem um prefixo configurável antes do nome, fazendo-as subir ao topo da lista de naves no jogo.
- Altere o caractere de prefixo na aba **Aprimoramentos** (padrão: `*`).
- Na **Tabela Completa**, marque **Somente Nomes de Naves e Veículos** para restringir a tabela apenas às linhas de nomes de naves e veículos, ocultando as descrições de naves e todas as outras categorias; combina com **Apenas Favoritos** para navegar exatamente pelas linhas que você pode favoritar.

## 7. Aplicar as Alterações ao Jogo

Clique em **Aplicar Aprimoramentos** para gravar suas edições na instalação do jogo. Um backup com data e hora do `global.ini` atual é criado em `<pasta de dados>\<canal>\backups\` antes de qualquer sobrescrita.

A cor do botão mostra a situação: **vermelho** significa que algo mudou desde a última aplicação (uma edição, uma regeneração, uma troca de idioma ou canal) e o jogo ainda não recebeu; **verde** significa que o jogo já corresponde ao que está carregado, e o botão fica desativado porque não há nada a refazer. A mesma convenção vermelho/verde vale para **Gerar Aprimoramentos** e **Aplicar alterações nas tags** na aba Aprimoramentos. Se você fechar o app com o botão Aplicar ainda vermelho, o Smart Citizen pergunta se deve aplicar agora ou sair sem aplicar, para que trabalho não aplicado nunca se perca em silêncio. Restaurar um backup ou limpar a localização também deixa o botão vermelho, mas fechar o app depois disso não pergunta nada: você escolheu essa mudança, e o botão vermelho serve de lembrete.

O Smart Citizen também carimba uma pequena marca d'água na string de versão do launcher (`Frontend_PU_Version`), acrescentando `\nLocalizations Enhanced with Smart Citizen v{VERSION}` em sua própria linha. É assim que você confirma no jogo que seu loc-pack está ativo: olhe o rótulo de versão no menu principal do Star Citizen. A marca é reescrita a cada aplicação, então nunca se acumula entre versões.

Ao aplicar, o Smart Citizen também acrescenta uma segunda linha ao botão Jogar do menu principal (`Frontend_play_star_citizen`), `Run Smart Citizen after every patch`, com as duas linhas centralizadas. Um patch do jogo mantém o `global.ini` aplicado no lugar, mas as chaves que o patch acrescentou aparecem como nomes `@key` crus até você abrir o Smart Citizen e aplicar de novo, então o lembrete está no menu na primeira vez que o jogo abre depois de um patch. Como a marca, ele é reescrito a cada aplicação, e fica em inglês em qualquer idioma.

## 8. Restaurar um Backup

Abra o menu **Mais** na barra de ferramentas e escolha **Restaurar Backup** para voltar a uma versão anterior. O Smart Citizen mantém até **5 backups automáticos**; o mais antigo é removido conforme novos são criados.

## 9. Limpar a Localização

Abra o menu **Mais** e escolha **Limpar Localização** para excluir o `global.ini` personalizado do diretório do jogo, fazendo o jogo voltar ao texto padrão (original). Suas alterações salvas em `<pasta de dados>\<canal>\user.ini` ficam intactas e podem ser reaplicadas a qualquer momento.

## 10. Importar INI

Use **Importar INI** na aba **Config** (também disponível no menu **Mais** da barra de ferramentas) para incorporar um arquivo INI existente às suas alterações. Uma caixa de resolução de conflitos permite decidir, chave por chave: **manter o atual**, **usar o importado**, **anexar**, **inserir antes**, ou informar um valor **personalizado**.

A importação ignora qualquer valor vazio ou igual ao texto original, então importar um `global.ini` exportado inteiro só adiciona os textos que você realmente mudou, e os textos aprimorados continuam sendo atualizados depois de um patch do jogo.

Para editar muitos textos de uma vez (por exemplo, para traduzi-los no Excel ou no Google Sheets), abra o menu **Mais** e escolha **Exportar CSV…**. Ele salva as strings mostradas no momento, então use antes os filtros e a busca para escolher um lote. Preencha a coluna **Custom Value**, salve o arquivo como CSV e depois escolha **Mais → Importar CSV…**. Só as colunas Key e Custom Value são lidas, e a mesma regra vale. As linhas importadas aparecem como modificadas e entram no jogo no próximo Aplicar.

## 11. Exportar Loc-Pack

Abra o menu **Mais** e escolha **Exportar INI…** para empacotar o `global.ini` atualmente aplicado em um único zip, `SmartCitizen-LocPack-{canal}-{AAAAMMDD}.zip`, que qualquer pessoa pode soltar em `StarCitizen\<canal>\data\Localization\english\` para usar o mesmo loc-pack sem instalar o Smart Citizen. Útil para compartilhar configurações com amigos ou com sua org.

## 12. Redefinir user.ini

Use **Resetar user.ini** na aba **Config** para apagar todas as suas edições pessoais do canal ativo. Uma confirmação evita cliques acidentais, e um backup automático do `user.ini` atual é feito antes em `<pasta de dados>\<canal>\backups\`: a redefinição é recuperável se você mudar de ideia.

## 13. Exportar / Importar Configurações

Use **Exportar Configurações…** e **Importar Configurações…** na aba **Config** para mover toda a sua configuração do Smart Citizen entre PCs, ou fazer um backup antes de uma reinstalação. A exportação empacota as configurações do app e as alterações do `user.ini` de todos os canais em um único zip pequeno, incluindo o caminho de instalação do Star Citizen; caminhos específicos da máquina que não fariam sentido em outro PC (sua pasta de dados, o local do cache, a geometria da janela, as larguras das colunas do editor de strings) ficam de fora. O backup registra todas as configurações, inclusive as que você deixou no valor padrão: restaurá-lo devolve o seu setup exatamente como estava, e uma configuração alterada *depois* do backup volta ao padrão em vez de manter o valor mais recente. A importação sobrepõe esse backup às suas configurações atuais e substitui o `user.ini` dos canais que ele contém: seus arquivos `user.ini` atuais são salvos antes via **Restaurar user.ini**, então uma importação é reversível. O caminho do Star Citizen só é mantido se ainda existir no PC de destino; caso contrário, o Smart Citizen o detecta automaticamente. O Smart Citizen reinicia após uma importação para carregar as novas configurações, e então oferece regenerar e aplicar seus aprimoramentos.

## 14. Após Atualizações do Jogo

Quando o Star Citizen é atualizado, suas edições ficam preservadas em `<pasta de dados>\<canal>\user.ini`. Execute novamente **Extrair do Data.p4k** para puxar as strings originais do jogo atualizado: a tabela recarrega automaticamente e suas personalizações se reaplicam por cima.

## 15. Trocar de Idioma

Escolha um idioma no menu **Idioma** da aba **Config** (ao lado de Canal). A troca muda tanto a interface do app quanto as strings do jogo na tabela:

- **Inglês** (o padrão) usa as strings originais extraídas do seu próprio `Data.p4k`.
- **Outros idiomas** baixam o `global.ini` traduzido pela comunidade para aquele idioma e o sobrepõem à base em inglês: qualquer string que a tradução não cobre cai de volta para o inglês em vez de sumir. O download fica em cache por idioma; voltar a um idioma já usado reaproveita o cache.
- **Os aprimoramentos seguem o seu idioma.** Os rótulos de estatísticas, os detalhes de missão e as linhas de diário que o Smart Citizen adiciona aparecem no idioma escolhido. Os nomes de itens vêm da própria tradução, e tags como `[BP]` e os títulos de seção das missões continuam como estão.
- **A tradução se mantém atualizada.** Sempre que o Smart Citizen inicia, ele verifica se há uma versão mais recente da tradução da comunidade e recarrega com ela, então uma correção feita após um patch do jogo chega até você sem trocar de idioma.
- **Mapear Arquivo de Idioma** (aba Config) permite apontar um idioma para outro `global.ini`: uma URL (por exemplo o seu próprio fork de uma tradução da comunidade) ou, por **Procurar...**, um arquivo que você já tem no disco. Uma URL é baixada e guardada em cache, e um arquivo local é copiado. Nos dois casos ele vence o padrão incluído. Para um idioma cuja tradução da comunidade não pode ser redistribuída (por ex., o coreano), mapear um arquivo local é a única opção: instale primeiro o patch dessa comunidade, **copie o `global.ini` dele para um lugar fora da sua instalação do Star Citizen** (mapear a cópia que o Smart Citizen já aplica lá devolveria a própria saída mesclada como a próxima "fonte" e dobraria cada aprimoramento), e depois use Procurar para escolher essa cópia.
- **Russo e coreano dividem o mesmo espaço de idioma do jogo.** O jogo não tem espaço para russo, e a fonte coreana é a única que exibe cirílico, então o russo é aplicado como o idioma coreano do jogo. Aplicar um substitui o arquivo do outro no jogo, e só o último aplicado aparece no jogo.
- Alguns textos da interface só atualizam após reiniciar o app. As strings da tabela recarregam imediatamente.

Ao aplicar, o app grava na pasta de idioma correspondente da instalação do jogo e define `g_language` no `user.cfg`, para que o jogo carregue o arquivo certo.

Quer ajudar a traduzir? O status das traduções por idioma fica em `languages/TRANSLATIONS.md` no repositório, e preferimos muito mais as suas palavras do que as de uma máquina. Fale com a gente no Discord.

## 16. Atualizações do App

O Smart Citizen verifica se há uma versão nova a cada inicialização. Quando há, as notas da versão aparecem em uma janela rolável com duas opções:

- **Atualizar Agora** baixa o novo instalador, o Windows pede permissão, e o Smart Citizen fecha, atualiza e reabre na versão nova. Suas edições, backups e configurações ficam intactos.
- **Depois** mantém você na versão atual; a pergunta volta na próxima inicialização.

Você também pode verificar manualmente a qualquer momento com **Verificar por atualizações** na aba Config. Builds portáteis mostram um botão **Abrir Página de Versão** no lugar, já que não há instalador para executar: baixe o zip novo e descompacte por cima da pasta antiga.

## Aba Aprimoramentos

- Ative sobreposições de estatísticas que acrescentam dados numéricos às descrições: velocidade SCM, HP de escudo, DPS, capacidade de carga, estatísticas de feixe de lasers de mineração (Fratura / Extração), rendimento de ferramentas de salvamento portáteis, listas de blueprints, XP de missão e mais. O XP de missão também indica qual trilha de reputação ele alimenta (ex.: `750 XP (Hauling)`), os contratos de scan/mineração da Battaglia levam uma tag `[RS ####]` com a assinatura de recurso base do minério alvo, e o diário Mining Compendium lista a RS base de cada minério ao lado dos locais de mineração.
- **Medical Consumables**: adiciona uma linha de efeito em linguagem clara às canetas CureLife básicas (MedPen, OxyPen, AdrenaPen e companhia), para que a descrição diga o que a caneta realmente faz em vez de só contar a história dela.
- **Mostrar estatísticas acima da descrição**: coloque o bloco de estatísticas no topo da descrição em vez do final, para que os números sejam a primeira coisa lida no jogo.
- **Mostrar Assinaturas de Recursos (RS) ao lado dos nomes dos minérios**: acrescenta a Assinatura de Recurso base de cada minério minerável ao próprio nome de exibição (ex.: "Aluminium (RS 4285)"), para que apareça em todos os lugares onde o jogo mostra esse nome, incluindo o rastreador de missões. Independente da linha Assinaturas de Recursos nos Campos dos Detalhes de Missão abaixo.
- Ative ou desative cada categoria de aprimoramento de forma independente.
- Configure o caractere de prefixo das naves favoritas.
- **O controle de blueprints adquiridos** mudou para a própria aba **Rastreador de Blueprints**; veja a próxima seção.
- **Criador de Tags**: personalize as tags entre colchetes colocadas nos nomes de componentes, mísseis, armas de nave, armaduras e commodities. Reordene elementos com ▲/▼, desative elementos individuais, mude o tamanho da abreviação (`M` / `MIL` / `Military`), escolha o separador (nenhum, hífen, espaço etc.) e os colchetes (quadrados, redondos, nenhum etc.), e escolha se a tag aparece antes ou depois do nome. Componentes também têm um elemento **Type** opcional (Escudo, Refrigerador, Usina etc.), desativado por padrão. Commodities têm os elementos **Label**, **Used To Craft** (para onde vão os materiais de fabricação de uma commodity) e **Collection**, todos desativados por padrão; ative os que quiser no Criador de Tags. **Armor** tem um único elemento **Weight**, também desativado por padrão: ele marca armaduras de FPS, capacetes e mochilas com sua classe de peso (`L` Light, `M` Medium, `H` Heavy, `S` Super Heavy, `U` Utility para os trajes de ambiente no estilo Novikov e Pembroke) e roupas com `C`, definido a partir dos dados do jogo. Use **Editar mapeamento…** para mudar qualquer uma dessas letras. As tags nos nomes de armadura são gravadas com os aprimoramentos **Gear**, então o Gear precisa estar ativado para elas. Com **Anotar componentes nas descrições das missões** marcado, a mesma tag também aparece nas armaduras das listas POTENTIAL BLUEPRINTS das descrições de missão, que vêm dos aprimoramentos **Missions** e por isso a mostram mesmo com o Gear desativado. A aba Armor não tem colchetes None (só espaço): sem colchetes, o Rastreador de Blueprints não conseguiria associar uma tag de armadura de uma palavra só ao seu item, então essa opção não pode ser usada em armaduras. Clique em **Aplicar alterações nas tags** para salvar e regenerar. (**Gerar Aprimoramentos** também salva antes qualquer edição de tag pendente, para que um ajuste não salvo nunca escape de uma regeneração.)
- **Mission Titles** (aba Criador de Tags): comece os títulos das missões de transporte pela rota. Escolha o posicionamento (antes, depois, ou substituindo o título), a seta da rota (`>`, `->`, `to`, ou as formas `->-`/`->=`/`=>-`/`=>=` que distinguem um ponto único de vários em cada lado), o separador de título e o nível de detalhe do local (endereço completo por padrão; o nome curto pode não aparecer em missões raras), com pré-visualização ao vivo. Uma entrega passa a se ler `Area18 > Lorville - <título original>`, para ver o trajeto de relance na lista de contratos, e transportes com várias paradas listam os destinos (`Area18 > Lorville, New Babbage`). Duas opções independentes encurtam o título original: **Encurtar títulos originais** aplica abreviações de frases selecionadas (ex.: "Opportunity for Independent Cargo Hauler" → "Intro", "Local Shipment Route" → "Route", além do tratamento de prefixos de rank e da família Ling), e **Encurtar tamanhos de carga** abrevia os tamanhos ("Extra Small" → "XS"). Caixas individuais dão controle fino — remover "Cargo" ou "Haul", tirar "Rank", ou sublinhar transportes "Direct" para dar ênfase — para que a rota e as tags caibam mesmo em títulos longos. As caixas de **Tags gerais** na mesma página mostram ou ocultam as tags exclusivas do título: a recompensa de reputação, a tag de blueprint, `[ACE]`, a tag `[RS ####]` da Battaglia e o nome da trilha de reputação. A tag de blueprint aparece como `[BP]` quando toda versão de uma missão paga um blueprint, e como `[BP?]` quando não é garantido (só algumas versões trazem um, ou os dados do jogo marcam a recompensa como um sorteio). **BP concluídos** a substitui por `[BP Complete]` quando você possui todos os blueprints que a missão lista, segundo a sua coleção na aba Rastreador de Blueprints. Ela acompanha a coleção conforme você a muda, sem nova geração, mas precisa antes de uma geração feita com esta versão e das listas POTENTIAL BLUEPRINTS exibidas nas descrições das missões.
- **Rótulos de Missão**: personalize os cabeçalhos de seção dos blocos de aprimoramento de missão (MISSION DETAILS, POTENTIAL BLUEPRINTS, ITEM REWARDS, BLUEPRINT DATA), o rótulo de XP exibido em missões sem rank de reputação específico (padrão "Rep") e a tag de ênfase (EM3 = sublinhado, EM4 = cor) usada nos cabeçalhos.
- **Campos dos Detalhes de Missão**: mostre ou oculte individualmente cada linha do bloco MISSION DETAILS (tipo de missão, dificuldade, spawns, reputação, blueprints, piloto ace e assinaturas de recursos), para que suas descrições de missão carreguem só os dados que importam para você. **Assinaturas de Recursos** adiciona aos contratos de scan/mineração da Recco Battaglia um detalhamento com a progressão completa de valores de RS de cada minério alvo, separado da tag `[RS ####]` do título da missão e da anotação nos nomes de minérios acima. **Hostis** lista as naves que cada grupo hostil pode gerar, pelo nome no jogo (os grupos aliados também), lidas das tags de surgimento do jogo; se nenhuma nave real corresponde, as tags a descrevem, como nave Very Easy Ninetails, e inimigos a pé mantêm a contagem. "2x dentre A, B ou C" significa duas naves escolhidas dessa lista; quando o jogo escolhe entre várias opções, cada uma fica em sua própria linha, e duas ou mais ondas são numeradas. Quando os contratos de uma mesma descrição diferem, cada variante ganha seu próprio título, com o nome do seu sistema estelar, ou do seu nível de combate onde os sistemas coincidem. As regiões de contratos de Pyro se chamam Região A a D de Pyro, e uma missão cujo texto cita alguma ganha, depois da história, um bloco Regiões com os planetas e estações de cada uma. Um grupo que só vem por chance mostra isso, por exemplo (10% de chance), e um sem nenhuma chance fica de fora. Os nomes das naves exigem a árvore de tags que uma extração do DataForge salva: depois de atualizar, extraia o DataForge uma vez quando for solicitado. **Recarga** mostra quanto falta para aceitar a missão de novo, com a recarga por abandono quando ela é diferente e passa de um minuto. A lista **Naves por tipo** ao lado de **Hostis** define quantas naves cada tipo lista em Tipos de nave: 8 por padrão, de 4 a 128 ou **Todas**; um tipo com mais lista as maiores e as menores, com o número das outras entre elas.
- Clique em **Gerar Aprimoramentos** para extrair os dados do DataForge do `Data.p4k` e reconstruir os arquivos INI de aprimoramento. Os patches declarativos em `patches/` são reaplicados de forma idempotente a cada regeneração, para que os bugs de dados conhecidos da CIG continuem corrigidos sem esperar um patch do jogo.

## Aba Rastreador de Blueprints

Acompanhe quais blueprints de fabricação você já possui, e veja isso refletido no jogo: itens adquiridos recebem uma tag azul `[Owned]` nas listas POTENTIAL BLUEPRINTS das missões, para um contrato mostrar de relance o que ainda falta caçar.

- **Duas listas, um transporte.** Blueprints disponíveis à esquerda, sua coleção à direita. Selecione itens e mova-os com os botões de seta. A coleção persiste entre sessões.
- **Encontre rápido.** Uma caixa de busca filtra as duas listas, e os filtros **Missão / Tipo / Classe / Tamanho / Grau** reduzem a lista de disponíveis pela missão de origem do blueprint e pelo tipo de item (armadura, munição, arma FPS, item de nave etc.).
- **Passe o mouse sobre qualquer blueprint** para ver seu tipo, classe, tamanho e grau, além de todas as missões que podem concedê-lo, uma por linha.
- **Escanear Logs por Blueprints Adquiridos** preenche a coleção automaticamente: a função lê os arquivos de log do Star Citizen atrás dos blueprints recebidos no jogo e os marca como adquiridos. Só os blueprints recebidos desde o último escaneamento são importados, então repetir a operação a qualquer momento é barato. O escaneamento precisa do caminho de instalação do Star Citizen definido na aba Config.
- **Blueprints iniciais.** Todo jogador tem, desde o primeiro fabricador, o P4-AR Rifle e seu carregador, a S-38 Pistol e seu carregador, e as quatro peças do Field Recon Suit. O jogo nunca registra nos logs o recebimento deles e nenhuma missão os oferece, então eles aparecem sob o rótulo de missão *Blueprint padrão (todo jogador tem)*, e o seu primeiro escaneamento depois da atualização os adiciona à sua coleção e os informa como qualquer outro blueprint novo. Isso acontece só uma vez: devolva um para os disponíveis e ele fica lá.
- **Quais servidores o escaneamento lê.** O escaneamento de logs sempre lê o LIVE, e também o HOTFIX quando ele está instalado, independentemente do canal selecionado na aba Config. LIVE e HOTFIX rodam no mesmo servidor e compartilham uma única progressão de conta, então um blueprint obtido em um aparece também nos logs do outro. PTU, EPTU e TECH-PREVIEW são servidores de teste separados, que são zerados com mais frequência, então nunca são escaneados.
- **Reescanear todos os registros (ignorar a última verificação)** força o próximo escaneamento a reler todas as entradas de log do zero, em vez de só o que é novo desde o último escaneamento. Use se a sua coleção parecer errada e um escaneamento normal não resolver. A opção desmarca a si mesma quando o escaneamento termina.
- **Escanear logs automaticamente ao iniciar** executa a mesma varredura automaticamente toda vez que o Smart Citizen inicia, mantendo sua lista de adquiridos atualizada sem um clique manual. Desativado por padrão. O resultado é informado discretamente pela barra de status em vez de um popup, então uma inicialização que não encontra nada novo permanece silenciosa.
- **Mostrar popup para novos blueprints encontrados pela varredura automática** traz de volta o popup de resumo normal (com a lista expansível do que foi adicionado) quando a varredura automática de inicialização encontra algo novo, em vez de apenas a mensagem na barra de status. Desativado por padrão. Só tem efeito quando a varredura automática também está ativada, e apenas quando ela realmente encontra algo novo.
- **Exportar Blueprints Adquiridos… / Importar Blueprints Adquiridos…** movem sua lista de adquiridos entre PCs, ou a compartilham com um amigo. A exportação grava tudo o que você possui em um arquivo JSON ou CSV; a importação lê um arquivo desses e adiciona o que encontrar, sem nunca remover nada que você já possui. Exportações do scmdb.net também importam. O resumo da importação diz quantos blueprints eram novos e lista os nomes do arquivo que o Smart Citizen não rastreia.
- **Smart Sync** mantém a mesma lista de blueprints adquiridos em todos os PCs em que você joga. Na aba **Config**, em **Smart Sync**, escolha uma pasta que seu app de nuvem já sincroniza (Google Drive, OneDrive, Dropbox ou uma pasta de rede compartilhada) e depois escolha a mesma pasta nos seus outros PCs. Cada PC grava lá o próprio arquivo pequeno e lê os dos outros, então um blueprint que você obtém em um PC aparece como adquirido nos demais, e um que você devolve para Disponíveis fica lá. O Smart Citizen não faz conexões de rede por conta própria; seu app de nuvem transfere os arquivos. **Desligar** para a sincronização e deixa a lista deste PC como está. Ele também sincroniza suas edições de textos (o user.ini de cada canal) e suas configurações. Configurações vindas de outro PC são usadas na próxima vez que o Smart Citizen iniciar. Um PC que você adicionar recebe o que os outros já compartilham. Antes que uma sincronização mude algo neste PC, o Smart Citizen salva um backup em `backups\smart-sync` que você pode recuperar com **Importar configurações**. Caminhos de pastas, o local do jogo e o layout da janela ficam em cada PC, e cada PC gera seu próprio global.ini quando você pressiona **Aplicar**.
- **Aplicar Tags [Owned]** retece as tags `[Owned]` nas suas strings carregadas depois de mudar a coleção. Como os outros botões de ação, ele fica **vermelho** quando a coleção tem mudanças que a tabela ainda não incorporou e **verde** quando tudo está sincronizado. Ele também retece a tag de título de missão `[BP Complete]`.
- A coluna **Adquirido** da **Tabela Completa** do Editor de Strings ainda mostra uma estrela e ordena os adquiridos primeiro, mas agora é somente leitura; a coleção é gerenciada nesta aba.

## Aba Sobreposição

A **Sobreposição do Smart Citizen** desenha duas pequenas janelas sobre o Star Citizen: um decodificador de escaneamento de mineração e uma gaveta de buscas. Inicie e pare a sobreposição com **Iniciar sobreposição** nesta aba ou com o botão **Sobreposição** da barra de ferramentas. Rode o jogo em modo janela sem bordas; caso contrário, a sobreposição não consegue aparecer por cima dele. A sobreposição só lê a sua tela e o `Game.log`, pergunta ao Windows qual janela está em primeiro plano e se o ponteiro do mouse está visível (para que seus tiros atravessem a gaveta enquanto você mira) e, se você definir um atalho para a gaveta, se a tecla do atalho e as teclas Ctrl, Alt, Shift e Win estão pressionadas; ela nunca mexe no jogo em si. Com **Ler telemetria do jogo** ligado, ela também lê o feed de telemetria do próprio jogo (veja abaixo).

- **Decodificador de escaneamento de mineração** lê a assinatura de escaneamento abaixo do seu radar e mostra o tipo e a quantidade do depósito logo embaixo dela (por exemplo `3 × Lindinium`). O rótulo só muda depois que o mesmo número é lido duas vezes seguidas, para que uma leitura errada de um único quadro não pisque na tela. **Tamanho do texto do escaneamento** deixa o rótulo menor ou maior. Um número redondo como 12,000 pode ser salvamento ou um depósito de superfície (mineração ROC ou FPS); o salvamento aparece primeiro e os outros são marcados como só na superfície, porque no espaço só pode ser salvamento.
  - **Quando um mineral observado ou salvamento for escaneado**: escolha como o rótulo avisa você. **Brilho** e **Piscar** vêm ligados por padrão; dá para acrescentar **Mudar a cor do texto** (verde brilhante), **Texto maior** e **Tocar um som**. O piscar e o som vêm quando o alvo é lido pela primeira vez, não de novo enquanto ele continua na tela. Com **Tocar um som** ligado, **Som de alerta** escolhe o som: **Padrão do Smart Citizen** (um toque curto), uma voz em inglês (sotaque americano, britânico, australiano, irlandês ou nigeriano) ou um dos sons do Windows, e **Ouvir** o toca. Um som do Windows segue o seu esquema de sons do Windows; um definido como (Nenhum) fica em silêncio.
- **Gaveta da sobreposição** coloca seções com abas na borda da tela. Clique em uma aba para abrir a seção e clique de novo para fechá-la. **Posição da gaveta** escolhe um de oito lugares (meio à direita por padrão). **Opacidade dos painéis** define o quanto a gaveta e suas abas destacadas ficam sólidos sobre o jogo, de 20% a 100%; o texto continua nítido em qualquer valor. **Atalho da gaveta** define uma combinação de teclas que abre a gaveta de dentro do jogo na última seção usada; apertar de novo a fecha. No jogo, continue segurando F para usar o mouse nela, porque o Windows não deixa a sobreposição tirar o mouse do Star Citizen. O Star Citizen continua recebendo essas teclas, então escolha uma combinação que você não usa no jogo. No jogo, segure as teclas por um instante: um toque muito rápido, como um botão do Stream Deck sem tempo de pressionamento, pode passar despercebido. Se o Star Citizen roda como administrador, o Smart Citizen também precisa rodar assim, senão o atalho não faz nada no jogo. Ela precisa ter Ctrl, Alt ou Win, a menos que seja uma tecla F ou Pause. **Limpar** remove o atalho. Se outro programa já a usa, a aba avisa. **Minerais** e **Fabricação** (com **Blueprints** dentro dela) começam ligadas. As abas mais novas, **Localizador de itens**, **Mercadorias**, **Nave**, **Jogador** e **Info**, começam desligadas: marque as que quiser em **Gaveta da sobreposição** nesta aba.
  - **Minerais**: digite um mineral para ver onde ele é encontrado, agrupado por sistema estelar, ou um local para ver seus minerais. Marque um mineral, ou **Salvamento** no fim da lista, para ficar de olho nele: o rótulo do escaneamento avisa você quando um escaneamento o encontra. O decodificador também pode ser ligado e desligado aqui. A lista é preenchida quando você clica em **Extrair do Data.p4k** na aba **Config**, no Modo Avançado.
  - **Fabricação**: digite um mineral para ver quais itens o usam, ou um item para ver os minerais de que ele precisa. É preenchida quando você gera os aprimoramentos com **Commodities** ou **Journal** marcado. As três abas dela ficam sob a caixa de busca: **Blueprints**, **Buscar** (esta) e **Fabricar** (abaixo).
  - **Blueprints** (em **Fabricação**): pesquise blueprints, veja quais missões os concedem e marque os que você possui (a mesma lista de adquiridos da aba Rastreador de Blueprints). A lista é preenchida quando você gera os aprimoramentos com **Missions** e seu campo **Blueprints** marcados. Clique em **Filtros** para reduzir a lista por **Missão**, **Tipo**, **Classe**, **Tamanho** e **Grau**, como na aba Rastreador de Blueprints. Enquanto algum estiver definido, o botão mostra quantos, e todos voltam para **Qualquer** após reiniciar.
  - **Fabricar** (em **Fabricação**): monte um pedido de fabricação. Digite um item na caixa de busca para adicioná-lo; adicioná-lo de novo aumenta a quantidade. O **resumo do pedido** no topo soma cada material necessário, separado por qualidade, em cSCU ou SCU (**Mostrar SCU**). Cada item se abre para mostrar seus espaços: arraste o controle de qualidade de um espaço para ver como ele muda os atributos do item (para minérios e minerais, ele só para nas qualidades em que esse material realmente existe, seus níveis de F a Perfect, e em 0, 500 e 1000, todos marcados sob o controle). Itens cujo blueprint você não tem aparecem marcados. **Vigiar minerais** adiciona os minerais do pedido à lista de vigilância do escaneamento, **Copiar** põe o pedido na área de transferência para o Discord e **Novo pedido** (dois cliques) esvazia o pedido para recomeçar. Passe o mouse sobre um material para ver onde minerá-lo. É preenchida quando você gera os aprimoramentos com **Commodities** ou **Journal** marcado. Marque **Somente os que tenho** para pesquisar apenas os projetos que você possui. Desmarque **Ajustar às qualidades do minério** quando misturar minérios a uma qualidade intermediária: os controles passam a aceitar qualquer qualidade de 0 a 1000. Digite um nome e clique em **Salvar** para guardar o pedido; depois escolha-o em **Pedidos salvos** e clique em **Carregar** para trazê-lo de volta, ou em **Excluir** (dois cliques) para apagá-lo.
  - **Localizador de itens** (lupa): digite um item ou uma nave para ver todas as lojas que o vendem, da mais barata para a mais cara. Clique em um resultado para ver cada loja, onde fica e o preço. Uma nave abre em **Comprar** e **Alugar, 1 dia**: os showrooms que a vendem e os balcões que a alugam por um dia. Passe o mouse sobre uma linha para ver se é uma nave e se o local vende ou aluga. A lista vem do [UEX](https://uexcorp.space), um site da comunidade onde jogadores informam preços, então pode estar desatualizada. Precisa de internet: o Smart Citizen a baixa no máximo a cada 12 horas e guarda a última cópia para quando você estiver offline. Os nomes de itens e naves estão em inglês.
  - **Mercadorias** (duas setas): a aba lista as melhores rotas comerciais de todas as mercadorias que o UEX tem preços. Digite na caixa de mercadoria para filtrá-las pelo nome; a ordenação continua valendo para todas as mercadorias restantes. Quando o filtro deixa só uma mercadoria, a aba também mostra onde comprar mais barato e onde vender mais caro. Informe onde você está, sua nave e seu saldo para dimensionar as rotas ao porão (**Carga acessível** ou **Carga cheia**) e ver as distâncias em Gm; com a telemetria do jogo ligada, o Smart Citizen preenche esses campos. Filtre por sistema estelar, estações ou superfície e estoque que enche o porão, e ordene por **Lucro**, **Viagem** (de onde você está até o terminal de compra e depois ao de venda) ou **Rota** (do terminal de compra ao de venda). As colunas Viagem e Rota mostram os dois comprimentos em Gm. Os preços vêm do [UEX](https://uexcorp.space), informados por jogadores, então podem estar desatualizados. O Smart Citizen busca no máximo uma vez por hora (clique em **Atualizar** para novos) e guarda a última cópia para quando estiver offline.
  - **Abas destacadas e layouts**: segure uma aba da gaveta e arraste-a para fora para dar a essa seção uma janela própria, onde quiser. Arraste o título da janela de volta para a gaveta, ou clique no X, para devolvê-la. Na tela do jogo, a janela flutua sobre o jogo com a aparência da gaveta, e seus cliques a atravessam enquanto você mira; em outro monitor, é uma janela normal. Redimensione pelo canto inferior direito. A última aba da gaveta, **Layouts** (quatro quadrados), lista seus layouts salvos: clique em um para usá-lo. **Lado a lado** e **Coluna única** alinham as janelas destacadas, e **Salvar layout** guarda onde elas estão com um nome (Comércio, Mineração...). A caixa **Layouts das abas destacadas** da aba Sobreposição faz o mesmo e ainda renomeia, exclui, organiza em uma tela escolhida e **Devolver todas as abas**. Os layouts ficam neste PC: não vão para os backups de configurações nem para o Smart Sync. Em outro monitor, o botão à esquerda do X faz a janela ocupar essa tela; clique de novo ou pressione Esc para voltar. Com o jogo aberto, ele fica desativado na tela do jogo, para que uma aba nunca cubra o jogo; com o jogo fechado, funciona em qualquer tela.
  - **Nave**, **Jogador** e **Info**: o que o próprio Star Citizen informa, depois que **Ler telemetria do jogo** estiver ligado (veja abaixo). **Nave** (uma nave vista de cima) mostra o nome, o modo, a velocidade, os escudos, o casco, o combustível e a energia da sua nave. **Jogador** (cabeça e ombros) mostra seu saldo, onde você está, seus sinais vitais e o ar lá fora. **Info** (um i) mostra o estado do jogo, FPS, ping e shard, o canal e o idioma, se seus textos estão aplicados e a idade dos preços do UEX e dos seus aprimoramentos. O que o jogo não envia aparece como um traço, e uma aba vazia diz o porquê e o que fazer. Com a telemetria ligada, a nave e o saldo da aba **Mercadorias** se preenchem sozinhos. Clique na engrenagem no topo de Nave, Jogador ou Info para escolher quais dados a aba mostra: marque ou desmarque um grupo inteiro, ou abra-o para escolher dados avulsos. **Escolher dados** na aba Sobreposição abre as mesmas listas. No topo de **Info**, mesmo com a telemetria desligada, ficam um **Relógio mundial** (sua hora e oito cidades) e o timer dos **Hangares executivos**: abertos ou fechados, a contagem regressiva e as próximas mudanças, sincronizados com [exec.xyxyll.com](https://exec.xyxyll.com).
  - Cada seção pode ser ligada e desligada separadamente; desligar a gaveta oculta todas elas.
- **Marcar novos blueprints como possuídos** acompanha o `Game.log` enquanto a sobreposição roda, depois que as strings forem carregadas, e marca como adquiridos os blueprints que você recebe. Assim como o escaneamento de logs, só lê o LIVE e o HOTFIX: com PTU, EPTU ou TECH-PREVIEW selecionado na aba Config, a opção fica desligada.
- **Ler telemetria do jogo** (desligado por padrão) deixa as abas Nave, Jogador e Info lerem o próprio fluxo de telemetria do Star Citizen enquanto o overlay roda. Ligar adiciona três linhas ao `user.cfg` de cada canal instalado, e desligar as remove; reinicie o Star Citizen depois de mudar. O Smart Citizen só lê o fluxo, neste PC, e nunca envia nada ao jogo. A linha abaixo do interruptor diz se o fluxo está ativo, esperando o jogo ou por que não pode ser lido. Ligar também marca essas três abas; você pode desmarcar qualquer uma. No Star Citizen 5.0, ligue também **Game Telemetry** nas Opções do jogo, FOIP (Actions pode ficar desligado). O jogo então pede a senha: o Smart Citizen lê a senha do seu perfil do jogo a cada conexão e, se o jogo recusar, um campo sob a chave deixa você colar a senha da mesma página. Ligue também **Debug Info** para ver FPS, ping e dados do servidor na aba Info. Com o 5.0, Jogador também mostra o nome do seu personagem, o que você está fazendo e o contrato acompanhado, Nave mostra o destino, o tempo e a distância restante de um salto quântico, e o "Estou em" da aba Mercadorias se preenche sozinho quando você está num terminal de comércio.

Se o decodificador de escaneamento encontrar um erro, ele para, e a barra de status avisa. Pare e inicie a sobreposição para tentar de novo; a aba Log tem os detalhes. O tour guiado (botão **Tutorial**) tem um passo para esta aba.

## Aba Config

- **Aparência**: escolha o tema do app (veja abaixo) e o **Tamanho da fonte** (Pequeno, Médio ou Grande). O tamanho da fonte dimensiona o texto e os controles ao redor dele juntos, para que nada seja cortado. O Smart Citizen oferece reiniciar, porque o novo tamanho só vale quando o app inicia. Marque **Minimizar para a bandeja** para que, ao ser minimizado, o Smart Citizen fique escondido na bandeja do sistema (os ícones ao lado do relógio) em vez da barra de tarefas, e clique no ícone dele para trazê-lo de volta. Enquanto ele estiver lá, abrir o Smart Citizen de novo traz essa janela de volta em vez de abrir uma segunda cópia. Na primeira vez que ele vai para a bandeja, um aviso ao lado do relógio diz que o Smart Citizen continua em execução.
- **Instalação do Star Citizen**: caminho para o seu diretório LIVE; detectado automaticamente na instalação, editável aqui. O menu **Canal** escolhe qual canal o app lê e grava, e o menu **Idioma** troca o app e as strings do jogo (veja *Trocar de Idioma* acima).
- **Verificar local da instalação**: verifica se o Smart Citizen aponta para a cópia do Star Citizen que você realmente joga. Se houver mais de uma instalação no PC (uma pasta de biblioteca movida, um segundo disco, sobras de uma reinstalação), o app pode estar gravando justamente naquela que o launcher da RSI nunca inicia: aplicar informa sucesso, mas nada muda no jogo. Este botão encontra todas as instalações que consegue e diz qual delas o launcher realmente usa, lendo o log do próprio launcher em vez de adivinhar pelos nomes das pastas. Cada instalação encontrada é listada com suas evidências, e **Usar esta instalação** aponta o Smart Citizen para ela com um clique. Se a sua instalação estiver em um local incomum, **Verificar todas as unidades** faz uma busca mais lenta e profunda.
- **Dados do Smart Citizen**: pasta para `user.ini`, as strings base em cache, INIs de aprimoramento gerados e backups. Padrão `Documents\Smart Citizen`; mova para fora do OneDrive se a limpeza do cache estiver lenta.
- **Pasta cache do DataForge**: onde ficam os dados de entidades do DataForge extraídos do `Data.p4k`, separada da pasta de dados acima. Padrão `%LOCALAPPDATA%\Smart Citizen`. Uma extração precisa de até cerca de 4,5 GB livres enquanto roda (menos quando já existe um cache) e trabalha ao lado desta pasta, recorrendo a `%TEMP%` quando a pasta está no OneDrive, em uma unidade de rede ou removível, ou quando o caminho é muito longo. Se não houver espaço suficiente, ela para antes de começar e informa de quanto espaço precisa. Aponte-a para outro disco com **Procurar** para tirar essa carga de disco do `C:`; mudá-la significa extrair de novo.
- **Localização Base (Extração do P4K)**: clique em **Extrair do Data.p4k** para descompactar a localização original e os dados de entidades do DataForge diretamente do jogo instalado. Esta é a única fonte das strings base e dos dados de aprimoramento.
- **Importar INI**: incorpore um arquivo INI existente às suas alterações pela caixa de resolução de conflitos.
- **Resetar user.ini**: apague todas as suas edições pessoais do canal ativo. Pede confirmação e faz backup automático do `user.ini` atual antes de limpar.
- **Restaurar user.ini**: volte suas edições pessoais para um snapshot anterior. O Smart Citizen mantém backups rotativos do `user.ini` (até 5, tirados automaticamente antes de cada mudança): se uma importação ou edição der errado, escolha uma versão anterior e recupere suas strings. A restauração é reversível: o arquivo atual é salvo primeiro.
- **Exportar Configurações… / Importar Configurações…**: faça backup de toda a sua configuração (as configurações mais o `user.ini` de todos os canais) em um único zip pequeno, ou restaure em um PC novo. Veja *Exportar / Importar Configurações* acima.
- **Ferramentas do Star Citizen → Limpar cache de shaders…** — lista a pasta de cache de shaders de cada build do Star Citizen em `%LOCALAPPDATA%\Star Citizen` (ex.: *Star Citizen Alpha 4.10.2*, *Star Citizen Tech Preview*). **Limpar** exclui as pastas `shaders` e `vulkanshadercache` da build e mantém as configurações gráficas; uma build sem nada para limpar aparece em cinza. **Remover** exclui sem perguntar a pasta inteira da build, incluindo as configurações gráficas. Nenhum dos dois roda enquanto o Star Citizen está aberto. O jogo recria o cache na próxima inicialização, então a primeira abertura será mais lenta.

## Aba Log

- Log da aplicação em tempo real.
- Filtre por nível, ative a rolagem automática e **exporte** o log para diagnóstico ou relatórios de bug.

## Temas

Escolha um tema em **Config → Aparência**:

- **Padrão**: SCLE, um tema cyber azul-marinho inspirado na interface mobiGlas do Star Citizen.
- **Claro / Escuro**: temas de interface clássicos.
- **ODW**: assinatura Osiris DevWorks, grafite marinho com dourado antigo.

## Layout da janela

O Smart Citizen lembra entre as execuções o tamanho da sua janela, as larguras das suas colunas no Editor de Strings e a que você deu ao editor dele. Cada aba rola o próprio conteúdo, então você pode reduzir a janela o quanto quiser e alcançar tudo rolando, em vez de ver os controles comprimidos ou cortados.

Se o seu layout acabar em um estado incômodo (uma coluna reduzida a uma tira, ou um tamanho de janela que não serve mais para a sua tela), use **Mais → Redefinir proporções da janela**. Isso restaura o tamanho da janela, o layout dos painéis e as larguras das colunas para os padrões. Suas configurações, edições e dados de localização não são afetados.

## Barra de Status

Mostra a contagem de entradas carregadas / modificadas e o estado de qualquer tarefa em segundo plano (extração, geração, aplicação).

## Tour Guiado

Clique no botão **Tutorial** da barra de ferramentas a qualquer momento para repetir o tour guiado: um passo a passo do fluxo principal com balões apontando cada controle. O tour também roda automaticamente na primeira vez que você inicia uma nova versão, para que uma instalação nova nunca comece no escuro. Clique em **Pular** a qualquer momento para fechá-lo.

## FAQ

**Mais → FAQ** responde às perguntas que mais recebemos, direto no app: quais arquivos o Smart Citizen toca, se dá para ser banido por usá-lo, por que o Windows sinaliza o instalador, e como desfazer as alterações. Confira lá primeiro; se a sua pergunta não estiver coberta, o Discord está a um clique.

## Atalhos de Teclado

- **Ctrl+Shift+C**: copiar as linhas filtradas para a área de transferência (separadas por tabulações).

## Solução de Problemas

- **Nada na tabela**: confira se **Extrair do Data.p4k** terminou e se o recarregamento pós-extração concluiu, depois verifique a aba **Log** em busca de erros de leitura.
- **Aprimoramentos vazios ou com itens faltando**: execute **Gerar Aprimoramentos** na aba Aprimoramentos; é preciso ter um cache do DataForge (clique antes em **Extrair do Data.p4k** se ainda não fez).
- **Falha ao Aplicar Aprimoramentos**: confirme o caminho de instalação do Star Citizen na aba **Config** e que o jogo não está em execução.
- **Aplicar diz que deu certo, mas o jogo não muda**: você pode ter mais de uma instalação do Star Citizen, com o Smart Citizen apontando para a que você não inicia. Clique em **Verificar local da instalação** na aba **Config**: ele indica a instalação que o launcher da RSI realmente usa e reaponta o app com um clique.
- **A extração diz que o Data.p4k está bloqueado**: o RSI Launcher está baixando ou verificando uma atualização. Espere ele terminar (ou feche o launcher) e clique de novo em **Extrair do Data.p4k**.
- **A extração diz que não há espaço livre suficiente**: a mensagem indica cada unidade sem espaço suficiente, quanto há livre nela e de quanto a extração precisa. Libere espaço nessa unidade ou escolha na aba **Config** uma **Pasta cache do DataForge** em uma unidade com mais espaço. Seu cache atual do DataForge fica como estava.
- **A extração diz que o Windows negou a criação de uma pasta de trabalho**: a mensagem indica a pasta. Verifique as permissões dessa pasta, permita o Smart Citizen pelo Acesso controlado a pastas na Segurança do Windows ou escolha na aba **Config** outra **Pasta cache do DataForge**. A extração não começou, então seu cache atual do DataForge fica como estava.
- **O Windows negou a criação do cache do DataForge, ou o Smart Citizen não conseguiu acessá-lo**: a mensagem indica a pasta. Verifique as permissões dessa pasta, permita o Smart Citizen pelo Acesso controlado a pastas na Segurança do Windows, reconecte a unidade onde ela está ou escolha na aba **Config** outra **Pasta cache do DataForge**. Nada foi alterado: uma pasta escolhida na aba **Config** não foi salva, e a extração não começou. Enquanto a unidade estiver desconectada, a aba Aprimoramentos mostra o cache do DataForge como ainda não extraído.
- **A extração diz que a pasta cache do DataForge é um link para outra pasta**: a mensagem indica a pasta e para onde ela leva. Essa pasta é uma junção ou um link simbólico, e o Smart Citizen não exclui nada através de um link, então a extração não começou e seu cache atual do DataForge fica como estava. Escolha na aba **Config** a pasta para a qual o link leva como **Pasta cache do DataForge** e extraia de novo.
- **Dados desatualizados após um patch do jogo**: execute novamente **Extrair do Data.p4k** e depois regenere os aprimoramentos.

## Problemas Conhecidos

Algumas anomalias de texto têm origem nos próprios dados do Star Citizen: uma referência errada de chave de localização num registro de contrato da CIG, ou uma recompensa de blueprint cujos dados não remetem a nenhum nome de exibição real. O jogo lê contratos e recompensas de blueprint do próprio `Data.p4k` em tempo de execução, então o Smart Citizen não pode corrigir isso na origem; só pode corrigir o *texto* que ele gera e aplica. Quando dá, contornamos esses bugs no nível dos dados ou da geração para que o resultado no jogo apareça correto mesmo assim.

- **Dossiê Jorrit, "Updated Power Usage Data" mostra o texto de Energy Anomaly**: CIG Issue Council [STARC-176797](https://issue-council.robertsspaceindustries.com/projects/STAR-CITIZEN/issues/STARC-176797). O contrato `Hockrow_FacilityDelve_P2M4-Stanton4_Repeat` da CIG aponta o parâmetro `Description` para `@Hockrow_FacilityDelve_P2M1_Repeat_desc` em vez do próprio `P2M4_Repeat_desc`, então os jogadores veem no jogo o texto de ambientação de Energy Anomaly do P2M1 numa missão chamada "Power Usage Data". O Smart Citizen contorna isso em dois passos, ambos declarados em `patches/contracts/contractgenerator/mercenary_guild/hockrowagency/hockrowagency_facilitydelve.patch.json`:
  1. Uma edição do XML do DataForge para que nosso gerador de aprimoramentos anexe a lista correta de blueprints do P2M4 (Corbel Smolder, Geist Rogue/Whiteout) ao `P2M4_Repeat_desc`, em vez de recair na do P2M1.
  2. Um contorno de texto que acrescenta o conteúdo completo do `P2M4_Repeat_desc` (o texto de ambientação mais a própria lista de blueprints) ao final do `P2M1_Repeat_desc`, separado por um divisor rotulado. Como o jogo lê o ponteiro bugado e consulta `P2M1_Repeat_desc` para os dois contratos, o contrato P2M4 agora exibe o conteúdo pretendido. Jogadores do P2M1 veem o bloco do P2M4 como um apêndice rotulado após a própria descrição: mais ruidoso, mas os dois contratos agora mostram a lista de blueprints certa e o texto de ambientação certo.

  Quando a CIG corrigir o STARC-176797, o arquivo de patch inteiro pode ser excluído e a próxima regeneração volta a produzir descrições separadas e limpas.

- **Missões de reabastecimento mostrando nomes de bicos corrompidos** (ex.: "Nozzle Fuelgiver Grin Nozzlefast" em vez de "Norfield") na lista POTENTIAL BLUEPRINTS de uma missão. As recompensas de blueprint dos bicos de combustível não remetem a um nome de entidade resolvível nos dados da CIG como os outros itens fabricáveis, então nosso gerador de aprimoramentos caía de volta para uma versão "desmontada" do nome de arquivo interno em vez do nome real do produto. Corrigido para as 8 variantes de bico conhecidas (Marlin, Lindstrom, Bendix, Torrez, Ezra, Norfield, Harkin, RN-7s) por meio de uma correção de nomes conhecidos em `scripts/generate_enhancements_ini.py`; rode **Gerar Aprimoramentos** e **Aplicar Aprimoramentos** novamente para aplicar a correção em missões que você já viu.

## Guias

Guias passo a passo do Smart Citizen, escritos com a Karolinger Guides, estão na [página de guias do Smart Citizen]({KAROLINGER_GUIDES_URL}). O logo da **Karolinger Guides** na parte de baixo da janela abre a mesma página, assim como o último passo do tour guiado.

## Feedback, Bugs e Votação de Recursos

- **Relate bugs, compartilhe configurações personalizadas e vote nos próximos recursos** no canal dedicado do Smart Citizen no Discord: [Discord da Osiris DevWorks, feedback e votação #smart-citizen](https://discord.com/channels/1438175448420057323/1472394204347895890) (é preciso entrar antes no servidor da Osiris DevWorks: [convite](https://discord.gg/BNzRegKZ7k)). A priorização de recursos é guiada pelas reações e votos nesse canal, então quanto mais demanda um pedido tem, mais cedo ele chega.
- Ao relatar um bug, anexe o log (aba Log → **Exportar**) e mencione a versão do Star Citizen que você está usando, para distinguirmos problemas originais de mudanças do jogo.
