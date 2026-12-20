"""Testes da nota de afinidade (perfil de gosto da conta)."""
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


# ---- raridade das etiquetas (IDF) e tags da comunidade ---------------------
def test_idf_etiqueta_comum_vale_menos_que_a_rara():
    listas = [["gen:1", "tag:Roguelike"], ["gen:1"], ["gen:1"], ["gen:1", "tag:Co-op"]]

    idf = rk.calcular_idf(listas)

    assert idf["gen:1"] < idf["tag:Roguelike"]


def test_afinidade_pesa_a_tag_rara_mais_que_o_genero_comum():
    itens = [("Isaac", 6000, ["gen:1", "tag:Roguelike"]),
             ("Outro", 600, ["gen:1", "tag:Co-op"])]
    candidatos = [["gen:1", "tag:Roguelike"], ["gen:1", "tag:Open World"]]
    idf = rk.calcular_idf([t for _, _, t in itens] + candidatos)
    perfil = rk.construir_perfil(itens, idf)

    parecido = rk.afinidade_bruta(candidatos[0], perfil)
    so_genero_comum = rk.afinidade_bruta(candidatos[1], perfil)

    assert parecido > so_genero_comum


def test_parecidos_com_nao_cita_jogo_sem_relacao():
    itens = [("Isaac", 6000, ["gen:1", "tag:Roguelike", "tag:Pixel Graphics"])]
    candidato = ["gen:1", "tag:Open World", "tag:RPG", "tag:Story Rich"]
    idf = rk.calcular_idf([itens[0][2], candidato])
    perfil = rk.construir_perfil(itens, idf)

    assert rk.parecidos_com(candidato, perfil) == []


def test_tags_devolve_as_mais_votadas_em_ordem(tmp_path, monkeypatch):
    cfg = rk.carregar_config(tmp_path / "x.json")
    cfg["historico_local"] = False
    cfg["pausa_entre_requisicoes"] = 0
    coletor = rk.Coletor(cfg, rk.Cache(tmp_path / "c.json", False, 1))
    votos = {f"T{i}": i for i in range(1, 13)}  # T12 é a mais votada
    monkeypatch.setattr(coletor, "_dados_da_loja", lambda appid: None)
    monkeypatch.setattr(coletor, "_get", lambda *a, **k: {"positive": 1, "negative": 1, "tags": votos})

    tags = coletor.tags(1)

    assert len(tags) == rk.TAGS_POR_JOGO
    assert tags[0] == "tag:T12"


def test_tags_sem_resposta_do_steamspy_devolve_lista_vazia(tmp_path, monkeypatch):
    cfg = rk.carregar_config(tmp_path / "x.json")
    cfg["historico_local"] = False
    cfg["pausa_entre_requisicoes"] = 0
    coletor = rk.Coletor(cfg, rk.Cache(tmp_path / "c.json", False, 1))

    def cai(*a, **k):
        raise OSError("sem rede")

    monkeypatch.setattr(coletor, "_dados_da_loja", lambda appid: None)
    monkeypatch.setattr(coletor, "_get", cai)

    assert coletor.tags(1) == []


def test_tags_preferem_a_pagina_da_loja_e_nao_chamam_o_steamspy(tmp_path, monkeypatch):
    cfg = rk.carregar_config(tmp_path / "x.json")
    cfg["historico_local"] = False
    coletor = rk.Coletor(cfg, rk.Cache(tmp_path / "c.json", False, 1))
    monkeypatch.setattr(coletor, "_dados_da_loja", lambda appid: {"tags": ["Open World", "RPG"], "avaliacoes": None})

    def nao_deve_chamar(*a, **k):
        raise AssertionError("SteamSpy chamado sem necessidade")

    monkeypatch.setattr(coletor, "_get", nao_deve_chamar)

    assert coletor.tags(1) == ["tag:Open World", "tag:RPG"]


def test_tags_da_loja_vazia_cai_no_steamspy(tmp_path, monkeypatch):
    cfg = rk.carregar_config(tmp_path / "x.json")
    cfg["historico_local"] = False
    cfg["pausa_entre_requisicoes"] = 0
    coletor = rk.Coletor(cfg, rk.Cache(tmp_path / "c.json", False, 1))
    monkeypatch.setattr(coletor, "_dados_da_loja", lambda appid: {"tags": [], "avaliacoes": None})
    monkeypatch.setattr(coletor, "_get", lambda *a, **k: {"tags": {"Co-op": 9, "Indie": 3}})

    assert coletor.tags(1) == ["tag:Co-op", "tag:Indie"]


def test_extrair_tags_da_pagina_le_os_nomes_na_ordem():
    html = 'x InitAppTagModal( 3321460, [{"tagid":1,"name":"Open World","count":5},{"tagid":2,"name":"RPG","count":3}], [] ); y'

    assert rk.extrair_tags_da_pagina(html) == ["Open World", "RPG"]


def test_extrair_tags_da_pagina_sem_bloco_ou_json_quebrado():
    assert rk.extrair_tags_da_pagina("<html>sem tags</html>") == []
    assert rk.extrair_tags_da_pagina("InitAppTagModal( 1, [{quebrado], [] )") == []


# ---- avaliações lidas da página, etiquetas sem contar em dobro ---------------
def test_extrair_avaliacoes_da_pagina_le_porcentagem_e_total():
    html = "<div>79% of the 1,980 user reviews for this game are positive.</div>"

    assert rk.extrair_avaliacoes_da_pagina(html) == (1564, 1980)


def test_extrair_avaliacoes_da_pagina_sem_nota_devolve_none():
    assert rk.extrair_avaliacoes_da_pagina("<html>Need more user reviews</html>") is None


def test_avaliacoes_vem_da_pagina_quando_steam_bloqueia_e_steamspy_nao_tem(tmp_path, monkeypatch):
    cfg = rk.carregar_config(tmp_path / "x.json")
    cfg["historico_local"] = False
    cfg["pausa_entre_requisicoes"] = 0
    coletor = rk.Coletor(cfg, rk.Cache(tmp_path / "c.json", False, 1))
    monkeypatch.setattr(coletor, "_dados_da_loja", lambda appid: {"tags": [], "avaliacoes": (79, 100)})

    def get(url, params=None, loja=False):
        if "appreviews" in url:
            raise ValueError("html")
        return {"positive": 0, "negative": 0, "tags": {}}

    monkeypatch.setattr(coletor, "_get", get)

    res = coletor.analises(1)

    assert (res["total_positive"], res["total_reviews"]) == (79, 100)


def test_etiquetas_juntam_genero_categoria_e_tag_sem_repetir():
    tokens_loja = ["gen:1", "gen:3", "cat:2", "cat:38", "gen:999"]
    tags = ["tag:Action", "tag:Hunting"]

    assert rk.etiquetas_do_jogo(tokens_loja, tags) == [
        "tag:Action", "tag:RPG", "tag:Singleplayer", "tag:Online Co-Op", "tag:Hunting"]


def test_tag_de_modo_pesa_menos_que_tag_de_conteudo():
    idf = rk.calcular_idf([["tag:Multiplayer", "tag:Souls-like"], ["tag:Multiplayer", "tag:Souls-like"]])

    assert idf["tag:Multiplayer"] < idf["tag:Souls-like"]


def test_jogo_so_com_modo_em_comum_parece_menos_que_o_de_mesmo_conteudo():
    itens = [("Coop", 6000, ["tag:Co-op", "tag:Multiplayer", "tag:Physics"]),
             ("Rpg", 6000, ["tag:Action RPG", "tag:Souls-like", "tag:Singleplayer"])]
    mh = ["tag:Co-op", "tag:Multiplayer", "tag:Hunting"]            # só tem o modo em comum
    sosia = ["tag:Action RPG", "tag:Souls-like", "tag:Singleplayer"]  # mesmo conteúdo
    idf = rk.calcular_idf([t for _, _, t in itens] + [mh, sosia])
    perfil = rk.construir_perfil(itens, idf)

    assert rk.afinidade_bruta(sosia, perfil) > rk.afinidade_bruta(mh, perfil)


# ---- botões Jogo / DLC ------------------------------------------------------
def _lista_mista():
    return [rk.Jogo(appid=1, nome="Base", tipo="game", preco_atual=10.0),
            rk.Jogo(appid=2, nome="Expansão", tipo="dlc", preco_atual=10.0),
            rk.Jogo(appid=3, nome="Sem tipo", tipo="", preco_atual=10.0)]


def _nomes(jogos):
    return sorted(j.nome for j in jogos)


def test_por_padrao_mostra_jogos_e_dlcs():
    cfg = rk.carregar_config(rk.PASTA / "inexistente.json")

    assert _nomes(rk.pontuar(_lista_mista(), cfg)) == ["Base", "Expansão", "Sem tipo"]


def test_desligar_dlc_esconde_so_as_dlcs():
    cfg = rk.carregar_config(rk.PASTA / "inexistente.json")
    cfg["mostrar_dlcs"] = False

    assert _nomes(rk.pontuar(_lista_mista(), cfg)) == ["Base", "Sem tipo"]


def test_desligar_jogo_deixa_so_as_dlcs():
    cfg = rk.carregar_config(rk.PASTA / "inexistente.json")
    cfg["mostrar_jogos"] = False

    assert _nomes(rk.pontuar(_lista_mista(), cfg)) == ["Expansão"]


def test_desligar_os_dois_deixa_a_lista_vazia():
    cfg = rk.carregar_config(rk.PASTA / "inexistente.json")
    cfg["mostrar_jogos"] = cfg["mostrar_dlcs"] = False

    assert rk.pontuar(_lista_mista(), cfg) == []


# ---- gêneros e idiomas ------------------------------------------------------
@pytest.mark.parametrize("texto, esperado", [
    ("Inglês", ["en"]),
    ("Inglês<strong>*</strong>, Francês, Português (Brasil), Russo<br><strong>*</strong>idiomas com "
     "suporte total de áudio", ["en", "pt-br"]),
    ("English, Portuguese - Brazil, Portuguese - Portugal", ["en", "pt-br"]),
    ("Português (Portugal), Espanhol", []),   # português de Portugal não conta como PT-BR
    ("Japonês<strong>*</strong>, Coreano", []),
    ("", []),
])
def test_idiomas_do_jogo_le_ingles_e_portugues_do_brasil(texto, esperado):
    assert rk.idiomas_do_jogo(texto) == esperado


def _jogos_para_filtrar():
    return [rk.Jogo(appid=1, nome="Acao BR", tipo="game", preco_atual=10.0,
                    generos=["Ação"], idiomas=["en", "pt-br"]),
            rk.Jogo(appid=2, nome="RPG EN", tipo="game", preco_atual=10.0,
                    generos=["RPG", "Indie"], idiomas=["en"]),
            rk.Jogo(appid=3, nome="Sem dados", tipo="game", preco_atual=10.0)]


def _filtrar(**filtros):
    cfg = rk.carregar_config(rk.PASTA / "inexistente.json")
    cfg.update(filtros)
    return sorted(j.nome for j in rk.pontuar(_jogos_para_filtrar(), cfg))


def test_sem_filtro_de_genero_nem_idioma_mostra_todos():
    assert _filtrar() == ["Acao BR", "RPG EN", "Sem dados"]


def test_filtro_de_genero_mostra_quem_tem_qualquer_um_dos_marcados():
    assert _filtrar(generos_filtro=["Ação"]) == ["Acao BR"]
    assert _filtrar(generos_filtro=["Ação", "Indie"]) == ["Acao BR", "RPG EN"]


def test_filtro_de_idioma_pt_br_esconde_quem_nao_tem_ou_nao_se_sabe():
    assert _filtrar(idiomas_filtro=["pt-br"]) == ["Acao BR"]
    assert _filtrar(idiomas_filtro=["en"]) == ["Acao BR", "RPG EN"]


def test_generos_e_idiomas_juntos_precisam_passar_nos_dois():
    assert _filtrar(generos_filtro=["RPG"], idiomas_filtro=["pt-br"]) == []
    assert _filtrar(generos_filtro=["RPG"], idiomas_filtro=["en"]) == ["RPG EN"]
