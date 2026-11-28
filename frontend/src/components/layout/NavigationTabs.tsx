import { useState, useRef, useEffect } from 'react';
import { Zap, FileJson, Bot, BookOpen, ChevronDown, Wrench } from 'lucide-react';

export type TabId = 'rag' | 'agent' | 'extractor' | 'streaming';

interface NavigationTabsProps {
  activeTab: TabId;
  onChange: (tab: TabId) => void;
}

export function NavigationTabs({ activeTab, onChange }: NavigationTabsProps) {
  const [dropdownOpen, setDropdownOpen] = useState(false);
  const dropdownRef = useRef<HTMLDivElement>(null);

  const secondaryTabs = [
    {
      id: 'agent' as TabId,
      label: 'Asisten Operasional (Agent)',
      desc: 'Automasi tugas & query database operasional',
      badge: 'SQL ACID',
      icon: <Bot className="w-4 h-4 text-indigo-400" />,
    },
    {
      id: 'extractor' as TabId,
      label: 'Ekstraktor Dokumen & Data',
      desc: 'Ekstraksi entitas terstruktur ke skema JSON',
      badge: 'Skema Terstruktur',
      icon: <FileJson className="w-4 h-4 text-emerald-400" />,
    },
    {
      id: 'streaming' as TabId,
      label: 'Interaksi Real-time (Chat)',
      desc: 'Pengujian streaming respons cepat (SSE)',
      badge: 'Ultra-Fast',
      icon: <Zap className="w-4 h-4 text-amber-400" />,
    },
  ];

  const activeSecondary = secondaryTabs.find((t) => t.id === activeTab);

  // Close dropdown when clicking outside
  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (dropdownRef.current && !dropdownRef.current.contains(event.target as Node)) {
        setDropdownOpen(false);
      }
    }
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  return (
    <nav className="flex items-center justify-between gap-3 p-1.5 bg-slate-900 border border-slate-800 rounded-xl shadow-sm">
      {/* Primary Workspace Tab */}
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={() => onChange('rag')}
          className={`flex items-center gap-2.5 px-4 py-2 rounded-lg text-xs font-medium transition ${
            activeTab === 'rag'
              ? 'bg-amber-500 text-slate-950 font-semibold shadow-md shadow-amber-500/10'
              : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/60'
          }`}
        >
          <BookOpen className="w-4 h-4" />
          <span>Basis Pengetahuan & Kebijakan</span>
          <span
            className={`text-[10px] px-1.5 py-0.2 rounded font-sans hidden sm:inline ${
              activeTab === 'rag'
                ? 'bg-slate-950/20 text-slate-950 font-semibold'
                : 'bg-slate-800 text-slate-400 border border-slate-700/60'
            }`}
          >
            Modul Utama
          </span>
        </button>
      </div>

      {/* Secondary Tools Dropdown (Progressive Disclosure) */}
      <div className="relative" ref={dropdownRef}>
        <button
          type="button"
          onClick={() => setDropdownOpen(!dropdownOpen)}
          className={`flex items-center gap-2 px-3 py-2 rounded-lg text-xs font-medium transition border ${
            activeSecondary
              ? 'bg-indigo-600/20 border-indigo-500/40 text-indigo-300'
              : 'bg-slate-950/60 border-slate-800 text-slate-400 hover:text-slate-200 hover:border-slate-700'
          }`}
          title="Buka Alat & Modul Tambahan"
        >
          {activeSecondary ? (
            activeSecondary.icon
          ) : (
            <Wrench className="w-3.5 h-3.5 text-slate-400" />
          )}
          <span className="max-w-[140px] sm:max-w-none truncate">
            {activeSecondary ? activeSecondary.label : 'Alat Tambahan'}
          </span>
          <ChevronDown
            className={`w-3.5 h-3.5 transition-transform ${
              dropdownOpen ? 'rotate-180 text-amber-400' : 'text-slate-500'
            }`}
          />
        </button>

        {/* Dropdown Menu Popup */}
        {dropdownOpen && (
          <div className="absolute right-0 mt-2 w-72 sm:w-80 rounded-xl bg-slate-900 border border-slate-800 shadow-2xl p-1.5 z-50 space-y-1 backdrop-blur-md">
            <div className="px-3 py-1.5 text-[10px] font-semibold text-slate-500 uppercase tracking-wider border-b border-slate-800/80">
              Modul Utilitas & Ekstraksi
            </div>

            {secondaryTabs.map((tab) => {
              const isSelected = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => {
                    onChange(tab.id);
                    setDropdownOpen(false);
                  }}
                  className={`w-full text-left p-2.5 rounded-lg flex items-start gap-2.5 transition text-xs ${
                    isSelected
                      ? 'bg-indigo-600/20 text-indigo-200 border border-indigo-500/30 font-medium'
                      : 'hover:bg-slate-800/60 text-slate-300'
                  }`}
                >
                  <div className="p-1 rounded bg-slate-800 shrink-0 mt-0.5">
                    {tab.icon}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center justify-between gap-1">
                      <span className="font-medium text-slate-200 truncate">{tab.label}</span>
                      <span className="text-[9px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-400 font-mono shrink-0">
                        {tab.badge}
                      </span>
                    </div>
                    <p className="text-[10px] text-slate-400 mt-0.5 line-clamp-1">{tab.desc}</p>
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </div>
    </nav>
  );
}
