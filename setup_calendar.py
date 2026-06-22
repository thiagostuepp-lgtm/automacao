"""
Rode este script UMA VEZ para autenticar o Google Calendar.
Ele vai abrir o navegador, você faz login na sua conta Google,
e salva as credenciais em 'token.pickle' para uso futuro.

Pré-requisito: baixe o credentials.json do Google Cloud Console
(veja COMO_RODAR.md para o passo a passo).
"""

import pickle
import os
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request

SCOPES = ["https://www.googleapis.com/auth/calendar"]


def autenticar():
    creds = None

    if os.path.exists("token.pickle"):
        with open("token.pickle", "rb") as token:
            creds = pickle.load(token)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists("credentials.json"):
                print("❌ Arquivo credentials.json não encontrado!")
                print("   Siga o passo 3 do COMO_RODAR.md para obtê-lo.")
                return

            flow = InstalledAppFlow.from_client_secrets_file("credentials.json", SCOPES)
            creds = flow.run_local_server(port=0)

        with open("token.pickle", "wb") as token:
            pickle.dump(creds, token)

    print("✅ Google Calendar autenticado com sucesso!")
    print("   Arquivo token.pickle salvo. Pode rodar o main.py agora.")


if __name__ == "__main__":
    autenticar()
