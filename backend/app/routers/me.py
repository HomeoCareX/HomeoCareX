import os
import uuid

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import get_current_user
from ..models import Clinic, User
from ..schemas import MeOut, MeUpdate, PinChange
from ..security import hash_pin, verify_pin

router = APIRouter(prefix="/v1/me", tags=["me"])
public_router = APIRouter(prefix="/v1/users", tags=["me"])

ALLOWED_PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
MAX_PHOTO_BYTES = 5 * 1024 * 1024


def _to_me_out(db: Session, user: User) -> MeOut:
    clinic = db.get(Clinic, user.clinic_id)
    out = MeOut.model_validate(user)
    out.clinic_name = clinic.name if clinic else None
    return out


@router.get("", response_model=MeOut)
def get_me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _to_me_out(db, user)


@router.patch("", response_model=MeOut)
def update_me(
    payload: MeUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(user, k, v)
    db.commit()
    db.refresh(user)
    return _to_me_out(db, user)


@router.post("/change-pin")
def change_pin(
    payload: PinChange, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    if not user.pin_hash or not verify_pin(payload.current_pin, user.pin_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Current PIN is incorrect")
    user.pin_hash = hash_pin(payload.new_pin)
    db.commit()
    return {"changed": True}


@router.post("/photo", response_model=MeOut)
def upload_photo(
    file: UploadFile, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    if file.content_type not in ALLOWED_PHOTO_TYPES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Photo must be JPEG, PNG, WEBP, or GIF")
    data = file.file.read()
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Empty file")
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Photo must be under 5 MB")

    old_path = user.photo_url
    ext = os.path.splitext(file.filename or "")[1].lower() or ".jpg"
    dest_dir = os.path.join(settings.media_dir, "avatars", user.id)
    os.makedirs(dest_dir, exist_ok=True)
    dest_path = os.path.join(dest_dir, f"{uuid.uuid4()}{ext}")
    with open(dest_path, "wb") as f:
        f.write(data)

    user.photo_url = dest_path
    db.commit()
    db.refresh(user)

    if old_path and old_path != dest_path and os.path.exists(old_path):
        os.remove(old_path)

    return _to_me_out(db, user)


@router.delete("/photo", response_model=MeOut)
def delete_photo(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.photo_url and os.path.exists(user.photo_url):
        os.remove(user.photo_url)
    user.photo_url = None
    db.commit()
    db.refresh(user)
    return _to_me_out(db, user)


@public_router.get("/{user_id}/photo")
def get_user_photo(user_id: str, db: Session = Depends(get_db)):
    """Public by unguessable UUID — same tradeoff as most avatar hosting (no auth
    header available on plain <img> tags); clinical data stays behind /v1/cases/*."""
    target = db.get(User, user_id)
    if not target or not target.photo_url or not os.path.exists(target.photo_url):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No photo")
    return FileResponse(target.photo_url)
