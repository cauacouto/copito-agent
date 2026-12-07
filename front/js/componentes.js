// Componentes da spec (secao 4), como funcoes que devolvem elementos do DOM.
import { srcAvatar } from "./mascotes.js";

// h("div", {class: "x", onclick: fn}, filho1, "texto", ...)
export function h(tag, atributos = {}, ...filhos) {
  const el = document.createElement(tag);
  for (const [nome, valor] of Object.entries(atributos)) {
    if (valor === false || valor == null) continue;
    if (nome.startsWith("on")) el.addEventListener(nome.slice(2), valor);
    else if (nome === "html") el.innerHTML = valor;
    else el.setAttribute(nome, valor === true ? "" : valor);
  }
  for (const filho of filhos.flat()) {
    if (filho != null && filho !== false) el.append(filho instanceof Node ? filho : String(filho));
  }
  return el;
}

// ["Canadá", "Estados Unidos", "México"] -> "Canadá, Estados Unidos e México"
export function formatarSede(paises = []) {
  if (paises.length < 2) return paises.join("");
  return `${paises.slice(0, -1).join(", ")} e ${paises.at(-1)}`;
}

export const HistoryItem = ({ titulo, ativa, aoClicar }) =>
  h("li", {}, h("button", { type: "button", "aria-current": ativa ? "true" : "false", title: titulo, onclick: aoClicar }, titulo));

export const CupItem = ({ ano, campea, sede, atual }) =>
  h("li", { class: `copa${atual ? " atual" : ""}` },
    h("span", { class: "ponto", "aria-hidden": "true" }),
    h("span", { class: "ano" }, ano),
    h("span", {},
      campea ? h("span", { class: "campea" }, campea) : null,
      h("span", { class: "sede" }, `Sede: ${formatarSede(sede)}`)));

export const SuggestionChip = (texto, aoClicar) =>
  h("button", { type: "button", class: "chip", onclick: () => aoClicar(texto) }, texto);

export const StarterCard = ({ title, hint }, aoClicar) =>
  h("button", { type: "button", class: "inicial", onclick: () => aoClicar(title) },
    h("strong", {}, title), h("span", {}, hint));

export function MascotAvatar(size = "md") {
  return srcAvatar(h("img", { class: `avatar-copito${size === "sm" ? " sm" : ""}`, alt: "", width: 36, height: 36 }));
}

// Placar eletronico de uma final. Os campos vem da API (calculos.dados_final), nao do texto do modelo.
export function Scoreboard(final) {
  const [golsCampea, golsVice] = final.placar;
  const titulo = final.tem_final ? `Final da Copa de ${final.ano}` : `Jogo decisivo da Copa de ${final.ano}`;
  let rodape;
  if (final.penaltis) rodape = `${final.campea} venceu nos pênaltis por ${final.penaltis[0]} a ${final.penaltis[1]}`;
  else if (final.prorrogacao) rodape = `Na prorrogação, em ${final.estadio}`;
  else rodape = final.tem_final ? `Em ${final.estadio}` : `Quadrangular final, em ${final.estadio}`;
  const fato = (rotulo, valor) => h("div", { class: "fato" }, h("span", {}, rotulo), h("strong", {}, valor));
  return h("figure", { class: "placar", "aria-label": `${titulo}: ${final.campea} ${golsCampea} a ${golsVice} ${final.vice}` },
    h("div", { class: "cabeca" }, h("span", {}, titulo), final.sede?.length ? h("span", {}, `Sede: ${formatarSede(final.sede)}`) : null),
    h("div", { class: "jogo" },
      h("span", { class: "time vencedor" }, final.campea),
      h("span", { class: "numeros" }, golsCampea, h("span", { class: "x" }, "×"), golsVice),
      h("span", { class: "time" }, final.vice)),
    h("p", { class: "rodape-placar" }, rodape),
    h("div", { class: "fatos" },
      fato("Campeão", final.campea),
      fato("Título nº", `${final.titulo_numero}º`),
      fato("Edição", `${final.edicao}ª Copa`)));
}

// Ranking de titulos em barras (calculos.dados_ranking).
export function Ranking(ranking) {
  const maximo = Math.max(...ranking.itens.map((i) => i.titulos));
  return h("figure", { class: "ranking", "aria-label": "Títulos mundiais por seleção" },
    h("div", { class: "cabeca" },
      h("span", {}, `Títulos mundiais, ${ranking.periodo[0]}–${ranking.periodo[1]}`),
      h("span", {}, `${ranking.total_copas} Copas`)),
    h("ol", {}, ranking.itens.map((item) =>
      h("li", { title: item.anos.join(", ") },
        h("span", { class: "nome" }, item.selecao),
        h("span", { class: "barra", style: `width:${(100 * item.titulos) / maximo}%` }),
        h("span", { class: "total" }, item.titulos)))),
    ranking.nota ? h("figcaption", { class: "nota" }, ranking.nota) : null);
}
