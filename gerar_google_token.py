"""
Rode este script para gerar o valor correto de GOOGLE_TOKEN para o Railway.
Execute: python gerar_google_token.py
"""
import base64
import os

TOKEN_FILE = "token.pickle"

if not os.path.exists(TOKEN_FILE):
    print(f"❌ Arquivo '{TOKEN_FILE}' não encontrado.")
    print("   Rode setup_calendar.py primeiro para gerar o token.")
else:
    with open(TOKEN_FILE, "rb") as f:
        conteudo = f.read()

    b64 = base64.b64encode(conteudo).decode("utf-8")

    print("✅ Copie o valor abaixo e cole na variável GOOGLE_TOKEN do Railway:\n")
    print(b64)
    print(f"\nTamanho: {len(b64)} caracteres")
