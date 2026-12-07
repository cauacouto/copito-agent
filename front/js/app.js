// Agente da Copa: estados do chat (spec, secao 5), conversas no navegador e chamadas a API.
import { CupItem, HistoryItem, MascotAvatar, Ranking, Scoreboard, StarterCard, SuggestionChip, h } from "./componentes.js";
import { mascote, movimentoReduzido } from "./mascotes.js";
import { textoParaHtml, textoPuro } from "./texto.js";

const $ = (id) => document.getElementById(id);
const CHAVE_CONVERSAS = "copito_conversas";
const CHAVE_ATIVA = "copito_ativa";
const CHAVE_TEMA = "copito_tema";
const MAX_CONVERSAS = 20;
const TURNOS_ENVIADOS = 3; // o agente usa os ultimos 3 turnos para perguntas de continuacao

const INICIAIS = [
  { title: "Quem tem mais títulos?", hint: "Ranking das 8 seleções campeãs" },
  { title: "Me conta a final de 2026", hint: "Espanha × Argentina, na prorrogação" },
  { title: "O que foi o Maracanaço?", hint: "O jogo decisivo de 1950, no Rio" },
  { title: "Maiores artilheiros", hint: "Quem mais marcou em Copas" },
];
const SUGESTOES_PADRAO = ["Quem tem mais títulos?", "Como foi a final de 1970?", "O que foi o Maracanaço?", "Final de 2022"];
const ANOS_BUSCA = [1930, 1950, 1970, 1994, 2014, 2026];
const ICONES = {
  enviar: '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4 10h12M11 5l5 5-5 5" stroke="currentColor" stroke-width="2.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  parar: '<svg viewBox="0 0 20 20" aria-hidden="true"><rect x="6" y="6" width="8" height="8" rx="1.5" fill="currentColor"/></svg>',
  sol: '<svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="3.5" fill="none" stroke="currentColor" stroke-width="2"/><path d="M10 1.5v2.5M10 16v2.5M1.5 10H4M16 10h2.5M4 4l1.8 1.8M14.2 14.2L16 16M4 16l1.8-1.8M14.2 5.8L16 4" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
  lua: '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M16 12.5A7 7 0 0 1 7.5 4a7 7 0 1 0 8.5 8.5z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/></svg>',
};

let conversas = lerConversas();
let ativa = null;
let estado = "boasvindas"; // boasvindas | aguardando | ocioso | limite
let controlador = null; // AbortController da pergunta em andamento
let uso = null;
let relogio = null; // contagem regressiva do limite
let giroAnos = null; // "Procurando nas Copas de 1950..."

// ---------- armazenamento ----------
function lerConversas() {
  try { return JSON.parse(localStorage.getItem(CHAVE_CONVERSAS)) || []; } catch { return []; }
}
function salvarConversas() {
  try {
    const cheias = conversas.filter((c) => c.mensagens.length).slice(0, MAX_CONVERSAS);
    localStorage.setItem(CHAVE_CONVERSAS, JSON.stringify(cheias));
    if (ativa) localStorage.setItem(CHAVE_ATIVA, ativa.id);
  } catch { /* navegador sem espaco ou em modo privado: segue sem salvar */ }
}
const novoId = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now() + Math.random()));

// ---------- conversas ----------
function cancelarPergunta() {
  // Trocar de conversa no meio de uma resposta: cancela, e a resposta nao cai na conversa nova.
  if (controlador) controlador.abort();
  if (estado === "aguardando") estado = "ocioso";
}

function novaConversa() {
  cancelarPergunta();
  ativa = { id: novoId(), titulo: null, mensagens: [], atualizada: Date.now() };
  fecharMenu();
  renderizarTudo();
  $("entrada").focus();
}

function abrirConversa(id) {
  const achada = conversas.find((c) => c.id === id);
  if (!achada) return;
  cancelarPergunta();
  ativa = achada;
  fecharMenu();
  renderizarTudo();
}

function guardarAtiva() {
  ativa.atualizada = Date.now();
  conversas = [ativa, ...conversas.filter((c) => c.id !== ativa.id)];
  salvarConversas();
  renderizarHistorico();
}

// Pares pergunta/resposta ja respondidos, para perguntas de continuacao ("E em 2018?").
function historicoParaEnviar() {
  const turnos = [];
  ativa.mensagens.forEach((m, i) => {
    const seguinte = ativa.mensagens[i + 1];
    if (m.papel === "usuario" && seguinte?.papel === "copito") turnos.push({ pergunta: m.texto, resposta: seguinte.texto });
  });
  return turnos.slice(-TURNOS_ENVIADOS);
}

// ---------- desenho ----------
function renderizarTudo() {
  $("titulo").textContent = ativa.titulo || "Nova conversa";
  document.title = ativa.titulo ? `${ativa.titulo} · Agente da Copa` : "Agente da Copa";
  renderizarHistorico();
  renderizarConversa();
}

function renderizarHistorico() {
  const lista = $("conversas");
  const salvas = conversas.filter((c) => c.mensagens.length).slice(0, 8);
  lista.replaceChildren(...(salvas.length
    ? salvas.map((c) => HistoryItem({ titulo: c.titulo, ativa: c.id === ativa?.id, aoClicar: () => abrirConversa(c.id) }))
    : [h("li", { class: "vazio" }, "Suas conversas aparecem aqui.")]));
}

function renderizarConversa() {
  const coluna = $("coluna");
  pararGiroAnos();
  coluna.replaceChildren();
  if (!ativa.mensagens.length && estado !== "limite") {
    coluna.append(boasVindas());
    definirSugestoes([]);
    $("conversa").scrollTop = 0; // boas-vindas comeca do topo (no celular ela e mais alta que a tela)
    return;
  } else {
    for (const m of ativa.mensagens) coluna.append(elementoMensagem(m, false));
    coluna.append(h("div", { class: "mascote-slot", id: "slot" }));
    if (estado === "limite") mostrarLimite();
    else {
      definirEstado("ocioso");
      const ultima = [...ativa.mensagens].reverse().find((m) => m.papel === "copito");
      definirSugestoes(ultima?.sugestoes?.length ? ultima.sugestoes : SUGESTOES_PADRAO);
    }
  }
  rolarParaOFim(false);
}

function boasVindas() {
  const balao = h("p", { class: "balao", id: "balao" }, "E aí! Eu sou o ", h("b", {}, "Copito"), ". Sei tudo das 23 Copas, de 1930 a 2026.");
  return h("div", { class: "boas-vindas" },
    h("div", { class: "palco" }, mascote("embaixadinha"), balao),
    h("h2", {}, "Bora falar de Copa?"),
    h("p", {}, "Pergunte sobre finais, seleções, jogadores, artilheiros ou curiosidades."),
    h("div", { class: "iniciais" }, INICIAIS.map((c) => StarterCard(c, enviar))));
}

function elementoMensagem(m, animar = true) {
  let el;
  if (m.papel === "usuario") {
    el = h("div", { class: "mensagem usuario" }, h("div", { class: "bolha" }, m.texto), h("span", { class: "avatar-voce", "aria-hidden": "true" }, "Você"));
  } else {
    const bolha = h("div", { class: "bolha", html: textoParaHtml(m.texto, m.fontes || []) });
    for (const c of m.componentes || []) {
      if (c.tipo === "final" && c.citado) bolha.append(Scoreboard(c));
      if (c.tipo === "ranking") bolha.append(Ranking(c));
    }
    const citadas = (m.fontes || []).filter((f) => f.citada);
    if (citadas.length) {
      bolha.append(h("details", { class: "fontes" }, h("summary", {}, citadas.length === 1 ? "1 fonte" : `${citadas.length} fontes`),
        h("ol", {}, citadas.map((f) => h("li", { value: f.n },
          f.url?.startsWith("http") ? h("a", { href: f.url, target: "_blank", rel: "noopener" }, f.fonte) : f.fonte,
          f.secao ? ` › ${f.secao}` : "")))));
    }
    el = h("div", { class: "mensagem copito" }, MascotAvatar(matchMedia("(max-width: 899px)").matches ? "sm" : "md"), bolha);
  }
  if (!animar) el.style.animation = "none";
  return el;
}

function definirSugestoes(lista) {
  $("sugestoes").replaceChildren(...lista.map((t) => SuggestionChip(t, enviar)));
}

function rolarParaOFim(suave = true) {
  const area = $("conversa");
  area.scrollTo({ top: area.scrollHeight, behavior: suave && !movimentoReduzido() ? "smooth" : "auto" });
}

// ---------- estados e o "slot" do mascote (so um Copito animado por vez) ----------
function slot() {
  let el = $("slot");
  if (!el) {
    $("coluna").replaceChildren(h("div", { class: "mascote-slot", id: "slot" }));
    el = $("slot");
  }
  return el;
}

function botaoEnviar(ocupado) {
  const botao = $("enviar");
  botao.classList.toggle("parar", ocupado);
  botao.innerHTML = ocupado ? ICONES.parar : ICONES.enviar;
  botao.setAttribute("aria-label", ocupado ? "Parar resposta" : "Enviar pergunta");
}

function definirEstado(novo) {
  estado = novo;
  pararGiroAnos();
  botaoEnviar(novo === "aguardando");
  if (novo === "aguardando") {
    const ano = h("span", { class: "ano-busca" }, ANOS_BUSCA[0]);
    slot().replaceChildren(h("div", { class: "estado-procurando", role: "status", "aria-live": "polite" },
      mascote("procurando"),
      h("p", { class: "legenda" }, "Procurando nas Copas de ", ano, h("span", { class: "reticencias", "aria-hidden": "true" }, h("i", {}, "."), h("i", {}, "."), h("i", {}, ".")))));
    if (!movimentoReduzido()) {
      let i = 0;
      giroAnos = setInterval(() => { i = (i + 1) % ANOS_BUSCA.length; ano.textContent = ANOS_BUSCA[i]; }, 300);
    }
    definirSugestoes([]);
  } else if (novo === "ocioso") {
    slot().replaceChildren(h("div", { class: "estado-esperando" }, mascote("esperando"), h("p", { class: "legenda" }, "Pode mandar a próxima!")));
  }
}

function pararGiroAnos() {
  clearInterval(giroAnos);
  giroAnos = null;
}

// ---------- enviar ----------
async function enviar(texto) {
  const pergunta = String(texto ?? "").trim();
  if (pergunta.length < 3 || estado === "aguardando" || estado === "limite") return;
  $("balao")?.classList.add("sumiu");
  $("entrada").value = "";
  ajustarAltura();
  const primeira = !ativa.mensagens.length;
  if (primeira) {
    ativa.titulo = pergunta.length > 48 ? pergunta.slice(0, 46) + "…" : pergunta;
    $("titulo").textContent = ativa.titulo;
    $("coluna").replaceChildren(h("div", { class: "mascote-slot", id: "slot" }));
  }
  const historico = historicoParaEnviar();
  const minha = { papel: "usuario", texto: pergunta };
  ativa.mensagens.push(minha);
  const elMinha = elementoMensagem(minha);
  slot().before(elMinha);
  guardarAtiva();
  definirEstado("aguardando");
  rolarParaOFim();

  const conversa = ativa; // se a pessoa trocar de conversa no meio, a resposta e descartada
  controlador = new AbortController();
  try {
    const r = await fetch("api/perguntar", {
      method: "POST", headers: { "Content-Type": "application/json" }, credentials: "same-origin",
      body: JSON.stringify({ pergunta, historico }), signal: controlador.signal,
    });
    const dados = await r.json().catch(() => ({}));
    if (ativa !== conversa) return;
    if (r.status === 429 && dados.code) {
      // A pergunta que estourou o limite nao entra no historico como respondida.
      ativa.mensagens = ativa.mensagens.filter((m) => m !== minha);
      elMinha.remove();
      if (!ativa.mensagens.length) {
        ativa.titulo = null;
        $("titulo").textContent = "Nova conversa";
      }
      guardarAtiva();
      uso = dados.usage;
      entrarNoLimite(dados.code);
      return;
    }
    if (!r.ok) throw new Error(dados.detail || `Erro ${r.status}`);
    const resposta = {
      papel: "copito", texto: dados.resposta, componentes: dados.componentes, sugestoes: dados.sugestoes,
      fontes: (dados.fontes || []).map(({ n, fonte, secao, url, citada }) => ({ n, fonte, secao, url, citada })),
    };
    ativa.mensagens.push(resposta);
    guardarAtiva();
    slot().before(elementoMensagem(resposta));
    $("anuncio").textContent = textoPuro(dados.resposta);
    uso = dados.usage;
    atualizarRestante();
    definirEstado("ocioso");
    definirSugestoes(dados.sugestoes?.length ? dados.sugestoes : SUGESTOES_PADRAO);
  } catch (erro) {
    if (ativa !== conversa) return;
    if (erro.name === "AbortError") {
      definirEstado("ocioso");
      definirSugestoes(SUGESTOES_PADRAO);
    } else {
      mostrarErro(pergunta, minha, elMinha, erro.message);
    }
  } finally {
    controlador = null;
    rolarParaOFim();
  }
}

function mostrarErro(pergunta, minha, elMinha, detalhe) {
  definirEstado("ocioso");
  const bolha = h("div", { class: "mensagem copito erro", role: "alert" }, MascotAvatar(),
    h("div", { class: "bolha" },
      h("p", {}, "Não consegui falar com o Copito agora."),
      detalhe && !detalhe.startsWith("Erro") ? h("p", { class: "nota" }, detalhe) : null,
      h("button", { type: "button", onclick: () => {
        bolha.remove();
        ativa.mensagens = ativa.mensagens.filter((m) => m !== minha);
        elMinha.remove();
        enviar(pergunta);
      } }, "Tentar de novo")));
  slot().before(bolha);
  definirSugestoes(SUGESTOES_PADRAO);
}

// ---------- limite diario (spec, secao 7) ----------
function entrarNoLimite(codigo) {
  estado = "limite";
  uso = { ...uso, codigo };
  if (!ativa.mensagens.length) {
    $("coluna").replaceChildren(h("div", { class: "mascote-slot", id: "slot" }));
  }
  mostrarLimite();
}

function mostrarLimite() {
  pararGiroAnos();
  botaoEnviar(false);
  const doSite = uso?.codigo === "site_limit_reached";
  const usadas = uso?.user_requests_used ?? 0;
  const limite = uso?.user_requests_limit ?? 15;
  const pctSite = Math.round(100 * (uso?.site_used_ratio ?? 0));
  const barra = (rotulo, valor, pct, acabou) => h("div", {},
    h("div", { class: "uso-rotulo" }, h("strong", {}, rotulo), h("span", {}, valor)),
    h("div", { class: `uso-barra${acabou ? " acabou" : ""}`, role: "progressbar", "aria-valuemin": 0, "aria-valuemax": 100, "aria-valuenow": pct }, h("i", { style: `width:${pct}%` })));
  const barraPessoa = barra("Suas perguntas hoje", doSite ? `${usadas} de ${limite}` : `${usadas} de ${limite} · acabou`, Math.round((100 * usadas) / limite), !doSite);
  const barraSite = barra("Limite geral do site", doSite ? "100% · acabou" : `${pctSite}% usado`, doSite ? 100 : pctSite, doSite);
  const contador = h("strong", {}, "--:--:--");
  const cartao = h("section", { class: "cartao-limite", "aria-labelledby": "titulo-limite" },
    mascote("apito"),
    h("div", {},
      h("span", { class: "selo" }, "Fim de jogo por hoje"),
      h("h2", { id: "titulo-limite" }, doSite ? "O juiz apitou! O Copito descansa até amanhã." : "O juiz apitou! Você usou todo o limite de hoje."),
      h("p", {}, doSite
        ? "Hoje o Agente da Copa recebeu perguntas demais e atingiu o limite do site. Ele volta à meia-noite, horário de Brasília."
        : `Cada pessoa pode fazer ${limite} ${limite === 1 ? "pergunta" : "perguntas"} por dia. Suas perguntas voltam à meia-noite, horário de Brasília.`),
      h("div", { class: "barras" }, doSite ? [barraSite, barraPessoa] : [barraPessoa, barraSite]),
      h("div", { class: "acoes-limite" },
        h("div", { class: "contagem" }, h("span", {}, "Volta em"), contador),
        h("button", { type: "button", class: "botao-secundario", onclick: reverConversas }, "Rever conversas anteriores"))));
  slot().replaceChildren(cartao);
  for (const m of $("coluna").querySelectorAll(".mensagem")) m.classList.add("esmaecida");
  definirSugestoes([]);
  $("restante").hidden = true;
  bloquearCampo(true);
  definirStatus(true);
  iniciarContagem(contador);
  rolarParaOFim();
}

function iniciarContagem(contador) {
  clearInterval(relogio);
  const fim = new Date(uso?.resets_at || Date.now() + 3600e3).getTime();
  const passo = async () => {
    const falta = Math.max(0, fim - Date.now());
    const s = Math.floor(falta / 1000);
    contador.textContent = [Math.floor(s / 3600), Math.floor((s % 3600) / 60), s % 60].map((n) => String(n).padStart(2, "0")).join(":");
    if (falta === 0) {
      clearInterval(relogio);
      await carregarUso();
      if (!uso?.blocked) sairDoLimite();
    }
  };
  passo();
  relogio = setInterval(passo, 1000);
}

function sairDoLimite() {
  clearInterval(relogio);
  estado = "ocioso";
  bloquearCampo(false);
  definirStatus(false);
  renderizarConversa();
}

function bloquearCampo(bloquear) {
  const entrada = $("entrada");
  $("form").classList.toggle("bloqueado", bloquear);
  entrada.disabled = bloquear;
  $("enviar").disabled = bloquear;
  entrada.placeholder = bloquear ? "Limite de hoje atingido. Você volta a perguntar à meia-noite." : placeholderPadrao();
}

function definirStatus(limite) {
  $("status").classList.toggle("limite", limite);
  $("status-texto").textContent = limite ? "Limite de hoje atingido" : "Base atualizada até a Copa de 2026";
  $("status-celular").textContent = limite ? "Limite de hoje atingido" : "Copito online";
  $("bolinha-celular").style.background = limite ? "var(--color-gold)" : "var(--color-live)";
}

function atualizarRestante() {
  const aviso = $("restante");
  if (!uso) return;
  const resta = uso.user_requests_limit - uso.user_requests_used;
  aviso.hidden = !(resta > 0 && resta <= 3);
  aviso.textContent = resta === 1 ? "Resta 1 pergunta hoje" : `Restam ${resta} perguntas hoje`;
}

function reverConversas() {
  if (matchMedia("(max-width: 899px)").matches) abrirMenu();
  else $("conversas").querySelector("button")?.focus();
}

async function carregarUso() {
  try {
    const r = await fetch("api/uso", { credentials: "same-origin" });
    if (r.ok) {
      const dados = await r.json();
      uso = { ...dados, codigo: dados.blocked };
    }
  } catch { /* sem rede: tenta de novo na proxima pergunta */ }
}

// ---------- barra lateral, menu e tema ----------
async function carregarCopas() {
  try {
    const r = await fetch("api/copas");
    if (!r.ok) return;
    const copas = await r.json();
    const atual = Math.max(...copas.map((c) => c.ano));
    $("copas").replaceChildren(...copas.map((c) => CupItem({ ...c, atual: c.ano === atual })));
  } catch { /* a linha do tempo e um extra: sem ela o chat continua */ }
}

function abrirMenu() {
  $("lateral").classList.add("aberta");
  $("veu").hidden = false;
  $("abrir-menu").setAttribute("aria-expanded", "true");
  $("nova").focus();
}
function fecharMenu() {
  $("lateral").classList.remove("aberta");
  $("veu").hidden = true;
  $("abrir-menu").setAttribute("aria-expanded", "false");
}

function aplicarTema(tema) {
  document.documentElement.dataset.theme = tema;
  const escuro = tema === "dark";
  $("tema").innerHTML = escuro ? ICONES.sol : ICONES.lua;
  $("tema").setAttribute("aria-label", escuro ? "Trocar para o tema claro" : "Trocar para o tema escuro");
}

// ---------- campo de mensagem ----------
const placeholderPadrao = () =>
  (matchMedia("(max-width: 899px)").matches ? "Pergunte ao Copito…" : "Pergunte ao Copito sobre qualquer Copa…");

function ajustarAltura() {
  const entrada = $("entrada");
  entrada.style.height = "auto";
  entrada.style.height = `${Math.min(entrada.scrollHeight, 160)}px`;
}

function ligarEventos() {
  $("form").addEventListener("submit", (e) => {
    e.preventDefault();
    if (estado === "aguardando") controlador?.abort();
    else enviar($("entrada").value);
  });
  $("entrada").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      if (estado !== "aguardando") enviar($("entrada").value);
    }
  });
  $("entrada").addEventListener("input", () => {
    ajustarAltura();
    $("balao")?.classList.add("sumiu"); // comecou a digitar: o balao sai antes dos 6 s
  });
  $("nova").addEventListener("click", novaConversa);
  $("nova-celular").addEventListener("click", novaConversa);
  $("abrir-menu").addEventListener("click", abrirMenu);
  $("veu").addEventListener("click", fecharMenu);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") fecharMenu(); });
  $("tema").addEventListener("click", () => {
    const novo = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    localStorage.setItem(CHAVE_TEMA, novo);
    aplicarTema(novo);
  });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", (e) => {
    if (!localStorage.getItem(CHAVE_TEMA)) aplicarTema(e.matches ? "dark" : "light");
  });
}

// ---------- inicio ----------
async function iniciar() {
  aplicarTema(document.documentElement.dataset.theme);
  $("entrada").placeholder = placeholderPadrao();
  ligarEventos();
  definirEstado("boasvindas");
  const idAtiva = localStorage.getItem(CHAVE_ATIVA);
  ativa = { id: novoId(), titulo: null, mensagens: [], atualizada: Date.now() };
  renderizarTudo();
  carregarCopas();
  await carregarUso();
  if (uso?.blocked) {
    // Limite ja estourado: abre a ultima conversa (se houver) com o cartao do apito.
    const ultima = conversas.find((c) => c.id === idAtiva) || conversas[0];
    if (ultima) ativa = ultima;
    estado = "limite";
    renderizarTudo();
  } else {
    atualizarRestante();
  }
}

iniciar();
