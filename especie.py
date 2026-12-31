import customtkinter as ctk
import historias
import os
import shutil
import uuid
import storage

from tkinter import filedialog, messagebox
from seletores import escolher_arquivo
from widgets import criar_especie, criar_label_especie, atualizar_especie, vincular_toplevel, mostrar_imagem

class Especie:
    def __init__(self, janela, frame_conteudo, mostrar_no_conteudo,
                 obter_historia_selecionada=None, apos_criar=None, ao_criar_especie=None):

        self.janela = janela
        self.ao_criar_especie = ao_criar_especie
        self.frame_conteudo = frame_conteudo
        self.mostrar_no_conteudo = mostrar_no_conteudo

        self.obter_historia_selecionada = obter_historia_selecionada
        self.apos_criar = apos_criar

        self.especie_selecionada = None
        self.especie_em_edicao = None

        # Imagens da galeria adicionadas na janela de criação, antes de a
        # espécie existir (ficam "penduradas" aqui até o Salvar).
        self.galeria_imagens_criacao = None

        self._criar_janela_criacao()
        self._criar_janela_edicao()

    def limpar_frame_conteudo(self):
        for widget in self.frame_conteudo.winfo_children():
            widget.destroy()

        # Força o canvas a recalcular a área rolável com base no conteúdo atual
        self.frame_conteudo.update_idletasks()
        self.frame_conteudo._parent_canvas.configure(
            scrollregion=self.frame_conteudo._parent_canvas.bbox("all")
        )
        self.frame_conteudo._parent_canvas.yview_moveto(0)

    def arearolavel(self):
        self.frame_conteudo.update_idletasks()
        self.frame_conteudo._parent_canvas.configure(
            scrollregion=self.frame_conteudo._parent_canvas.bbox("all")
        )
        self.frame_conteudo._parent_canvas.yview_moveto(0)

    def _historia_selecionada(self):
        if self.obter_historia_selecionada is None:
            return None
        return self.obter_historia_selecionada()

    # ---------------------------------------------------------------
    # GALERIA DE IMAGENS (quantidade N, livre, por espécie)
    # ---------------------------------------------------------------

    def _validar_galeria_especie(self, especie):
        """Garante a chave 'galeria' e remove referências de arquivos apagados."""
        alterou = False

        if "galeria" not in especie or especie["galeria"] is None:
            especie["galeria"] = []
            return alterou

        galeria_valida = []

        for item in especie["galeria"]:
            caminho = item.get("caminho") if isinstance(item, dict) else item

            if caminho and not os.path.exists(caminho):
                print(f"Imagem da galeria não encontrada, removendo referência: {caminho}")
                alterou = True
                continue

            galeria_valida.append(item)

        especie["galeria"] = galeria_valida

        if alterou:
            historias.atualizar()

        return alterou

    def _mostrar_galeria_visualizacao(self, frame, especie, linha_inicial):
        """Mostra as miniaturas da galeria (somente leitura) na tela de detalhes."""
        galeria = especie.get("galeria", [])

        if not galeria:
            return

        ctk.CTkLabel(
            frame,
            text=f"Galeria ({len(galeria)}):",
            font=("Arial", 16, "bold"),
            anchor="w"
        ).grid(row=linha_inicial, column=0, sticky="ew", padx=10, pady=(10, 5))

        frame_galeria = ctk.CTkFrame(frame, fg_color="transparent")
        frame_galeria.grid(row=linha_inicial + 1, column=0, sticky="ew", padx=10, pady=(0, 15))

        for indice, item in enumerate(galeria):
            caminho = item.get("caminho") if isinstance(item, dict) else item
            descricao = item.get("descricao", "") if isinstance(item, dict) else ""

            try:
                img = mostrar_imagem(caminho, 150)

                card = ctk.CTkFrame(frame_galeria)
                card.grid(row=indice // 3, column=indice % 3, padx=5, pady=5)

                label_img = ctk.CTkLabel(card, image=img, text="")
                label_img.image = img
                label_img.pack(padx=5, pady=(5, 0))

                if descricao:
                    ctk.CTkLabel(card, text=descricao, wraplength=150).pack(padx=5, pady=(0, 5))

            except Exception as erro:
                print(f"Erro ao abrir imagem da galeria: {erro}")

    # ---------------------------------------------------------------
    # RELAÇÃO: tipo -> especie
    # ---------------------------------------------------------------

    def selecionar_especie(self, especie):
        self.especie_selecionada = especie

        self._validar_galeria_especie(especie)

        self.limpar_frame_conteudo()

        
        # A coluna 1 se estica para o botão Editar ficar na borda direita
        self.frame_conteudo.grid_columnconfigure(1, weight=1)

        # Cabeçalho: título à esquerda e botão Editar à direita
        cabecalho = ctk.CTkFrame(self.frame_conteudo, fg_color="transparent")
        cabecalho.grid(row=0, column=0, columnspan=2, sticky="ew", padx=20, pady=(20, 5))
        cabecalho.grid_columnconfigure(0, weight=1)

        ctk.CTkButton(
            cabecalho,
            text="✏️ Editar",
            width=90,
            command=lambda: self.edicao_especie()
        ).grid(row=0, column=1, sticky="e")

        frame_info = ctk.CTkFrame(self.frame_conteudo, width=600)
        frame_info.grid_columnconfigure(0, weight=1)
        frame_info.grid(row=1, column=1,sticky="nsew",padx=20)

        ctk.CTkLabel(
            frame_info,
            text=f"🧬 Espécie {especie['nome']}",
            font=("Helvetica", 22, "bold"),
            anchor="w"
        ).grid(row=0, column=0,sticky="ew",padx=10, pady=(10, 5))

        ctk.CTkLabel(
            frame_info,
            text="Descrição:",
            font=("Arial", 16, "bold"),
            anchor="w"
        ).grid(row=1, column=0,sticky="ew",padx=10, pady=(5, 5))

        label = ctk.CTkLabel(
            frame_info,
            text=especie.get("descricao", ""),
            anchor="nw",
            justify="left",
            wraplength=300
        )
        label.grid(row=2, column=0, sticky="ew", padx=10, pady=(5, 15))

        label.bind("<Configure>", lambda e: label.configure(wraplength=e.width))

        self._mostrar_galeria_visualizacao(frame_info, especie, linha_inicial=3)

    def mostrar_todos(self, event=None):
        historia = self._historia_selecionada()

        self.limpar_frame_conteudo()

        if historia is None:
            ctk.CTkLabel(
                self.frame_conteudo,
                text="📖 Nenhuma história selecionada.\nCrie ou selecione uma história para continuar.",
                font=("Helvetica", 18),
                justify="center"
            ).pack(expand=True)
            return

        especies = historia.get("especies", [])

        ctk.CTkLabel(
            self.frame_conteudo,
            text=f"🧬 Todas as Espécies ({len(especies)})",
            font=("Helvetica", 18, "bold")
        ).pack(pady=10, anchor="w", padx=20)

        self.mostrar_no_conteudo(self.frame_conteudo, especies, self.selecionar_especie, "nome", 6, 6)

    def excluir(self, nome):
        historia = self._historia_selecionada()

        if historia is None:
            return

        especie = next(
            (p for p in historia["especies"] if p["nome"] == nome),
            None
        )

        if especie is None:
            return

        if not messagebox.askyesno(
            "Excluir", f'Deseja realmente excluir a especie "{nome}"?'
        ):
            return

        # Apaga do disco os arquivos de imagem da galeria dessa espécie.
        for item in especie.get("galeria", []):
            caminho = item.get("caminho") if isinstance(item, dict) else item

            if caminho and os.path.exists(caminho):
                try:
                    os.remove(caminho)
                except Exception as erro:
                    print(f"Erro ao apagar arquivo: {erro}")

        historia["especies"].remove(especie)

        # Remove o vínculo desta espécie de qualquer planeta que a tivesse.
        for planeta in historia.get("planetas", []):
            if isinstance(planeta, dict) and especie["id"] in (planeta.get("especies_ids") or []):
                planeta["especies_ids"].remove(especie["id"])

        historias.atualizar()

        if self.apos_criar:
            self.apos_criar(historia)

    # ---------------------------------------------------------------
    # Janela "Criar espécie"
    # ---------------------------------------------------------------

    def _criar_janela_criacao(self):
        self.toplevel = ctk.CTkToplevel(self.janela)
        vincular_toplevel(self.toplevel, self.janela)
        self.toplevel.geometry("500x650")
        self.toplevel.title("Criar espécie")
        self.toplevel.resizable(False, False)
        self.toplevel.protocol("WM_DELETE_WINDOW", self.toplevel.withdraw)
        self.toplevel.withdraw()

        # CTkScrollableFrame: permite adicionar N imagens à galeria sem que
        # a janela precise crescer indefinidamente (rola o conteúdo).
        frame = ctk.CTkScrollableFrame(self.toplevel)
        frame.pack(fill="both", expand=True, padx=20, pady=20)
        frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            frame, text="Nova espécie",
            font=("Helvetica", 22, "bold")
        ).grid(row=0, column=0, sticky="w", pady=(0, 15))

        ctk.CTkLabel(frame, text="Nome:").grid(
            row=1, column=0, sticky="w"
        )

        self.nome_especie_criacao = ctk.CTkEntry(
            frame, placeholder_text="Nome da espécie"
        )
        self.nome_especie_criacao.grid(
            row=2, column=0, sticky="ew", pady=(5, 12)
        )

        ctk.CTkLabel(frame, text="Descrição:").grid(
            row=3, column=0, sticky="nw"
        )

        self.descricao_especie_criacao = ctk.CTkTextbox(
            frame, height=150
        )
        self.descricao_especie_criacao.grid(
            row=4, column=0, sticky="nsew", pady=5
        )

        ctk.CTkLabel(frame, text="Galeria de imagens (opcional):").grid(
            row=5, column=0, sticky="w", pady=(15, 0)
        )

        self.contador_galeria_criacao = ctk.CTkLabel(
            frame, text="Nenhuma imagem adicionada.", anchor="w"
        )
        self.contador_galeria_criacao.grid(row=6, column=0, sticky="ew", pady=(0, 5))

        self.frame_galeria_criacao = ctk.CTkFrame(frame, fg_color="transparent")
        self.frame_galeria_criacao.grid(row=7, column=0, sticky="ew", pady=(0, 5))

        ctk.CTkButton(
            frame,
            text="➕ Adicionar imagem à galeria",
            command=self._adicionar_imagem_galeria_criacao
        ).grid(row=8, column=0, sticky="ew", pady=(0, 15))

        ctk.CTkButton(
            frame,
            text="Salvar espécie",
            command=self._salvar_criacao
        ).grid(row=9, column=0, sticky="ew", pady=(5, 0))


    def abrir_criacao(self):
        historia = self._historia_selecionada()

        if historia is None:
            print("Selecione uma história primeiro")
            return

        self.nome_especie_criacao.delete(0, "end")
        self.descricao_especie_criacao.delete("1.0", "end")

        self.galeria_imagens_criacao = None
        self._atualizar_preview_galeria_criacao()

        self.toplevel.deiconify()
        self.toplevel.lift()
        self.toplevel.focus_force()

    # -- galeria (janela de criação) --

    def _atualizar_preview_galeria_criacao(self):
        for widget in self.frame_galeria_criacao.winfo_children():
            widget.destroy()

        imagens = self.galeria_imagens_criacao or []

        if not imagens:
            self.contador_galeria_criacao.configure(text="Nenhuma imagem adicionada.")
            return

        self.contador_galeria_criacao.configure(
            text=f"{len(imagens)} imagem(ns) adicionada(s):"
        )

        for indice, item in enumerate(imagens):
            caminho = item.get("caminho")
            descricao = item.get("descricao", "")

            try:
                img = mostrar_imagem(caminho, 80)

                card = ctk.CTkFrame(self.frame_galeria_criacao)
                card.grid(row=indice // 4, column=indice % 4, padx=5, pady=5)

                label_img = ctk.CTkLabel(card, image=img, text="")
                label_img.image = img
                label_img.pack()

                if descricao:
                    ctk.CTkLabel(card, text=descricao, wraplength=80).pack()

                ctk.CTkButton(
                    card, text="Remover", width=70,
                    command=lambda i=item: self._remover_imagem_galeria_criacao(i)
                ).pack(pady=2)

            except Exception as erro:
                print(f"Erro ao exibir imagem da galeria: {erro}")

    def _adicionar_imagem_galeria_criacao(self):
        caminho = escolher_arquivo(
            "Selecione uma imagem", ["png", "jpg", "jpeg", "webp"],
            descricao="Imagens", parent=self.toplevel
        )

        if not caminho:
            return

        janela_desc = ctk.CTkInputDialog(
            text="Digite a descrição da imagem:", title="Descrição da Galeria"
        )
        descricao = janela_desc.get_input()

        if descricao is None:
            descricao = ""

        extensao = os.path.splitext(caminho)[1]
        nome_arquivo = f"{uuid.uuid4()}{extensao}"
        novo_caminho = os.path.join(storage.PASTA_GALERIA, nome_arquivo)

        shutil.copy2(caminho, novo_caminho)

        if self.galeria_imagens_criacao is None:
            self.galeria_imagens_criacao = []

        self.galeria_imagens_criacao.append({"caminho": novo_caminho, "descricao": descricao})

        self._atualizar_preview_galeria_criacao()

    def _remover_imagem_galeria_criacao(self, item):
        if not self.galeria_imagens_criacao:
            return

        confirmar = messagebox.askyesno(
            "Remover imagem", "Deseja remover esta imagem da galeria?",
            parent=self.toplevel
        )

        if not confirmar:
            return

        caminho = item.get("caminho")

        self.galeria_imagens_criacao.remove(item)

        if caminho and os.path.exists(caminho):
            try:
                os.remove(caminho)
            except Exception as erro:
                print(f"Erro ao apagar arquivo: {erro}")

        self._atualizar_preview_galeria_criacao()

    def _salvar_criacao(self):
        historia = self._historia_selecionada()

        if historia is None:
            print("Nenhuma história selecionada")
            return

        nome = self.nome_especie_criacao.get().strip()
        descricao = self.descricao_especie_criacao.get(
            "1.0", "end-1c"
        ).strip()

        if not nome:
            print("Digite o nome da espécie")
            return

        # Impede nomes duplicados na mesma história.
        if any(e["nome"].casefold() == nome.casefold()
            for e in historia.get("especies", [])):
            print("Já existe uma espécie com esse nome")
            return

        especie = criar_especie(historia, nome, descricao)

        if especie is None:
            return

        especie["galeria"] = (
            self.galeria_imagens_criacao.copy() if self.galeria_imagens_criacao else []
        )

        historias.atualizar()

        self.galeria_imagens_criacao = None
        self._atualizar_preview_galeria_criacao()

        self.toplevel.withdraw()

        if self.apos_criar:
            self.apos_criar(historia)

        criar_label_especie(
            especie, self.frame_conteudo, self.selecionar_especie
        )

        if self.ao_criar_especie:
            self.ao_criar_especie(especie)

    # ---------------------------------------------------------------
    # Janela "Editar espécie"
    # ---------------------------------------------------------------

    def _criar_janela_edicao(self):
        self.janela_edicao = ctk.CTkToplevel(self.janela)
        vincular_toplevel(self.janela_edicao, self.janela)
        self.janela_edicao.geometry("520x680")
        self.janela_edicao.title("Editar espécie")
        self.janela_edicao.resizable(False, False)
        self.janela_edicao.protocol(
            "WM_DELETE_WINDOW", self.janela_edicao.withdraw
        )
        self.janela_edicao.withdraw()

        # CTkScrollableFrame: permite adicionar N imagens à galeria sem que
        # a janela precise crescer indefinidamente (rola o conteúdo).
        frame = ctk.CTkScrollableFrame(self.janela_edicao)
        frame.pack(fill="both", expand=True, padx=20, pady=20)
        frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            frame, text="Editar espécie",
            font=("Helvetica", 22, "bold")
        ).grid(row=0, column=0, sticky="w", pady=(0, 15))

        ctk.CTkLabel(frame, text="Nome:").grid(
            row=1, column=0, sticky="w"
        )

        self.nome_especie_edicao = ctk.CTkEntry(frame)
        self.nome_especie_edicao.grid(
            row=2, column=0, sticky="ew", pady=(5, 12)
        )

        ctk.CTkLabel(frame, text="Descrição:").grid(
            row=3, column=0, sticky="w"
        )

        self.descricao_especie_edicao = ctk.CTkTextbox(
            frame, height=150
        )
        self.descricao_especie_edicao.grid(
            row=4, column=0, sticky="nsew", pady=5
        )

        ctk.CTkLabel(frame, text="Galeria de imagens:").grid(
            row=5, column=0, sticky="w", pady=(15, 5)
        )

        self.frame_galeria_edicao = ctk.CTkFrame(frame)
        self.frame_galeria_edicao.grid(row=6, column=0, sticky="ew", pady=5)

        ctk.CTkButton(
            frame, text="➕ Adicionar imagem à galeria",
            command=self._adicionar_na_galeria_edicao
        ).grid(row=7, column=0, sticky="ew", pady=(5, 15))

        ctk.CTkButton(
            frame,
            text="Salvar alterações",
            command=self._salvar_edicao
        ).grid(row=8, column=0, sticky="ew", pady=(5, 0))

    def edicao_especie(self):
        especie = self.especie_selecionada

        if especie is None:
            return

        if self._historia_selecionada() is None:
            return

        self._validar_galeria_especie(especie)

        self.especie_em_edicao = especie

        self.nome_especie_edicao.delete(0, "end")
        self.nome_especie_edicao.insert(0, especie.get("nome", ""))

        self.descricao_especie_edicao.delete("1.0", "end")
        self.descricao_especie_edicao.insert(
            "1.0", especie.get("descricao", "")
        )

        self._atualizar_galeria_edicao()

        self.janela_edicao.deiconify()
        self.janela_edicao.lift()
        self.janela_edicao.focus_force()

    # -- galeria (janela de edição) --
    # As alterações da galeria (adicionar/remover) são aplicadas e salvas
    # imediatamente, sem precisar clicar em "Salvar alterações".

    def _atualizar_galeria_edicao(self):
        for widget in self.frame_galeria_edicao.winfo_children():
            widget.destroy()

        especie = self.especie_em_edicao

        if especie is None:
            return

        galeria = especie.get("galeria", [])

        if not galeria:
            ctk.CTkLabel(
                self.frame_galeria_edicao, text="Nenhuma imagem na galeria."
            ).pack(pady=5)
            return

        for indice, item in enumerate(galeria):
            caminho = item.get("caminho")
            descricao = item.get("descricao", "")

            try:
                img = mostrar_imagem(caminho, 100)

                card = ctk.CTkFrame(self.frame_galeria_edicao)
                card.grid(row=indice // 4, column=indice % 4, padx=5, pady=5)

                label = ctk.CTkLabel(card, image=img, text="")
                label.image = img
                label.pack()

                ctk.CTkLabel(card, text=descricao, wraplength=100).pack()

                ctk.CTkButton(
                    card, text="Remover", width=80,
                    command=lambda i=item: self._remover_da_galeria_edicao(i)
                ).pack(pady=2)

            except Exception as erro:
                print(erro)

    def _adicionar_na_galeria_edicao(self):
        especie = self.especie_em_edicao

        if especie is None:
            return

        caminho = escolher_arquivo(
            "Selecione uma imagem", ["png", "jpg", "jpeg", "webp"],
            descricao="Imagens", parent=self.janela_edicao
        )

        if not caminho:
            return

        janela_desc = ctk.CTkInputDialog(
            text="Digite a descrição da imagem:", title="Descrição da Galeria"
        )
        descricao = janela_desc.get_input()

        if descricao is None:
            descricao = ""

        if "galeria" not in especie or especie["galeria"] is None:
            especie["galeria"] = []

        extensao = os.path.splitext(caminho)[1]
        nome_arquivo = f"{uuid.uuid4()}{extensao}"
        novo_caminho = os.path.join(storage.PASTA_GALERIA, nome_arquivo)

        shutil.copy2(caminho, novo_caminho)

        especie["galeria"].append(
            {"caminho": novo_caminho, "descricao": descricao}
        )

        historias.atualizar()

        self._atualizar_galeria_edicao()

    def _remover_da_galeria_edicao(self, item):
        especie = self.especie_em_edicao

        if especie is None:
            return

        confirmar = messagebox.askyesno(
            "Remover imagem", "Deseja remover esta imagem da galeria?",
            parent=self.janela_edicao
        )

        if not confirmar:
            return

        caminho = item.get("caminho")

        especie["galeria"].remove(item)

        if caminho and os.path.exists(caminho):
            try:
                os.remove(caminho)
            except Exception as erro:
                print(f"Erro ao apagar arquivo: {erro}")

        historias.atualizar()
        self._atualizar_galeria_edicao()

    def _salvar_edicao(self):
        historia = self._historia_selecionada()
        especie = self.especie_selecionada

        if historia is None or especie is None:
            return

        nome = self.nome_especie_edicao.get()
        descricao = self.descricao_especie_edicao.get(
            "1.0", "end-1c"
        )

        if atualizar_especie(historia, especie, nome, descricao):
            self.janela_edicao.withdraw()

            if self.apos_criar:
                self.apos_criar(historia)
            else:
                self.selecionar_especie(especie)
