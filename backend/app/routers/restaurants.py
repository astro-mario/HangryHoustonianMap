"""
GET /api/restaurants   — paginated list of all restaurants
GET /api/restaurants/{id} — single restaurant
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Restaurant
from app.schemas import RestaurantOut

router = APIRouter(prefix="/api/restaurants", tags=["restaurants"])


@router.get("", response_model=list[RestaurantOut])
def list_restaurants(
    skip: int = Query(0, ge=0),
    limit: int = Query(200, ge=1, le=500),
    cuisine: Optional[str] = Query(None, description="Filter by cuisine (case-insensitive)"),
    has_coordinates: Optional[bool] = Query(
        None, description="If true, return only restaurants with lat/lon"
    ),
    db: Session = Depends(get_db),
):
    """
    Return restaurants ordered by publish date (newest first).
    Supports pagination and basic filtering.
    """
    q = db.query(Restaurant)

    if cuisine:
        q = q.filter(Restaurant.cuisine.ilike(f"%{cuisine}%"))

    if has_coordinates is True:
        q = q.filter(
            Restaurant.latitude.isnot(None), Restaurant.longitude.isnot(None)
        )
    elif has_coordinates is False:
        q = q.filter(
            (Restaurant.latitude.is_(None)) | (Restaurant.longitude.is_(None))
        )

    restaurants = (
        q.order_by(Restaurant.pub_date.desc().nullslast(), Restaurant.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    return restaurants


@router.get("/{restaurant_id}", response_model=RestaurantOut)
def get_restaurant(restaurant_id: int, db: Session = Depends(get_db)):
    restaurant = db.query(Restaurant).filter(Restaurant.id == restaurant_id).first()
    if not restaurant:
        raise HTTPException(status_code=404, detail="Restaurant not found")
    return restaurant
