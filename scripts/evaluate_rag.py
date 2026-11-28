import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio
from datasets import Dataset
from ragas import evaluate
from ragas.run_config import RunConfig
from ragas.metrics import faithfulness
from ragas.llms import LangchainLLMWrapper
from ragas.embeddings import LangchainEmbeddingsWrapper
from langchain_ollama import ChatOllama, OllamaEmbeddings
from app.services.rag_service import RAGService
from app.schemas.rag import RAGQueryRequest
from app.core.config import settings

# Uji coba pada 1 pertanyaan representative
TEST_QUESTIONS = [
    "Berapa jatah klaim asuransi rawat jalan dan kacamata per tahun?"
]

async def run_evaluation():
    print("=" * 65)
    print("🚀 MEMULAI AUDIT EVALUASI AKURASI RAG DENGAN FRAMEWORK RAGAS")
    print("=" * 65)

    rag_service = RAGService()
    
    questions = []
    answers = []
    contexts = []

    print("\n🔍 1. Menjalankan RAG Pipeline pada Query Uji...")
    for q in TEST_QUESTIONS:
        print(f"   - Query: {q}")
        res, _ = await rag_service.query_rag(RAGQueryRequest(question=q, top_k=2))
        questions.append(q)
        answers.append(res.answer)
        contexts.append([
            f"[Sumber: {s.metadata.get('source', '')} | Bab: {s.metadata.get('bab', '')}]\n{s.content}" if s.metadata else s.content
            for s in res.sources
        ])

    data_dict = {
        "user_input": questions,
        "response": answers,
        "retrieved_contexts": contexts
    }
    dataset = Dataset.from_dict(data_dict)

    # Gunakan model instruction langsung (mistral / llama3.1) agar evaluasi cepat tanpaCoT overhead
    print("\n📊 2. Menginisialisasi Model Evaluator RAGAS (Ollama mistral)...")
    eval_llm = LangchainLLMWrapper(
        ChatOllama(model="mistral", base_url=settings.OLLAMA_BASE_URL, temperature=0.0)
    )
    eval_emb = LangchainEmbeddingsWrapper(
        OllamaEmbeddings(model=settings.EMBEDDING_MODEL, base_url=settings.OLLAMA_BASE_URL)
    )

    print("\n⚖️ 3. Menghitung Metrik Faithfulness (Pemeriksaan Halusinasi)...")
    run_cfg = RunConfig(timeout=300, max_workers=1)
    results = evaluate(
        dataset=dataset,
        metrics=[faithfulness],
        llm=eval_llm,
        embeddings=eval_emb,
        run_config=run_cfg
    )

    print("\n" + "=" * 65)
    print("🏆 HASIL LAPORAN AUDIT RAGAS:")
    print("=" * 65)
    
    df = results.to_pandas()
    print(df[["user_input", "faithfulness"]].to_string(index=False))

if __name__ == "__main__":
    asyncio.run(run_evaluation())
