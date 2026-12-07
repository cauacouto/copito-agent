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

export function textoParaHtml(texto, fontes = []) {
  let html = "";
  let lista = null;
  let paragrafo = [];
  const fecharParagrafo = () => {
    if (paragrafo.length) html += `<p>${emLinha(paragrafo.join(" "), fontes)}</p>`;
    paragrafo = [];
  };
  const fecharLista = () => {
    if (lista) html += `</${lista}>`;
    lista = null;
  };
  for (const bruta of String(texto ?? "").split(/\r?\n/)) {
    const linha = bruta.replace(/^\s*#{1,6}\s+/, ""); // titulos markdown viram texto comum
    const item = linha.match(/^\s*(?:[-*•]|(\d+)[.)])\s+(.*)$/);
    if (item) {
      fecharParagrafo();
      const tipo = item[1] ? "ol" : "ul";
      if (lista !== tipo) {
        fecharLista();
        html += `<${tipo}>`;
        lista = tipo;
      }
      html += `<li>${emLinha(item[2], fontes)}</li>`;
    } else if (!linha.trim()) {
      fecharParagrafo();
      fecharLista();
    } else {
      fecharLista();
      paragrafo.push(linha.trim());
    }
  }
  fecharParagrafo();
  fecharLista();
  return html;
}

// Texto puro, para o leitor de tela anunciar a resposta.
export const textoPuro = (texto) => String(texto ?? "").replace(/\*\*|\[\d+(?:\s*,\s*\d+)*\]/g, "").trim();
