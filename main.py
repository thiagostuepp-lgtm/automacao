"""
Bot do Telegram com Claude — Assistente do Empreendedor
========================================================
Funcionalidades:
  - Enviar e-mail via SMTP Hostinger
  - Criar eventos no Google Calendar
  - Responder perguntas gerais via Claude

Como usar:
  1. Configure o .env (copie de .env.example)
  2. Rode setup_calendar.py uma vez
  3. Configure o webhook do Telegram (veja COMO_RODAR.md)
  4. Execute: uvicorn main:app --host 0.0.0.0 --port 8000
"""

import os
import json
import pickle
import smtplib
import logging
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime, timezone

import httpx
from fastapi import FastAPI, Request
from anthropic import Anthropic
from dotenv import load_dotenv
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request as GoogleRequest
from googleapiclient.discovery import build
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
import pytz

# ── Configuração ────────────────────────────────────────────────────────────

load_dotenv(override=True)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

TELEGRAM_TOKEN   = os.environ["TELEGRAM_TOKEN"]
ANTHROPIC_KEY    = os.environ["ANTHROPIC_API_KEY"]
SMTP_HOST        = os.getenv("SMTP_HOST", "smtp.hostinger.com")
SMTP_PORT        = int(os.getenv("SMTP_PORT", 587))
SMTP_USER        = os.environ["SMTP_USER"]
SMTP_PASSWORD    = os.environ["SMTP_PASSWORD"]
EMAIL_FROM       = os.getenv("EMAIL_FROM", SMTP_USER)
ALLOWED_USER_ID  = int(os.environ["ALLOWED_USER_ID"])
ASANA_TOKEN      = os.environ["ASANA_TOKEN"]
ASANA_WORKSPACE  = "1215839614011119"
ASANA_API        = "https://app.asana.com/api/1.0"

TELEGRAM_API = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}"

app     = FastAPI()
claude  = Anthropic(api_key=ANTHROPIC_KEY)

# Histórico de conversa por usuário (em memória — reinicia ao relançar o bot)
historico: dict[int, list] = {}

# ── Definição das ferramentas para o Claude ─────────────────────────────────

TOOLS = [
    {
        "name": "send_email",
        "description": (
            "Envia um e-mail em nome do usuário. Use quando a mensagem indicar "
            "envio de e-mail, como 'manda um e-mail para X', 'escreve para Y'."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "to":      {"type": "string", "description": "Endereço de e-mail do destinatário"},
                "subject": {"type": "string", "description": "Assunto do e-mail"},
                "body":    {"type": "string", "description": "Corpo do e-mail em texto simples"},
            },
            "required": ["to", "subject", "body"],
        },
    },
    {
        "name": "create_calendar_event",
        "description": (
            "Cria um evento no Google Calendar do usuário. Use quando a mensagem "
            "indicar agendamento, como 'marca reunião', 'agenda compromisso'."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "title":          {"type": "string", "description": "Título do evento"},
                "start_datetime": {
                    "type": "string",
                    "description": "Data e hora de início no formato ISO 8601, ex: 2025-01-20T10:00:00",
                },
                "end_datetime": {
                    "type": "string",
                    "description": "Data e hora de fim no formato ISO 8601, ex: 2025-01-20T11:00:00",
                },
                "description": {"type": "string", "description": "Descrição ou pauta do evento"},
                "location":    {"type": "string", "description": "Local do evento (opcional)"},
                "attendees":   {"type": "array", "items": {"type": "string"}, "description": "Lista de e-mails dos convidados"},
            },
            "required": ["title", "start_datetime", "end_datetime"],
        },
    },
    {
        "name": "list_asana_projects",
        "description": "Lista os projetos do Asana. Use antes de criar tarefas para obter o project_id.",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "list_asana_tasks",
        "description": "Lista as tarefas pendentes de um projeto no Asana.",
        "input_schema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "ID do projeto obtido via list_asana_projects"},
            },
            "required": ["project_id"],
        },
    },
    {
        "name": "create_asana_task",
        "description": "Cria uma tarefa no Asana. Use list_asana_projects para obter o project_id.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name":       {"type": "string", "description": "Nome da tarefa"},
                "project_id": {"type": "string", "description": "ID do projeto"},
                "notes":      {"type": "string", "description": "Descrição da tarefa"},
                "due_on":     {"type": "string", "description": "Prazo no formato YYYY-MM-DD"},
                "assignee":   {"type": "string", "description": "E-mail ou GID do responsável"},
            },
            "required": ["name", "project_id"],
        },
    },
    {
        "name": "update_asana_task",
        "description": "Atualiza uma tarefa no Asana — nome, prazo, descrição ou marca como concluída.",
        "input_schema": {
            "type": "object",
            "properties": {
                "task_id":   {"type": "string", "description": "ID da tarefa"},
                "name":      {"type": "string", "description": "Novo nome"},
                "notes":     {"type": "string", "description": "Nova descrição"},
                "due_on":    {"type": "string", "description": "Novo prazo YYYY-MM-DD"},
                "completed": {"type": "boolean", "description": "true para marcar como concluída"},
            },
            "required": ["task_id"],
        },
    },
    {
        "name": "add_asana_comment",
        "description": "Adiciona um comentário a uma tarefa no Asana.",
        "input_schema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string", "description": "ID da tarefa"},
                "text":    {"type": "string", "description": "Texto do comentário"},
            },
            "required": ["task_id", "text"],
        },
    },
    {
        "name": "list_calendar_events",
        "description": (
            "Lista os próximos eventos do Google Calendar. Use para encontrar eventos "
            "antes de alterar ou cancelar. Retorna título, data/hora e ID de cada evento."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "max_results": {"type": "integer", "description": "Número máximo de eventos a retornar (padrão: 10)"},
            },
            "required": [],
        },
    },
    {
        "name": "update_calendar_event",
        "description": (
            "Altera o horário de um evento existente no Google Calendar. "
            "Use list_calendar_events primeiro para obter o event_id."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "event_id":       {"type": "string", "description": "ID do evento obtido via list_calendar_events"},
                "start_datetime": {"type": "string", "description": "Nova data e hora de início no formato ISO 8601"},
                "end_datetime":   {"type": "string", "description": "Nova data e hora de fim no formato ISO 8601"},
            },
            "required": ["event_id", "start_datetime", "end_datetime"],
        },
    },
    {
        "name": "delete_calendar_event",
        "description": (
            "Cancela/exclui um evento do Google Calendar. "
            "Use list_calendar_events primeiro para obter o event_id."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "event_id": {"type": "string", "description": "ID do evento obtido via list_calendar_events"},
                "title":    {"type": "string", "description": "Título do evento (para confirmar na resposta)"},
            },
            "required": ["event_id"],
        },
    },
]

# ── Implementação das ferramentas ────────────────────────────────────────────

def send_email(to: str, subject: str, body: str) -> str:
    try:
        msg = MIMEMultipart()
        msg["From"]    = EMAIL_FROM
        msg["To"]      = to
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain", "utf-8"))

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.ehlo()
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.sendmail(EMAIL_FROM, to, msg.as_string())

        log.info(f"E-mail enviado para {to}")
        return f"E-mail enviado com sucesso para {to}."
    except Exception as e:
        log.error(f"Erro ao enviar e-mail: {e}")
        return f"Erro ao enviar e-mail: {str(e)}"


def _get_calendar_service():
    """Carrega credenciais do Google Calendar.
    Prioridade: variáveis individuais > GOOGLE_TOKEN base64 > token.pickle local.
    """
    # 1. Variáveis individuais (mais confiável no Railway)
    access_token   = os.getenv("GOOGLE_ACCESS_TOKEN")
    refresh_token  = os.getenv("GOOGLE_REFRESH_TOKEN")
    client_id      = os.getenv("GOOGLE_CLIENT_ID")
    client_secret  = os.getenv("GOOGLE_CLIENT_SECRET")
    token_uri      = os.getenv("GOOGLE_TOKEN_URI", "https://oauth2.googleapis.com/token")

    if all([refresh_token, client_id, client_secret]):
        creds = Credentials(
            token=access_token,
            refresh_token=refresh_token,
            client_id=client_id,
            client_secret=client_secret,
            token_uri=token_uri,
            scopes=["https://www.googleapis.com/auth/calendar"],
        )
    else:
        # 2. GOOGLE_TOKEN base64
        import base64
        google_token_b64 = os.getenv("GOOGLE_TOKEN")
        if google_token_b64:
            token_bytes = base64.b64decode(google_token_b64 + "==")  # padding seguro
            creds = pickle.loads(token_bytes)
        elif os.path.exists("token.pickle"):
            # 3. token.pickle local
            with open("token.pickle", "rb") as f:
                creds = pickle.load(f)
        else:
            raise FileNotFoundError(
                "Google Calendar não configurado. Rode setup_calendar.py ou defina as variáveis GOOGLE_*."
            )

    if creds.expired and creds.refresh_token:
        creds.refresh(GoogleRequest())

    return build("calendar", "v3", credentials=creds)


def create_calendar_event(
    title: str,
    start_datetime: str,
    end_datetime: str,
    description: str = "",
    location: str = "",
    attendees: list = None,
) -> str:
    try:
        service = _get_calendar_service()

        event = {
            "summary":     title,
            "description": description,
            "location":    location,
            "start": {"dateTime": start_datetime, "timeZone": "America/Sao_Paulo"},
            "end":   {"dateTime": end_datetime,   "timeZone": "America/Sao_Paulo"},
            "attendees": [{"email": e} for e in (attendees or [])],
            "conferenceData": {
                "createRequest": {
                    "requestId": f"meet-{start_datetime}",
                    "conferenceSolutionKey": {"type": "hangoutsMeet"},
                }
            },
        }

        resultado = service.events().insert(
            calendarId="primary", body=event, conferenceDataVersion=1,
            sendUpdates="all",
        ).execute()
        link = resultado.get("htmlLink", "")
        meet = resultado.get("conferenceData", {}).get("entryPoints", [{}])[0].get("uri", "")
        log.info(f"Evento criado: {title}")
        resposta = f"Evento '{title}' criado com sucesso!\n📅 Calendário: {link}"
        if meet:
            resposta += f"\n📹 Google Meet: {meet}"
        if attendees:
            resposta += f"\n👥 Convite enviado para: {', '.join(attendees)}"
        return resposta
    except Exception as e:
        log.error(f"Erro ao criar evento: {e}")
        return f"Erro ao criar evento: {str(e)}"


def list_calendar_events(max_results: int = 10) -> str:
    try:
        service = _get_calendar_service()
        now = datetime.now(timezone.utc).isoformat()
        resultado = service.events().list(
            calendarId="primary",
            timeMin=now,
            maxResults=max_results,
            singleEvents=True,
            orderBy="startTime",
        ).execute()

        eventos = resultado.get("items", [])
        if not eventos:
            return "Nenhum evento encontrado nos próximos dias."

        linhas = ["📅 *Próximos eventos:*\n"]
        for e in eventos:
            inicio = e["start"].get("dateTime", e["start"].get("date", ""))
            titulo = e.get("summary", "Sem título")
            eid    = e["id"]
            linhas.append(f"• *{titulo}*\n  🕐 {inicio}\n  ID: `{eid}`")

        return "\n\n".join(linhas)
    except Exception as e:
        log.error(f"Erro ao listar eventos: {e}")
        return f"Erro ao listar eventos: {str(e)}"


def update_calendar_event(event_id: str, start_datetime: str, end_datetime: str) -> str:
    try:
        service = _get_calendar_service()
        event = service.events().get(calendarId="primary", eventId=event_id).execute()

        event["start"] = {"dateTime": start_datetime, "timeZone": "America/Sao_Paulo"}
        event["end"]   = {"dateTime": end_datetime,   "timeZone": "America/Sao_Paulo"}

        resultado = service.events().update(
            calendarId="primary", eventId=event_id, body=event
        ).execute()

        titulo = resultado.get("summary", "Evento")
        link   = resultado.get("htmlLink", "")
        log.info(f"Evento atualizado: {titulo}")
        return f"✅ Evento '{titulo}' reagendado!\n📅 Novo horário: {start_datetime}\n🔗 {link}"
    except Exception as e:
        log.error(f"Erro ao atualizar evento: {e}")
        return f"Erro ao atualizar evento: {str(e)}"


def delete_calendar_event(event_id: str, title: str = "") -> str:
    try:
        service = _get_calendar_service()
        service.events().delete(calendarId="primary", eventId=event_id).execute()
        nome = title or "Evento"
        log.info(f"Evento cancelado: {nome}")
        return f"✅ Evento '{nome}' cancelado com sucesso."
    except Exception as e:
        log.error(f"Erro ao cancelar evento: {e}")
        return f"Erro ao cancelar evento: {str(e)}"


# ── Asana helpers ────────────────────────────────────────────────────────────

def _asana(method: str, path: str, **kwargs):
    headers = {"Authorization": f"Bearer {ASANA_TOKEN}"}
    if method.upper() in ("POST", "PUT", "PATCH"):
        headers["Content-Type"] = "application/json"
    import httpx as _httpx
    r = _httpx.request(method, f"{ASANA_API}{path}", headers=headers, **kwargs)
    r.raise_for_status()
    return r.json()


def list_asana_projects() -> str:
    try:
        data = _asana("GET", f"/projects?workspace={ASANA_WORKSPACE}&limit=20")
        projetos = data.get("data", [])
        if not projetos:
            return "Nenhum projeto encontrado no Asana."
        linhas = ["📋 *Projetos no Asana:*\n"]
        for p in projetos:
            linhas.append(f"• {p['name']} — ID: `{p['gid']}`")
        return "\n".join(linhas)
    except Exception as e:
        return f"Erro ao listar projetos: {str(e)}"


def list_asana_tasks(project_id: str) -> str:
    try:
        data = _asana("GET", f"/tasks?project={project_id}&opt_fields=gid,name,completed,due_on,assignee.name&limit=30")
        tarefas = [t for t in data.get("data", []) if not t.get("completed")]
        if not tarefas:
            return "Nenhuma tarefa pendente neste projeto."
        linhas = ["✅ *Tarefas pendentes:*\n"]
        for t in tarefas:
            prazo = t.get("due_on") or "sem prazo"
            linhas.append(f"• {t['name']} — prazo: {prazo}\n  ID: `{t['gid']}`")
        return "\n\n".join(linhas)
    except Exception as e:
        return f"Erro ao listar tarefas: {str(e)}"


def create_asana_task(name: str, project_id: str, notes: str = "", due_on: str = "", assignee: str = "") -> str:
    try:
        body: dict = {"data": {"name": name, "projects": [project_id], "workspace": ASANA_WORKSPACE}}
        if notes:   body["data"]["notes"] = notes
        if due_on:  body["data"]["due_on"] = due_on
        if assignee: body["data"]["assignee"] = assignee
        data = _asana("POST", "/tasks", json=body)
        gid = data["data"]["gid"]
        return f"✅ Tarefa '{name}' criada no Asana!\nID: `{gid}`"
    except Exception as e:
        return f"Erro ao criar tarefa: {str(e)}"


def update_asana_task(task_id: str, name: str = "", notes: str = "", due_on: str = "", completed: bool = None) -> str:
    try:
        body: dict = {"data": {}}
        if name:      body["data"]["name"] = name
        if notes:     body["data"]["notes"] = notes
        if due_on:    body["data"]["due_on"] = due_on
        if completed is not None: body["data"]["completed"] = completed
        _asana("PUT", f"/tasks/{task_id}", json=body)
        return f"✅ Tarefa `{task_id}` atualizada com sucesso."
    except Exception as e:
        return f"Erro ao atualizar tarefa: {str(e)}"


def add_asana_comment(task_id: str, text: str) -> str:
    try:
        body = {"data": {"text": text}}
        _asana("POST", f"/tasks/{task_id}/stories", json=body)
        return f"💬 Comentário adicionado à tarefa `{task_id}`."
    except Exception as e:
        return f"Erro ao comentar: {str(e)}"


TOOL_EXECUTORS = {
    "send_email":            lambda args: send_email(**args),
    "create_calendar_event": lambda args: create_calendar_event(**args),
    "list_calendar_events":  lambda args: list_calendar_events(**args),
    "update_calendar_event": lambda args: update_calendar_event(**args),
    "delete_calendar_event": lambda args: delete_calendar_event(**args),
    "list_asana_projects":   lambda args: list_asana_projects(),
    "list_asana_tasks":      lambda args: list_asana_tasks(**args),
    "create_asana_task":     lambda args: create_asana_task(**args),
    "update_asana_task":     lambda args: update_asana_task(**args),
    "add_asana_comment":     lambda args: add_asana_comment(**args),
}

# ── Telegram helpers ─────────────────────────────────────────────────────────

async def telegram_send(chat_id: int, text: str):
    async with httpx.AsyncClient() as http:
        await http.post(
            f"{TELEGRAM_API}/sendMessage",
            json={"chat_id": chat_id, "text": text, "parse_mode": "Markdown"},
        )


# ── Processamento da mensagem com Claude ─────────────────────────────────────

SYSTEM_PROMPT = f"""Você é um assistente pessoal eficiente e direto do empreendedor Thiago Stuepp.
Hoje é {datetime.now().strftime('%d/%m/%Y')}.

Você pode:
- Enviar e-mails (use a ferramenta send_email)
- Criar/listar/alterar/cancelar eventos no Google Calendar
- Criar/listar/atualizar tarefas e adicionar comentários no Asana
- Responder perguntas gerais com clareza e brevidade

Ao criar eventos, deduza horário de fim razoável se não informado (padrão: 1 hora).
Ao criar tarefas no Asana, use list_asana_projects primeiro para obter o project_id correto — pergunte ao usuário em qual projeto se não souber.
Responda sempre em português brasileiro. Seja conciso."""


async def processar_mensagem(chat_id: int, texto: str) -> str:
    if chat_id not in historico:
        historico[chat_id] = []

    historico[chat_id].append({"role": "user", "content": texto})

    # Mantém no máximo as últimas 20 mensagens para não estourar o contexto
    if len(historico[chat_id]) > 20:
        historico[chat_id] = historico[chat_id][-20:]

    mensagens = list(historico[chat_id])

    # Loop agentic: Claude pode chamar ferramentas em sequência
    while True:
        resposta = claude.messages.create(
            model="claude-opus-4-5",
            max_tokens=1024,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=mensagens,
        )

        # Se Claude quer usar uma ferramenta
        if resposta.stop_reason == "tool_use":
            # Adiciona a resposta do assistente ao histórico
            mensagens.append({"role": "assistant", "content": resposta.content})

            # Executa cada ferramenta solicitada
            resultados_tools = []
            for bloco in resposta.content:
                if bloco.type == "tool_use":
                    log.info(f"Executando ferramenta: {bloco.name} com args: {bloco.input}")
                    executor = TOOL_EXECUTORS.get(bloco.name)
                    if executor:
                        resultado = executor(bloco.input)
                    else:
                        resultado = f"Ferramenta '{bloco.name}' não encontrada."

                    resultados_tools.append({
                        "type":        "tool_result",
                        "tool_use_id": bloco.id,
                        "content":     resultado,
                    })

            # Adiciona resultados ao histórico e continua o loop
            mensagens.append({"role": "user", "content": resultados_tools})

        else:
            # Resposta final em texto
            texto_resposta = next(
                (b.text for b in resposta.content if hasattr(b, "text")), ""
            )
            historico[chat_id].append({"role": "assistant", "content": texto_resposta})
            return texto_resposta


# ── Webhook endpoint ──────────────────────────────────────────────────────────

@app.post("/webhook")
async def webhook(request: Request):
    try:
        data = await request.json()
        message = data.get("message", {})

        chat_id = message.get("chat", {}).get("id")
        user_id = message.get("from", {}).get("id")
        texto   = message.get("text", "").strip()

        if not chat_id or not texto:
            return {"ok": True}

        # Segurança: apenas você pode usar o bot
        if user_id != ALLOWED_USER_ID:
            await telegram_send(chat_id, "⛔ Acesso não autorizado.")
            return {"ok": True}

        log.info(f"Mensagem recebida de {user_id}: {texto}")

        # Indica que está processando
        await telegram_send(chat_id, "⏳ Processando...")

        resposta = await processar_mensagem(chat_id, texto)
        await telegram_send(chat_id, resposta)

    except Exception as e:
        log.error(f"Erro no webhook: {e}", exc_info=True)

    return {"ok": True}


@app.get("/")
def health():
    return {"status": "online", "bot": "Assistente Thiago"}


# ── Resumo diário automático ──────────────────────────────────────────────────

async def enviar_resumo_diario():
    try:
        log.info("Enviando resumo diário...")
        hoje = datetime.now(pytz.timezone("America/Sao_Paulo"))
        inicio = hoje.replace(hour=0, minute=0, second=0).isoformat()
        fim    = hoje.replace(hour=23, minute=59, second=59).isoformat()

        # Eventos do Calendar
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
                linhas_agenda = []
                for e in eventos:
                    hora = e["start"].get("dateTime", e["start"].get("date", ""))
                    if "T" in hora:
                        hora = datetime.fromisoformat(hora).strftime("%H:%M")
                    linhas_agenda.append(f"• {hora} — {e.get('summary', 'Sem título')}")
                agenda = "\n".join(linhas_agenda)
            else:
                agenda = "Nenhum compromisso hoje"
        except Exception as e:
            agenda = f"(erro ao buscar agenda: {e})"

        # Tarefas do Asana
        try:
            data = _asana("GET", f"/tasks?assignee=me&workspace={ASANA_WORKSPACE}&opt_fields=name,due_on,completed&limit=20")
            tarefas = [t for t in data.get("data", []) if not t.get("completed")]
            if tarefas:
                linhas_tarefas = []
                for t in tarefas:
                    prazo = f" — prazo: {t['due_on']}" if t.get("due_on") else ""
                    linhas_tarefas.append(f"• {t['name']}{prazo}")
                tarefas_txt = "\n".join(linhas_tarefas)
            else:
                tarefas_txt = "Nenhuma tarefa pendente"
        except Exception as e:
            tarefas_txt = f"(erro ao buscar tarefas: {e})"

        mensagem = (
            f"🌅 Bom dia, Thiago!\n\n"
            f"📅 Agenda de hoje:\n{agenda}\n\n"
            f"✅ Tarefas pendentes no Asana:\n{tarefas_txt}\n\n"
            f"Tenha um ótimo dia! 💪"
        )

        async with httpx.AsyncClient() as http:
            await http.post(
                f"{TELEGRAM_API}/sendMessage",
                json={"chat_id": ALLOWED_USER_ID, "text": mensagem},
            )
        log.info("Resumo diário enviado com sucesso.")
    except Exception as e:
        log.error(f"Erro no resumo diário: {e}", exc_info=True)


# ── Inicialização do scheduler ────────────────────────────────────────────────

scheduler = AsyncIOScheduler(timezone=pytz.timezone("America/Sao_Paulo"))

@app.on_event("startup")
async def startup():
    scheduler.add_job(
        enviar_resumo_diario,
        CronTrigger(hour=7, minute=30, timezone=pytz.timezone("America/Sao_Paulo")),
        id="resumo-diario",
        replace_existing=True,
    )
    scheduler.start()
    log.info("Scheduler iniciado — resumo diário às 7h30 (Brasília)")
