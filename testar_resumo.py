"""
Testa o resumo diário localmente e envia no Telegram.
Execute: python3 testar_resumo.py
"""
import asyncio
import os
import pickle
from datetime import datetime, timezone

import httpx
import pytz
from dotenv import load_dotenv
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request as GoogleRequest
from googleapiclient.discovery import build

load_dotenv(override=True)

TELEGRAM_TOKEN  = os.environ["TELEGRAM_TOKEN"]
ALLOWED_USER_ID = int(os.environ["ALLOWED_USER_ID"])
ASANA_TOKEN     = os.environ["ASANA_TOKEN"]
ASANA_WORKSPACE = "1215839614011119"
ASANA_API       = "https://app.asana.com/api/1.0"
TELEGRAM_API    = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}"


def _get_calendar_service():
    access_token  = os.getenv("GOOGLE_ACCESS_TOKEN")
    refresh_token = os.getenv("GOOGLE_REFRESH_TOKEN")
    client_id     = os.getenv("GOOGLE_CLIENT_ID")
    client_secret = os.getenv("GOOGLE_CLIENT_SECRET")
    token_uri     = os.getenv("GOOGLE_TOKEN_URI", "https://oauth2.googleapis.com/token")

    if all([refresh_token, client_id, client_secret]):
        creds = Credentials(
            token=access_token,
            refresh_token=refresh_token,
            client_id=client_id,
            client_secret=client_secret,
            token_uri=token_uri,
            scopes=["https://www.googleapis.com/auth/calendar"],
        )
    elif os.path.exists("token.pickle"):
        with open("token.pickle", "rb") as f:
            creds = pickle.load(f)
    else:
        raise FileNotFoundError("Google Calendar não configurado.")

    if creds.expired and creds.refresh_token:
        creds.refresh(GoogleRequest())

    return build("calendar", "v3", credentials=creds)


def _asana(method, path):
    headers = {"Authorization": f"Bearer {ASANA_TOKEN}"}
    r = httpx.request(method, f"{ASANA_API}{path}", headers=headers)
    r.raise_for_status()
    return r.json()


async def main():
    hoje = datetime.now(pytz.timezone("America/Sao_Paulo"))
    inicio = hoje.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    fim    = hoje.replace(hour=23, minute=59, second=59, microsecond=0).isoformat()

    # Agenda
    try:
        service = _get_calendar_service()
        resultado = service.events().list(
            calendarId="primary",
            timeMin=inicio,
            timeMax=fim,
            singleEvents=True,
            orderBy="startTime",
        ).execute()
        eventos = resultado.get("items", [])
        if eventos:
            linhas = []
            for e in eventos:
                hora = e["start"].get("dateTime", e["start"].get("date", ""))
                if "T" in hora:
                    hora = datetime.fromisoformat(hora).strftime("%H:%M")
                linhas.append(f"• {hora} — {e.get('summary', 'Sem título')}")
            agenda = "\n".join(linhas)
        else:
            agenda = "Nenhum compromisso hoje"
        print(f"✅ Calendar OK: {len(eventos)} evento(s)")
    except Exception as e:
        agenda = f"(erro: {e})"
        print(f"❌ Calendar erro: {e}")

    # Asana
    try:
        data = _asana("GET", f"/tasks?assignee=me&workspace={ASANA_WORKSPACE}&opt_fields=name,due_on,completed&limit=20")
        tarefas = [t for t in data.get("data", []) if not t.get("completed")]
        if tarefas:
            linhas = []
            for t in tarefas:
                prazo = f" — prazo: {t['due_on']}" if t.get("due_on") else ""
                linhas.append(f"• {t['name']}{prazo}")
            tarefas_txt = "\n".join(linhas)
        else:
            tarefas_txt = "Nenhuma tarefa pendente"
        print(f"✅ Asana OK: {len(tarefas)} tarefa(s)")
    except Exception as e:
        tarefas_txt = f"(erro: {e})"
        print(f"❌ Asana erro: {e}")

    mensagem = (
        f"🌅 Bom dia, Thiago! (teste)\n\n"
        f"📅 Agenda de hoje:\n{agenda}\n\n"
        f"✅ Tarefas pendentes no Asana:\n{tarefas_txt}\n\n"
        f"Tenha um ótimo dia! 💪"
    )

    async with httpx.AsyncClient() as http:
        r = await http.post(
            f"{TELEGRAM_API}/sendMessage",
            json={"chat_id": ALLOWED_USER_ID, "text": mensagem},
        )
        if r.status_code == 200:
            print("✅ Mensagem enviada no Telegram!")
        else:
            print(f"❌ Erro ao enviar: {r.text}")


asyncio.run(main())
