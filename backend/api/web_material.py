import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database import get_db
from core.config import UPLOADS_DIR
from core.security import get_current_user
from models.db_models import User, Course, ChapterFile
from services.material_service import MaterialService
from services.chapter_service import ChapterService
from services.user_service import UserService

router = APIRouter(prefix="/api/materials", tags=["Materials"])


class CourseVideoRequest(BaseModel):
    url: str
    title: str = ""


class GenerateBranchRequest(BaseModel):
    artifact_type: str
    user_focus: str = ""


class LayoutUpdateRequest(BaseModel):
    positions: dict


class GradeRequest(BaseModel):
    item_id: str
    user_answer: str


class BatchGradeRequest(BaseModel):
    answers: dict


class ArtifactRenameRequest(BaseModel):
    label: str


class FileRenameRequest(BaseModel):
    filename: str


def _get_course(db: Session, user: User, course_id: int) -> Course:
    course = db.query(Course).filter(Course.id == course_id, Course.user_id == user.id).first()
    if not course:
        raise HTTPException(status_code=404, detail="Course not found")
    return course


@router.get("/courses/{course_id}/chapters")
def list_chapters(course_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    course = _get_course(db, user, course_id)
    return {
        "course_id": course.id,
        "title": course.title,
        "chapters": ChapterService.chapter_with_files(db, course),
    }


@router.post("/courses/{course_id}/chapters/{chapter_key}/upload")
async def upload_chapter_file(
    course_id: int,
    chapter_key: str,
    chapter_title: str = Form(""),
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    course = _get_course(db, user, course_id)
    chapters = ChapterService.list_chapters(course)
    ch = next((c for c in chapters if c["key"] == chapter_key), None)
    title = chapter_title or (ch["title"] if ch else chapter_key)

    contents = await file.read()
    filename = file.filename or "material.pdf"
    ext = Path(filename).suffix.lower()
    save_path = UPLOADS_DIR / f"{user.id}_{course_id}_{uuid.uuid4()}{ext}"
    save_path.write_bytes(contents)
    text = MaterialService.extract_text(contents, filename)
    readable = MaterialService._is_readable_study_text(text)
    if not readable:
        text = ""

    row = ChapterFile(
        course_id=course.id,
        chapter_key=chapter_key,
        chapter_title=title,
        filename=filename,
        file_path=str(save_path),
        file_type=ext.lstrip("."),
        extracted_text=text,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    if readable:
        MaterialService.ensure_bootstrap(db, row)
    warning = None
    if not readable:
        if ext == ".doc":
            warning = (
                "Legacy .doc files are not supported. Please save as .docx or .pdf and upload again."
            )
        elif ext == ".docx":
            warning = (
                "Could not extract readable text from this Word file. "
                "If the document uses image-only formulas, export to PDF or add plain-text notes."
            )
        else:
            warning = "Could not extract readable text from this file."
    return {
        "id": row.id,
        "filename": row.filename,
        "file_type": row.file_type,
        "chapter_key": row.chapter_key,
        "chapter_title": row.chapter_title,
        "text_extracted": readable,
        "extraction_warning": warning,
    }


@router.get("/files/{file_id}/hub")
def material_hub(
    file_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    chapter_file = MaterialService.get_file(db, user.id, file_id)
    if not chapter_file:
        raise HTTPException(status_code=404, detail="File not found")
    MaterialService.refresh_extracted_text(db, chapter_file)
    return MaterialService.hub_payload(db, chapter_file, bootstrap=True)


@router.get("/artifacts/{artifact_id}")
def get_artifact(
    artifact_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    artifact = MaterialService.get_artifact(db, user.id, artifact_id)
    if not artifact:
        raise HTTPException(status_code=404, detail="Artifact not found")
    chapter_file = MaterialService.get_file(db, user.id, artifact.file_id)
    MaterialService.refresh_extracted_text(db, chapter_file)
    artifact = MaterialService.ensure_artifact_content(db, artifact, chapter_file)
    items = ((artifact.content or {}).get("items") or []) if artifact.artifact_type in ("mcq", "fill_blank") else []
    progress = UserService.get_artifact_progress(user, artifact_id)
    if progress.get("submitted") and items and progress.get("total") != len(items):
        UserService.clear_artifact_progress(db, user.id, artifact_id)
        progress = {}
    artifact_out = MaterialService._artifact_out(artifact)
    if artifact.artifact_type == "video":
        course = _get_course(db, user, chapter_file.course_id)
        artifact_out["content"] = MaterialService.course_video_content(db, course)
    return {
        "artifact": artifact_out,
        "progress": progress,
        "file": {
            "id": chapter_file.id,
            "course_id": chapter_file.course_id,
            "filename": chapter_file.filename,
            "chapter_title": chapter_file.chapter_title,
            "file_type": chapter_file.file_type,
        },
    }


@router.get("/files/{file_id}/download")
def download_file(
    file_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    chapter_file = MaterialService.get_file(db, user.id, file_id)
    if not chapter_file:
        raise HTTPException(status_code=404, detail="File not found")
    path = Path(chapter_file.file_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="File missing on disk")
    media = {
        "pdf": "application/pdf",
        "txt": "text/plain",
        "md": "text/markdown",
        "doc": "application/msword",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "ppt": "application/vnd.ms-powerpoint",
        "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    }.get(chapter_file.file_type or "", "application/octet-stream")
    return FileResponse(path, filename=chapter_file.filename, media_type=media)


@router.patch("/files/{file_id}")
def rename_file(
    file_id: int,
    body: FileRenameRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = MaterialService.rename_file(db, user.id, file_id, body.filename)
    if not row:
        raise HTTPException(status_code=404, detail="File not found")
    return {
        "id": row.id,
        "filename": row.filename,
        "chapter_title": row.chapter_title,
    }


@router.delete("/files/{file_id}")
def delete_file(
    file_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not MaterialService.delete_file(db, user.id, file_id):
        raise HTTPException(status_code=404, detail="File not found")
    return {"ok": True}


@router.patch("/artifacts/{artifact_id}")
def rename_artifact(
    artifact_id: int,
    body: ArtifactRenameRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = MaterialService.rename_artifact(db, user.id, artifact_id, body.label)
    if not row:
        raise HTTPException(status_code=404, detail="Artifact not found")
    return MaterialService._artifact_out(row)


@router.delete("/artifacts/{artifact_id}")
def delete_artifact(
    artifact_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not MaterialService.delete_artifact(db, user.id, artifact_id):
        raise HTTPException(status_code=404, detail="Artifact not found")
    return {"ok": True}


@router.post("/artifacts/{artifact_id}/regenerate")
def regenerate_artifact(
    artifact_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    artifact = MaterialService.get_artifact(db, user.id, artifact_id)
    if not artifact:
        raise HTTPException(status_code=404, detail="Artifact not found")
    chapter_file = MaterialService.get_file(db, user.id, artifact.file_id)
    artifact = MaterialService.regenerate_artifact(db, artifact, chapter_file, user_id=user.id)
    out = MaterialService._artifact_out(artifact)
    if artifact.artifact_type == "video":
        course = _get_course(db, user, chapter_file.course_id)
        out["content"] = MaterialService.course_video_content(db, course)
    return out


@router.patch("/files/{file_id}/layout")
def update_layout(
    file_id: int,
    body: LayoutUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    chapter_file = MaterialService.get_file(db, user.id, file_id)
    if not chapter_file:
        raise HTTPException(status_code=404, detail="File not found")
    positions = {int(k): v for k, v in body.positions.items()}
    MaterialService.update_layout(db, file_id, positions)
    return {"ok": True}


@router.get("/courses/{course_id}/videos")
def list_course_videos(
    course_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    course = _get_course(db, user, course_id)
    return {"items": MaterialService.get_course_video_items(db, course)}


@router.post("/courses/{course_id}/videos")
def add_course_video(
    course_id: int,
    body: CourseVideoRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    course = _get_course(db, user, course_id)
    try:
        item = MaterialService.add_course_video(db, course, body.url, body.title)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return item


@router.delete("/courses/{course_id}/videos/{video_id}")
def remove_course_video(
    course_id: int,
    video_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    course = _get_course(db, user, course_id)
    if not MaterialService.delete_course_video(db, course, video_id):
        raise HTTPException(status_code=404, detail="Video not found")
    return {"ok": True}


@router.post("/files/{file_id}/branch")
def create_branch(
    file_id: int,
    body: GenerateBranchRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    chapter_file = MaterialService.get_file(db, user.id, file_id)
    if not chapter_file:
        raise HTTPException(status_code=404, detail="File not found")
    try:
        row = MaterialService.generate_branch(
            db, chapter_file, body.artifact_type, body.user_focus,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    out = MaterialService._artifact_out(row)
    if row.artifact_type == "video":
        course = _get_course(db, user, chapter_file.course_id)
        out["content"] = MaterialService.course_video_content(db, course)
    return out


@router.post("/files/{file_id}/generate-more")
def generate_more_compat(
    file_id: int,
    body: GenerateBranchRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return create_branch(file_id, body, user, db)


@router.post("/artifacts/{artifact_id}/grade")
def grade_item(
    artifact_id: int,
    body: GradeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return MaterialService.grade_practice(
            db, user.id, artifact_id, body.item_id, body.user_answer,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.post("/artifacts/{artifact_id}/grade-batch")
def grade_batch(
    artifact_id: int,
    body: BatchGradeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return MaterialService.grade_practice_batch(
            db, user.id, artifact_id, body.answers or {},
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
