# Assistente Telegram + Claude — Guia de Setup

## O que você vai precisar

- Python 3.11+
- Uma API Key da Anthropic → https://console.anthropic.com
- Token do bot do Telegram
- Credenciais do Google Calendar
- ngrok (para expor o servidor localmente)

---

## Passo 1 — Criar o bot no Telegram

1. Abra o Telegram e procure por **@BotFather**
2. Envie `/newbot`
3. Dê um nome e um username para o bot (ex: `MeuAssistenteBot`)
4. Copie o **token** que o BotFather enviar — vai no `.env`

Para descobrir seu User ID (para o `ALLOWED_USER_ID`):
- Procure por **@userinfobot** no Telegram e envie qualquer mensagem
- Ele responde com seu ID numérico

---

## Passo 2 — Configurar o projeto

```bash
# Clone ou baixe os arquivos para uma pasta
cd telegram-claude-bot

# Crie o ambiente virtual
python -m venv venv
source venv/bin/activate        # Linux/Mac
# venv\Scripts\activate         # Windows

# Instale as dependências
pip install -r requirements.txt

# Configure as variáveis de ambiente
cp .env.example .env
# Abra o .env e preencha todos os valores
```

---

## Passo 3 — Configurar o Google Calendar

### 3a. Criar projeto no Google Cloud

1. Acesse https://console.cloud.google.com
2. Crie um projeto novo (ex: "Assistente Pessoal")
3. No menu lateral: **APIs e Serviços → Biblioteca**
4. Procure por **Google Calendar API** e ative

### 3b. Criar credenciais OAuth

1. **APIs e Serviços → Credenciais → Criar credenciais → ID do cliente OAuth**
2. Tipo de aplicativo: **Aplicativo de computador**
3. Baixe o arquivo JSON e salve como `credentials.json` na pasta do projeto

### 3c. Autenticar (apenas uma vez)

```bash
python setup_calendar.py
```

O navegador vai abrir, você faz login na sua conta Google e autoriza.
Um arquivo `token.pickle` será salvo — guarde-o, não precisa repetir.

---

## Passo 4 — Rodar o servidor

```bash
uvicorn main:app --host 0.0.0.0 --port 8000
```

---

## Passo 5 — Expor o servidor com ngrok

O Telegram precisa de uma URL pública para enviar mensagens ao seu bot.

```bash
# Instale o ngrok em https://ngrok.com/download
ngrok http 8000
```

O ngrok vai mostrar uma URL como `https://abc123.ngrok.io`.

---

## Passo 6 — Registrar o webhook no Telegram

Substitua os valores e cole no navegador ou terminal:

```bash
curl "https://api.telegram.org/bot<SEU_TOKEN>/setWebhook?url=https://<SUA_URL_NGROK>/webhook"
```

Resposta esperada:
```json
{"ok": true, "result": true, "description": "Webhook was set"}
```

---

## Testando

Abra o Telegram, vá no seu bot e envie:

- `Manda um e-mail para fulano@exemplo.com dizendo que a reunião foi confirmada para amanhã`
- `Marca uma reunião com o cliente João amanhã às 14h por 1 hora`
- `Qual é o prazo para declarar o imposto de renda?`

---

## Dicas de uso em produção

Se quiser rodar 24/7 sem depender do ngrok, considere:

- **Railway** → https://railway.app (fácil, plano gratuito disponível)
- **Render** → https://render.com (também gratuito para projetos pequenos)
- **VPS** → Hostinger VPS (já que você usa a Hostinger) + domínio próprio

Nesses casos, você usa a URL da plataforma no lugar do ngrok para configurar o webhook.
