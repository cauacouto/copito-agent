// Texto do modelo -> HTML seguro. So o basico de markdown que as respostas usam:
// paragrafos, listas (- * 1.), **negrito**, *italico* e citacoes [1] / [1, 2].
// Tudo e escapado antes: o modelo nunca injeta HTML na pagina.

const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
export const escapar = (texto) => String(texto ?? "").replace(/[&<>"']/g, (c) => ESCAPES[c]);

function citacao(n, fontes) {
  const fonte = fontes.find((f) => String(f.n) === n);
  const titulo = fonte ? `Fonte ${n}: ${fonte.fonte}${fonte.secao ? " › " + fonte.secao : ""}` : `Fonte ${n}`;
  return `<span class="cita" title="${escapar(titulo)}">${n}</span>`;
}

function emLinha(texto, fontes) {
  return escapar(texto)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*\w])\*([^*\n]+?)\*(?![*\w])/g, "$1<em>$2</em>")
    .replace(/\[(\d+(?:\s*,\s*\d+)*)\]/g, (_, grupo) =>
      grupo.split(",").map((n) => citacao(n.trim(), fontes)).join(""));
}

const SO_CITACOES = /^(\s*\[\d+(?:\s*,\s*\d+)*\]\s*)+[.]?$/;
const ITEM_CURTO = 48; // lista em duas colunas so com itens curtos (ex.: "2010: Espanha 1 × 0 Holanda")

export function textoParaHtml(texto, fontes = []) {
  // 1) separa em blocos: paragrafos e listas
  const blocos = [];
  let atual = null;
  for (const bruta of String(texto ?? "").split(/\r?\n/)) {
    const linha = bruta.replace(/^\s*#{1,6}\s+/, ""); // titulos markdown viram texto comum
    const item = linha.match(/^\s*(?:[-*•]|(\d+)[.)])\s+(.*)$/);
    if (item) {
      const tipo = item[1] ? "ol" : "ul";
      if (atual?.tipo !== tipo) blocos.push((atual = { tipo, itens: [] }));
      atual.itens.push(item[2].trim());
    } else if (!linha.trim()) {
      atual = null;
    } else {
      if (atual?.tipo !== "p") blocos.push((atual = { tipo: "p", linhas: [] }));
      atual.linhas.push(linha.trim());
    }
  }
  // 2) uma citacao sozinha numa linha ("[1]" depois de uma lista) gruda no fim do bloco anterior
  const juntos = [];
  for (const bloco of blocos) {
    const texto = bloco.tipo === "p" ? bloco.linhas.join(" ") : null;
    const anterior = juntos.at(-1);
    if (texto && SO_CITACOES.test(texto) && anterior) {
      if (anterior.tipo === "p") anterior.linhas.push(texto);
      else anterior.itens[anterior.itens.length - 1] += " " + texto;
    } else {
      juntos.push(bloco);
    }
  }
  // 3) HTML
  return juntos.map((bloco) => {
    if (bloco.tipo === "p") return `<p>${emLinha(bloco.linhas.join(" "), fontes)}</p>`;
    const curta = bloco.itens.length > 3 && bloco.itens.every((i) => i.replace(/\[[\d,\s]+\]/g, "").length <= ITEM_CURTO);
    return `<${bloco.tipo}${curta ? ' class="curta"' : ""}>${bloco.itens.map((i) => `<li>${emLinha(i, fontes)}</li>`).join("")}</${bloco.tipo}>`;
  }).join("");
}

// Texto puro, para o leitor de tela anunciar a resposta.
export const textoPuro = (texto) => String(texto ?? "").replace(/\*\*|\[\d+(?:\s*,\s*\d+)*\]/g, "").trim();
