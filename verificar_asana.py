"""
Verifica o workspace correto do Asana.
Execute: python3 verificar_asana.py
"""
import httpx
import os
from dotenv import load_dotenv

load_dotenv(override=True)
TOKEN = os.environ["ASANA_TOKEN"]

headers = {"Authorization": f"Bearer {TOKEN}"}

print("🔍 Buscando workspaces do Asana...\n")
r = httpx.get("https://app.asana.com/api/1.0/workspaces", headers=headers)
data = r.json()

for ws in data.get("data", []):
    print(f"• {ws['name']} — GID: {ws['gid']}")

print("\nCopie o GID correto e me informe se for diferente de 1215839614011119")
