# -*- coding: utf-8 -*-
"""
mapa_dados.py — núcleo do Mapa (sem interface gráfica).

Tudo aqui é função pura sobre dicionários (nenhuma classe), para ser rápido,
testável sem janela e fácil de reutilizar:

  • tipos de elementos e seus campos            (TIPOS, CAMPOS)
  • geometria (área, centroide, recortes, ...)   (area_poligono, recortar_*)
  • índice espacial por grade                    (indice_*, consultar)
  • terreno procedural regenerável               (terreno_gerar, terreno_colorir)
  • população / PIB / hierarquia país→cidade→bairro  (calcular_arvore)
  • carregar / salvar o mapa                     (mapa_carregar, mapa_salvar)

Unidade do mundo: QUILÔMETROS. Eixo y cresce para baixo (como na tela).
O mapa é plano (projeção equiretangular simples): áreas e distâncias são
planas, o que é exato para regiões pequenas e uma aproximação em escala planetária.
"""
import copy
import math
import random
import time
import uuid

from PIL import Image, ImageChops, ImageFilter

import storage

VERSAO = 1
NIVEL_MAR = 96                     # valor (0-255) do terreno que separa água de terra
LADO_TERRENO = 384                 # resolução do lado maior do mapa de alturas
ALTITUDE_MAXIMA_PADRAO = 4000.0    # metros, no valor 255
FORMAS = ["Continental", "Arquipélago", "Livre"]
CATEGORIAS_AREA = ["Floresta", "Lago", "Deserto", "Montanha", "Pântano",
                   "Zona industrial", "Zona agrícola", "Parque", "Outro"]
ESTILOS_LINHA = ["Contínuo", "Tracejado", "Pontilhado"]
TIPOS_ADMIN = ("pais", "estado", "cidade", "bairro")

# ======================================================================
#  TIPOS DE ELEMENTOS
# ======================================================================

TIPOS = {
    "area":      {"familia": "poligono", "rotulo": "Área",      "icone": "▭",  "cor": "#7fb069", "zoom_min": 0.0},
    "pais":      {"familia": "poligono", "rotulo": "País",      "icone": "🏳", "cor": "#e06666", "zoom_min": 0.0},
    "estado":    {"familia": "poligono", "rotulo": "Estado",    "icone": "🏛", "cor": "#df8e45", "zoom_min": 0.0},
    "cidade":    {"familia": "poligono", "rotulo": "Cidade",    "icone": "🏙", "cor": "#f4b942", "zoom_min": 0.0},
    "bairro":    {"familia": "poligono", "rotulo": "Bairro",    "icone": "🏘", "cor": "#b58df1", "zoom_min": 0.0},
    "rio":       {"familia": "linha",    "rotulo": "Rio",       "icone": "🌊", "cor": "#4a90e2", "largura": 3, "dash": None},
    "fronteira": {"familia": "linha",    "rotulo": "Fronteira", "icone": "┅",  "cor": "#d9534f", "largura": 2, "dash": (7, 3)},
    "estrada":   {"familia": "linha",    "rotulo": "Estrada",   "icone": "🛣", "cor": "#c9b79c", "largura": 3, "dash": None},
    "trem":      {"familia": "linha",    "rotulo": "Ferrovia",  "icone": "🚆", "cor": "#f2f2f2", "largura": 3, "dash": (9, 4)},
    "caminho":   {"familia": "linha",    "rotulo": "Caminho",   "icone": "〰", "cor": "#ffd166", "largura": 2, "dash": None},
    "casa":      {"familia": "ponto",    "rotulo": "Casa",      "icone": "🏠", "cor": "#ff9f68", "zoom_min": 0.0},
    "estacao":   {"familia": "ponto",    "rotulo": "Estação",   "icone": "🚉", "cor": "#ffffff", "zoom_min": 0.0},
    "supermercado": {"familia": "ponto", "rotulo": "Supermercado", "icone": "🛒", "cor": "#78c679", "zoom_min": 0.0},
    "hospital":  {"familia": "ponto",    "rotulo": "Hospital",  "icone": "🏥", "cor": "#e57373", "zoom_min": 0.0},
    "escola":    {"familia": "ponto",    "rotulo": "Escola",    "icone": "🏫", "cor": "#64b5f6", "zoom_min": 0.0},
    "loja":      {"familia": "ponto",    "rotulo": "Loja",      "icone": "🏬", "cor": "#ba8de0", "zoom_min": 0.0},
    "posto":     {"familia": "ponto",    "rotulo": "Posto",     "icone": "⛽", "cor": "#ffd166", "zoom_min": 0.0},
    "parque":    {"familia": "ponto",    "rotulo": "Parque",    "icone": "🌳", "cor": "#66bb6a", "zoom_min": 0.0},
    "ponto":     {"familia": "ponto",    "rotulo": "Ponto",     "icone": "📍", "cor": "#ff5fa2", "zoom_min": 0.0},
}
# Ordem de desenho: de baixo para cima
ORDEM_DESENHO = ["area", "pais", "estado", "cidade", "bairro", "rio", "fronteira", "estrada",
                 "trem", "caminho", "casa", "estacao", "supermercado", "hospital", "escola", "loja", "posto", "parque", "ponto"]
MIN_PONTOS = {"ponto": 1, "linha": 2, "poligono": 3}

# Tipos apresentados no diálogo "Adicionar Ponto de Interesse".
# Cada item desta lista é um elemento pontual com área de ocupação própria.
CATEGORIAS_FERRAMENTAS = {
    "Edifícios e comércio": ["casa", "supermercado", "loja"],
    "Serviços públicos": ["hospital", "escola"],
    "Transporte": ["estacao", "trem", "estrada", "caminho", "posto"],
    "Hidrografia": ["rio"],
    "Lazer e espaços públicos": ["parque"],
    "Outros": ["ponto"],
}


def _campo(chave, rotulo, tipo="entry", padrao="", conv=None, opcoes=None, altura=None):
    return {"chave": chave, "rotulo": rotulo, "tipo": tipo, "padrao": padrao,
            "conv": conv, "opcoes": opcoes, "altura": altura}


_DESCRICAO = _campo("descricao", "Descrição:", "texto", "", altura=90)
_PIB = _campo("pib_per_capita", "PIB per capita anual (0 = herdar do território maior):",
              padrao=0.0, conv="float")
_EXTRA = _campo("populacao_extra", "Habitantes sem casa individual (somam à população):",
                padrao=0, conv="int")


def _linha(cor, largura, velocidade):
    campos = [_campo("cor", "Cor (#rrggbb):", padrao=cor, conv="cor"),
              _campo("largura", "Espessura (px):", padrao=largura, conv="int")]
    if velocidade is not None:
        campos.append(_campo("velocidade_kmh", "Velocidade de viagem (km/h):", padrao=velocidade, conv="float"))
    return campos + [_DESCRICAO]


CAMPOS = {
    "pais":   [_campo("cor", "Cor (#rrggbb):", padrao="#e06666", conv="cor"),
               _campo("governo", "Governo:"), _campo("moeda", "Moeda:"), _PIB, _EXTRA, _DESCRICAO],
    "estado": [_PIB, _EXTRA, _DESCRICAO],
    "cidade": [_campo("capital", "Capital", "check", False), _PIB, _EXTRA, _DESCRICAO],
    "bairro": [_PIB, _EXTRA, _DESCRICAO],
    "area":   [_campo("categoria", "Categoria:", "menu", CATEGORIAS_AREA[0], opcoes=CATEGORIAS_AREA),
               _campo("cor", "Cor (#rrggbb):", padrao="#7fb069", conv="cor"), _DESCRICAO],
    # Dimensões da ocupação física dos pontos de interesse, em metros.
    # A área é armazenada junto ao elemento para continuar correta ao mover,
    # salvar ou reabrir o mapa.
    "casa":   [_campo("moradores", "Moradores:", padrao=4, conv="int"),
               _campo("largura_m", "Largura da área (m):", padrao=12.0, conv="float"),
               _campo("comprimento_m", "Comprimento da área (m):", padrao=10.0, conv="float"), _DESCRICAO],
    "estacao": [_campo("largura_m", "Largura da área (m):", padrao=80.0, conv="float"),
                _campo("comprimento_m", "Comprimento da área (m):", padrao=40.0, conv="float"), _DESCRICAO],
    "supermercado": [_campo("largura_m", "Largura da área (m):", padrao=35.0, conv="float"),
                     _campo("comprimento_m", "Comprimento da área (m):", padrao=25.0, conv="float"), _DESCRICAO],
    "hospital": [_campo("largura_m", "Largura da área (m):", padrao=60.0, conv="float"),
                 _campo("comprimento_m", "Comprimento da área (m):", padrao=45.0, conv="float"), _DESCRICAO],
    "escola": [_campo("largura_m", "Largura da área (m):", padrao=45.0, conv="float"),
               _campo("comprimento_m", "Comprimento da área (m):", padrao=35.0, conv="float"), _DESCRICAO],
    "loja": [_campo("largura_m", "Largura da área (m):", padrao=15.0, conv="float"),
             _campo("comprimento_m", "Comprimento da área (m):", padrao=12.0, conv="float"), _DESCRICAO],
    "posto": [_campo("largura_m", "Largura da área (m):", padrao=30.0, conv="float"),
              _campo("comprimento_m", "Comprimento da área (m):", padrao=25.0, conv="float"), _DESCRICAO],
    "parque": [_campo("largura_m", "Largura da área (m):", padrao=80.0, conv="float"),
               _campo("comprimento_m", "Comprimento da área (m):", padrao=80.0, conv="float"), _DESCRICAO],
    "ponto":  [_campo("largura_m", "Largura da área (m):", padrao=10.0, conv="float"),
               _campo("comprimento_m", "Comprimento da área (m):", padrao=10.0, conv="float"), _DESCRICAO],
    "trem":      _linha("#f2f2f2", 3, 120.0),
    "estrada":   _linha("#c9b79c", 3, 80.0),
    "rio":       _linha("#4a90e2", 3, None),
    "fronteira": _linha("#d9534f", 2, None),
    "caminho":   _linha("#ffd166", 2, 5.0) + [
        _campo("estilo", "Estilo do traço:", "menu", ESTILOS_LINHA[0], opcoes=ESTILOS_LINHA)],
}


def familia(tipo):
    return TIPOS[tipo]["familia"]


def props_padrao(tipo):
    return {c["chave"]: c["padrao"] for c in CAMPOS[tipo]}


def _num(txt):
    try:
        return float(str(txt).strip().replace(" ", "").replace(",", "."))
    except ValueError:
        return None


def hex_valido(txt):
    if not isinstance(txt, str) or len(txt) != 7 or txt[0] != "#":
        return False
    try:
        int(txt[1:], 16)
        return True
    except ValueError:
        return False


def campos_formulario(tipo, nome, props):
    """Campos no formato de JanelaFerramenta.pedir_campos."""
    campos = [{"chave": "nome", "rotulo": "Nome:", "tipo": "entry", "valor": nome}]
    for c in CAMPOS[tipo]:
        campo = {"chave": c["chave"], "rotulo": c["rotulo"], "tipo": c["tipo"],
                 "valor": props.get(c["chave"], c["padrao"])}
        if c["tipo"] == "menu":
            campo["opcoes"] = c["opcoes"]
        if c["tipo"] == "texto":
            campo["altura"] = c["altura"]
        campos.append(campo)
    return campos


def props_de_valores(tipo, valores):
    """(nome, props, erro) a partir dos valores digitados no formulário."""
    nome = str(valores.get("nome", "")).strip()
    if not nome:
        return None, None, "Digite um nome."
    props = {}
    for c in CAMPOS[tipo]:
        chave, conv = c["chave"], c["conv"]
        bruto = valores.get(chave, c["padrao"])
        if c["tipo"] == "check":
            props[chave] = bool(bruto)
        elif conv in ("int", "float"):
            if str(bruto).strip() == "":
                bruto = c["padrao"]
            n = _num(bruto)
            rotulo = c["rotulo"].rstrip(":")
            if n is None or n < 0:
                return None, None, f"“{rotulo}” precisa ser um número maior ou igual a zero."
            if chave in ("largura_m", "comprimento_m") and n <= 0:
                return None, None, f"“{rotulo}” precisa ser maior que zero."
            if conv == "int":
                if n != int(n):
                    return None, None, f"“{rotulo}” precisa ser um número inteiro."
                n = int(n)
            props[chave] = n
        elif conv == "cor":
            if not hex_valido(str(bruto).strip()):
                return None, None, "Use cores no formato #rrggbb (ex.: #ff8800)."
            props[chave] = str(bruto).strip()
        else:
            props[chave] = str(bruto).strip()
    return nome, props, None


# ======================================================================
#  FORMATAÇÃO (pt-BR)
# ======================================================================

def fmt_int(n):
    return f"{int(round(n)):,}".replace(",", ".")


def fmt_dec(x, casas=1):
    return f"{x:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def formatar_dist(km):
    if km < 1:
        return f"{fmt_int(km * 1000)} m"
    if km < 10:
        return f"{fmt_dec(km, 2)} km"
    if km < 100:
        return f"{fmt_dec(km, 1)} km"
    return f"{fmt_int(km)} km"


def formatar_duracao(horas, horas_dia=24.0):
    """Duração em dias/horas/minutos, usando o dia do PLANETA (horas_dia)."""
    if horas < 1 / 60:
        return "menos de 1 min"
    total = int(round(horas * 60))
    dia = int(round(float(horas_dia) * 60)) or 1440
    d, resto = divmod(total, dia)
    h, m = divmod(resto, 60)
    partes = []
    if d:
        partes.append(f"{d} d")
    if h:
        partes.append(f"{h} h")
    if m and d < 10:
        partes.append(f"{m} min")
    return " ".join(partes) or "0 min"


# ======================================================================
#  GEOMETRIA
# ======================================================================

def limitar(v, a, b):
    return a if v < a else b if v > b else v


def bbox_pontos(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def area_poligono(pts):
    n = len(pts)
    s = 0.0
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return abs(s) / 2.0


def comprimento_polilinha(pts, fechado=False):
    n = len(pts)
    total = 0.0
    for i in range(n - 1):
        total += math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
    if fechado and n > 2:
        total += math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1])
    return total


def centroide_poligono(pts):
    n = len(pts)
    a2 = cx = cy = 0.0
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        c = x1 * y2 - x2 * y1
        a2 += c
        cx += (x1 + x2) * c
        cy += (y1 + y2) * c
    if abs(a2) < 1e-12:
        return (sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n)
    return (cx / (3 * a2), cy / (3 * a2))


def poligono_preparar(pts):
    """Divide as arestas em faixas horizontais: o teste de ponto dentro fica ~O(√n)."""
    n = len(pts)
    x0, y0, x1, y1 = bbox_pontos(pts)
    nb = max(1, min(256, int(math.sqrt(n)) * 2))
    dy = (y1 - y0) / nb or 1.0
    faixas = [[] for _ in range(nb)]
    for i in range(n):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) % n]
        if ay == by:
            continue
        lo, hi = (ay, by) if ay < by else (by, ay)
        b0 = limitar(int((lo - y0) / dy), 0, nb - 1)
        b1 = limitar(int((hi - y0) / dy), 0, nb - 1)
        aresta = (ax, ay, bx, by)
        for b in range(b0, b1 + 1):
            faixas[b].append(aresta)
    return {"bbox": (x0, y0, x1, y1), "nb": nb, "y0": y0, "dy": dy, "faixas": faixas}


def ponto_em_poligono(prep, x, y):
    x0, y0, x1, y1 = prep["bbox"]
    if x < x0 or x > x1 or y < y0 or y > y1:
        return False
    b = limitar(int((y - prep["y0"]) / prep["dy"]), 0, prep["nb"] - 1)
    dentro = False
    for ax, ay, bx, by in prep["faixas"][b]:
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            dentro = not dentro
    return dentro


def ponto_interior(pts, prep=None):
    """Ponto garantidamente dentro do polígono (o centroide pode cair fora em formas côncavas)."""
    prep = prep or poligono_preparar(pts)
    cx, cy = centroide_poligono(pts)
    if ponto_em_poligono(prep, cx, cy):
        return (cx, cy)
    xs = []
    n = len(pts)
    for i in range(n):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) % n]
        if (ay > cy) != (by > cy):
            xs.append((bx - ax) * (cy - ay) / (by - ay) + ax)
    xs.sort()
    melhor, larg = None, -1.0
    for k in range(0, len(xs) - 1, 2):
        if xs[k + 1] - xs[k] > larg:
            larg = xs[k + 1] - xs[k]
            melhor = (xs[k] + xs[k + 1]) / 2
    return (melhor, cy) if melhor is not None else (pts[0][0], pts[0][1])


def dist_ponto_segmento(px, py, ax, ay, bx, by):
    """(distância, t em 0..1, ponto mais próximo)."""
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    if l2 == 0:
        return math.hypot(px - ax, py - ay), 0.0, (ax, ay)
    t = limitar(((px - ax) * dx + (py - ay) * dy) / l2, 0.0, 1.0)
    qx, qy = ax + t * dx, ay + t * dy
    return math.hypot(px - qx, py - qy), t, (qx, qy)


def segmento_mais_proximo(pts, px, py, fechado=False):
    """(distância, índice i do segmento i→i+1, t, ponto)."""
    n = len(pts)
    melhor = (float("inf"), 0, 0.0, pts[0])
    for i in range(n if fechado else n - 1):
        a, b = pts[i], pts[(i + 1) % n]
        d, t, q = dist_ponto_segmento(px, py, a[0], a[1], b[0], b[1])
        if d < melhor[0]:
            melhor = (d, i, t, q)
    return melhor


def recortar_segmento(x1, y1, x2, y2, xmin, ymin, xmax, ymax):
    """Liang–Barsky. None se fora; senão (sx, sy, ex, ey, início_cortado, fim_cortado)."""
    dx, dy = x2 - x1, y2 - y1
    u1, u2 = 0.0, 1.0
    for p, q in ((-dx, x1 - xmin), (dx, xmax - x1), (-dy, y1 - ymin), (dy, ymax - y1)):
        if p == 0:
            if q < 0:
                return None
        else:
            t = q / p
            if p < 0:
                if t > u2:
                    return None
                if t > u1:
                    u1 = t
            else:
                if t < u1:
                    return None
                if t < u2:
                    u2 = t
    return (x1 + u1 * dx, y1 + u1 * dy, x1 + u2 * dx, y1 + u2 * dy, u1 > 0, u2 < 1)


def recortar_polilinha(pts, rect, fechado=False):
    """Trechos visíveis (listas de (x, y)) de uma polilinha em pixels. Evita coordenadas gigantes no Tk."""
    n = len(pts)
    trechos, atual = [], []
    for i in range(n if fechado else n - 1):
        a, b = pts[i], pts[(i + 1) % n]
        r = recortar_segmento(a[0], a[1], b[0], b[1], *rect)
        if r is None:
            if len(atual) >= 2:
                trechos.append(atual)
            atual = []
            continue
        sx, sy, ex, ey, ini_cortado, fim_cortado = r
        if atual and ini_cortado:
            if len(atual) >= 2:
                trechos.append(atual)
            atual = []
        if not atual:
            atual = [(sx, sy)]
        atual.append((ex, ey))
        if fim_cortado:
            trechos.append(atual)
            atual = []
    if len(atual) >= 2:
        trechos.append(atual)
    return trechos


def recortar_poligono(pts, rect):
    """Sutherland–Hodgman contra um retângulo (usado apenas no PREENCHIMENTO)."""
    xmin, ymin, xmax, ymax = rect

    def passo(entrada, dentro, cruza):
        if not entrada:
            return []
        saida, s = [], entrada[-1]
        for e in entrada:
            if dentro(e):
                if not dentro(s):
                    saida.append(cruza(s, e))
                saida.append(e)
            elif dentro(s):
                saida.append(cruza(s, e))
            s = e
        return saida

    def em_x(x):
        return lambda s, e: (x, s[1] + (e[1] - s[1]) * (x - s[0]) / (e[0] - s[0]))

    def em_y(y):
        return lambda s, e: (s[0] + (e[0] - s[0]) * (y - s[1]) / (e[1] - s[1]), y)

    r = list(pts)
    r = passo(r, lambda p: p[0] >= xmin, em_x(xmin))
    r = passo(r, lambda p: p[0] <= xmax, em_x(xmax))
    r = passo(r, lambda p: p[1] >= ymin, em_y(ymin))
    r = passo(r, lambda p: p[1] <= ymax, em_y(ymax))
    return r


def simplificar_px(pts, tol=0.8):
    """Remove vértices a menos de `tol` pixels do anterior mantido (acelera o desenho)."""
    if len(pts) < 3:
        return pts
    saida = [pts[0]]
    ux, uy = pts[0]
    for p in pts[1:-1]:
        if abs(p[0] - ux) >= tol or abs(p[1] - uy) >= tol:
            saida.append(p)
            ux, uy = p
    saida.append(pts[-1])
    return saida


# ======================================================================
#  ÍNDICE ESPACIAL (grade uniforme, um por tipo de elemento)
# ======================================================================

N_CELULAS = 96


def indice_novo(largura, altura):
    return {"cx": max(largura, 1e-9) / N_CELULAS, "cy": max(altura, 1e-9) / N_CELULAS, "cel": {}}


def _faixa(ind, x0, y0, x1, y1):
    n = N_CELULAS - 1
    return (limitar(int(x0 // ind["cx"]), 0, n), limitar(int(y0 // ind["cy"]), 0, n),
            limitar(int(x1 // ind["cx"]), 0, n), limitar(int(y1 // ind["cy"]), 0, n))


def indice_inserir(ind, ident, bb):
    i0, j0, i1, j1 = _faixa(ind, *bb)
    cel = ind["cel"]
    for i in range(i0, i1 + 1):
        for j in range(j0, j1 + 1):
            cel.setdefault((i, j), {})[ident] = None


def indice_remover(ind, ident, bb):
    i0, j0, i1, j1 = _faixa(ind, *bb)
    cel = ind["cel"]
    for i in range(i0, i1 + 1):
        for j in range(j0, j1 + 1):
            c = cel.get((i, j))
            if c is not None:
                c.pop(ident, None)
                if not c:
                    del cel[(i, j)]


def indice_consultar(ind, x0, y0, x1, y1):
    i0, j0, i1, j1 = _faixa(ind, x0, y0, x1, y1)
    cel = ind["cel"]
    achados = set()
    for i in range(i0, i1 + 1):
        for j in range(j0, j1 + 1):
            c = cel.get((i, j))
            if c:
                achados.update(c)
    return achados


# ======================================================================
#  MAPA "VIVO" (em memória)
# ======================================================================

def novo_id():
    return uuid.uuid4().hex


def novo_elemento(tipo, pts, nome="", props=None):
    return {"id": novo_id(), "tipo": tipo, "nome": nome,
            "pts": [[round(float(x), 4), round(float(y), 4)] for x, y in pts],
            "props": props if props is not None else props_padrao(tipo)}


def nome_automatico(M, tipo):
    n = sum(1 for e in M["els"].values() if e["tipo"] == tipo)
    return f"{TIPOS[tipo]['rotulo']} {n + 1}"


def _registrar(M, el):
    ident = el["id"]
    bb = bbox_pontos(el["pts"])
    M["els"][ident] = el
    M["bb"][ident] = bb
    M["seq"].setdefault(ident, len(M["seq"]))
    indice_inserir(M["ind"][el["tipo"]], ident, bb)
    M["prep"].pop(ident, None)
    M["calc"] = None


def elemento_inserir(M, el):
    _registrar(M, el)


def elemento_remover(M, ident):
    el = M["els"].pop(ident, None)
    if el is None:
        return None
    indice_remover(M["ind"][el["tipo"]], ident, M["bb"].pop(ident))
    M["prep"].pop(ident, None)
    M["calc"] = None
    return el


def elemento_substituir(M, novo):
    antigo = M["els"].get(novo["id"])
    if antigo is not None:
        indice_remover(M["ind"][antigo["tipo"]], antigo["id"], M["bb"][antigo["id"]])
    _registrar(M, copy.deepcopy(novo))


def elemento_reindexar(M, ident):
    """Chamar depois de alterar `pts` no próprio elemento (arrasto de vértices/elemento)."""
    el = M["els"][ident]
    indice_remover(M["ind"][el["tipo"]], ident, M["bb"][ident])
    bb = bbox_pontos(el["pts"])
    M["bb"][ident] = bb
    indice_inserir(M["ind"][el["tipo"]], ident, bb)
    M["prep"].pop(ident, None)
    M["calc"] = None


def prep_de(M, ident):
    p = M["prep"].get(ident)
    if p is None:
        p = M["prep"][ident] = poligono_preparar(M["els"][ident]["pts"])
    return p


def consultar(M, tipo, x0, y0, x1, y1):
    """Ids do tipo cuja caixa toca o retângulo, em ordem estável de criação."""
    bb, seq = M["bb"], M["seq"]
    ids = [i for i in indice_consultar(M["ind"][tipo], x0, y0, x1, y1)
           if bb[i][2] >= x0 and bb[i][0] <= x1 and bb[i][3] >= y0 and bb[i][1] <= y1]
    ids.sort(key=seq.__getitem__)
    return ids


def contar(M, tipo):
    return sum(1 for e in M["els"].values() if e["tipo"] == tipo)


def mapa_montar(historia_id, meta, dados):
    L = float(dados.get("largura_km") or meta.get("largura_km") or 4000.0)
    A = float(dados.get("altura_km") or meta.get("altura_km") or 2000.0)
    M = {"id": meta["id"], "historia_id": historia_id, "meta": meta, "L": L, "A": A,
         "terreno_params": dados.get("terreno") or {}, "vista": dados.get("vista"),
         "els": {}, "bb": {}, "seq": {}, "prep": {}, "calc": None,
         "ind": {t: indice_novo(L, A) for t in TIPOS},
         "terreno_l": None, "terreno_rgb": None}
    for el in dados.get("elementos", []):
        tipo = el.get("tipo")
        if tipo not in TIPOS or len(el.get("pts", [])) < MIN_PONTOS[familia(tipo)]:
            continue
        el.setdefault("nome", "")
        el.setdefault("props", {})
        for k, v in props_padrao(tipo).items():
            el["props"].setdefault(k, v)
        _registrar(M, el)
    return M


def mapa_carregar(historia_id, meta):
    dados = storage.carregar_mapa(historia_id, meta["id"]) or {"elementos": [], "terreno": {}}
    M = mapa_montar(historia_id, meta, dados)
    terreno_carregar(M)
    return M


def mapa_dados_para_salvar(M):
    return {"versao": VERSAO, "largura_km": M["L"], "altura_km": M["A"],
            "terreno": M["terreno_params"], "vista": M["vista"],
            "elementos": list(M["els"].values())}


def mapa_salvar(M):
    storage.salvar_mapa(M["historia_id"], M["id"], mapa_dados_para_salvar(M))
    M["meta"]["atualizado"] = time.strftime("%Y-%m-%d %H:%M:%S")


# ======================================================================
#  TERRENO PROCEDURAL  (mapa de alturas 0-255; NIVEL_MAR separa água de terra)
# ======================================================================

def dimensoes_terreno(L, A):
    if L >= A:
        return LADO_TERRENO, max(48, round(LADO_TERRENO * A / L))
    return max(48, round(LADO_TERRENO * L / A)), LADO_TERRENO


def _fbm(W, H, rnd, base, oitavas, persistencia):
    """Ruído de valor com suavização, somado em oitavas. Devolve lista W*H."""
    campo = [0.0] * (W * H)
    amp, freq, total = 1.0, base, 0.0
    for _ in range(oitavas):
        umax, vmax = freq * W / H, freq
        gx, gy = int(umax) + 2, int(vmax) + 2
        rede = [[rnd.random() for _ in range(gx)] for _ in range(gy)]
        xs = []
        for x in range(W):
            u = (x + 0.5) * freq / H
            ix = int(u)
            fx = u - ix
            xs.append((ix, fx * fx * (3 - 2 * fx)))
        for y in range(H):
            v = (y + 0.5) * freq / H
            iy = int(v)
            fy = v - iy
            sy = fy * fy * (3 - 2 * fy)
            ra, rb = rede[iy], rede[iy + 1]
            base_i = y * W
            for x in range(W):
                ix, sx = xs[x]
                a = ra[ix] + (ra[ix + 1] - ra[ix]) * sx
                b = rb[ix] + (rb[ix + 1] - rb[ix]) * sx
                campo[base_i + x] += amp * (a + (b - a) * sy)
        total += amp
        amp *= persistencia
        freq *= 2.03
    return [v / total for v in campo]


def terreno_gerar(largura_km, altura_km, semente, agua_pct=45.0, rugosidade=0.5, forma="Continental"):
    """Imagem 'L' de alturas. A mesma semente gera sempre o mesmo terreno."""
    W, H = dimensoes_terreno(largura_km, altura_km)
    rnd = random.Random(semente)
    base = {"Continental": 3.0, "Arquipélago": 6.5}.get(forma, 4.0)
    campo = _fbm(W, H, rnd, base, 6, limitar(rugosidade, 0.2, 0.8))
    if forma == "Continental":
        for y in range(H):
            ny = (y + 0.5) / H * 2 - 1
            for x in range(W):
                nx = (x + 0.5) / W * 2 - 1
                m = limitar(1.0 - math.hypot(nx, ny) * 0.9, 0.0, 1.0)
                m = m * m * (3 - 2 * m)
                i = y * W + x
                campo[i] = campo[i] * 0.62 + m * 0.55
    lo, hi = min(campo), max(campo)
    esc = sorted(campo)
    corte = esc[limitar(int(len(esc) * limitar(agua_pct, 1.0, 99.0) / 100.0), 1, len(esc) - 2)]
    saida = bytearray(W * H)
    for i, v in enumerate(campo):
        if v < corte:
            t = (v - lo) / (corte - lo or 1.0)
            saida[i] = min(NIVEL_MAR - 1, int(t * (NIVEL_MAR - 1)))
        else:
            t = (v - corte) / (hi - corte or 1.0)
            saida[i] = min(255, NIVEL_MAR + int((t ** 1.25) * (255 - NIVEL_MAR)))
    return Image.frombytes("L", (W, H), bytes(saida))


_PARADAS = [(0, (8, 24, 70)), (60, (18, 60, 130)), (95, (62, 142, 202)),
            (96, (224, 210, 152)), (101, (206, 190, 132)),
            (102, (98, 162, 72)), (140, (58, 125, 52)), (175, (98, 112, 62)),
            (200, (142, 117, 86)), (228, (156, 151, 146)), (255, (248, 248, 252))]


def _tabelas_cor():
    tab = [[], [], []]
    for v in range(256):
        for k in range(len(_PARADAS) - 1):
            (v0, c0), (v1, c1) = _PARADAS[k], _PARADAS[k + 1]
            if v0 <= v <= v1:
                t = (v - v0) / ((v1 - v0) or 1)
                for c in range(3):
                    tab[c].append(int(round(c0[c] + (c1[c] - c0[c]) * t)))
                break
    return tab


_TAB_COR = _tabelas_cor()
_EMBOSS = ImageFilter.Kernel((3, 3), (-10, -5, 0, -5, 0, 5, 0, 5, 10), scale=3, offset=128)


def terreno_colorir(img_l):
    """Alturas → imagem RGB com relevo sombreado (somente na terra)."""
    base = Image.merge("RGB", [img_l.point(_TAB_COR[c]) for c in range(3)])
    sombra = img_l.filter(_EMBOSS)
    neutro = Image.new("L", img_l.size, 128)
    terra = img_l.point([0] * NIVEL_MAR + [255] * (256 - NIVEL_MAR))
    sombra = Image.composite(sombra, neutro, terra)
    return ImageChops.add(base, Image.merge("RGB", [sombra] * 3), scale=1, offset=-128)


def terreno_amostrar(img_l, L, A, x, y, altitude_max_m=ALTITUDE_MAXIMA_PADRAO):
    """{'agua': bool, 'altitude_m': float} no ponto (km), ou None sem terreno."""
    if img_l is None:
        return None
    w, h = img_l.size
    v = img_l.getpixel((limitar(int(x / L * w), 0, w - 1), limitar(int(y / A * h), 0, h - 1)))
    if v < NIVEL_MAR:
        return {"agua": True, "altitude_m": 0.0}
    return {"agua": False, "altitude_m": (v - NIVEL_MAR) / (255 - NIVEL_MAR) * altitude_max_m}


def terreno_definir(M, img_l, params):
    M["terreno_l"] = img_l
    M["terreno_rgb"] = terreno_colorir(img_l)
    M["terreno_params"] = params


def terreno_salvar(M):
    if M["terreno_l"] is None:
        return
    destino = storage.caminho_mapa(M["historia_id"], M["id"], ".terreno.png")
    tmp = destino + ".tmp"
    M["terreno_l"].save(tmp, format="PNG")
    storage.substituir_arquivo_atomico(tmp, destino, manter_bak=False)


def terreno_carregar(M):
    import os
    caminho = storage.caminho_mapa(M["historia_id"], M["id"], ".terreno.png")
    if not os.path.exists(caminho):
        return
    try:
        with Image.open(caminho) as im:
            img = im.convert("L")
            img.load()
        M["terreno_l"] = img
        M["terreno_rgb"] = terreno_colorir(img)
    except Exception as e:
        print(f"Erro ao carregar terreno: {e}")


def gerar_casas(M, ident_poligono, quantidade, moradores, semente=None, evitar_agua=True):
    """Elementos 'casa' sorteados dentro de um polígono (não os insere no mapa)."""
    prep = prep_de(M, ident_poligono)
    x0, y0, x1, y1 = M["bb"][ident_poligono]
    rnd = random.Random(semente)
    novos, tentativas = [], 0
    while len(novos) < quantidade and tentativas < quantidade * 60 + 200:
        tentativas += 1
        x, y = rnd.uniform(x0, x1), rnd.uniform(y0, y1)
        if not ponto_em_poligono(prep, x, y):
            continue
        if evitar_agua:
            amostra = terreno_amostrar(M["terreno_l"], M["L"], M["A"], x, y)
            if amostra and amostra["agua"]:
                continue
        props = props_padrao("casa")
        props["moradores"] = moradores
        novos.append(novo_elemento("casa", [(x, y)], f"Casa {len(novos) + 1}", props))
    return novos


# ======================================================================
#  CÁLCULOS: população, PIB, hierarquia país → cidade → bairro
# ======================================================================

def calcular_arvore(M):
    """
    Agrega por território (com cache em M['calc'] até a próxima alteração):
      pop = moradores das casas dentro + habitantes informados (+ filhos)
      pib = pop × PIB per capita (próprio, ou herdado do território que o contém)
    O 'pai' de um território é o menor território maior que contém um ponto interior dele.
    """
    if M.get("calc") is not None:
        return M["calc"]
    info = {}
    for el in M["els"].values():
        if el["tipo"] not in TIPOS_ADMIN or len(el["pts"]) < 3:
            continue
        i, p = el["id"], el["props"]
        info[i] = {"id": i, "tipo": el["tipo"], "nome": el["nome"],
                   "area": area_poligono(el["pts"]),
                   "perimetro": comprimento_polilinha(el["pts"], True),
                   "interior": ponto_interior(el["pts"], prep_de(M, i)),
                   "pai": None, "casas": 0, "pop_casas": 0,
                   "extra": int(p.get("populacao_extra", 0) or 0),
                   "pc_proprio": float(p.get("pib_per_capita", 0) or 0), "filhos": {}}
    ordem = sorted(info, key=lambda i: -info[i]["area"])          # maiores primeiro
    for k, i in enumerate(ordem):
        ix, iy = info[i]["interior"]
        for j in range(k - 1, -1, -1):
            if ponto_em_poligono(prep_de(M, ordem[j]), ix, iy):
                info[i]["pai"] = ordem[j]
                break

    orfas = [0, 0]
    for el in M["els"].values():
        if el["tipo"] != "casa":
            continue
        x, y = el["pts"][0]
        moradores = int(el["props"].get("moradores", 0) or 0)
        dono, area_dono = None, float("inf")
        for t in TIPOS_ADMIN:
            for i in indice_consultar(M["ind"][t], x, y, x, y):
                if i in info and info[i]["area"] < area_dono and ponto_em_poligono(prep_de(M, i), x, y):
                    dono, area_dono = i, info[i]["area"]
        if dono is None:
            orfas[0] += 1
            orfas[1] += moradores
        else:
            info[dono]["casas"] += 1
            info[dono]["pop_casas"] += moradores

    for i in ordem:                                               # herança do PIB per capita
        pai = info[i]["pai"]
        info[i]["pc"] = info[i]["pc_proprio"] or (info[pai]["pc"] if pai else 0.0)
    for d in info.values():
        d["pop"] = d["pop_casas"] + d["extra"]
        d["pib"] = d["pop"] * d["pc"]
        d["n_casas"] = d["casas"]
    for i in reversed(ordem):                                     # menores primeiro: soma nos pais
        d, pai = info[i], info[i]["pai"]
        if pai:
            pd = info[pai]
            pd["pop"] += d["pop"]
            pd["pib"] += d["pib"]
            pd["n_casas"] += d["n_casas"]
            for t, n in d["filhos"].items():
                pd["filhos"][t] = pd["filhos"].get(t, 0) + n
            pd["filhos"][d["tipo"]] = pd["filhos"].get(d["tipo"], 0) + 1
    for d in info.values():
        d["densidade"] = d["pop"] / d["area"] if d["area"] > 0 else 0.0

    M["calc"] = {"poligonos": info, "ordem": ordem, "orfas": tuple(orfas)}
    return M["calc"]


def comprimentos_por_tipo(M):
    """{tipo_de_linha: (quantidade, km_total)}"""
    r = {}
    for el in M["els"].values():
        if familia(el["tipo"]) == "linha":
            n, km = r.get(el["tipo"], (0, 0.0))
            r[el["tipo"]] = (n + 1, km + comprimento_polilinha(el["pts"]))
    return r


def linhas_relatorio(M):
    """Linhas hierárquicas [(nível, dados)] de países → cidades → bairros."""
    calc = calcular_arvore(M)
    info = calc["poligonos"]
    filhos = {}
    for i, d in info.items():
        filhos.setdefault(d["pai"], []).append(i)
    ordem_tipo = {"pais": 0, "estado": 1, "cidade": 2, "bairro": 3}
    saida = []

    def visitar(i, nivel):
        saida.append((nivel, info[i]))
        for f in sorted(filhos.get(i, []), key=lambda k: (ordem_tipo[info[k]["tipo"]], info[k]["nome"].casefold())):
            visitar(f, nivel + 1)

    for raiz in sorted(filhos.get(None, []), key=lambda k: (ordem_tipo[info[k]["tipo"]], info[k]["nome"].casefold())):
        visitar(raiz, 0)
    return saida
