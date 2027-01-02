import customtkinter as ctk
from datetime import datetime
from tkinter import messagebox

import historias
from widgets import criar_historia, criar_label, vincular_toplevel
from entry_textbox import configurar_entry, configurar_textbox


class Historia:
    """
    Gerencia a HISTÓRIA (singular): listar, criar, selecionar e excluir
    histórias, além do painel de informações e das seções de conteúdo
    (personagens, arcos, capítulos, sistemas de poder e observações).

    Não confundir com `historias.py`, que cuida apenas do carregamento e
    da persistência dos dados em disco.
    """

    def __init__(self, janela, frame_lista, painel_info, frame_lista_conteudo,
                 mostrar_secao, limpar_frame_conteudo, arearolavel,
                 secoes, apos_selecionar=None):

        self.janela = janela
        self.frame_lista = frame_lista
        self.frame_lista_conteudo = frame_lista_conteudo

        self.mostrar_secao = mostrar_secao
        self.limpar_frame_conteudo = limpar_frame_conteudo
        self.arearolavel = arearolavel

        # Lista de tuplas (titulo, chave_lista, callback_selecionar, chave_nome),
        # uma por seção exibida ao selecionar uma história.
        self.secoes = secoes

        self.apos_selecionar = apos_selecionar

        self.historia_selecionada = None

        self._criar_painel_info(painel_info)
        self._criar_janela_criacao()
        #self._criar_janela_edicao()

    # ---------------------------------------------------------------
    # PAINEL DE INFORMAÇÕES
    # ---------------------------------------------------------------

    def _criar_painel_info(self, painel_info):

        self.nome_historia = ctk.CTkLabel(painel_info, text='Nome:')
        self.nome_historia.grid(column=0, row=0, sticky="w", padx=10, pady=5)

        self.arc = ctk.CTkLabel(painel_info, text='Arco:')
        self.arc.grid(column=0, row=1, sticky="w", padx=10, pady=5)

        self.cap = ctk.CTkLabel(painel_info, text='Capitulo:')
        self.cap.grid(column=0, row=2, sticky="w", padx=10, pady=5)

        self.pers = ctk.CTkLabel(painel_info, text='Personagem:')
        self.pers.grid(column=0, row=3, sticky="w", padx=10, pady=5)

        self.ue = ctk.CTkLabel(painel_info, text='Ultima Edição:')
        self.ue.grid(column=0, row=4, sticky="w", padx=10, pady=5)

        self.sp = ctk.CTkLabel(painel_info, text='Sistema(as) de Poder(es):')
        self.sp.grid(column=0, row=5, sticky="w", padx=10, pady=5)

    # ---------------------------------------------------------------
    # LISTAGEM
    # ---------------------------------------------------------------

    def carregar_lista(self):
        for widget in self.frame_lista.winfo_children():
            widget.destroy()

        for indice, historia in enumerate(historias.Historias):
            criar_label(
                historia,
                self.frame_lista,
                self.selecionar,
                self.editar,
                row=indice
            )

    # ---------------------------------------------------------------
    # SELECIONAR
    # ---------------------------------------------------------------

    def selecionar(self, historia):
        self.historia_selecionada = historia

        historia["ultima_edicao"] = datetime.now().strftime("%d/%m/%Y %H:%M:%S")

        self.nome_historia.configure(text=f"Nome: {historia['nome']}")

        qtdarco = len(historia["arcos"])

        if qtdarco <= 1:
            self.arc.configure(text=f"Arco: {qtdarco}")
        else:
            self.arc.configure(text=f"Arcos: {qtdarco}")

        qtdcap = len(historia["capitulos"])

        if qtdcap == 1:
            self.cap.configure(text=f"Capítulo: {qtdcap}")
        else:
            self.cap.configure(text=f"Capítulos: {qtdcap}")

        self.ue.configure(text=f"UE: {historia.get('ultima_edicao', 'Nunca')}")

        qtdper = len(historia["personagens"])

        if qtdper == 1:
            self.pers.configure(text=f"Personagem: {qtdper}")
        else:
            self.pers.configure(text=f"Personagens: {qtdper}")

        qtdsistema = len(historia["sistemas_poder"])

        if historia["sistemas_poder"]:
            if qtdsistema <= 1:
                self.sp.configure(text=f"Sistema de Poder: {qtdsistema}")
            else:
                self.sp.configure(text=f"Sistemas de Poderes: {qtdsistema}")
        else:
            self.sp.configure(text="Sistema P: Nenhum")

        self.limpar_frame_conteudo()

        for titulo, chave_lista, callback, chave_nome in self.secoes:
            self.mostrar_secao(
                self.frame_lista_conteudo,
                titulo,
                historia[chave_lista],
                callback,
                chave_nome
            )

        self.arearolavel()

        if self.apos_selecionar:
            self.apos_selecionar(historia)

    # ---------------------------------------------------------------
    # EXCLUSÃO
    # ---------------------------------------------------------------

    def excluir(self, nome):

        historia = next(
            (h for h in historias.Historias if h["nome"] == nome),
            None
        )

        if historia is None:
            return

        if not messagebox.askyesno(
            "Excluir",
            f'Deseja realmente excluir a história "{nome}"?'
        ):
            return

        historias.Historias.remove(historia)

        historias.atualizar()

        self.historia_selecionada = None

        self.carregar_lista()

        self.limpar_frame_conteudo()

    # ---------------------------------------------------------------
    # JANELA "CRIAR HISTÓRIA"
    # ---------------------------------------------------------------

    def _criar_janela_criacao(self):
        self.toplevel = ctk.CTkToplevel(self.janela)
        vincular_toplevel(self.toplevel, self.janela)
        self.toplevel.geometry("700x500")
        self.toplevel.resizable(False, False)
        self.toplevel.title("Criar história")
        self.toplevel.protocol("WM_DELETE_WINDOW", self.toplevel.withdraw)

        self.toplevel.withdraw()

        self.janela_criacao = ctk.CTkScrollableFrame(self.toplevel)
        self.janela_criacao.pack(fill="both", expand=True)
        self.janela_criacao.grid_columnconfigure(0, weight=1)
        self.janela_criacao.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(self.janela_criacao, text="Criar Historia").grid(
            column=0, row=0, padx=10, pady=10, columnspan=2
        )

        def cabecalho(nome,coluna,linha):
            ctk.CTkLabel(self.janela_criacao,text=f"{nome}:").grid(column=coluna, row=linha,sticky="w",padx=10,pady=5)

        def enter_historia(event):
            self._salvar_criacao()

        cabecalho("Nome", 0, 1)
        self.nome_criacao = ctk.CTkEntry(self.janela_criacao, placeholder_text="Nome da Historia")
        self.nome_criacao.bind("<Return>", enter_historia)
        self.nome_criacao.grid(column=0, row=2, sticky="nsew", columnspan=2, padx=10)
        configurar_entry(self.nome_criacao)

        cabecalho("Descrição", 0, 3)
        self.descricao = ctk.CTkTextbox(self.janela_criacao,height=120)
        self.descricao.grid(column=0, row=4, sticky="nsew", columnspan=2, padx=10, pady=10)
        configurar_textbox(self.descricao)

        cabecalho("Sinopse", 0, 5)
        self.sinopse = ctk.CTkTextbox(self.janela_criacao,height=120)
        self.sinopse.grid(column=0,row=6, sticky="nsew", columnspan=2, padx=10, pady=10)
        configurar_textbox(self.sinopse)

        cabecalho("Gênero", 0, 7)
        self.genero = ctk.CTkEntry(self.janela_criacao,placeholder_text="Ex.: Fantasia, Aventura, Romance")
        self.genero.grid(column=0,row=8, sticky="nsew", columnspan=2, padx=10, pady=10)
        configurar_entry(self.genero)

        cabecalho("Tags",0,9)
        self.tag = ctk.CTkEntry(self.janela_criacao,height=20,placeholder_text="Ex.: Magia, RPG, Medieval")
        self.tag.grid(column=0, row=10, sticky="nsew", columnspan=2, padx=10, pady=10)
        configurar_entry(self.tag)

        cabecalho("Status",0,11)
        self.status = ctk.CTkOptionMenu(self.janela_criacao, values=["Planejamento", "Em desenvolvimento", "Em publicação", "Concluída", "Pausada"])
        self.status.set("Planejamento")
        self.status.grid(column=0, row=12, sticky="nsew", columnspan=2, padx=10, pady=10)

        cabecalho("Classificação indicativa", 0,13)
        self.classificacao = ctk.CTkOptionMenu(self.janela_criacao, values=["Livre", "10 anos", "12 anos", "14 anos", "16 anos", "18 anos"])
        self.classificacao.set("Livre")
        self.classificacao.grid(column=0, row=14, sticky="nsew", columnspan=2, padx=10, pady=10)

        ctk.CTkButton(
            self.janela_criacao, text="Fechar",
            command=lambda: self.toplevel.withdraw()
        ).grid(column=0, row=15, padx=5, pady=10)

        ctk.CTkButton(
            self.janela_criacao, text="Criar Historia",
            command=lambda: self._salvar_criacao()
        ).grid(column=1, row=15, padx=5, pady=10)

    def abrir_criacao(self):
        self.toplevel.deiconify()
        self.toplevel.lift()
        self.toplevel.focus_force()
        self.nome_criacao.focus()

    def _salvar_criacao(self):
        nome = self.nome_criacao.get().strip()

        descricao = self.descricao.get("1.0", "end-1c").strip()
        sinopse = self.sinopse.get("1.0", "end-1c").strip()
        genero = self.genero.get().strip()

        tags = [
            tag.strip()
            for tag in self.tag.get().split(",")
            if tag.strip()
        ]

        status = self.status.get()
        classificacao = self.classificacao.get()

        nova = criar_historia(
            nome,
            descricao,
            sinopse,
            genero,
            tags,
            status,
            classificacao
        )

        if nova is not None:
            self.carregar_lista()

            self.nome_criacao.delete(0, "end")
            self.descricao.delete("1.0", "end")
            self.sinopse.delete("1.0", "end")
            self.genero.delete(0, "end")
            self.tag.delete(0, "end")

            self.status.set("Planejamento")
            self.classificacao.set("Livre")

            self.toplevel.withdraw()

    # ---------------------------------------------------------------
    # EDITAR
    # ---------------------------------------------------------------

    def editar(self, historia):
        self.historia_selecionada_edicao = historia

        # A janela é criada uma única vez e reaproveitada a cada clique em Editar.
        if getattr(self, "toplevel_edicao", None) is None \
                or not self.toplevel_edicao.winfo_exists():
            self._criar_janela_edicao()

        self._preencher_edicao(historia)

        self.toplevel_edicao.deiconify()
        self.toplevel_edicao.lift()
        self.toplevel_edicao.focus_force()
        self.editar_nome_criacao.focus()

    def _criar_janela_edicao(self):
        self.toplevel_edicao = ctk.CTkToplevel(self.janela)
        vincular_toplevel(self.toplevel_edicao, self.janela)
        self.toplevel_edicao.geometry("700x500")
        self.toplevel_edicao.resizable(False, False)
        self.toplevel_edicao.title("Editar história")
        self.toplevel_edicao.protocol("WM_DELETE_WINDOW", self.toplevel_edicao.withdraw)

        self.janela_edicao = ctk.CTkScrollableFrame(self.toplevel_edicao)
        self.janela_edicao.pack(fill="both", expand=True)
        self.janela_edicao.grid_columnconfigure(0, weight=1)
        self.janela_edicao.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(self.janela_edicao, text="Editar Historia").grid(
            column=0, row=0, padx=10, pady=10, columnspan=2
        )

        def cabecalho(nome, coluna, linha):
            ctk.CTkLabel(self.janela_edicao, text=f"{nome}:").grid(
                column=coluna, row=linha, sticky="w", padx=10, pady=5)

        cabecalho("Nome", 0, 1)
        self.editar_nome_criacao = ctk.CTkEntry(self.janela_edicao, placeholder_text="Nome da Historia")
        self.editar_nome_criacao.bind("<Return>", lambda e: self._salvar_edicao())
        self.editar_nome_criacao.grid(column=0, row=2, sticky="nsew", columnspan=2, padx=10)
        configurar_entry(self.editar_nome_criacao)

        cabecalho("Descrição", 0, 3)
        self.editar_descricao = ctk.CTkTextbox(self.janela_edicao, height=120)
        self.editar_descricao.grid(column=0, row=4, sticky="nsew", columnspan=2, padx=10, pady=10)
        configurar_textbox(self.editar_descricao)

        cabecalho("Sinopse", 0, 5)
        self.editar_sinopse = ctk.CTkTextbox(self.janela_edicao, height=120)
        self.editar_sinopse.grid(column=0, row=6, sticky="nsew", columnspan=2, padx=10, pady=10)
        configurar_textbox(self.editar_sinopse)

        cabecalho("Gênero", 0, 7)
        self.editar_genero = ctk.CTkEntry(self.janela_edicao, placeholder_text="Ex.: Fantasia, Aventura, Romance")
        self.editar_genero.grid(column=0, row=8, sticky="nsew", columnspan=2, padx=10, pady=10)
        configurar_entry(self.editar_genero)

        cabecalho("Tags", 0, 9)
        self.editar_tag = ctk.CTkEntry(self.janela_edicao, height=20, placeholder_text="Ex.: Magia, RPG, Medieval")
        self.editar_tag.grid(column=0, row=10, sticky="nsew", columnspan=2, padx=10, pady=10)
        configurar_entry(self.editar_tag)

        cabecalho("Status", 0, 11)
        self.editar_status = ctk.CTkOptionMenu(
            self.janela_edicao,
            values=["Planejamento", "Em desenvolvimento", "Em publicação", "Concluída", "Pausada"])
        self.editar_status.set("Planejamento")
        self.editar_status.grid(column=0, row=12, sticky="nsew", columnspan=2, padx=10, pady=10)

        cabecalho("Classificação indicativa", 0, 13)
        self.editar_classificacao = ctk.CTkOptionMenu(
            self.janela_edicao, values=["Livre", "10 anos", "12 anos", "14 anos", "16 anos", "18 anos"])
        self.editar_classificacao.set("Livre")
        self.editar_classificacao.grid(column=0, row=14, sticky="nsew", columnspan=2, padx=10, pady=10)

        ctk.CTkButton(
            self.janela_edicao, text="Cancelar",
            command=lambda: self.toplevel_edicao.withdraw()
        ).grid(column=0, row=15, padx=5, pady=10)

        ctk.CTkButton(
            self.janela_edicao, text="Salvar",
            command=lambda: self._salvar_edicao()
        ).grid(column=1, row=15, padx=5, pady=10)

    def _preencher_edicao(self, historia):
        # .get(): histórias criadas em versões antigas não têm os campos novos.
        self.editar_nome_criacao.delete(0, "end")
        self.editar_nome_criacao.insert(0, historia.get("nome", ""))

        self.editar_descricao.delete("1.0", "end")
        self.editar_descricao.insert("1.0", historia.get("descricao", ""))

        self.editar_sinopse.delete("1.0", "end")
        self.editar_sinopse.insert("1.0", historia.get("sinopse", ""))

        self.editar_genero.delete(0, "end")
        self.editar_genero.insert(0, historia.get("genero", ""))

        self.editar_tag.delete(0, "end")
        self.editar_tag.insert(0, ", ".join(historia.get("tags", [])))

        self.editar_status.set(historia.get("status", "Planejamento"))
        self.editar_classificacao.set(historia.get("classificacao", "Livre"))

    def _salvar_edicao(self):
        historia = self.historia_selecionada_edicao

        nome = self.editar_nome_criacao.get().strip()

        if not nome:
            messagebox.showwarning(
                "Editar história", "Digite um nome para a história.",
                parent=self.toplevel_edicao)
            return

        if any(h is not historia and h["nome"].casefold() == nome.casefold()
               for h in historias.Historias):
            messagebox.showwarning(
                "Editar história", "Já existe uma história com esse nome.",
                parent=self.toplevel_edicao)
            return

        historia["nome"] = nome
        historia["descricao"] = self.editar_descricao.get("1.0", "end-1c").strip()
        historia["sinopse"] = self.editar_sinopse.get("1.0", "end-1c").strip()
        historia["genero"] = self.editar_genero.get().strip()
        historia["tags"] = [
            t.strip() for t in self.editar_tag.get().split(",") if t.strip()
        ]
        historia["status"] = self.editar_status.get()
        historia["classificacao"] = self.editar_classificacao.get()
        historia["ultima_edicao"] = datetime.now().strftime("%d/%m/%Y %H:%M:%S")

        historias.atualizar()

        self.carregar_lista()

        # Se a história editada é a que está aberta, atualiza o painel de info.
        if self.historia_selecionada is historia:
            self.selecionar(historia)

        self.toplevel_edicao.withdraw()
