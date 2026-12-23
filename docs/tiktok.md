# TikTok — @oesteempauta4

O vídeo do resumo do dia já sai no Instagram (Reels) e no Facebook sozinho, depois do Merge do resumo.
O mesmo workflow ("Vídeo curto do dia") agora também posta no TikTok, assim que a conta for conectada.

> O TikTok **ainda não aparece no site** (topo e rodapé), a pedido do Wellington: só entra em
> `config/site.yaml → redes.tiktok` depois que os vídeos estiverem saindo no perfil.

## 1. Perfil (identidade visual igual à do site, Instagram e Facebook)

| Campo | O que colocar |
|---|---|
| Foto | `docs/tiktok-foto-perfil.png` (marca do site, 1080×1080, fundo branco) |
| Nome | `Oeste em Pauta SP` |
| Bio (até 80 caracteres) | `Notícias da Região Oeste da Grande SP 📍 Resumo do dia em 1 minuto` |
| Site | `https://oesteempauta.com/links?utm_source=tiktok&utm_medium=bio` |

No app: Perfil → **Editar perfil**. O campo "Site" só aparece em **conta comercial**
(Configurações → Conta → **Mudar para Conta Comercial**, categoria "Mídia e notícias"); a conta comercial
também libera estatísticas.

## 2. Criar o app de postagem (uma vez, no computador)

1. Entre em <https://developers.tiktok.com> com a conta **@oesteempauta4** → **Manage apps** → **Connect an app**.
2. Nome: `Oeste em Pauta SP`. Ícone: `static/marca/icone-512.png`. Categoria: News.
   Termos: `https://oesteempauta.com/termos.html` · Privacidade: `https://oesteempauta.com/privacidade.html`.
3. Em **Products**, adicione **Login Kit** e **Content Posting API** (ligue **Direct Post**).
4. Em **Scopes**, marque `user.info.basic` e `video.publish`.
5. Em Login Kit → **Redirect URI** (Web): `https://oesteempauta.com/links.html`.
6. Copie **Client key** e **Client secret** e grave no GitHub (Settings → Secrets and variables → Actions →
   New repository secret) como `TIKTOK_CLIENT_KEY` e `TIKTOK_CLIENT_SECRET`.
7. Clique em **Submit for review**. Enquanto o TikTok não aprovar (auditoria, alguns dias), a API só
   posta vídeo **privado** (só você vê) — serve para testar.

## 3. Conectar a conta (uma vez)

1. GitHub → aba **Actions** → **Conectar TikTok** → *Run workflow* com o campo vazio.
2. Abra o link que aparece no log (logado no TikTok @oesteempauta4) e autorize.
3. O navegador vai para `oesteempauta.com/links.html?code=...`. Copie o **endereço inteiro**.
4. Rode **Conectar TikTok** de novo colando o endereço no campo (o código vence em poucos minutos).
   O workflow grava o secret `TIKTOK_REFRESH_TOKEN` (precisa do `GH_PAT`, o mesmo do Instagram).

## 4. Depois da aprovação do TikTok

GitHub → Settings → Secrets and variables → Actions → aba **Variables** → `TIKTOK_PRIVACIDADE` =
`PUBLIC_TO_EVERYONE`. A partir daí o vídeo do dia sai público. Sem a variável, sai privado (`SELF_ONLY`).

Quando os vídeos estiverem saindo, preencha `tiktok: oesteempauta4` em `config/site.yaml` para o ícone
aparecer no site.

## Como funciona
- `oeste/tiktok.py` — renova o acesso, envia o mesmo `resumo-do-dia.mp4` e a mesma legenda do Reels,
  espera o TikTok processar e anota em `data/reels.json → tiktok` (nunca posta o mesmo dia duas vezes).
- Sem os secrets `TIKTOK_*`, o passo só avisa e o resto (Instagram, Facebook) segue normal.
- Se o TikTok mandar um refresh token novo, o workflow atualiza o secret sozinho (com o `GH_PAT`).
- Para repostar um dia: Actions → **Vídeo curto do dia** → *Run workflow* com "postar" marcado.
