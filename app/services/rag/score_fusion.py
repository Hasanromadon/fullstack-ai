import re
import asyncio
from typing import List, Dict, Any, Optional
from flashrank import Ranker, RerankRequest
from langchain_core.documents import Document
from app.core.config import settings
from libs.enterprise_guardrails.nlp.stopwords import GLOBAL_STOPWORDS, INDONESIAN_STOPWORDS

_ENTITY_RE = re.compile(
    r"\b(?:Kabupaten|Kota|Provinsi|Kab\.)\s+[A-Z][\w\-]*(?:\s+[A-Z][\w\-]*)*"
    r"|\b(?:[Pp]asal\s+[0-9]+[A-Za-z]?|[Bb][Aa][Bb]\s+[IVXLCDM0-9]+[A-Za-z]?|[Aa]yat\s+\([0-9]+\)|[Ll]ampiran\s+[IVXLCDM0-9]+)\b"
    r"|\b(?:Article\s+[0-9]+[A-Za-z]?|Section\s+[0-9]+[A-Za-z]?|Chapter\s+[IVXLCDM0-9]+[A-Za-z]?)\b"
    r"|\b(?:[Nn]omor|[Nn]o\.)\s+[0-9]+[\w/-]*"
)


GENERIC_DOC_TERMS = {
    "tahun", "daerah", "memiliki", "nilai", "nomor", "naskah", "ketentuan",
    "seluruh", "semua", "aturan", "kebijakan", "informasi", "terdaftar",
    "adalah", "yaitu", "yakni", "sebesar", "terkait", "mengenai", "dalam",
    "year", "data", "value", "number", "policy", "information", "registered",
    "total", "about", "within", "which", "report", "document", "financial"
}


def extract_entity_phrases(query: str, profile_name: Optional[str] = None) -> List[str]:
    """Frasa entitas struktural, leksikal, dan profil industri dari pertanyaan, dinormalisasi huruf kecil."""
    phrases = {
        re.sub(r"\s+", " ", m.group()).lower().replace("kab. ", "kabupaten ")
        for m in _ENTITY_RE.finditer(query)
    }
    if profile_name:
        from app.services.rag.industry_profiles import get_industry_profile
        prof = get_industry_profile(profile_name)
        for pat_str in prof.entity_patterns:
            for m in re.finditer(pat_str, query):
                phrases.add(re.sub(r"\s+", " ", m.group()).lower())
    return sorted(phrases)


class ScoreFusionEngine:
    """Reranking cross-encoder tahap 2 dan fusi skor multi-sinyal."""

    def __init__(self, ranker: Ranker, idf_provider: Any = None):
        self.ranker = ranker
        self.idf_provider = idf_provider

    async def rerank_and_fuse(
        self,
        candidate_docs: List[Document],
        dense_points: List[Any],
        effective_query: str,
        is_broad: bool,
        top_k: int = 3,
        profile_name: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Menjalankan re-ranking FlashRank dan menggabungkan sinyal dense + cross-encoder + lexical."""
        passages = [
            {"id": i, "text": d.page_content, "meta": d.metadata}
            for i, d in enumerate(candidate_docs[:60])
        ]

        if not passages:
            # Tenant/sumber tanpa dokumen: FlashRank mengeluarkan error ONNX (token_type_ids) pada input kosong -> HTTP 500.
            return []

        dense_score_map = {
            pt.payload.get("page_content", "").strip(): float(pt.score)
            for pt in dense_points
            if pt.payload and "page_content" in pt.payload
        }

        rerank_req = RerankRequest(query=effective_query, passages=passages)
        ranked_results = await asyncio.to_thread(self.ranker.rerank, rerank_req)

        # Fusi skor hibrida dan dorongan entitas langka
        query_tokens = [
            w for w in re.findall(r'\b[a-zA-Z0-9]{3,}\b', effective_query.lower())
            if w not in GLOBAL_STOPWORDS and w not in GENERIC_DOC_TERMS
        ]

        phrases = extract_entity_phrases(effective_query, profile_name=profile_name)
        proper_nouns = [
            w for w in re.findall(r"\b[A-Z][a-zA-Z0-9_-]{2,}\b", effective_query)
            if w.lower() not in GLOBAL_STOPWORDS and w.lower() not in GENERIC_DOC_TERMS and w.lower() not in ("bagaimana", "berapa", "apakah", "tahun")
        ]
        # Bukti leksikal di seluruh kumpulan kandidat: kata kunci tunggal yang hanya muncul pada sebagian
        # kecil kandidat adalah entitas langka. Cross-encoder bahasa Inggris sering memberi skor jenuh
        # pada kandidat tak relevan untuk kueri pendek, sehingga kecocokan langka diberi bobot lebih.
        pool_tokens = [set(re.findall(r'\b[a-zA-Z0-9]{3,}\b', r["text"].lower())) for r in ranked_results]
        single_token = query_tokens[0] if len(query_tokens) == 1 else None
        pool_df = sum(1 for t in pool_tokens if single_token in t) if single_token else 0
        single_token_is_rare = bool(single_token) and 0 < pool_df <= max(1, len(pool_tokens) // 3)

        # Bobot kelangkaan (IDF sederhana) pada kumpulan kandidat: kata yang muncul di hampir semua kandidat
        # ('hari', 'kerja') kurang membuktikan relevansi dibanding kata yang jarang. Kumpulan terlalu kecil -> bobot rata.
        pool_n = len(pool_tokens)
        token_weight = {
            w: (max(0.1, 1.0 - sum(1 for t in pool_tokens if w in t) / pool_n) if pool_n >= 4 else 1.0)
            for w in query_tokens
        }
        if settings.LEXICAL_IDF_SOURCE == "collection" and self.idf_provider is not None and query_tokens:
            collection_weights = await self.idf_provider.weights(query_tokens)
            if collection_weights:
                token_weight = {w: collection_weights.get(w, token_weight[w]) for w in query_tokens}

        max_raw = max((float(r["score"]) for r in ranked_results), default=0.0)
        fused_ranked = []
        for r in ranked_results:
            raw_flashrank = float(r["score"])
            dense_score = dense_score_map.get(r["text"].strip(), 0.0)
            p_tokens = set(re.findall(r'\b[a-zA-Z0-9]{3,}\b', r["text"].lower()))
            matched_tokens = [w for w in query_tokens if w in p_tokens]
            if query_tokens:
                total_w = sum(token_weight[w] for w in query_tokens)
                lexical_ratio = sum(token_weight[w] for w in matched_tokens) / total_w if total_w else 0.0
            else:
                lexical_ratio = 0.0

            # Fused Confidence: Berdasarkan konfigurasi settings
            w_flash, w_dense, w_lex = settings.resolved_fused_weights
            weight_total = max(w_flash + w_dense + w_lex, 1e-9)
            fused_score = min(1.0, (w_flash * raw_flashrank + w_dense * dense_score + w_lex * lexical_ratio) / weight_total)

            # Boost dokumen ikhtisar makro / cover naskah pada broad queries HANYA jika relevan secara leksikal
            is_macro_or_cover = (
                r.get("meta", {}).get("doc_scope") == "macro_summary" or
                r.get("meta", {}).get("page") == 1
            )
            if is_broad and is_macro_or_cover:
                if not query_tokens or lexical_ratio >= 0.15:
                    fused_score = min(1.0, fused_score + 0.35)
                else:
                    fused_score = min(fused_score * 0.25, 0.25)

            # Bukti semantik kuat (cosine dense tinggi) tidak ditekan hanya karena sinonim (mis. 'tanda tangan' vs 'signature').
            # Penjaga tanpa-kecocokan-leksikal: bila pertanyaan spesifik memuat >= 2 kata kunci unik dan
            # kecocokan leksikalnya nol, skor cross-encoder dikenai penalti agar kueri di luar domain tidak lolos.
            rerank_exempt = settings.guard_rerank_exempt
            strong_semantic = dense_score >= settings.LEXICAL_GUARD_DENSE_EXEMPT or (
                rerank_exempt is not None and raw_flashrank >= rerank_exempt
            )
            if len(query_tokens) >= 2 and lexical_ratio < 0.20 and not strong_semantic:
                fused_score = min(fused_score * 0.3, 0.30)
            elif not strong_semantic and len(matched_tokens) <= 1 and (
                (len(query_tokens) >= 5 and lexical_ratio < 0.20) or (not is_broad and len(query_tokens) >= 3 and lexical_ratio < 0.50)
            ):
                # Kueri panjang yang hanya "kebetulan" cocok satu kata umum (mis. 'resep' pada 'obat resep')
                # bukan bukti relevansi; tekan skor agar tidak lolos Confidence Gate.
                fused_score = fused_score * 0.55
            elif not strong_semantic and len(query_tokens) == 1 and not matched_tokens and not single_token_is_rare:
                # Satu kata kunci yang tidak muncul di chunk ini sama sekali: skor cross-encoder saja tidak cukup.
                fused_score = fused_score * 0.5

            # Kueri satu kata kunci langka: kandidat yang memuatnya dinaikkan, yang tidak memuatnya ditekan.
            if single_token_is_rare:
                if lexical_ratio >= 1.0:
                    fused_score = min(1.0, fused_score + 0.35)
                else:
                    fused_score = min(fused_score * 0.3, 0.30)

            # Frasa entitas persis ('Kabupaten Serang' vs 'Kota Serang'): skor cross-encoder sering menjenuh di 1.0,
            # sehingga kecocokan frasa dipakai sebagai penambah kecil dan pemutus seri.
            text_norm = re.sub(r"\s+", " ", r["text"].lower())
            phrase_hits = sum(1 for ph in phrases if ph in text_norm)
            if phrase_hits:
                fused_score = min(1.0, fused_score + 0.15 * phrase_hits)

            if proper_nouns and all(pn.lower() in p_tokens for pn in proper_nouns):
                # Lantai 0,70 menolong entitas yang dinilai rendah cross-encoder (baris tabel), tetapi hanya bila reranker
                # tidak menganggapnya jelas tidak relevan. Tanpa syarat ini, nama dokumen/entitas yang disebut pengguna
                # ("menurut laporan IPCC") menaikkan SEMUA potongan yang memuatnya ke 0,85 dan mengalahkan potongan jawaban.
                supported = raw_flashrank >= 0.5 * max_raw
                fused_score = min(1.0, (max(fused_score, 0.70) if supported else fused_score) + 0.15)

            fused_item = dict(r)
            fused_item["phrase_hits"] = phrase_hits
            fused_item["score"] = round(fused_score, 4)
            fused_item["raw_flashrank"] = round(raw_flashrank, 4)
            fused_item["dense_score"] = round(dense_score, 4)
            fused_item["lexical_ratio"] = round(lexical_ratio, 4)
            fused_ranked.append(fused_item)

        fused_ranked.sort(key=lambda x: (x["score"], x["phrase_hits"], x["raw_flashrank"]), reverse=True)
        # Dynamic Relative Delta Pruning & Source-Consistency Guard:
        # Jika kandidat primer kuat, pangkas kandidat marjinal yang terpaut jauh (outlier / noise)
        # dan eliminasi dokumen lain yang memiliki zero lexical match terhadap kata kunci topik.
        if fused_ranked:
            top_score = fused_ranked[0]["score"]
            top_source = fused_ranked[0].get("meta", {}).get("source")
            cutoff = max(0.50, top_score * 0.70) if top_score >= 0.65 else 0.40
            is_cross_doc_query = bool(re.search(
                r'\b(bandingkan|perbandingan\s+dokumen|antara\s+.*\s+dan|lintas\s+aturan)\b',
                effective_query.lower()
            ))

            filtered = []
            for r in fused_ranked:
                if r["score"] < cutoff:
                    continue
                r_src = r.get("meta", {}).get("source")
                if not is_cross_doc_query and top_score >= 0.80 and top_source and r_src != top_source:
                    r_text_tokens = set(re.findall(r'\b[a-zA-Z0-9]{3,}\b', r["text"].lower()))
                    if query_tokens and not any(t in r_text_tokens for t in query_tokens):
                        continue
                filtered.append(r)
            if filtered:
                fused_ranked = filtered

        effective_k = max(top_k, 8) if is_broad else top_k
        return fused_ranked[:effective_k]
