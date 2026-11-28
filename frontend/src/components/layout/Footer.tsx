export function Footer() {
  return (
    <footer className="border-t border-slate-800/80 bg-slate-950/80 py-4 text-xs text-slate-500">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between gap-2.5">
        <p className="text-slate-400">
          Local RAG ID &copy; 2026 Hasan Romadon. Tanya jawab dokumen berbasis RAG.
        </p>
        <div className="flex items-center gap-3 text-slate-500 text-[11px]">
          <span>Lisensi MIT</span>
          <span>•</span>
          <a
            href="https://github.com/Hasanromadon/local-rag-id"
            target="_blank"
            rel="noreferrer"
            className="text-slate-400 hover:text-slate-200"
          >
            GitHub
          </a>
        </div>
      </div>
    </footer>
  );
}
