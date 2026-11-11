/*
 * ZelaH8 — fila local de envios da tela do zelador (T17 — RF09, RNF03).
 *
 * Problema: no alojamento a rede cai com frequência. Se o zelador tocar em
 * "Concluir" sem conexão, a ação não pode se perder nem ser registrada duas
 * vezes quando a rede voltar.
 *
 * Como funciona:
 *  1. Todo formulário marcado com data-offline é interceptado. A ação vai
 *     primeiro para uma fila no localStorage do celular, com uma chave única
 *     (UUID): a chave de idempotência.
 *  2. A fila é enviada em ordem, por fetch, assim que houver rede: na hora,
 *     ao carregar a página, no evento "online" e a cada 30 segundos.
 *  3. O servidor grava a chave junto com a ação (ExecucaoIdempotente). Se a
 *     resposta se perder e a fila reenviar, a ação não é aplicada de novo.
 *  4. Um item só sai da fila com resposta definitiva: sucesso (2xx) ou
 *     recusa por regra de negócio (4xx em JSON, por exemplo OS já concluída).
 *     Sem rede, sessão expirada ou erro do servidor, ele fica para depois.
 *
 * Atributos dos formulários:
 *   data-offline          ativa a fila neste formulário;
 *   data-unico            ação que só faz sentido uma vez (concluir): o
 *                         botão fica desativado enquanto o envio está na fila;
 *   data-confirmar="..."  pergunta de confirmação antes de enfileirar;
 *   data-texto-pendente   texto do botão enquanto o envio aguarda a rede.
 *
 * Sem JavaScript, os mesmos formulários funcionam como POST comum.
 */
(function () {
  "use strict";

  var usuario = document.body.getAttribute("data-usuario");
  if (!usuario || !window.localStorage || !window.fetch || !window.URLSearchParams) {
    return; // navegador antigo: os formulários seguem como POST comum
  }

  var CHAVE_FILA = "zelah8:fila:" + usuario; // uma fila por usuário no mesmo celular
  var CHAVE_MENSAGENS = "zelah8:mensagens"; // mensagens a mostrar depois de recarregar
  var INTERVALO_MS = 30000;

  // ---------------------------------------------------------------- fila --
  function lerFila() {
    try {
      return JSON.parse(localStorage.getItem(CHAVE_FILA)) || [];
    } catch (erro) {
      return [];
    }
  }

  function gravarFila(fila) {
    try {
      localStorage.setItem(CHAVE_FILA, JSON.stringify(fila));
    } catch (erro) {
      // armazenamento cheio ou bloqueado: o envio direto ainda funciona
    }
    atualizarAviso();
  }

  function removerDaFila(chave) {
    gravarFila(lerFila().filter(function (item) {
      return item.campos.chave !== chave;
    }));
  }

  // ---------------------------------------------------------- utilitários --
  function novaChave() {
    if (window.crypto && window.crypto.randomUUID) {
      return window.crypto.randomUUID();
    }
    // Reserva para navegadores sem randomUUID: UUID versão 4 (RFC 4122).
    var bytes = new Uint8Array(16);
    window.crypto.getRandomValues(bytes);
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    var hex = Array.prototype.map.call(bytes, function (b) {
      return ("0" + b.toString(16)).slice(-2);
    }).join("");
    return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
  }

  function lerCookie(nome) {
    var achado = document.cookie.match(new RegExp("(?:^|; )" + nome + "=([^;]*)"));
    return achado ? decodeURIComponent(achado[1]) : "";
  }

  // --------------------------------------------------------------- avisos --
  function mostrarMensagem(texto, tipo) {
    var lista = document.querySelector("ul.mensagens");
    if (!lista) {
      lista = document.createElement("ul");
      lista.className = "mensagens";
      var conteudo = document.querySelector("main.conteudo");
      if (!conteudo) return;
      conteudo.insertBefore(lista, conteudo.firstChild);
    }
    var item = document.createElement("li");
    item.className = "mensagem mensagem--" + (tipo || "info");
    item.setAttribute("role", "status");
    item.textContent = texto;
    lista.appendChild(item);
  }

  // Mensagens que sobrevivem ao recarregamento feito depois do envio.
  function guardarMensagem(texto, tipo) {
    try {
      var guardadas = JSON.parse(sessionStorage.getItem(CHAVE_MENSAGENS)) || [];
      guardadas.push({ texto: texto, tipo: tipo });
      sessionStorage.setItem(CHAVE_MENSAGENS, JSON.stringify(guardadas));
    } catch (erro) {
      mostrarMensagem(texto, tipo);
    }
  }

  function exibirMensagensGuardadas() {
    try {
      var guardadas = JSON.parse(sessionStorage.getItem(CHAVE_MENSAGENS)) || [];
      sessionStorage.removeItem(CHAVE_MENSAGENS);
      guardadas.forEach(function (m) { mostrarMensagem(m.texto, m.tipo); });
    } catch (erro) {
      // sem sessionStorage: nada a exibir
    }
  }

  function atualizarAviso() {
    var aviso = document.getElementById("fila-aviso");
    if (!aviso) return;
    var total = lerFila().length;
    aviso.hidden = total === 0;
    aviso.textContent = total === 1
      ? "1 envio salvo no celular: será enviado quando a conexão voltar."
      : total + " envios salvos no celular: serão enviados quando a conexão voltar.";
  }

  // Formulários de ação única com envio na fila aparecem como "salvo".
  function marcarPendentes() {
    var urls = lerFila().map(function (item) { return item.url; });
    var formularios = document.querySelectorAll("form[data-offline][data-unico]");
    Array.prototype.forEach.call(formularios, function (form) {
      if (urls.indexOf(form.action) < 0) return;
      form.classList.add("form--pendente");
      var botao = form.querySelector("button");
      if (botao) {
        botao.disabled = true;
        botao.textContent = form.getAttribute("data-texto-pendente") || "Salvo no celular, aguardando conexão";
      }
    });
  }

  // ---------------------------------------------------------------- envio --
  // Resultado: "ok" (sai da fila), "descartar" (recusado: sai da fila com
  // aviso) ou "manter" (tentar de novo depois).
  function enviarItem(item) {
    return window.fetch(item.url, {
      method: "POST",
      body: new URLSearchParams(item.campos),
      credentials: "same-origin",
      redirect: "manual", // um redirecionamento aqui seria a página de login
      headers: {
        "Accept": "application/json",
        // O token CSRF é lido agora, e não quando a ação entrou na fila:
        // depois de um novo login o token antigo deixa de valer.
        "X-CSRFToken": lerCookie("csrftoken")
      }
    }).then(function (resposta) {
      var ehJson = (resposta.headers.get("Content-Type") || "").indexOf("application/json") === 0;
      if (resposta.type === "opaqueredirect" || resposta.status === 401) {
        return { tipo: "manter", aviso: "Entre de novo no sistema para enviar o que ficou salvo no celular." };
      }
      if (ehJson) {
        return resposta.json().then(function (dados) {
          if (resposta.ok && dados.ok) return { tipo: "ok", mensagem: dados.mensagem };
          if (resposta.status >= 500) return { tipo: "manter" };
          return { tipo: "descartar", erro: dados.erro || "A ação foi recusada pelo sistema." };
        });
      }
      if (resposta.status === 404) {
        return { tipo: "descartar", erro: "A OS não foi encontrada ou não está mais atribuída a você." };
      }
      if (resposta.status === 403) {
        return { tipo: "manter", aviso: "Recarregue a página para enviar o que ficou salvo no celular." };
      }
      return { tipo: "manter" };
    }, function () {
      return { tipo: "manter" }; // sem rede
    });
  }

  var enviando = false;

  // Devolve uma promessa: true se algum item teve resposta definitiva, false
  // se nada foi enviado e null se já havia um envio em andamento (o item novo
  // será pego por ele, pois a fila é relida a cada passo).
  function enviarPendentes() {
    if (enviando) return Promise.resolve(null);
    if (!navigator.onLine || !lerFila().length) return Promise.resolve(false);
    enviando = true;
    var houveResposta = false;

    function proximo() {
      var fila = lerFila();
      if (!fila.length) return Promise.resolve();
      var item = fila[0]; // em ordem: a conclusão vem depois do material registrado antes dela
      return enviarItem(item).then(function (resultado) {
        if (resultado.tipo === "manter") {
          if (resultado.aviso) mostrarMensagem(resultado.aviso, "error");
          return; // para aqui e tenta tudo de novo na próxima rodada
        }
        removerDaFila(item.campos.chave);
        houveResposta = true;
        if (resultado.tipo === "ok") {
          guardarMensagem(resultado.mensagem, "success");
        } else {
          guardarMensagem(resultado.erro, "error");
        }
        return proximo();
      });
    }

    return proximo().then(function () {
      enviando = false;
      if (houveResposta) {
        window.location.reload(); // mostra o estado atualizado pelo servidor
      }
      return houveResposta;
    }, function () {
      enviando = false;
      return false;
    });
  }

  // ------------------------------------------------- interceptar os envios --
  document.addEventListener("submit", function (evento) {
    var form = evento.target;
    if (!form.matches || !form.matches("form[data-offline]")) return;
    evento.preventDefault();

    var pergunta = form.getAttribute("data-confirmar");
    if (pergunta && !window.confirm(pergunta)) return;

    var dados = new FormData(form);
    dados.delete("csrfmiddlewaretoken"); // vai no cabeçalho, lido na hora do envio
    var campos = {};
    dados.forEach(function (valor, nome) { campos[nome] = valor; });
    if (!campos.chave) campos.chave = novaChave();

    var fila = lerFila();
    fila.push({ url: form.action, campos: campos, criadoEm: new Date().toISOString() });
    gravarFila(fila);

    // Um próximo envio deste mesmo formulário é outra ação: outra chave.
    if (!form.hasAttribute("data-unico")) form.reset();
    var campoChave = form.querySelector('input[name="chave"]');
    if (campoChave) campoChave.value = novaChave();
    marcarPendentes();

    var avisoSemRede = "Sem conexão: a ação ficou salva no celular e será enviada quando a rede voltar.";
    if (!navigator.onLine) {
      mostrarMensagem(avisoSemRede, "info");
      return;
    }
    enviarPendentes().then(function (resultado) {
      if (resultado === null) return; // outro envio em andamento cuidará deste item
      var aindaNaFila = lerFila().some(function (item) { return item.campos.chave === campos.chave; });
      if (aindaNaFila) mostrarMensagem(avisoSemRede, "info"); // a rede "existe", mas não respondeu
    });
  });

  // ---------------------------------------------------------------- início --
  exibirMensagensGuardadas();
  atualizarAviso();
  marcarPendentes();
  window.addEventListener("online", enviarPendentes);
  window.setInterval(enviarPendentes, INTERVALO_MS);
  enviarPendentes();

  // Expõe o essencial para os testes de sistema (Playwright) e depuração.
  window.zelah8Fila = { ler: lerFila, enviar: enviarPendentes };
})();
