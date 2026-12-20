"""
Gera dist/SteamWishlistRanking.exe para mandar a outras pessoas.

    py empacotar.py

- O .exe NÃO leva chave nenhuma, nem o seu steam_id, cache, histórico de preços ou CSV:
  ele é montado numa pasta temporária só com o código. Ao abrir, cada pessoa informa o
  próprio Steam ID e as próprias chaves (Steam e GG.deals).
- Antes de terminar, confere que nenhuma chave do seu config.json foi parar no .exe.
- Precisa do PyInstaller:  py -m pip install pyinstaller
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PASTA = Path(__file__).resolve().parent
CODIGO = ("gui.py", "ranking.py", "tema.py", "filtros.py")
NOME_EXE = "SteamWishlistRanking"
CAMPOS_SECRETOS = ("steam_api_key", "ggdeals_api_key", "itad_api_key")


def segredos_do_config(config: Path) -> list[str]:
    """Valores secretos do seu config.json, só para conferir que não vazaram para o .exe."""
    if not config.exists():
        return []
    dados = json.loads(config.read_text(encoding="utf-8"))
    return [str(dados[c]).strip() for c in CAMPOS_SECRETOS if str(dados.get(c, "")).strip()]


def conferir_sem_segredos(arquivo: Path, segredos: list[str]) -> None:
    """Aborta se algum segredo aparece escrito no arquivo (código ou .exe)."""
    conteudo = arquivo.read_bytes()
    for valor in segredos:
        if valor.encode("utf-8") in conteudo:
            raise SystemExit(f"Abortado: {arquivo.name} contém uma chave do seu config.json.")


def montar_exe(config: Path, destino: Path) -> Path:
    segredos = segredos_do_config(config)
    with tempfile.TemporaryDirectory(prefix="empacotar_") as tmp:
        base = Path(tmp)
        for arquivo in CODIGO:
            shutil.copy2(PASTA / arquivo, base / arquivo)
            conferir_sem_segredos(base / arquivo, segredos)

        comando = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                   "--onefile", "--windowed", "--name", NOME_EXE,
                   "--collect-data", "customtkinter", "--collect-all", "howlongtobeatpy",
                   "--distpath", str(base / "dist"), "--workpath", str(base / "work"),
                   "--specpath", str(base), str(base / "gui.py")]
        subprocess.run(comando, cwd=base, check=True)

        exe = base / "dist" / f"{NOME_EXE}.exe"
        conferir_sem_segredos(exe, segredos)
        destino.mkdir(exist_ok=True)
        pronto = destino / exe.name
        shutil.copy2(exe, pronto)
    print(f"\nPronto: {pronto}  ({pronto.stat().st_size / 1e6:.1f} MB)")
    print(f"Conferido: nenhuma das {len(segredos)} chave(s) do seu config.json está no .exe.")
    return pronto


def main() -> None:
    ap = argparse.ArgumentParser(description="Gera o .exe para compartilhar.")
    ap.add_argument("--config", default=str(PASTA / "config.json"))
    ap.add_argument("--saida", default=str(PASTA / "dist"))
    args = ap.parse_args()
    montar_exe(Path(args.config), Path(args.saida))


if __name__ == "__main__":
    main()
