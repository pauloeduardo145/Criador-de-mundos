import copy
import csv
import math
import random
import sys

import customtkinter as ctk

from tkinter import filedialog, messagebox
from PIL import Image, ImageTk

import historias
import mapa_dados as md
import storage
from modelos import novo_mapa
from mural import JanelaFerramenta

SEM = "(nenhum)"
ZOOM_MAX = 60000.0                  # px por km
LIMITE_KM = 20000000.0              # maior largura/altura de mapa (cobre planetas gigantes)
MARGEM_RECORTE = 60                 # px além da tela usados no recorte
LIMITE_ITENS = 12000                # máximo de itens desenhados por quadro
COR_FUNDO = "#0b1220"
COR_SEL = "#00e5ff"
ESCALAS = {
    "Cidade-estado (200 × 100 km)": (200.0, 100.0),
    "País (1.500 × 1.000 km)": (1500.0, 1000.0),
    "Região (4.000 × 2.000 km)": (4000.0, 2000.0),
    "Continente (10.000 × 6.000 km)": (10000.0, 6000.0),
    "Planeta inteiro": None,
    "Personalizada": "custom",
}
VELOCIDADES = [("a pé", 5.0), ("bicicleta", 15.0), ("carro", 80.0), ("trem", 120.0)]
FERRAMENTAS_TIPOS = list(md.TIPOS)
DICAS = {
    "selecionar": "Clique para selecionar · arraste para mover · arraste um vértice para editar · "
                  "Ctrl+clique na aresta insere vértice · botão direito no vértice remove · duplo clique edita · "
                  "Ctrl+roda = zoom em saltos grandes",
    "medir": "Clique para marcar pontos e medir distâncias · Esc limpa",
}


# ======================================================================
#  ADAPTADOR PARA O MURAL
# ======================================================================

class MapaJanela(JanelaFerramenta):
    titulo = "🗺 Mapas"
    geometria = "1560x900"
    tamanho_minimo = (1200, 700)

    def construir(self, tl):
        self.est = construir_interface(self, tl)

    def ao_trocar_historia(self, historia):
        trocar_historia(self.est, historia)

    def ao_fechar(self):
        salvar_agora(self.est, forcar=True)
        historias.atualizar(backup=False)

    def desfazer(self):
        desfazer(self.est)

    def refazer(self):
        refazer(self.est)


# ======================================================================
#  DADOS DA HISTÓRIA
# ======================================================================

def _lista_mapas(est):
    return est["jan"].lista("mapas")


def _especies(est):
    return est["jan"].historia().setdefault("especies", [])


def _planetas(est):
    return est["jan"].lista("planetas")


def _por_id(lista, ident):
    return next((x for x in lista if x["id"] == ident), None) if ident else None


def _planeta_tem_especie(planeta, especie_id):
    """Um planeta pode ter várias espécies (especies_ids). Mantém compatibilidade
    com planetas antigos, que guardavam uma única espécie em especie_id."""
    ids = planeta.get("especies_ids")
    if ids is None:
        antigo = planeta.get("especie_id")
        ids = [antigo] if antigo else []
    return especie_id in ids


def _planeta_do_mapa(est):
    M = est["M"]
    return _por_id(_planetas(est), M["meta"].get("planeta_id")) if M else None


def _horas_dia(est):
    p = _planeta_do_mapa(est)
    try:
        return float(p.get("horas_dia", 24.0)) if p else 24.0
    except (TypeError, ValueError):
        return 24.0


def _circunferencia_km(planeta):
    try:
        return math.pi * float(planeta.get("diametro_km", 12742.0))
    except (TypeError, ValueError):
        return math.pi * 12742.0


# ======================================================================
#  CONSTRUÇÃO DA INTERFACE
# ======================================================================

def construir_interface(jan, tl):
    est = {
        "jan": jan, "tl": tl, "M": None, "ferramenta": "selecionar", "sel": None,
        "cam": [0.0, 0.0], "zoom": 1.0, "w": 0, "h": 0,
        "rascunho": [], "medindo": [], "mouse": None, "arrasto": None, "pan": None,
        "agendado": None, "salvar_id": None, "sujo": False, "foto": None,
        "desfazer": [], "refazer": [], "ultimo_moradores": 4, "truncado": False,
        "ajustar_pendente": False, "botoes_ferramenta": {},
        "camadas": {t: ctk.BooleanVar(value=True) for t in md.TIPOS},
        "v_terreno": ctk.BooleanVar(value=True), "v_grade": ctk.BooleanVar(value=True),
        "v_rotulos": ctk.BooleanVar(value=True), "v_preencher": ctk.BooleanVar(value=True),
    }
    # Layout: cabeçalhos retráteis no topo e conteúdo principal abaixo.
    tl.grid_columnconfigure(0, weight=0, minsize=280)  # esquerda: mapas + info
    tl.grid_columnconfigure(1, weight=1)                 # centro: mapa (expande)
    tl.grid_columnconfigure(2, weight=0, minsize=0)      # direita: livre
    tl.grid_rowconfigure(0, weight=0)                    # topo: altura fixa
    tl.grid_rowconfigure(1, weight=1)                    # centro: expande
    tl.bind("<Destroy>", lambda e: salvar_agora(est, forcar=True) if e.widget is est["tl"] else None)

    # TOPO: painéis retráteis para liberar espaço vertical ao mapa.
    # Somente um painel pode ficar aberto por vez; ambos iniciam recolhidos.
    topo = ctk.CTkFrame(tl)
    topo.grid(row=0, column=0, columnspan=3, sticky="ew", padx=10, pady=(10, 5))
    topo.grid_columnconfigure(0, weight=1)

    painel_aberto = {"nome": None}
    conteudos_paineis = {}
    botoes_paineis = {}

    def alternar_painel(nome):
        atual = painel_aberto["nome"]
        if atual == nome:
            conteudos_paineis[nome].grid_remove()
            botoes_paineis[nome].configure(text=botoes_paineis[nome]._texto_recolhido)
            painel_aberto["nome"] = None
            return

        # Fecha o painel anterior, se houver.
        if atual is not None:
            conteudos_paineis[atual].grid_remove()
            botoes_paineis[atual].configure(text=botoes_paineis[atual]._texto_recolhido)

        conteudos_paineis[nome].grid()
        botoes_paineis[nome].configure(text=botoes_paineis[nome]._texto_expandido)
        painel_aberto["nome"] = nome

    def criar_cabecalho_painel(nome, texto, linha):
        botao = ctk.CTkButton(
            topo, text=f"▸  {texto}", height=30, anchor="w",
            font=("Helvetica", 12, "bold"), fg_color="transparent",
            hover_color=("gray80", "gray25"), text_color=("gray15", "gray90"),
            command=lambda n=nome: alternar_painel(n)
        )
        botao.grid(row=linha, column=0, sticky="ew", padx=3, pady=1)
        botao._texto_recolhido = f"▸  {texto}"
        botao._texto_expandido = f"▾  {texto}"
        botoes_paineis[nome] = botao

    criar_cabecalho_painel("camadas", "📋 Camadas", 0)
    criar_cabecalho_painel("ferramentas", "🔧 Ferramentas", 2)

    # ---- CONTEÚDO: CAMADAS --------------------------------------------------
    frame_camadas = ctk.CTkFrame(topo, fg_color="transparent")
    frame_camadas.grid(row=1, column=0, sticky="ew", padx=5, pady=(0, 5))
    frame_camadas.grid_columnconfigure(0, weight=1)
    conteudos_paineis["camadas"] = frame_camadas

    cam_scroll = ctk.CTkScrollableFrame(frame_camadas, orientation="horizontal", fg_color="transparent", height=76)
    cam_scroll.grid(row=0, column=0, sticky="ew")
    cam_scroll.grid_columnconfigure(0, weight=1)
    cam_scroll.grid_rowconfigure(0, weight=1)

    # Container interno para as checkboxes em grid horizontal.
    cam_container = ctk.CTkFrame(cam_scroll, fg_color="transparent")
    cam_container.grid(row=0, column=0, sticky="nsew")
    cam_container.grid_columnconfigure((0, 1, 2, 3, 4, 5), weight=1, uniform="cam")
    cam_container.grid_rowconfigure((0, 1), weight=1)

    itens_gerais = [("Terreno", est["v_terreno"]), ("Grade", est["v_grade"]),
                    ("Rótulos", est["v_rotulos"]), ("Preencher", est["v_preencher"])]
    for i, (texto, var) in enumerate(itens_gerais):
        ctk.CTkCheckBox(cam_container, text=texto, variable=var, width=140, checkbox_width=18, checkbox_height=18,
                        font=("Helvetica", 11), command=lambda: agendar(est)).grid(
            row=0, column=i, sticky="w", padx=6, pady=3)

    ctk.CTkLabel(cam_container, text="|", font=("Helvetica", 14), text_color="gray50").grid(
        row=0, column=4, sticky="ns", pady=2)

    elementos_por_linha = 7
    for i, t in enumerate(md.ORDEM_DESENHO):
        tipo_info = md.TIPOS[t]
        texto = f"{tipo_info['icone']} {tipo_info['rotulo']}"
        col = 5 + (i % elementos_por_linha)
        row = i // elementos_por_linha
        ctk.CTkCheckBox(cam_container, text=texto, variable=est["camadas"][t], width=140,
                        checkbox_width=18, checkbox_height=18, font=("Helvetica", 11),
                        command=lambda: agendar(est)).grid(row=row, column=col, sticky="w", padx=6, pady=2)

    # ---- CONTEÚDO: FERRAMENTAS ---------------------------------------------
    frame_ferramentas = ctk.CTkFrame(topo, fg_color="transparent")
    frame_ferramentas.grid(row=3, column=0, sticky="ew", padx=5, pady=(0, 5))
    frame_ferramentas.grid_columnconfigure(0, weight=1)
    conteudos_paineis["ferramentas"] = frame_ferramentas

    ferr_scroll = ctk.CTkScrollableFrame(frame_ferramentas, orientation="horizontal", fg_color="transparent", height=52)
    ferr_scroll.grid(row=0, column=0, sticky="ew")
    ferr_scroll.grid_columnconfigure(0, weight=1)
    ferr_scroll.grid_rowconfigure(0, weight=1)

    ferr_container = ctk.CTkFrame(ferr_scroll, fg_color="transparent")
    ferr_container.grid(row=0, column=0, sticky="nsew")
    ferr_container.grid_rowconfigure(0, weight=1)

    botoes_principais = [
        ("selecionar", "✋ Selecionar"),
        ("medir", "📏 Medir"),
    ]
    for i, (nome, texto) in enumerate(botoes_principais):
        b = ctk.CTkButton(ferr_container, text=texto, height=36, font=("Helvetica", 12), anchor="w",
                          command=lambda n=nome: escolher_ferramenta(est, n))
        b.grid(row=0, column=i, sticky="ew", padx=6, pady=3)
        est["botoes_ferramenta"][nome] = b

    ctk.CTkLabel(ferr_container, text="|", font=("Helvetica", 14), text_color="gray50").grid(
        row=0, column=len(botoes_principais), sticky="ns", pady=2)

    col_base = len(botoes_principais) + 1
    btn_add_ponto = ctk.CTkButton(ferr_container, text="📍 Adicionar Ponto de Interesse",
                                   height=36, font=("Helvetica", 12, "bold"), anchor="w",
                                   fg_color="#1f6aa5", hover_color="#2a7fc7",
                                   command=lambda: abrir_dialogo_adicionar_ponto(est))
    btn_add_ponto.grid(row=0, column=col_base, sticky="ew", padx=6, pady=3)

    btn_add_admin = ctk.CTkButton(ferr_container, text="🏛 Adicionar Área Administrativa",
                                   height=36, font=("Helvetica", 12, "bold"), anchor="w",
                                   fg_color="#8e44ad", hover_color="#9b59b6",
                                   command=lambda: abrir_dialogo_adicionar_admin(est))
    btn_add_admin.grid(row=0, column=col_base + 1, sticky="ew", padx=6, pady=3)

    ctk.CTkLabel(ferr_container, text="|", font=("Helvetica", 14), text_color="gray50").grid(
        row=0, column=col_base + 2, sticky="ns", pady=2)

    ferramentas_desenho = [
        ("area", "▭ Área"),
        ("pais", "🏳 País"),
        ("estado", "🏛 Estado"),
        ("cidade", "🏙 Cidade"),
        ("bairro", "🏘 Bairro"),
        ("rio", "🌊 Rio"),
        ("fronteira", "┅ Fronteira"),
        ("estrada", "🛣 Estrada"),
        ("trem", "🚆 Ferrovia"),
        ("caminho", "〰 Caminho"),
    ]
    for i, (nome, texto) in enumerate(ferramentas_desenho):
        b = ctk.CTkButton(ferr_container, text=texto, height=30, font=("Helvetica", 11), anchor="w",
                          command=lambda n=nome: escolher_ferramenta(est, n))
        b.grid(row=0, column=col_base + 3 + i, sticky="ew", padx=6, pady=2)
        est["botoes_ferramenta"][nome] = b

    # Inicia com os dois painéis recolhidos para maximizar a área do mapa.
    frame_camadas.grid_remove()
    frame_ferramentas.grid_remove()

    # ============================================================
    # ESQUERDA: Mapas + Informações (antes estava à direita)
    # ============================================================
    esq = ctk.CTkFrame(tl, width=280)
    esq.grid(row=1, column=0, sticky="ns", padx=(10, 5), pady=(5, 10))
    esq.grid_propagate(False)
    esq.grid_rowconfigure(1, weight=1)
    esq.grid_columnconfigure(0, weight=1)

    # Mapas
    ctk.CTkLabel(esq, text="🗺 Mapas", font=("Helvetica", 16, "bold")).grid(row=0, column=0, pady=(8, 4))
    est["frame_mapas"] = ctk.CTkScrollableFrame(esq, height=180)
    est["frame_mapas"].grid(row=1, column=0, sticky="nsew", padx=6)
    est["frame_mapas"].grid_columnconfigure(0, weight=1)
    bm = ctk.CTkFrame(esq, fg_color="transparent")
    bm.grid(row=2, column=0, sticky="ew", padx=6, pady=(6, 2))
    bm.grid_columnconfigure((0, 1, 2), weight=1)
    ctk.CTkButton(bm, text="+ Novo", width=60, command=lambda: formulario_novo_mapa(est)).grid(row=0, column=0, padx=2, sticky="ew")
    ctk.CTkButton(bm, text="⚙", width=40, command=lambda: formulario_propriedades(est)).grid(row=0, column=1, padx=2, sticky="ew")
    ctk.CTkButton(bm, text="🗑", width=40, fg_color="#8b2e2e", hover_color="#a33a3a",
                  command=lambda: excluir_mapa(est)).grid(row=0, column=2, padx=2, sticky="ew")

    # Informações (movido para cá)
    ctk.CTkLabel(esq,text="Informações",font=("Helvetica", 14, "bold")).grid(row=3, column=0, pady=(12, 2), sticky="n")
    frame_info = ctk.CTkScrollableFrame(esq,orientation="vertical",fg_color="transparent")
    frame_info.grid(row=4, column=0, sticky="nsew", padx=6, pady=4)
    frame_info.grid_columnconfigure(0, weight=1)
    est["lbl_info"] = ctk.CTkLabel(frame_info,text="",anchor="nw",justify="left",wraplength=220)
    est["lbl_info"].grid(row=0, column=0, sticky="nw", padx=4, pady=4)
    esq.grid_rowconfigure(4, weight=1)

    # Ações
    acoes = ctk.CTkFrame(esq, fg_color="transparent")
    acoes.grid(row=5, column=0, sticky="ew", padx=8, pady=(0, 10))
    acoes.grid_columnconfigure((0, 1), weight=1, uniform="acao")
    est["botoes_acao"] = {}
    for i, (chave, texto, cmd, cor) in enumerate([
            ("editar", "✏ Editar", lambda: editar_selecionado(est), None),
            ("excluir", "🗑 Excluir", lambda: excluir_selecionado(est), "#8b2e2e"),
            ("povoar", "🏘 Povoar", lambda: formulario_povoar(est), None),
            ("relatorio", "📊 Relatório", lambda: mostrar_relatorio(est), None),
            ("terreno", "🌍 Terreno", lambda: formulario_terreno(est), None),
            ("ajustar", "⌂ Ajustar vista", lambda: ajustar_vista(est), None),
            ("desfazer", "↶ Desfazer", lambda: desfazer(est), None),
            ("refazer", "↷ Refazer", lambda: refazer(est), None)]):
        kw = {"fg_color": cor, "hover_color": "#a33a3a"} if cor else {}
        b = ctk.CTkButton(acoes, text=texto, height=30, font=("Helvetica", 12), command=cmd, **kw)
        b.grid(row=i // 2, column=i % 2, padx=2, pady=2, sticky="ew")
        est["botoes_acao"][chave] = b

    # ============================================================
    # CENTRO: Mapa (tela)
    # ============================================================
    centro = ctk.CTkFrame(tl, fg_color="transparent")
    centro.grid(row=1, column=1, sticky="nsew", padx=5, pady=10)
    centro.grid_columnconfigure(0, weight=1)
    centro.grid_rowconfigure(0, weight=1)
    tela = ctk.CTkCanvas(centro, bg=COR_FUNDO, highlightthickness=0, takefocus=1)
    tela.grid(row=0, column=0, sticky="nsew")
    est["tela"] = tela
    est["lbl_dica"] = ctk.CTkLabel(centro, anchor="w", text_color="gray70", justify="left")
    est["lbl_dica"].grid(row=1, column=0, sticky="ew", pady=(4, 0))
    est["lbl_status"] = ctk.CTkLabel(centro, anchor="w", text_color="gray85")
    est["lbl_status"].grid(row=2, column=0, sticky="ew")

    def vincular(seq, fn):
        tela.bind(seq, lambda e: fn(est, e))

    vincular("<ButtonPress-1>", pressionar)
    vincular("<B1-Motion>", arrastar)
    vincular("<ButtonRelease-1>", soltar)
    vincular("<Control-ButtonPress-1>", inserir_vertice)
    vincular("<Double-Button-1>", duplo_clique)
    vincular("<Button-3>", botao_direito)
    vincular("<Motion>", movimento)
    vincular("<Configure>", ao_redimensionar)
    vincular("<MouseWheel>", roda)
    tela.bind("<Button-4>", lambda e: roda(est, e, 1))
    tela.bind("<Button-5>", lambda e: roda(est, e, -1))
    if sys.platform != "darwin":
        vincular("<ButtonPress-2>", iniciar_pan)
        vincular("<B2-Motion>", mover_pan)
    else:
        vincular("<Button-2>", botao_direito)
    tela.bind("<Enter>", lambda e: tela.focus_set())
    for seq, fn in (("<Delete>", lambda: excluir_selecionado(est)),
                    ("<Return>", lambda: concluir_desenho(est)),
                    ("<BackSpace>", lambda: remover_ultimo_ponto(est)),
                    ("<Escape>", lambda: cancelar(est)),
                    ("<Home>", lambda: ajustar_vista(est)),
                    ("<plus>", lambda: zoom_centro(est, 1.4)), ("<KP_Add>", lambda: zoom_centro(est, 1.4)),
                    ("<minus>", lambda: zoom_centro(est, 1 / 1.4)), ("<KP_Subtract>", lambda: zoom_centro(est, 1 / 1.4)),
                    ("<Left>", lambda: deslocar(est, -80, 0)), ("<Right>", lambda: deslocar(est, 80, 0)),
                    ("<Up>", lambda: deslocar(est, 0, -80)), ("<Down>", lambda: deslocar(est, 0, 80))):
        tela.bind(seq, lambda e, f=fn: f())

    # Direita: LIVRE (nada aqui)

    escolher_ferramenta(est, "selecionar")
    return est


# ======================================================================
#  HISTÓRIA / LISTA DE MAPAS
# ======================================================================

def trocar_historia(est, historia):
    salvar_agora(est, forcar=True)
    est["M"] = None
    est["sel"] = None
    est["rascunho"], est["medindo"] = [], []
    est["desfazer"].clear()
    est["refazer"].clear()
    listar_mapas(est)
    mapas = _lista_mapas(est)
    if mapas:
        abrir_mapa(est, mapas[0])
    else:
        atualizar_info(est)
        agendar(est)


def listar_mapas(est):
    for w in est["frame_mapas"].winfo_children():
        w.destroy()
    mapas = _lista_mapas(est)
    if not mapas:
        ctk.CTkLabel(est["frame_mapas"], text="Nenhum mapa.\nClique em “+ Novo”.", justify="center").grid(
            row=0, column=0, pady=20)
    atual = est["M"]["id"] if est["M"] else None
    for i, meta in enumerate(mapas):
        esp = _por_id(_especies(est), meta.get("especie_id"))
        txt = meta["nome"] + (f"\n{esp['nome']}" if esp else "")
        ctk.CTkButton(est["frame_mapas"], text=txt, anchor="w", height=38,
                      fg_color="#1f6aa5" if meta["id"] == atual else "gray30",
                      command=lambda m=meta: abrir_mapa(est, m)).grid(row=i, column=0, sticky="ew", pady=2)


def abrir_mapa(est, meta):
    salvar_agora(est, forcar=True)
    est["sel"] = None
    est["rascunho"], est["medindo"] = [], []
    est["desfazer"].clear()
    est["refazer"].clear()
    hid = est["jan"].historia()["id"]
    est["M"] = md.mapa_carregar(hid, meta)
    M = est["M"]
    v = M.get("vista")
    if v and isinstance(v, dict) and v.get("zoom", 0) > 0:
        est["cam"] = [float(v["cx"]), float(v["cy"])]
        est["zoom"] = float(v["zoom"])
        est["ajustar_pendente"] = est["w"] < 50
    else:
        ajustar_vista(est, agendar_desenho=False)
    M["vista"] = _vista_atual(est)
    listar_mapas(est)
    atualizar_info(est)
    atualizar_botoes(est)
    agendar(est)


def _vista_atual(est):
    return {"cx": round(est["cam"][0], 4), "cy": round(est["cam"][1], 4), "zoom": round(est["zoom"], 6)}


# ======================================================================
#  SALVAMENTO AUTOMÁTICO + DESFAZER
# ======================================================================

def marcar_sujo(est):
    est["sujo"] = True
    if est["salvar_id"] is None:
        try:
            est["salvar_id"] = est["tl"].after(500, lambda: salvar_agora(est))
        except Exception:
            est["salvar_id"] = None


def salvar_agora(est, forcar=False):
    if est.get("salvar_id") is not None:
        try:
            est["tl"].after_cancel(est["salvar_id"])
        except Exception:
            pass
        est["salvar_id"] = None
    M = est.get("M")
    if M is None:
        return
    vista = _vista_atual(est)
    if not est["sujo"] and not (forcar and vista != M.get("vista")):
        return
    M["vista"] = vista
    try:
        md.mapa_salvar(M)
        est["sujo"] = False
    except Exception as e:
        print(f"Erro ao salvar o mapa: {e}")


def registrar(est, acao):
    est["desfazer"].append(acao)
    if len(est["desfazer"]) > 300:
        del est["desfazer"][0]
    est["refazer"].clear()
    marcar_sujo(est)
    atualizar_botoes(est)


def _aplicar(est, acao, inverso):
    M, op = est["M"], acao["op"]
    if op == "lote":
        for a in (reversed(acao["itens"]) if inverso else acao["itens"]):
            _aplicar(est, a, inverso)
    elif op == "add":
        if inverso:
            md.elemento_remover(M, acao["el"]["id"])
        else:
            md.elemento_inserir(M, copy.deepcopy(acao["el"]))
    elif op == "del":
        if inverso:
            md.elemento_inserir(M, copy.deepcopy(acao["el"]))
        else:
            md.elemento_remover(M, acao["el"]["id"])
    elif op == "mod":
        md.elemento_substituir(M, acao["antes"] if inverso else acao["depois"])


def _apos_historico(est):
    if est["sel"] and est["sel"] not in est["M"]["els"]:
        est["sel"] = None
    marcar_sujo(est)
    atualizar_info(est)
    atualizar_botoes(est)
    agendar(est)


def desfazer(est):
    if est["M"] is None or not est["desfazer"]:
        return
    acao = est["desfazer"].pop()
    _aplicar(est, acao, True)
    est["refazer"].append(acao)
    _apos_historico(est)


def refazer(est):
    if est["M"] is None or not est["refazer"]:
        return
    acao = est["refazer"].pop()
    _aplicar(est, acao, False)
    est["desfazer"].append(acao)
    _apos_historico(est)


def atualizar_botoes(est):
    M, sel = est["M"], est["sel"]
    el = M["els"].get(sel) if (M and sel) else None
    b = est["botoes_acao"]
    b["editar"].configure(state="normal" if el else "disabled")
    b["excluir"].configure(state="normal" if el else "disabled")
    b["povoar"].configure(state="normal" if el and md.familia(el["tipo"]) == "poligono" else "disabled")
    b["relatorio"].configure(state="normal" if M else "disabled")
    b["terreno"].configure(state="normal" if M else "disabled")
    b["desfazer"].configure(state="normal" if est["desfazer"] else "disabled")
    b["refazer"].configure(state="normal" if est["refazer"] else "disabled")


# ======================================================================
#  CÂMERA
# ======================================================================

def p2t(est, x, y):
    z = est["zoom"]
    return ((x - est["cam"][0]) * z + est["w"] / 2.0, (y - est["cam"][1]) * z + est["h"] / 2.0)


def t2p(est, sx, sy):
    z = est["zoom"]
    return ((sx - est["w"] / 2.0) / z + est["cam"][0], (sy - est["h"] / 2.0) / z + est["cam"][1])


def _zoom_ajuste(est):
    M = est["M"]
    return min(max(est["w"], 50) / M["L"], max(est["h"], 50) / M["A"]) * 0.94


def ajustar_vista(est, agendar_desenho=True):
    M = est["M"]
    if M is None:
        return
    est["cam"] = [M["L"] / 2.0, M["A"] / 2.0]
    est["zoom"] = _zoom_ajuste(est)
    est["ajustar_pendente"] = est["w"] < 50
    if agendar_desenho:
        agendar(est)


def _limitar_camera(est):
    M = est["M"]
    est["cam"][0] = md.limitar(est["cam"][0], 0.0, M["L"])
    est["cam"][1] = md.limitar(est["cam"][1], 0.0, M["A"])


def zoom_em(est, sx, sy, fator):
    if est["M"] is None:
        return
    z1 = md.limitar(est["zoom"] * fator, _zoom_ajuste(est) * 0.4, ZOOM_MAX)
    wx, wy = t2p(est, sx, sy)
    est["zoom"] = z1
    est["cam"][0] = wx - (sx - est["w"] / 2.0) / z1
    est["cam"][1] = wy - (sy - est["h"] / 2.0) / z1
    _limitar_camera(est)
    agendar(est)


def zoom_centro(est, fator):
    zoom_em(est, est["w"] / 2.0, est["h"] / 2.0, fator)


def deslocar(est, dx, dy):
    if est["M"] is None:
        return
    est["cam"][0] += dx / est["zoom"]
    est["cam"][1] += dy / est["zoom"]
    _limitar_camera(est)
    agendar(est)


def roda(est, e, direcao=None):
    if direcao is None:
        direcao = 1 if e.delta > 0 else -1
    passo = 4.0 if (getattr(e, "state", 0) & 0x4) else 1.4      # Ctrl = zoom em saltos grandes
    zoom_em(est, e.x, e.y, passo if direcao > 0 else 1 / passo)


def ao_redimensionar(est, e):
    est["w"], est["h"] = e.width, e.height
    est["lbl_dica"].configure(wraplength=max(200, e.width - 10))
    if est["M"] is not None and est["ajustar_pendente"] and e.width > 50:
        ajustar_vista(est, agendar_desenho=False)
    agendar(est)


def iniciar_pan(est, e):
    est["pan"] = (e.x, e.y, est["cam"][0], est["cam"][1])


def mover_pan(est, e):
    if est["pan"] is None or est["M"] is None:
        return
    x0, y0, cx0, cy0 = est["pan"]
    est["cam"][0] = cx0 - (e.x - x0) / est["zoom"]
    est["cam"][1] = cy0 - (e.y - y0) / est["zoom"]
    _limitar_camera(est)
    agendar(est)


# ======================================================================
#  DESENHO
# ======================================================================

def agendar(est):
    if est["agendado"] is None:
        try:
            est["agendado"] = est["tl"].after(12, lambda: desenhar(est))
        except Exception:
            est["agendado"] = None


def _plano(pts):
    r = []
    for x, y in pts:
        r.append(x)
        r.append(y)
    return r


def desenhar(est):
    est["agendado"] = None
    c, w, h, M = est["tela"], est["w"], est["h"], est["M"]
    c.delete("all")
    if w < 20 or h < 20:
        return
    if M is None:
        c.create_text(w / 2, h / 2, fill="gray55", font=("Helvetica", 16), justify="center",
                      text="🗺  Nenhum mapa aberto\nCrie um com “+ Novo”.")
        return
    z = est["zoom"]
    xa, ya = t2p(est, 0, 0)
    xb, yb = t2p(est, w, h)
    est["rect"] = (-MARGEM_RECORTE, -MARGEM_RECORTE, w + MARGEM_RECORTE, h + MARGEM_RECORTE)
    est["orcamento"] = LIMITE_ITENS
    est["truncado"] = False

    _desenhar_terreno(est, xa, ya, xb, yb)
    ox, oy = p2t(est, 0, 0)
    ex, ey = p2t(est, M["L"], M["A"])
    c.create_rectangle(ox, oy, ex, ey, outline="#5d7593", width=2)
    if est["v_grade"].get():
        _desenhar_grade(est, xa, ya, xb, yb)

    for tipo in md.ORDEM_DESENHO:
        if not est["camadas"][tipo].get():
            continue
        fam = md.familia(tipo)
        if fam == "ponto" and z < md.TIPOS[tipo]["zoom_min"]:
            continue
        m = 24 / z
        if fam == "ponto":
            # Inclui no recorte a extensão física dos pontos, inclusive quando
            # o centro está fora da tela e apenas uma parte da área aparece.
            maior_area_km = max((
                max(float(el.get("props", {}).get("largura_m", 10.0) or 10.0),
                    float(el.get("props", {}).get("comprimento_m", 10.0) or 10.0)) / 1000.0
                for el in M["els"].values() if el["tipo"] == tipo
            ), default=0.0)
            m = max(m, maior_area_km / 2)
        ids = md.consultar(M, tipo, xa - m, ya - m, xb + m, yb + m)
        sel = est["sel"]
        if sel and sel not in ids and sel in M["els"] and M["els"][sel]["tipo"] == tipo:
            ids.append(sel)
        for ident in ids:
            if est["orcamento"] <= 0:
                est["truncado"] = True
                break
            el = M["els"][ident]
            if fam == "poligono":
                _desenhar_poligono(est, el)
            elif fam == "linha":
                _desenhar_linha(est, el)
            else:
                _desenhar_ponto(est, el)

    _desenhar_selecao(est)
    _desenhar_rascunho(est)
    _desenhar_medicao(est)
    _desenhar_escala(est)
    if est["truncado"]:
        c.create_text(w / 2, 14, text="⚠ Muitos itens na tela — aproxime o zoom para ver todos", fill="#ffd166",
                      font=("Helvetica", 12, "bold"))


def _desenhar_terreno(est, xa, ya, xb, yb):
    M, c = est["M"], est["tela"]
    x0, y0, x1, y1 = max(xa, 0.0), max(ya, 0.0), min(xb, M["L"]), min(yb, M["A"])
    if x1 <= x0 or y1 <= y0:
        return
    sx0, sy0 = p2t(est, x0, y0)
    sx1, sy1 = p2t(est, x1, y1)
    img = M["terreno_rgb"]
    if img is None or not est["v_terreno"].get():
        c.create_rectangle(sx0, sy0, sx1, sy1, fill="#1b2a3a", outline="")
        return
    dw, dh = max(1, int(round(sx1 - sx0))), max(1, int(round(sy1 - sy0)))
    tw, th = img.size
    box = (x0 / M["L"] * tw, y0 / M["A"] * th, x1 / M["L"] * tw, y1 / M["A"] * th)
    recorte = img.resize((dw, dh), Image.BILINEAR, box=box)
    est["foto"] = ImageTk.PhotoImage(recorte)
    c.create_image(int(round(sx0)), int(round(sy0)), image=est["foto"], anchor="nw")


def _passo_bonito(alvo_km):
    mag = 10 ** math.floor(math.log10(alvo_km))
    for f in (1, 2, 5, 10):
        if f * mag >= alvo_km:
            return f * mag
    return 10 * mag


def _desenhar_grade(est, xa, ya, xb, yb):
    M, c, z = est["M"], est["tela"], est["zoom"]
    passo = _passo_bonito(110 / z)
    x0, y0, x1, y1 = max(xa, 0.0), max(ya, 0.0), min(xb, M["L"]), min(yb, M["A"])
    if x1 <= x0 or y1 <= y0:
        return
    sx0, sy0 = p2t(est, x0, y0)
    sx1, sy1 = p2t(est, x1, y1)
    k = math.ceil(x0 / passo)
    while k * passo <= x1 and k < 100000:
        sx, _ = p2t(est, k * passo, 0)
        c.create_line(sx, sy0, sx, sy1, fill="#c8d4e2", dash=(1, 6))
        c.create_text(sx + 3, sy0 + 3, text=md.formatar_dist(k * passo), anchor="nw", fill="#c8d4e2", font=("Helvetica", 8))
        k += 1
    k = math.ceil(y0 / passo)
    while k * passo <= y1 and k < 100000:
        _, sy = p2t(est, 0, k * passo)
        c.create_line(sx0, sy, sx1, sy, fill="#c8d4e2", dash=(1, 6))
        c.create_text(sx0 + 3, sy + 2, text=md.formatar_dist(k * passo), anchor="nw", fill="#c8d4e2", font=("Helvetica", 8))
        k += 1


def _desenhar_escala(est):
    c, z, h = est["tela"], est["zoom"], est["h"]
    km = _passo_bonito(120 / z)
    comp = km * z
    x0, y0 = 16, h - 22
    c.create_rectangle(x0 - 6, y0 - 16, x0 + comp + 10, y0 + 12, fill="#0b1220", outline="")
    c.create_line(x0, y0, x0 + comp, y0, fill="white", width=2)
    c.create_line(x0, y0 - 4, x0, y0 + 4, fill="white", width=2)
    c.create_line(x0 + comp, y0 - 4, x0 + comp, y0 + 4, fill="white", width=2)
    c.create_text(x0, y0 - 6, text=md.formatar_dist(km), anchor="sw", fill="white", font=("Helvetica", 10, "bold"))


def _cor_el(el):
    return el["props"].get("cor") or md.TIPOS[el["tipo"]]["cor"]


def _rotulo(est, x, y, texto, cor="white", ancora="center", tamanho=10, negrito=True):
    est["tela"].create_text(x + 1, y + 1, text=texto, fill="#000000", anchor=ancora,
                            font=("Helvetica", tamanho, "bold" if negrito else "normal"))
    est["tela"].create_text(x, y, text=texto, fill=cor, anchor=ancora,
                            font=("Helvetica", tamanho, "bold" if negrito else "normal"))
    est["orcamento"] -= 2


STIPPLE = {"pais": "gray12", "area": "gray25", "cidade": "gray25", "bairro": "gray50"}
LARGURA_BORDA = {"pais": 3, "cidade": 2, "bairro": 2, "area": 2}


def _desenhar_poligono(est, el):
    c, M, z, tipo = est["tela"], est["M"], est["zoom"], el["tipo"]
    bb = md.bbox_pontos(el["pts"]) if el["id"] == est["sel"] else M["bb"][el["id"]]
    lw, lh = (bb[2] - bb[0]) * z, (bb[3] - bb[1]) * z
    cor = _cor_el(el)
    if max(lw, lh) < 3:
        sx, sy = p2t(est, (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2)
        c.create_oval(sx - 3, sy - 3, sx + 3, sy + 3, fill=cor, outline="#101820")
        est["orcamento"] -= 1
        if est["v_rotulos"].get() and tipo in md.TIPOS_ADMIN:
            _rotulo(est, sx + 6, sy, el["nome"], ancora="w", tamanho=9)
        return
    tp = md.simplificar_px([p2t(est, x, y) for x, y in el["pts"]])
    rect = est["rect"]
    if est["v_preencher"].get():
        recortado = md.recortar_poligono(tp, rect)
        if len(recortado) >= 3:
            c.create_polygon(_plano(recortado), fill=cor, outline="", stipple=STIPPLE.get(tipo, "gray25"))
    for trecho in md.recortar_polilinha(tp, rect, fechado=True):
        c.create_line(_plano(trecho), fill=cor, width=LARGURA_BORDA.get(tipo, 2), joinstyle="round")
    est["orcamento"] -= 2
    if est["v_rotulos"].get() and lw > len(el["nome"]) * 6.5 + 18 and lh > 22 and (tipo != "bairro" or lw > 90):
        sx, sy = p2t(est, *md.centroide_poligono(el["pts"]))
        if -20 < sx < est["w"] + 20 and -20 < sy < est["h"] + 20:
            _rotulo(est, sx, sy, el["nome"], tamanho=11 if tipo == "pais" else 10)


def _estilo_dash(el):
    base = md.TIPOS[el["tipo"]].get("dash")
    if el["tipo"] == "caminho":
        return {"Tracejado": (8, 5), "Pontilhado": (2, 5)}.get(el["props"].get("estilo"))
    return base


def _desenhar_linha(est, el):
    c, tipo = est["tela"], el["tipo"]
    props = el["props"]
    cor = _cor_el(el)
    largura = max(1, int(props.get("largura") or md.TIPOS[tipo]["largura"]))
    tp = md.simplificar_px([p2t(est, x, y) for x, y in el["pts"]])
    trechos = md.recortar_polilinha(tp, est["rect"])
    if not trechos:
        return
    dash = _estilo_dash(el)
    for tr in trechos:
        plano = _plano(tr)
        if tipo == "trem":
            c.create_line(plano, fill="#2b2b2b", width=largura + 3, capstyle="round", joinstyle="round")
        elif tipo == "estrada":
            c.create_line(plano, fill="#4a3d2e", width=largura + 2, capstyle="round", joinstyle="round")
        kw = {"dash": dash} if dash else {}
        c.create_line(plano, fill=cor, width=largura, capstyle="round", joinstyle="round", **kw)
        est["orcamento"] -= 2
    maior = max(trechos, key=len)
    # Toda estrutura linear recebe seu símbolo no percurso. A linha continua
    # sendo a geometria principal e pode ser selecionada/editada normalmente.
    mx, my = maior[len(maior) // 2]
    c.create_text(mx, my, text=md.TIPOS[tipo]["icone"], fill="white",
                  font=("DejaVu Sans", 14, "bold"), tags=("elemento", el["id"]))
    est["orcamento"] -= 1
    if est["v_rotulos"].get():
        comp = sum(math.hypot(maior[i + 1][0] - maior[i][0], maior[i + 1][1] - maior[i][1]) for i in range(len(maior) - 1))
        if comp > len(el["nome"]) * 7 + 50:
            mx, my = maior[len(maior) // 2]
            _rotulo(est, mx, my - 9, el["nome"], tamanho=9)


def _dimensoes_ponto_px(est, el):
    """Converte a área de ocupação do ponto (metros) para pixels no zoom atual.

    O limite visual mínimo mantém a área identificável quando o mapa está
    distante; ao aproximar, as dimensões passam a respeitar a escala real.
    """
    z = est["zoom"]
    props = el.get("props", {})
    largura_m = max(0.1, float(props.get("largura_m", 10.0) or 10.0))
    comprimento_m = max(0.1, float(props.get("comprimento_m", 10.0) or 10.0))
    return max(14.0, largura_m / 1000.0 * z), max(14.0, comprimento_m / 1000.0 * z)


def _desenhar_ponto(est, el):
    c, z, tipo = est["tela"], est["zoom"], el["tipo"]
    sx, sy = p2t(est, *el["pts"][0])
    largura_px, altura_px = _dimensoes_ponto_px(est, el)
    if (sx + largura_px / 2 < -20 or sy + altura_px / 2 < -20 or
            sx - largura_px / 2 > est["w"] + 20 or sy - altura_px / 2 > est["h"] + 20):
        return
    cor = _cor_el(el)
    # A área representa a ocupação física da estrutura; o ícone fica no centro.
    c.create_rectangle(sx - largura_px / 2, sy - altura_px / 2,
                       sx + largura_px / 2, sy + altura_px / 2,
                       fill=cor, stipple="gray25", outline=cor, width=2)
    icone = md.TIPOS[tipo]["icone"]
    tamanho_icone = int(md.limitar(min(largura_px, altura_px) * 0.62, 9, 22))
    c.create_text(sx, sy, text=icone, fill="white",
                   font=("DejaVu Sans", tamanho_icone, "bold"))
    est["orcamento"] -= 2
    if est["v_rotulos"].get():
        _rotulo(est, sx + largura_px / 2 + 5, sy, el["nome"], tamanho=9, ancora="w")


def _desenhar_selecao(est):
    M, c = est["M"], est["tela"]
    el = M["els"].get(est["sel"]) if est["sel"] else None
    if el is None:
        return
    fam = md.familia(el["tipo"])
    tp = [p2t(est, x, y) for x, y in el["pts"]]
    if fam == "ponto":
        sx, sy = tp[0]
        largura_px, altura_px = _dimensoes_ponto_px(est, el)
        c.create_rectangle(sx - largura_px / 2 - 3, sy - altura_px / 2 - 3,
                           sx + largura_px / 2 + 3, sy + altura_px / 2 + 3,
                           outline=COR_SEL, width=2, dash=(4, 3))
        return
    tp_s = md.simplificar_px(tp)
    for trecho in md.recortar_polilinha(tp_s, est["rect"], fechado=(fam == "poligono")):
        c.create_line(_plano(trecho), fill=COR_SEL, width=1, dash=(4, 3))
    if len(tp) <= 600:
        w, h = est["w"], est["h"]
        for sx, sy in tp:
            if -10 < sx < w + 10 and -10 < sy < h + 10:
                c.create_rectangle(sx - 4, sy - 4, sx + 4, sy + 4, fill="white", outline="#0b1220", width=2)


def _desenhar_rascunho(est):
    pts = est["rascunho"]
    if not pts:
        return
    c, tipo = est["tela"], est["ferramenta"]
    tp = [p2t(est, x, y) for x, y in pts]
    ponta = est["mouse"]
    cor = md.TIPOS[tipo]["cor"]
    seq = tp + ([ponta] if ponta else [])
    if len(seq) >= 2:
        c.create_line(_plano(seq), fill=cor, width=2, dash=(5, 3))
    if md.familia(tipo) == "poligono" and len(seq) >= 3:
        c.create_line(_plano([seq[-1], seq[0]]), fill=cor, width=1, dash=(2, 4))
    for sx, sy in tp:
        c.create_oval(sx - 4, sy - 4, sx + 4, sy + 4, fill="white", outline=cor, width=2)
    if len(pts) >= 2 or ponta:
        total = md.comprimento_polilinha(pts, False)
        if ponta:
            wx, wy = t2p(est, *ponta)
            total += math.hypot(wx - pts[-1][0], wy - pts[-1][1])
        _rotulo(est, tp[-1][0] + 12, tp[-1][1] - 12, md.formatar_dist(total), ancora="w", cor="#ffe066")


def _desenhar_medicao(est):
    pts = est["medindo"]
    if not pts:
        return
    c = est["tela"]
    tp = [p2t(est, x, y) for x, y in pts]
    if est["ferramenta"] == "medir" and est["mouse"]:
        seq = tp + [est["mouse"]]
    else:
        seq = tp
    if len(seq) >= 2:
        c.create_line(_plano(seq), fill="#ffe066", width=2)
    acum = 0.0
    for i, (sx, sy) in enumerate(tp):
        c.create_oval(sx - 4, sy - 4, sx + 4, sy + 4, fill="#ffe066", outline="#201800", width=2)
        if i > 0:
            acum += math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])
            _rotulo(est, sx + 8, sy - 10, md.formatar_dist(acum), ancora="w", cor="#ffe066", tamanho=9)


# ======================================================================
#  FERRAMENTAS E EVENTOS
# ======================================================================

def escolher_ferramenta(est, nome):
    est["rascunho"] = []
    est["ferramenta"] = nome
    if nome != "medir":
        est["medindo"] = []
    for n, b in est["botoes_ferramenta"].items():
        b.configure(fg_color=("#1f6aa5" if n == nome else "gray30"))
    if nome in DICAS:
        dica = DICAS[nome]
    elif nome == "colocar_ponto":
        dica = "Clique no mapa para colocar o ponto selecionado."
    else:
        fam = md.familia(nome)
        r = md.TIPOS[nome]["rotulo"].lower()
        dica = {"ponto": f"Clique no mapa para colocar: {r}.",
                "linha": f"Clique para marcar os pontos da linha ({r}) · duplo clique, Enter ou botão direito conclui · "
                         "Backspace remove o último ponto · Esc cancela",
                "poligono": f"Clique para marcar os vértices ({r}) · duplo clique, Enter ou botão direito conclui · "
                            "Backspace remove o último ponto · Esc cancela"}[fam]
    est["lbl_dica"].configure(text=dica)
    atualizar_info(est)
    agendar(est)


def cancelar(est):
    # Limpa estados pendentes
    est["ponto_pendente"] = None
    est["ferramenta_anterior"] = None
    est["nome_pendente_admin"] = None

    if est["rascunho"] or est["medindo"]:
        est["rascunho"], est["medindo"] = [], []
        atualizar_info(est)
    elif est["ferramenta"] != "selecionar":
        escolher_ferramenta(est, "selecionar")
    else:
        est["sel"] = None
        atualizar_info(est)
        atualizar_botoes(est)
    agendar(est)


def remover_ultimo_ponto(est):
    lista = est["medindo"] if est["ferramenta"] == "medir" else est["rascunho"]
    if lista:
        lista.pop()
        atualizar_info(est)
        agendar(est)


# ======================================================================
#  DIÁLOGOS PARA ADICIONAR ELEMENTOS RAPIDAMENTE
# ======================================================================

def abrir_dialogo_adicionar_ponto(est):
    """Abre diálogo para escolher tipo de ponto de interesse e nome, depois ativa modo de colocação."""
    if est["M"] is None:
        return

    def confirmar(valores):
        tipo = valores.get("tipo_ponto")
        nome = valores.get("nome", "").strip()
        if not tipo:
            return "Selecione um tipo de ponto."
        if not nome:
            return "Digite um nome para o ponto."

        # Extrai o código do tipo da string (ex: "🏠 Casa (casa)" -> "casa")
        import re
        match = re.search(r'\((\w+)\)$', tipo)
        if match:
            tipo_codigo = match.group(1)
        else:
            return "Tipo inválido."

        # A ferrovia é uma linha: o usuário desenha seu percurso em vez de
        # tentar posicioná-la como um ponto isolado.
        est["ferramenta_anterior"] = est["ferramenta"]
        if md.familia(tipo_codigo) == "linha":
            est["nome_pendente_admin"] = nome
            escolher_ferramenta(est, tipo_codigo)
            est["lbl_dica"].configure(text=f"Desenhe a ferrovia: {md.TIPOS[tipo_codigo]['icone']} {nome}")
        else:
            est["ponto_pendente"] = {"tipo": tipo_codigo, "nome": nome}
            escolher_ferramenta(est, "colocar_ponto")
            est["lbl_dica"].configure(text=f"Clique no mapa para colocar: {md.TIPOS[tipo_codigo]['icone']} {nome}")
        return None

    # Lista integral de estruturas configuradas, agrupadas por categoria.
    opcoes = []
    for cat, tipos in md.CATEGORIAS_FERRAMENTAS.items():
        for t in tipos:
            if t in md.TIPOS:
                info = md.TIPOS[t]
                opcoes.append(f"{info['icone']} {info['rotulo']} ({t})")

    est["jan"].pedir_campos("📍 Adicionar Ponto de Interesse", [
        {"chave": "tipo_ponto", "rotulo": "Tipo:", "tipo": "menu",
         "valor": opcoes[0] if opcoes else "", "opcoes": opcoes},
        {"chave": "nome", "rotulo": "Nome:", "tipo": "entry", "placeholder": "Ex: Minha Casa, Supermercado Central..."},
    ], confirmar, texto_ok="Selecionar", largura=420)


def abrir_dialogo_adicionar_admin(est):
    """Abre diálogo para escolher tipo de área administrativa e nome, depois ativa modo desenho."""
    if est["M"] is None:
        return

    def confirmar(valores):
        tipo = valores.get("tipo_admin")
        nome = valores.get("nome", "").strip()
        if not tipo:
            return "Selecione um tipo de área administrativa."
        if not nome:
            return "Digite um nome para a área."

        # Extrai o código do tipo da string (ex: "🏳 País (pais)" -> "pais")
        import re
        match = re.search(r'\((\w+)\)$', tipo)
        if match:
            tipo_codigo = match.group(1)
        else:
            return "Tipo inválido."

        # Ativa a ferramenta de desenho para o território escolhido.
        escolher_ferramenta(est, tipo_codigo)
        est["lbl_dica"].configure(text=f"Desenhe o polígono de {md.TIPOS[tipo_codigo]['rotulo'].lower()}: {nome}")
        est["nome_pendente_admin"] = nome
        return None

    opcoes = []
    for t in md.TIPOS_ADMIN:
        if t in md.TIPOS:
            info = md.TIPOS[t]
            opcoes.append(f"{info['icone']} {info['rotulo']} ({t})")

    est["jan"].pedir_campos("🏛 Adicionar Área Administrativa", [
        {"chave": "tipo_admin", "rotulo": "Divisão administrativa:", "tipo": "menu",
         "valor": opcoes[0] if opcoes else "", "opcoes": opcoes},
        {"chave": "nome", "rotulo": "Nome do território:", "tipo": "entry",
         "placeholder": "Ex.: Brasil, Goiás, Goiânia, Centro..."},
    ], confirmar, texto_ok="Começar desenho", largura=460)


def _overlay_aberto(est):
    ov = est["jan"].overlay
    return ov is not None and ov.winfo_exists()


def _mundo(est, e):
    M = est["M"]
    x, y = t2p(est, e.x, e.y)
    return md.limitar(x, 0.0, M["L"]), md.limitar(y, 0.0, M["A"])


def _encaixar(est, wx, wy, ignorar=None):
    """Gruda no vértice vizinho (≤ 7 px) de outro polígono/linha — bordas e trilhos ficam colados."""
    M, z = est["M"], est["zoom"]
    tol = 7.0 / z
    melhor, bd = None, tol
    for tipo in md.ORDEM_DESENHO:
        if md.familia(tipo) == "ponto" or not est["camadas"][tipo].get():
            continue
        for ident in md.consultar(M, tipo, wx - tol, wy - tol, wx + tol, wy + tol):
            if ident == ignorar:
                continue
            for px, py in M["els"][ident]["pts"]:
                d = math.hypot(px - wx, py - wy)
                if d < bd:
                    melhor, bd = (px, py), d
    return melhor if melhor else (wx, wy)


def _encaixar_trilho(est, wx, wy):
    M, tol = est["M"], 9.0 / est["zoom"]
    melhor, bd = None, tol
    for ident in md.consultar(M, "trem", wx - tol, wy - tol, wx + tol, wy + tol):
        d, _, _, q = md.segmento_mais_proximo(M["els"][ident]["pts"], wx, wy)
        if d < bd:
            melhor, bd = q, d
    return melhor if melhor else (wx, wy)


def acertar(est, sx, sy):
    """Id do elemento sob o cursor (de cima para baixo), respeitando camadas e zoom."""
    M, z = est["M"], est["zoom"]
    wx, wy = t2p(est, sx, sy)
    for tipo in reversed(md.ORDEM_DESENHO):
        if not est["camadas"][tipo].get():
            continue
        fam = md.familia(tipo)
        if fam == "ponto":
            if z < md.TIPOS[tipo]["zoom_min"]:
                continue
            # A seleção considera toda a área ocupada, não apenas o centro do ícone.
            candidatos = [ident for ident, item in M["els"].items() if item["tipo"] == tipo]
            for i in reversed(candidatos):
                el = M["els"][i]
                largura_m = max(0.1, float(el.get("props", {}).get("largura_m", 10.0) or 10.0))
                comprimento_m = max(0.1, float(el.get("props", {}).get("comprimento_m", 10.0) or 10.0))
                largura_km = max(largura_m / 1000.0, 14.0 / z)
                altura_km = max(comprimento_m / 1000.0, 14.0 / z)
                px, py = el["pts"][0]
                if abs(wx - px) <= largura_km / 2 and abs(wy - py) <= altura_km / 2:
                    return i
        elif fam == "linha":
            tol = 7.0 / z
            melhor, bd = None, tol
            for i in md.consultar(M, tipo, wx - tol, wy - tol, wx + tol, wy + tol):
                d = md.segmento_mais_proximo(M["els"][i]["pts"], wx, wy)[0]
                if d < bd:
                    melhor, bd = i, d
            if melhor:
                return melhor
        else:
            tol = 7.0 / z
            achados = []
            for i in md.consultar(M, tipo, wx - tol, wy - tol, wx + tol, wy + tol):
                bb = M["bb"][i]
                if max(bb[2] - bb[0], bb[3] - bb[1]) * z < 3:
                    if math.hypot((bb[0] + bb[2]) / 2 - wx, (bb[1] + bb[3]) / 2 - wy) < 9.0 / z:
                        achados.append((0.0, i))
                    continue
                pts = M["els"][i]["pts"]
                if md.ponto_em_poligono(md.prep_de(M, i), wx, wy) or \
                        md.segmento_mais_proximo(pts, wx, wy, True)[0] < tol:
                    achados.append((md.area_poligono(pts), i))
            if achados:
                return min(achados)[1]
    return None


def _vertice_sob_cursor(est, sx, sy):
    el = est["M"]["els"].get(est["sel"]) if est["sel"] else None
    if el is None or md.familia(el["tipo"]) == "ponto":
        return None
    for i, (x, y) in enumerate(el["pts"]):
        tx, ty = p2t(est, x, y)
        if abs(tx - sx) <= 7 and abs(ty - sy) <= 7:
            return i
    return None


def pressionar(est, e):
    est["tela"].focus_set()
    if est["M"] is None or _overlay_aberto(est):
        return
    ferr = est["ferramenta"]
    if ferr == "selecionar":
        i = _vertice_sob_cursor(est, e.x, e.y)
        if i is not None:
            el = est["M"]["els"][est["sel"]]
            est["arrasto"] = {"tipo": "vertice", "idx": i, "antes": copy.deepcopy(el), "moveu": False}
            return
        hit = acertar(est, e.x, e.y)
        if hit:
            if hit != est["sel"]:
                est["sel"] = hit
                atualizar_info(est)
                atualizar_botoes(est)
                agendar(est)
            wx, wy = _mundo(est, e)
            est["arrasto"] = {"tipo": "mover", "x0": wx, "y0": wy,
                              "antes": copy.deepcopy(est["M"]["els"][hit]), "moveu": False}
        else:
            if est["sel"]:
                est["sel"] = None
                atualizar_info(est)
                atualizar_botoes(est)
            iniciar_pan(est, e)
            agendar(est)
        return
    wx, wy = _mundo(est, e)
    if ferr == "medir":
        est["medindo"].append(list(_encaixar(est, wx, wy)))
        atualizar_info(est)
        agendar(est)
    elif ferr == "colocar_ponto":
        # Modo especial: coloca um ponto do tipo/nome escolhido no diálogo
        if "ponto_pendente" in est and est["ponto_pendente"]:
            pendente = est["ponto_pendente"]
            colocar_ponto_com_nome(est, pendente["tipo"], pendente["nome"], wx, wy)
            # Volta para a ferramenta anterior
            if "ferramenta_anterior" in est:
                escolher_ferramenta(est, est["ferramenta_anterior"])
            else:
                escolher_ferramenta(est, "selecionar")
            est["ponto_pendente"] = None
        else:
            escolher_ferramenta(est, "selecionar")
    elif md.familia(ferr) == "ponto":
        colocar_ponto(est, ferr, wx, wy)
    else:
        est["rascunho"].append(list(_encaixar(est, wx, wy)))
        agendar(est)


def arrastar(est, e):
    if est["M"] is None:
        return
    a = est["arrasto"]
    if a is None:
        mover_pan(est, e)
        return
    M = est["M"]
    el = M["els"].get(est["sel"])
    if el is None:
        return
    wx, wy = _mundo(est, e)
    if a["tipo"] == "vertice":
        nx, ny = _encaixar(est, wx, wy, ignorar=el["id"])
        el["pts"][a["idx"]] = [round(nx, 4), round(ny, 4)]
        a["moveu"] = True
    else:
        dx, dy = wx - a["x0"], wy - a["y0"]
        if not a["moveu"] and math.hypot(dx, dy) * est["zoom"] < 3:
            return
        bb = md.bbox_pontos(a["antes"]["pts"])
        dx = md.limitar(dx, -bb[0], M["L"] - bb[2])
        dy = md.limitar(dy, -bb[1], M["A"] - bb[3])
        el["pts"] = [[round(x + dx, 4), round(y + dy, 4)] for x, y in a["antes"]["pts"]]
        a["moveu"] = True
    agendar(est)


def soltar(est, e):
    a = est["arrasto"]
    est["arrasto"] = None
    est["pan"] = None
    if a is None or est["M"] is None or not a["moveu"]:
        return
    el = est["M"]["els"].get(est["sel"])
    if el is None:
        return
    md.elemento_reindexar(est["M"], el["id"])
    registrar(est, {"op": "mod", "antes": a["antes"], "depois": copy.deepcopy(el)})
    atualizar_info(est)
    agendar(est)


def inserir_vertice(est, e):
    est["tela"].focus_set()
    M = est["M"]
    if M is None or est["ferramenta"] != "selecionar" or est["sel"] not in M["els"] or _overlay_aberto(est):
        return
    el = M["els"][est["sel"]]
    fam = md.familia(el["tipo"])
    if fam == "ponto":
        return
    wx, wy = _mundo(est, e)
    d, i, _, q = md.segmento_mais_proximo(el["pts"], wx, wy, fechado=(fam == "poligono"))
    if d * est["zoom"] > 9:
        return
    antes = copy.deepcopy(el)
    el["pts"].insert(i + 1, [round(q[0], 4), round(q[1], 4)])
    md.elemento_reindexar(M, el["id"])
    registrar(est, {"op": "mod", "antes": antes, "depois": copy.deepcopy(el)})
    agendar(est)


def botao_direito(est, e):
    M = est["M"]
    if M is None or _overlay_aberto(est):
        return
    if est["ferramenta"] == "selecionar":
        i = _vertice_sob_cursor(est, e.x, e.y)
        el = M["els"].get(est["sel"]) if est["sel"] else None
        if i is not None and el is not None:
            minimo = md.MIN_PONTOS[md.familia(el["tipo"])]
            if len(el["pts"]) > minimo:
                antes = copy.deepcopy(el)
                del el["pts"][i]
                md.elemento_reindexar(M, el["id"])
                registrar(est, {"op": "mod", "antes": antes, "depois": copy.deepcopy(el)})
                atualizar_info(est)
                agendar(est)
            else:
                est["lbl_status"].configure(text=f"Não é possível: {el['tipo']} precisa de ao menos {minimo} pontos.")
        return
    if est["ferramenta"] == "medir":
        est["medindo"] = []
        atualizar_info(est)
        agendar(est)
        return
    concluir_desenho(est)


def duplo_clique(est, e):
    M = est["M"]
    if M is None or _overlay_aberto(est):
        return
    if est["ferramenta"] == "selecionar":
        hit = acertar(est, e.x, e.y)
        if hit:
            est["sel"] = hit
            atualizar_info(est)
            atualizar_botoes(est)
            editar_selecionado(est)
    elif est["ferramenta"] != "medir" and md.familia(est["ferramenta"]) != "ponto":
        concluir_desenho(est)


def movimento(est, e):
    M = est["M"]
    if M is None:
        return
    est["mouse"] = (e.x, e.y)
    wx, wy = t2p(est, e.x, e.y)
    txt = f"x {md.fmt_dec(wx, 3)} km · y {md.fmt_dec(wy, 3)} km"
    if 0 <= wx <= M["L"] and 0 <= wy <= M["A"]:
        amostra = md.terreno_amostrar(M["terreno_l"], M["L"], M["A"], wx, wy,
                                      M["terreno_params"].get("altitude_max_m", md.ALTITUDE_MAXIMA_PADRAO))
        if amostra:
            txt += "  ·  água" if amostra["agua"] else f"  ·  terra, ~{md.fmt_int(amostra['altitude_m'])} m"
    mpp = 1000.0 / est["zoom"]
    txt += f"  ·  zoom {md.fmt_dec(est['zoom'], 2)} px/km (1 px ≈ {md.formatar_dist(mpp / 1000)})"
    est["lbl_status"].configure(text=txt)
    if est["rascunho"] or (est["ferramenta"] == "medir" and est["medindo"]):
        agendar(est)


# ======================================================================
#  CRIAR / EDITAR / EXCLUIR ELEMENTOS
# ======================================================================

def adicionar(est, el):
    md.elemento_inserir(est["M"], el)
    registrar(est, {"op": "add", "el": copy.deepcopy(el)})


def selecionar(est, ident):
    est["sel"] = ident
    atualizar_info(est)
    atualizar_botoes(est)
    agendar(est)


def colocar_ponto(est, tipo, wx, wy):
    """Coloca um ponto com nome automático."""
    colocar_ponto_com_nome(est, tipo, None, wx, wy)


def colocar_ponto_com_nome(est, tipo, nome_personalizado, wx, wy):
    """Coloca um ponto com nome personalizado ou automático."""
    M = est["M"]
    if tipo == "estacao":
        wx, wy = _encaixar_trilho(est, wx, wy)
    props = md.props_padrao(tipo)
    if tipo == "casa":
        props["moradores"] = est["ultimo_moradores"]
    nome = nome_personalizado if nome_personalizado else md.nome_automatico(M, tipo)
    el = md.novo_elemento(tipo, [(wx, wy)], nome, props)
    adicionar(est, el)
    selecionar(est, el["id"])
    amostra = md.terreno_amostrar(M["terreno_l"], M["L"], M["A"], wx, wy)
    if amostra and amostra["agua"]:
        est["lbl_status"].configure(text=f"⚠ {md.TIPOS[tipo]['rotulo']} colocado(a) sobre a água.")
    if tipo != "casa":
        editar_selecionado(est)


def concluir_desenho(est):
    tipo, pts = est["ferramenta"], est["rascunho"]
    if tipo in ("selecionar", "medir") or md.familia(tipo) == "ponto":
        return
    minimo = md.MIN_PONTOS[md.familia(tipo)]
    if len(pts) < minimo:
        est["rascunho"] = []
        est["lbl_status"].configure(text=f"{md.TIPOS[tipo]['rotulo']} precisa de ao menos {minimo} pontos — desenho cancelado.")
        agendar(est)
        return

    # Usa nome personalizado se houver (para áreas administrativas)
    nome = est.get("nome_pendente_admin") or md.nome_automatico(est["M"], tipo)
    if "nome_pendente_admin" in est:
        del est["nome_pendente_admin"]

    el = md.novo_elemento(tipo, pts, nome)
    est["rascunho"] = []
    adicionar(est, el)
    selecionar(est, el["id"])
    editar_selecionado(est)


def editar_selecionado(est):
    M = est["M"]
    el = M["els"].get(est["sel"]) if M and est["sel"] else None
    if el is None:
        return
    antes = copy.deepcopy(el)

    def confirmar(valores):
        nome, props, erro = md.props_de_valores(el["tipo"], valores)
        if erro:
            return erro
        atual = M["els"][el["id"]]
        atual["nome"], atual["props"] = nome, props
        if el["tipo"] == "casa":
            est["ultimo_moradores"] = props["moradores"]
        md.elemento_reindexar(M, el["id"])
        registrar(est, {"op": "mod", "antes": antes, "depois": copy.deepcopy(atual)})
        atualizar_info(est)
        agendar(est)

    est["jan"].pedir_campos(f"{md.TIPOS[el['tipo']]['icone']} {md.TIPOS[el['tipo']]['rotulo']}",
                            md.campos_formulario(el["tipo"], el["nome"], el["props"]),
                            confirmar, texto_ok="Salvar")


def excluir_selecionado(est):
    M = est["M"]
    if M is None or not est["sel"] or est["sel"] not in M["els"] or _overlay_aberto(est):
        return
    el = md.elemento_remover(M, est["sel"])
    registrar(est, {"op": "del", "el": copy.deepcopy(el)})
    est["sel"] = None
    atualizar_info(est)
    agendar(est)


def formulario_povoar(est):
    M = est["M"]
    el = M["els"].get(est["sel"]) if M and est["sel"] else None
    if el is None or md.familia(el["tipo"]) != "poligono":
        return

    def confirmar(v):
        try:
            n = int(float(v["quantidade"].replace(",", ".")))
            moradores = int(float(v["moradores"].replace(",", ".")))
        except ValueError:
            return "Informe números inteiros."
        if not 1 <= n <= 20000:
            return "A quantidade deve ficar entre 1 e 20.000."
        if moradores < 0:
            return "Moradores não pode ser negativo."
        novos = md.gerar_casas(M, el["id"], n, moradores, evitar_agua=bool(v["evitar_agua"]))
        if not novos:
            return "Não foi possível sortear casas dentro do polígono."
        for casa in novos:
            md.elemento_inserir(M, casa)
        registrar(est, {"op": "lote", "itens": [{"op": "add", "el": copy.deepcopy(c)} for c in novos]})
        est["lbl_status"].configure(text=f"{len(novos)} casas geradas em “{el['nome']}”.")
        atualizar_info(est)
        agendar(est)

    est["jan"].pedir_campos(f"Povoar “{el['nome']}” com casas", [
        {"chave": "quantidade", "rotulo": "Quantidade de casas:", "tipo": "entry", "valor": 200},
        {"chave": "moradores", "rotulo": "Moradores por casa:", "tipo": "entry", "valor": 4},
        {"chave": "evitar_agua", "rotulo": "Evitar áreas de água", "tipo": "check", "valor": True}],
        confirmar, texto_ok="Gerar", altura=220)


# ======================================================================
#  INFORMAÇÕES
# ======================================================================

def _linhas_planeta(est):
    p = _planeta_do_mapa(est)
    if not p:
        return ["Planeta: —"]
    return [f"Planeta: {p['nome']} (Ø {md.fmt_int(p.get('diametro_km', 0))} km)",
            f"Dia: {p.get('horas_dia', 24):g} h · ano: {p.get('dias_ano', 365):g} dias"]


def _texto_medicao(est):
    pts = est["medindo"]
    km = md.comprimento_polilinha(pts)
    linhas = ["📏 MEDIÇÃO", f"Pontos: {len(pts)}", f"Distância: {md.formatar_dist(km)}", "", "Tempo de viagem:"]
    hd = _horas_dia(est)
    for nome, v in VELOCIDADES:
        linhas.append(f"  {nome} ({v:g} km/h): {md.formatar_duracao(km / v, hd)}")
    linhas += ["", f"(dia do planeta: {hd:g} h)"]
    return "\n".join(linhas)


def _texto_mapa(est):
    M = est["M"]
    esp = _por_id(_especies(est), M["meta"].get("especie_id"))
    casas = [e for e in M["els"].values() if e["tipo"] == "casa"]
    moradores = sum(int(e["props"].get("moradores", 0) or 0) for e in casas)
    linhas = [f"🗺 {M['meta']['nome']}", f"Espécie: {esp['nome'] if esp else '—'}"] + _linhas_planeta(est)
    linhas += [f"Extensão: {md.fmt_int(M['L'])} × {md.fmt_int(M['A'])} km", ""]
    for t in ("pais", "estado", "cidade", "bairro", "area"):
        n = md.contar(M, t)
        if n:
            linhas.append(f"{md.TIPOS[t]['rotulo']}s: {n}")
    linhas.append(f"Casas: {md.fmt_int(len(casas))} · moradores nelas: {md.fmt_int(moradores)}")
    for t, (n, km) in md.comprimentos_por_tipo(M).items():
        linhas.append(f"{md.TIPOS[t]['rotulo']}: {n} · {md.formatar_dist(km)}")
    return "\n".join(linhas)


def _texto_elemento(est, el):
    M, tipo, props = est["M"], el["tipo"], el["props"]
    fam = md.familia(tipo)
    linhas = [f"{md.TIPOS[tipo]['icone']} {md.TIPOS[tipo]['rotulo'].upper()} · {el['nome']}"]
    if fam == "ponto":
        x, y = el["pts"][0]
        linhas.append(f"Posição: ({md.fmt_dec(x, 3)}, {md.fmt_dec(y, 3)}) km")
        a = md.terreno_amostrar(M["terreno_l"], M["L"], M["A"], x, y)
        if a:
            linhas.append("Local: água" if a["agua"] else f"Altitude: ~{md.fmt_int(a['altitude_m'])} m")
        largura_m = float(props.get("largura_m", 10.0) or 10.0)
        comprimento_m = float(props.get("comprimento_m", 10.0) or 10.0)
        linhas.append(f"Área ocupada: {md.fmt_dec(largura_m, 1)} × {md.fmt_dec(comprimento_m, 1)} m")
        if tipo == "casa":
            linhas.append(f"Moradores: {props.get('moradores', 0)}")
    elif fam == "linha":
        km = md.comprimento_polilinha(el["pts"])
        linhas += [f"Comprimento: {md.formatar_dist(km)}", f"Vértices: {len(el['pts'])}"]
        v = float(props.get("velocidade_kmh", 0) or 0)
        if v > 0:
            linhas.append(f"Viagem a {v:g} km/h: {md.formatar_duracao(km / v, _horas_dia(est))}")
    else:
        linhas += [f"Área: {md.fmt_dec(md.area_poligono(el['pts']), 2)} km²",
                   f"Perímetro: {md.formatar_dist(md.comprimento_polilinha(el['pts'], True))}",
                   f"Vértices: {len(el['pts'])}"]
        if tipo == "area":
            linhas.append(f"Categoria: {props.get('categoria', '')}")
        if tipo == "cidade" and props.get("capital"):
            linhas.append("★ Capital")
        if tipo == "pais":
            linhas += [f"Governo: {props.get('governo') or '—'}", f"Moeda: {props.get('moeda') or '—'}"]
        if tipo in md.TIPOS_ADMIN:
            d = md.calcular_arvore(M)["poligonos"].get(el["id"])
            if d:
                linhas += ["", f"População: {md.fmt_int(d['pop'])}",
                           f"Densidade: {md.fmt_dec(d['densidade'], 1)} hab/km²",
                           f"Casas: {md.fmt_int(d['n_casas'])}"]
                if d["pc"] > 0:
                    linhas += [f"PIB per capita: {md.fmt_dec(d['pc'], 2)}", f"PIB: {md.fmt_int(d['pib'])}"]
                if d["filhos"]:
                    linhas.append("Contém: " + ", ".join(f"{n} {md.TIPOS[t]['rotulo'].lower()}(s)" for t, n in d["filhos"].items()))
                pai = M["els"].get(d["pai"]) if d["pai"] else None
                if pai:
                    linhas.append(f"Dentro de: {pai['nome']}")
    if props.get("descricao"):
        linhas += ["", props["descricao"]]
    return "\n".join(linhas)


def atualizar_info(est):
    M = est["M"]
    if M is None:
        texto = "Crie um mapa para começar.\nCada mapa pertence a uma espécie e ao planeta dela."
    elif est["ferramenta"] == "medir" and est["medindo"]:
        texto = _texto_medicao(est)
    elif est["sel"] and est["sel"] in M["els"]:
        texto = _texto_elemento(est, M["els"][est["sel"]])
    else:
        texto = _texto_mapa(est)
    est["lbl_info"].configure(text=texto)


# ======================================================================
#  FORMULÁRIOS DE MAPA
# ======================================================================

def _planetas_da_especie(est, nome_especie):
    esp = next((e for e in _especies(est) if e["nome"] == nome_especie), None)
    todos = _planetas(est)
    if esp is None:
        return todos
    return [p for p in todos if _planeta_tem_especie(p, esp["id"])] or todos


def _aplicar_escala(est, valor_escala, nome_planeta, widgets):
    escala = ESCALAS.get(valor_escala)
    if escala == "custom":
        return
    if escala is None:
        p = next((x for x in _planetas(est) if x["nome"] == nome_planeta), None)
        circ = _circunferencia_km(p) if p else math.pi * 12742.0
        escala = (round(circ, 1), round(circ / 2, 1))
    for chave, v in (("largura_km", escala[0]), ("altura_km", escala[1])):
        widgets[chave].delete(0, "end")
        widgets[chave].insert(0, f"{v:.1f}".rstrip("0").rstrip("."))


def _campos_vinculo(est, nome_atual, especie_atual, planeta_atual):
    especies = _especies(est)
    esp = _por_id(especies, especie_atual)
    nome_esp = esp["nome"] if esp else SEM
    opcoes_esp = [SEM] + [e["nome"] for e in especies]
    opcoes_pl = [p["nome"] for p in _planetas_da_especie(est, nome_esp)] or [SEM]
    pl = _por_id(_planetas(est), planeta_atual)
    return [
        {"chave": "nome", "rotulo": "Nome do mapa:", "tipo": "entry", "valor": nome_atual},
        {"chave": "especie", "rotulo": "Espécie dona do mapa:", "tipo": "menu", "opcoes": opcoes_esp, "valor": nome_esp},
        {"chave": "planeta", "rotulo": "Planeta da espécie:", "tipo": "menu", "opcoes": opcoes_pl,
         "valor": pl["nome"] if pl else opcoes_pl[0]},
    ]


def _ids_do_vinculo(est, valores):
    esp = next((e for e in _especies(est) if e["nome"] == valores["especie"]), None)
    pl = next((p for p in _planetas(est) if p["nome"] == valores["planeta"]), None)
    return (esp["id"] if esp else ""), (pl["id"] if pl else "")


def _ao_mudar_vinculo(est, chave, valor, widgets):
    if chave == "especie":
        nomes = [p["nome"] for p in _planetas_da_especie(est, valor)] or [SEM]
        widgets["planeta"].configure(values=nomes)
        widgets["planeta"].set(nomes[0])
        esp = next((e for e in _especies(est) if e["nome"] == valor), None)
        if esp:
            pl = next((p for p in _planetas(est) if _planeta_tem_especie(p, esp["id"])), None)
            if pl:
                widgets["planeta"].set(pl["nome"])


def formulario_novo_mapa(est):
    if _overlay_aberto(est):
        return
    n = len(_lista_mapas(est)) + 1
    especies = _especies(est)
    esp0 = especies[0]["id"] if especies else ""
    pl0 = next((p["id"] for p in _planetas(est) if esp0 and _planeta_tem_especie(p, esp0)), "")
    campos = _campos_vinculo(est, f"Mapa {n}", esp0, pl0)
    campos += [
        {"chave": "escala", "rotulo": "Escala do mapa:", "tipo": "menu", "opcoes": list(ESCALAS), "valor": "Região (4.000 × 2.000 km)"},
        {"chave": "largura_km", "rotulo": "Largura (km):", "tipo": "entry", "valor": 4000},
        {"chave": "altura_km", "rotulo": "Altura (km):", "tipo": "entry", "valor": 2000},
        {"chave": "forma", "rotulo": "Forma do terreno:", "tipo": "menu", "opcoes": md.FORMAS, "valor": md.FORMAS[0]},
        {"chave": "agua_pct", "rotulo": "Água (%):", "tipo": "entry", "valor": 45},
        {"chave": "semente", "rotulo": "Semente (mesma semente = mesmo terreno):", "tipo": "entry",
         "valor": random.randint(1000, 999999)},
    ]

    def ao_mudar(chave, valor, widgets):
        _ao_mudar_vinculo(est, chave, valor, widgets)
        if chave in ("escala", "planeta", "especie"):
            _aplicar_escala(est, widgets["escala"].get(), widgets["planeta"].get(), widgets)

    def confirmar(v):
        nome = v["nome"].strip()
        if not nome:
            return "Digite um nome."
        if any(m["nome"].casefold() == nome.casefold() for m in _lista_mapas(est)):
            return "Já existe um mapa com esse nome."
        try:
            L = float(v["largura_km"].replace(",", "."))
            A = float(v["altura_km"].replace(",", "."))
            agua = float(v["agua_pct"].replace(",", "."))
        except ValueError:
            return "Largura, altura e água precisam ser números."
        if not (1 <= L <= LIMITE_KM and 1 <= A <= LIMITE_KM):
            return f"Largura e altura devem ficar entre 1 e {md.fmt_int(LIMITE_KM)} km."
        if not 1 <= agua <= 99:
            return "A água deve ficar entre 1% e 99%."
        especie_id, planeta_id = _ids_do_vinculo(est, v)
        semente = int(v["semente"]) if v["semente"].strip().lstrip("-").isdigit() else (v["semente"].strip() or 1)
        meta = novo_mapa(nome, est["jan"].historia(), planeta_id, especie_id, L, A)
        _lista_mapas(est).append(meta)
        salvar_agora(est, forcar=True)
        est["M"] = md.mapa_montar(est["jan"].historia()["id"], meta, {"elementos": []})
        params = {"semente": semente, "agua_pct": agua, "rugosidade": 0.5, "forma": v["forma"],
                  "altitude_max_m": md.ALTITUDE_MAXIMA_PADRAO}
        _gerar_terreno(est, params)
        md.mapa_salvar(est["M"])
        historias.atualizar(backup=False)
        est["sel"] = None
        est["desfazer"].clear()
        est["refazer"].clear()
        est["rascunho"], est["medindo"] = [], []
        ajustar_vista(est, agendar_desenho=False)
        est["M"]["vista"] = _vista_atual(est)
        listar_mapas(est)
        atualizar_info(est)
        atualizar_botoes(est)
        agendar(est)

    est["jan"].pedir_campos("Novo mapa", campos, confirmar, texto_ok="Criar", ao_mudar=ao_mudar, altura=440)


def formulario_propriedades(est):
    M = est["M"]
    if M is None or _overlay_aberto(est):
        return
    meta = M["meta"]
    campos = _campos_vinculo(est, meta["nome"], meta.get("especie_id", ""), meta.get("planeta_id", ""))

    def confirmar(v):
        nome = v["nome"].strip()
        if not nome:
            return "Digite um nome."
        if any(m is not meta and m["nome"].casefold() == nome.casefold() for m in _lista_mapas(est)):
            return "Já existe um mapa com esse nome."
        meta["nome"] = nome
        meta["especie_id"], meta["planeta_id"] = _ids_do_vinculo(est, v)
        historias.atualizar(backup=False)
        listar_mapas(est)
        atualizar_info(est)

    est["jan"].pedir_campos("Propriedades do mapa", campos, confirmar, texto_ok="Salvar",
                            ao_mudar=lambda c, val, w: _ao_mudar_vinculo(est, c, val, w), altura=230)


def excluir_mapa(est):
    M = est["M"]
    if M is None or _overlay_aberto(est):
        return
    if not messagebox.askyesno("Excluir mapa", f"Excluir o mapa “{M['meta']['nome']}” e tudo o que há nele?\n"
                                               "Esta ação não pode ser desfeita.", parent=est["tl"]):
        return
    storage.excluir_mapa(M["historia_id"], M["id"])
    _lista_mapas(est).remove(M["meta"])
    est["M"] = None
    est["sel"] = None
    est["sujo"] = False
    est["desfazer"].clear()
    est["refazer"].clear()
    historias.atualizar(backup=False)
    listar_mapas(est)
    mapas = _lista_mapas(est)
    if mapas:
        abrir_mapa(est, mapas[0])
    else:
        atualizar_info(est)
        atualizar_botoes(est)
        agendar(est)


# ======================================================================
#  TERRENO
# ======================================================================

def _gerar_terreno(est, params):
    M = est["M"]
    img = md.terreno_gerar(M["L"], M["A"], params["semente"], params["agua_pct"],
                           params["rugosidade"], params["forma"])
    md.terreno_definir(M, img, params)
    md.terreno_salvar(M)


def formulario_terreno(est):
    M = est["M"]
    if M is None or _overlay_aberto(est):
        return
    p = M["terreno_params"] or {}

    def confirmar(v):
        try:
            agua = float(v["agua_pct"].replace(",", "."))
            rug = float(v["rugosidade"].replace(",", "."))
            alt = float(v["altitude_max_m"].replace(",", "."))
        except ValueError:
            return "Água, rugosidade e altitude precisam ser números."
        if not 1 <= agua <= 99:
            return "A água deve ficar entre 1% e 99%."
        if not 0.2 <= rug <= 0.8:
            return "A rugosidade deve ficar entre 0,2 e 0,8."
        if alt <= 0:
            return "A altitude máxima deve ser positiva."
        s = v["semente"].strip()
        semente = int(s) if s.lstrip("-").isdigit() else (s or 1)
        _gerar_terreno(est, {"semente": semente, "agua_pct": agua, "rugosidade": rug,
                             "forma": v["forma"], "altitude_max_m": alt})
        marcar_sujo(est)
        est["lbl_status"].configure(text="Terreno regenerado. Os elementos já desenhados não mudam de lugar.")
        atualizar_info(est)
        agendar(est)

    est["jan"].pedir_campos("🌍 Gerar / refazer terreno", [
        {"chave": "forma", "rotulo": "Forma:", "tipo": "menu", "opcoes": md.FORMAS, "valor": p.get("forma", md.FORMAS[0])},
        {"chave": "agua_pct", "rotulo": "Água (%):", "tipo": "entry", "valor": p.get("agua_pct", 45)},
        {"chave": "rugosidade", "rotulo": "Rugosidade (0,2 suave · 0,8 acidentado):", "tipo": "entry", "valor": p.get("rugosidade", 0.5)},
        {"chave": "altitude_max_m", "rotulo": "Altitude máxima (m):", "tipo": "entry",
         "valor": p.get("altitude_max_m", md.ALTITUDE_MAXIMA_PADRAO)},
        {"chave": "semente", "rotulo": "Semente (altere para um terreno novo):", "tipo": "entry",
         "valor": p.get("semente", random.randint(1000, 999999))}],
        confirmar, texto_ok="Gerar", altura=330)


# ======================================================================
#  RELATÓRIO
# ======================================================================

COLUNAS = [("Nome", 30), ("Tipo", 8), ("Área km²", 14), ("População", 13),
           ("hab/km²", 10), ("PIB", 16), ("PIB/hab", 11), ("Casas", 8)]


def _linhas_tabela(M):
    linhas = []
    for nivel, d in md.linhas_relatorio(M):
        linhas.append([("   " * nivel + d["nome"]), md.TIPOS[d["tipo"]]["rotulo"], md.fmt_dec(d["area"], 1),
                       md.fmt_int(d["pop"]), md.fmt_dec(d["densidade"], 1), md.fmt_int(d["pib"]),
                       md.fmt_dec(d["pc"], 2), md.fmt_int(d["n_casas"])])
    return linhas


def _texto_relatorio(est):
    M = est["M"]
    corpo = _linhas_tabela(M)
    cab = "".join(n.ljust(w) if i < 2 else n.rjust(w) for i, (n, w) in enumerate(COLUNAS))
    out = [f"RELATÓRIO — {M['meta']['nome']}", "", cab, "─" * len(cab)]
    for lin in corpo:
        out.append("".join((c[:w - 1].ljust(w) if i < 2 else c.rjust(w)) for i, (c, (_, w)) in enumerate(zip(lin, COLUNAS))))
    if not corpo:
        out.append("(nenhum país, cidade ou bairro desenhado ainda)")
    calc = md.calcular_arvore(M)
    n_orf, pop_orf = calc["orfas"]
    out += ["", f"Casas fora de qualquer território: {md.fmt_int(n_orf)} ({md.fmt_int(pop_orf)} moradores)", "",
            "REDES E LINHAS"]
    comp = md.comprimentos_por_tipo(M)
    for t, (n, km) in comp.items():
        out.append(f"  {md.TIPOS[t]['rotulo']}: {n} · {md.formatar_dist(km)}")
    if not comp:
        out.append("  (nenhuma)")
    out += ["", "PIB = população × PIB per capita (do próprio território ou herdado do que o contém).",
            "Áreas e distâncias são planas (projeção simples)."]
    return "\n".join(out)


def mostrar_relatorio(est):
    M = est["M"]
    if M is None or _overlay_aberto(est):
        return
    jan, tl = est["jan"], est["tl"]
    ov = ctk.CTkFrame(tl, corner_radius=12, border_width=2)
    ov.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.8, relheight=0.8)
    ov.lift()
    jan.overlay = ov
    ov.grid_columnconfigure(0, weight=1)
    ov.grid_rowconfigure(0, weight=1)
    caixa = ctk.CTkTextbox(ov, font=("Courier", 12), wrap="none")
    caixa.grid(row=0, column=0, sticky="nsew", padx=12, pady=(12, 6))
    caixa.insert("1.0", _texto_relatorio(est))
    caixa.configure(state="disabled")
    bt = ctk.CTkFrame(ov, fg_color="transparent")
    bt.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 12))
    bt.grid_columnconfigure((0, 1), weight=1)
    ctk.CTkButton(bt, text="Exportar CSV", command=lambda: exportar_csv(est)).grid(row=0, column=0, padx=(0, 5), sticky="ew")
    ctk.CTkButton(bt, text="Fechar", fg_color="gray30", hover_color="gray40",
                  command=jan.fechar_overlay).grid(row=0, column=1, padx=(5, 0), sticky="ew")


def exportar_csv(est):
    M = est["M"]
    caminho = filedialog.asksaveasfilename(
        parent=est["tl"], defaultextension=".csv", filetypes=[("CSV", "*.csv")],
        initialfile=f"{M['meta']['nome']} - relatorio.csv", initialdir=storage.PASTA_PROJETO)
    if not caminho:
        return
    try:
        with open(caminho, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow([n for n, _ in COLUNAS])
            for lin in _linhas_tabela(M):
                w.writerow([lin[0].strip()] + lin[1:])
        est["lbl_status"].configure(text=f"Relatório exportado: {caminho}")
    except OSError as e:
        messagebox.showerror("Exportar CSV", f"Não foi possível salvar o arquivo:\n{e}", parent=est["tl"])
