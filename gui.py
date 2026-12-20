"""
Janela do ranking da lista de desejos da Steam (customtkinter), estilo neon.

Uso:
    python gui.py                     # usa config.json
    python gui.py --demo              # dados de exemplo, sem internet nem chaves
    python gui.py --config outro.json

Atalhos: F5 atualizar, F6 exportar CSV, Enter ou duplo clique abre o jogo na Steam,
F10 ou Esc fecha.
"""

from __future__ import annotations

import argparse
import json
import queue
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import ttk, filedialog

import customtkinter as ctk

import ranking as rk

# ---------------------------------------------------------------------------
# Paleta (synthwave: azul-marinho escuro, ciano e magenta neon)
# ---------------------------------------------------------------------------
FUNDO = "#0a0e24"
PAINEL = "#111735"
PAINEL_2 = "#161e45"
BORDA = "#232c5e"
TEXTO = "#d9e2ff"
TEXTO_FRACO = "#7f8bbd"
CIANO = "#22d3ee"
CIANO_ESCURO = "#0e7f91"
MAGENTA = "#ff2bd6"
MAGENTA_ESCURO = "#b0179a"
ROSA = "#ff6ad5"
VERDE = "#5cf58b"

if sys.platform.startswith("win"):
    FONTE_UI, FONTE_MONO = "Segoe UI", "Consolas"
elif sys.platform == "darwin":
    FONTE_UI, FONTE_MONO = "Helvetica Neue", "Menlo"
else:
    FONTE_UI, FONTE_MONO = "DejaVu Sans", "DejaVu Sans Mono"

NOMES_MODO = {"historia": "História", "historia_extras": "+ Extras", "completar": "Platinar"}
MODO_POR_NOME = {v: k for k, v in NOMES_MODO.items()}
DESCRICAO_MODO = {
    "historia": "Só a campanha principal, sem missões secundárias.",
    "historia_extras": "Campanha principal mais missões secundárias.",
    "completar": "Platina: 100% do jogo, com todas as conquistas e colecionáveis.",
}

# O que a janela grava sozinha no config.json ao fechar
AJUSTES_SALVOS = ("pesos", "modo_horas", "custo_hora_referencia", "preco_maximo",
                  "mostrar_jogos", "mostrar_dlcs")

LARGURA_LATERAL_MIN = 230  # px, mínimo do painel lateral ao arrastar a divisória
ALTURA_DETALHE_MIN = 150  # px, mínimo do painel de detalhes ao arrastar a divisória

# Como ordenar ao clicar no título de cada coluna (None = sem valor, vai para o fim)
CHAVES_ORDEM = {
    "nome": lambda j: j.nome.lower(),
    "nota": lambda j: j.nota_final,
    "atual": lambda j: j.preco_atual,
    "menor": lambda j: j.menor_preco,
    "desc": lambda j: j.desconto_pct,
    "aval": lambda j: j.pct_positivas,
    "afin": lambda j: j.nota_afinidade,
    "horas": lambda j: j.horas,
    "hora": lambda j: j.custo_por_hora,
}

COLUNAS = [  # id, título, largura, alinhamento
    ("pos", "#", 40, "e"),
    ("nome", "JOGO", 230, "w"),
    ("nota", "NOTA", 70, "e"),
    ("atual", "ATUAL", 100, "e"),
    ("menor", "MENOR", 100, "e"),
    ("desc", "DESC%", 78, "e"),
    ("aval", "AVAL%", 78, "e"),
    ("afin", "AFIN%", 78, "e"),
    ("horas", "HORAS", 86, "e"),
    ("hora", "R$/H", 84, "e"),
]


def barra(valor: float | None, largura: int = 22) -> str:
    """Barra no estilo htop: [|||||||      ]"""
    if valor is None:
        return "[" + " " * largura + "]  -- "
    cheio = round(max(0.0, min(1.0, valor)) * largura)
    return "[" + "|" * cheio + " " * (largura - cheio) + f"] {valor * 100:3.0f}"


class App(ctk.CTk):
    def __init__(self, cfg: dict, caminho_cfg: Path, demo: bool):
        super().__init__(fg_color=FUNDO)
        self.cfg = cfg
        self.caminho_cfg = caminho_cfg
        self.demo = demo
        self.jogos_brutos: list[rk.Jogo] = []
        self.jogos: list[rk.Jogo] = []
        self.fila: queue.Queue = queue.Queue()
        self.buscando = False
        self.ordem: tuple[str, bool] | None = None  # (coluna, decrescente) ao clicar

        self.title("Steam // Wishlist Ranking")
        self.geometry("1280x760")
        self.minsize(1000, 600)

        self._estilo_tabela()
        self._montar()
        self._atalhos()
        self.after(100, self._ler_fila)
        self.after(200, self.atualizar)

    # ------------------------------------------------------------------ layout
    def _estilo_tabela(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure("Neon.Treeview", background=FUNDO, fieldbackground=FUNDO,
                     foreground=TEXTO, borderwidth=0, rowheight=26,
                     font=(FONTE_MONO, 11))
        st.map("Neon.Treeview", background=[("selected", CIANO)],
               foreground=[("selected", FUNDO)])
        st.configure("Neon.Treeview.Heading", background=MAGENTA, foreground=FUNDO,
                     relief="flat", borderwidth=0, font=(FONTE_MONO, 11, "bold"),
                     padding=(6, 3))
        st.map("Neon.Treeview.Heading", background=[("active", ROSA)])
        st.layout("Neon.Treeview", [("Neon.Treeview.treearea", {"sticky": "nswe"})])

    def _montar(self):
        self.grid_columnconfigure(2, weight=1)  # coluna 1 é a divisória; a tabela é a 2
        self.grid_rowconfigure(1, weight=1)

        # Cabeçalho
        topo = ctk.CTkFrame(self, fg_color=FUNDO, corner_radius=0)
        topo.grid(row=0, column=0, columnspan=3, sticky="ew", padx=16, pady=(12, 4))
        ctk.CTkLabel(topo, text="STEAM", text_color=CIANO,
                     font=(FONTE_MONO, 22, "bold")).pack(side="left")
        ctk.CTkLabel(topo, text=" // ", text_color=TEXTO_FRACO,
                     font=(FONTE_MONO, 22, "bold")).pack(side="left")
        ctk.CTkLabel(topo, text="WISHLIST RANKING", text_color=MAGENTA,
                     font=(FONTE_MONO, 22, "bold")).pack(side="left")
        self.lbl_resumo = ctk.CTkLabel(topo, text="", text_color=TEXTO_FRACO,
                                       font=(FONTE_MONO, 12))
        self.lbl_resumo.pack(side="right")

        self._montar_lateral()
        self._montar_centro()
        self._montar_rodape()

    def _divisoria(self, pai, sentido, linha, coluna, ao_arrastar):
        """Divisória arrastável. sentido 'v' = barra vertical (muda larguras);
        'h' = barra horizontal (muda alturas)."""
        vertical = sentido == "v"
        barra_ = tk.Frame(pai, bg=FUNDO, cursor="sb_h_double_arrow" if vertical
                          else "sb_v_double_arrow",
                          **({"width": 12} if vertical else {"height": 12}))
        barra_.grid(row=linha, column=coluna, sticky="ns" if vertical else "ew",
                    pady=8 if vertical else 0)
        alca = tk.Frame(barra_, bg=BORDA)
        if vertical:
            alca.place(relx=0.5, rely=0.5, anchor="center", width=4, relheight=0.1)
        else:
            alca.place(relx=0.5, rely=0.5, anchor="center", height=4, relwidth=0.1)

        def cor(c):
            alca.configure(bg=c)

        for w in (barra_, alca):
            w.bind("<Enter>", lambda _e: cor(MAGENTA))
            w.bind("<Leave>", lambda _e: cor(BORDA))
            w.bind("<B1-Motion>", ao_arrastar)
        return barra_

    @staticmethod
    def _escala(widget) -> float:
        """Fator de escala do Windows (100% = 1.0) para converter pixels do mouse."""
        for nome in ("_get_widget_scaling", "_get_window_scaling"):
            funcao = getattr(type(widget), nome, None)
            if funcao:
                try:
                    return float(funcao(widget))
                except AttributeError:
                    continue
        return 1.0

    def _arrastar_lateral(self, evento):
        """Arrasta a divisória: o painel lateral muda de largura e a tabela ocupa o resto."""
        novo = (evento.x_root - self.lateral.winfo_rootx()) / self._escala(self.lateral)
        maximo = max(LARGURA_LATERAL_MIN, self.winfo_width() / self._escala(self) - 420)
        self.lateral.configure(width=int(max(LARGURA_LATERAL_MIN, min(novo, maximo))))

    def _arrastar_detalhe(self, evento):
        """Arrasta a divisória: o painel de detalhes muda de altura e a tabela ocupa o resto."""
        base = self.detalhe.winfo_rooty() + self.detalhe.winfo_height()
        novo = (base - evento.y_root) / self._escala(self.detalhe)
        self.detalhe.configure(height=int(max(ALTURA_DETALHE_MIN, min(novo, 420))))

    def _titulo_secao(self, pai, texto):
        ctk.CTkLabel(pai, text=texto, text_color=MAGENTA, anchor="w",
                     font=(FONTE_MONO, 12, "bold")).pack(fill="x", padx=14, pady=(14, 4))

    def _montar_lateral(self):
        lat = ctk.CTkFrame(self, fg_color=PAINEL, corner_radius=8, width=270,
                           border_color=BORDA, border_width=1)
        lat.grid(row=1, column=0, sticky="nsw", padx=(16, 0), pady=8)
        lat.grid_propagate(False)
        lat.pack_propagate(False)
        self.lateral = lat
        self._divisoria(self, "v", 1, 1, self._arrastar_lateral)

        self._titulo_secao(lat, "▍ PESOS DA NOTA")
        self.sliders = {}
        for chave, rotulo in (("desconto", "Desconto real"),
                              ("qualidade", "Avaliações"),
                              ("custo_hora", "Custo por hora"),
                              ("afinidade", "Afinidade")):
            self.sliders[chave] = self._slider(lat, rotulo, 0, 1, 20,
                                               float(self.cfg["pesos"].get(chave, 0)),
                                               lambda v: "", apos=self._rotulos_pesos)
        self._rotulos_pesos()

        self._titulo_secao(lat, "▍ DURAÇÃO DO JOGO")
        self._legenda(lat, "Quantas horas contar no custo por hora (dados do HowLongToBeat):")
        self.seg_modo = ctk.CTkSegmentedButton(
            lat, values=list(NOMES_MODO.values()), command=self._mudou_modo,
            fg_color=PAINEL_2, selected_color=MAGENTA, selected_hover_color=ROSA,
            unselected_color=PAINEL_2, unselected_hover_color=BORDA,
            text_color=TEXTO, font=(FONTE_UI, 12))
        self.seg_modo.set(NOMES_MODO[self.cfg["modo_horas"]])
        self.seg_modo.pack(fill="x", padx=14, pady=(2, 4))
        self.lbl_modo = self._legenda(lat, DESCRICAO_MODO[self.cfg["modo_horas"]], cor=CIANO)

        self.slider_ref = self._slider(lat, "R$/hora que vale 50 pontos", 0.5, 15, 29,
                                       float(self.cfg["custo_hora_referencia"]),
                                       lambda v: f"R$ {v:.2f}".replace(".", ","))
        self._legenda(lat, "Hora de jogo mais barata que isso sobe a nota; mais cara, desce.")

        self._titulo_secao(lat, "▍ FILTRO")
        self._montar_botoes_tipo(lat)
        linha = ctk.CTkFrame(lat, fg_color="transparent")
        linha.pack(fill="x", padx=14)
        ctk.CTkLabel(linha, text="Preço Máximo", text_color=TEXTO,
                     font=(FONTE_UI, 12)).pack(side="left")
        self.ent_preco = ctk.CTkEntry(linha, width=110, fg_color=FUNDO, border_color=BORDA,
                                      text_color=CIANO, font=(FONTE_MONO, 12),
                                      placeholder_text="Sem limite", justify="right")
        if self.cfg["preco_maximo"]:
            self.ent_preco.insert(0, str(self.cfg["preco_maximo"]))
        self.ent_preco.pack(side="right")
        self.ent_preco.bind("<Return>", lambda _: self.recalcular())
        self.ent_preco.bind("<FocusOut>", lambda _: self.recalcular())
        self._legenda(lat, "Esconde os jogos acima desse valor, em R$. Vazio mostra todos.")

    def _legenda(self, pai, texto, cor=TEXTO_FRACO):
        """Texto pequeno de explicação; quebra de linha acompanha a largura do painel."""
        lbl = ctk.CTkLabel(pai, text=texto, text_color=cor, anchor="w", justify="left",
                           font=(FONTE_UI, 11), wraplength=215)
        lbl.pack(fill="x", padx=14, pady=(0, 4))
        pai.bind("<Configure>", lambda e: lbl.configure(wraplength=max(120, e.width - 32)),
                 add="+")
        return lbl

    def _mudou_modo(self, nome):
        self.lbl_modo.configure(text=DESCRICAO_MODO[MODO_POR_NOME.get(nome, "historia")])
        self.recalcular()

    def _montar_botoes_tipo(self, pai):
        """Dois botões que ligam/desligam: Jogo e DLC."""
        self.mostrar = {"jogos": bool(self.cfg["mostrar_jogos"]),
                        "dlcs": bool(self.cfg["mostrar_dlcs"])}
        self.botoes_tipo = {}
        linha = ctk.CTkFrame(pai, fg_color="transparent")
        linha.pack(fill="x", padx=14, pady=(0, 8))
        linha.grid_columnconfigure((0, 1), weight=1, uniform="tipo")
        for coluna, (chave, rotulo) in enumerate((("jogos", "Jogo"), ("dlcs", "DLC"))):
            b = ctk.CTkButton(linha, text=rotulo, height=30, corner_radius=6, border_width=1,
                              font=(FONTE_UI, 12, "bold"),
                              command=lambda k=chave: self._alternar_tipo(k))
            b.grid(row=0, column=coluna, sticky="ew", padx=(0, 4) if coluna == 0 else (4, 0))
            self.botoes_tipo[chave] = b
            self._pintar_botao_tipo(chave)

    def _pintar_botao_tipo(self, chave):
        ligado = self.mostrar[chave]
        self.botoes_tipo[chave].configure(
            fg_color=MAGENTA if ligado else "transparent",
            hover_color=ROSA if ligado else PAINEL_2,
            border_color=MAGENTA if ligado else BORDA,
            text_color=FUNDO if ligado else TEXTO_FRACO)

    def _alternar_tipo(self, chave):
        self.mostrar[chave] = not self.mostrar[chave]
        self._pintar_botao_tipo(chave)
        self.recalcular()

    def _slider(self, pai, rotulo, de, ate, passos, valor, fmt, apos=None):
        caixa = ctk.CTkFrame(pai, fg_color="transparent")
        caixa.pack(fill="x", padx=14, pady=3)
        topo = ctk.CTkFrame(caixa, fg_color="transparent")
        topo.pack(fill="x")
        ctk.CTkLabel(topo, text=rotulo, text_color=TEXTO,
                     font=(FONTE_UI, 12)).pack(side="left")
        lbl = ctk.CTkLabel(topo, text=fmt(valor), text_color=CIANO,
                           font=(FONTE_MONO, 12, "bold"))
        lbl.pack(side="right")

        def mudou(v):
            lbl.configure(text=fmt(v))
            if apos:
                apos()
            self.recalcular()

        s = ctk.CTkSlider(caixa, from_=de, to=ate, number_of_steps=passos, command=mudou,
                          fg_color=BORDA, progress_color=MAGENTA, button_color=CIANO,
                          button_hover_color="#7cf0ff", height=16)
        s.set(valor)
        s.pack(fill="x", pady=(2, 0))
        s.rotulo_valor = lbl
        return s

    def _rotulos_pesos(self):
        """Mostra quanto cada critério pesa em % da nota (a soma sempre dá 100%)."""
        soma = sum(s.get() for s in self.sliders.values())
        for s in self.sliders.values():
            pct = s.get() / soma * 100 if soma > 0 else 0
            s.rotulo_valor.configure(text=f"{pct:.0f}%")

    def _montar_centro(self):
        centro = ctk.CTkFrame(self, fg_color=FUNDO, corner_radius=0)
        centro.grid(row=1, column=2, sticky="nsew", padx=(0, 16), pady=8)
        centro.grid_columnconfigure(0, weight=1)
        centro.grid_rowconfigure(0, weight=1)

        moldura = tk.Frame(centro, bg=FUNDO, highlightthickness=1,
                           highlightbackground=BORDA)
        moldura.grid(row=0, column=0, sticky="nsew")
        moldura.grid_columnconfigure(0, weight=1)
        moldura.grid_rowconfigure(0, weight=1)

        self.tabela = ttk.Treeview(moldura, style="Neon.Treeview", show="headings",
                                   columns=[c[0] for c in COLUNAS], selectmode="browse")
        for cid, titulo, larg, ancora in COLUNAS:
            self.tabela.heading(cid, text=titulo, anchor=ancora,
                                command=lambda c=cid: self._ordenar_por(c))
            self.tabela.column(cid, width=larg, anchor=ancora,
                               stretch=(cid == "nome"), minwidth=40)
        self.tabela.tag_configure("top", foreground=VERDE)
        self.tabela.tag_configure("bom", foreground=CIANO)
        self.tabela.tag_configure("meio", foreground=TEXTO)
        self.tabela.tag_configure("fraco", foreground=ROSA)
        self.tabela.tag_configure("semnota", foreground=TEXTO_FRACO)
        self.tabela.tag_configure("par", background="#0d1230")
        self.tabela.grid(row=0, column=0, sticky="nsew")
        rolagem = ctk.CTkScrollbar(moldura, command=self.tabela.yview, fg_color=FUNDO,
                                   button_color=MAGENTA_ESCURO,
                                   button_hover_color=MAGENTA)
        rolagem.grid(row=0, column=1, sticky="ns")
        self.tabela.configure(yscrollcommand=rolagem.set)
        self.tabela.bind("<<TreeviewSelect>>", lambda _: self._mostrar_detalhe())
        self.tabela.bind("<Double-1>", lambda _: self.abrir_steam())
        self.tabela.bind("<Return>", lambda _: self.abrir_steam())

        # Painel de detalhe do jogo selecionado
        det = ctk.CTkFrame(centro, fg_color=PAINEL, corner_radius=8, border_color=BORDA,
                           border_width=1, height=170)
        det.grid(row=2, column=0, sticky="ew")
        det.grid_propagate(False)
        self.detalhe = det
        self._divisoria(centro, "h", 1, 0, self._arrastar_detalhe)
        det.grid_columnconfigure(1, weight=1)
        self.lbl_det_nome = ctk.CTkLabel(det, text="Selecione um jogo", anchor="w",
                                         text_color=MAGENTA, font=(FONTE_UI, 17, "bold"))
        self.lbl_det_nome.grid(row=0, column=0, columnspan=2, sticky="w", padx=14,
                               pady=(10, 4))
        self.txt_barras = tk.Text(det, bg=PAINEL, fg=TEXTO, bd=0, highlightthickness=0,
                                  font=(FONTE_MONO, 11), height=4, width=46,
                                  cursor="arrow")
        self.txt_barras.grid(row=1, column=0, sticky="nw", padx=14)
        for tag, cor in (("rot", TEXTO), ("pipe", CIANO), ("pipe_m", MAGENTA),
                         ("pipe_v", VERDE), ("num", TEXTO), ("col", TEXTO_FRACO)):
            self.txt_barras.tag_configure(tag, foreground=cor)
        self.lbl_det_info = ctk.CTkLabel(det, text="", anchor="nw", justify="left",
                                         text_color=TEXTO, font=(FONTE_MONO, 12),
                                         wraplength=520)
        self.lbl_det_info.grid(row=1, column=1, sticky="nw", padx=(10, 14))

    def _montar_rodape(self):
        rod = tk.Frame(self, bg=FUNDO)
        rod.grid(row=2, column=0, columnspan=3, sticky="ew", padx=16, pady=(0, 10))
        for tecla, acao, comando in (("F5", "Atualizar", self.atualizar),
                                     ("F6", "Exportar", self.exportar),
                                     ("Enter", "Abrir na Steam", self.abrir_steam),
                                     ("F10", "Sair", self.sair)):
            self._botao_atalho(rod, tecla, acao, comando)
        self.lbl_conta = tk.Label(rod, text="Trocar conta", bg=FUNDO, fg=CIANO, cursor="hand2",
                                  font=(FONTE_MONO, 10, "underline"))
        self.lbl_conta.pack(side="right", padx=(10, 0))
        self.lbl_conta.bind("<Button-1>", lambda _: self.trocar_conta())
        self.lbl_fonte = tk.Label(rod, text="", bg=FUNDO, fg=MAGENTA, cursor="hand2",
                                  font=(FONTE_MONO, 10, "underline"))
        self.lbl_fonte.pack(side="right", padx=(10, 0))
        self.lbl_fonte.bind("<Button-1>", lambda _: self._abrir_fonte())
        self.lbl_status = tk.Label(rod, text="", bg=FUNDO, fg=TEXTO_FRACO,
                                   font=(FONTE_MONO, 11))
        self.lbl_status.pack(side="right")
        self.progresso = ctk.CTkProgressBar(rod, width=180, height=8, fg_color=BORDA,
                                            progress_color=MAGENTA)
        self.progresso.set(0)

    def _botao_atalho(self, pai, tecla, acao, comando):
        """Botão do rodapé: selo com a tecla + nome da ação, clicável, com hover."""
        caixa = ctk.CTkFrame(pai, fg_color=PAINEL, corner_radius=8, border_width=1,
                             border_color=BORDA, cursor="hand2")
        caixa.pack(side="left", padx=(0, 8))
        selo = ctk.CTkLabel(caixa, text=tecla, text_color=FUNDO, fg_color=CIANO,
                            corner_radius=5, width=36, height=22,
                            font=(FONTE_MONO, 11, "bold"))
        selo.pack(side="left", padx=(6, 6), pady=5)
        texto = ctk.CTkLabel(caixa, text=acao, text_color=TEXTO,
                             font=(FONTE_UI, 12))
        texto.pack(side="left", padx=(0, 12), pady=5)

        def destacar(ativo):
            caixa.configure(fg_color=PAINEL_2 if ativo else PAINEL,
                            border_color=CIANO if ativo else BORDA)

        for w in (caixa, selo, texto):
            w.bind("<Button-1>", lambda _e: comando())
            w.bind("<Enter>", lambda _e: destacar(True))
            w.bind("<Leave>", lambda _e: destacar(False))

    def _atalhos(self):
        self.bind("<F5>", lambda _: self.atualizar())
        self.bind("<F6>", lambda _: self.exportar())
        self.bind("<F10>", lambda _: self.sair())
        self.bind("<Escape>", lambda _: self.sair())
        self.protocol("WM_DELETE_WINDOW", self.sair)  # o X da janela também salva

    # ---------------------------------------------------------------- dados
    def _config_da_tela(self) -> dict:
        cfg = dict(self.cfg)
        cfg["pesos"] = {k: round(s.get(), 2) for k, s in self.sliders.items()}
        cfg["modo_horas"] = MODO_POR_NOME.get(self.seg_modo.get(), "historia")
        cfg["custo_hora_referencia"] = round(self.slider_ref.get(), 2)
        cfg["mostrar_jogos"] = self.mostrar["jogos"]
        cfg["mostrar_dlcs"] = self.mostrar["dlcs"]
        texto = self.ent_preco.get().strip().replace("R$", "").replace(",", ".")
        try:
            cfg["preco_maximo"] = float(texto) if texto else 0
        except ValueError:
            cfg["preco_maximo"] = 0
        return cfg

    def trocar_conta(self):
        """Pergunta o Steam ID, grava no config e busca de novo."""
        if self.buscando:
            return
        resposta = JanelaSteamId(self, self.cfg.get("steam_id", "")).pedir()
        if not resposta:
            return
        novo, lembrar = resposta
        try:
            if lembrar:
                rk.salvar_steam_id(self.caminho_cfg, novo)
            else:  # vale só até fechar o programa; na próxima abertura pergunta de novo
                rk.esquecer_steam_id(self.caminho_cfg)
        except OSError as e:
            self._status(f"Não consegui salvar o ID: {e}", ROSA)
            return
        self.cfg["steam_id"] = novo
        self.atualizar()

    def atualizar(self):
        if self.buscando:
            return
        if not self.demo and not self.cfg["steam_id"]:
            self.trocar_conta()
            if not self.cfg["steam_id"]:
                self._status("Informe seu Steam ID para começar (clique em 'Trocar conta')", ROSA)
            return
        self.buscando = True
        self.progresso.pack(side="right", padx=10)
        self.progresso.set(0)
        threading.Thread(target=self._buscar, daemon=True).start()

    def _buscar(self):
        cache = None
        try:
            if self.demo:
                from demo import FonteDemo
                fonte = FonteDemo(self.cfg)
            else:
                cache = rk.Cache(rk.PASTA / ".cache.json", self.cfg["usar_cache"],
                                 self.cfg["cache_horas_validade"])
                fonte = rk.Coletor(self.cfg, cache)
            jogos = rk.coletar_jogos(
                self.cfg, fonte, lambda n, t, nome: self.fila.put(("prog", n, t, nome)))
            self.fila.put(("ok", jogos))
        except SystemExit as e:
            self.fila.put(("erro", str(e)))
        except Exception as e:  # rede, chave errada etc.
            self.fila.put(("erro", f"{type(e).__name__}: {e}"))
        finally:
            if cache:
                cache.salvar()

    def _ler_fila(self):
        try:
            while True:
                msg = self.fila.get_nowait()
                if msg[0] == "prog":
                    _, n, t, nome = msg
                    self.progresso.set(n / t if t else 0)
                    self._status(f"[{n}/{t}] {nome}" if n else f"{t} jogos na lista...")
                elif msg[0] == "ok":
                    self.jogos_brutos = msg[1]
                    self._fim_busca()
                    self._mostrar_fonte()
                    self.recalcular()
                    self._status("Pronto. Dados de exemplo." if self.demo else "Pronto.",
                                 VERDE)
                elif msg[0] == "erro":
                    self._fim_busca()
                    self._status("Erro: " + msg[1], ROSA)
        except queue.Empty:
            pass
        self.after(100, self._ler_fila)

    SITES_FONTE = {"GG.deals": "https://gg.deals/", "CheapShark": "https://www.cheapshark.com/",
                   "IsThereAnyDeal": "https://isthereanydeal.com/"}

    def _mostrar_fonte(self):
        """Crédito da fonte de preços (o GG.deals pede crédito com link)."""
        usadas = {j.menor_fonte.split(" (")[0] for j in self.jogos_brutos if j.menor_fonte}
        externas = [f for f in self.SITES_FONTE if f in usadas]
        self.fonte_link = self.SITES_FONTE[externas[0]] if externas else None
        self.lbl_fonte.configure(
            text=("Preços históricos: " + ", ".join(externas)) if externas else "")

    def _abrir_fonte(self):
        if getattr(self, "fonte_link", None):
            webbrowser.open(self.fonte_link)

    def _fim_busca(self):
        self.buscando = False
        self.progresso.pack_forget()

    def recalcular(self):
        if not self.jogos_brutos:
            return
        cfg = self._config_da_tela()
        selecionado = self._appid_selecionado()
        por_nota = rk.pontuar(self.jogos_brutos, cfg)
        self.jogos = self._aplicar_ordem(por_nota)
        self._preencher(selecionado)
        self._setas_cabecalho()
        com_nota = [j for j in por_nota if j.nota_final is not None]
        self.lbl_resumo.configure(
            text=f"{len(por_nota)} jogos  ·  {len(com_nota)} com nota\n"
                 f"{rk.texto_recomendado(por_nota)}")

    def _ordenar_por(self, coluna: str):
        """Clique no título: 1º clique do maior para o menor (nome: A→Z), 2º inverte.
        Clicar em '#' volta à ordem padrão, pela nota."""
        if coluna == "pos":
            self.ordem = None
        elif self.ordem and self.ordem[0] == coluna:
            self.ordem = (coluna, not self.ordem[1])
        else:
            self.ordem = (coluna, coluna != "nome")
        self.recalcular()

    def _aplicar_ordem(self, jogos: list[rk.Jogo]) -> list[rk.Jogo]:
        if not self.ordem:
            return jogos
        coluna, decrescente = self.ordem
        chave = CHAVES_ORDEM[coluna]
        com_valor = sorted((j for j in jogos if chave(j) is not None), key=chave,
                           reverse=decrescente)
        sem_valor = [j for j in jogos if chave(j) is None]  # sempre no fim
        return com_valor + sem_valor

    def _setas_cabecalho(self):
        for cid, titulo, _, _ in COLUNAS:
            seta = ""
            if self.ordem and self.ordem[0] == cid:
                seta = " ▼" if self.ordem[1] else " ▲"
            self.tabela.heading(cid, text=titulo + seta)

    def _preencher(self, selecionar=None):
        self.tabela.delete(*self.tabela.get_children())
        for i, j in enumerate(self.jogos, 1):
            n = j.nota_final
            cor = ("semnota" if n is None else "top" if n >= 85 else "bom" if n >= 70
                   else "meio" if n >= 55 else "fraco")
            tags = (cor, "par") if i % 2 == 0 else (cor,)
            self.tabela.insert("", "end", iid=str(j.appid), tags=tags, values=(
                i, j.nome, rk.num(n, 0), rk.brl(j.preco_atual),
                rk.brl(j.menor_preco),
                "-" if j.desconto_pct is None else f"{j.desconto_pct}%",
                "-" if j.pct_positivas is None else f"{j.pct_positivas:.0f}%",
                "-" if j.nota_afinidade is None else f"{j.nota_afinidade * 100:.0f}%",
                rk.num(j.horas), rk.brl(j.custo_por_hora)))
        alvo = selecionar if selecionar and self.tabela.exists(selecionar) else None
        if alvo is None and self.jogos:
            alvo = str(self.jogos[0].appid)
        if alvo:
            self.tabela.selection_set(alvo)
            self.tabela.focus(alvo)
            self.tabela.see(alvo)

    def _appid_selecionado(self):
        sel = self.tabela.selection()
        return sel[0] if sel else None

    def _jogo_selecionado(self) -> rk.Jogo | None:
        a = self._appid_selecionado()
        return next((j for j in self.jogos if str(j.appid) == a), None)

    def _mostrar_detalhe(self):
        j = self._jogo_selecionado()
        if not j:
            return
        self.lbl_det_nome.configure(text=j.nome)
        t = self.txt_barras
        t.configure(state="normal")
        t.delete("1.0", "end")
        for rotulo, valor, tag in (("Desconto ", j.nota_desconto, "pipe"),
                                   ("Avaliação", j.nota_qualidade, "pipe_m"),
                                   ("R$/hora  ", j.nota_custo_hora, "pipe_v"),
                                   ("Afinidade", j.nota_afinidade, "pipe"),
                                   ("NOTA     ", None if j.nota_final is None
                                    else j.nota_final / 100, "pipe_m")):
            b = barra(valor)
            fecha = b.index("]")
            t.insert("end", rotulo + " ", "rot")
            t.insert("end", "[", "col")
            t.insert("end", b[1:fecha], tag)
            t.insert("end", b[fecha:] + "\n", "num")
        t.configure(state="disabled")

        linhas = []
        if j.preco_cheio:
            linhas.append(f"Preço cheio {rk.brl(j.preco_cheio)}  ·  atual "
                          f"{rk.brl(j.preco_atual)}")
        if j.menor_preco:
            linhas.append(f"Menor preço: {rk.brl(j.menor_preco)}  ·  {j.menor_fonte}")
        if j.menor_preco_local and j.menor_fonte != "histórico local":
            linhas.append(f"Menor que o script já viu na Steam: {rk.brl(j.menor_preco_local)}")
        if j.analises_total:
            linhas.append(f"{j.analises_total:,} análises".replace(",", ".") +
                          (f"  ·  {j.resumo_analises}" if j.resumo_analises else ""))
        if j.horas_por_modo:
            linhas.append("Horas: " + "  ".join(
                f"{NOMES_MODO[m]} {rk.num(h)}" for m, h in j.horas_por_modo.items()))
        if j.parecido_com:
            linhas.append("Parecido com o que você joga: " + ", ".join(j.parecido_com))
        if j.avisos:
            linhas.append("⚠ " + " · ".join(j.avisos))
        self.lbl_det_info.configure(text="\n".join(linhas))

    # ---------------------------------------------------------------- ações
    def abrir_steam(self):
        j = self._jogo_selecionado()
        if j:
            webbrowser.open(f"https://store.steampowered.com/app/{j.appid}")

    def exportar(self):
        if not self.jogos:
            return
        destino = filedialog.asksaveasfilename(
            parent=self, defaultextension=".csv", initialfile="ranking.csv",
            filetypes=[("CSV", "*.csv")])
        if destino:
            rk.salvar_csv(self.jogos, Path(destino))
            self._status(f"CSV salvo em {destino}", VERDE)

    def salvar_ajustes(self):
        """Grava pesos, modo de horas, filtros e preço máximo no config.json.
        Roda sozinho ao fechar a janela."""
        if self.demo:
            return
        cfg = self._config_da_tela()
        try:
            dados = {}
            if self.caminho_cfg.exists():
                dados = json.loads(self.caminho_cfg.read_text(encoding="utf-8"))
            for k in AJUSTES_SALVOS:
                dados[k] = cfg[k]
            self.caminho_cfg.write_text(json.dumps(dados, ensure_ascii=False, indent=2),
                                        encoding="utf-8")
            self.cfg.update({k: dados[k] for k in AJUSTES_SALVOS})
        except OSError as e:
            self._status(f"Não consegui salvar: {e}", ROSA)

    def sair(self):
        self.salvar_ajustes()
        self.destroy()

    def _status(self, texto, cor=TEXTO_FRACO):
        self.lbl_status.configure(text=texto[:110], fg=cor)


class JanelaSteamId(ctk.CTkToplevel):
    """Pergunta o Steam ID na primeira abertura (ou ao trocar de conta)."""

    def __init__(self, pai, atual: str = ""):
        super().__init__(pai, fg_color=PAINEL)
        self.title("Seu Steam ID")
        self.geometry("520x350")
        self.resizable(False, False)
        self.resultado: tuple[str, bool] | None = None  # (steam_id, lembrar)
        self.transient(pai)

        ctk.CTkLabel(self, text="▍ QUAL É A SUA CONTA?", text_color=MAGENTA, anchor="w",
                     font=(FONTE_MONO, 14, "bold")).pack(fill="x", padx=22, pady=(20, 6))
        ctk.CTkLabel(
            self, anchor="w", justify="left", text_color=TEXTO, font=(FONTE_UI, 12),
            text=("Cole o número de 17 dígitos do seu perfil, o link do perfil ou o nome\n"
                  "personalizado. Você acha no seu perfil da Steam, na barra de endereço.\n\n"
                  "Sua lista de desejos e 'Detalhes do jogo' precisam estar públicos\n"
                  "(Perfil > Editar perfil > Privacidade).")).pack(fill="x", padx=22)
        self.campo = ctk.CTkEntry(self, placeholder_text="7656119... ou link do perfil",
                                  fg_color=FUNDO, border_color=BORDA, text_color=TEXTO,
                                  height=36, font=(FONTE_MONO, 12))
        self.campo.pack(fill="x", padx=22, pady=(14, 4))
        if atual:
            self.campo.insert(0, atual)
        self.erro = ctk.CTkLabel(self, text="", text_color=ROSA, anchor="w",
                                 font=(FONTE_UI, 12))
        self.erro.pack(fill="x", padx=22)
        self.lembrar = ctk.CTkCheckBox(
            self, text="Lembrar meu ID neste computador", fg_color=MAGENTA, hover_color=ROSA,
            border_color=BORDA, text_color=TEXTO, font=(FONTE_UI, 12), checkmark_color=FUNDO)
        self.lembrar.select()
        self.lembrar.pack(anchor="w", padx=22, pady=(2, 0))
        ctk.CTkButton(self, text="Continuar", command=self._confirmar, height=36,
                      fg_color=MAGENTA, hover_color=ROSA, text_color=FUNDO,
                      font=(FONTE_UI, 13, "bold")).pack(fill="x", padx=22, pady=(8, 0))
        self.campo.bind("<Return>", lambda _: self._confirmar())
        self.after(150, self.campo.focus_set)

    def _confirmar(self):
        valor = rk.normalizar_steam_id(self.campo.get())
        if not valor:
            self.erro.configure(text="Não reconheci. Use os 17 dígitos, o link ou o nome do perfil.")
            return
        self.resultado = (valor, bool(self.lembrar.get()))
        self.destroy()

    def pedir(self) -> tuple[str, bool] | None:
        self.after(100, self.grab_set)
        self.wait_window()
        return self.resultado


def main(argv=None):
    ap = argparse.ArgumentParser(description="Janela do ranking da lista de desejos.")
    ap.add_argument("--config", default=str(rk.PASTA / "config.json"))
    ap.add_argument("--demo", action="store_true",
                    help="dados de exemplo, sem internet nem chaves")
    args = ap.parse_args(argv)

    caminho = Path(args.config)
    cfg = rk.carregar_config(caminho)
    ctk.set_appearance_mode("dark")
    App(cfg, caminho, args.demo).mainloop()


if __name__ == "__main__":
    main()
