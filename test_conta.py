"""Testes do Steam ID digitado pela pessoa e das chaves embutidas no .exe."""
import json
from types import SimpleNamespace

import pytest

import ranking as rk


@pytest.mark.parametrize("texto, esperado", [
    ("76561190000000001", "76561190000000001"),
    ("  76561190000000001/ ", "76561190000000001"),
    ("https://steamcommunity.com/profiles/76561190000000001/", "76561190000000001"),
    ("https://steamcommunity.com/id/meuperfil/", "meuperfil"),
    ("meuperfil", "meuperfil"),
])
def test_normalizar_steam_id_aceita_formatos_validos(texto, esperado):
    assert rk.normalizar_steam_id(texto) == esperado


@pytest.mark.parametrize("texto", ["", "   ", "12345", "a", "nome com espaço", "x&key=1", None])
def test_normalizar_steam_id_recusa_o_que_nao_e_perfil(texto):
    assert rk.normalizar_steam_id(texto) is None


def test_salvar_steam_id_preserva_o_resto_do_config(tmp_path):
    caminho = tmp_path / "config.json"
    caminho.write_text(json.dumps({"pais": "BR", "pesos": {"desconto": 0.5}}), encoding="utf-8")

    rk.salvar_steam_id(caminho, "76561190000000001")

    dados = json.loads(caminho.read_text(encoding="utf-8"))
    assert dados == {"pais": "BR", "pesos": {"desconto": 0.5}, "steam_id": "76561190000000001"}


def test_salvar_steam_id_cria_o_arquivo_se_nao_existir(tmp_path):
    caminho = tmp_path / "novo.json"

    rk.salvar_steam_id(caminho, "meuperfil")

    assert json.loads(caminho.read_text(encoding="utf-8")) == {"steam_id": "meuperfil"}


def test_chaves_embutidas_preenchem_o_que_o_config_nao_tem(tmp_path, monkeypatch):
    monkeypatch.setattr(rk, "_EMBUTIDAS", SimpleNamespace(STEAM_API_KEY="k1", GGDEALS_API_KEY="k2"))
    for var in ("STEAM_API_KEY", "GGDEALS_API_KEY", "ITAD_API_KEY"):
        monkeypatch.delenv(var, raising=False)

    cfg = rk.carregar_config(tmp_path / "inexistente.json")

    assert (cfg["steam_api_key"], cfg["ggdeals_api_key"], cfg["itad_api_key"]) == ("k1", "k2", "")


def test_chave_do_config_tem_prioridade_sobre_a_embutida(tmp_path, monkeypatch):
    monkeypatch.setattr(rk, "_EMBUTIDAS", SimpleNamespace(STEAM_API_KEY="embutida"))
    monkeypatch.delenv("STEAM_API_KEY", raising=False)
    caminho = tmp_path / "config.json"
    caminho.write_text(json.dumps({"steam_api_key": "do_config"}), encoding="utf-8")

    assert rk.carregar_config(caminho)["steam_api_key"] == "do_config"


def test_sem_modulo_de_chaves_nada_quebra(tmp_path, monkeypatch):
    monkeypatch.setattr(rk, "_EMBUTIDAS", None)
    for var in ("STEAM_API_KEY", "GGDEALS_API_KEY", "ITAD_API_KEY"):
        monkeypatch.delenv(var, raising=False)

    assert rk.carregar_config(tmp_path / "x.json")["steam_api_key"] == ""


# ---- avaliações: Steam bloqueada -> SteamSpy -------------------------------
def _coletor(tmp_path):
    cfg = rk.carregar_config(tmp_path / "x.json")
    cfg["historico_local"] = False
    cfg["pausa_entre_requisicoes"] = 0
    coletor = rk.Coletor(cfg, rk.Cache(tmp_path / "c.json", False, 1))
    coletor._dados_da_loja = lambda appid: None  # sem rede: a página da loja não responde
    return coletor


def test_analises_usa_steamspy_quando_a_steam_devolve_html(tmp_path, monkeypatch):
    coletor = _coletor(tmp_path)
    chamadas = []

    def falso(url, params=None, loja=False):
        chamadas.append(url)
        if "appreviews" in url:
            raise ValueError("html no lugar de json")
        return {"positive": 90, "negative": 10}

    monkeypatch.setattr(coletor, "_get", falso)

    res = coletor.analises(1)
    coletor.analises(2)

    assert (res["total_positive"], res["total_reviews"]) == (90, 100)
    assert sum("appreviews" in u for u in chamadas) == 1  # só tenta a Steam uma vez


def test_analises_sem_dados_no_steamspy_devolve_vazio(tmp_path, monkeypatch):
    coletor = _coletor(tmp_path)

    def falso(url, params=None, loja=False):
        if "appreviews" in url:
            raise ValueError("html")
        return {"positive": 0, "negative": 0}

    monkeypatch.setattr(coletor, "_get", falso)

    assert coletor.analises(1) == {}


def test_analises_steamspy_fora_do_ar_nao_derruba(tmp_path, monkeypatch):
    coletor = _coletor(tmp_path)

    def falso(url, params=None, loja=False):
        if "appreviews" in url:
            raise ValueError("html")
        raise OSError("sem rede")

    monkeypatch.setattr(coletor, "_get", falso)

    assert coletor.analises(1) == {}


def test_esquecer_steam_id_remove_so_o_id(tmp_path):
    caminho = tmp_path / "config.json"
    caminho.write_text(json.dumps({"steam_id": "76561190000000001", "pais": "BR"}), encoding="utf-8")

    rk.esquecer_steam_id(caminho)

    assert json.loads(caminho.read_text(encoding="utf-8")) == {"pais": "BR"}


def test_esquecer_steam_id_sem_arquivo_ou_sem_id_nao_quebra(tmp_path):
    rk.esquecer_steam_id(tmp_path / "nao_existe.json")
    caminho = tmp_path / "config.json"
    caminho.write_text(json.dumps({"pais": "BR"}), encoding="utf-8")

    rk.esquecer_steam_id(caminho)

    assert json.loads(caminho.read_text(encoding="utf-8")) == {"pais": "BR"}


def test_analises_prefere_steamspy_a_pagina_da_loja_que_so_conta_um_idioma(tmp_path, monkeypatch):
    coletor = _coletor(tmp_path)
    coletor._analises_bloqueadas = True
    coletor._dados_da_loja = lambda appid: {"avaliacoes": (28488, 29369)}  # só inglês
    monkeypatch.setattr(coletor, "_get", lambda *a, **k: {"positive": 37000, "negative": 1077})

    res = coletor.analises(5)

    assert res["total_reviews"] == 38077


def test_analises_usa_a_pagina_da_loja_quando_o_steamspy_nao_tem_o_jogo(tmp_path, monkeypatch):
    coletor = _coletor(tmp_path)
    coletor._analises_bloqueadas = True
    coletor._dados_da_loja = lambda appid: {"avaliacoes": (1568, 1980)}
    monkeypatch.setattr(coletor, "_get", lambda *a, **k: {"positive": 0, "negative": 0})

    res = coletor.analises(6)

    assert (res["total_positive"], res["total_reviews"]) == (1568, 1980)


@pytest.mark.parametrize("positivas, total, esperado", [
    (38077 * 97 // 100, 38077, "Extremamente positivas"),
    (96, 100, "Muito positivas"),       # 95%+, mas menos de 500 análises
    (860, 1000, "Muito positivas"),
    (8, 9, "Poucas análises"),
    (9, 10, "Positivas"),               # 80%+ com poucas análises
    (79 * 20, 1980, "Majoritariamente positivas"),
    (500, 1000, "Mistas"),
    (300, 1000, "Majoritariamente negativas"),
    (100, 1000, "Extremamente negativas"),
    (10, 100, "Muito negativas"),
    (2, 20, "Negativas"),
    (0, 0, "Sem análises"),
])
def test_rotulo_das_analises_segue_as_faixas_da_steam(positivas, total, esperado):
    assert rk.rotulo_analises(positivas, total) == esperado


def test_horas_do_modo_devolve_so_o_modo_pedido():
    horas = {"historia": 10.0, "completar": 40.0}

    assert rk.horas_do_modo(horas, "historia") == 10.0
    assert rk.horas_do_modo(horas, "completar") == 40.0


def test_horas_do_modo_nao_troca_por_outro_modo_quando_falta():
    horas = {"completar": 81.8}

    assert rk.horas_do_modo(horas, "historia") is None
    assert rk.horas_do_modo(horas, "historia_extras") is None
    assert rk.horas_do_modo({}, "historia") is None


def test_jogo_sem_horas_do_modo_fica_sem_custo_por_hora_e_com_aviso():
    cfg = rk.carregar_config(rk.PASTA / "inexistente.json")
    jogo = rk.Jogo(appid=1, nome="Só Platinar", tipo="game", preco_atual=20.0,
                   preco_cheio=40.0, horas_por_modo={"completar": 81.8})

    rk.pontuar([jogo], cfg)

    assert jogo.horas is None and jogo.custo_por_hora is None and jogo.nota_custo_hora is None
    assert "sem horas de História no HowLongToBeat" in jogo.avisos
