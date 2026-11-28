export function Footer() {
  return (
    <footer className="border-t border-slate-800/80 bg-slate-950/80 py-4 text-xs text-slate-500">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between gap-2.5">
        <p className="text-slate-400">
          Enterprise Knowledge Hub &copy; 2026. Portal Informasi & Kebijakan Resmi Internal.
        </p>
        <div className="flex items-center gap-3 text-slate-500 text-[11px]">
          <span className="flex items-center gap-1.5 text-emerald-400/90 font-medium">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
            Keamanan Data On-Premise Aktif
          </span>
          <span>•</span>
          <span>Akses Terenkripsi</span>
          <span>•</span>
          <span>Kebijakan Kepatuhan Perusahaan</span>
        </div>
      </div>
    </footer>
  );
}
