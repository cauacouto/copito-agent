// Mascotes como SVG inline (spec, secao 4.1): os arquivos do design ficam em front/copito-assets/.
// Os "-animado" trazem as animacoes CSS dentro do proprio SVG, inclusive o caso de movimento
// reduzido (pulam para a pose final). Se o animado faltar, usa o parado; se faltar tambem, um
// Copito provisorio simples. So um SVG de cada pose por vez na tela: os estilos internos valem
// para a pagina inteira.

const PASTA = "copito-assets";
const ARQUIVOS = { // [animado, parado]
  embaixadinha: ["copito-embaixadinha-animado.svg", "copito-parado.svg"],
  procurando: ["copito-procurando-animado.svg", "copito-procurando.svg"],
  esperando: ["copito-esperando-animado.svg", "copito-esperando.svg"],
  apito: ["apito-limite-animado.svg", "apito-limite.svg"],
};

const ROTULOS = {
  embaixadinha: "O Copito faz embaixadinhas e segura a bola debaixo do braço",
  procurando: "O Copito está folheando o livro das Copas procurando a resposta",
  esperando: "O Copito espera a próxima pergunta, com a bola debaixo do braço",
  apito: "Um apito com cara de árbitro mostra o cartão amarelo: o limite de hoje acabou",
};

export const movimentoReduzido = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

// ---------- provisorio (so ate os arquivos do Doop chegarem) ----------
const CABECA = `
  <circle cx="60" cy="52" r="30" fill="#a86a3c" stroke="#3b2414" stroke-width="3"/>
  <path d="M38 40c14 8 30 8 44 0M34 58c17 7 35 7 52 0M60 22v60" stroke="#6e4426" stroke-width="2" fill="none"/>
  <path d="M30 36c4-16 56-16 60 0z" fill="#6e4426" stroke="#3b2414" stroke-width="3"/>
  <path d="M86 34l14 3-14 4z" fill="#6e4426" stroke="#3b2414" stroke-width="2"/>
  <circle cx="49" cy="52" r="8" fill="#fff" stroke="#0b120e" stroke-width="3"/>
  <circle cx="71" cy="52" r="8" fill="#fff" stroke="#0b120e" stroke-width="3"/>
  <path d="M57 52h6" stroke="#0b120e" stroke-width="3"/>
  <circle cx="50" cy="53" r="3" fill="#0b120e"/><circle cx="72" cy="53" r="3" fill="#0b120e"/>
  <path d="M52 66c5 4 11 4 16 0" stroke="#0b120e" stroke-width="3" fill="none" stroke-linecap="round"/>`;
const CORPO = `
  <rect x="40" y="82" width="40" height="40" rx="6" fill="#f3f7f2" stroke="#0b120e" stroke-width="3"/>
  <path d="M50 84v36M60 84v36M70 84v36" stroke="#0f6b3a" stroke-width="5"/>
  <path d="M42 82h36" stroke="#e8b100" stroke-width="6"/>
  <circle cx="36" cy="108" r="6" fill="#e8b100" stroke="#0b120e" stroke-width="2"/>
  <circle cx="84" cy="108" r="6" fill="#e8b100" stroke="#0b120e" stroke-width="2"/>`;
const PROVISORIOS = {
  embaixadinha: `<svg viewBox="0 0 120 130"><style>.pv-b{animation:pv-sobe .9s ease-in-out 4}@keyframes pv-sobe{50%{transform:translateY(-30px)}}@media (prefers-reduced-motion:reduce){.pv-b{animation:none}}</style>${CORPO}${CABECA}<circle class="pv-b" cx="92" cy="118" r="8" fill="#f3f7f2" stroke="#0b120e" stroke-width="2"/></svg>`,
  procurando: `<svg viewBox="0 0 120 130"><style>.pv-p{transform-origin:60px 112px;animation:pv-folha .42s linear infinite}@keyframes pv-folha{50%{transform:scaleX(0)}100%{transform:scaleX(-1)}}@media (prefers-reduced-motion:reduce){.pv-p{animation:none}}</style>${CORPO}${CABECA}<rect x="30" y="100" width="60" height="24" rx="3" fill="#6e4426"/><path class="pv-p" d="M60 102h26v20H60z" fill="#fffaf0" stroke="#0b120e"/><path d="M34 102h26v20H34z" fill="#fffaf0" stroke="#0b120e"/></svg>`,
  esperando: `<svg viewBox="0 0 120 130"><style>.pv-e{transform-origin:60px 120px;animation:pv-resp 3.2s ease-in-out infinite}@keyframes pv-resp{50%{transform:scale(1.015,.985)}}@media (prefers-reduced-motion:reduce){.pv-e{animation:none}}</style><g class="pv-e">${CORPO}${CABECA}</g><rect x="92" y="8" width="24" height="20" rx="5" fill="#0b120e"/><text x="104" y="23" text-anchor="middle" font-size="14" font-weight="700" fill="#e8b100">?</text></svg>`,
  apito: `<svg viewBox="0 0 120 120"><style>.pv-a{animation:pv-flut 3s ease-in-out infinite}@keyframes pv-flut{50%{transform:translateY(-5px)}}@media (prefers-reduced-motion:reduce){.pv-a{animation:none}}</style><g class="pv-a"><circle cx="54" cy="64" r="34" fill="#f3f7f2" stroke="#0b120e" stroke-width="3"/><rect x="74" y="34" width="34" height="16" rx="5" fill="#dde4dd" stroke="#0b120e" stroke-width="3"/><path d="M40 56l8 3M68 56l-8 3" stroke="#0b120e" stroke-width="3" stroke-linecap="round"/><circle cx="54" cy="78" r="5" fill="#0b120e"/><rect x="88" y="66" width="18" height="24" rx="2" fill="#e8b100" stroke="#0b120e" stroke-width="2"/></g></svg>`,
};
export const AVATAR_PROVISORIO = "data:image/svg+xml," + encodeURIComponent(
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="28 16 76 70">${CABECA}</svg>`);

// ---------- carregamento ----------
const cache = new Map();

const baixar = (arquivo) => fetch(`${PASTA}/${arquivo}`)
  .then((r) => (r.ok ? r.text() : Promise.reject(new Error(r.status))))
  .then((texto) => (texto.includes("<svg") ? texto : Promise.reject(new Error("nao e svg"))));

function svgDe(nome) {
  if (!cache.has(nome)) {
    const [animado, parado] = ARQUIVOS[nome];
    cache.set(nome, baixar(animado).catch(() => baixar(parado)).catch(() => PROVISORIOS[nome]));
  }
  return cache.get(nome);
}

// Cria o mascote inline. Cada chamada insere o SVG de novo: a animacao comeca do inicio.
export function mascote(nome) {
  const el = document.createElement("div");
  el.className = `mascote mascote-${nome}`;
  el.setAttribute("role", "img");
  el.setAttribute("aria-label", ROTULOS[nome]);
  svgDe(nome).then((svg) => {
    el.innerHTML = svg;
    const raiz = el.querySelector("svg");
    if (raiz) {
      raiz.setAttribute("aria-hidden", "true");
      raiz.removeAttribute("width");
      raiz.removeAttribute("height");
    }
  });
  return el;
}

// Avatar (so a cabeca, sem animacao): <img>, porque aparece varias vezes na tela.
export function srcAvatar(img) {
  img.src = `${PASTA}/copito-avatar.svg`;
  img.addEventListener("error", () => { img.src = AVATAR_PROVISORIO; }, { once: true });
  return img;
}
