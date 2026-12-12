"""Личные документы и фото аккаунта: загрузка, список, скачивание, удаление."""
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from auth import current_user_id
from file_storage.file_manager import FileManagerError, FileManager

VAULT_PURPOSE = "library"          # личное хранилище, не попадает в базу знаний агентов
MAX_FILES_PER_UPLOAD = 8


def _http(exc: FileManagerError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


def create_vault_router(file_manager, ai_service=None):
    router = APIRouter(prefix="/api/vault", tags=["vault"])

    @router.get("/files")
    async def list_vault(
        query: str = "",
        category: Optional[str] = None,
        user_id: str = Depends(current_user_id),
    ):
        try:
            records = file_manager.list_files(
                user_id, query=query, category=category or None, purpose=VAULT_PURPOSE,
            )
        except FileManagerError as exc:
            raise _http(exc) from exc
        return {"files": [FileManager.public_file(r) for r in records]}

    @router.post("/files", status_code=201)
    async def upload_vault(
        files: List[UploadFile] = File(...),
        category: str = Form("Документы"),
        user_id: str = Depends(current_user_id),
    ):
        if not files:
            raise HTTPException(status_code=400, detail="Выберите хотя бы один файл.")
        if len(files) > MAX_FILES_PER_UPLOAD:
            raise HTTPException(status_code=400, detail=f"За раз не больше {MAX_FILES_PER_UPLOAD} файлов.")
        saved, errors = [], []
        for upload in files:
            try:
                record = file_manager.save_upload(
                    user_id=user_id,
                    filename=upload.filename or "",
                    file_obj=upload.file,
                    purpose=VAULT_PURPOSE,
                    category=category.strip() or "Документы",
                    allow_mem0=False,
                )
                saved.append(FileManager.public_file(record))
            except FileManagerError as exc:
                errors.append({"filename": upload.filename or "", "error": str(exc)})
            finally:
                await upload.close()
        if not saved:
            raise HTTPException(status_code=400, detail=errors[0]["error"] if errors else "Файлы не загружены.")
        return {"files": saved, "errors": errors}

    @router.get("/files/{file_id}/download")
    async def download_vault(file_id: str, user_id: str = Depends(current_user_id)):
        try:
            record = file_manager.get_file(user_id, file_id)
        except FileManagerError as exc:
            raise HTTPException(status_code=404, detail="Файл не найден.") from exc
        if record.get("purpose") != VAULT_PURPOSE:
            raise HTTPException(status_code=404, detail="Файл не найден.")
        return FileResponse(record["path"], media_type=record["mime_type"], filename=record["display_name"])

    @router.post("/files/{file_id}/knowledge")
    async def add_to_knowledge(
        file_id: str,
        agent_id: Optional[str] = None,
        user_id: str = Depends(current_user_id),
    ):
        try:
            record = file_manager.get_file(user_id, file_id)
        except FileManagerError as exc:
            raise HTTPException(status_code=404, detail="Файл не найден.") from exc
        if record.get("purpose") != VAULT_PURPOSE:
            raise HTTPException(status_code=404, detail="Файл не найден.")
        try:
            updated = await run_in_threadpool(
                file_manager.add_to_knowledge, user_id, file_id, agent_id or None, ai_service,
            )
        except FileManagerError as exc:
            raise _http(exc) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return {"file": FileManager.public_file(updated)}

    @router.delete("/files/{file_id}", status_code=204)
    async def delete_vault(file_id: str, user_id: str = Depends(current_user_id)):
        try:
            file_manager.delete_file(user_id, file_id)
        except FileManagerError as exc:
            raise HTTPException(status_code=404, detail="Файл не найден.") from exc

    return router
