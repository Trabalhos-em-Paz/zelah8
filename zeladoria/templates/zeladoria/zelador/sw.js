{% load static %}/*
 * ZelaH8 — service worker da tela do zelador (T17, RNF03).
 *
 * Gerado pelo Django (views.service_worker) para usar os endereços reais dos
 * arquivos estáticos, que em produção têm um hash no nome.
 * Escopo: /zelador/. Só as páginas do zelador funcionam sem rede.
 *
 * Estratégias:
 * - páginas (navegação): rede primeiro; sem rede, a última cópia guardada;
 *   sem cópia, a página "Sem conexão";
 * - CSS, JavaScript e ícone: guardados na instalação (cache primeiro);
 * - POST não passa por aqui: os envios ficam na fila da página
 *   (fila-offline.js), que reenvia com a chave de idempotência.
 */
"use strict";

var VERSAO = "{{ versao }}";
var CACHE_ESTATICOS = "zelah8-estaticos-" + VERSAO;
var CACHE_PAGINAS = "zelah8-paginas";
var PAGINA_OFFLINE = "{% url 'offline_zelador' %}";
var PREFIXO_ESTATICOS = "{% get_static_prefix %}";
var GUARDAR_NA_INSTALACAO = [
  PAGINA_OFFLINE,{% for arquivo in arquivos %}
  "{% static arquivo %}",{% endfor %}
];

self.addEventListener("install", function (evento) {
  evento.waitUntil(
    caches.open(CACHE_ESTATICOS)
      .then(function (cache) { return cache.addAll(GUARDAR_NA_INSTALACAO); })
      .then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener("activate", function (evento) {
  // Remove os estáticos de versões anteriores.
  evento.waitUntil(
    caches.keys().then(function (nomes) {
      return Promise.all(nomes.filter(function (nome) {
        return nome.indexOf("zelah8-estaticos-") === 0 && nome !== CACHE_ESTATICOS;
      }).map(function (nome) { return caches.delete(nome); }));
    }).then(function () { return self.clients.claim(); })
  );
});

self.addEventListener("fetch", function (evento) {
  var pedido = evento.request;
  if (pedido.method !== "GET") return;
  var url = new URL(pedido.url);
  if (url.origin !== self.location.origin) return;

  if (pedido.mode === "navigate") {
    evento.respondWith(
      fetch(pedido).then(function (resposta) {
        // Guarda só páginas de verdade (não a página de login após sessão expirada).
        if (resposta.ok && !resposta.redirected) {
          var copia = resposta.clone();
          caches.open(CACHE_PAGINAS).then(function (cache) { cache.put(pedido, copia); });
        }
        return resposta;
      }).catch(function () {
        return caches.match(pedido).then(function (guardada) {
          return guardada || caches.match(PAGINA_OFFLINE);
        });
      })
    );
    return;
  }

  if (url.pathname.indexOf(PREFIXO_ESTATICOS) === 0) {
    evento.respondWith(
      caches.match(pedido).then(function (guardado) {
        return guardado || fetch(pedido).then(function (resposta) {
          if (resposta.ok) {
            var copia = resposta.clone();
            caches.open(CACHE_ESTATICOS).then(function (cache) { cache.put(pedido, copia); });
          }
          return resposta;
        });
      })
    );
  }
});
