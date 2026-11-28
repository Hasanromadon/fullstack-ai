import json
import uuid
from pathlib import Path
from typing import List
from datetime import datetime, timezone
import anyio
from app.schemas.feedback import FeedbackRequest, FeedbackRecord, FeedbackStats

class FeedbackService:
    """Penyimpan umpan balik pengguna.
    Menyimpan rating dan komentar pengguna untuk audit kualitas dan continuous fine-tuning.
    """

    def __init__(self, storage_path: str = "data/feedback.jsonl"):
        self.storage_path = Path(storage_path)
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)

    async def record_feedback(self, req: FeedbackRequest) -> FeedbackRecord:
        """Menyimpan record feedback baru secara asinkron ke storage JSONL."""
        record = FeedbackRecord(
            id=str(uuid.uuid4()),
            query=req.query,
            response=req.response,
            rating=req.rating,
            session_id=req.session_id,
            comment=req.comment,
            sources=req.sources,
            latency_ms=req.latency_ms,
            tags=req.tags,
            created_at=datetime.now(timezone.utc)
        )

        record_json = record.model_dump_json() + "\n"
        async with await anyio.open_file(self.storage_path, mode="a", encoding="utf-8") as f:
            await f.write(record_json)

        return record

    async def get_stats(self) -> FeedbackStats:
        """Menghitung metrik kepuasan pengguna (Satisfaction Rate)."""
        if not self.storage_path.exists():
            return FeedbackStats(
                total_feedback=0,
                thumbs_up=0,
                thumbs_down=0,
                satisfaction_rate_percent=100.0
            )

        total = 0
        up = 0
        down = 0

        async with await anyio.open_file(self.storage_path, mode="r", encoding="utf-8") as f:
            async for line in f:
                line_str = line.strip()
                if not line_str:
                    continue
                try:
                    data = json.loads(line_str)
                    total += 1
                    if data.get("rating") == "thumbs_up":
                        up += 1
                    elif data.get("rating") == "thumbs_down":
                        down += 1
                except Exception:
                    continue

        sat_rate = round((up / total * 100), 2) if total > 0 else 100.0
        return FeedbackStats(
            total_feedback=total,
            thumbs_up=up,
            thumbs_down=down,
            satisfaction_rate_percent=sat_rate
        )

    async def get_recent_feedback(self, limit: int = 50) -> List[FeedbackRecord]:
        """Mengambil riwayat feedback terbaru."""
        if not self.storage_path.exists():
            return []

        records: List[FeedbackRecord] = []
        async with await anyio.open_file(self.storage_path, mode="r", encoding="utf-8") as f:
            async for line in f:
                line_str = line.strip()
                if not line_str:
                    continue
                try:
                    records.append(FeedbackRecord.model_validate_json(line_str))
                except Exception:
                    continue

        return records[-limit:][::-1]
