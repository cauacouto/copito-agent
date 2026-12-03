"""Mostra, para algumas Copas, o tamanho de cada secao e o texto sobre a final."""
import json
import re
import sys
from pathlib import Path

PASTA = Path(__file__).resolve().parent.parent / "dados" / "artigos"

for chave in sys.argv[1:]:
    texto = json.loads((PASTA / f"{chave}.json").read_text(encoding="utf-8"))["texto"]
    partes = re.split(r"^(={2,6})\s*(.*?)\s*\1\s*$", texto, flags=re.M)
    print(f"\n##### {chave} | introducao: {len(partes[0].strip())} caracteres")
    for marca, titulo, corpo in zip(partes[1::3], partes[2::3], partes[3::3]):
        print(f"{'  ' * (len(marca) - 2)}{titulo} [{len(corpo.strip())}]")
        if re.fullmatch(r"(a )?final", titulo, flags=re.I) and corpo.strip():
            print("    >>>", corpo.strip()[:500])
    frases = re.split(r"(?<=[.!?])\s+", texto)
    achadas = [f.strip() for f in frases if re.search(r"\bfinal\b", f) and re.search(r"\d\s*(a|x|-|–)\s*\d", f)]
    print("Frases com 'final' e um placar:", len(achadas))
    for f in achadas[:3]:
        print("  -", f[:300])
