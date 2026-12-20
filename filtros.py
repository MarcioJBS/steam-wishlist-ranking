"""Aba "Filtros" do painel lateral: abre e recolhe, e reúne tipo, preço, idioma e gênero."""
from __future__ import annotations

import customtkinter as ctk

from tema import (BORDA, CIANO, FONTE_MONO, FONTE_UI, FUNDO, MAGENTA, PAINEL_2, ROSA, TEXTO,
                  TEXTO_FRACO)

IDIOMAS = (("pt-br", "PT-BR"), ("en", "Inglês"))


class PainelFiltros(ctk.CTkFrame):
    """`ao_mudar()` é chamado a cada clique, para a lista ser refeita na hora."""

    def __init__(self, pai, cfg: dict, ao_mudar):
        super().__init__(pai, fg_color="transparent")
        self.ao_mudar = ao_mudar
        self.tipos = {"jogos": bool(cfg["mostrar_jogos"]), "dlcs": bool(cfg["mostrar_dlcs"])}
        self.idiomas = set(cfg.get("idiomas_filtro", []))
        self.generos = set(cfg.get("generos_filtro", []))
        self._botoes: dict[tuple[str, str], ctk.CTkButton] = {}
        self.aberto = True

        self.aba = ctk.CTkButton(self, text="", anchor="w", height=28, fg_color="transparent",
                                 hover_color=PAINEL_2, text_color=MAGENTA, corner_radius=4,
                                 font=(FONTE_MONO, 12, "bold"), command=self.alternar)
        self.aba.pack(fill="x", padx=8, pady=(10, 2))
        self.corpo = ctk.CTkFrame(self, fg_color="transparent")
        self.corpo.pack(fill="x")

        self._linha_tipo(cfg)
        self._linha_preco(cfg)
        self._subtitulo("Idioma")
        self._linha_idiomas()
        self._subtitulo("Gênero")
        self.lista_generos = ctk.CTkFrame(self.corpo, fg_color="transparent")
        self.lista_generos.pack(fill="x", padx=14, pady=(0, 6))
        self.lista_generos.grid_columnconfigure(0, weight=1)
        self._mostrar_texto_vazio()
        self._pintar_aba()

    # ------------------------------------------------------------ abrir / recolher
    def alternar(self):
        self.aberto = not self.aberto
        if self.aberto:
            self.corpo.pack(fill="x")
        else:
            self.corpo.pack_forget()
        self._pintar_aba()

    def _pintar_aba(self):
        self.aba.configure(text=("▾ " if self.aberto else "▸ ") + "FILTROS" + self._resumo())

    def _resumo(self) -> str:
        """Com a aba fechada, mostra quantos filtros estão ligados."""
        ativos = sum(not v for v in self.tipos.values()) + bool(self.idiomas) + bool(self.generos)
        ativos += bool(self.preco_texto())
        return f"  ({ativos} ativo{'s' if ativos != 1 else ''})" if ativos and not self.aberto else ""

    # ------------------------------------------------------------ montagem
    def _subtitulo(self, texto):
        ctk.CTkLabel(self.corpo, text=texto, text_color=TEXTO_FRACO, anchor="w",
                     font=(FONTE_UI, 11)).pack(fill="x", padx=14, pady=(2, 2))

    def _chip(self, pai, texto, ligado, comando, altura=30, fonte=12,
              alinhamento="center") -> ctk.CTkButton:
        b = ctk.CTkButton(pai, text=texto, height=altura, corner_radius=6, border_width=1,
                          font=(FONTE_UI, fonte, "bold"), command=comando, anchor=alinhamento)
        self._pintar_chip(b, ligado)
        return b

    @staticmethod
    def _pintar_genero(botao, ligado):
        """Gênero é só o nome, sem caixa: marcado fica rosa e em negrito."""
        botao.configure(fg_color="transparent", border_width=0, hover_color=PAINEL_2,
                        text_color=MAGENTA if ligado else TEXTO,
                        font=(FONTE_UI, 12, "bold" if ligado else "normal"))

    @staticmethod
    def _pintar_chip(botao, ligado):
        botao.configure(fg_color=MAGENTA if ligado else "transparent",
                        hover_color=ROSA if ligado else PAINEL_2,
                        border_color=MAGENTA if ligado else BORDA,
                        text_color=FUNDO if ligado else TEXTO_FRACO)

    def _linha_dupla(self, itens) -> None:
        """Duas colunas de botões lado a lado: itens = [(grupo, chave, texto, ligado)]."""
        linha = ctk.CTkFrame(self.corpo, fg_color="transparent")
        linha.pack(fill="x", padx=14, pady=(0, 8))
        linha.grid_columnconfigure((0, 1), weight=1, uniform="dupla")
        for coluna, (grupo, chave, texto, ligado) in enumerate(itens):
            b = self._chip(linha, texto, ligado, lambda g=grupo, k=chave: self._clicou(g, k))
            b.grid(row=0, column=coluna, sticky="ew", padx=(0, 4) if coluna == 0 else (4, 0))
            self._botoes[(grupo, chave)] = b

    def _linha_tipo(self, cfg):
        self._linha_dupla([("tipo", "jogos", "Jogo", self.tipos["jogos"]),
                           ("tipo", "dlcs", "DLC", self.tipos["dlcs"])])

    def _linha_idiomas(self):
        self._linha_dupla([("idioma", chave, texto, chave in self.idiomas)
                           for chave, texto in IDIOMAS])

    def _linha_preco(self, cfg):
        linha = ctk.CTkFrame(self.corpo, fg_color="transparent")
        linha.pack(fill="x", padx=14, pady=(0, 6))
        ctk.CTkLabel(linha, text="Preço Máximo", text_color=TEXTO,
                     font=(FONTE_UI, 12)).pack(side="left")
        self.ent_preco = ctk.CTkEntry(linha, width=110, fg_color=FUNDO, border_color=BORDA,
                                      text_color=CIANO, font=(FONTE_MONO, 12),
                                      placeholder_text="Sem limite", justify="right")
        if cfg["preco_maximo"]:
            self.ent_preco.insert(0, str(cfg["preco_maximo"]))
        self.ent_preco.pack(side="right")
        self.ent_preco.bind("<Return>", lambda _: self.ao_mudar())
        self.ent_preco.bind("<FocusOut>", lambda _: self.ao_mudar())

    # ------------------------------------------------------------ gêneros
    def _mostrar_texto_vazio(self):
        ctk.CTkLabel(self.lista_generos, text="Aparecem depois da busca", text_color=TEXTO_FRACO,
                     font=(FONTE_UI, 11)).grid(row=0, column=0, pady=8)

    def definir_generos(self, jogos) -> None:
        """Refaz a lista com os gêneros dos jogos carregados e quantos jogos tem cada um."""
        contagem: dict[str, int] = {}
        for j in jogos:
            for g in set(j.generos):
                contagem[g] = contagem.get(g, 0) + 1
        self.generos &= set(contagem)  # tira da seleção o que não existe mais
        for w in self.lista_generos.winfo_children():
            w.destroy()
        for k in [k for k in self._botoes if k[0] == "genero"]:
            del self._botoes[k]
        if not contagem:
            self._mostrar_texto_vazio()
            return
        ordem = sorted(contagem, key=lambda g: (-contagem[g], g))
        for i, nome in enumerate(ordem):  # um gênero por linha
            b = ctk.CTkButton(self.lista_generos, text=f"{nome} ({contagem[nome]})", height=24,
                              corner_radius=4, anchor="w",
                              command=lambda g=nome: self._clicou("genero", g))
            self._pintar_genero(b, nome in self.generos)
            b.grid(row=i, column=0, sticky="ew", padx=0, pady=0)
            self._botoes[("genero", nome)] = b

    # ------------------------------------------------------------ cliques e valores
    def _clicou(self, grupo, chave):
        if grupo == "tipo":
            self.tipos[chave] = not self.tipos[chave]
            ligado = self.tipos[chave]
        else:
            conjunto = self.idiomas if grupo == "idioma" else self.generos
            conjunto.symmetric_difference_update({chave})
            ligado = chave in conjunto
        pintar = self._pintar_genero if grupo == "genero" else self._pintar_chip
        pintar(self._botoes[(grupo, chave)], ligado)
        self._pintar_aba()
        self.ao_mudar()

    def preco_texto(self) -> str:
        return self.ent_preco.get().strip()

    def valores(self) -> dict:
        """O que a janela manda para o ranking (mesmas chaves do config)."""
        texto = self.preco_texto().replace("R$", "").replace(",", ".")
        try:
            preco = float(texto) if texto else 0
        except ValueError:
            preco = 0
        return {"mostrar_jogos": self.tipos["jogos"], "mostrar_dlcs": self.tipos["dlcs"],
                "preco_maximo": preco, "idiomas_filtro": sorted(self.idiomas),
                "generos_filtro": sorted(self.generos)}
