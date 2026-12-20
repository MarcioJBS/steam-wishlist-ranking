"""Cores e fontes da janela (synthwave: azul-marinho escuro, ciano e magenta neon)."""
import sys

FUNDO = "#0a0e24"
PAINEL = "#111735"
PAINEL_2 = "#161e45"
BORDA = "#232c5e"
TEXTO = "#d9e2ff"
TEXTO_FRACO = "#7f8bbd"
CIANO = "#22d3ee"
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
