"""
Extrai as credenciais individuais do token.pickle para usar no Railway.
Execute: python3 extrair_credenciais_google.py
"""
import pickle
import os

TOKEN_FILE = "token.pickle"

if not os.path.exists(TOKEN_FILE):
    print(f"❌ '{TOKEN_FILE}' não encontrado. Rode setup_calendar.py primeiro.")
else:
    with open(TOKEN_FILE, "rb") as f:
        creds = pickle.load(f)

    print("Cole estas variáveis no Railway (uma por uma):\n")
    print(f"GOOGLE_ACCESS_TOKEN={creds.token}")
    print(f"GOOGLE_REFRESH_TOKEN={creds.refresh_token}")
    print(f"GOOGLE_CLIENT_ID={creds.client_id}")
    print(f"GOOGLE_CLIENT_SECRET={creds.client_secret}")
    print(f"GOOGLE_TOKEN_URI={creds.token_uri}")
