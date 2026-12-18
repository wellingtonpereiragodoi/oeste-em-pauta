/* Oeste em Pauta — compartilhamento, captação de seguidores e eventos de métricas.
   Sem dependências; carregado com defer. Funciona mesmo sem GA4/Meta Pixel/TikTok Pixel configurados. */
(function () {
  "use strict";

  /* ---------- métricas: um evento vai para todas as ferramentas ativas ---------- */
  function rastrear(nome, dados) {
    dados = dados || {};
    try { if (typeof window.gtag === "function") window.gtag("event", nome, dados); } catch (e) {}
    try {
      if (typeof window.fbq === "function") {
        window.fbq("trackCustom", nome === "share" ? "Compartilhar" : nome === "seguir_rede" ? "SeguirRede" : nome, dados);
      }
    } catch (e) {}
    try {
      if (window.ttq && typeof window.ttq.track === "function") {
        window.ttq.track("ClickButton", {
          content_id: dados.item_id || dados.rede || nome,
          content_type: "product", // exigido pelo TikTok; o detalhe vai em description
          description: nome + ":" + (dados.method || dados.rede || dados.item_id || "")
        });
      }
    } catch (e) {}
  }
  window.oepRastrear = rastrear;

  function dadosDoElemento(el) {
    var nome = el.getAttribute("data-evento");
    if (nome === "share") {
      return [nome, { method: el.getAttribute("data-metodo"), content_type: el.getAttribute("data-tipo") || "resumo",
                      item_id: el.getAttribute("data-item") }];
    }
    if (nome === "seguir_rede") {
      return [nome, { rede: el.getAttribute("data-rede"), local: el.getAttribute("data-local") }];
    }
    return [nome, { item_id: el.getAttribute("data-item"), rede: el.getAttribute("data-rede") || undefined }];
  }

  document.addEventListener("click", function (ev) {
    var el = ev.target.closest && ev.target.closest("[data-evento]");
    // botões de copiar/compartilhar nativo disparam o evento só quando a ação dá certo
    if (!el || el.hasAttribute("data-copiar") || el.hasAttribute("data-compartilhar-nativo") || el.hasAttribute("data-instagram")) return;
    var d = dadosDoElemento(el);
    rastrear(d[0], d[1]);
  });

  /* ---------- aviso curto ao lado dos botões ---------- */
  function avisar(botao, texto) {
    var barra = botao.closest(".partilha");
    var alvo = barra && barra.querySelector(".compartilhar-aviso");
    if (!alvo && barra) {
      alvo = document.createElement("span");
      alvo.className = "compartilhar-aviso";
      alvo.setAttribute("role", "status");
      barra.appendChild(alvo);
    }
    if (!alvo) return;
    alvo.textContent = texto;
    alvo.classList.add("visivel");
    clearTimeout(alvo._t);
    alvo._t = setTimeout(function () { alvo.classList.remove("visivel"); }, 3200);
  }

  /* ---------- copiar link ---------- */
  function copiar(texto) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(texto);
    return new Promise(function (ok, erro) {
      var t = document.createElement("textarea");
      t.value = texto; t.setAttribute("readonly", ""); t.style.position = "fixed"; t.style.opacity = "0";
      document.body.appendChild(t); t.select();
      try { document.execCommand("copy") ? ok() : erro(); } catch (e) { erro(e); }
      document.body.removeChild(t);
    });
  }

  document.querySelectorAll("[data-copiar]").forEach(function (b) {
    b.hidden = false;
    b.addEventListener("click", function () {
      copiar(b.getAttribute("data-url")).then(function () {
        b.classList.add("ok");
        avisar(b, "Link copiado! É só colar no Instagram, TikTok ou onde quiser.");
        setTimeout(function () { b.classList.remove("ok"); }, 2000);
        var d = dadosDoElemento(b); rastrear(d[0], d[1]);
      }, function () { avisar(b, "Não deu para copiar. Segure o dedo no endereço do navegador."); });
    });
  });

  /* ---------- Web Share API (gaveta nativa do Android/iOS) ---------- */
  if (navigator.share) {
    document.querySelectorAll("[data-compartilhar-nativo]").forEach(function (b) {
      b.hidden = false;
      b.addEventListener("click", function () {
        var dados = { title: b.getAttribute("data-titulo"), url: b.getAttribute("data-url") };
        var texto = b.getAttribute("data-texto");
        if (texto) dados.text = texto;
        navigator.share(dados).then(function () {
          var d = dadosDoElemento(b); rastrear(d[0], d[1]);
        }).catch(function () { /* leitor fechou a gaveta */ });
      });
    });
    document.documentElement.classList.add("tem-share-nativo");
  }

  /* ---------- "+": mostra/esconde as outras redes ---------- */
  document.querySelectorAll("[data-abrir-redes]").forEach(function (b) {
    var extras = b.nextElementSibling;
    if (!extras) return;
    b.hidden = false;
    b.addEventListener("click", function () {
      var abrir = extras.hidden;
      extras.hidden = !abrir;
      b.setAttribute("aria-expanded", abrir ? "true" : "false");
      b.setAttribute("aria-label", abrir ? "Fechar as outras redes" : "Mais redes para compartilhar");
      b.title = abrir ? "Fechar" : "Mais redes";
    });
  });

  /* ---------- Instagram: não existe link de compartilhar pela web ----------
     Celular com menu de compartilhar do sistema: abre esse menu com o link (o Instagram recebe
     o link já com a prévia). Sem esse menu: copia o link e abre o app do Instagram no Direct,
     sem passar pelo menu do aparelho. Android usa intent:// (se o app não estiver instalado,
     cai no instagram.com); iPhone usa instagram:// e, se nada abrir, vai para o instagram.com.
     Computador: copia o link e o próprio link abre o Instagram numa aba nova. */
  var ua = navigator.userAgent || "";
  var android = /android/i.test(ua);
  var ios = /iphone|ipad|ipod/i.test(ua) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  var IG_WEB = "https://www.instagram.com/direct/inbox/";
  function abrirAppInstagram() {
    if (android) {
      location.href = "intent://instagram.com/direct/inbox/#Intent;scheme=https;package=com.instagram.android;" +
        "S.browser_fallback_url=" + encodeURIComponent(IG_WEB) + ";end";
      return;
    }
    var saiu = false;
    function marcar() { if (document.hidden) saiu = true; }
    document.addEventListener("visibilitychange", marcar);
    location.href = "instagram://direct-inbox";
    setTimeout(function () {
      document.removeEventListener("visibilitychange", marcar);
      if (!saiu && !document.hidden) location.href = IG_WEB;
    }, 1600);
  }
  document.querySelectorAll("[data-instagram]").forEach(function (a) {
    a.addEventListener("click", function (ev) {
      var d = dadosDoElemento(a);
      rastrear(d[0], d[1]);
      var celular = android || ios;
      // celular com menu de compartilhar do sistema: o link vai junto para o Instagram (Direct
      // ou Story) já com a prévia (imagem, título e endereço); o leitor só escolhe o Instagram
      if (celular && navigator.share) {
        ev.preventDefault();
        var dados = { title: a.getAttribute("data-titulo"), url: a.getAttribute("data-url") };
        var texto = a.getAttribute("data-texto");
        if (texto) dados.text = texto;
        navigator.share(dados).catch(function () { /* leitor fechou a gaveta */ });
        return;
      }
      if (celular) ev.preventDefault();
      copiar(a.getAttribute("data-url")).then(function () {
        avisar(a, celular ? "Link copiado! Abrindo o Instagram: é só colar no Direct ou no Story."
                          : "Link copiado! Cole no Direct, no Story ou na bio do Instagram.");
      }, function () {}).then(function () {
        if (celular) setTimeout(abrirAppInstagram, 500);
      });
    });
  });

  /* ---------- vídeos curtos: carrega o player só no toque (fachada leve) ---------- */
  document.querySelectorAll("[data-video] [data-embed]").forEach(function (a) {
    a.addEventListener("click", function (ev) {
      if (ev.ctrlKey || ev.metaKey || ev.shiftKey) return; // abrir em nova aba continua funcionando
      ev.preventDefault();
      var f = document.createElement("iframe");
      f.src = a.getAttribute("data-embed");
      f.title = a.getAttribute("aria-label") || "Vídeo";
      f.allow = "autoplay; encrypted-media; picture-in-picture; clipboard-write";
      f.allowFullscreen = true;
      f.loading = "lazy";
      f.setAttribute("referrerpolicy", "strict-origin-when-cross-origin");
      a.parentNode.replaceChild(f, a);
    });
  });

  /* ---------- resumo do dia em vídeo (capa): toca ali mesmo, sem sair da página ---------- */
  document.querySelectorAll("[data-video-resumo] .vr-fachada").forEach(function (a) {
    a.addEventListener("click", function (ev) {
      if (ev.ctrlKey || ev.metaKey || ev.shiftKey) return;
      ev.preventDefault();
      var v = document.createElement("video");
      var img = a.querySelector("img");
      v.src = a.getAttribute("href");
      if (img) v.poster = img.getAttribute("src");
      v.controls = true;
      v.playsInline = true;
      v.setAttribute("playsinline", "");
      v.preload = "auto";
      v.className = "vr-video";
      v.setAttribute("aria-label", a.getAttribute("aria-label") || "Resumo do dia em vídeo");
      var secao = a.closest("[data-video-resumo]");
      secao.classList.add("vr-tocando");
      a.parentNode.replaceChild(v, a);
      // no fim do vídeo, os botões de seguir (logo abaixo) ganham destaque e entram na tela
      v.addEventListener("ended", function () {
        secao.classList.add("vr-fim");
        var bot = secao.querySelector(".vr-seguir");
        if (bot && bot.scrollIntoView) bot.scrollIntoView({ behavior: "smooth", block: "nearest" });
      });
      v.addEventListener("play", function () { secao.classList.remove("vr-fim"); });
      var tocar = v.play();
      if (tocar && tocar.catch) tocar.catch(function () {});
    });
  });

  /* ---------- /links: repassa utm_* recebidos para os links internos ---------- */
  if (document.body && document.body.hasAttribute("data-preservar-utm")) {
    var recebidos = new URLSearchParams(location.search), utm = [];
    recebidos.forEach(function (v, k) { if (/^utm_/.test(k)) utm.push([k, v]); });
    if (utm.length) {
      document.querySelectorAll("a[href]").forEach(function (a) {
        var url;
        try { url = new URL(a.getAttribute("href"), location.href); } catch (e) { return; }
        if (url.origin !== location.origin) return;
        utm.forEach(function (p) { if (!url.searchParams.has(p[0])) url.searchParams.set(p[0], p[1]); });
        a.href = url.toString();
      });
    }
  }
  /* ---------- banner da home: carrossel (troca a cada 6 s, pausa ao passar o mouse/focar) ---------- */
  var carrossel = document.querySelector("[data-carrossel]");
  if (carrossel) {
    var trilho = carrossel.querySelector("[data-trilho]");
    var slides = Array.prototype.slice.call(trilho.children);
    var controles = carrossel.querySelector("[data-controles]");
    var pontos = carrossel.querySelector("[data-pontos]");
    var botaoPausa = carrossel.querySelector("[data-pausa]");
    var atual = 0, timer = null, pausadoPeloLeitor = false, emFoco = false, sobre = false;
    var semMovimento = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    slides.forEach(function (sl, i) {
      sl.setAttribute("aria-label", (i + 1) + " de " + slides.length + ": " + sl.getAttribute("aria-label"));
      var b = document.createElement("button");
      b.type = "button";
      b.setAttribute("aria-label", "Ir para o slide " + (i + 1) + ": " + sl.getAttribute("aria-label").split(": ").slice(1).join(": "));
      b.addEventListener("click", function () { irPara(i); reiniciar(); });
      pontos.appendChild(b);
    });
    var botoesPonto = pontos.querySelectorAll("button");

    function marcar(i) {
      atual = i;
      botoesPonto.forEach(function (b, j) { b.setAttribute("aria-current", j === i ? "true" : "false"); });
      slides.forEach(function (sl, j) { sl.setAttribute("aria-hidden", j === i ? "false" : "true"); sl.inert = j !== i; });
    }
    function irPara(i) {
      i = (i + slides.length) % slides.length;
      trilho.scrollTo({ left: slides[i].offsetLeft, behavior: semMovimento ? "auto" : "smooth" });
      marcar(i);
    }
    function parar() { clearInterval(timer); timer = null; }
    function rodar() {
      parar();
      if (pausadoPeloLeitor || emFoco || sobre || slides.length < 2) return;
      timer = setInterval(function () { irPara(atual + 1); }, 6000);
    }
    function reiniciar() { rodar(); }
    function atualizarLive() { trilho.setAttribute("aria-live", timer ? "off" : "polite"); }

    // rolagem com o dedo: descobre o slide visível
    var espera;
    trilho.addEventListener("scroll", function () {
      clearTimeout(espera);
      espera = setTimeout(function () {
        var i = Math.round(trilho.scrollLeft / trilho.clientWidth);
        if (i !== atual && slides[i]) { marcar(i); rodar(); }
      }, 120);
    }, { passive: true });

    carrossel.querySelector("[data-anterior]").addEventListener("click", function () { irPara(atual - 1); rodar(); });
    carrossel.querySelector("[data-proximo]").addEventListener("click", function () { irPara(atual + 1); rodar(); });
    botaoPausa.addEventListener("click", function () {
      pausadoPeloLeitor = !pausadoPeloLeitor;
      botaoPausa.setAttribute("aria-pressed", pausadoPeloLeitor ? "true" : "false");
      botaoPausa.setAttribute("aria-label", pausadoPeloLeitor ? "Continuar o carrossel" : "Pausar o carrossel");
      rodar(); atualizarLive();
    });
    carrossel.addEventListener("mouseenter", function () { sobre = true; parar(); });
    carrossel.addEventListener("mouseleave", function () { sobre = false; rodar(); });
    carrossel.addEventListener("focusin", function () { emFoco = true; parar(); atualizarLive(); });
    carrossel.addEventListener("focusout", function (ev) {
      if (!carrossel.contains(ev.relatedTarget)) { emFoco = false; rodar(); atualizarLive(); }
    });
    document.addEventListener("visibilitychange", function () { document.hidden ? parar() : rodar(); });

    botaoPausa.setAttribute("aria-pressed", "false");
    if (semMovimento) { pausadoPeloLeitor = true; botaoPausa.setAttribute("aria-pressed", "true"); botaoPausa.setAttribute("aria-label", "Continuar o carrossel"); }
    controles.hidden = slides.length < 2;
    marcar(0); rodar(); atualizarLive();
  }

  /* ---------- "Instalar o app" (PWA): Android/Chrome abre o pedido nativo; iPhone recebe instruções ---------- */
  var pedidoInstalar = null;
  window.addEventListener("beforeinstallprompt", function (ev) { ev.preventDefault(); pedidoInstalar = ev; });
  var instalado = (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches) || navigator.standalone;
  document.querySelectorAll("[data-instalar]").forEach(function (b) {
    var bloco = b.closest("[data-instalar-bloco]");
    var dica = bloco && bloco.querySelector("[data-instalar-dica]");
    if (instalado) {
      b.hidden = true;
      if (dica) { dica.hidden = false; dica.textContent = "Você já está usando o app. Obrigado!"; }
      return;
    }
    b.addEventListener("click", function () {
      if (pedidoInstalar) {
        pedidoInstalar.prompt();
        pedidoInstalar.userChoice.then(function (r) { if (r.outcome === "accepted") rastrear("instalar_app", { local: "rodape" }); });
        pedidoInstalar = null;
        return;
      }
      if (!dica) return;
      var ios = /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
      dica.textContent = ios
        ? "No iPhone: toque em Compartilhar (o quadrado com a seta) e depois em “Adicionar à Tela de Início”."
        : "No menu do navegador (⋮), toque em “Instalar app” ou “Adicionar à tela inicial”.";
      dica.hidden = false;
    });
  });
  /* ---------- Agenda da semana: filtro por cidade (começa na "minha cidade", se o leitor escolheu uma) ---------- */
  var filtroAgenda = document.querySelector("[data-agenda-filtro]");
  if (filtroAgenda) {
    var selAgenda = filtroAgenda.querySelector("[data-agenda-cidade]");
    var aplicarAgenda = function () {
      var cidade = selAgenda.value;
      document.querySelectorAll("[data-agenda-secao]").forEach(function (secao) {
        var algum = false;
        secao.querySelectorAll(".card").forEach(function (c) {
          var ok = !cidade || (c.getAttribute("data-cidades") || "").split("|").indexOf(cidade) >= 0;
          c.hidden = !ok; if (ok) algum = true;
        });
        secao.hidden = !algum;
        var vazio = secao.nextElementSibling;
        if (vazio && vazio.hasAttribute("data-agenda-vazio")) vazio.hidden = algum;
      });
    };
    try {
      var salva = JSON.parse(localStorage.getItem("oep_minha_cidade") || "null");
      if (salva) {
        var opcao = selAgenda.querySelector('option[data-slug="' + salva.slug + '"]');
        if (opcao) selAgenda.value = opcao.value;
      }
    } catch (e) {}
    selAgenda.addEventListener("change", function () {
      rastrear("agenda_filtro", { item_id: selAgenda.value || "todas" });
      aplicarAgenda();
    });
    document.querySelectorAll("[data-agenda-todas]").forEach(function (a) {
      a.addEventListener("click", function (ev) { ev.preventDefault(); selAgenda.value = ""; aplicarAgenda(); });
    });
    filtroAgenda.hidden = false;
    aplicarAgenda();
  }
  /* ---------- "Minha cidade": a escolha fica só neste navegador (localStorage) ---------- */
  var CHAVE_CIDADE = "oep_minha_cidade";
  function lerCidade() { try { return JSON.parse(localStorage.getItem(CHAVE_CIDADE) || "null"); } catch (e) { return null; } }
  function gravarCidade(c) { try { c ? localStorage.setItem(CHAVE_CIDADE, JSON.stringify(c)) : localStorage.removeItem(CHAVE_CIDADE); } catch (e) {} }

  var blocoMc = document.querySelector("[data-minha-cidade]");
  if (blocoMc) {
    var dica = blocoMc.querySelector("[data-mc-dica]");
    var mostrar = blocoMc.querySelector("[data-mc-bloco]");
    var lista = blocoMc.querySelector("[data-mc-itens]");
    var botoesCidade = document.querySelectorAll(".filtro-itens [data-cidade]");
    var dados = null;
    var carregar = function () {
      if (dados) return Promise.resolve(dados);
      return fetch("minha-cidade.json", { cache: "no-cache" }).then(function (r) { return r.json(); }).then(function (d) { dados = d; return d; });
    };
    var marcarFiltro = function (slugCidade) {
      botoesCidade.forEach(function (a) {
        var ativo = a.getAttribute("data-cidade") === slugCidade;
        a.classList.toggle("ativo", ativo);
        if (ativo) {
          a.setAttribute("aria-pressed", "true");
          // no celular a faixa de cidades rola de lado: deixa a cidade escolhida à vista
          a.parentNode.scrollLeft = Math.max(0, a.offsetLeft - a.parentNode.offsetLeft - 24);
        } else a.removeAttribute("aria-pressed");
      });
    };
    var desenhar = function (escolhida) {
      if (!escolhida) { mostrar.hidden = true; dica.hidden = false; marcarFiltro(null); return; }
      carregar().then(function (d) {
        var info = d[escolhida.slug];
        if (!info) { gravarCidade(null); desenhar(null); return; }
        blocoMc.querySelectorAll("[data-mc-nome]").forEach(function (s) { s.textContent = info.nome; });
        var link = blocoMc.querySelector("[data-mc-link]");
        link.href = "cidade/" + escolhida.slug + ".html";
        link.setAttribute("data-item", escolhida.slug);
        lista.textContent = "";
        if (!info.itens.length) {
          var vazio = document.createElement("li");
          vazio.className = "vazio";
          vazio.textContent = "Ainda não há notícias de " + info.nome + " nos resumos publicados.";
          lista.appendChild(vazio);
        }
        info.itens.forEach(function (n) {
          var li = document.createElement("li");
          li.className = "ed-" + n.es;
          var a = document.createElement("a");
          a.href = "posts/" + n.p + ".html";
          a.setAttribute("data-evento", "minha_cidade_clique");
          a.setAttribute("data-item", escolhida.slug);
          var meta = document.createElement("small");
          var ed = document.createElement("b");
          ed.textContent = n.e;
          meta.appendChild(ed);
          meta.appendChild(document.createTextNode(n.d));
          var titulo = document.createElement("strong");
          titulo.textContent = n.t;
          a.appendChild(meta); a.appendChild(titulo);
          li.appendChild(a); lista.appendChild(li);
        });
        dica.hidden = true; mostrar.hidden = false;
        marcarFiltro(escolhida.slug);
      }).catch(function () { window.location.href = "cidade/" + escolhida.slug + ".html"; });
    };
    // os botões "Sua cidade" da capa viram a escolha: tocar mostra as notícias aqui mesmo;
    // tocar de novo na mesma cidade (ou em "Ver todas as cidades") desfaz
    botoesCidade.forEach(function (a) {
      a.addEventListener("click", function (ev) {
        ev.preventDefault();
        var slugCidade = a.getAttribute("data-cidade");
        if ((lerCidade() || {}).slug === slugCidade) {
          gravarCidade(null); desenhar(null);
          rastrear("minha_cidade_remover", { item_id: slugCidade, local: "capa" });
          return;
        }
        var escolhida = { slug: slugCidade, nome: a.textContent.trim() };
        gravarCidade(escolhida);
        rastrear("minha_cidade_salvar", { item_id: slugCidade, local: "capa" });
        desenhar(escolhida);
      });
    });
    blocoMc.querySelector("[data-mc-trocar]").addEventListener("click", function () {
      rastrear("minha_cidade_trocar", { item_id: (lerCidade() || {}).slug });
      gravarCidade(null); desenhar(null);
    });
    desenhar(lerCidade());
  }

  document.querySelectorAll("[data-mc-salvar]").forEach(function (b) {
    var cidade = { slug: b.getAttribute("data-mc-salvar"), nome: b.getAttribute("data-mc-salvar-nome") };
    var rotulo = b.querySelector("span");
    var atualizar = function () {
      var salva = (lerCidade() || {}).slug === cidade.slug;
      b.setAttribute("aria-pressed", salva ? "true" : "false");
      rotulo.textContent = salva ? cidade.nome + " é a sua cidade (toque para remover)" : "Salvar " + cidade.nome + " como minha cidade";
    };
    b.hidden = false;
    atualizar();
    b.addEventListener("click", function () {
      var salva = (lerCidade() || {}).slug === cidade.slug;
      gravarCidade(salva ? null : cidade);
      rastrear(salva ? "minha_cidade_remover" : "minha_cidade_salvar", { item_id: cidade.slug, local: "pagina_cidade" });
      atualizar();
    });
  });
})();
