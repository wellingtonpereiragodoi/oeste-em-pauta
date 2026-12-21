# Oeste em Pauta — instruções para o Claude Code

Site de notícias regionais (Região Oeste da Grande SP: Santana de Parnaíba, Barueri, Osasco,
Carapicuíba, Itapevi, Jandira, Cotia, Cajamar, Pirapora do Bom Jesus). Editorias: política,
empregos, cursos gratuitos, eventos e geral. Responda sempre em português do Brasil.

## Como funciona
- `oeste/collect.py` — coletor: lê as fontes de `config/sources.yaml` (RSS, API WordPress, página HTML,
  API JSON — ex.: Prefeitura de Jandira e Enel — ou sitemap.xml — ex.: ViaOeste),
  respeita robots.txt, filtra notícias regionais, classifica e grava `data/noticias/AAAA-MM-DD.json`.
- `oeste/draft.py` — Gemini (`GEMINI_API_KEY`) escreve o resumo do dia, newsletter, TikTok e Instagram.
  Gera `conteudo/posts/AAAA-MM-DD.md` + `rascunhos/AAAA-MM-DD/`.
- `oeste/materia.py` — matérias completas (uma página por notícia) escritas pelo Gemini a partir das
  páginas de fontes oficiais; chamado pelo `draft.py`. Gera `conteudo/materias/AAAA-MM-DD-*.md`.
- `oeste/ia.py` — divide a escrita entre Gemini (`GEMINI_API_KEY`) e Groq (`GROQ_API_KEY`, opcional):
  resumo no Gemini (Groq de reserva); matérias alternando entre os dois. Configuração em `config/site.yaml` → `ia`.
- `oeste/tempo.py` — previsão do tempo de amanhã (API Open-Meteo, números nunca da IA) no resumo e na newsletter.
- `oeste/build.py` — gera o site estático em `_site/` (inclui `/noticias/` com as matérias).
- `oeste/instagram.py` — gera as imagens do carrossel (`static/instagram/AAAA-MM-DD/`) e publica no
  Instagram pela API da Meta (`INSTAGRAM_ACCESS_TOKEN`, `INSTAGRAM_USER_ID`). Só roda depois do Merge
  (`.github/workflows/instagram.yml`); `renovar-token-instagram.yml` renova o token (precisa de `GH_PAT`).
- `oeste/facebook.py` — no mesmo workflow, publica o carrossel na Página do Facebook
  (`FACEBOOK_PAGE_TOKEN`, `FACEBOOK_PAGE_ID`; sem eles só avisa). Registro em `data/facebook.json`.
- `oeste/tiktok.py` — posta o vídeo do dia no TikTok (@oesteempauta4) no workflow `video.yml`
  (`TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`, `TIKTOK_REFRESH_TOKEN`; sem eles só avisa). Conexão e perfil
  em `docs/tiktok.md`. Não colocar o TikTok no site (`redes.tiktok`) antes de os vídeos estarem saindo.
- `.github/workflows/` — coleta a cada 2h, rascunho diário via Pull Request (o dono aprova com Merge),
  publicação na Cloudflare Pages (https://oesteempauta.com, também em https://oeste-em-pauta.pages.dev). O `publicar.yml` (GitHub Pages) ficou só com disparo manual.

## Comandos (Windows, na raiz do projeto)
```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt pytest
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m oeste.collect
.venv\Scripts\python -m oeste.build
```
Atalho: `testar.bat` faz tudo e salva a saída em `resultado-teste.log`.

## Regras do projeto (não quebrar)
- Nada é publicado sem aprovação humana: NÃO gerar/commitar arquivos em `conteudo/posts/`
  fora do fluxo de Pull Request. Se rodar `oeste.draft` localmente para testar, apague o post gerado.
- Nunca republicar texto completo das fontes: os dados coletados guardam só título, trecho curto
  (≤400 caracteres) e link.
- Matérias próprias (`oeste/materia.py`, desde 06/12/2026): SÓ de fontes oficiais (prefeituras, câmaras,
  órgãos públicos). Jornais (`jornal: true` em `config/sources.yaml`) nunca viram matéria, só resumo curto
  com link. O texto da página oficial é lido na hora e NÃO é guardado; o Gemini escreve com palavras
  próprias e a matéria é descartada se tiver número que não está na fonte ou 12+ palavras seguidas
  copiadas. Ficam em `conteudo/materias/AAAA-MM-DD-*.md`, entram no mesmo Pull Request do resumo e viram
  `/noticias/<slug>.html` no site, sempre com "Com informações de <fonte>" e o link do original.
- Jornais regionais só alimentam a editoria Eventos (`so_editorias: [eventos]`); o resto vem de fontes oficiais.
- Respeitar robots.txt (regra mais específica vence, ver `oeste/robots.py`).
- Links nos posts vêm dos dados coletados, nunca da IA.
- O site NÃO publica notícias policiais: `collect.py` descarta o que `classify.py` marca como "policial".
  Não recriar a editoria Segurança sem pedido do editor. Nunca nomes de vítimas ou menores.
- Nunca colocar chaves de IA (Gemini, Groq) em arquivo; usar a variável de ambiente / secret do GitHub.
- Não contornar proteções anti-robô (captcha) de sites: fonte assim fica desligada.

## Próximo passo esperado
Rodar a primeira coleta real e ajustar `config/sources.yaml` para fontes que vierem com erro ou
"0 lidas" (padrão de link das prefeituras pode mudar). Depois publicar no GitHub (repositório
`wellingtonpereiragodoi/oeste-em-pauta`) e configurar secret, permissões de Actions e Pages
conforme o README.
