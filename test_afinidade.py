"""Testes da nota de afinidade (perfil de gosto da conta)."""
import math

import pytest

import ranking as rk


def test_tokens_do_jogo_usa_generos_e_categorias_uteis():
    det = {"genres": [{"id": "1"}, {"id": "23"}],
           "categories": [{"id": 2}, {"id": 22}]}  # 22 (conquistas) é ruído

    assert rk.tokens_do_jogo(det) == ["gen:1", "gen:23", "cat:2"]


def test_tokens_do_jogo_sem_dados_devolve_lista_vazia():
    assert rk.tokens_do_jogo({}) == []


def test_construir_perfil_sem_etiquetas_devolve_none():
    assert rk.construir_perfil([("A", 600, [])]) is None


def test_mais_horas_pesa_mais_no_perfil():
    perfil = rk.construir_perfil([("A", 6000, ["gen:1"]), ("B", 120, ["gen:2"])])

    assert perfil["pesos"]["gen:1"] > perfil["pesos"]["gen:2"]


def test_afinidade_e_maior_para_jogo_do_mesmo_genero():
    perfil = rk.construir_perfil([("A", 3000, ["gen:1", "gen:23"])])

    igual = rk.afinidade_bruta(["gen:1", "gen:23"], perfil)
    diferente = rk.afinidade_bruta(["gen:99"], perfil)

    assert igual == pytest.approx(1.0)
    assert diferente == 0.0


def test_afinidade_sem_perfil_ou_sem_etiquetas_e_none():
    perfil = rk.construir_perfil([("A", 3000, ["gen:1"])])

    assert rk.afinidade_bruta([], perfil) is None
    assert rk.afinidade_bruta(["gen:1"], None) is None


def test_parecidos_com_ordena_pelo_mais_parecido():
    perfil = rk.construir_perfil([("Longe", 600, ["gen:9"]),
                                  ("Perto", 600, ["gen:1", "gen:2"]),
                                  ("Meio", 600, ["gen:1", "gen:8"])])

    assert rk.parecidos_com(["gen:1", "gen:2"], perfil) == ["Perto", "Meio"]


def test_pontuar_normaliza_afinidade_pelo_melhor_jogo():
    cfg = rk.carregar_config(rk.PASTA / "inexistente.json")
    melhor = rk.Jogo(appid=1, nome="Melhor", preco_atual=10.0, afinidade_bruta=0.8)
    outro = rk.Jogo(appid=2, nome="Outro", preco_atual=10.0, afinidade_bruta=0.4)
    sem = rk.Jogo(appid=3, nome="Sem", preco_atual=10.0)

    rk.pontuar([melhor, outro, sem], cfg)

    assert melhor.nota_afinidade == pytest.approx(1.0)
    assert outro.nota_afinidade == pytest.approx(0.5)
    assert sem.nota_afinidade is None


def test_afinidade_maior_sobe_a_nota_final():
    cfg = rk.carregar_config(rk.PASTA / "inexistente.json")
    alto = rk.Jogo(appid=1, preco_atual=10.0, preco_cheio=20.0, desconto_pct=50,
                   afinidade_bruta=0.9)
    baixo = rk.Jogo(appid=2, preco_atual=10.0, preco_cheio=20.0, desconto_pct=50,
                    afinidade_bruta=0.1)

    ordem = rk.pontuar([baixo, alto], cfg)

    assert ordem[0] is alto
    assert alto.nota_final > baixo.nota_final


def test_peso_zero_ignora_afinidade_e_nao_avisa():
    cfg = rk.carregar_config(rk.PASTA / "inexistente.json")
    cfg["pesos"]["afinidade"] = 0
    j = rk.Jogo(appid=1, preco_atual=10.0, preco_cheio=20.0, desconto_pct=50)

    rk.pontuar([j], cfg)

    assert not any("afinidade" in a for a in j.avisos)


def test_texto_recomendado_sem_notas():
    assert "Nenhum" in rk.texto_recomendado([rk.Jogo(appid=1)])
