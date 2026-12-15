import hashlib
from pathlib import Path
from typing import Tuple

from app.core.config import settings

ALLOWED_MIME_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/webp",
}


class PrivateStorage:
    """
    Private document storage abstraction.
    - Local dev: stores files inside a private directory keyed by clinic_id/patient_id/filename.
    - Production: swap backend to AWS S3 / GCP Cloud Storage with SSE-KMS and presigned URLs.
    """

    def save_bytes(
        self,
        *,
        clinic_id: str,
        patient_id: str,
        doc_id: str,
        extension: str,
        content: bytes,
        mime_type: str,
    ) -> Tuple[str, str, int]:
        if mime_type not in ALLOWED_MIME_TYPES:
            raise ValueError(f"Tipo de arquivo não permitido: {mime_type}")
        if len(content) > settings.max_upload_bytes:
            raise ValueError("Arquivo excede o limite de 15 MB.")
        if len(content) == 0:
            raise ValueError("Arquivo vazio.")

        sha256 = hashlib.sha256(content).hexdigest()
        safe_ext = extension.lower().lstrip(".") or "bin"
        key = f"{clinic_id}/{patient_id}/{doc_id}.{safe_ext}"

        target = settings.storage_path / key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)

        return key, sha256, len(content)

    def read_bytes(self, key: str) -> bytes:
        target = (settings.storage_path / key).resolve()
        root = settings.storage_path.resolve()
        if root not in target.parents:
            raise PermissionError("Caminho de arquivo inválido.")
        if not target.exists():
            raise FileNotFoundError("Documento não encontrado no storage privado.")
        return target.read_bytes()

    def exists(self, key: str) -> bool:
        target = settings.storage_path / key
        return target.exists()


storage = PrivateStorage()
