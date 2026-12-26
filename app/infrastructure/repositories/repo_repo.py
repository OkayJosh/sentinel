from __future__ import annotations

from datetime import datetime

from sqlalchemy import select

from app.domain.models import RepositoryConfig
from app.infrastructure.db import SessionLocal
from app.infrastructure.repositories.models import RepositoryModel


class RepositoryConfigRepository:
    def upsert(
        self,
        repo_id: str,
        remote_url: str,
        *,
        org_id: str | None = None,
        default_branch: str = "main",
        policy_yaml_path: str | None = None,
    ) -> RepositoryConfig:
        with SessionLocal() as session:
            row = session.execute(
                select(RepositoryModel).where(RepositoryModel.repo_id == repo_id)
            ).scalars().first()
            derived_org = org_id or (repo_id.split("/", 1)[0] if "/" in repo_id else None)
            if row is None:
                row = RepositoryModel(
                    repo_id=repo_id,
                    remote_url=remote_url,
                    org_id=derived_org,
                    default_branch=default_branch,
                    policy_yaml_path=policy_yaml_path,
                    created_at=datetime.utcnow(),
                )
                session.add(row)
            else:
                row.remote_url = remote_url
                if derived_org:
                    row.org_id = derived_org
                if default_branch:
                    row.default_branch = default_branch
                if policy_yaml_path is not None:
                    row.policy_yaml_path = policy_yaml_path
            session.commit()
            session.refresh(row)
            return self._to_domain(row)

    def get(self, repo_id: str) -> RepositoryConfig | None:
        with SessionLocal() as session:
            row = session.execute(
                select(RepositoryModel).where(RepositoryModel.repo_id == repo_id)
            ).scalars().first()
            return self._to_domain(row) if row is not None else None

    def list_all(self) -> list[RepositoryConfig]:
        with SessionLocal() as session:
            rows = session.execute(
                select(RepositoryModel).order_by(RepositoryModel.repo_id.asc())
            ).scalars().all()
            return [self._to_domain(row) for row in rows]

    @staticmethod
    def _to_domain(row: RepositoryModel) -> RepositoryConfig:
        return RepositoryConfig(
            repo_id=row.repo_id,
            remote_url=row.remote_url,
            org_id=getattr(row, "org_id", None),
            default_branch=getattr(row, "default_branch", None) or "main",
            policy_yaml_path=getattr(row, "policy_yaml_path", None),
        )
