import re
import logging
from typing import List, Set, Dict, Optional, Tuple
from langchain_core.documents import Document
from app.core.config import settings
from libs.enterprise_guardrails.nlp.stopwords import INDONESIAN_STOPWORDS

logger = logging.getLogger(__name__)

# Klaster Awal (Seed Clusters) - Hanya digunakan untuk inisialisasi awal ke Redis jika kosong
SEED_TAXONOMY_CLUSTERS = [
    {"wfh", "remote", "telework", "telecommute"},
    {"cuti", "libur", "dayoff", "annual"},
    {"kacamata", "optik", "lensa", "frame"},
    {"asuransi", "kesehatan", "dokter", "rawat", "obat", "medical"},
    {"kursus", "sertifikasi", "pelatihan", "edukasi", "training"},
    {"gaji", "upah", "salary", "payroll"},
    {"pajak", "ppn", "pph"},
    {"laptop", "mouse", "keyboard", "stok", "inventory", "gudang"}
]

class TaxonomyService:
    """Taksonomi domain dinamis dan retensi entitas.
    
    Menghilangkan ketergantungan pada daftar hardcode di source code.
    Menyimpan klaster sinonim dan entitas bisnis secara dinamis di Redis (dengan fallback In-Memory).
    Mendukung auto-ekstraksi taksonomi dari dokumen saat proses ingestion.
    """

    def __init__(self, redis_url: Optional[str] = None):
        self.redis_url = redis_url or settings.REDIS_URL
        self.redis_client = None
        self._in_memory_clusters: List[Set[str]] = [set(c) for c in SEED_TAXONOMY_CLUSTERS]
        self._in_memory_word_map: Dict[str, Set[str]] = {}
        self._bootstrap_in_memory()

        try:
            import redis
            self.redis_client = redis.Redis.from_url(self.redis_url, decode_responses=True)
            self._bootstrap_redis()
        except Exception as e:
            logger.warning(f"Redis tidak tersedia untuk TaxonomyService, menggunakan fallback In-Memory: {e}")

    def _bootstrap_in_memory(self) -> None:
        """Membangun indeks pemetaan kata ke kelompok sinonimnya di memori."""
        self._in_memory_word_map.clear()
        for cluster in self._in_memory_clusters:
            for word in cluster:
                self._in_memory_word_map[word] = cluster

    def _bootstrap_redis(self) -> None:
        """Memastikan klaster awal tersimpan di Redis jika belum pernah diinisialisasi."""
        if not self.redis_client:
            return
        try:
            if not self.redis_client.exists("taxonomy:initialized"):
                pipe = self.redis_client.pipeline()
                for idx, cluster in enumerate(SEED_TAXONOMY_CLUSTERS):
                    cluster_key = f"taxonomy:cluster:{idx}"
                    pipe.sadd(cluster_key, *list(cluster))
                    for word in cluster:
                        pipe.set(f"taxonomy:word_cluster:{word}", cluster_key)
                pipe.set("taxonomy:initialized", "1")
                pipe.execute()
                logger.info("TaxonomyService: Berhasil melakukan bootstrap seed klaster ke Redis.")
        except Exception as e:
            logger.warning(f"Gagal bootstrap taxonomy ke Redis: {e}")

    def add_cluster(self, words: List[str]) -> bool:
        """Menambahkan klaster sinonim baru secara dinamis di runtime tanpa restart backend."""
        normalized = {w.lower().strip() for w in words if w.strip()}
        if len(normalized) < 2:
            return False

        # 1. Update in-memory
        self._in_memory_clusters.append(normalized)
        for w in normalized:
            self._in_memory_word_map[w] = normalized

        # 2. Update Redis jika aktif
        if self.redis_client:
            try:
                cluster_id = f"custom:{abs(hash(tuple(sorted(normalized))))}"
                cluster_key = f"taxonomy:cluster:{cluster_id}"
                pipe = self.redis_client.pipeline()
                pipe.sadd(cluster_key, *list(normalized))
                for w in normalized:
                    pipe.set(f"taxonomy:word_cluster:{w}", cluster_key)
                pipe.execute()
                return True
            except Exception as e:
                logger.error(f"Gagal menambahkan klaster ke Redis: {e}")
        return True

    def get_synonyms(self, word: str) -> Set[str]:
        """Mencari seluruh kata yang berada dalam klaster yang sama dengan kata yang diberikan."""
        w = word.lower().strip()
        synonyms: Set[str] = set()

        # Gabungkan klaster dasar / seed in-memory
        if w in self._in_memory_word_map:
            synonyms.update(self._in_memory_word_map[w])

        if self.redis_client:
            try:
                cluster_key = self.redis_client.get(f"taxonomy:word_cluster:{w}")
                if cluster_key:
                    members = self.redis_client.smembers(cluster_key)
                    if members:
                        synonyms.update(members)
            except Exception as e:
                logger.debug(f"Redis get_synonyms error: {e}")

        return synonyms if synonyms else {w}

    def is_covered(self, dropped_word: str, present_words: Set[str]) -> bool:
        """Memeriksa apakah kata yang hilang dari kueri lama terwakili oleh sinonim di kueri baru."""
        dropped_lower = dropped_word.lower().strip()
        if dropped_lower in present_words:
            return True

        synonyms = self.get_synonyms(dropped_lower)
        # Jika ada minimal satu sinonim dari klaster yang hadir di present_words
        return bool(synonyms & present_words)

    def check_entity_containment(
        self,
        new_query: str,
        cached_query: str,
        min_containment_ratio: Optional[float] = None
    ) -> Tuple[bool, float, Set[str]]:
        """Domain-Agnostic Content & Entity Containment Check.
        
        Mengekstrak kata kunci konten menggunakan Stopwords Tala (758 kata).
        Mengecek apakah ada entitas/kata konten krusial pada cached_query yang dihilangkan di new_query
        tanpa adanya penggantian dengan sinonim yang valid.
        
        Returns:
            (is_valid, containment_ratio, uncovered_dropped_words)
        """
        threshold = min_containment_ratio if min_containment_ratio is not None else settings.MIN_CONTAINMENT_RATIO

        # Ekstraksi kata konten bersih tanpa stopwords (regex untuk pemisahan tanda baca bersih)
        cached_raw_tokens = re.findall(r'\b[a-zA-Z0-9]{3,}\b', cached_query.lower())
        new_raw_tokens = re.findall(r'\b[a-zA-Z0-9]{3,}\b', new_query.lower())

        cached_kw = {w for w in cached_raw_tokens if w not in INDONESIAN_STOPWORDS}
        new_kw = {w for w in new_raw_tokens if w not in INDONESIAN_STOPWORDS}

        if not cached_kw:
            return True, 1.0, set()

        dropped_words = cached_kw - new_kw
        uncovered_dropped: Set[str] = set()

        # Evaluasi kata yang hilang terhadap sinonim di taksonomi dinamis
        covered_count = len(cached_kw - dropped_words)
        for dropped in dropped_words:
            if self.is_covered(dropped, new_kw):
                covered_count += 1
            else:
                uncovered_dropped.add(dropped)

        containment_ratio = covered_count / len(cached_kw)

        # 1. Cek akronim/singkatan berhuruf kapital (seperti WFH, PPN, NIK, BPJS, SKU)
        acronyms_cached = {w.lower() for w in cached_query.split() if w.isupper() and len(w) >= 2}
        for acr in acronyms_cached:
            if acr in cached_kw and not self.is_covered(acr, new_kw):
                logger.info(f"Akronim krusial '{acr}' hilang pada kueri baru tanpa sinonim.")
                return False, containment_ratio, {acr}

        # 2. Cek apakah kata yang hilang merupakan entitas domain terdaftar di taksonomi
        for dropped in uncovered_dropped:
            synonyms = self.get_synonyms(dropped)
            if len(synonyms) > 1:
                logger.info(f"Entitas taksonomi '{dropped}' hilang pada kueri baru tanpa sinonim pengganti.")
                return False, containment_ratio, {dropped}

        # 3. Jika ada kata konten umum yang hilang dan rasio retensi di bawah batas toleransi
        if uncovered_dropped and containment_ratio < threshold:
            return False, containment_ratio, uncovered_dropped

        return True, containment_ratio, uncovered_dropped

    def extract_and_register_from_documents(self, documents: List[Document]) -> List[str]:
        """Auto-Ekstraksi Taksonomi Dokumen saat Ingestion:
        Mengekstrak istilah teknis, judul bab, dan akronim dalam kurung, misal 'Work From Home (WFH)',
        lalu mendaftarkannya secara otomatis ke taksonomi Redis.
        """
        registered_clusters = []
        acronym_pattern = re.compile(r'([A-Za-z\s]+)\(([A-Z0-9]{2,8})\)')

        for doc in documents:
            text = doc.page_content
            # Deteksi pola 'Deskripsi Panjang (AKRONIM)'
            matches = acronym_pattern.findall(text)
            for long_name, acr in matches:
                long_clean = long_name.lower().strip()
                acr_clean = acr.lower().strip()
                tokens = [t for t in long_clean.split() if len(t) >= 3 and t not in INDONESIAN_STOPWORDS]
                if tokens:
                    cluster_words = list(set([acr_clean] + tokens))
                    if len(cluster_words) >= 2:
                        self.add_cluster(cluster_words)
                        registered_clusters.append(f"{acr_clean} <-> {', '.join(tokens)}")

            # Ekstrak judul bab atau header metadata
            bab = doc.metadata.get("bab", "")
            if bab:
                bab_tokens = [t.lower() for t in bab.split() if len(t) >= 3 and t.lower() not in INDONESIAN_STOPWORDS]
                if len(bab_tokens) >= 2:
                    self.add_cluster(bab_tokens)
                    registered_clusters.append(f"Bab: {', '.join(bab_tokens)}")

        if registered_clusters:
            logger.info(f"Auto-Taxonomy Ingestion: Berhasil mengekstrak {len(registered_clusters)} relasi entitas baru.")
        return registered_clusters
