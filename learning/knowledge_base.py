
import sqlite3
import json
import logging
from pathlib import Path
from datetime import datetime


BASE_DIR = Path(__file__).resolve().parent.parent
DB_DIR = BASE_DIR / "database"
DB_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = DB_DIR / "learning.db"
CHROMA_DIR = DB_DIR / "chroma"

logger = logging.getLogger(__name__)

_chroma_client = None
_chroma_collection = None


class KnowledgeBase:
    """
    Общая база знаний для всех AI-агентов.
    Каждый агент имеет собственную область знаний.
    """

    def __init__(self, chroma_path=None):
        self.chroma_path = Path(chroma_path) if chroma_path else CHROMA_DIR
        self.chroma = self._init_chroma()
        self.init_database()
        self._migrate_sqlite_to_chroma()

    def _init_chroma(self):
        global _chroma_client, _chroma_collection

        if _chroma_collection is not None:
            return _chroma_collection

        try:
            import chromadb

            self.chroma_path.mkdir(parents=True, exist_ok=True)
            _chroma_client = chromadb.PersistentClient(path=str(self.chroma_path))
            _chroma_collection = _chroma_client.get_or_create_collection(
                name="agent_knowledge",
                metadata={"hnsw:space": "cosine"},
            )
            return _chroma_collection
        except Exception:
            logger.exception(
                "ChromaDB недоступна; используется SQLite fallback."
            )
            return None

    def _migrate_sqlite_to_chroma(self):
        if self.chroma is None:
            return

        records = self._get_all_rows()
        for record in records:
            knowledge_id = str(record["id"])
            try:
                existing = self.chroma.get(ids=[knowledge_id])
                if existing and existing.get("ids"):
                    continue

                text = f"{record['title']}\n{record['content']}"
                chroma_metadata = {
                    "agent_name": str(record["agent_name"]),
                    "category": str(record["category"]),
                    "title": str(record["title"]),
                }
                for key, value in (record.get("metadata") or {}).items():
                    if isinstance(value, (str, int, float, bool)):
                        chroma_metadata[str(key)] = value
                    else:
                        chroma_metadata[str(key)] = json.dumps(
                            value,
                            ensure_ascii=False,
                        )
                self.chroma.add(
                    ids=[knowledge_id],
                    documents=[text],
                    metadatas=[chroma_metadata],
                )
            except Exception:
                logger.exception(
                    "Не удалось мигрировать запись знаний id=%s в ChromaDB.",
                    knowledge_id,
                )

    def _get_all_rows(self):
        with self.get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM agent_knowledge"
            ).fetchall()

        return [
            {
                "id": row[0],
                "agent_name": row[1],
                "title": row[2],
                "content": row[3],
                "category": row[4],
                "metadata": json.loads(row[5]),
            }
            for row in rows
        ]

    def get_connection(self):
        return sqlite3.connect(DB_PATH)

    def init_database(self):
        with self.get_connection() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS agent_knowledge (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    agent_name TEXT NOT NULL,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    category TEXT DEFAULT 'general',
                    metadata TEXT DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_agent_knowledge
                ON agent_knowledge(agent_name)
            """)

    def add_knowledge(
        self,
        agent_name,
        title,
        content,
        category="general",
        metadata=None
    ):
        now = datetime.now().isoformat()

        with self.get_connection() as conn:
            cursor = conn.execute("""
                INSERT INTO agent_knowledge
                (agent_name, title, content, category,
                 metadata, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                agent_name,
                title,
                content,
                category,
                json.dumps(metadata or {}, ensure_ascii=False),
                now,
                now
            ))

            knowledge_id = cursor.lastrowid

        if self.chroma is not None:
            try:
                text = f"{title}\n{content}"
                chroma_metadata = {
                    "agent_name": str(agent_name),
                    "category": str(category),
                    "title": str(title),
                }
                for key, value in (metadata or {}).items():
                    if isinstance(value, (str, int, float, bool)):
                        chroma_metadata[str(key)] = value
                    else:
                        chroma_metadata[str(key)] = json.dumps(
                            value,
                            ensure_ascii=False,
                        )
                self.chroma.add(
                    ids=[str(knowledge_id)],
                    documents=[text],
                    metadatas=[chroma_metadata],
                )
            except Exception:
                logger.exception(
                    "Не удалось сохранить запись знаний id=%s в ChromaDB.",
                    knowledge_id,
                )

        return knowledge_id

    def get_knowledge(self, agent_name, category=None):
        with self.get_connection() as conn:
            if category:
                rows = conn.execute("""
                    SELECT * FROM agent_knowledge
                    WHERE agent_name = ? AND category = ?
                    ORDER BY updated_at DESC
                """, (agent_name, category)).fetchall()
            else:
                rows = conn.execute("""
                    SELECT * FROM agent_knowledge
                    WHERE agent_name = ?
                    ORDER BY updated_at DESC
                """, (agent_name,)).fetchall()

        return [
            {
                "id": row[0],
                "agent_name": row[1],
                "title": row[2],
                "content": row[3],
                "category": row[4],
                "metadata": json.loads(row[5]),
                "created_at": row[6],
                "updated_at": row[7]
            }
            for row in rows
        ]

    def update_knowledge(self, knowledge_id, content):
        now = datetime.now().isoformat()

        with self.get_connection() as conn:
            cursor = conn.execute("""
                UPDATE agent_knowledge
                SET content = ?, updated_at = ?
                WHERE id = ?
            """, (content, now, knowledge_id))

            updated = cursor.rowcount > 0

        if updated and self.chroma is not None:
            try:
                existing = self.chroma.get(
                    ids=[str(knowledge_id)],
                    include=["metadatas", "documents"],
                )
                metadatas = existing.get("metadatas") or [{}]
                metadata = metadatas[0] or {}

                title = metadata.get("title", "")
                text = f"{title}\n{content}".strip()
                self.chroma.update(
                    ids=[str(knowledge_id)],
                    documents=[text],
                    metadatas=[metadata],
                )
            except Exception:
                logger.exception(
                    "Не удалось обновить запись знаний id=%s в ChromaDB.",
                    knowledge_id,
                )

        return updated

    def delete_knowledge(self, knowledge_id):
        with self.get_connection() as conn:
            cursor = conn.execute("""
                DELETE FROM agent_knowledge
                WHERE id = ?
            """, (knowledge_id,))
            deleted = cursor.rowcount > 0

        if deleted and self.chroma is not None:
            try:
                self.chroma.delete(ids=[str(knowledge_id)])
            except Exception:
                logger.exception(
                    "Не удалось удалить запись знаний id=%s из ChromaDB.",
                    knowledge_id,
                )

        return deleted

    def search_knowledge(
        self,
        agent_name,
        query,
        metadata_filters=None,
        n_results=20,
    ):
        if self.chroma is not None:
            try:
                where = {"agent_name": str(agent_name)}
                if metadata_filters:
                    where = {
                        "$and": [
                            where,
                            *[
                                {str(key): value}
                                for key, value in metadata_filters.items()
                            ],
                        ],
                    }
                results = self.chroma.query(
                    query_texts=[query],
                    n_results=max(1, int(n_results)),
                    where=where,
                    include=["metadatas", "documents", "distances"],
                )

                ids = results.get("ids", [[]])[0]
                metadatas = results.get("metadatas", [[]])[0]
                documents = results.get("documents", [[]])[0]
                distances = results.get("distances", [[]])[0]

                output = []
                for index, knowledge_id in enumerate(ids):
                    with self.get_connection() as conn:
                        row = conn.execute(
                            "SELECT * FROM agent_knowledge WHERE id = ?",
                            (int(knowledge_id),),
                        ).fetchone()

                    if row is None:
                        continue

                    item = {
                        "id": row[0],
                        "agent_name": row[1],
                        "title": row[2],
                        "content": row[3],
                        "category": row[4],
                        "metadata": json.loads(row[5]),
                        "created_at": row[6],
                        "updated_at": row[7],
                    }
                    if metadata_filters and any(
                        item["metadata"].get(key) != value
                        for key, value in metadata_filters.items()
                    ):
                        continue
                    if index < len(distances):
                        item["distance"] = distances[index]
                    output.append(item)

                if output:
                    return output
            except Exception:
                logger.exception(
                    "Семантический поиск ChromaDB не удался; "
                    "используется SQLite fallback."
                )

        with self.get_connection() as conn:
            rows = conn.execute("""
                SELECT * FROM agent_knowledge
                WHERE agent_name = ?
                AND (
                    title LIKE ? OR content LIKE ?
                )
                ORDER BY updated_at DESC
            """, (
                agent_name,
                f"%{query}%",
                f"%{query}%"
            )).fetchall()

        return [
            item
            for item in [
                {
                    "id": row[0],
                    "agent_name": row[1],
                    "title": row[2],
                    "content": row[3],
                    "category": row[4],
                    "metadata": json.loads(row[5]),
                }
                for row in rows
            ]
            if not metadata_filters or all(
                item["metadata"].get(key) == value
                for key, value in metadata_filters.items()
            )
        ]


