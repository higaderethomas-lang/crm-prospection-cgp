"""Suggestions d'adresse. Authentifié : pas un service ouvert à tous."""

from fastapi import APIRouter, Query

from app.services import adresses

router = APIRouter()


@router.get("/adresses/suggestions")
def suggestions_d_adresse(q: str = Query("", max_length=200)) -> dict:
    return {"elements": adresses.suggerer(q)}
