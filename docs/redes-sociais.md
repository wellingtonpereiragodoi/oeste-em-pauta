# Integração com redes sociais — onde preencher

Tudo é gerado pelo `python -m oeste.build`. Depois de mudar o `config/site.yaml`, basta fazer commit:
a Cloudflare Pages gera o site de novo.

## 1. Perfis oficiais → `config/site.yaml`, bloco `redes:`
| Campo | O que colocar | Exemplo |
|---|---|---|
| `instagram` | usuário, sem @ | `oesteempauta` |
| `tiktok` | usuário, sem @ | `oesteempauta` |
| `facebook` | nome da página (ou o link completo) | `oesteempauta` |
| `youtube` | identificador com @ (ou o link completo) | `@oesteempauta` |
| `whatsapp_canal` | link completo do canal | `https://whatsapp.com/channel/XXXX` |
| `x` | usuário do X, sem @ (opcional) | `oesteempauta` |

Cada rede preenchida aparece automaticamente em: ícones do cabeçalho e do menu do celular, rodapé,
box "Siga o Oeste em Pauta" no fim de cada resumo, bloco "Siga" da home, página `/links`,
seção "Na Rede" e no `sameAs` do JSON-LD (que ajuda o Google a ligar o site aos perfis).

## 2. Vídeos curtos da home → `videos:`
Cole o link do Reels, TikTok ou YouTube Shorts (até 6). O player só carrega quando o leitor toca.
Para Reels e TikTok, uma `capa` (imagem vertical em `static/videos/`) deixa o cartão mais bonito.

## 3. Métricas → variáveis de ambiente na Cloudflare Pages
Cloudflare → Workers & Pages → oeste-em-pauta → Settings → Variables and Secrets (Production):
| Variável | Onde achar | Formato |
|---|---|---|
| `GA4_ID` | Google Analytics → Admin → Fluxos de dados → ID da métrica | `G-XXXXXXXXXX` |
| `META_PIXEL_ID` | Meta Events Manager → Fontes de dados → ID do Pixel | só números |
| `TIKTOK_PIXEL_ID` | TikTok Ads Manager → Ferramentas → Eventos → Web | letras maiúsculas e números |

Depois de salvar, refaça o deploy (Deployments → Retry). Sem variável, o script não é carregado.
Também dá para colocar no bloco `metricas:` do `config/site.yaml`, mas a variável vence.

Eventos enviados (static/social.js):
- `share` (GA4) / `Compartilhar` (Meta) / `ClickButton` (TikTok) — com `method`: whatsapp, copiar_link, nativo, facebook.
- `seguir_rede` / `SeguirRede` / `ClickButton` — com `rede` e `local` (cabecalho, rodape, fim_da_materia, links…).
- `link_bio` — cliques dentro da página `/links`; `video_play` — toque num vídeo da home.

## 4. Link na bio
Use um endereço por rede, para o Analytics separar a origem:
- Instagram: `https://oesteempauta.com/links?utm_source=instagram&utm_medium=bio`
- TikTok: `https://oesteempauta.com/links?utm_source=tiktok&utm_medium=bio`
- Facebook: `https://oesteempauta.com/links?utm_source=facebook&utm_medium=bio`
- YouTube: `https://oesteempauta.com/links?utm_source=youtube&utm_medium=bio`

A página repassa esses parâmetros para os links internos. `/redes` redireciona para `/links`.

## 5. Feed para automação
`https://oesteempauta.com/rss.xml` (o antigo `/feed.xml` continua igual). Traz título, resumo,
editorias e cidades (`<category>`), imagem 1200×630 e o texto do resumo. Serve para Meta Business
Suite, Buffer, IFTTT/Zapier e ferramentas de newsletter.

## Imagem de compartilhamento por resumo (opcional)
No cabeçalho do post, `imagem: static/og/2026-11-28.jpg` (1200×630). Sem isso, usa `static/marca/og-padrao.jpg`.

## Atenção (LGPD)
Meta Pixel e TikTok Pixel usam cookies de publicidade. Antes de ativá-los, o ideal é ter um aviso de
cookies com opção de recusar e mencionar isso na página Sobre.

## Publicação automática no Instagram
Quando o Pull Request do resumo do dia recebe **Merge**, o workflow `Publicar no Instagram`:
1. gera as imagens do carrossel (1080×1350) a partir de `rascunhos/AAAA-MM-DD/instagram.md`;
2. salva em `static/instagram/AAAA-MM-DD/` e espera a Cloudflare colocá-las no ar;
3. publica o carrossel com a legenda do rascunho e anota o ID em `data/instagram.json` (não posta duas vezes).

Para corrigir um slide ou a legenda, edite o `instagram.md` no próprio Pull Request antes do Merge.
Para repostar ou postar um dia específico: Actions → Publicar no Instagram → Run workflow → informe o dia.

Secrets usados: `INSTAGRAM_ACCESS_TOKEN`, `INSTAGRAM_USER_ID`.

**Token recomendado: o da Página, que não vence.** Siga os passos do Facebook abaixo, mas no passo 2
marque também `instagram_basic` e `instagram_content_publish`. O `access_token` da Página que sai do
`me/accounts` serve para os dois: cole o mesmo valor em `FACEBOOK_PAGE_TOKEN` e em
`INSTAGRAM_ACCESS_TOKEN`. Teste com Actions → Renovar token do Instagram → Run workflow: deve dizer
"Token da Página: válido e não vence".

`Renovar token do Instagram` roda nos dias 1 e 15. Com token de Login do Instagram (começa com `IG`)
ele renova por mais 60 dias e grava no secret (precisa do `GH_PAT`: GitHub → Settings → Developer
settings → Fine-grained tokens, só este repositório, permissão *Secrets: Read and write*). Com token
de Login do Facebook (começa com `EAA`) ele só confere: se for o da Página, está tudo certo; se for um
token de usuário que vence, avisa e falha quando faltar 15 dias ou menos.

## Publicação automática na Página do Facebook
O mesmo workflow `Publicar no Instagram`, logo depois do Instagram, publica o carrossel na Página
**Oeste em Pauta SP** como um post com várias fotos e a mesma legenda (`oeste/facebook.py`). O ID do
post fica em `data/facebook.json` (não posta duas vezes). O compartilhamento automático do Instagram
para o Facebook não serve aqui: a Meta não repassa posts feitos pela API.

Secrets usados: `FACEBOOK_PAGE_TOKEN` e `FACEBOOK_PAGE_ID`. Sem eles, o passo só avisa e o Instagram
continua normal. Como conseguir:
1. developers.facebook.com → Meus apps → o app que já publica no Instagram → Ferramentas →
   **Explorador da Graph API**.
2. Em "Usuário ou Página", escolha **Obter token de acesso da Página** e marque `pages_show_list`,
   `pages_read_engagement` e `pages_manage_posts`. Autorize para a Página Oeste em Pauta SP.
3. Copie o token e cole em **Ferramentas → Depurador de token de acesso → Estender token de acesso**
   (vira um token de longa duração). Rode `me/accounts` no Explorador com esse token: o `access_token`
   da Página que aparece ali **não vence**, e o `id` é o `FACEBOOK_PAGE_ID`.
4. GitHub → Settings → Secrets and variables → Actions → crie `FACEBOOK_PAGE_TOKEN` e `FACEBOOK_PAGE_ID`.
5. Teste: Actions → Publicar no Instagram → Run workflow → informe um dia que já saiu no Instagram.
   Ele pula o Instagram e posta só no Facebook.
