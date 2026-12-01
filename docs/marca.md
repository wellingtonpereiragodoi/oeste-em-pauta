# Manual de marca — resumo para o projeto

Marca atual: **Oeste em Pauta SP**, estética "Jornalismo Contemporâneo & Urbano" (rebranding de dez/2026,
substitui o azul-marinho + laranja do manual de nov/2026). Arquivos da marca em `static/marca/`.

## Arquivos
| Arquivo | Uso |
|---|---|
| `static/marca/simbolo.svg` | Símbolo (mapa de SP em coral + pin grafite + ondas) do cabeçalho, ao lado do nome em texto |
| `static/marca/simbolo-negativo.svg` | Mesmo símbolo para fundo escuro (banner) |
| `static/marca/icone.svg` | Ícone quadrado, fundo branco (avatar, ícone do app, rodapé) |
| `static/marca/favicon.svg` | Favicon simplificado (mapa + pin, sem ondas) |
| `static/marca/icone-512.png`, `icone-192.png` | Foto de perfil (Instagram, WhatsApp, YouTube) e ícone do app |
| `static/marca/apple-touch-icon.png` | 180×180, atalho no iPhone |
| `static/marca/favicon.ico` | Favicon (16/32/48 px) |
| `static/marca/og-padrao.jpg` | Imagem padrão de compartilhamento (Open Graph, 1200×630) |

O nome no cabeçalho é texto (Merriweather 900), não imagem: "Oeste em Pauta" em grafite `#181A1F` e "SP" em coral `#E63946`.

## Cores
| Cor | HEX | Onde |
|---|---|---|
| Grafite / Chumbo Profundo | `#181A1F` | Barra de editorias, banner, rodapé, texto principal |
| Grafite secundário | `#24272E` | Gradientes e hover escuro |
| Vermelho Coral | `#E63946` | Botões, "SP" do logo, indicadores ativos, filetes |
| Coral hover | `#C92A37` | Hover dos botões e links |
| Cinza Gelo | `#F4F5F7` | Fundo das páginas |
| Branco | `#FFFFFF` | Cards e cabeçalho |
| Texto secundário | `#5A606D` | Metadados |
| Bordas | `#E2E8F0` | Bordas sutis de cards e pílulas |

Etiquetas das editorias (texto / fundo): Política `#B91C1C`/`#FEE2E2`, Empregos `#1D4ED8`/`#DBEAFE`,
Cursos gratuitos `#15803D`/`#DCFCE7`, Eventos `#BE185D`/`#FCE7F3`, Geral `#475569`/`#F1F5F9`.

## Tipografia
- Títulos: **Merriweather** (700/900) — serifada editorial.
- Menu, etiquetas e texto: **Inter**.
- As fontes ficam no próprio site (`static/fontes/`), sem depender do Google Fonts.

## Formatos fixos para as redes
1. **Resumo do Dia (carrossel)** — 3 a 5 principais acontecimentos (gerado pelo rascunho diário).
2. **Radar de Empregos e Cursos** — vagas por cidade, requisitos básicos, link na bio.
3. **Plantão Oeste** — trânsito, interdições, clima, saúde e serviços; fundo `#181A1F` com tarja `#E63946`.
4. **Agenda Cultural e Fim de Semana** — eventos gratuitos, shows e lazer.

## Redes no site
Tudo sai de um só lugar: `redes:` em `config/site.yaml` (código em `oeste/social.py`). O que estiver
vazio some do site. Ver o guia completo em `docs/redes-sociais.md`.
