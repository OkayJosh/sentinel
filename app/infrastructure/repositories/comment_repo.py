from __future__ import annotations

from datetime import datetime

from app.domain.models import ReviewComment, ReviewCommentStatus
from app.infrastructure.db import SessionLocal
from app.infrastructure.repositories.models import ReviewCommentModel


class ReviewCommentRepository:
    def save(self, review_id: int, comment: ReviewComment) -> ReviewCommentModel:
        with SessionLocal() as session:
            model = ReviewCommentModel(
                review_id=review_id,
                status=comment.status.value,
                comment_body=comment.comment_body,
                external_id=comment.external_id,
                error=comment.error,
                created_at=comment.created_at,
            )
            session.add(model)
            session.commit()
            session.refresh(model)
            return model

    def mark_failed(self, comment_id: int, error: str) -> None:
        with SessionLocal() as session:
            row = session.get(ReviewCommentModel, comment_id)
            if row is None:
                return
            row.status = ReviewCommentStatus.FAILED.value
            row.error = error
            session.commit()

    def exists_for_review(self, review_id: int) -> bool:
        with SessionLocal() as session:
            return (
                session.query(ReviewCommentModel)
                .filter(ReviewCommentModel.review_id == review_id)
                .count()
                > 0
            )
