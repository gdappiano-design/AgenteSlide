"""Client Python per interrogare l'agente Vertex AI Search / Agentspace via REST API (streamAssist)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import google.auth
from google.auth.exceptions import DefaultCredentialsError
from google.auth.transport.requests import Request
import requests
from dotenv import load_dotenv

CLOUD_PLATFORM_SCOPE = "https://www.googleapis.com/auth/cloud-platform"


def _find_gcloud_binary() -> str | None:
    found = shutil.which("gcloud") or shutil.which("gcloud.cmd")
    if found:
        return found
    local_app_data = os.getenv("LOCALAPPDATA", "")
    candidates = [
        Path(local_app_data) / "Google" / "Cloud SDK" / "google-cloud-sdk" / "bin" / "gcloud.cmd",
        Path(r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.cmd"),
        Path(r"C:\Program Files\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.cmd"),
    ]
    for path in candidates:
        if path.is_file():
            return str(path)
    return None


def _get_access_token(credentials: Any | None) -> str:
    if credentials is not None:
        if not credentials.valid:
            credentials.refresh(Request())
        return str(credentials.token)

    gcloud_bin = _find_gcloud_binary()
    if not gcloud_bin:
        raise RuntimeError(
            "Nessuna credenziale GCP trovata. Esegui 'gcloud auth application-default login' "
            "oppure imposta GOOGLE_APPLICATION_CREDENTIALS."
        )
    token = subprocess.check_output(
        [gcloud_bin, "auth", "print-access-token", "--quiet"],
        text=True,
    ).strip()
    if not token:
        raise RuntimeError("Impossibile ottenere il token da gcloud. Esegui 'gcloud auth login'.")
    return token


@dataclass
class AgentResponse:
    text: str
    session: str | None
    thoughts: list[str]
    raw_chunks: list[dict[str, Any]]


class VertexAgentClient:
    """Wrapper per l'endpoint Discovery Engine `assistants:streamAssist` con routing su `agentId`."""

    def __init__(
        self,
        project_id: str,
        app_id: str,
        agent_id: str,
        location: str = "eu",
        collection_id: str = "default_collection",
        assistant_id: str = "default_assistant",
        timeout: int = 120,
    ) -> None:
        if not project_id or project_id == "your-gcp-project-id":
            raise ValueError("GCP_PROJECT_ID mancante o non configurato.")
        if not app_id or app_id == "your-engine-or-app-id":
            raise ValueError("GCP_APP_ID (Engine ID) mancante o non configurato.")
        if not agent_id:
            raise ValueError("GCP_AGENT_ID mancante.")

        self.project_id = project_id
        self.app_id = app_id
        self.agent_id = agent_id
        self.location = location
        self.collection_id = collection_id
        self.assistant_id = assistant_id
        self.timeout = timeout
        try:
            self._credentials, _ = google.auth.default(scopes=[CLOUD_PLATFORM_SCOPE])
        except DefaultCredentialsError:
            self._credentials = None

    @classmethod
    def from_env(cls) -> "VertexAgentClient":
        load_dotenv()
        return cls(
            project_id=os.getenv("GCP_PROJECT_ID", "").strip(),
            app_id=os.getenv("GCP_APP_ID", "").strip(),
            agent_id=os.getenv("GCP_AGENT_ID", "11947507420349418391").strip(),
            location=os.getenv("GCP_LOCATION", "eu").strip(),
            collection_id=os.getenv("GCP_COLLECTION_ID", "default_collection").strip(),
            assistant_id=os.getenv("GCP_ASSISTANT_ID", "default_assistant").strip(),
        )

    @property
    def _api_host(self) -> str:
        if self.location == "global":
            return "https://discoveryengine.googleapis.com"
        return f"https://{self.location}-discoveryengine.googleapis.com"

    @property
    def stream_assist_url(self) -> str:
        return (
            f"{self._api_host}/v1/projects/{self.project_id}/locations/{self.location}"
            f"/collections/{self.collection_id}/engines/{self.app_id}"
            f"/assistants/{self.assistant_id}:streamAssist"
        )

    def _get_headers(self) -> dict[str, str]:
        token = _get_access_token(self._credentials)
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "X-Goog-User-Project": self.project_id,
        }

    def ask(
        self,
        prompt: str,
        session: str | None = None,
        include_thoughts: bool = False,
    ) -> AgentResponse:
        """Invia un prompt all'agente e restituisce testo aggregato e sessione per turni successivi."""
        if not prompt or not prompt.strip():
            raise ValueError("Il prompt non può essere vuoto.")

        payload: dict[str, Any] = {
            "query": {"text": prompt},
            "agentsSpec": {
                "agentSpecs": [
                    {"agentId": self.agent_id},
                ]
            },
        }
        if session:
            payload["session"] = session

        response = requests.post(
            self.stream_assist_url,
            headers=self._get_headers(),
            json=payload,
            timeout=self.timeout,
        )
        if not response.ok:
            raise RuntimeError(
                f"Errore Discovery Engine API ({response.status_code}): {response.text}"
            )

        data = response.json()
        chunks: list[dict[str, Any]] = data if isinstance(data, list) else [data]

        text_parts: list[str] = []
        thoughts: list[str] = []
        returned_session: str | None = session

        for chunk in chunks:
            session_info = chunk.get("sessionInfo") or {}
            if session_info.get("session"):
                returned_session = session_info["session"]

            answer = chunk.get("answer") or {}
            for reply in answer.get("replies") or []:
                content = (reply.get("groundedContent") or {}).get("content") or {}
                part_text = content.get("text")
                if not part_text:
                    continue
                if content.get("thought"):
                    thoughts.append(part_text)
                    if include_thoughts:
                        text_parts.append(part_text)
                else:
                    text_parts.append(part_text)

        return AgentResponse(
            text="".join(text_parts).strip(),
            session=returned_session,
            thoughts=thoughts,
            raw_chunks=chunks,
        )


def list_engines(project_id: str, location: str = "eu") -> list[dict[str, Any]]:
    """Elenca gli engine (APP_ID) disponibili nel progetto/location per facilitare il setup."""
    try:
        credentials, _ = google.auth.default(scopes=[CLOUD_PLATFORM_SCOPE])
    except DefaultCredentialsError:
        credentials = None
    token = _get_access_token(credentials)
    host = (
        "https://discoveryengine.googleapis.com"
        if location == "global"
        else f"https://{location}-discoveryengine.googleapis.com"
    )
    url = (
        f"{host}/v1/projects/{project_id}/locations/{location}"
        "/collections/default_collection/engines"
    )
    resp = requests.get(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "X-Goog-User-Project": project_id,
        },
        timeout=30,
    )
    if not resp.ok:
        raise RuntimeError(f"Errore elenco engines ({resp.status_code}): {resp.text}")
    return resp.json().get("engines", [])


def _run_cli() -> int:
    try:
        client = VertexAgentClient.from_env()
    except Exception as exc:
        print(f"Errore configurazione: {exc}", file=sys.stderr)
        print("Copia .env.example in .env e compila GCP_PROJECT_ID e GCP_APP_ID.", file=sys.stderr)
        return 1

    if len(sys.argv) > 1:
        prompt = " ".join(sys.argv[1:])
        result = client.ask(prompt)
        print(result.text)
        return 0

    print("Modalità chat interattiva (digita 'exit' per uscire).")
    session: str | None = None
    while True:
        try:
            prompt = input("\nTu> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not prompt or prompt.lower() in {"exit", "quit"}:
            break
        result = client.ask(prompt, session=session)
        session = result.session
        print(f"\nAgente> {result.text}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_run_cli())
