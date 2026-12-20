"""
Dados de exemplo para `python ranking.py --demo`.

Os números são inventados, só para mostrar como a tabela e a nota funcionam.
Nada aqui reflete preços ou avaliações reais.
"""

from types import SimpleNamespace

from ranking import escolher_hltb

# appid: (nome, preço cheio, preço atual, menor Steam, % positivas, nº análises,
#         horas história, horas história+extras, horas completar)
EXEMPLOS = {
    1145360: ("Hades", 73.99, 29.59, 29.59, 98, 250000, 22, 48, 95),
    367520: ("Hollow Knight", 46.99, 23.49, 16.44, 97, 300000, 27, 42, 63),
    1086940: ("Baldur's Gate 3", 199.99, 199.99, 159.99, 96, 600000, 75, 115, 170),
    413150: ("Stardew Valley", 24.99, 24.99, 14.99, 98, 700000, 53, 95, 170),
    1245620: ("Elden Ring", 229.90, 160.93, 114.95, 92, 700000, 59, 101, 134),
    999990: ("Jogo Indie Pequeno", 19.99, 9.99, 9.99, 90, 25, 4, 6, 9),
    999991: ("Jogo Em Pré-venda", None, None, None, 0, 0, None, None, None),
    999992: ("Expansão de Exemplo", 59.99, 29.99, 29.99, 90, 5000, 12, 18, 25),
}
TIPOS = {999992: "dlc"}  # o resto é "game"


# Etiquetas inventadas (gen:1 ação, gen:3 aventura, gen:23 indie, gen:28 simulação, ...)
GENEROS = {
    1145360: ["gen:1", "gen:23", "cat:2"],
    367520: ["gen:1", "gen:25", "gen:23", "cat:2"],
    1086940: ["gen:3", "gen:25", "cat:2", "cat:9"],
    413150: ["gen:23", "gen:28", "cat:2", "cat:9"],
    1245620: ["gen:1", "gen:3", "gen:25", "cat:2"],
    999990: ["gen:23", "cat:2"],
    999991: [],
    999992: ["gen:3", "cat:2"],
}
# Quanto a conta de exemplo jogou, em minutos
JOGADOS = {1145360: 3000, 413150: 6000, 367520: 1500}


class HistoricoDemo:
    """Finge que o script já rodou antes e viu o Stardew Valley mais barato."""
    VISTOS = {413150: 12.49}

    def registrar(self, appid, preco):
        return self.VISTOS.get(appid)

    def salvar(self):
        pass


class FonteDemo:
    def __init__(self, cfg):
        self.cfg = cfg
        self.historico = HistoricoDemo()

    def tags(self, appid):
        return []

    def jogos_jogados(self):
        return list(JOGADOS.items())

    def lista_desejos(self):
        return list(EXEMPLOS)

    def menores_precos(self, jogos):
        # Simula o GG.deals; o Hollow Knight fica sem histórico para mostrar o aviso
        return {j.appid: (EXEMPLOS[j.appid][3], "GG.deals (exemplo)") for j in jogos
                if EXEMPLOS[j.appid][3] and j.appid != 367520}

    def detalhes(self, appid):
        nome, cheio, atual, *_ = EXEMPLOS[appid]
        if cheio is None:
            return {"name": nome, "is_free": False, "price_overview": None,
                    "type": TIPOS.get(appid, "game"), "tokens": GENEROS[appid]}
        desconto = round(100 * (1 - atual / cheio))
        return {"name": nome, "is_free": False,
                "price_overview": {"initial": round(cheio * 100), "final": round(atual * 100),
                                   "discount_percent": desconto},
                "type": TIPOS.get(appid, "game"), "tokens": GENEROS[appid]}

    def analises(self, appid):
        _, _, _, _, pct, total, *_ = EXEMPLOS[appid]
        return {"total_positive": round(total * pct / 100), "total_reviews": total,
                "review_score_desc": "exemplo"}

    def horas(self, nome):
        for (n, *_, hs, he, hc) in EXEMPLOS.values():
            if n == nome:
                if hs is None:
                    return escolher_hltb([], self.cfg)
                if hc is None:
                    hc = 0
                r = SimpleNamespace(game_name=n, similarity=1.0, main_story=hs,
                                    main_extra=he, completionist=hc, all_styles=he)
                return escolher_hltb([r], self.cfg)
        return None, "não achado"
