"""
Rode este script para gerar o GOOGLE_TOKEN para o Railway.
Ele salva o token em um ARQUIVO (mais seguro que copiar do terminal).

Execute: python3 gerar_google_token.py
"""
import base64
import os

TOKEN_FILE = "token.pickle"
OUTPUT_FILE = "google_token_railway.txt"

if not os.path.exists(TOKEN_FILE):
    print(f"❌ Arquivo '{TOKEN_FILE}' não encontrado.")
    print("   Rode setup_calendar.py primeiro para gerar o token.")
else:
    with open(TOKEN_FILE, "rb") as f:
        conteudo = f.read()

    b64 = base64.b64encode(conteudo).decode("utf-8")

    with open(OUTPUT_FILE, "w") as f:
        f.write(b64)

    print(f"✅ Token salvo em '{OUTPUT_FILE}' ({len(b64)} caracteres)")
    print(f"   Abra o arquivo, selecione TUDO (Cmd+A) e copie para o Railway.")
