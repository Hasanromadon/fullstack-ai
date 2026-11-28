import { useQuery } from '@tanstack/react-query';
import {
  BookOpen,
  Bot,
  FileJson,
  Zap,
  ShieldCheck,
  PanelLeftClose,
  PanelLeft,
  FileCode,
  CheckCircle2,
  RefreshCw, AlertTriangle } from 'lucide-react';
import { healthApi } from '../../api/endpoints';
import type { TabId } from './NavigationTabs';

interface SidebarProps {
  activeTab: TabId;
  onTabChange: (tab: TabId) => void;
  isCollapsed: boolean;
  onToggleCollapse: () => void;
}

export function Sidebar({
  activeTab,
  onTabChange,
  isCollapsed,
  onToggleCollapse,
}: SidebarProps) {
  const { data: healthRes, isFetching: isHealthFetching } = useQuery({
    queryKey: ['health'],
    queryFn: healthApi.check,
    refetchInterval: 15000,
  });

  const health = healthRes?.data;
  const isAllHealthy = health?.ollama_connected && health?.qdrant_connected && health?.redis_connected;
  const workerDown = Boolean(isAllHealthy) && health?.worker_connected === false;
  const statusOk = Boolean(isAllHealthy) && !workerDown;

  const menuItems = [
    {
      id: 'rag' as TabId,
      label: 'Basis Pengetahuan (RAG)',
      shortLabel: 'RAG',
      desc: 'Dokumen yang diunggah',
      badge: 'Utama',
      icon: <BookOpen className="w-4 h-4 shrink-0" />,
    },
    {
      id: 'agent' as TabId,
      label: 'Asisten Operasional (Agent)',
      shortLabel: 'Agent',
      desc: 'Agen dengan alat bantu (data contoh)',
      badge: 'Demo',
      icon: <Bot className="w-4 h-4 shrink-0" />,
    },
    {
      id: 'extractor' as TabId,
      label: 'Ekstraktor Dokumen & Data',
      shortLabel: 'Ekstraktor',
      desc: 'Skema Terstruktur JSON',
      badge: 'Skema',
      icon: <FileJson className="w-4 h-4 shrink-0" />,
    },
    {
      id: 'streaming' as TabId,
      label: 'Interaksi Real-time (Chat)',
      shortLabel: 'Streaming',
      desc: 'Streaming token demi token',
      badge: 'SSE',
      icon: <Zap className="w-4 h-4 shrink-0" />,
    },
  ];

  return (
    <aside
      className={`h-screen bg-slate-900 border-r border-slate-800 flex flex-col justify-between transition-all duration-300 z-30 shrink-0 ${
        isCollapsed ? 'w-16' : 'w-64'
      }`}
    >
      {/* Top Brand Section */}
      <div>
        <div className="h-16 px-4 flex items-center justify-between border-b border-slate-800">
          <div className="flex items-center gap-3 overflow-hidden">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-tr from-amber-500/90 to-amber-600 flex items-center justify-center shadow-lg shadow-amber-500/15 border border-amber-400/20 shrink-0">
              <ShieldCheck className="w-5 h-5 text-slate-950 font-bold" />
            </div>

            {!isCollapsed && (
              <div className="truncate">
                <span className="font-semibold text-slate-100 text-sm leading-tight tracking-tight block truncate">
                  Local RAG ID
                </span>
                <span className="text-[10px] text-slate-400 font-normal block truncate">
                  Tanya jawab dokumen
                </span>
              </div>
            )}
          </div>

          <button
            type="button"
            onClick={onToggleCollapse}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-200 hover:bg-slate-800/80 transition shrink-0"
            title={isCollapsed ? 'Buka Menu Samping' : 'Tutup Menu Samping'}
          >
            {isCollapsed ? <PanelLeft className="w-4 h-4" /> : <PanelLeftClose className="w-4 h-4" />}
          </button>
        </div>

        {/* Navigation Menus Group */}
        <div className="p-3 space-y-1">
          {!isCollapsed && (
            <div className="px-3 py-2 text-[10px] font-semibold text-slate-500 uppercase tracking-wider">
              Modul Platform
            </div>
          )}

          <nav className="space-y-1">
            {menuItems.map((item) => {
              const isActive = activeTab === item.id;

              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => onTabChange(item.id)}
                  className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-xs font-medium transition group relative ${
                    isActive
                      ? 'bg-amber-500 text-slate-950 font-semibold shadow-md shadow-amber-500/10'
                      : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/60'
                  }`}
                  title={item.label}
                >
                  <div
                    className={`${
                      isActive ? 'text-slate-950' : 'text-slate-400 group-hover:text-amber-400'
                    } transition-colors`}
                  >
                    {item.icon}
                  </div>

                  {!isCollapsed && (
                    <div className="flex-1 text-left truncate">
                      <div className="flex items-center justify-between">
                        <span className="truncate">{item.label}</span>
                        {item.badge && !isActive && (
                          <span className="text-[9px] px-1.5 py-0.2 rounded bg-slate-800 text-slate-400 font-mono">
                            {item.badge}
                          </span>
                        )}
                      </div>
                      <span
                        className={`text-[10px] block truncate ${
                          isActive ? 'text-slate-900/80 font-normal' : 'text-slate-500'
                        }`}
                      >
                        {item.desc}
                      </span>
                    </div>
                  )}
                </button>
              );
            })}
          </nav>
        </div>
      </div>

      {/* Bottom Status & Links Section */}
      <div className="p-3 border-t border-slate-800 space-y-2">
        {/* System Health Status */}
        <div
          className={`flex items-center gap-2 p-2 rounded-lg text-xs transition border ${
            statusOk
              ? 'bg-emerald-500/10 border-emerald-500/20 text-emerald-400'
              : 'bg-amber-500/10 border-amber-500/20 text-amber-400'
          }`}
          title="Status layanan: LLM, vector store, Redis, dan worker ingest"
        >
          {statusOk ? <CheckCircle2 className="w-4 h-4 shrink-0" /> : <AlertTriangle className="w-4 h-4 shrink-0" />}
          {!isCollapsed && (
            <div className="flex-1 min-w-0">
              <span className="font-medium text-[11px] block truncate">
                {statusOk ? 'Sistem Normal' : workerDown ? 'Perlu perhatian' : 'Layanan terganggu'}
              </span>
              <span className="text-[9px] text-slate-400 block whitespace-normal leading-tight">
                {statusOk ? 'Layanan berjalan' : workerDown ? 'Worker ingest mati: unggahan tidak diproses' : 'Periksa Ollama, Qdrant, dan Redis'}
              </span>
            </div>
          )}
          {isHealthFetching && (
            <RefreshCw className="w-3 h-3 text-slate-400 animate-spin shrink-0" />
          )}
        </div>

        {/* OpenAPI Documentation Link */}
        <a
          href="/docs"
          target="_blank"
          rel="noreferrer"
          className="flex items-center gap-2.5 p-2 rounded-lg text-slate-400 hover:text-slate-200 hover:bg-slate-800/60 transition text-xs border border-transparent hover:border-slate-800"
          title="Dokumentasi API Sistem"
        >
          <FileCode className="w-4 h-4 text-slate-400 shrink-0" />
          {!isCollapsed && (
            <span className="text-[11px] truncate">Dokumentasi API ↗</span>
          )}
        </a>
      </div>
    </aside>
  );
}
