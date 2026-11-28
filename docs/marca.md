# Manual de marca — resumo para o projeto

Fonte: *Manual de Marca e Briefing — Oeste em Pauta* (nov/2026). Arquivos da marca em `static/marca/`.

## Arquivos
| Arquivo | Uso |
|---|---|
| `static/marca/simbolo.svg` | Símbolo (pin + radar) do cabeçalho, ao lado do nome em texto |
| `static/marca/icone.svg` | Ícone quadrado, fundo azul-marinho (avatar, favicon) |
| `static/marca/icone-512.png`, `icone-192.png` | Foto de perfil (Instagram, WhatsApp, YouTube) e ícone do app |
| `static/marca/apple-touch-icon.png` | 180×180, atalho no iPhone |
| `static/marca/favicon.ico` | Favicon (16/32/48 px) |
| `static/marca/og-padrao.jpg` | Imagem padrão de compartilhamento (Open Graph, 1200×630) |

O nome "Oeste em Pauta" no cabeçalho é texto (Merriweather 900), não imagem: fica nítido em qualquer tela.

## Cores
| Cor | HEX | Onde |
|---|---|---|
| Azul-Marinho Profundo | `#0F223D` | Marca, barra de editorias, rodapé, selos |
| Laranja Pauta | `#E8531A` | Ponto do ícone, filete dos destaques, alertas, botões |
| Off-White Editorial | `#F8F6F2` | Fundo das páginas |
| Carvão Texto | `#18181B` | Manchetes e corpo de texto |
| Verde Utilidade | `#15803D` | Etiquetas de Empregos e Cursos gratuitos |

## Tipografia
- Títulos: **Merriweather** (700/900) — serifada editorial.
- Menu, etiquetas e texto: **Inter**.
- As fontes ficam no próprio site (`static/fontes/`), sem depender do Google Fonts.

## Formatos fixos para as redes
1. **Resumo do Dia (carrossel)** — 3 a 5 principais acontecimentos (gerado pelo rascunho diário).
2. **Radar de Empregos e Cursos** — vagas por cidade, requisitos básicos, link na bio.
3. **Plantão Oeste** — trânsito, interdições, clima, saúde e segurança; fundo `#0F223D` com tarja `#E8531A`.
4. **Agenda Cultural e Fim de Semana** — eventos gratuitos, shows e lazer.

## Redes no site
Edite `redes:` em `config/site.yaml`. O bloco "Siga" da página inicial só mostra o que estiver preenchido
(o botão do canal do WhatsApp aparece quando `whatsapp_canal` tiver o link).
