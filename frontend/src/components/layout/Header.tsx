import { useQuery } from '@tanstack/react-query';
import { Menu, ThumbsUp, ShieldCheck } from 'lucide-react';
import { feedbackApi } from '../../api/endpoints';
import { formatPercent } from '../../utils/formatters';
import type { TabId } from './NavigationTabs';
import { ApiKeyDialog } from './ApiKeyDialog';

interface HeaderProps {
  activeTab: TabId;
  onOpenMobileSidebar: () => void;
}

export function Header({ activeTab, onOpenMobileSidebar }: HeaderProps) {
  const { data: statsRes } = useQuery({
    queryKey: ['feedbackStats'],
    queryFn: feedbackApi.getStats,
    refetchInterval: 30000,
  });

  const feedbackStats = statsRes?.data;

  const tabTitles: Record<TabId, { title: string; subtitle: string }> = {
    rag: {
      title: 'Basis Pengetahuan Dokumen Resmi',
      subtitle: 'Arsip Regulasi, UMK, & Kebijakan Internal',
    },
    agent: {
      title: 'Asisten Operasional (Agent)',
      subtitle: 'Eksekusi Tugas & Interaksi Database Terenkripsi',
    },
    extractor: {
      title: 'Ekstraktor Dokumen & Data',
      subtitle: 'Konversi Dokumen Tidak Terstruktur ke Format Skema',
    },
    streaming: {
      title: 'Interaksi Real-time (Chat)',
      subtitle: 'Streaming Respons Ultra-Cepat SSE',
    },
  };

  const currentModule = tabTitles[activeTab] || tabTitles.rag;

  return (
    <header className="h-14 border-b border-slate-800 bg-slate-900/80 backdrop-blur-md px-4 sm:px-6 flex items-center justify-between shrink-0 z-20">
      {/* Left: Mobile Toggle & Active Breadcrumb */}
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={onOpenMobileSidebar}
          className="p-1.5 rounded-lg text-slate-400 hover:text-slate-200 hover:bg-slate-800 md:hidden transition"
          title="Buka Navigasi"
        >
          <Menu className="w-5 h-5" />
        </button>

        <div>
          <h1 className="text-xs sm:text-sm font-semibold text-slate-100 tracking-tight leading-none">
            {currentModule.title}
          </h1>
          <p className="text-[10px] text-slate-400 font-normal mt-0.5 hidden sm:block">
            {currentModule.subtitle}
          </p>
        </div>
      </div>

      {/* Right: Security & Satisfaction Markers */}
      <div className="flex items-center gap-3">
        <ApiKeyDialog />
        {/* Compliance Badge */}
        <div className="hidden lg:flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-slate-950/60 border border-slate-800 text-[11px] text-slate-400">
          <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
          <span>Kepatuhan On-Premise Terverifikasi</span>
        </div>

        {/* CSAT Metric */}
        {feedbackStats && (
          <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-slate-950/60 border border-slate-800 text-[11px] text-slate-300">
            <ThumbsUp className="w-3 h-3 text-amber-400" />
            <span className="text-slate-500 text-[10px] hidden sm:inline">Kepuasan:</span>
            <span className="font-semibold text-amber-300 font-mono text-[11px]">
              {formatPercent(feedbackStats.satisfaction_rate)}
            </span>
          </div>
        )}
      </div>
    </header>
  );
}
