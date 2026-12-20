"""
Ranking da lista de desejos da Steam.

Junta quatro fontes:
  - Lista de desejos: API oficial da Steam (IWishlistService/GetWishlist)
  - Preço atual em BRL: API da loja Steam (appdetails)
  - Menor preço histórico: GG.deals (em reais, chave grátis), CheapShark (sem chave,
    estimado a partir do dólar) ou IsThereAnyDeal (opcional), mais um histórico
    local que o script grava a cada execução
  - Avaliações: Steam (appreviews), com a página da loja e o SteamSpy como reserva
  - Horas de jogo: HowLongToBeat (biblioteca não oficial howlongtobeatpy)

E dá uma nota de 0 a 100 por jogo, com pesos definidos no config.json.

Uso:
    python ranking.py                 # usa config.json
    python ranking.py --config outro.json
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import sys
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path

def _pasta_de_dados() -> Path:
    """Onde ficam config, cache e CSV. No .exe é a pasta do usuário no Windows
    (o .exe pode estar numa pasta sem permissão de escrita); no código-fonte, a do projeto."""
    if getattr(sys, "frozen", False):
        base = Path(os.environ.get("APPDATA") or Path.home()) / "SteamWishlistRanking"
        base.mkdir(parents=True, exist_ok=True)
        return base
    return Path(__file__).resolve().parent


PASTA = _pasta_de_dados()

try:  # gerado só na hora de montar o .exe (empacotar.py); não existe no código-fonte
    import _chaves_embutidas as _EMBUTIDAS
except ImportError:
    _EMBUTIDAS = None

# ---------------------------------------------------------------------------
# Endereços das APIs
# ---------------------------------------------------------------------------
STEAM_API = "https://api.steampowered.com"
STEAM_STORE = "https://store.steampowered.com"
ITAD_API = "https://api.isthereanydeal.com"
ITAD_SHOP_STEAM = 61  # id da loja Steam no IsThereAnyDeal
GGDEALS_API = "https://api.gg.deals/v1"
NOMES_MODO = {"historia": "História", "historia_extras": "+ Extras", "completar": "Platinar"}
STEAMSPY_API = "https://steamspy.com/api.php"  # avaliações, quando a Steam bloqueia as dela
CHEAPSHARK_API = "https://www.cheapshark.com/api/1.0"
CHEAPSHARK_LOJA_STEAM = "1"
FONTES_HISTORICO = ("auto", "ggdeals", "cheapshark", "itad", "local")

# Categorias da loja que dizem algo sobre o gosto (1 multi, 2 solo, 9 co-op, ...)
CATEGORIAS_UTEIS = {1, 2, 9, 36, 38, 49}
# Cookies para a página da loja abrir sem a tela de idade e com os nomes em inglês
COOKIES_LOJA = {"birthtime": "631152001", "mature_content": "1",
                "wants_mature_content": "1", "Steam_Language": "english"}
# Nomes em inglês dos gêneros/categorias da loja, iguais aos das tags da comunidade
# (assim "Ação" do gênero e "Action" da tag viram a mesma etiqueta, sem contar em dobro)
NOMES_GENERO = {"1": "Action", "2": "Strategy", "3": "RPG", "4": "Casual", "9": "Racing",
                "18": "Sports", "23": "Indie", "25": "Adventure", "28": "Simulation",
                "29": "Massively Multiplayer"}
NOMES_CATEGORIA = {"1": "Multiplayer", "2": "Singleplayer", "9": "Co-op", "36": "PvP",
                   "38": "Online Co-Op", "49": "PvP"}
# Tags que dizem COMO se joga, não O QUE é o jogo: pesam menos na comparação
TAGS_DE_MODO = {"tag:Singleplayer", "tag:Multiplayer", "tag:Co-op", "tag:Online Co-Op",
                "tag:PvP", "tag:Local Co-Op", "tag:Local Multiplayer", "tag:Online PvP"}
PESO_TAG_DE_MODO = 0.35
TAGS_POR_JOGO = 8  # as tags mais votadas de cada jogo entram na comparação
MIN_MINUTOS_PERFIL = 30  # jogos com menos de 30 min não contam como "jogado"

MODOS_HORAS = {
    "historia": "main_story",
    "historia_extras": "main_extra",
    "completar": "completionist",
}

CONFIG_PADRAO = {
    "steam_id": "",
    "steam_api_key": "",
    "ggdeals_api_key": "",
    "itad_api_key": "",
    # De onde vem o menor preço histórico:
    #   auto       = itad se tiver chave, senão ggdeals se tiver chave, senão cheapshark
    #   ggdeals    = GG.deals, em reais (precisa de chave grátis)
    #   cheapshark = CheapShark, sem chave, em dólar convertido pela proporção
    #   itad       = IsThereAnyDeal (precisa de chave)
    #   local      = só o histórico gravado pelo próprio script
    "fonte_historico": "auto",
    # Grava o preço de cada execução em historico_precos.json e usa o menor visto
    "historico_local": True,
    "pais": "BR",
    "modo_horas": "historia",  # historia | historia_extras | completar
    "pesos": {"desconto": 0.35, "qualidade": 0.35, "custo_hora": 0.30, "afinidade": 0.25},
    # Quantos dos jogos mais jogados da conta entram no perfil de gosto (afinidade)
    "afinidade_jogos": 30,
    # Custo por hora (R$) que vale meia nota. Abaixo disso a nota sobe, acima cai.
    "custo_hora_referencia": 3.0,
    # Jogos com menos análises que isso perdem peso na qualidade.
    "min_analises": 50,
    # Similaridade mínima para aceitar o resultado do HowLongToBeat (0 a 1).
    "hltb_similaridade_minima": 0.6,
    # Corrige horas à mão quando o HowLongToBeat erra o jogo: {"appid": horas}
    "horas_manuais": {},
    # Ignorar jogos acima deste preço atual (0 = sem limite)
    "preco_maximo": 0,
    # Quais tipos aparecem na lista (a janela tem um botão para cada)
    "mostrar_jogos": True,
    "mostrar_dlcs": True,
    # Filtros da aba "Filtros": lista vazia = não filtra. Idiomas: "pt-br", "en".
    "idiomas_filtro": [],
    "generos_filtro": [],
    "pausa_entre_requisicoes": 1.2,
    "arquivo_csv": "ranking.csv",
    "usar_cache": True,
    "cache_horas_validade": 12,
}


# ---------------------------------------------------------------------------
# Dados de um jogo
# ---------------------------------------------------------------------------
@dataclass
class Jogo:
    appid: int
    nome: str = ""
    tipo: str = ""  # "game", "dlc", ... como a loja classifica
    gratis: bool = False
    preco_atual: float | None = None
    preco_cheio: float | None = None
    desconto_pct: int | None = None
    menor_preco_qualquer_loja: float | None = None
    menor_preco_local: float | None = None
    menor_preco: float | None = None  # o que entra na nota
    menor_fonte: str = ""
    analises_positivas: int = 0
    analises_total: int = 0
    resumo_analises: str = ""
    horas_por_modo: dict = field(default_factory=dict)  # {"historia": h, ...}
    horas: float | None = None
    horas_fonte: str = ""
    custo_por_hora: float | None = None
    nota_desconto: float | None = None
    nota_qualidade: float | None = None
    nota_custo_hora: float | None = None
    tokens: list[str] = field(default_factory=list)  # gêneros/categorias da loja
    generos: list[str] = field(default_factory=list)  # nomes dos gêneros, como a loja mostra
    idiomas: list[str] = field(default_factory=list)  # "pt-br" e/ou "en", se o jogo tem
    afinidade_bruta: float | None = None  # 0 a 1, parecido com o que a conta joga
    nota_afinidade: float | None = None
    parecido_com: list[str] = field(default_factory=list)
    nota_final: float | None = None
    avisos_coleta: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    @property
    def pct_positivas(self) -> float | None:
        if not self.analises_total:
            return None
        return 100.0 * self.analises_positivas / self.analises_total


# ---------------------------------------------------------------------------
# Configuração
# ---------------------------------------------------------------------------
def normalizar_steam_id(texto: str) -> str | None:
    """Aceita o número de 17 dígitos, o link do perfil ou o nome personalizado.
    Devolve o que vale usar, ou None se não parecer um perfil da Steam."""
    t = (texto or "").strip().rstrip("/")
    if "steamcommunity.com" in t:
        t = t.split("/")[-1]
    if t.isdigit():
        return t if len(t) == 17 else None
    return t if re.fullmatch(r"[A-Za-z0-9_-]{2,32}", t) else None


def salvar_steam_id(caminho: Path, steam_id: str) -> None:
    """Grava só o steam_id no config.json, sem mexer no resto."""
    dados = {}
    if caminho.exists():
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    dados["steam_id"] = steam_id
    caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")


def esquecer_steam_id(caminho: Path) -> None:
    """Tira o steam_id do config.json (sem mexer no resto), para o programa perguntar de novo."""
    if not caminho.exists():
        return
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    if dados.pop("steam_id", None) is not None:
        caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")


def carregar_config(caminho: Path) -> dict:
    cfg = json.loads(json.dumps(CONFIG_PADRAO))
    if caminho.exists():
        with open(caminho, encoding="utf-8") as f:
            dados = json.load(f)
        for k, v in dados.items():
            if k == "pesos" and isinstance(v, dict):
                cfg["pesos"].update(v)
            elif not k.startswith("_"):
                cfg[k] = v
    # Chaves que vieram embutidas no .exe, se o config não trouxer as suas
    for chave in ("steam_api_key", "ggdeals_api_key", "itad_api_key"):
        if not cfg.get(chave):
            cfg[chave] = getattr(_EMBUTIDAS, chave.upper(), "")
    # Variáveis de ambiente têm prioridade (bom para não deixar chave em arquivo)
    for env, chave in (("STEAM_ID", "steam_id"),
                       ("STEAM_API_KEY", "steam_api_key"),
                       ("ITAD_API_KEY", "itad_api_key"),
                       ("GGDEALS_API_KEY", "ggdeals_api_key")):
        if os.environ.get(env):
            cfg[chave] = os.environ[env].strip()
    if cfg["fonte_historico"] not in FONTES_HISTORICO:
        raise SystemExit(f"fonte_historico inválida: {cfg['fonte_historico']!r}. "
                         f"Use uma destas: {', '.join(FONTES_HISTORICO)}")
    if cfg["modo_horas"] not in MODOS_HORAS:
        raise SystemExit(f"modo_horas inválido: {cfg['modo_horas']!r}. "
                         f"Use um destes: {', '.join(MODOS_HORAS)}")
    return cfg


# ---------------------------------------------------------------------------
# Cache simples em disco (evita bater nas APIs toda vez)
# ---------------------------------------------------------------------------
class Cache:
    def __init__(self, caminho: Path, ativo: bool, validade_horas: float):
        self.caminho = caminho
        self.ativo = ativo
        self.validade = validade_horas * 3600
        self.dados: dict = {}
        if ativo and caminho.exists():
            try:
                self.dados = json.loads(caminho.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.dados = {}

    def pegar(self, chave: str):
        if not self.ativo:
            return None
        item = self.dados.get(chave)
        if item and time.time() - item["t"] < self.validade:
            return item["v"]
        return None

    def guardar(self, chave: str, valor):
        if self.ativo:
            self.dados[chave] = {"t": time.time(), "v": valor}

    def salvar(self):
        if self.ativo:
            self.caminho.write_text(json.dumps(self.dados, ensure_ascii=False),
                                    encoding="utf-8")


def _float(v) -> float | None:
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


class HistoricoLocal:
    """Guarda o menor preço da Steam (R$) que o script já viu para cada jogo.
    Fica mais útil quanto mais vezes você roda o script."""

    def __init__(self, caminho: Path, ativo: bool):
        self.caminho = caminho
        self.ativo = ativo
        self.dados: dict = {}
        if ativo and caminho.exists():
            try:
                self.dados = json.loads(caminho.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.dados = {}

    def registrar(self, appid: int, preco: float | None) -> float | None:
        """Anota o preço de hoje e devolve o menor já visto.
        No primeiro dia em que o jogo aparece devolve None: comparar o preço
        de hoje com ele mesmo faria parecer que está no menor preço da história."""
        if not self.ativo:
            return None
        hoje = time.strftime("%Y-%m-%d")
        item = self.dados.get(str(appid))
        if preco is not None and preco > 0:
            if not item:
                item = {"menor": preco, "data_menor": hoje, "primeiro_dia": hoje}
            elif preco < item["menor"]:
                item.update(menor=preco, data_menor=hoje)
            item["ultimo"], item["data_ultimo"] = preco, hoje
            self.dados[str(appid)] = item
        if not item or item.get("primeiro_dia", "") >= hoje:
            return None
        return item["menor"]

    def salvar(self):
        if self.ativo:
            self.caminho.write_text(json.dumps(self.dados, ensure_ascii=False, indent=1),
                                    encoding="utf-8")


# ---------------------------------------------------------------------------
# Coleta de dados (rede)
# ---------------------------------------------------------------------------
class Coletor:
    def __init__(self, cfg: dict, cache: Cache):
        import requests  # importado só quando precisa de rede
        self.cfg = cfg
        self.cache = cache
        self.http = requests.Session()
        self.http.headers["User-Agent"] = "steam-wishlist-ranking/1.0"
        self.pausa = float(cfg["pausa_entre_requisicoes"])
        self._ultima = 0.0
        self._analises_bloqueadas = False  # a Steam passou a responder HTML: para de tentar
        self.historico = HistoricoLocal(PASTA / "historico_precos.json",
                                        bool(cfg["historico_local"]))

    def _esperar_loja(self):
        """A loja da Steam limita ~200 requisições a cada 5 minutos."""
        espera = self.pausa - (time.time() - self._ultima)
        if espera > 0:
            time.sleep(espera)
        self._ultima = time.time()

    def _get(self, url, params=None, loja=False):
        if loja:
            self._esperar_loja()
        for tentativa in range(3):
            r = self.http.get(url, params=params, timeout=30)
            if r.status_code == 429:
                time.sleep(30 * (tentativa + 1))
                continue
            r.raise_for_status()
            return r.json()
        r.raise_for_status()

    def _post(self, url, params, corpo):
        r = self.http.post(url, params=params, json=corpo, timeout=30)
        r.raise_for_status()
        return r.json()

    # --- Steam ------------------------------------------------------------
    def steamid64(self) -> str:
        sid = str(self.cfg["steam_id"]).strip().rstrip("/")
        if "steamcommunity.com" in sid:
            sid = sid.split("/")[-1]
        if sid.isdigit() and len(sid) == 17:
            return sid
        if not self.cfg["steam_api_key"]:
            raise SystemExit("O steam_id não é numérico (SteamID64). Para usar o nome do "
                             "perfil, preencha a steam_api_key ou use o número de 17 dígitos.")
        dados = self._get(f"{STEAM_API}/ISteamUser/ResolveVanityURL/v1/",
                          {"key": self.cfg["steam_api_key"], "vanityurl": sid})
        resp = dados.get("response", {})
        if resp.get("success") != 1:
            raise SystemExit(f"Não achei o perfil Steam {sid!r}.")
        return resp["steamid"]

    def lista_desejos(self) -> list[int]:
        params = {"steamid": self.steamid64()}
        if self.cfg["steam_api_key"]:
            params["key"] = self.cfg["steam_api_key"]
        dados = self._get(f"{STEAM_API}/IWishlistService/GetWishlist/v1/", params)
        itens = dados.get("response", {}).get("items", [])
        if not itens:
            raise SystemExit("A lista de desejos veio vazia. Confira se ela está pública "
                             "(Perfil > Editar perfil > Privacidade > Detalhes do jogo: Público).")
        itens.sort(key=lambda i: i.get("priority", 0))
        return [int(i["appid"]) for i in itens]

    def detalhes(self, appid: int) -> dict | None:
        chave = f"det:{appid}:{self.cfg['pais']}"
        em_cache = self.cache.pegar(chave)
        if em_cache is not None and "idiomas" in em_cache:
            return em_cache
        dados = self._get(f"{STEAM_STORE}/api/appdetails",
                          {"appids": appid, "cc": self.cfg["pais"].lower(), "l": "brazilian"},
                          loja=True)
        bloco = (dados or {}).get(str(appid), {})
        res = bloco.get("data") if bloco.get("success") else None
        if res:
            tokens = tokens_do_jogo(res)
            generos = [g["description"] for g in res.get("genres") or [] if g.get("description")]
            idiomas = idiomas_do_jogo(res.get("supported_languages") or "")
            res = {k: res.get(k) for k in ("name", "is_free", "price_overview", "type",
                                            "release_date")}
            res["tokens"], res["generos"], res["idiomas"] = tokens, generos, idiomas
        self.cache.guardar(chave, res)
        return res

    def jogos_jogados(self) -> list[tuple[int, int]]:
        """[(appid, minutos jogados)] da conta. Precisa da chave da Steam e do perfil
        com 'Detalhes do jogo' público."""
        if not self.cfg["steam_api_key"]:
            return []
        dados = self._get(f"{STEAM_API}/IPlayerService/GetOwnedGames/v1/",
                          {"key": self.cfg["steam_api_key"], "steamid": self.steamid64(),
                           "include_played_free_games": 1, "format": "json"})
        jogos = (dados or {}).get("response", {}).get("games", [])
        return [(int(g["appid"]), int(g.get("playtime_forever", 0))) for g in jogos]

    def analises(self, appid: int) -> dict:
        """{"total_positive", "total_reviews"} de todos os idiomas, como a Steam mostra.

        Ordem: API da Steam; SteamSpy (também soma todos os idiomas); página da loja, que
        só conta o idioma da página, mas cobre DLC e jogos novos que o SteamSpy não tem."""
        chave = f"rev2:{appid}"
        em_cache = self.cache.pegar(chave)
        if em_cache is not None:
            return em_cache
        if not self._analises_bloqueadas:
            try:
                dados = self._get(f"{STEAM_STORE}/appreviews/{appid}",
                                  {"json": 1, "language": "all", "purchase_type": "all",
                                   "num_per_page": 0, "filter": "summary"}, loja=True)
                res = dados.get("query_summary", {}) if dados else {}
                self.cache.guardar(chave, res)
                return res
            except ValueError:  # a Steam devolveu HTML em vez de JSON
                self._analises_bloqueadas = True
                print("  (a Steam bloqueou as avaliações; usando o SteamSpy)", flush=True)
        spy = self.steamspy(appid)
        total = spy.get("positive", 0) + spy.get("negative", 0)
        if total:
            res = {"total_positive": spy["positive"], "total_reviews": total}
        else:
            pagina = (self._dados_da_loja(appid) or {}).get("avaliacoes")
            if not pagina:
                return {}
            res = {"total_positive": pagina[0], "total_reviews": pagina[1]}
        self.cache.guardar(chave, res)
        return res

    def steamspy(self, appid: int) -> dict:
        """{"positive", "negative", "tags": {nome: votos}} do SteamSpy.
        Devolve {} se ele não responder (e então não vai para o cache)."""
        chave = f"spy:{appid}"
        em_cache = self.cache.pegar(chave)
        if em_cache is not None:
            return em_cache
        try:
            dados = self._get(STEAMSPY_API, {"request": "appdetails", "appid": appid},
                              loja=True) or {}
            tags = dados.get("tags")
            res = {"positive": int(dados.get("positive") or 0),
                   "negative": int(dados.get("negative") or 0),
                   "tags": tags if isinstance(tags, dict) else {}}
        except Exception:  # sem rede, HTTP ou JSON inválido: segue sem esses dados
            return {}
        self.cache.guardar(chave, res)
        return res

    def _dados_da_loja(self, appid: int) -> dict | None:
        """Lê a página do jogo na loja (em inglês): tags e nota de avaliações.
        None se a página não respondeu."""
        chave = f"loja:{appid}"
        em_cache = self.cache.pegar(chave)
        if em_cache is not None:
            return em_cache
        try:
            self._esperar_loja()
            r = self.http.get(f"{STEAM_STORE}/app/{appid}/", cookies=COOKIES_LOJA, timeout=30)
            r.raise_for_status()
        except Exception:  # sem rede, 429, etc.
            return None
        dados = {"tags": extrair_tags_da_pagina(r.text),
                 "avaliacoes": extrair_avaliacoes_da_pagina(r.text)}
        self.cache.guardar(chave, dados)
        return dados

    def tags(self, appid: int) -> list[str]:
        """As etiquetas mais votadas pela comunidade ("tag:Roguelike", ...).
        Vêm da página da loja; se ela não responder ou vier sem tags, do SteamSpy."""
        nomes = (self._dados_da_loja(appid) or {}).get("tags") or []
        if not nomes:
            votos = self.steamspy(appid).get("tags") or {}
            nomes = sorted(votos, key=lambda t: -votos[t])
        return [f"tag:{n}" for n in nomes[:TAGS_POR_JOGO]]

    # --- IsThereAnyDeal ----------------------------------------------------
    def precos_historicos(self, appids: list[int]) -> dict[int, dict]:
        """Devolve {appid: {"menor_steam": x, "menor_geral": y}}."""
        chave_api = self.cfg["itad_api_key"]
        if not chave_api:
            return {}
        saida: dict[int, dict] = {}
        faltando = []
        for a in appids:
            c = self.cache.pegar(f"itad:{a}:{self.cfg['pais']}")
            if c is not None:
                saida[a] = c
            else:
                faltando.append(a)
        if not faltando:
            return saida

        # 1) appid da Steam -> id do jogo no ITAD (em lote)
        mapa: dict[str, int] = {}
        for i in range(0, len(faltando), 200):
            lote = [f"app/{a}" for a in faltando[i:i + 200]]
            r = self._post(f"{ITAD_API}/lookup/id/shop/{ITAD_SHOP_STEAM}/v1",
                           {"key": chave_api}, lote)
            for shop_id, itad_id in (r or {}).items():
                if itad_id:
                    mapa[itad_id] = int(shop_id.split("/")[1])
        ids = list(mapa)

        # 2) menor preço histórico na Steam e em qualquer loja
        menor_steam: dict[str, float] = {}
        menor_geral: dict[str, float] = {}
        for i in range(0, len(ids), 200):
            lote = ids[i:i + 200]
            r = self._post(f"{ITAD_API}/games/storelow/v2",
                           {"key": chave_api, "country": self.cfg["pais"],
                            "shops": ITAD_SHOP_STEAM}, lote)
            for item in r or []:
                for low in item.get("lows", []):
                    if low.get("shop", {}).get("id") == ITAD_SHOP_STEAM:
                        menor_steam[item["id"]] = low["price"]["amount"]
            r = self._post(f"{ITAD_API}/games/prices/v3",
                           {"key": chave_api, "country": self.cfg["pais"]}, lote)
            for item in r or []:
                low = (item.get("historyLow") or {}).get("all")
                if low:
                    menor_geral[item["id"]] = low["amount"]

        for itad_id, appid in mapa.items():
            valor = {"menor_steam": menor_steam.get(itad_id),
                     "menor_geral": menor_geral.get(itad_id)}
            saida[appid] = valor
            self.cache.guardar(f"itad:{appid}:{self.cfg['pais']}", valor)
        return saida

    # --- Escolha da fonte -----------------------------------------------------
    def fonte_escolhida(self) -> str:
        f = self.cfg["fonte_historico"]
        if f != "auto":
            return f
        if self.cfg["itad_api_key"]:
            return "itad"
        if self.cfg["ggdeals_api_key"]:
            return "ggdeals"
        return "cheapshark"

    def menores_precos(self, jogos: list["Jogo"]) -> dict[int, tuple[float, str]]:
        """Menor preço histórico em R$ por appid: {appid: (valor, fonte)}."""
        fonte = self.fonte_escolhida()
        appids = [j.appid for j in jogos]
        if fonte == "itad":
            res = self.precos_historicos(appids)
            return {a: (v.get("menor_steam") or v.get("menor_geral"),
                        "IsThereAnyDeal (Steam)" if v.get("menor_steam")
                        else "IsThereAnyDeal (qualquer loja)")
                    for a, v in res.items() if v.get("menor_steam") or v.get("menor_geral")}
        if fonte == "ggdeals":
            try:
                return self.menores_ggdeals(appids)
            except Exception as e:
                if self.cfg["fonte_historico"] != "auto":
                    raise
                print(f"GG.deals falhou ({type(e).__name__}); usando CheapShark.",
                      flush=True)
                return self.menores_cheapshark(jogos)
        if fonte == "cheapshark":
            return self.menores_cheapshark(jogos)
        return {}

    # --- GG.deals -------------------------------------------------------------
    def menores_ggdeals(self, appids: list[int]) -> dict[int, tuple[float, str]]:
        chave_api = self.cfg["ggdeals_api_key"]
        if not chave_api:
            raise SystemExit("fonte_historico é ggdeals, mas falta a ggdeals_api_key.")
        regiao = self.cfg["pais"].lower()
        saida: dict[int, tuple[float, str]] = {}
        faltando = []
        for a in appids:
            c = self.cache.pegar(f"gg:{a}:{regiao}")
            if c is not None:
                if c:
                    saida[a] = (c[0], c[1])
            else:
                faltando.append(a)
        for i in range(0, len(faltando), 100):  # limite: 100 por requisição
            lote = faltando[i:i + 100]
            r = self._get(f"{GGDEALS_API}/prices/by-steam-app-id/",
                          {"ids": ",".join(map(str, lote)), "key": chave_api,
                           "region": regiao})
            dados = (r or {}).get("data") or {}
            for a in lote:
                item = dados.get(str(a))
                precos = (item or {}).get("prices") or {}
                valor = _float(precos.get("historicalRetail"))
                if valor is not None:
                    moeda = precos.get("currency", "")
                    fonte = "GG.deals" + ("" if moeda in ("", "BRL") else f" ({moeda})")
                    saida[a] = (valor, fonte)
                    self.cache.guardar(f"gg:{a}:{regiao}", [valor, fonte])
                else:
                    self.cache.guardar(f"gg:{a}:{regiao}", [])
        return saida

    # --- CheapShark -----------------------------------------------------------
    def menores_cheapshark(self, jogos: list["Jogo"]) -> dict[int, tuple[float, str]]:
        """CheapShark só tem dólar. Converte pela proporção: se o menor preço em US$
        foi 40% do preço cheio em US$, estima 40% do preço cheio em R$ na Steam."""
        saida: dict[int, tuple[float, str]] = {}
        for j in jogos:
            if not j.preco_cheio:
                continue
            chave = f"cs:{j.appid}"
            dados = self.cache.pegar(chave)
            if dados is None:
                dados = self._cheapshark_jogo(j.appid)
                self.cache.guardar(chave, dados)
            if dados and dados.get("menor") and dados.get("cheio"):
                proporcao = min(1.0, dados["menor"] / dados["cheio"])
                saida[j.appid] = (round(j.preco_cheio * proporcao, 2),
                                  f"CheapShark (estimado: {proporcao * 100:.0f}% do cheio)")
        return saida

    def _cheapshark_jogo(self, appid: int) -> dict:
        lista = self._get(f"{CHEAPSHARK_API}/games",
                          {"steamAppID": appid, "limit": 1}, loja=True) or []
        if not lista:
            return {}
        info = self._get(f"{CHEAPSHARK_API}/games", {"id": lista[0]["gameID"]},
                         loja=True) or {}
        menor = _float((info.get("cheapestPriceEver") or {}).get("price"))
        cheio = None
        for d in info.get("deals", []):
            if d.get("storeID") == CHEAPSHARK_LOJA_STEAM:
                cheio = _float(d.get("retailPrice"))
                break
        if cheio is None:  # sem oferta na Steam: usa o maior preço cheio listado
            valores = [_float(d.get("retailPrice")) for d in info.get("deals", [])]
            valores = [v for v in valores if v]
            cheio = max(valores) if valores else None
        return {"menor": menor, "cheio": cheio}

    # --- HowLongToBeat ------------------------------------------------------
    def horas(self, nome: str) -> tuple[dict, str]:
        chave = f"hltb2:{nome}"
        em_cache = self.cache.pegar(chave)
        if em_cache is not None:
            return em_cache[0], em_cache[1]
        try:
            from howlongtobeatpy import HowLongToBeat
            resultados = HowLongToBeat().search(nome) or []
        except Exception as e:  # biblioteca não oficial: o site pode mudar
            return {}, f"erro no HowLongToBeat: {e}"
        res = escolher_hltb(resultados, self.cfg)
        self.cache.guardar(chave, list(res))
        return res


def escolher_hltb(resultados, cfg) -> tuple[dict, str]:
    """Escolhe o resultado mais parecido e devolve ({modo: horas}, descrição da fonte)."""
    if not resultados:
        return {}, "não achado no HowLongToBeat"
    melhor = max(resultados, key=lambda r: r.similarity)
    if melhor.similarity < cfg["hltb_similaridade_minima"]:
        return {}, f"HowLongToBeat incerto ({melhor.game_name})"
    horas = {}
    for modo, campo in MODOS_HORAS.items():
        h = getattr(melhor, campo, None)
        if h:
            horas[modo] = float(h)
    if not horas:
        return {}, f"HowLongToBeat sem tempo ({melhor.game_name})"
    return horas, f"HLTB {melhor.game_name}"


def horas_do_modo(horas: dict, modo: str) -> float | None:
    """Horas do modo pedido. Se o HowLongToBeat não tem esse modo, devolve None: nunca
    troca por outro, para não mexer no custo por hora sem avisar."""
    return horas.get(modo) or None


# ---------------------------------------------------------------------------
# Notas
# ---------------------------------------------------------------------------
def limite_inferior_wilson(positivas: int, total: int, z: float = 1.96) -> float:
    """Proporção de positivas 'pessimista': pune jogos com poucas análises."""
    if total == 0:
        return 0.0
    p = positivas / total
    den = 1 + z * z / total
    centro = p + z * z / (2 * total)
    margem = z * math.sqrt((p * (1 - p) + z * z / (4 * total)) / total)
    return (centro - margem) / den


def calcular_notas(jogo: Jogo, cfg: dict) -> None:
    # Desconto real: 1.0 quando o preço atual é igual ao menor já registrado.
    menor = jogo.menor_preco
    if jogo.preco_atual and menor:
        jogo.nota_desconto = max(0.0, min(1.0, menor / jogo.preco_atual))
    elif jogo.preco_atual and jogo.preco_cheio and not menor:
        # Sem histórico: usa o desconto atual da Steam como aproximação
        jogo.nota_desconto = (jogo.desconto_pct or 0) / 100
        jogo.avisos.append("sem menor preço histórico")

    # Qualidade: avaliação pessimista + leve corte para poucas análises
    if jogo.analises_total:
        q = limite_inferior_wilson(jogo.analises_positivas, jogo.analises_total)
        min_a = max(1, int(cfg["min_analises"]))
        if jogo.analises_total < min_a:
            q *= 0.5 + 0.5 * jogo.analises_total / min_a
            jogo.avisos.append("poucas análises")
        jogo.nota_qualidade = q

    # Custo por hora: R$ referência/hora vale 0,5; mais barato sobe, mais caro desce
    if jogo.horas and jogo.preco_atual is not None:
        jogo.custo_por_hora = jogo.preco_atual / jogo.horas
        ref = float(cfg["custo_hora_referencia"]) or 1.0
        jogo.nota_custo_hora = 1.0 / (1.0 + jogo.custo_por_hora / ref)

    # Nota final: média ponderada só com as partes que existem
    pesos = cfg["pesos"]
    partes = [(jogo.nota_desconto, pesos.get("desconto", 0)),
              (jogo.nota_qualidade, pesos.get("qualidade", 0)),
              (jogo.nota_custo_hora, pesos.get("custo_hora", 0)),
              (jogo.nota_afinidade, pesos.get("afinidade", 0))]
    soma_pesos = sum(p for v, p in partes if v is not None)
    if soma_pesos > 0:
        jogo.nota_final = 100 * sum(v * p for v, p in partes if v is not None) / soma_pesos
    faltam = [n for (v, p), n in zip(partes, ("desconto", "qualidade", "horas", "afinidade"))
              if v is None and p > 0]
    if faltam:
        jogo.avisos.append("nota sem " + ", ".join(faltam))


# ---------------------------------------------------------------------------
# Afinidade: quanto o jogo se parece com o que a conta mais joga
# ---------------------------------------------------------------------------
def extrair_tags_da_pagina(html: str) -> list[str]:
    """Lê as tags populares embutidas na página da loja (InitAppTagModal)."""
    achado = re.search(r"InitAppTagModal\(\s*\d+,\s*(\[.*?\])\s*,", html, re.S)
    if not achado:
        return []
    try:
        return [str(t["name"]) for t in json.loads(achado.group(1)) if t.get("name")]
    except (ValueError, KeyError, TypeError):
        return []


def extrair_avaliacoes_da_pagina(html: str) -> tuple[int, int] | None:
    """(positivas, total) lido de "79% of the 1,980 user reviews for this game are positive".
    None se a página não mostra nota (poucas avaliações)."""
    achado = re.search(r"(\d{1,3})% of the ([\d.,]+) user reviews for this game", html)
    if not achado:
        return None
    total = int(re.sub(r"[.,]", "", achado.group(2)))
    return (round(total * int(achado.group(1)) / 100), total) if total else None


def rotulo_analises(positivas: int, total: int) -> str:
    """Resumo das análises no estilo da Steam ("Muito positivas"), pelas mesmas faixas dela."""
    if total < 10:
        return "Poucas análises" if total else "Sem análises"
    pct = 100 * positivas / total
    if pct >= 80:
        if pct >= 95 and total >= 500:
            return "Extremamente positivas"
        return "Muito positivas" if total >= 50 else "Positivas"
    if pct >= 70:
        return "Majoritariamente positivas"
    if pct >= 40:
        return "Mistas"
    if pct >= 20:
        return "Majoritariamente negativas"
    if total >= 500:
        return "Extremamente negativas"
    return "Muito negativas" if total >= 50 else "Negativas"


def etiquetas_do_jogo(tokens_loja: list[str], tags: list[str]) -> list[str]:
    """Junta gêneros/categorias da loja e tags da comunidade numa lista só, sem repetir."""
    nomes = []
    for t in tokens_loja:
        tipo, _, ident = t.partition(":")
        tabela = NOMES_GENERO if tipo == "gen" else NOMES_CATEGORIA if tipo == "cat" else {}
        if ident in tabela:
            nomes.append(f"tag:{tabela[ident]}")
    return list(dict.fromkeys(nomes + tags))


def idiomas_do_jogo(texto: str) -> list[str]:
    """Lê "Inglês<strong>*</strong>, Português (Brasil)<br>..." e devolve ["en", "pt-br"]
    (só os que o programa filtra). Entende os nomes em português e em inglês."""
    nomes = re.sub(r"<[^>]+>|\*", "", texto.split("<br>")[0]).split(",")  # sem tags e sem o "*" do áudio
    achados = []
    for nome in (n.strip().lower() for n in nomes):
        if nome in ("inglês", "ingles", "english"):
            achados.append("en")
        elif ("portugu" in nome) and ("brasil" in nome or "brazil" in nome):
            achados.append("pt-br")
    return achados


def tokens_do_jogo(det: dict) -> list[str]:
    """Gêneros e algumas categorias da loja, como etiquetas ("gen:1", "cat:2")."""
    tokens = [f"gen:{g['id']}" for g in det.get("genres") or [] if g.get("id")]
    tokens += [f"cat:{c['id']}" for c in det.get("categories") or []
               if c.get("id") in CATEGORIAS_UTEIS]
    return tokens


def calcular_idf(listas_de_tokens: list[list[str]]) -> dict[str, float]:
    """Etiquetas que quase todo jogo tem ("Ação") valem pouco; as raras ("Roguelike") valem mais."""
    total = len(listas_de_tokens)
    freq: dict[str, int] = {}
    for tokens in listas_de_tokens:
        for t in set(tokens):
            freq[t] = freq.get(t, 0) + 1
    return {t: (math.log((1 + total) / (1 + n)) + 1)
            * (PESO_TAG_DE_MODO if t in TAGS_DE_MODO else 1.0) for t, n in freq.items()}


def construir_perfil(jogados: list[tuple[str, int, list[str]]],
                     idf: dict[str, float] | None = None) -> dict | None:
    """jogados = [(nome, minutos, tokens)]. Cada etiqueta pesa o log das horas jogadas
    vezes a sua raridade (idf), então 500 h num gênero pesa mais que 5 h, sem esmagar o resto."""
    idf = idf or {}
    pesos: dict[str, float] = {}
    for _, minutos, tokens in jogados:
        w = math.log1p(minutos / 60)
        for t in tokens:
            pesos[t] = pesos.get(t, 0.0) + w * idf.get(t, 1.0)
    if not pesos:
        return None
    return {"pesos": pesos, "idf": idf,
            "norma": math.sqrt(sum(v * v for v in pesos.values())),
            "jogos": [(nome, set(tokens)) for nome, _, tokens in jogados if tokens]}


def afinidade_bruta(tokens: list[str], perfil: dict | None) -> float | None:
    """Cosseno entre as etiquetas do jogo (pesadas pela raridade) e o perfil (0 a 1)."""
    if not tokens or not perfil:
        return None
    idf = perfil["idf"]
    g = {t: idf.get(t, 1.0) for t in set(tokens)}
    produto = sum(perfil["pesos"].get(t, 0.0) * v for t, v in g.items())
    norma_jogo = math.sqrt(sum(v * v for v in g.values()))
    return produto / (norma_jogo * perfil["norma"])


def parecidos_com(tokens: list[str], perfil: dict | None, quantos: int = 2,
                  minimo: float = 0.2) -> list[str]:
    """Os jogos já jogados mais parecidos (Jaccard pesado pela raridade das etiquetas).
    Só entra quem passa de `minimo`: melhor não citar ninguém do que citar um jogo sem relação."""
    if not tokens or not perfil:
        return []
    idf = perfil["idf"]
    alvo = set(tokens)

    def peso(conj):
        return sum(idf.get(t, 1.0) for t in conj)

    pontos = [(peso(alvo & t) / peso(alvo | t), nome) for nome, t in perfil["jogos"]]
    pontos = [p for p in pontos if p[0] >= minimo]
    pontos.sort(key=lambda p: -p[0])
    return [nome for _, nome in pontos[:quantos]]


def jogos_do_perfil(cfg: dict, fonte) -> list[tuple[str, int, list[str]]]:
    """Os jogos mais jogados da conta com as suas etiquetas: [(nome, minutos, tokens)]."""
    try:
        jogados = [(a, m) for a, m in fonte.jogos_jogados() if m >= MIN_MINUTOS_PERFIL]
        jogados.sort(key=lambda x: -x[1])
        itens = []
        for appid, minutos in jogados[:max(1, int(cfg["afinidade_jogos"]))]:
            det = fonte.detalhes(appid)
            tokens = etiquetas_do_jogo((det or {}).get("tokens") or [], fonte.tags(appid))
            if det and tokens:
                itens.append((det.get("name") or str(appid), minutos, tokens))
        return itens
    except SystemExit:
        raise
    except Exception as e:  # sem perfil a nota segue sem afinidade
        print(f"  (afinidade indisponível: {type(e).__name__})", flush=True)
        return []


# ---------------------------------------------------------------------------
# Montagem
# ---------------------------------------------------------------------------
def coletar_jogos(cfg: dict, fonte, progresso=None) -> list[Jogo]:
    """Busca os dados de todos os jogos, sem calcular nota.

    `fonte` é um Coletor (ou um objeto com os mesmos métodos, como nos testes).
    `progresso(n, total, nome)` é chamado a cada jogo (opcional).
    """
    progresso = progresso or (lambda n, t, nome: None)
    appids = fonte.lista_desejos()
    progresso(0, len(appids), "")
    itens_perfil = jogos_do_perfil(cfg, fonte)
    jogos: list[Jogo] = []
    for n, appid in enumerate(appids, 1):
        j = Jogo(appid=appid)
        det = fonte.detalhes(appid)
        if not det:
            j.nome = f"(app {appid})"
            j.avisos_coleta.append("sem dados na loja (pode não estar à venda no Brasil)")
            progresso(n, len(appids), j.nome)
            jogos.append(j)
            continue
        j.nome = det.get("name") or f"(app {appid})"
        j.tipo = det.get("type") or ""
        j.generos = list(det.get("generos") or [])
        j.idiomas = list(det.get("idiomas") or [])
        j.tokens = etiquetas_do_jogo(det.get("tokens") or [], fonte.tags(appid))
        progresso(n, len(appids), j.nome)
        j.gratis = bool(det.get("is_free"))
        po = det.get("price_overview")
        if po:
            j.preco_atual = po["final"] / 100
            j.preco_cheio = po["initial"] / 100
            j.desconto_pct = po.get("discount_percent", 0)
        elif j.gratis:
            j.preco_atual = 0.0
        else:
            j.avisos_coleta.append("sem preço (pré-venda ou indisponível)")

        rev = fonte.analises(appid)
        j.analises_positivas = int(rev.get("total_positive", 0))
        j.analises_total = int(rev.get("total_reviews", 0))
        j.resumo_analises = rotulo_analises(j.analises_positivas, j.analises_total)

        j.horas_por_modo, j.horas_fonte = fonte.horas(j.nome)
        jogos.append(j)

    # Afinidade: só dá para pesar a raridade das etiquetas depois de ver todos os jogos
    idf = calcular_idf([t for _, _, t in itens_perfil] + [j.tokens for j in jogos if j.tokens])
    perfil = construir_perfil(itens_perfil, idf)
    for j in jogos:
        j.afinidade_bruta = afinidade_bruta(j.tokens, perfil)
        j.parecido_com = parecidos_com(j.tokens, perfil)

    # Menor preço histórico (depende do preço cheio, por isso vem depois)
    try:
        menores = fonte.menores_precos(jogos)
    except SystemExit:
        raise
    except Exception as e:  # a fonte de histórico caiu: segue sem ela
        menores = {}
        for j in jogos:
            j.avisos_coleta.append(f"histórico indisponível ({type(e).__name__})")
    for j in jogos:
        if j.appid in menores:
            j.menor_preco_qualquer_loja, j.menor_fonte = menores[j.appid]
        j.menor_preco_local = fonte.historico.registrar(j.appid, j.preco_atual)
        candidatos = [(v, f) for v, f in ((j.menor_preco_qualquer_loja, j.menor_fonte),
                                          (j.menor_preco_local, "histórico local"))
                      if v]
        if candidatos:
            j.menor_preco, j.menor_fonte = min(candidatos, key=lambda c: c[0])
    fonte.historico.salvar()
    return jogos


def tipo_visivel(jogo: Jogo, cfg: dict) -> bool:
    """DLC segue o botão "DLC"; todo o resto (jogo, tipo desconhecido) segue o botão "Jogo"."""
    return cfg["mostrar_dlcs"] if jogo.tipo == "dlc" else cfg["mostrar_jogos"]


def jogo_visivel(jogo: Jogo, cfg: dict) -> bool:
    """Passa nos filtros da aba. Dentro de gêneros e de idiomas vale "qualquer um dos
    marcados"; entre tipo, gêneros e idiomas, todos precisam passar. Nada marcado = não filtra."""
    if not tipo_visivel(jogo, cfg):
        return False
    generos, idiomas = cfg["generos_filtro"], cfg["idiomas_filtro"]
    if generos and not set(generos) & set(jogo.generos):
        return False
    return not idiomas or bool(set(idiomas) & set(jogo.idiomas))


def pontuar(jogos: list[Jogo], cfg: dict) -> list[Jogo]:
    """Calcula as notas com a config atual e devolve a lista ordenada.
    Pode ser chamado de novo (ex.: ao mexer nos pesos) sem buscar nada na rede."""
    maior_afinidade = max((j.afinidade_bruta for j in jogos if j.afinidade_bruta),
                          default=0)
    for j in jogos:
        j.avisos = list(j.avisos_coleta)
        j.nota_desconto = j.nota_qualidade = j.nota_custo_hora = None
        j.nota_final = j.custo_por_hora = None
        # o jogo mais parecido com o seu gosto tira 1,0; os outros, proporcional
        j.nota_afinidade = (j.afinidade_bruta / maior_afinidade
                            if maior_afinidade and j.afinidade_bruta is not None else None)
        manual = cfg["horas_manuais"].get(str(j.appid))
        if manual:
            j.horas = float(manual)
            j.avisos.append("horas manuais")
        else:
            j.horas = horas_do_modo(j.horas_por_modo, cfg["modo_horas"])
            if j.horas is None and j.horas_por_modo:
                j.avisos.append(f"sem horas de {NOMES_MODO[cfg['modo_horas']]} no HowLongToBeat")
        if j.preco_atual is None and not j.gratis:
            continue
        calcular_notas(j, cfg)
    visiveis = jogos
    if cfg["preco_maximo"]:
        visiveis = [j for j in jogos
                    if j.preco_atual is None or j.preco_atual <= cfg["preco_maximo"]]
    visiveis = [j for j in visiveis if jogo_visivel(j, cfg)]
    return sorted(visiveis, key=lambda j: (j.nota_final is None, -(j.nota_final or 0)))


def montar_jogos(cfg: dict, fonte) -> list[Jogo]:
    """Coleta e pontua, mostrando o progresso no terminal."""
    def mostrar(n, total, nome):
        if n == 0:
            print(f"{total} jogos na lista de desejos. Buscando dados...", flush=True)
        else:
            print(f"  [{n}/{total}] {nome}", flush=True)
    return pontuar(coletar_jogos(cfg, fonte, mostrar), cfg)


# ---------------------------------------------------------------------------
# Saída
# ---------------------------------------------------------------------------
def brl(v):
    if v is None:
        return "-"
    return ("R$ " + f"{v:,.2f}").replace(",", "X").replace(".", ",").replace("X", ".")


def num(v, casas=1):
    return "-" if v is None else f"{v:.{casas}f}".replace(".", ",")


def imprimir_tabela(jogos: list[Jogo], cfg: dict) -> None:
    cab = ["#", "Jogo", "Nota", "Atual", "Menor", "Aval.", "Afin.", "Horas", "R$/h"]
    linhas = []
    for i, j in enumerate(jogos, 1):
        linhas.append([
            str(i), j.nome[:38], num(j.nota_final, 0), brl(j.preco_atual),
            brl(j.menor_preco),
            "-" if j.pct_positivas is None else f"{j.pct_positivas:.0f}%",
            "-" if j.nota_afinidade is None else f"{j.nota_afinidade * 100:.0f}%",
            num(j.horas), brl(j.custo_por_hora),
        ])
    larg = [max(len(c), *(len(l[k]) for l in linhas)) if linhas else len(c)
            for k, c in enumerate(cab)]
    alinhar_dir = {0, 2, 3, 4, 5, 6, 7, 8}

    def fmt(l):
        return "  ".join(v.rjust(larg[k]) if k in alinhar_dir else v.ljust(larg[k])
                         for k, v in enumerate(l))

    print()
    print(f"Horas: {cfg['modo_horas']}  |  pesos: desconto {cfg['pesos']['desconto']}, "
          f"qualidade {cfg['pesos']['qualidade']}, custo/hora {cfg['pesos']['custo_hora']}, "
          f"afinidade {cfg['pesos'].get('afinidade', 0)}")
    print(fmt(cab))
    print("  ".join("-" * w for w in larg))
    for l in linhas:
        print(fmt(l))
    print("\n" + texto_recomendado(jogos))


def texto_recomendado(jogos: list[Jogo]) -> str:
    """Frase com o jogo mais recomendado para comprar agora (o 1º com nota)."""
    j = next((x for x in jogos if x.nota_final is not None), None)
    if not j:
        return "Nenhum jogo com nota para recomendar."
    txt = f"★ Mais recomendado agora: {j.nome} (nota {j.nota_final:.0f}, {brl(j.preco_atual)})"
    if j.parecido_com:
        txt += " · parecido com o que você joga: " + ", ".join(j.parecido_com)
    return txt


def salvar_csv(jogos: list[Jogo], caminho: Path) -> None:
    """CSV com ';' e vírgula decimal, que o Excel em português abre direto."""
    colunas = ["posicao", "appid", "nome", "nota_final", "preco_atual", "preco_cheio",
               "desconto_pct", "menor_preco", "menor_fonte", "menor_preco_qualquer_loja",
               "menor_preco_local",
               "pct_positivas", "analises_total", "resumo_analises", "horas",
               "horas_fonte", "custo_por_hora", "nota_desconto", "nota_qualidade",
               "nota_custo_hora", "nota_afinidade", "parecido_com", "avisos", "link"]
    with open(caminho, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(colunas)
        for i, j in enumerate(jogos, 1):
            d = asdict(j)
            d["posicao"] = i
            d["pct_positivas"] = j.pct_positivas
            d["avisos"] = " | ".join(j.avisos)
            d["parecido_com"] = ", ".join(j.parecido_com)
            d["link"] = f"https://store.steampowered.com/app/{j.appid}"
            linha = []
            for c in colunas:
                v = d.get(c)
                if isinstance(v, float):
                    v = f"{v:.2f}".replace(".", ",")
                linha.append("" if v is None else v)
            w.writerow(linha)


# ---------------------------------------------------------------------------
def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):  # acentos no terminal do Windows
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    ap = argparse.ArgumentParser(description="Ranqueia sua lista de desejos da Steam.")
    ap.add_argument("--config", default=str(PASTA / "config.json"))
    ap.add_argument("--sem-cache", action="store_true", help="ignora o cache salvo")
    args = ap.parse_args(argv)

    cfg = carregar_config(Path(args.config))
    if args.sem_cache:
        cfg["usar_cache"] = False

    if not cfg["steam_id"] and sys.stdin and sys.stdin.isatty():
        digitado = normalizar_steam_id(input("Seu Steam ID (17 dígitos, link ou nome do perfil): "))
        if digitado:
            cfg["steam_id"] = digitado
            salvar_steam_id(Path(args.config), digitado)
    if not cfg["steam_id"]:
        raise SystemExit("Falta o steam_id. Preencha no config.json ou na variável "
                         "de ambiente STEAM_ID.")
    nomes = {"itad": "IsThereAnyDeal", "ggdeals": "GG.deals",
             "cheapshark": "CheapShark (estimado a partir do dólar)",
             "local": "só o histórico local"}
    cache = Cache(PASTA / ".cache.json", cfg["usar_cache"],
                  cfg["cache_horas_validade"])
    fonte = Coletor(cfg, cache)
    print(f"Menor preço histórico: {nomes[fonte.fonte_escolhida()]}"
          + (" + histórico local" if cfg["historico_local"]
             and fonte.fonte_escolhida() != "local" else ""))

    try:
        jogos = montar_jogos(cfg, fonte)
    finally:
        if cache:
            cache.salvar()

    imprimir_tabela(jogos, cfg)
    destino = Path(cfg["arquivo_csv"])
    if not destino.is_absolute():
        destino = PASTA / destino
    salvar_csv(jogos, destino)
    print(f"\nCSV salvo em: {destino}")


if __name__ == "__main__":
    main()
