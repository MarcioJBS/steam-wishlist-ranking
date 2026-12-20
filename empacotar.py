"""
Gera dist/SteamWishlistRanking.exe para mandar a outras pessoas.

    py empacotar.py

- Embute no .exe as chaves que estão no seu config.json (Steam, GG.deals, ITAD).
- NÃO leva o seu steam_id, o cache, o histórico de preços nem o CSV: o .exe é montado
  numa pasta temporária só com o código. Cada pessoa informa o próprio Steam ID ao abrir.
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
CHAVES = ("steam_api_key", "ggdeals_api_key", "itad_api_key")


def ler_chaves(config: Path) -> dict[str, str]:
    dados = json.loads(config.read_text(encoding="utf-8"))
    return {c: str(dados[c]).strip() for c in CHAVES if str(dados.get(c, "")).strip()}


def codigo_das_chaves(chaves: dict[str, str]) -> str:
    linhas = [f"{nome.upper()} = {valor!r}" for nome, valor in chaves.items()]
    return "# Criado por empacotar.py só na hora de montar o .exe. Não é versionado.\n" + "\n".join(linhas) + "\n"


def conferir_codigo_limpo(pasta: Path, chaves: dict[str, str]) -> None:
    """Garante que nenhuma chave está escrita nos .py comuns (só no módulo gerado)."""
    for arquivo in CODIGO:
        texto = (pasta / arquivo).read_text(encoding="utf-8")
        for nome, valor in chaves.items():
            if valor in texto:
                raise SystemExit(f"Abortado: {arquivo} contém a {nome} escrita no código.")


def montar_exe(config: Path, destino: Path) -> Path:
    chaves = ler_chaves(config)
    if not chaves:
        raise SystemExit("Nenhuma chave no config.json: o .exe ficaria sem Steam/GG.deals.")
    with tempfile.TemporaryDirectory(prefix="empacotar_") as tmp:
        base = Path(tmp)
        for arquivo in CODIGO:
            shutil.copy2(PASTA / arquivo, base / arquivo)
        conferir_codigo_limpo(base, chaves)
        (base / "_chaves_embutidas.py").write_text(codigo_das_chaves(chaves), encoding="utf-8")

        comando = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                   "--onefile", "--windowed", "--name", NOME_EXE,
                   "--collect-data", "customtkinter", "--collect-all", "howlongtobeatpy",
                   "--distpath", str(base / "dist"), "--workpath", str(base / "work"),
                   "--specpath", str(base), str(base / "gui.py")]
        subprocess.run(comando, cwd=base, check=True)

        exe = base / "dist" / f"{NOME_EXE}.exe"
        destino.mkdir(exist_ok=True)
        pronto = destino / exe.name
        shutil.copy2(exe, pronto)
    print(f"\nPronto: {pronto}  ({pronto.stat().st_size / 1e6:.1f} MB)")
    print(f"Chaves embutidas: {', '.join(chaves)}  (os valores não foram impressos)")
    return pronto


def main() -> None:
    ap = argparse.ArgumentParser(description="Gera o .exe para compartilhar.")
    ap.add_argument("--config", default=str(PASTA / "config.json"))
    ap.add_argument("--saida", default=str(PASTA / "dist"))
    args = ap.parse_args()
    montar_exe(Path(args.config), Path(args.saida))


if __name__ == "__main__":
    main()
