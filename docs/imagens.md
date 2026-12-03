# Imagens das notícias

Cada card de notícia (capa, páginas de cidade/editoria e Futebol) mostra uma imagem, sempre de fonte liberada.
A escolha é automática, em `oeste/imagens.py`, nesta ordem:

1. **Foto da prefeitura**: quando a notícia veio do site de uma prefeitura que permite reproduzir o conteúdo
   (`liberado: true` em `config/imagens.yaml`). O coletor guarda só o endereço da foto; o site mostra a foto
   inteira (sem recorte) com o crédito "Foto: Prefeitura de X". Se a foto sair do ar, entra a arte da marca.
2. **Banco de imagens livres** (`config/imagens-banco.yaml` + `static/imagens/banco/`): fotos do Wikimedia Commons
   em domínio público, Creative Commons (CC0, CC BY, CC BY-SA) ou "Attribution" (uso livre citando o autor), escolhidas pelo **tema** da notícia (saúde,
   educação, trânsito, obras, Natal…) e pela **cidade**. Aparecem como "Imagem ilustrativa" com autor, acervo e
   licença (com link). Notícias vizinhas não repetem a foto, e a foto de uma notícia não muda depois de publicada.
3. **Arte da marca** (`static/imagens/padrao/`, grafite + coral), uma por editoria, quando não há foto adequada.

A página `/creditos-imagens.html` lista todas as fotos do banco com autor e licença (é o registro público de origem).

## Prefeituras (conferido em 03/12/2026)

| Prefeitura | Situação |
|---|---|
| Carapicuíba | **Liberada**: a política do portal permite reproduzir o conteúdo, sem alterar o sentido e sem fins comerciais |
| Santana de Parnaíba | Não: "todos os direitos reservados" nos termos de uso |
| Osasco, Barueri, Cotia, Itapevi | Não: o site não diz que a reprodução é permitida |
| Cajamar, Jandira, Pirapora | A conferir |

Para liberar outra prefeitura, só com o texto dos termos do site ou uma autorização por escrito (e-mail da
Secretaria de Comunicação serve). Depois é só trocar `liberado` para `true` e anotar a fonte em `termos`.

## Como incluir ou trocar fotos do banco

1. Ache a foto no [Wikimedia Commons](https://commons.wikimedia.org) e confira a licença na página do arquivo.
2. Adicione um item em `config/imagens-banco.yaml` com `origem` (link da página `File:...`), `temas`,
   `descricao` e, se for de uma cidade, `cidade` (para o Futebol, o tema `futebol-<clube>`).
3. Rode o workflow **Banco de imagens** (Actions → Banco de imagens → Run workflow), ou faça o push num branch:
   ele confere a licença, baixa, recorta em 16:9 (960×540) e grava autor/licença no yaml. Licença que não seja
   livre é recusada.

Os temas e as palavras que levam a cada tema ficam em `config/imagens.yaml`.
Evitamos fotos com pessoas identificáveis em primeiro plano (principalmente crianças e políticos) e, no Futebol,
fotos de jogadores específicos, para a imagem não dar a entender que mostra quem está na notícia.
