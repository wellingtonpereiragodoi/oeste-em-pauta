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

## 6. Publicação automática no Instagram e no Facebook
Depois do **Merge** do resumo do dia, o workflow **Publicar nas redes** (`.github/workflows/redes.yml`)
posta o carrossel do `rascunhos/AAAA-MM-DD/instagram.md` no Instagram e na Página do Facebook.
Nada vai para as redes sem passar pela aprovação do Pull Request.

Como funciona:
- O `oeste.build` desenha os slides (1080×1350, cores da marca) em
  `https://oesteempauta.com/social/AAAA-MM-DD/slide-01.jpg`… (últimos 3 resumos).
  Dá para ver como ficaram antes de aprovar, no link de prévia da Cloudflare do Pull Request.
- O `oeste.meta` espera essas imagens estarem no ar e publica pela API da Meta:
  carrossel + legenda no Instagram; post com as mesmas fotos + legenda + link do resumo no Facebook.
- `data/social/publicados.json` registra o que já foi postado: o mesmo dia nunca sai duas vezes.
  Resumo com mais de 2 dias não é publicado; editar um resumo antigo não reposta.

**Fica desligado** até você fazer a configuração abaixo (uma vez só).

### Passo a passo
1. **Instagram profissional:** no app, Perfil → ☰ → *Tipo de conta e ferramentas* → *Mudar para conta profissional*.
2. **Página do Facebook:** crie a Página "Oeste em Pauta SP" (se não existir) e ligue o Instagram a ela
   (Página → Configurações → *Contas vinculadas* → Instagram). Preencha `facebook:` no `config/site.yaml`.
3. **App da Meta:** em developers.facebook.com → *Meus apps* → *Criar app* (tipo Empresa), com os
   casos de uso de gerenciar a Página e de publicar no Instagram. Para os posts ficarem visíveis a todos,
   o app precisa estar no modo **Ao vivo** (pede uma URL de política de privacidade).
4. **Token:** no *Graph API Explorer*, escolha o app, gere um token de usuário com as permissões
   `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`, `instagram_basic`,
   `instagram_content_publish` e `business_management`. No *Access Token Debugger*, clique em
   *Extend Access Token* (longa duração). Com esse token, `GET /me/accounts` devolve a Página com o
   **token da Página** (não expira) e o **ID da Página**.
5. **ID do Instagram:** `GET /{id-da-pagina}?fields=instagram_business_account` → o `id` que vier.
6. **GitHub** → *Settings → Secrets and variables → Actions*:
   - *Secrets*: `META_TOKEN` (token da Página), `IG_USER_ID`, `FB_PAGE_ID`.
   - *Variables*: `REDES_AUTOMATICAS` = `sim` (liga a publicação depois do Merge).
     Opcional: `GRAPH_VERSAO` (ex.: `v23.0`) se a Meta aposentar a versão padrão.
7. **Teste:** *Actions → Publicar nas redes → Run workflow* com "Só testar" marcado (não publica nada).
   Depois rode sem marcar para publicar o resumo mais recente.

Para desligar: apague a variável `REDES_AUTOMATICAS` (ou troque para `nao`).
Se o token parar de funcionar (senha trocada, permissão removida), o workflow falha com a mensagem
da Meta e o GitHub avisa por e-mail; gere um token novo (passo 4) e atualize o secret.
